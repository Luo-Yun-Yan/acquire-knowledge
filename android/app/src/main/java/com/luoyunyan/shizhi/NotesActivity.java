package com.luoyunyan.shizhi;

import android.app.Activity;
import android.graphics.Color;
import android.os.Bundle;
import android.view.View;
import android.widget.Button;
import android.widget.LinearLayout;
import android.widget.ScrollView;
import android.widget.TextView;
import android.widget.Toast;

import org.json.JSONArray;
import org.json.JSONObject;

import java.text.SimpleDateFormat;
import java.util.Date;
import java.util.Locale;

/** App 内查看和删除悬浮窗保存的本地便签。 */
public class NotesActivity extends Activity {
    private LinearLayout list;

    @Override
    protected void onCreate(Bundle saved) {
        super.onCreate(saved);
        LinearLayout root = new LinearLayout(this);
        root.setOrientation(LinearLayout.VERTICAL);
        root.setBackgroundColor(0xFF0F1115);
        root.setPadding(24, 28, 24, 20);
        TextView title = new TextView(this);
        title.setText("拾知 · 悬浮速记记录");
        title.setTextColor(0xFFF5F7FA);
        title.setTextSize(22);
        root.addView(title);
        Button back = new Button(this);
        back.setText("返回");
        back.setOnClickListener(v -> finish());
        root.addView(back);
        ScrollView scroll = new ScrollView(this);
        list = new LinearLayout(this);
        list.setOrientation(LinearLayout.VERTICAL);
        scroll.addView(list);
        root.addView(scroll);
        setContentView(root);
        render();
    }

    private void render() {
        list.removeAllViews();
        JSONArray notes = QuickNoteStore.load(this);
        if (notes.length() == 0) {
            TextView empty = new TextView(this);
            empty.setText("还没有悬浮速记。请先打开悬浮窗写一条。");
            empty.setTextColor(0xFFB8C4D4);
            list.addView(empty);
            return;
        }
        SimpleDateFormat fmt = new SimpleDateFormat("yyyy-MM-dd HH:mm", Locale.CHINA);
        for (int i = notes.length() - 1; i >= 0; i--) {
            try {
                JSONObject note = notes.getJSONObject(i);
                TextView content = new TextView(this);
                content.setText(note.getString("content"));
                content.setTextColor(0xFFF5F7FA);
                content.setTextSize(16);
                content.setPadding(0, 18, 0, 2);
                list.addView(content);
                TextView time = new TextView(this);
                time.setText(fmt.format(new Date(note.optLong("createdAt"))) + (note.optBoolean("synced", false) ? " · 已同步" : " · 未同步"));
                time.setTextColor(0xFF94A3B8);
                list.addView(time);
                Button remove = new Button(this);
                remove.setText("删除");
                remove.setOnClickListener(v -> {
                    QuickNoteStore.delete(this, note.optString("id"));
                    Toast.makeText(this, "已删除。", Toast.LENGTH_SHORT).show();
                    render();
                });
                list.addView(remove);
            } catch (Exception ignored) {}
        }
    }
}
