package uz.sesmetin;

import android.app.Activity;
import android.content.ClipData;
import android.content.ClipboardManager;
import android.content.ContentValues;
import android.content.Context;
import android.content.Intent;
import android.net.Uri;
import android.os.Build;
import android.os.Bundle;
import android.provider.MediaStore;
import android.webkit.JavascriptInterface;
import android.webkit.WebChromeClient;
import android.webkit.WebResourceRequest;
import android.webkit.WebResourceResponse;
import android.webkit.WebSettings;
import android.webkit.WebView;
import android.webkit.WebViewClient;
import android.widget.Toast;

import androidx.webkit.WebViewAssetLoader;

import org.json.JSONObject;

import java.io.File;
import java.io.FileOutputStream;
import java.io.OutputStream;
import java.nio.charset.StandardCharsets;

public class MainActivity extends Activity {
    private static final String ADRES = "https://appassets.androidplatform.net/assets/index.html";
    private WebView web;
    private String bekleyenLink = null;
    private boolean sayfaHazir = false;

    @Override
    protected void onCreate(Bundle kayit) {
        super.onCreate(kayit);
        getWindow().setStatusBarColor(0xFF0F7A5C);

        final WebViewAssetLoader yukleyici = new WebViewAssetLoader.Builder()
                .addPathHandler("/assets/", new WebViewAssetLoader.AssetsPathHandler(this))
                .build();

        web = new WebView(this);
        setContentView(web);

        WebSettings s = web.getSettings();
        s.setJavaScriptEnabled(true);
        s.setDomStorageEnabled(true);
        s.setMediaPlaybackRequiresUserGesture(false);
        s.setAllowFileAccess(false);
        s.setAllowContentAccess(false);

        web.setWebViewClient(new WebViewClient() {
            @Override
            public WebResourceResponse shouldInterceptRequest(WebView v, WebResourceRequest r) {
                return yukleyici.shouldInterceptRequest(r.getUrl());
            }

            @Override
            public boolean shouldOverrideUrlLoading(WebView v, WebResourceRequest r) {
                Uri u = r.getUrl();
                if ("appassets.androidplatform.net".equals(u.getHost())) return false;
                disAc(u.toString());
                return true;
            }

            @Override
            public void onPageFinished(WebView v, String url) {
                sayfaHazir = true;
                linkGonder();
            }
        });
        web.setWebChromeClient(new WebChromeClient()); // confirm() pencereleri için
        web.addJavascriptInterface(new Kopru(), "Android");

        paylasimiAl(getIntent());
        if (kayit != null) web.restoreState(kayit);
        else web.loadUrl(ADRES);
    }

    @Override
    protected void onNewIntent(Intent intent) {
        super.onNewIntent(intent);
        paylasimiAl(intent);
        linkGonder();
    }

    /** Başka uygulamadan "Paylaş → Ses Metin" ile gelen link */
    private void paylasimiAl(Intent i) {
        if (i != null && Intent.ACTION_SEND.equals(i.getAction())) {
            String t = i.getStringExtra(Intent.EXTRA_TEXT);
            if (t != null && !t.trim().isEmpty()) bekleyenLink = t.trim();
        }
    }

    private void linkGonder() {
        if (!sayfaHazir || bekleyenLink == null) return;
        String js = "window.paylasilanLink && window.paylasilanLink(" + JSONObject.quote(bekleyenLink) + ")";
        bekleyenLink = null;
        web.evaluateJavascript(js, null);
    }

    @Override
    protected void onSaveInstanceState(Bundle d) {
        super.onSaveInstanceState(d);
        web.saveState(d);
    }

    @Override
    @SuppressWarnings("deprecation")
    public void onBackPressed() {
        web.evaluateJavascript("window.geri ? window.geri() : false", v -> {
            if (!"true".equals(v)) finish();
        });
    }

    private void disAc(String url) {
        try {
            startActivity(new Intent(Intent.ACTION_VIEW, Uri.parse(url)));
        } catch (Exception e) {
            Toast.makeText(this, "Açılamadı", Toast.LENGTH_SHORT).show();
        }
    }

    /** Sayfadaki JavaScript'in çağırdığı telefon özellikleri (window.Android) */
    private class Kopru {
        @JavascriptInterface
        public String pano() {
            ClipboardManager c = (ClipboardManager) getSystemService(Context.CLIPBOARD_SERVICE);
            if (c == null || !c.hasPrimaryClip() || c.getPrimaryClip().getItemCount() == 0) return "";
            CharSequence t = c.getPrimaryClip().getItemAt(0).coerceToText(MainActivity.this);
            return t == null ? "" : t.toString();
        }

        @JavascriptInterface
        public void kopyala(String metin) {
            ClipboardManager c = (ClipboardManager) getSystemService(Context.CLIPBOARD_SERVICE);
            if (c != null) c.setPrimaryClip(ClipData.newPlainText("metin", metin));
        }

        @JavascriptInterface
        public void paylas(String baslik, String metin) {
            Intent i = new Intent(Intent.ACTION_SEND);
            i.setType("text/plain");
            i.putExtra(Intent.EXTRA_SUBJECT, baslik);
            i.putExtra(Intent.EXTRA_TEXT, metin);
            startActivity(Intent.createChooser(i, "Paylaş"));
        }

        @JavascriptInterface
        public String kaydet(String ad, String metin) {
            byte[] veri = metin.getBytes(StandardCharsets.UTF_8);
            try {
                if (Build.VERSION.SDK_INT >= 29) {
                    ContentValues cv = new ContentValues();
                    cv.put(MediaStore.Downloads.DISPLAY_NAME, ad);
                    cv.put(MediaStore.Downloads.MIME_TYPE, "text/plain");
                    cv.put(MediaStore.Downloads.RELATIVE_PATH, "Download/SesMetin");
                    Uri u = getContentResolver().insert(MediaStore.Downloads.EXTERNAL_CONTENT_URI, cv);
                    if (u == null) return "Kaydedilemedi";
                    try (OutputStream o = getContentResolver().openOutputStream(u)) { o.write(veri); }
                    return "İndirilenler/SesMetin klasörüne kaydedildi";
                } else {
                    File k = new File(getExternalFilesDir(null), "SesMetin");
                    k.mkdirs();
                    File f = new File(k, ad);
                    try (FileOutputStream o = new FileOutputStream(f)) { o.write(veri); }
                    return "Kaydedildi: " + f.getAbsolutePath();
                }
            } catch (Exception e) {
                return "Kaydedilemedi: " + e.getMessage();
            }
        }

        @JavascriptInterface
        public void disAc(String url) {
            runOnUiThread(() -> MainActivity.this.disAc(url));
        }
    }
}
