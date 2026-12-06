package uz.sesmetin;

import android.content.ContentResolver;
import android.database.Cursor;
import android.media.MediaMetadataRetriever;
import android.net.Uri;
import android.provider.OpenableColumns;

import org.json.JSONArray;
import org.json.JSONObject;

import java.io.ByteArrayOutputStream;
import java.io.InputStream;
import java.io.OutputStream;
import java.net.HttpURLConnection;
import java.net.URL;
import java.net.URLEncoder;
import java.nio.charset.StandardCharsets;

/**
 * Telefondan seçilen ses/video dosyalarını GitHub deposunun "yuklemeler" Release'ine yükler.
 * Release dosyaları 2 GB'a kadar olabilir; yüklenen dosyanın linki çeviri listesine eklenir.
 */
class Yukleyici {
    interface Dinleyici {
        void ilerleme(int sira, int yuzde);
        void bitti(int sira, String url);
        void hata(int sira, String mesaj);
        void hepsiBitti();
    }

    private static final String API = "https://api.github.com";

    /** Seçilen dosyanın adı, boyutu, süresi (sn) ve türü. */
    static JSONObject bilgi(ContentResolver cr, Uri uri, android.content.Context ctx) {
        JSONObject o = new JSONObject();
        try {
            o.put("uri", uri.toString());
            String ad = "dosya";
            long boyut = 0;
            try (Cursor c = cr.query(uri, null, null, null, null)) {
                if (c != null && c.moveToFirst()) {
                    int i = c.getColumnIndex(OpenableColumns.DISPLAY_NAME);
                    int j = c.getColumnIndex(OpenableColumns.SIZE);
                    if (i >= 0) ad = c.getString(i);
                    if (j >= 0) boyut = c.getLong(j);
                }
            }
            o.put("ad", ad);
            o.put("boyut", boyut);
            String mime = cr.getType(uri);
            o.put("mime", mime == null ? "application/octet-stream" : mime);
            o.put("tur", mime != null && mime.startsWith("video/") ? "video" : "ses");
            MediaMetadataRetriever m = new MediaMetadataRetriever();
            try {
                m.setDataSource(ctx, uri);
                String ms = m.extractMetadata(MediaMetadataRetriever.METADATA_KEY_DURATION);
                if (ms != null) o.put("sure", Long.parseLong(ms) / 1000);
            } catch (Exception ignored) {
            } finally {
                try { m.release(); } catch (Exception ignored) { }
            }
        } catch (Exception ignored) { }
        return o;
    }

    private static String oku(InputStream in) throws Exception {
        if (in == null) return "";
        ByteArrayOutputStream b = new ByteArrayOutputStream();
        byte[] t = new byte[8192];
        int n;
        while ((n = in.read(t)) > 0) b.write(t, 0, n);
        return b.toString("UTF-8");
    }

    private static HttpURLConnection baglan(String url, String yontem, String token) throws Exception {
        HttpURLConnection c = (HttpURLConnection) new URL(url).openConnection();
        c.setRequestMethod(yontem);
        c.setRequestProperty("Authorization", "Bearer " + token);
        c.setRequestProperty("Accept", "application/vnd.github+json");
        c.setRequestProperty("X-GitHub-Api-Version", "2022-11-28");
        c.setConnectTimeout(30000);
        c.setReadTimeout(120000);
        return c;
    }

    /** "yuklemeler" Release'inin yükleme adresini döndürür; yoksa oluşturur. */
    private static String yuklemeAdresi(String depo, String token) throws Exception {
        HttpURLConnection c = baglan(API + "/repos/" + depo + "/releases/tags/yuklemeler", "GET", token);
        int kod = c.getResponseCode();
        String govde;
        if (kod == 404) {
            c.disconnect();
            c = baglan(API + "/repos/" + depo + "/releases", "POST", token);
            c.setDoOutput(true);
            c.setRequestProperty("Content-Type", "application/json");
            JSONObject r = new JSONObject();
            r.put("tag_name", "yuklemeler");
            r.put("name", "Yüklemeler");
            r.put("body", "Uygulamadan yüklenen ses ve video dosyaları (çeviri için).");
            try (OutputStream o = c.getOutputStream()) { o.write(r.toString().getBytes(StandardCharsets.UTF_8)); }
            kod = c.getResponseCode();
        }
        govde = oku(kod < 400 ? c.getInputStream() : c.getErrorStream());
        c.disconnect();
        if (kod >= 400) throw new Exception("Release açılamadı (" + kod + "): " + govde);
        return new JSONObject(govde).getString("upload_url").replaceAll("\\{.*\\}$", "");
    }

    /** ayar: {sahip, depo, anahtar, dosyalar:[{sira, uri, ad, mime, boyut}]} */
    static void yukle(android.content.Context ctx, String ayarJson, Dinleyici d) {
        new Thread(() -> {
            try {
                JSONObject ayar = new JSONObject(ayarJson);
                String depo = ayar.getString("sahip") + "/" + ayar.getString("depo");
                String token = ayar.getString("anahtar");
                String adres = yuklemeAdresi(depo, token);
                JSONArray dosyalar = ayar.getJSONArray("dosyalar");
                for (int k = 0; k < dosyalar.length(); k++) {
                    JSONObject f = dosyalar.getJSONObject(k);
                    int sira = f.getInt("sira");
                    try {
                        String ad = f.optString("ad", "dosya");
                        String uzanti = ad.contains(".") ? ad.substring(ad.lastIndexOf('.')).toLowerCase().replaceAll("[^.a-z0-9]", "") : "";
                        String varlik = "ses_" + System.currentTimeMillis() + "_" + sira + uzanti;
                        long boyut = f.optLong("boyut", -1);
                        HttpURLConnection c = baglan(adres + "?name=" + URLEncoder.encode(varlik, "UTF-8"), "POST", token);
                        c.setDoOutput(true);
                        c.setRequestProperty("Content-Type", f.optString("mime", "application/octet-stream"));
                        c.setReadTimeout(600000);
                        if (boyut > 0) c.setFixedLengthStreamingMode(boyut); else c.setChunkedStreamingMode(1 << 16);
                        long giden = 0;
                        int sonYuzde = -1;
                        try (InputStream in = ctx.getContentResolver().openInputStream(Uri.parse(f.getString("uri")));
                             OutputStream o = c.getOutputStream()) {
                            byte[] t = new byte[1 << 16];
                            int n;
                            while ((n = in.read(t)) > 0) {
                                o.write(t, 0, n);
                                giden += n;
                                int y = boyut > 0 ? (int) (giden * 100 / boyut) : 0;
                                if (y != sonYuzde) { sonYuzde = y; d.ilerleme(sira, y); }
                            }
                        }
                        int kod = c.getResponseCode();
                        String govde = oku(kod < 400 ? c.getInputStream() : c.getErrorStream());
                        c.disconnect();
                        if (kod >= 400) throw new Exception("GitHub " + kod + ": " + govde);
                        d.bitti(sira, new JSONObject(govde).getString("browser_download_url"));
                    } catch (Exception e) {
                        d.hata(sira, String.valueOf(e.getMessage()));
                    }
                }
            } catch (Exception e) {
                d.hata(-1, String.valueOf(e.getMessage()));
            }
            d.hepsiBitti();
        }).start();
    }
}
