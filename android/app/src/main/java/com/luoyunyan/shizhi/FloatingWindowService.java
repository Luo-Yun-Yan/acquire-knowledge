package com.luoyunyan.shizhi;

import android.app.Notification;
import android.app.NotificationChannel;
import android.app.NotificationManager;
import android.app.PendingIntent;
import android.app.Service;
import android.content.Intent;
import android.content.pm.ServiceInfo;
import android.graphics.PixelFormat;
import android.graphics.drawable.GradientDrawable;
import android.os.Build;
import android.os.Handler;
import android.os.IBinder;
import android.os.Looper;
import android.provider.Settings;
import android.util.TypedValue;
import android.view.Gravity;
import android.view.MotionEvent;
import android.view.View;
import android.view.WindowManager;
import android.widget.Button;
import android.widget.EditText;
import android.widget.LinearLayout;
import android.widget.TextView;
import android.widget.Toast;

/** Android 原生三态悬浮窗：小球 → 小窗 → 全屏，带屏幕文字摘录控制。 */
public class FloatingWindowService extends Service {
    public static final String ACTION_START = "com.luoyunyan.shizhi.FLOAT_START";
    public static final String ACTION_STOP = "com.luoyunyan.shizhi.FLOAT_STOP";
    public static volatile boolean controlsExpanded = false;
    private static final String CHANNEL = "shizhi_float";
    private static final int NOTIFICATION_ID = 7101;
    private WindowManager windowManager;
    private View rootView;
    private WindowManager.LayoutParams lp;
    private int mode = 0;
    private Handler liveHandler;
    private Runnable liveUpdater;

    @Override
    public void onCreate() {
        super.onCreate();
        windowManager = (WindowManager) getSystemService(WINDOW_SERVICE);
        makeChannel();
    }

    @Override
    public int onStartCommand(Intent intent, int flags, int startId) {
        if (intent != null && ACTION_STOP.equals(intent.getAction())) {
            stopCapture();
            stopSelf();
            return START_NOT_STICKY;
        }
        startForegroundCompat();
        if (!Settings.canDrawOverlays(this)) {
            Toast.makeText(this, "尚未允许悬浮窗权限。", Toast.LENGTH_SHORT).show();
            stopSelf();
            return START_NOT_STICKY;
        }
        if (rootView == null) setMode(0);
        return START_STICKY;
    }

    private void makeChannel() {
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
            NotificationManager nm = (NotificationManager) getSystemService(NOTIFICATION_SERVICE);
            NotificationChannel channel = new NotificationChannel(CHANNEL, "拾知悬浮窗", NotificationManager.IMPORTANCE_LOW);
            channel.setDescription("悬浮摘录窗常驻通知");
            nm.createNotificationChannel(channel);
        }
    }

    private void startForegroundCompat() {
        Intent stopIntent = new Intent(this, FloatingWindowService.class).setAction(ACTION_STOP);
        int flags = PendingIntent.FLAG_UPDATE_CURRENT | PendingIntent.FLAG_IMMUTABLE;
        PendingIntent stop = PendingIntent.getService(this, 71, stopIntent, flags);
        Notification.Builder b = Build.VERSION.SDK_INT >= 26 ? new Notification.Builder(this, CHANNEL) : new Notification.Builder(this);
        b.setSmallIcon(android.R.drawable.ic_menu_edit)
                .setContentTitle("拾知 · 悬浮摘录")
                .setContentText("悬浮球正在运行；点此停止")
                .setContentIntent(stop).setOngoing(true).addAction(0, "停止悬浮窗", stop);
        if (Build.VERSION.SDK_INT >= 34) startForeground(NOTIFICATION_ID, b.build(), ServiceInfo.FOREGROUND_SERVICE_TYPE_SPECIAL_USE);
        else startForeground(NOTIFICATION_ID, b.build());
    }

    private int dp(int value) {
        return (int) TypedValue.applyDimension(TypedValue.COMPLEX_UNIT_DIP, value, getResources().getDisplayMetrics());
    }

    private GradientDrawable roundBg(int color, int stroke) {
        GradientDrawable bg = new GradientDrawable();
        bg.setColor(color); bg.setCornerRadius(dp(18)); bg.setStroke(dp(1), stroke);
        return bg;
    }

    private Button button(String label, int background, int textColor) {
        Button b = new Button(this);
        b.setText(label); b.setAllCaps(false);
        b.setTextColor(textColor); b.setTextSize(14);
        b.setBackground(roundBg(background, 0xFF3B4555));
        b.setPadding(dp(10), dp(4), dp(10), dp(4));
        return b;
    }

    private void setMode(int next) {
        stopLiveUpdates();
        mode = next;
        controlsExpanded = next == 2;
        if (rootView != null) {
            try { windowManager.removeView(rootView); } catch (Exception ignored) {}
            rootView = null;
        }
        if (next == 0) rootView = buildBubble();
        else if (next == 1) rootView = buildSmall();
        else rootView = buildFull();
        int windowFlags = next == 0 ? WindowManager.LayoutParams.FLAG_NOT_FOCUSABLE : WindowManager.LayoutParams.FLAG_NOT_TOUCH_MODAL;
        // 让系统在屏幕摘录里把悬浮窗自身区域变黑，避免 OCR 读到自己。
        windowFlags |= WindowManager.LayoutParams.FLAG_SECURE;
        lp = new WindowManager.LayoutParams(
                next == 2 ? WindowManager.LayoutParams.MATCH_PARENT : (next == 1 ? dp(320) : dp(54)),
                next == 2 ? WindowManager.LayoutParams.MATCH_PARENT : WindowManager.LayoutParams.WRAP_CONTENT,
                Build.VERSION.SDK_INT >= 26 ? WindowManager.LayoutParams.TYPE_APPLICATION_OVERLAY : WindowManager.LayoutParams.TYPE_PHONE,
                windowFlags,
                PixelFormat.TRANSLUCENT);
        lp.gravity = Gravity.TOP | Gravity.START;
        lp.x = next == 2 ? 0 : dp(18);
        lp.y = next == 2 ? 0 : dp(140);
        try { windowManager.addView(rootView, lp); }
        catch (Exception exc) {
            rootView = null;
            Toast.makeText(this, "无法显示悬浮窗：" + exc.getClass().getSimpleName(), Toast.LENGTH_LONG).show();
            stopSelf();
        }
    }

    private TextView liveTranscriptView(int maxLines, int textSize) {
        TextView live = new TextView(this);
        live.setTextColor(0xFFD6E4F7);
        live.setTextSize(textSize);
        live.setPadding(dp(8), dp(8), dp(8), dp(8));
        live.setBackground(roundBg(0xFF0B1220, 0xFF334155));
        live.setMaxLines(maxLines);
        live.setVerticalScrollBarEnabled(true);
        live.setText(ScreenCaptureService.livePreviewText());
        return live;
    }

    private void startLiveUpdates(TextView live) {
        if (liveHandler == null) liveHandler = new Handler(Looper.getMainLooper());
        liveUpdater = new Runnable() {
            @Override public void run() {
                if (mode == 0) return;
                live.setText(ScreenCaptureService.livePreviewText());
                liveHandler.postDelayed(this, 700);
            }
        };
        liveHandler.postDelayed(liveUpdater, 700);
    }

    private void stopLiveUpdates() {
        if (liveHandler != null && liveUpdater != null) liveHandler.removeCallbacks(liveUpdater);
        liveUpdater = null;
    }

    private View buildBubble() {
        TextView bubble = new TextView(this);
        bubble.setText("拾"); bubble.setTextColor(0xFFFFFFFF); bubble.setTextSize(20);
        bubble.setGravity(Gravity.CENTER);
        GradientDrawable bg = new GradientDrawable();
        bg.setColor(0xE660A5FA); bg.setShape(GradientDrawable.OVAL);
        bubble.setBackground(bg);
        bubble.setAlpha(0.86f);
        bubble.setOnTouchListener(new View.OnTouchListener() {
            float downX, downY; int startX, startY; boolean moved = false;
            @Override public boolean onTouch(View v, MotionEvent event) {
                switch (event.getAction()) {
                    case MotionEvent.ACTION_DOWN:
                        downX = event.getRawX(); downY = event.getRawY(); startX = lp.x; startY = lp.y; moved = false; return true;
                    case MotionEvent.ACTION_MOVE:
                        float dx = event.getRawX() - downX, dy = event.getRawY() - downY;
                        if (Math.abs(dx) > 8 || Math.abs(dy) > 8) moved = true;
                        if (moved && rootView != null) {
                            lp.x = Math.max(0, startX + (int) dx); lp.y = Math.max(0, startY + (int) dy);
                            windowManager.updateViewLayout(rootView, lp);
                        }
                        return true;
                    case MotionEvent.ACTION_UP:
                        if (!moved) setMode(1); else snapBubble();
                        return true;
                }
                return false;
            }
        });
        return bubble;
    }

    private void snapBubble() {
        try {
            android.util.DisplayMetrics dm = getResources().getDisplayMetrics();
            lp.x = Math.max(0, Math.min(lp.x, dm.widthPixels - dp(54)));
            lp.y = Math.max(dp(24), Math.min(lp.y, dm.heightPixels - dp(80)));
            if (rootView != null) windowManager.updateViewLayout(rootView, lp);
        } catch (Exception ignored) {}
    }

    private View buildSmall() {
        LinearLayout box = new LinearLayout(this);
        box.setOrientation(LinearLayout.VERTICAL); box.setPadding(dp(14), dp(10), dp(14), dp(12));
        box.setBackground(roundBg(0xFF171C24, 0xFF3B4555));
        LinearLayout header = new LinearLayout(this); header.setOrientation(LinearLayout.HORIZONTAL);
        TextView title = new TextView(this);
        title.setText("拾知 · 悬浮摘录"); title.setTextColor(0xFFF5F7FA); title.setTextSize(16);
        title.setPadding(0, dp(4), 0, dp(8)); title.setLayoutParams(new LinearLayout.LayoutParams(0, LinearLayout.LayoutParams.WRAP_CONTENT, 1));
        Button maximize = button("放大 ⤢", 0xFF1D4ED8, 0xFFFFFFFF);
        maximize.setOnClickListener(v -> setMode(2));
        header.addView(title); header.addView(maximize);
        makeDraggable(title);
        box.addView(header);
        TextView hint = new TextView(this);
        hint.setText("这里实时显示最近识别的文字；点放大进入全屏后可开始/结束（全屏时会暂停识别）。也可手动速记。");
        hint.setTextColor(0xFFB8C4D4); hint.setTextSize(12); hint.setPadding(0, 0, 0, dp(6));
        box.addView(hint);
        TextView smallLive = liveTranscriptView(6, 12);
        box.addView(smallLive);
        startLiveUpdates(smallLive);
        EditText editor = new EditText(this);
        editor.setHint("手动速记…"); editor.setMinLines(2); editor.setTextColor(0xFFF5F7FA); editor.setHintTextColor(0xFF94A3B8);
        editor.setBackgroundColor(0xFF0F1115); editor.setPadding(dp(8), dp(8), dp(8), dp(8));
        box.addView(editor);
        LinearLayout actions = new LinearLayout(this); actions.setOrientation(LinearLayout.HORIZONTAL);
        Button save = button("保存速记", 0xFF166534, 0xFFFFFFFF);
        save.setOnClickListener(v -> {
            String text = editor.getText().toString().trim();
            if (text.isEmpty()) { Toast.makeText(this, "内容不能为空。", Toast.LENGTH_SHORT).show(); return; }
            QuickNoteStore.add(this, text); editor.setText("");
            Toast.makeText(this, "已保存，可在悬浮记录里查看。", Toast.LENGTH_SHORT).show();
        });
        Button notes = button("悬浮记录", 0xFF17233D, 0xFFE5EFFF);
        notes.setOnClickListener(v -> startActivity(new Intent(this, NotesActivity.class).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)));
        Button bubble = button("缩成小球", 0xFF17233D, 0xFFE5EFFF);
        bubble.setOnClickListener(v -> setMode(0));
        actions.addView(save); actions.addView(notes); actions.addView(bubble);
        box.addView(actions);
        return box;
    }

    private View buildFull() {
        LinearLayout box = new LinearLayout(this);
        box.setOrientation(LinearLayout.VERTICAL); box.setPadding(dp(22), dp(34), dp(22), dp(20));
        box.setBackgroundColor(0xFF0F1115);
        TextView title = new TextView(this);
        title.setText("拾知 · 屏幕摘录"); title.setTextColor(0xFFF5F7FA); title.setTextSize(26); title.setPadding(0, 0, 0, dp(10));
        box.addView(title);
        TextView privacy = new TextView(this);
        privacy.setText("⚠️ 请勿在悬浮摘录时打开聊天、银行、密码、验证码等私密内容。屏幕文字仅在本机识别，不保存视频/图片；启用后会持续显示系统屏幕捕获提示。");
        privacy.setTextColor(0xFFFACC15); privacy.setTextSize(15); privacy.setPadding(0, 0, 0, dp(14));
        box.addView(privacy);
        TextView state = new TextView(this);
        state.setText("全屏控制：开始前需在系统弹窗中同意屏幕捕获。开始后会自动缩成小球；点小球打开小窗可边识别边看实时摘录（全屏时会暂停识别）。");
        state.setTextColor(0xFFB8C4D4); state.setTextSize(14); state.setPadding(0, 0, 0, dp(16));
        box.addView(state);
        TextView fullLive = liveTranscriptView(12, 14);
        box.addView(fullLive);
        startLiveUpdates(fullLive);
        LinearLayout core = new LinearLayout(this); core.setOrientation(LinearLayout.HORIZONTAL);
        Button start = button("▶ 开始", 0xFF15803D, 0xFFFFFFFF); start.setTextSize(20); start.setPadding(dp(16), dp(18), dp(16), dp(18));
        Button stop = button("■ 结束", 0xFFB91C1C, 0xFFFFFFFF); stop.setTextSize(20); stop.setPadding(dp(16), dp(18), dp(16), dp(18));
        start.setLayoutParams(new LinearLayout.LayoutParams(0, LinearLayout.LayoutParams.WRAP_CONTENT, 1));
        stop.setLayoutParams(new LinearLayout.LayoutParams(0, LinearLayout.LayoutParams.WRAP_CONTENT, 1));
        start.setOnClickListener(v -> {
            Toast.makeText(this, "下一步请在系统弹窗中允许屏幕捕获。", Toast.LENGTH_LONG).show();
            setMode(0);
            try { startActivity(new Intent(this, ScreenCaptureRequestActivity.class).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)); }
            catch (Exception exc) { Toast.makeText(this, "无法发起屏幕捕获授权：" + exc.getMessage(), Toast.LENGTH_LONG).show(); }
        });
        stop.setOnClickListener(v -> {
            stopCapture();
            Toast.makeText(this, "已结束屏幕摘录。可打开悬浮记录查看整理结果。", Toast.LENGTH_LONG).show();
        });
        core.addView(start); core.addView(stop);
        box.addView(core);
        LinearLayout nav = new LinearLayout(this); nav.setOrientation(LinearLayout.HORIZONTAL);
        Button notes = button("📝 悬浮记录", 0xFF17233D, 0xFFE5EFFF);
        notes.setOnClickListener(v -> startActivity(new Intent(this, NotesActivity.class).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)));
        Button bubble = button("缩成小球", 0xFF17233D, 0xFFE5EFFF);
        bubble.setOnClickListener(v -> setMode(0));
        Button close = button("关闭悬浮窗", 0xFF3F3F46, 0xFFFFFFFF);
        close.setOnClickListener(v -> { stopCapture(); stopSelf(); });
        nav.addView(notes); nav.addView(bubble); nav.addView(close);
        box.addView(nav);
        return box;
    }

    private void makeDraggable(View handle) {
        handle.setOnTouchListener(new View.OnTouchListener() {
            float downX, downY; int startX, startY;
            @Override public boolean onTouch(View v, MotionEvent event) {
                switch (event.getAction()) {
                    case MotionEvent.ACTION_DOWN:
                        downX = event.getRawX(); downY = event.getRawY(); startX = lp.x; startY = lp.y; return true;
                    case MotionEvent.ACTION_MOVE:
                        lp.x = Math.max(0, startX + (int) (event.getRawX() - downX));
                        lp.y = Math.max(0, startY + (int) (event.getRawY() - downY));
                        windowManager.updateViewLayout(rootView, lp); return true;
                    case MotionEvent.ACTION_UP: return true;
                }
                return false;
            }
        });
    }

    private void stopCapture() {
        try { stopService(new Intent(this, ScreenCaptureService.class)); } catch (Exception ignored) {}
    }

    @Override
    public void onDestroy() {
        stopLiveUpdates();
        stopCapture();
        if (rootView != null && windowManager != null) {
            try { windowManager.removeView(rootView); } catch (Exception ignored) {}
            rootView = null;
        }
        controlsExpanded = false;
        super.onDestroy();
    }

    @Override
    public IBinder onBind(Intent intent) { return null; }
}
