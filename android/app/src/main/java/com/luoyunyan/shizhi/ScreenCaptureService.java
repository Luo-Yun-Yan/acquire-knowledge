package com.luoyunyan.shizhi;

import android.app.Activity;
import android.app.Notification;
import android.app.NotificationChannel;
import android.app.NotificationManager;
import android.app.PendingIntent;
import android.app.Service;
import android.content.Context;
import android.content.Intent;
import android.content.pm.ServiceInfo;
import android.graphics.Bitmap;
import android.graphics.PixelFormat;
import android.hardware.display.DisplayManager;
import android.hardware.display.VirtualDisplay;
import android.media.Image;
import android.media.ImageReader;
import android.media.projection.MediaProjection;
import android.media.projection.MediaProjectionManager;
import android.os.Build;
import android.os.IBinder;
import android.os.SystemClock;
import android.util.DisplayMetrics;
import android.view.WindowManager;

import com.google.mlkit.vision.common.InputImage;
import com.google.mlkit.vision.text.Text;
import com.google.mlkit.vision.text.TextRecognition;
import com.google.mlkit.vision.text.TextRecognizer;
import com.google.mlkit.vision.text.chinese.ChineseTextRecognizerOptions;

import java.nio.ByteBuffer;
import java.text.SimpleDateFormat;
import java.util.Date;
import java.util.LinkedHashSet;
import java.util.Locale;

/** 屏幕文字摘录：MediaProjection 截帧 + 本地 ML Kit 中文 OCR（不保存视频/图片）。 */
public class ScreenCaptureService extends Service {
    public static final String ACTION_START = "com.luoyunyan.shizhi.CAPTURE_START";
    public static final String ACTION_STOP = "com.luoyunyan.shizhi.CAPTURE_STOP";
    private static final String CHANNEL = "shizhi_capture";
    private static final int NOTIFICATION_ID = 7201;
    private static final long OCR_INTERVAL_MS = 2200L;
    private MediaProjection projection;
    private VirtualDisplay virtualDisplay;
    private ImageReader imageReader;
    private TextRecognizer recognizer;
    private boolean ocrBusy = false;
    private long lastOcrAt = 0;
    private final LinkedHashSet<String> collected = new LinkedHashSet<>();
    private static final Object LIVE_LOCK = new Object();
    private static final LinkedHashSet<String> liveRecent = new LinkedHashSet<>();
    private static String liveUpdatedAt = "";

    /** 悬浮窗实时摘录区显示的最近识别文字与更新时间。 */
    public static String livePreviewText() {
        synchronized (LIVE_LOCK) {
            if (liveUpdatedAt.isEmpty()) return "实时摘录：还没有识别到文字。开始屏幕识别后这里会自动更新。";
            StringBuilder out = new StringBuilder();
            out.append("实时摘录 · ").append(liveUpdatedAt).append(" 更新（最近 ").append(liveRecent.size()).append(" 条）\n");
            int skip = Math.max(0, liveRecent.size() - 6);
            int index = 0;
            for (String line : liveRecent) {
                if (index++ >= skip) out.append("· ").append(line).append("\n");
            }
            return out.toString().trim();
        }
    }

    private static void resetLivePreview() {
        synchronized (LIVE_LOCK) {
            liveRecent.clear();
            liveUpdatedAt = "";
        }
    }

    public static void start(Context context, int resultCode, Intent data) {
        Intent intent = new Intent(context, ScreenCaptureService.class)
                .setAction(ACTION_START)
                .putExtra("resultCode", resultCode)
                .putExtra("resultData", data);
        if (Build.VERSION.SDK_INT >= 26) context.startForegroundService(intent);
        else context.startService(intent);
    }

    @Override
    public void onCreate() {
        super.onCreate();
        recognizer = TextRecognition.getClient(new ChineseTextRecognizerOptions.Builder().build());
    }

    @Override
    public int onStartCommand(Intent intent, int flags, int startId) {
        if (intent == null) { stopSelf(); return START_NOT_STICKY; }
        if (ACTION_STOP.equals(intent.getAction())) { stopSelf(); return START_NOT_STICKY; }
        startForegroundCompat();
        if (projection != null) return START_NOT_STICKY;
        int resultCode = intent.getIntExtra("resultCode", Activity.RESULT_CANCELED);
        Intent resultData = intent.getParcelableExtra("resultData");
        if (resultCode != Activity.RESULT_OK || resultData == null) { stopSelf(); return START_NOT_STICKY; }
        MediaProjectionManager manager = (MediaProjectionManager) getSystemService(Context.MEDIA_PROJECTION_SERVICE);
        projection = manager.getMediaProjection(resultCode, resultData);
        if (projection == null) { stopSelf(); return START_NOT_STICKY; }
        resetLivePreview();
        projection.registerCallback(new MediaProjection.Callback() {
            @Override public void onStop() { stopSelf(); }
        }, null);
        startDisplay();
        return START_NOT_STICKY;
    }

    private void makeChannel() {
        if (Build.VERSION.SDK_INT >= 26) {
            NotificationManager nm = (NotificationManager) getSystemService(NOTIFICATION_SERVICE);
            NotificationChannel channel = new NotificationChannel(CHANNEL, "屏幕摘录", NotificationManager.IMPORTANCE_LOW);
            channel.setDescription("屏幕文字摘录运行中");
            nm.createNotificationChannel(channel);
        }
    }

    private void startForegroundCompat() {
        makeChannel();
        Intent stopIntent = new Intent(this, ScreenCaptureService.class).setAction(ACTION_STOP);
        int flags = PendingIntent.FLAG_UPDATE_CURRENT | (Build.VERSION.SDK_INT >= 23 ? PendingIntent.FLAG_IMMUTABLE : 0);
        PendingIntent stop = PendingIntent.getService(this, 72, stopIntent, flags);
        Notification.Builder b = Build.VERSION.SDK_INT >= 26 ? new Notification.Builder(this, CHANNEL) : new Notification.Builder(this);
        b.setSmallIcon(android.R.drawable.ic_menu_view).setContentTitle("拾知正在摘录屏幕文字")
                .setContentText("请勿打开聊天/银行/密码等私密内容。点此结束。")
                .setContentIntent(stop).setOngoing(true).addAction(0, "结束摘录", stop);
        if (Build.VERSION.SDK_INT >= 29) startForeground(NOTIFICATION_ID, b.build(), ServiceInfo.FOREGROUND_SERVICE_TYPE_MEDIA_PROJECTION);
        else startForeground(NOTIFICATION_ID, b.build());
    }

    private void startDisplay() {
        WindowManager wm = (WindowManager) getSystemService(WINDOW_SERVICE);
        DisplayMetrics metrics = new DisplayMetrics();
        wm.getDefaultDisplay().getRealMetrics(metrics);
        int width = metrics.widthPixels;
        int height = metrics.heightPixels;
        imageReader = ImageReader.newInstance(width, height, PixelFormat.RGBA_8888, 2);
        imageReader.setOnImageAvailableListener(reader -> {
            if (FloatingWindowService.controlsExpanded) { Image skip = reader.acquireLatestImage(); if (skip != null) skip.close(); return; }
            long now = SystemClock.elapsedRealtime();
            if (ocrBusy || now - lastOcrAt < OCR_INTERVAL_MS) { Image skip = reader.acquireLatestImage(); if (skip != null) skip.close(); return; }
            Image image = reader.acquireLatestImage();
            if (image == null) return;
            lastOcrAt = now;
            ocrBusy = true;
            try {
                Bitmap bitmap = imageBitmap(image, width, height);
                image.close();
                int targetWidth = Math.min(bitmap.getWidth(), 1000);
                Bitmap scaled = targetWidth < bitmap.getWidth() ? Bitmap.createScaledBitmap(bitmap, targetWidth, (int) (bitmap.getHeight() * (targetWidth / (float) bitmap.getWidth())), true) : bitmap;
                recognizer.process(InputImage.fromBitmap(scaled, 0))
                        .addOnSuccessListener(this::collect)
                        .addOnCompleteListener(task -> { if (scaled != bitmap) scaled.recycle(); if (bitmap != scaled) bitmap.recycle(); ocrBusy = false; });
            } catch (Exception exc) {
                ocrBusy = false;
            }
        }, null);
        virtualDisplay = projection.createVirtualDisplay("shizhi-screen-capture", width, height, metrics.densityDpi,
                DisplayManager.VIRTUAL_DISPLAY_FLAG_AUTO_MIRROR, imageReader.getSurface(), null, null);
    }

    private Bitmap imageBitmap(Image image, int width, int height) {
        Image.Plane plane = image.getPlanes()[0];
        ByteBuffer buffer = plane.getBuffer();
        int pixelStride = plane.getPixelStride();
        int rowStride = plane.getRowStride();
        int rowPadding = rowStride - pixelStride * width;
        Bitmap padded = Bitmap.createBitmap(width + rowPadding / pixelStride, height, Bitmap.Config.ARGB_8888);
        padded.copyPixelsFromBuffer(buffer);
        Bitmap cropped = Bitmap.createBitmap(padded, 0, 0, width, height);
        padded.recycle();
        return cropped;
    }

    private void collect(Text result) {
        LinkedHashSet<String> fresh = new LinkedHashSet<>();
        for (Text.TextBlock block : result.getTextBlocks()) {
            for (Text.Line line : block.getLines()) {
                String text = line.getText().replaceAll("\\s+", " ").trim();
                if (text.length() >= 3 && text.length() <= 200) {
                    collected.add(text);
                    fresh.add(text);
                }
            }
        }
        if (!fresh.isEmpty()) {
            synchronized (LIVE_LOCK) {
                for (String text : fresh) {
                    liveRecent.remove(text);
                    liveRecent.add(text);
                }
                while (liveRecent.size() > 12) {
                    String oldest = liveRecent.iterator().next();
                    liveRecent.remove(oldest);
                }
                liveUpdatedAt = new SimpleDateFormat("HH:mm:ss", Locale.CHINA).format(new Date());
            }
        }
        if (collected.size() >= 80) flushCollected();
    }

    private void flushCollected() {
        if (collected.isEmpty()) return;
        String joined = String.join("\n", collected);
        if (joined.length() > 20000) joined = joined.substring(0, 20000);
        QuickNoteStore.add(this, joined);
        collected.clear();
    }

    @Override
    public void onDestroy() {
        if (imageReader != null) { imageReader.setOnImageAvailableListener(null, null); imageReader.close(); }
        if (virtualDisplay != null) virtualDisplay.release();
        if (projection != null) projection.stop();
        if (recognizer != null) recognizer.close();
        flushCollected();
        super.onDestroy();
    }

    @Override
    public IBinder onBind(Intent intent) { return null; }
}
