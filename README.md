# Ses Metin Botu

Hocaların ses kayıtlarını (Türkçe / Özbekçe) Telegram botu üzerinden metne çevirir.
Çeviri GitHub'da yapılır; her sesin .txt metni bota geri gelir.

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

## Dosyalar
- `linkler.txt` → sıradaki sesler (bot doldurur)
- `metinler/` → çıkan metinler: .txt, .srt (zamanlı), .json
- Release **sesler** → sıkıştırılmış ses kopyaları
- Elle çeviri: Actions → **Sesleri Metne Çevir** → Run workflow (model: small / medium / large-v3-turbo / large-v3; Özbekçe için large-v3 daha iyi)
