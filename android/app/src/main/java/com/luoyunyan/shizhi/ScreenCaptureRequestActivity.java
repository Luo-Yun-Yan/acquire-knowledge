package com.luoyunyan.shizhi;

import android.app.Activity;
import android.content.Context;
import android.content.Intent;
import android.media.projection.MediaProjectionManager;
import android.os.Bundle;
import android.widget.Toast;

/** 透明中转页：弹出系统屏幕捕获授权，并把结果交给 ScreenCaptureService。 */
public class ScreenCaptureRequestActivity extends Activity {
    private static final int REQUEST_CAPTURE = 9901;

    @Override
    protected void onCreate(Bundle saved) {
        super.onCreate(saved);
        MediaProjectionManager manager = (MediaProjectionManager) getSystemService(Context.MEDIA_PROJECTION_SERVICE);
        try { startActivityForResult(manager.createScreenCaptureIntent(), REQUEST_CAPTURE); }
        catch (Exception exc) {
            Toast.makeText(this, "无法发起屏幕捕获授权：" + exc.getMessage(), Toast.LENGTH_LONG).show();
            finish();
        }
    }

    @Override
    protected void onActivityResult(int requestCode, int resultCode, Intent data) {
        super.onActivityResult(requestCode, resultCode, data);
        if (requestCode == REQUEST_CAPTURE) {
            if (resultCode == RESULT_OK && data != null) {
                ScreenCaptureService.start(this, resultCode, data);
                Toast.makeText(this, "已开始屏幕文字摘录，点悬浮球打开小窗可看实时摘录。", Toast.LENGTH_LONG).show();
            } else {
                Toast.makeText(this, "未授权屏幕捕获，已取消摘录。", Toast.LENGTH_LONG).show();
            }
            finish();
        }
    }
}
