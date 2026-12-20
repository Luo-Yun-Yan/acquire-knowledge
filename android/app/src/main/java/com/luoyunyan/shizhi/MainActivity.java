package com.luoyunyan.shizhi;

import android.Manifest;
import android.app.Activity;
import android.app.DownloadManager;
import android.content.BroadcastReceiver;
import android.content.Context;
import android.content.Intent;
import android.content.IntentFilter;
import android.content.pm.PackageManager;
import android.database.Cursor;
import android.net.Uri;
import android.os.Build;
import android.os.Bundle;
import android.os.Environment;
import android.provider.Settings;
import android.webkit.CookieManager;
import android.webkit.DownloadListener;
import android.webkit.JavascriptInterface;
import android.webkit.URLUtil;
import android.webkit.ValueCallback;
import android.webkit.WebChromeClient;
import android.webkit.WebResourceRequest;
import android.webkit.WebResourceResponse;
import android.webkit.WebSettings;
import android.webkit.WebView;
import android.webkit.WebViewClient;
import android.widget.Toast;

import androidx.core.content.FileProvider;
import androidx.webkit.WebViewAssetLoader;

import java.io.File;
import java.util.ArrayList;

public class MainActivity extends Activity {
    private static final int FILE_CHOOSER_REQUEST = 4242;
    private static final int NOTIFICATION_REQUEST = 7102;
    private static final String APK_PREFIX = "https://luo-yun-yan.github.io/acquire-knowledge/web/downloads/";
    private WebView webView;
    private WebViewAssetLoader assetLoader;
    private ValueCallback<Uri[]> pendingFileCallback;
    private boolean overlayReturnPending = false;
    private boolean pendingOverlayAfterNotification = false;
    private String pendingDownloadUrl = null;
    private long lastDownloadId = -1;
    private Uri pendingInstallUri = null;
    private DownloadManager downloadManager;

    private final BroadcastReceiver downloadReceiver = new BroadcastReceiver() {
        @Override
        public void onReceive(Context context, Intent intent) {
            long id = intent.getLongExtra(DownloadManager.EXTRA_DOWNLOAD_ID, -1);
            if (id == lastDownloadId) finishDownload(id);
        }
    };

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        downloadManager = (DownloadManager) getSystemService(DOWNLOAD_SERVICE);
        IntentFilter filter = new IntentFilter(DownloadManager.ACTION_DOWNLOAD_COMPLETE);
        if (Build.VERSION.SDK_INT >= 33) registerReceiver(downloadReceiver, filter, Context.RECEIVER_EXPORTED);
        else registerReceiver(downloadReceiver, filter);
        assetLoader = new WebViewAssetLoader.Builder()
                .addPathHandler("/assets/", new WebViewAssetLoader.AssetsPathHandler(this))
                .build();
        webView = new WebView(this);
        WebSettings settings = webView.getSettings();
        settings.setJavaScriptEnabled(true);
        settings.setDomStorageEnabled(true);
        settings.setDatabaseEnabled(true);
        settings.setAllowFileAccess(false);
        settings.setAllowContentAccess(true);
        settings.setMediaPlaybackRequiresUserGesture(false);
        settings.setJavaScriptCanOpenWindowsAutomatically(true);
        settings.setMixedContentMode(WebSettings.MIXED_CONTENT_COMPATIBILITY_MODE);
        CookieManager.getInstance().setAcceptCookie(true);
        webView.addJavascriptInterface(new NativeBridge(), "ShizhiNative");
        webView.setWebViewClient(new WebViewClient() {
            @Override
            public WebResourceResponse shouldInterceptRequest(WebView view, WebResourceRequest request) {
                return assetLoader.shouldInterceptRequest(request.getUrl());
            }

            @Override
            public boolean shouldOverrideUrlLoading(WebView view, WebResourceRequest request) {
                Uri uri = request.getUrl();
                String url = uri.toString();
                if (url.contains("float=1")) {
                    requestOverlay();
                    return true;
                }
                String path = uri.getPath() == null ? "" : uri.getPath();
                if (path.endsWith(".apk")) {
                    requestApkDownload(url);
                    return true;
                }
                String scheme = uri.getScheme();
                if ("http".equals(scheme) || "https".equals(scheme)) return false;
                try { startActivity(new Intent(Intent.ACTION_VIEW, uri)); } catch (Exception ignored) {}
                return true;
            }

            @Override
            public void onPageFinished(WebView view, String url) {
                injectAssistUi();
            }
        });
        webView.setWebChromeClient(new WebChromeClient() {
            @Override
            public boolean onShowFileChooser(WebView view, ValueCallback<Uri[]> callback, FileChooserParams params) {
                if (pendingFileCallback != null) pendingFileCallback.onReceiveValue(null);
                pendingFileCallback = callback;
                try {
                    startActivityForResult(params.createIntent(), FILE_CHOOSER_REQUEST);
                } catch (Exception exc) {
                    pendingFileCallback.onReceiveValue(null);
                    pendingFileCallback = null;
                    Toast.makeText(MainActivity.this, "无法打开文件选择器", Toast.LENGTH_SHORT).show();
                }
                return true;
            }
        });
        webView.setDownloadListener(new DownloadListener() {
            @Override
            public void onDownloadStart(String url, String userAgent, String contentDisposition, String mimetype, long contentLength) {
                requestApkDownload(url);
            }
        });
        setContentView(webView);
        String page = "cloud".equals(BuildConfig.FLAVOR) ? "cloud-start.html" : "public/index.html";
        webView.loadUrl("https://appassets.androidplatform.net/assets/" + page);
    }

    private class NativeBridge {
        @JavascriptInterface
        public void requestOverlay() { runOnUiThread(MainActivity.this::requestOverlay); }

        @JavascriptInterface
        public void openNotes() {
            runOnUiThread(() -> startActivity(new Intent(MainActivity.this, NotesActivity.class)));
        }

        @JavascriptInterface
        public void downloadApk(String url) {
            runOnUiThread(() -> {
                if (url != null && url.startsWith(APK_PREFIX)) requestApkDownload(url);
                else {
                    try { startActivity(new Intent(Intent.ACTION_VIEW, Uri.parse(url))); }
                    catch (Exception exc) { Toast.makeText(MainActivity.this, "无法打开下载链接", Toast.LENGTH_SHORT).show(); }
                }
            });
        }

        @JavascriptInterface
        public String getFlavor() { return BuildConfig.FLAVOR; }

        @JavascriptInterface
        public int getVersionCode() {
            try { return getPackageManager().getPackageInfo(getPackageName(), 0).versionCode; }
            catch (Exception exc) { return 0; }
        }

        @JavascriptInterface
        public String getVersionName() {
            try { return getPackageManager().getPackageInfo(getPackageName(), 0).versionName; }
            catch (Exception exc) { return ""; }
        }
    }

    private void injectAssistUi() {
        String js = """
                (function(){
                  if(document.getElementById('shizhi-native-tools'))return;
                  var flavor=ShizhiNative.getFlavor();
                  var current=ShizhiNative.getVersionCode();
                  var own=flavor==='device'?'shizhi-device.apk':'shizhi-cloud.apk';
                  var other=flavor==='device'?'shizhi-cloud.apk':'shizhi-device.apk';
                  function message(text){
                    var old=document.getElementById('shizhi-native-msg');
                    if(old)old.remove();
                    var m=document.createElement('div');m.id='shizhi-native-msg';m.textContent=text;
                    m.style.cssText='position:fixed;left:12px;right:12px;top:62px;z-index:2147483647;padding:10px 14px;border-radius:10px;background:#17233d;color:#e5efff;font-size:14px;font-weight:700;box-shadow:0 4px 18px rgba(0,0,0,.4)';
                    document.body.appendChild(m);setTimeout(function(){if(m.parentNode)m.remove();},5000);
                  }
                  function relabel(){
                    var nodes=document.querySelectorAll('a[href],button');
                    for(var i=0;i<nodes.length;i++){
                      var el=nodes[i],h=el.href||'',t=el.textContent||'';
                      var isDevice=t.indexOf('设备版 APK')>=0||h.indexOf('shizhi-device.apk')>=0;
                      var isCloud=t.indexOf('云版 APK')>=0||h.indexOf('shizhi-cloud.apk')>=0;
                      if(!isDevice&&!isCloud)continue;
                      var next='';
                      if(isDevice)next=flavor==='device'?'⬆ 更新设备版 APK（离线）':'下载设备版 APK（离线）';
                      else next=flavor==='cloud'?'⬆ 更新云版 APK（可填服务器）':'下载云版 APK（可填服务器）';
                      if(el.textContent!==next)el.textContent=next;
                    }
                  }
                  function showUpdate(info){
                    if(document.getElementById('shizhi-update-announcement'))return;
                    var slot=document.getElementById('shizhi-update-announcement-slot');
                    if(!slot){slot=document.createElement('div');slot.id='shizhi-update-announcement-slot';slot.style.cssText='position:sticky;top:0;left:0;right:0;z-index:2147483647;width:100%;';document.body.insertBefore(slot,document.body.firstChild);}
                    var bar=document.createElement('section');bar.id='shizhi-update-announcement';
                    bar.style.cssText='width:100%;box-sizing:border-box;padding:14px 16px;background:#facc15;color:#2b2100;border-bottom:3px solid #a16207;font-size:14px;line-height:1.6;box-shadow:0 4px 16px rgba(0,0,0,.35);';
                    var title=document.createElement('div');title.textContent='📢 更新公告 · v'+info.versionName+' 已发布（当前 v'+ShizhiNative.getVersionName()+'）';title.style.cssText='font-size:16px;font-weight:900;margin-bottom:4px;';
                    var note=document.createElement('div');note.textContent=info.notes||'发现新版本，请更新。';note.style.cssText='margin-bottom:8px;';
                    var row=document.createElement('div');row.style.cssText='display:flex;gap:8px;flex-wrap:wrap;align-items:center;';
                    var btn=document.createElement('button');btn.textContent='⬆ 更新'+(flavor==='device'?'设备版':'云版')+' APK';btn.style.cssText='padding:8px 12px;border-radius:8px;border:1px solid #713f12;background:#713f12;color:#fff;font-weight:800;';
                    btn.onclick=function(){var item=info[flavor];if(item&&item.url)ShizhiNative.downloadApk(item.url);};
                    var close=document.createElement('button');close.textContent='关闭公告';close.style.cssText='padding:6px 10px;border-radius:8px;border:1px solid #713f12;background:transparent;color:#2b2100;font-weight:700;';
                    close.onclick=function(){slot.remove();};
                    row.appendChild(btn);row.appendChild(close);bar.appendChild(title);bar.appendChild(note);bar.appendChild(row);slot.appendChild(bar);
                  }
                  function checkUpdate(manual){
                    fetch('https://luo-yun-yan.github.io/acquire-knowledge/web/downloads/latest.json?ts='+Date.now(),{cache:'no-store'})
                      .then(function(r){if(!r.ok)throw new Error('http');return r.json();})
                      .then(function(info){
                        if(info.versionCode>current)showUpdate(info);
                        else if(manual)message('检查完成：当前 v'+ShizhiNative.getVersionName()+'，已是最新版本。');
                      }).catch(function(){if(manual)message('检查更新失败，请检查网络后重试。');});
                  }
                  var box=document.createElement('div');box.id='shizhi-native-tools';
                  box.style.cssText='position:fixed;right:12px;bottom:88px;z-index:2147483647;display:flex;flex-direction:column;gap:8px';
                  function add(label,fn){var b=document.createElement('button');b.textContent=label;b.style.cssText='padding:10px 12px;border-radius:10px;border:1px solid #60a5fa;background:#17233d;color:#e5efff;font-weight:700';b.onclick=fn;box.appendChild(b);}
                  add('🪟 原生悬浮窗',function(){ShizhiNative.requestOverlay();});
                  add('📝 悬浮记录',function(){ShizhiNative.openNotes();});
                  add('🔄 检查更新',function(){checkUpdate(true);});
                  document.body.appendChild(box);
                  relabel();setInterval(relabel,1200);setTimeout(function(){checkUpdate(false);},1500);
                  document.addEventListener('click',function(e){
                    var a=e.target.closest&&e.target.closest('a');
                    if(a&&a.href){
                      if(a.href.indexOf('.apk')>=0){e.preventDefault();e.stopPropagation();ShizhiNative.downloadApk(a.href);}
                      if(a.href.indexOf('float=1')>=0){e.preventDefault();e.stopPropagation();ShizhiNative.requestOverlay();}
                    }
                    var btn=e.target.closest&&e.target.closest('button');
                    if(btn){var txt=btn.textContent||'';if(txt.indexOf('APK')>=0&&(txt.indexOf('设备版')>=0||txt.indexOf('云版')>=0)){e.preventDefault();e.stopPropagation();ShizhiNative.downloadApk(txt.indexOf('设备版')>=0?'https://luo-yun-yan.github.io/acquire-knowledge/web/downloads/shizhi-device.apk':'https://luo-yun-yan.github.io/acquire-knowledge/web/downloads/shizhi-cloud.apk');}}
                  },true);
                })();
                """;
        webView.evaluateJavascript(js, null);
    }

    private void requestOverlay() {
        if (Build.VERSION.SDK_INT >= 23 && !Settings.canDrawOverlays(this)) {
            overlayReturnPending = true;
            try {
                startActivity(new Intent(Settings.ACTION_MANAGE_OVERLAY_PERMISSION, Uri.parse("package:" + getPackageName())));
                Toast.makeText(this, "请打开「允许显示在其他应用上层」，返回后自动开启悬浮窗。", Toast.LENGTH_LONG).show();
            } catch (Exception exc) {
                Toast.makeText(this, "无法打开悬浮窗权限设置，请手动在系统设置里授权。", Toast.LENGTH_LONG).show();
            }
            return;
        }
        ensureNotificationThenStartOverlay();
    }

    private void ensureNotificationThenStartOverlay() {
        if (Build.VERSION.SDK_INT >= 33 && checkSelfPermission(Manifest.permission.POST_NOTIFICATIONS) != PackageManager.PERMISSION_GRANTED) {
            pendingOverlayAfterNotification = true;
            requestPermissions(new String[]{Manifest.permission.POST_NOTIFICATIONS}, NOTIFICATION_REQUEST);
            return;
        }
        startOverlayService();
    }

    private void startOverlayService() {
        Intent intent = new Intent(this, FloatingWindowService.class).setAction(FloatingWindowService.ACTION_START);
        if (Build.VERSION.SDK_INT >= 26) startForegroundService(intent);
        else startService(intent);
    }

    private void requestApkDownload(String url) {
        if (url == null || !(url.startsWith(APK_PREFIX) || url.startsWith("https://github.com/Luo-Yun-Yan/acquire-knowledge/"))) {
            Toast.makeText(this, "这个下载链接不在允许的官方地址内。", Toast.LENGTH_SHORT).show();
            return;
        }
        if (Build.VERSION.SDK_INT >= 33 && checkSelfPermission(Manifest.permission.POST_NOTIFICATIONS) != PackageManager.PERMISSION_GRANTED) {
            pendingDownloadUrl = url;
            requestPermissions(new String[]{Manifest.permission.POST_NOTIFICATIONS}, NOTIFICATION_REQUEST);
            return;
        }
        startApkDownload(url);
    }

    private void startApkDownload(String url) {
        try {
            DownloadManager.Request request = new DownloadManager.Request(Uri.parse(url));
            request.setMimeType("application/vnd.android.package-archive");
            request.setTitle("拾知 APK");
            request.setDescription("正在下载安装包…");
            request.setNotificationVisibility(DownloadManager.Request.VISIBILITY_VISIBLE_NOTIFY_COMPLETED);
            String name = "shizhi-update-" + System.currentTimeMillis() + ".apk";
            request.setDestinationInExternalFilesDir(this, Environment.DIRECTORY_DOWNLOADS, name);
            lastDownloadId = downloadManager.enqueue(request);
            Toast.makeText(this, "开始下载，完成后会提示安装。", Toast.LENGTH_LONG).show();
        } catch (Exception exc) {
            Toast.makeText(this, "下载失败：" + exc.getMessage() + "（可改用浏览器打开下载链接）", Toast.LENGTH_LONG).show();
        }
    }

    private void finishDownload(long id) {
        try {
            DownloadManager.Query query = new DownloadManager.Query().setFilterById(id);
            Cursor cursor = downloadManager.query(query);
            if (cursor == null) return;
            try {
                if (!cursor.moveToFirst()) return;
                int status = cursor.getInt(cursor.getColumnIndexOrThrow(DownloadManager.COLUMN_STATUS));
                if (status != DownloadManager.STATUS_SUCCESSFUL) {
                    Toast.makeText(this, "下载未完成，请检查网络后重试。", Toast.LENGTH_LONG).show();
                    return;
                }
                String local = cursor.getString(cursor.getColumnIndexOrThrow(DownloadManager.COLUMN_LOCAL_URI));
                File apk = new File(Uri.parse(local).getPath());
                Uri apkUri = FileProvider.getUriForFile(this, getPackageName() + ".fileprovider", apk);
                installApk(apkUri);
            } finally { cursor.close(); }
        } catch (Exception exc) {
            Toast.makeText(this, "安装包已下载但无法启动安装：" + exc.getClass().getSimpleName(), Toast.LENGTH_LONG).show();
        }
    }

    private void installApk(Uri apkUri) {
        if (Build.VERSION.SDK_INT >= 26 && !getPackageManager().canRequestPackageInstalls()) {
            pendingInstallUri = apkUri;
            try {
                startActivity(new Intent(Settings.ACTION_MANAGE_UNKNOWN_APP_SOURCES, Uri.parse("package:" + getPackageName())));
                Toast.makeText(this, "请在系统设置里允许本应用安装未知应用，返回后继续安装。", Toast.LENGTH_LONG).show();
            } catch (Exception exc) {
                Toast.makeText(this, "无法打开安装权限设置。", Toast.LENGTH_LONG).show();
            }
            return;
        }
        Intent intent = new Intent(Intent.ACTION_VIEW);
        intent.setDataAndType(apkUri, "application/vnd.android.package-archive");
        intent.addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION | Intent.FLAG_ACTIVITY_NEW_TASK);
        startActivity(intent);
    }

    @Override
    public void onRequestPermissionsResult(int requestCode, String[] permissions, int[] grantResults) {
        super.onRequestPermissionsResult(requestCode, permissions, grantResults);
        if (requestCode == NOTIFICATION_REQUEST) {
            boolean granted = grantResults.length > 0 && grantResults[0] == PackageManager.PERMISSION_GRANTED;
            if (!granted) Toast.makeText(this, "未允许通知，下载/悬浮窗仍会继续，但可能看不到通知。", Toast.LENGTH_LONG).show();
            if (pendingOverlayAfterNotification) {
                pendingOverlayAfterNotification = false;
                startOverlayService();
            }
            if (pendingDownloadUrl != null) {
                String url = pendingDownloadUrl;
                pendingDownloadUrl = null;
                startApkDownload(url);
            }
        }
    }

    @Override
    protected void onResume() {
        super.onResume();
        if (overlayReturnPending && Settings.canDrawOverlays(this)) {
            overlayReturnPending = false;
            ensureNotificationThenStartOverlay();
        }
        if (pendingInstallUri != null && (Build.VERSION.SDK_INT < 26 || getPackageManager().canRequestPackageInstalls())) {
            Uri uri = pendingInstallUri;
            pendingInstallUri = null;
            installApk(uri);
        }
    }

    @Override
    protected void onActivityResult(int requestCode, int resultCode, Intent data) {
        if (requestCode != FILE_CHOOSER_REQUEST) {
            super.onActivityResult(requestCode, resultCode, data);
            return;
        }
        if (pendingFileCallback == null) return;
        Uri[] result = null;
        if (resultCode == Activity.RESULT_OK && data != null) {
            if (data.getClipData() != null) {
                ArrayList<Uri> uris = new ArrayList<>();
                for (int i = 0; i < data.getClipData().getItemCount(); i++) uris.add(data.getClipData().getItemAt(i).getUri());
                result = uris.toArray(new Uri[0]);
            } else if (data.getData() != null) result = new Uri[]{data.getData()};
        }
        pendingFileCallback.onReceiveValue(result);
        pendingFileCallback = null;
    }

    @Override
    protected void onDestroy() {
        try { unregisterReceiver(downloadReceiver); } catch (Exception ignored) {}
        super.onDestroy();
    }

    @Override
    public void onBackPressed() {
        if (webView != null && webView.canGoBack()) webView.goBack();
        else super.onBackPressed();
    }
}
