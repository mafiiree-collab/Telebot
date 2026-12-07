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

Bot mesajlara 5 dakikada bir bakar (GitHub bazen geciktirebilir). Gelen dosyalar **otomatik çevrilmez**:
uygulamada **Gelenler** ekranında görünür; istediklerinizi (tek tek ya da tümünü, en fazla 100) seçip modeli belirleyerek **Metne dönüştür**'e basarsınız.

## 6 saat kuralı ve canlı ilerleme
- Aynı anda 20 dosya çevrilir; her işin yüzdesi, aşaması ve süresi uygulamada canlı görünür (issue "Ses Metin – canlı ilerleme" üzerinden).
- GitHub bir işi en fazla 6 saat çalıştırır. İş **4 sa 50 dk**'da çeviriyi kendisi durdurur, o ana kadarkini `yarim/` klasörüne kaydeder ve **kaldığı yerden otomatik devam eder** (aynı modelle). 4,5 saati geçen işler uygulamada kırmızı görünür.
- **Durdur ve kaydet:** uygulamadan istediğiniz işi durdurabilirsiniz; o ana kadarki kısım kaydedilir, sonra seçip devam ettirirsiniz.
- Çevrilemeyenler "Hata" olarak görünür; seçip yeniden deneyebilirsiniz.

## Modeller
| Seçenek | Model | Not |
|---|---|---|
| large-v3 | OpenAI Whisper large-v3 | Genel, varsayılan; ayetleri en iyi tanır |
| oto | Dile göre: TR → BuzzASR Türkçe, UZ → BuzzASR Özbekçe | |
| buzz-tr / buzz-uz | BuzzASR (large-v3'ün dile özel ince ayarı, MIT) | İlk kullanımda CTranslate2'ye çevrilir (+10-15 dk), sonra önbellekten |
| large-v3-tr | oguzhangokboru/whisper-large-v3-tr (Apache-2.0) | Sadece Türkçe |
| omni-llm-1b / omni-ctc-1b | Meta Omnilingual ASR (Apache-2.0) | Deneysel; zaman bilgisi parça (≤30 sn) düzeyinde |
| large-v3-turbo, large-v2, medium, small | Whisper | Daha hızlı, daha hatalı |

Dile özel ve Omnilingual modellerde dil tespiti ve ayet bulma için ayrıca genel large-v3 kullanılır.

## Doğruluk
- Varsayılan model **large-v3** (en doğru, yavaş): 1 saatlik ses yaklaşık 1–2,5 saat sürer. 2,5 saatten uzun seslerde GitHub'ın 6 saat sınırı yüzünden otomatik olarak large-v3-turbo kullanılır.
- **Ayetler:** konuşmadaki Arapça okuyuş bulunur, Arapça olarak yeniden çevrilir ve Kur'an metniyle eşleştirilir. Bulunursa yerine harekeli gerçek ayet metni, sure:ayet ve meal (Türkçe: Diyanet, Özbekçe: Muhammad Sodiq) yazılır:
  `📖 [12:40] ﴿...﴾ (Bakara 2:153)` + `Meal: ...`
- Kur'an'dan olmayan Arapça (dua, hadis) Arapça harflerle ayrı satıra yazılır.
- Kur'an metni: api.alquran.cloud (Tanzil).

## Android uygulaması (okuyucu)
- Gelenler (Telegram'dan gelen dosyalar, seçip çevirme, canlı yüzde, durdurma); **＋ Ekle**: link yapıştırma ya da telefondan ses/video yükleme (Release 'yuklemeler', 2 GB'a kadar); başka uygulamadan Paylaş → Ses Metin, Kütüphane (hoca hoca, yeni metinler rozetli), Ara (dakika:saniye ile)
- Okuyucu: ayetler harekeli, sağdan sola, sure:ayet ve mealiyle ayrı kutuda; dinlerken okunan cümle vurgulanır
- Okumak için anahtar gerekmez; çeviri başlatmak/durdurmak için Ayarlar'a GitHub anahtarı (classic token: repo + workflow) girilir
- Uygulama dosyaları her değiştiğinde APK kendiliğinden derlenir (elle de: Actions → **APK Derle**); APK, Releases → **apk** altına konur

## Kütüphane düzeni
- Çevrilen metinler önce **Genel**'e düşer. **Seç** → **Taşı** ile topluca hoca ve kategoriye (Akaid, Fıkıh…) taşınır. Düzen `metinler/kutuphane.json` dosyasında tutulur.
- Hoca ve kategori ekleme / adını değiştirme / silme (silinen bölümün metinleri silinmez, üst bölüme döner).
- **ZIP olarak kaydet**: hocanın ya da kategorinin bütün metinleri klasörlü tek ZIP olarak telefona (İndirilenler/SesMetin) kaydedilir; biçim seçilebilir.
- Metin boyutları listede görünür.

## Sürümler, karşılaştırma, birleştirme
- Bitmiş bir metni **başka modelle çevir** (okuyucudan tek tek, Kütüphane'de **Seç** ile toplu): eski metin silinmez, `[kimlik~model]` adıyla yeni sürüm olur.
- Okuyucuda sürüm düğmeleri; **Karşılaştır**: iki sürüm aynı saniyeye göre alt alta, farklı kelimeler renkli, farklı kelime oranı.
- **Birleştir** (sadece elle): farklı kelimelerde hangi model daha eminse (Whisper kelime güven puanı) onunki seçilir; ikisinin de emin olmadığı yerler sarı işaretlenir. Sonuç `[kimlik~birlesik]` sürümü.
- **★ Ana sürüm yap**: arama ve dışa aktarma bu sürümü kullanır (`metinler/ana_surum.json`).

## Uzun sesleri bölme

Süresi bilinen (Telegram'dan ya da uygulamadan yüklenen) 40 dakikadan uzun sesler ~12 dakikalık parçalara bölünür. Sınırlar sessiz anlara denk getirilir. Parçalar ayrı GitHub işlerinde aynı anda çevrilir, kaydet adımında `scripts/parca_birlestir.py` ile tek metinde birleştirilir. Model penceresindeki "⚡ Uzun sesi parçalara böl" ile kapatılabilir. Elle parça sayısı vermek için: `id#4` ya da `id@model#4`.

## Yapay zekâ (açık kaynak, GitHub'da çalışır)

- **Ses temizleme (Demucs htdemucs):** Model seçme penceresindeki "🎧 Önce sesi temizle" açılırsa ses, metne çevrilmeden önce yankı, gürültü ve müzikten ayrılır. 1 saatlik ses için yaklaşık 40 dk ekler. Başka modelle çevirirken açılırsa ayrı bir sürüm olur (`id~large-v3+t`).
- **Özet ve kategori önerisi (Qwen3.5 4B, llama.cpp):** Çeviri bitince `zeka.yml` kendiliğinden başlar. Her metin için özet, ana maddeler, etiketler, kısa başlık ve kategori önerisi `zeka/ozet/<id>.json` dosyasına yazılır. Kategori yalnızca önerilir; taşımayı uygulamada "✨ Öneriyle taşı" ile siz yaparsınız.
- **Anlam araması (multilingual-e5-small):** Metin ~70 kelimelik parçalara bölünür, her parçanın anlam vektörü `zeka/anlam/<id>.bin` dosyasına yazılır. Uygulamada Ara › ✨ Anlam seçilince aynı model telefonda çalışır (ilk seferde ~120 MB indirilir) ve kelime geçmese de aynı konuyu anlatan yerler bulunur.
- Elle başlatmak için: Kütüphane › ✨ Yapay zekâ, ya da Actions › "Yapay Zekâ" › Run workflow.

## Dosyalar
- `linkler.txt` → sıradaki sesler (bot doldurur)
- `metinler/` → çıkan metinler: .txt, .srt (zamanlı), .json
- Release **sesler** → sıkıştırılmış ses kopyaları
- Elle çeviri: Actions → **Sesleri Metne Çevir** → Run workflow (model seçilebilir; varsayılan large-v3)
