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
import android.os.IBinder;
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

/** Android 原生悬浮速记窗：前台服务 + TYPE_APPLICATION_OVERLAY。 */
public class FloatingWindowService extends Service {
    public static final String ACTION_START = "com.luoyunyan.shizhi.FLOAT_START";
    public static final String ACTION_STOP = "com.luoyunyan.shizhi.FLOAT_STOP";
    private static final String CHANNEL = "shizhi_float";
    private static final int NOTIFICATION_ID = 7101;
    private WindowManager windowManager;
    private View rootView;
    private EditText editor;

    @Override
    public void onCreate() {
        super.onCreate();
        windowManager = (WindowManager) getSystemService(WINDOW_SERVICE);
        makeChannel();
    }

    @Override
    public int onStartCommand(Intent intent, int flags, int startId) {
        if (intent != null && ACTION_STOP.equals(intent.getAction())) {
            stopSelf();
            return START_NOT_STICKY;
        }
        startForegroundCompat();
        if (!Settings.canDrawOverlays(this)) {
            Toast.makeText(this, "尚未允许悬浮窗权限。", Toast.LENGTH_SHORT).show();
            stopSelf();
            return START_NOT_STICKY;
        }
        if (rootView == null) addOverlay();
        return START_STICKY;
    }

    private void makeChannel() {
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
            NotificationManager nm = (NotificationManager) getSystemService(NOTIFICATION_SERVICE);
            NotificationChannel channel = new NotificationChannel(CHANNEL, "拾知悬浮窗", NotificationManager.IMPORTANCE_LOW);
            channel.setDescription("悬浮速记窗常驻通知");
            nm.createNotificationChannel(channel);
        }
    }

    private void startForegroundCompat() {
        Intent stopIntent = new Intent(this, FloatingWindowService.class).setAction(ACTION_STOP);
        int flags = PendingIntent.FLAG_UPDATE_CURRENT | (Build.VERSION.SDK_INT >= Build.VERSION_CODES.M ? PendingIntent.FLAG_IMMUTABLE : 0);
        PendingIntent stop = PendingIntent.getService(this, 71, stopIntent, flags);
        Notification.Builder b = Build.VERSION.SDK_INT >= Build.VERSION_CODES.O ? new Notification.Builder(this, CHANNEL) : new Notification.Builder(this);
        b.setSmallIcon(android.R.drawable.ic_menu_edit)
                .setContentTitle("拾知 · 悬浮速记")
                .setContentText("悬浮窗正在运行，点此停止")
                .setContentIntent(stop)
                .setOngoing(true)
                .addAction(0, "停止悬浮窗", stop);
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.UPSIDE_DOWN_CAKE) {
            startForeground(NOTIFICATION_ID, b.build(), ServiceInfo.FOREGROUND_SERVICE_TYPE_SPECIAL_USE);
        } else {
            startForeground(NOTIFICATION_ID, b.build());
        }
    }

    private int dp(int value) {
        return (int) TypedValue.applyDimension(TypedValue.COMPLEX_UNIT_DIP, value, getResources().getDisplayMetrics());
    }

    private void addOverlay() {
        LinearLayout box = new LinearLayout(this);
        box.setOrientation(LinearLayout.VERTICAL);
        box.setPadding(dp(14), dp(10), dp(14), dp(12));
        GradientDrawable bg = new GradientDrawable();
        bg.setColor(0xFF171C24);
        bg.setCornerRadius(dp(16));
        bg.setStroke(dp(1), 0xFF3B4555);
        box.setBackground(bg);
        TextView title = new TextView(this);
        title.setText("拾知 · 悬浮速记");
        title.setTextColor(0xFFF5F7FA);
        title.setTextSize(16);
        title.setPadding(0, dp(4), 0, dp(8));
        box.addView(title);
        editor = new EditText(this);
        editor.setHint("写点什么…");
        editor.setMinLines(3);
        editor.setTextColor(0xFFF5F7FA);
        editor.setHintTextColor(0xFF94A3B8);
        editor.setBackgroundColor(0xFF0F1115);
        editor.setPadding(dp(8), dp(8), dp(8), dp(8));
        box.addView(editor);
        LinearLayout row = new LinearLayout(this);
        row.setOrientation(LinearLayout.HORIZONTAL);
        Button save = new Button(this);
        save.setText("保存");
        Button close = new Button(this);
        close.setText("关闭");
        row.addView(save);
        row.addView(close);
        box.addView(row);
        save.setOnClickListener(v -> {
            String text = editor.getText().toString().trim();
            if (text.isEmpty()) {
                Toast.makeText(this, "内容不能为空。", Toast.LENGTH_SHORT).show();
                return;
            }
            QuickNoteStore.add(this, text);
            editor.setText("");
            Toast.makeText(this, "已保存。可在 App 的悬浮记录/我的资料里查看。", Toast.LENGTH_SHORT).show();
        });
        close.setOnClickListener(v -> stopSelf());
        WindowManager.LayoutParams lp = new WindowManager.LayoutParams(
                dp(310), WindowManager.LayoutParams.WRAP_CONTENT,
                Build.VERSION.SDK_INT >= Build.VERSION_CODES.O ? WindowManager.LayoutParams.TYPE_APPLICATION_OVERLAY : WindowManager.LayoutParams.TYPE_PHONE,
                WindowManager.LayoutParams.FLAG_NOT_TOUCH_MODAL,
                PixelFormat.TRANSLUCENT);
        lp.gravity = Gravity.TOP | Gravity.START;
        lp.x = dp(24);
        lp.y = dp(140);
        title.setOnTouchListener(new View.OnTouchListener() {
            float downX, downY;
            int startX, startY;
            @Override public boolean onTouch(View v, MotionEvent event) {
                switch (event.getAction()) {
                    case MotionEvent.ACTION_DOWN:
                        downX = event.getRawX(); downY = event.getRawY();
                        startX = lp.x; startY = lp.y;
                        return true;
                    case MotionEvent.ACTION_MOVE:
                        lp.x = startX + (int) (event.getRawX() - downX);
                        lp.y = startY + (int) (event.getRawY() - downY);
                        windowManager.updateViewLayout(rootView, lp);
                        return true;
                }
                return false;
            }
        });
        rootView = box;
        try {
            windowManager.addView(rootView, lp);
        } catch (Exception exc) {
            rootView = null;
            Toast.makeText(this, "无法显示悬浮窗：" + exc.getClass().getSimpleName(), Toast.LENGTH_LONG).show();
            stopSelf();
        }
    }

    @Override
    public void onDestroy() {
        if (rootView != null && windowManager != null) {
            try { windowManager.removeView(rootView); } catch (Exception ignored) {}
            rootView = null;
        }
        super.onDestroy();
    }

    @Override
    public IBinder onBind(Intent intent) { return null; }
}
