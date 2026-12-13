package uz.tilavet;

import android.app.Activity;
import android.app.DownloadManager;
import android.content.BroadcastReceiver;
import android.content.Context;
import android.content.Intent;
import android.content.IntentFilter;
import android.content.res.Configuration;
import android.net.Uri;
import android.os.Build;
import android.os.Bundle;
import android.os.Environment;
import android.webkit.JavascriptInterface;
import android.webkit.WebChromeClient;
import android.webkit.WebResourceRequest;
import android.webkit.WebResourceResponse;
import android.webkit.WebSettings;
import android.webkit.WebView;
import android.webkit.WebViewClient;

import androidx.webkit.WebViewAssetLoader;

import org.json.JSONObject;

/** Tilavet Video: sayfa assets/index.html'de; telefon özellikleri window.Android köprüsüyle */
public class MainActivity extends Activity {
    private static final String ADRES = "https://appassets.androidplatform.net/assets/index.html";
    private WebView web;

    @Override
    protected void onCreate(Bundle kayit) {
        super.onCreate(kayit);
        getWindow().setStatusBarColor(0xFF34341A);

        final WebViewAssetLoader yukleyici = new WebViewAssetLoader.Builder()
                .addPathHandler("/assets/", new WebViewAssetLoader.AssetsPathHandler(this))
                .build();

        web = new WebView(this);
        web.setBackgroundColor(koyuMu() ? 0xFF16140F : 0xFFFFF4E8);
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
        });
        web.setWebChromeClient(new WebChromeClient());
        web.addJavascriptInterface(new Kopru(), "Android");

        // İndirme bitince sayfaya haber ver
        IntentFilter f = new IntentFilter(DownloadManager.ACTION_DOWNLOAD_COMPLETE);
        BroadcastReceiver alici = new BroadcastReceiver() {
            @Override
            public void onReceive(Context c, Intent i) {
                long no = i.getLongExtra(DownloadManager.EXTRA_DOWNLOAD_ID, -1);
                js("window.indirmeBitti && window.indirmeBitti(" + no + ")");
            }
        };
        if (Build.VERSION.SDK_INT >= 33) registerReceiver(alici, f, Context.RECEIVER_EXPORTED);
        else registerReceiver(alici, f);

        if (kayit != null) web.restoreState(kayit);
        else web.loadUrl(ADRES);
    }

    private void js(String kod) {
        runOnUiThread(() -> web.evaluateJavascript(kod, null));
    }

    private boolean koyuMu() {
        return (getResources().getConfiguration().uiMode & Configuration.UI_MODE_NIGHT_MASK) == Configuration.UI_MODE_NIGHT_YES;
    }

    @Override
    public void onConfigurationChanged(Configuration c) {
        super.onConfigurationChanged(c);
        js("window.temaUygula && window.temaUygula()");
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
            js("window.toast && window.toast('Açılamadı')");
        }
    }

    private class Kopru {
        @JavascriptInterface
        public boolean sistemKoyu() { return koyuMu(); }

        @JavascriptInterface
        public void ac(String url) { disAc(url); }

        /** MP4'ü telefonun Movies/Tilavet klasörüne indirir; indirme numarasını döndürür */
        @JavascriptInterface
        public long indir(String url, String ad) {
            try {
                DownloadManager dm = (DownloadManager) getSystemService(DOWNLOAD_SERVICE);
                DownloadManager.Request r = new DownloadManager.Request(Uri.parse(url));
                r.setTitle(ad);
                r.setMimeType("video/mp4");
                r.setNotificationVisibility(DownloadManager.Request.VISIBILITY_VISIBLE_NOTIFY_COMPLETED);
                r.setDestinationInExternalPublicDir(Environment.DIRECTORY_MOVIES, "Tilavet/" + ad);
                r.allowScanningByMediaScanner();
                return dm.enqueue(r);
            } catch (Exception e) {
                js("window.toast && window.toast(" + JSONObject.quote("İndirilemedi: " + e.getMessage()) + ")");
                return -1;
            }
        }

        /** Videonun linkini başka uygulamayla paylaş */
        @JavascriptInterface
        public void paylas(String baslik, String metin) {
            Intent i = new Intent(Intent.ACTION_SEND);
            i.setType("text/plain");
            i.putExtra(Intent.EXTRA_SUBJECT, baslik);
            i.putExtra(Intent.EXTRA_TEXT, metin);
            startActivity(Intent.createChooser(i, baslik));
        }
    }
}
