# Ses Metin

Hocaların ses kayıtlarını (Türkçe / Özbekçe) metne çevirir.
**Giriş:** sesler Telegram botuna gönderilir. **Çıkış:** metinler Android uygulamasında okunur, aranır, sesle birlikte dinlenir.
Çeviri GitHub'da yapılır; bot sadece kısa "metin hazır" bildirimi gönderir.

## Kurulum (bir kere)
1. **@BotFather** → `/newbot` → bot anahtarını alın.
2. **my.telegram.org** → API development tools → **api_id** ve **api_hash** alın (büyük ses dosyaları için gerekli).
3. Bu depo → Settings → Secrets and variables → Actions → New repository secret:
   - `TG_BOT_TOKEN` — bot anahtarı
   - `TG_API_ID`, `TG_API_HASH`
   - `TG_SAHIP` — sizin Telegram kullanıcı numaranız (bota /start yazınca söyler). Başkaları botu kullanamaz.
4. Actions sekmesinde iş akışları kapalıysa açın.

## Kullanım (bota yazılır)
- `hoca: Ahmet Hoca` → bundan sonraki sesler bu hocaya
- `tr` / `uz` / `oto` → dil
- Sesleri toplu iletin (ses, sesli mesaj, video, mp3) ya da link atın
- `/durum` → kaç ses bitti, kaç tane sırada
- `/ara sabır` → bütün metinlerde arar, dakika:saniye ile
- `/liste` → hocalar ve kayıt sayıları

Bot mesajlara 5 dakikada bir bakar (GitHub bazen geciktirebilir).
Çevrilemeyen sesler bota ❌ ile bildirilir; tekrar denemek için sesi yeniden iletin.

## Doğruluk
- Varsayılan model **large-v3** (en doğru, yavaş): 1 saatlik ses yaklaşık 1–2,5 saat sürer. 2,5 saatten uzun seslerde GitHub'ın 6 saat sınırı yüzünden otomatik olarak large-v3-turbo kullanılır.
- **Ayetler:** konuşmadaki Arapça okuyuş bulunur, Arapça olarak yeniden çevrilir ve Kur'an metniyle eşleştirilir. Bulunursa yerine harekeli gerçek ayet metni, sure:ayet ve meal (Türkçe: Diyanet, Özbekçe: Muhammad Sodiq) yazılır:
  `📖 [12:40] ﴿...﴾ (Bakara 2:153)` + `Meal: ...`
- Kur'an'dan olmayan Arapça (dua, hadis) Arapça harflerle ayrı satıra yazılır.
- Kur'an metni: api.alquran.cloud (Tanzil).

## Android uygulaması (okuyucu)
- Kütüphane (hoca hoca, yeni gelen metinler rozetli), Ara (dakika:saniye ile), Durum (sıradaki sesler)
- Okuyucu: ayetler harekeli, sağdan sola, sure:ayet ve mealiyle ayrı kutuda; dinlerken okunan cümle vurgulanır
- Public depoda anahtar gerekmez (Ayarlar: kullanıcı adı + depo adı)
- Derleme sadece elle: Actions → **APK Derle** → Run workflow; APK, Releases → **apk** altına konur

## Dosyalar
- `linkler.txt` → sıradaki sesler (bot doldurur)
- `metinler/` → çıkan metinler: .txt, .srt (zamanlı), .json
- Release **sesler** → sıkıştırılmış ses kopyaları
- Elle çeviri: Actions → **Sesleri Metne Çevir** → Run workflow (model seçilebilir; varsayılan large-v3)
