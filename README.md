# Ses Metin

Hocaların ses kayıtlarını (Türkçe / Özbekçe) GitHub'da metne çeviren sistem ve Android uygulaması.

- `linkler.txt` → çevrilecek linkler (uygulama buraya yazar)
- `metinler/` → çıkan metinler (.txt, .srt, .json) ve `index.json`
- Release **sesler** → uygulamada dinlemek için küçük ses kopyaları
- Release **apk** → en son derlenen uygulama

## Kurulum (her kullanıcı kendi GitHub'ıyla)
Bu depo bir **şablondur**: sadece kod içerir, metinler burada birikmez.

1. Releases → **apk** → `SesMetin.apk` indirip kurun.
2. GitHub'da klasik anahtar (token) oluşturun: Settings → Developer settings → Tokens (classic) → **repo** + **workflow** işaretli.
3. Uygulama → Ayarlar: kullanıcı adınız, depo adı (örn. `Seslerim`) ve anahtar.
   Depo yoksa uygulama bu şablondan sizin hesabınızda **kendisi kurar**.
   Olmazsa: bu sayfada **Use this template** → Public → Create.

Çeviri modelleri: small (hızlı), medium (varsayılan), large-v3-turbo, large-v3 (en iyi, Özbekçe için).

## Telegram botu (isteğe bağlı)
Sesleri Telegram'dan bota toplu iletin; metinler (.txt) bota geri gelir. Büyük dosyalar (2 GB'a kadar) desteklenir.

1. @BotFather → /newbot → bot anahtarını alın.
2. my.telegram.org → API development tools → **api_id** ve **api_hash** alın.
3. Depo → Settings → Secrets and variables → Actions → New repository secret:
   `TG_BOT_TOKEN`, `TG_API_ID`, `TG_API_HASH` ve isteğe bağlı `TG_SAHIP` (sadece sizin kullanıcı numaranız; bota /start yazınca söyler).
4. Bota yazın: `hoca: Ahmet Hoca`, dil için `tr` / `uz` / `oto`, sonra sesleri iletin.

Bot gelen sesleri 10 dakikada bir alır (uygulamada "Telegram botundan şimdi al" ile hemen).

## APK derleme (sadece şablon sahibi)
Actions → **APK Derle** → Run workflow. APK, Releases → **apk** altına konur.
