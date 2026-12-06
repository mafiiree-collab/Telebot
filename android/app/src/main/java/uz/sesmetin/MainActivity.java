package uz.sesmetin;

import android.app.Activity;
import android.content.ClipData;
import android.content.ClipboardManager;
import android.content.ContentValues;
import android.content.Context;
import android.content.Intent;
import android.content.res.Configuration;
import android.graphics.Color;
import android.view.View;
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

import androidx.webkit.WebViewAssetLoader;

import org.json.JSONArray;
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
    private static final int DOSYA_SEC = 42;

    @Override
    protected void onCreate(Bundle kayit) {
        super.onCreate(kayit);
        getWindow().setStatusBarColor(sistemKoyuMu() ? 0xFF1C3A30 : 0xFF0F7A5C);

        final WebViewAssetLoader yukleyici = new WebViewAssetLoader.Builder()
                .addPathHandler("/assets/", new WebViewAssetLoader.AssetsPathHandler(this))
                .build();

        web = new WebView(this);
        web.setBackgroundColor(sistemKoyuMu() ? 0xFF0F1513 : 0xFFF4F6F5); // açılışta beyaz parlama olmasın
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

    /** Dosya seçiciden dönen ses/videoları sayfaya bildir */
    @Override
    protected void onActivityResult(int istek, int sonuc, Intent veri) {
        super.onActivityResult(istek, sonuc, veri);
        if (istek != DOSYA_SEC) return;
        JSONArray liste = new JSONArray();
        if (sonuc == RESULT_OK && veri != null) {
            java.util.List<Uri> uriler = new java.util.ArrayList<>();
            if (veri.getClipData() != null) {
                for (int i = 0; i < veri.getClipData().getItemCount(); i++) uriler.add(veri.getClipData().getItemAt(i).getUri());
            } else if (veri.getData() != null) {
                uriler.add(veri.getData());
            }
            for (Uri u : uriler) {
                try { getContentResolver().takePersistableUriPermission(u, Intent.FLAG_GRANT_READ_URI_PERMISSION); } catch (Exception ignored) { }
                liste.put(Yukleyici.bilgi(getContentResolver(), u, this));
            }
        }
        js("window.dosyalarSecildi && window.dosyalarSecildi(" + liste + ")");
    }

    private void js(String kod) {
        runOnUiThread(() -> web.evaluateJavascript(kod, null));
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

    private boolean sistemKoyuMu() {
        return (getResources().getConfiguration().uiMode & Configuration.UI_MODE_NIGHT_MASK) == Configuration.UI_MODE_NIGHT_YES;
    }

    /** Telefonun koyu modu değişince sayfa temasını yenile (tema "Sistem" ise) */
    @Override
    public void onConfigurationChanged(Configuration c) {
        super.onConfigurationChanged(c);
        js("window.temaUygula && window.temaUygula()");
    }

    /** Uygulama içi bildirim (telefonun Toast penceresi yerine) */
    private void bildir(String mesaj) {
        js("window.toast && window.toast(" + JSONObject.quote(mesaj) + ")");
    }

    private void disAc(String url) {
        try {
            startActivity(new Intent(Intent.ACTION_VIEW, Uri.parse(url)));
        } catch (Exception e) {
            bildir("Açılamadı");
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

        /** İkili dosya (ZIP) kaydet: içerik base64 gelir; İndirilenler/SesMetin klasörüne yazılır */
        @JavascriptInterface
        public String kaydetB64(String ad, String b64, String mime) {
            try {
                byte[] veri = android.util.Base64.decode(b64, android.util.Base64.DEFAULT);
                if (Build.VERSION.SDK_INT >= 29) {
                    ContentValues cv = new ContentValues();
                    cv.put(MediaStore.Downloads.DISPLAY_NAME, ad);
                    cv.put(MediaStore.Downloads.MIME_TYPE, mime);
                    cv.put(MediaStore.Downloads.RELATIVE_PATH, "Download/SesMetin");
                    Uri u = getContentResolver().insert(MediaStore.Downloads.EXTERNAL_CONTENT_URI, cv);
                    if (u == null) return "Kaydedilemedi";
                    try (OutputStream o = getContentResolver().openOutputStream(u)) { o.write(veri); }
                    return "İndirilenler/SesMetin klasörüne kaydedildi: " + ad;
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
        public boolean sistemKoyu() {
            return sistemKoyuMu();
        }

        /** Durum çubuğu ve alt gezinme çubuğu renkleri temaya uysun */
        @JavascriptInterface
        public void durumCubugu(String ust, String alt, boolean koyuIkon) {
            runOnUiThread(() -> {
                try {
                    getWindow().setStatusBarColor(Color.parseColor(ust));
                    getWindow().setNavigationBarColor(Color.parseColor(alt));
                    web.setBackgroundColor(Color.parseColor(alt));
                    View d = getWindow().getDecorView();
                    int bayrak = d.getSystemUiVisibility();
                    if (Build.VERSION.SDK_INT >= 26) {
                        bayrak = koyuIkon ? (bayrak | View.SYSTEM_UI_FLAG_LIGHT_NAVIGATION_BAR) : (bayrak & ~View.SYSTEM_UI_FLAG_LIGHT_NAVIGATION_BAR);
                    }
                    d.setSystemUiVisibility(bayrak & ~View.SYSTEM_UI_FLAG_LIGHT_STATUS_BAR); // üst çubuk her zaman renkli, ikonlar beyaz
                } catch (Exception ignored) { }
            });
        }

        @JavascriptInterface
        public void dosyaSec() {
            runOnUiThread(() -> {
                Intent i = new Intent(Intent.ACTION_OPEN_DOCUMENT);
                i.addCategory(Intent.CATEGORY_OPENABLE);
                i.setType("*/*");
                i.putExtra(Intent.EXTRA_MIME_TYPES, new String[]{"audio/*", "video/*"});
                i.putExtra(Intent.EXTRA_ALLOW_MULTIPLE, true);
                i.addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION | Intent.FLAG_GRANT_PERSISTABLE_URI_PERMISSION);
                try {
                    startActivityForResult(i, DOSYA_SEC);
                } catch (Exception e) {
                    bildir("Dosya seçici açılamadı");
                }
            });
        }

        @JavascriptInterface
        public void yukle(String ayarJson) {
            Yukleyici.yukle(MainActivity.this, ayarJson, new Yukleyici.Dinleyici() {
                public void ilerleme(int sira, int yuzde) { js("window.yuklemeIlerleme && window.yuklemeIlerleme(" + sira + "," + yuzde + ")"); }
                public void bitti(int sira, String url) { js("window.yuklemeBitti && window.yuklemeBitti(" + sira + "," + JSONObject.quote(url) + ")"); }
                public void hata(int sira, String mesaj) { js("window.yuklemeHata && window.yuklemeHata(" + sira + "," + JSONObject.quote(mesaj) + ")"); }
                public void hepsiBitti() { js("window.yuklemeHepsi && window.yuklemeHepsi()"); }
            });
        }

        @JavascriptInterface
        public void disAc(String url) {
            runOnUiThread(() -> MainActivity.this.disAc(url));
        }
    }
}
