package com.luoyunyan.shizhi;

import android.content.Context;
import android.content.SharedPreferences;

import org.json.JSONArray;
import org.json.JSONObject;

import java.util.UUID;

/** 悬浮窗便签的应用私有存储（JSON 放在 SharedPreferences）。 */
public final class QuickNoteStore {
    private static final String PREFS = "shizhi_quick_notes";
    private static final String KEY = "notes";

    private QuickNoteStore() {}

    public static synchronized JSONArray load(Context context) {
        SharedPreferences prefs = context.getSharedPreferences(PREFS, Context.MODE_PRIVATE);
        try {
            return new JSONArray(prefs.getString(KEY, "[]"));
        } catch (Exception exc) {
            return new JSONArray();
        }
    }

    private static synchronized void save(Context context, JSONArray notes) {
        context.getSharedPreferences(PREFS, Context.MODE_PRIVATE).edit().putString(KEY, notes.toString()).apply();
    }

    public static synchronized String add(Context context, String content) {
        JSONArray notes = load(context);
        String id = UUID.randomUUID().toString();
        try {
            JSONObject note = new JSONObject();
            note.put("id", id);
            note.put("content", content);
            note.put("createdAt", System.currentTimeMillis());
            note.put("synced", false);
            notes.put(note);
            save(context, notes);
        } catch (Exception ignored) {}
        return id;
    }

    public static synchronized JSONArray unsynced(Context context) {
        JSONArray result = new JSONArray();
        JSONArray notes = load(context);
        for (int i = 0; i < notes.length(); i++) {
            try {
                JSONObject note = notes.getJSONObject(i);
                if (!note.optBoolean("synced", false)) result.put(note);
            } catch (Exception ignored) {}
        }
        return result;
    }

    public static synchronized void markSynced(Context context, JSONArray ids) {
        JSONArray notes = load(context);
        for (int i = 0; i < notes.length(); i++) {
            try {
                JSONObject note = notes.getJSONObject(i);
                for (int j = 0; j < ids.length(); j++) {
                    if (ids.optString(j).equals(note.optString("id"))) note.put("synced", true);
                }
            } catch (Exception ignored) {}
        }
        save(context, notes);
    }

    public static synchronized void delete(Context context, String id) {
        JSONArray notes = load(context);
        JSONArray kept = new JSONArray();
        for (int i = 0; i < notes.length(); i++) {
            try {
                JSONObject note = notes.getJSONObject(i);
                if (!id.equals(note.optString("id"))) kept.put(note);
            } catch (Exception ignored) {}
        }
        save(context, kept);
    }
}
