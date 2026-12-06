"""Bir ses linkini indirir, Türkçe/Özbekçe metne çevirir; .txt, .srt ve .json yazar."""
import argparse
import json
import re
import subprocess
import tempfile
from datetime import datetime, timezone
from pathlib import Path

import yt_dlp
from faster_whisper import WhisperModel

DILLER = {"tr": "Türkçe", "uz": "Özbekçe"}
# Modele konuyu ve dini terimleri tanıtan ipucu cümleleri
IPUCU = {
    "tr": "Bismillahirrahmanirrahim. Bu sohbette Kur'an-ı Kerim, ayet, hadis, "
          "tefsir ve fıkıh konuları anlatılmaktadır.",
    "uz": "Bismillahir rohmanir rohim. Ushbu suhbatda Qur'oni karim, oyat, hadis, "
          "tafsir va fiqh haqida so'z boradi.",
}


def temiz_ad(ad: str, uzunluk=80) -> str:
    ad = re.sub(r"[^\w\s\-.]", "", ad or "", flags=re.UNICODE).strip()
    return re.sub(r"\s+", " ", ad)[:uzunluk].strip() or "ses"


def zaman(sn: float, srt=False) -> str:
    ms = int(round(sn * 1000))
    s, ms = divmod(ms, 1000)
    d, s = divmod(s, 60)
    sa, d = divmod(d, 60)
    return f"{sa:02}:{d:02}:{s:02},{ms:03}" if srt else f"{sa:02}:{d:02}:{s:02}"


def telegram_indir(url: str, klasor: Path):
    """tg://<chat>/<mesaj> — bota iletilen dosyayı indirir (Bot API'nin 20 MB sınırı yok, 2 GB'a kadar)."""
    import asyncio
    import os
    from telethon import TelegramClient
    from telethon.sessions import StringSession

    mesaj_no = int(url.rstrip("/").split("/")[-1])
    api_id, api_hash = os.environ.get("TG_API_ID"), os.environ.get("TG_API_HASH")
    token = os.environ.get("TG_BOT_TOKEN")
    if not (api_id and api_hash and token):
        raise SystemExit("Telegram sesi için TG_BOT_TOKEN, TG_API_ID, TG_API_HASH gerekli (depo Secrets)")

    async def calis():
        istemci = TelegramClient(StringSession(), int(api_id), api_hash, flood_sleep_threshold=600)
        await istemci.start(bot_token=token)
        try:
            # Özel sohbetteki mesajlar numarayla doğrudan alınabilir
            m = await istemci.get_messages(None, ids=mesaj_no)
            if not m or not m.media:
                raise SystemExit("Telegram mesajı bulunamadı (silinmiş olabilir)")
            son = [0]

            def ilerleme(alinan, toplam):
                y = int(alinan * 100 / (toplam or 1))
                if y >= son[0] + 10:
                    son[0] = y
                    print(f"  indiriliyor %{y}")

            yol = await m.download_media(file=str(klasor / "ses"), progress_callback=ilerleme)
            ad = ""
            if m.file:
                ad = " - ".join(x for x in (m.file.performer, m.file.title) if x) or (m.file.name or "")
            return Path(yol), re.sub(r"\.\w{2,4}$", "", ad) or (m.message or "").split("\n")[0][:80] or f"Telegram {mesaj_no}"
        finally:
            await istemci.disconnect()

    return asyncio.run(calis())


def indir(url: str, klasor: Path):
    if url.startswith("tg://"):
        return telegram_indir(url, klasor)
    ayar = {
        "format": "bestaudio/best",
        "outtmpl": str(klasor / "ses.%(ext)s"),
        "quiet": True,
        "noplaylist": True,
        "retries": 5,
    }
    with yt_dlp.YoutubeDL(ayar) as ydl:
        bilgi = ydl.extract_info(url, download=True)
        dosya = Path(ydl.prepare_filename(bilgi))
    if not dosya.exists():  # bazen uzantı değişir
        dosya = next(klasor.glob("ses.*"))
    return dosya, bilgi.get("title") or ""


def dil_bul(model, dosya: Path) -> str:
    """Sadece Türkçe ve Özbekçe arasında karar verir."""
    _, bilgi = model.transcribe(str(dosya), language=None, vad_filter=True)
    olasilik = dict(bilgi.all_language_probs or [])
    tr, uz = olasilik.get("tr", 0.0), olasilik.get("uz", 0.0)
    secilen = "uz" if uz > tr else "tr"
    print(f"Dil tahmini -> tr: {tr:.2f}, uz: {uz:.2f}  =>  {DILLER[secilen]}")
    return secilen


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--url", required=True)
    p.add_argument("--dil", default="oto", choices=["oto", "tr", "uz"])
    p.add_argument("--hoca", default="Genel")
    p.add_argument("--baslik", default="", help="Boşsa kaynağın kendi başlığı kullanılır")
    p.add_argument("--id", required=True)
    p.add_argument("--model", default="medium")
    p.add_argument("--cikti", default="cikti")
    a = p.parse_args()

    with tempfile.TemporaryDirectory() as tmp:
        print(f"İndiriliyor: {a.url}")
        dosya, kaynak_baslik = indir(a.url, Path(tmp))
        baslik = a.baslik.strip() or kaynak_baslik
        print(f"Başlık: {baslik}")

        # Uygulamada dinlemek için küçük, her telefonda çalan bir kopya (mono 32 kbps AAC)
        ses_klasor = Path("ses")
        ses_klasor.mkdir(exist_ok=True)
        ses_dosyasi = f"{a.id}.m4a"
        r = subprocess.run(
            ["ffmpeg", "-y", "-loglevel", "error", "-i", str(dosya), "-vn", "-ac", "1",
             "-ar", "22050", "-c:a", "aac", "-b:a", "32k", str(ses_klasor / ses_dosyasi)])
        if r.returncode != 0:
            print("Uyarı: dinleme kopyası yapılamadı")
            ses_dosyasi = None

        model = WhisperModel(a.model, device="cpu", compute_type="int8")
        dil = a.dil if a.dil in DILLER else dil_bul(model, dosya)

        segmentler, bilgi = model.transcribe(
            str(dosya),
            language=dil,
            beam_size=5,
            vad_filter=True,
            initial_prompt=IPUCU[dil],
            condition_on_previous_text=False,
        )
        parcalar = []
        for s in segmentler:
            metin = s.text.strip()
            if metin:
                parcalar.append({"bas": round(s.start, 2), "son": round(s.end, 2), "metin": metin})
                print(f"[{zaman(s.start)}] {metin}")

    hedef = Path(a.cikti) / temiz_ad(a.hoca)
    hedef.mkdir(parents=True, exist_ok=True)
    ad = f"{temiz_ad(baslik)} [{a.id}]"
    sure = zaman(bilgi.duration)
    tarih = datetime.now(timezone.utc).strftime("%Y-%m-%d")

    # 1) Düz metin (okumak için)
    with open(hedef / f"{ad}.txt", "w", encoding="utf-8") as f:
        f.write(f"Başlık: {baslik}\nHoca: {a.hoca}\nKaynak: {a.url}\n")
        f.write(f"Dil: {DILLER[dil]}  |  Süre: {sure}  |  Model: {a.model}  |  Tarih: {tarih}\n")
        f.write("=" * 60 + "\n\n")
        paragraf, son = [], 0.0
        for x in parcalar:
            if paragraf and (x["bas"] - son > 2.0 or len(paragraf) >= 6):
                f.write(" ".join(paragraf) + "\n\n")
                paragraf = []
            paragraf.append(x["metin"])
            son = x["son"]
        if paragraf:
            f.write(" ".join(paragraf) + "\n")

    # 2) Zamanlı altyazı (dakika:saniye ile)
    with open(hedef / f"{ad}.srt", "w", encoding="utf-8") as f:
        for n, x in enumerate(parcalar, 1):
            f.write(f"{n}\n{zaman(x['bas'], True)} --> {zaman(x['son'], True)}\n{x['metin']}\n\n")

    # 3) Makine için (ileride arama / soru-cevap)
    with open(hedef / f"{ad}.json", "w", encoding="utf-8") as f:
        json.dump({
            "id": a.id, "baslik": baslik, "hoca": a.hoca, "kaynak": a.url,
            "dil": dil, "sure_sn": round(bilgi.duration, 1), "model": a.model,
            "tarih": tarih, "ses_dosyasi": ses_dosyasi, "parcalar": parcalar,
        }, f, ensure_ascii=False, indent=1)

    print(f"Bitti: {hedef / ad} ({len(parcalar)} parça, {sure})")


if __name__ == "__main__":
    main()
