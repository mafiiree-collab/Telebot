"""Bir ses linkini indirir, Türkçe/Özbekçe metne çevirir; .txt, .srt ve .json yazar."""
import argparse
import json
import os
import re
import subprocess
import tempfile
from datetime import datetime, timezone
from pathlib import Path

import yt_dlp
from faster_whisper import WhisperModel, decode_audio

import ayet

ORNEK = 16000  # Whisper 16 kHz ses ister
UZUN_SES = 2.5 * 3600  # bundan uzun seslerde large-v3 GitHub'ın 6 saat sınırına yetişmeyebilir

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


def dil_bul(model, ses) -> str:
    """Sadece Türkçe ve Özbekçe arasında karar verir."""
    _, bilgi = model.transcribe(ses[:ORNEK * 120], language=None, vad_filter=True)
    olasilik = dict(bilgi.all_language_probs or [])
    tr, uz = olasilik.get("tr", 0.0), olasilik.get("uz", 0.0)
    secilen = "uz" if uz > tr else "tr"
    print(f"Dil tahmini -> tr: {tr:.2f}, uz: {uz:.2f}  =>  {DILLER[secilen]}")
    return secilen


# Whisper Arapça okuyuşu Türkçe/Özbekçe harflerle yazınca sık çıkan kelimeler
OKUYUS = re.compile(r"\b(ellezi\w*|elle[zd]ine|amen[uû]|inn?all?ah\w*|rabb?i\w*|rabbena|bismill\w*|elhamd\w*|"
                    r"h[uü]vall?ah\w*|eyy[uü]h\w*|aleyhi\w*|lillah\w*|illall?ah\w*|yevm\w*|kul\b|kalu\b|"
                    r"mu'?min\w*|salat\w*|vessal\w*|bissab\w*|sabir[iu]n|abd\w*|semava\w*|ard\b|ve'?l\w+|"
                    r"alla?h[uü]mm\w*|subhan\w*|ya eyy\w*|innehu|innema|kitab\w*)", re.I)


def okuyus_suphesi(metin):
    return len(OKUYUS.findall(metin or "")) >= 2


def dil_olasiligi(model, ses, dil):
    """Bu ses parçasında Arapça mı, konuşma dili mi daha olası?"""
    try:
        _, _, olas = model.detect_language(audio=ses)
        d = dict(olas)
        return d.get("ar", 0.0), d.get(dil, 0.0)
    except Exception as e:
        print("Dil tespiti yapılamadı:", e)
        return 0.0, 1.0


def ayetleri_isle(model, ses, parcalar, dil):
    """Konuşmanın içindeki Arapça okuyuşu bulur; Kur'an ise gerçek ayet metniyle değiştirir."""
    if not parcalar:
        return parcalar
    try:
        kuran = ayet.Kuran(ayet.veri_hazirla())
        print(f"Kur'an metni hazır ({len(kuran.ayetler)} ayet)")
    except Exception as e:
        print("Kur'an metni indirilemedi, ayetler sadece Arapça yazılacak:", e)
        kuran = None

    kes = lambda b, s: ses[int(b * ORNEK):int(s * ORNEK)]
    arapca = [ayet.arapca_mi(x["metin"]) for x in parcalar]
    suphe = [okuyus_suphesi(x["metin"]) for x in parcalar]

    # 1) ~12 sn'lik gruplarla tarama; şüpheli grupta parça parça bakış (kısa ayetler kaçmasın)
    i = 0
    while i < len(parcalar):
        j = i
        while j + 1 < len(parcalar) and parcalar[j + 1]["son"] - parcalar[i]["bas"] <= 12:
            j += 1
        if any(suphe[i:j + 1]):
            p_ar, p_dil = 1.0, 0.0
        else:
            p_ar, p_dil = dil_olasiligi(model, kes(parcalar[i]["bas"], parcalar[j]["son"]), dil)
        if p_ar >= 0.1 or p_ar > p_dil * 0.4:
            for k in range(i, j + 1):
                x = parcalar[k]
                if x["son"] - x["bas"] >= 1.0 and not arapca[k]:
                    a_, d_ = dil_olasiligi(model, kes(x["bas"], x["son"]), dil)
                    arapca[k] = a_ > d_
        i = j + 1

    # 2) Art arda Arapça parçaları blok yap, Arapça olarak yeniden çevir, ayet ara
    sonuc, k, ayet_sayisi = [], 0, 0
    while k < len(parcalar):
        if not arapca[k]:
            sonuc.append(parcalar[k])
            k += 1
            continue
        m = k
        while m + 1 < len(parcalar) and arapca[m + 1] and parcalar[m + 1]["bas"] - parcalar[m]["son"] <= 3:
            m += 1
        bas, son = parcalar[k]["bas"], parcalar[m]["son"]
        segler, _ = model.transcribe(kes(max(0, bas - 0.3), son + 0.3), language="ar", beam_size=5,
                                     vad_filter=True, initial_prompt="بسم الله الرحمن الرحيم",
                                     condition_on_previous_text=False)
        ar_metin = " ".join(s_.text.strip() for s_ in segler).strip()
        eslesme = kuran.bul(ar_metin) if (kuran and ar_metin) else None
        if eslesme:
            ayet_sayisi += 1
            ust = ayet.bicimle(eslesme, dil).split("\n")[0]
            sonuc.append({"bas": bas, "son": son, "metin": ust, "arapca": True,
                          "ayet": {"ref": eslesme["ref"], "sure": eslesme["sure"], "sure_adi": eslesme["sure_adi"],
                                   "meal": eslesme["meal"].get(dil) or eslesme["meal"].get("tr", ""),
                                   "oran": eslesme["oran"], "duyulan": ar_metin}})
            print(f"[{zaman(bas)}] AYET {eslesme['sure_adi']} {eslesme['ref']} (benzerlik {eslesme['oran']})")
        elif ar_metin and ayet.arapca_mi(ar_metin):
            sonuc.append({"bas": bas, "son": son, "metin": ar_metin, "arapca": True})
            print(f"[{zaman(bas)}] Arapça (ayet değil): {ar_metin[:60]}")
        else:
            sonuc.extend(parcalar[k:m + 1])
        k = m + 1
    print(f"Tanınan ayet: {ayet_sayisi}")
    return sonuc


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--url", required=True)
    p.add_argument("--dil", default="oto", choices=["oto", "tr", "uz"])
    p.add_argument("--hoca", default="Genel")
    p.add_argument("--baslik", default="", help="Boşsa kaynağın kendi başlığı kullanılır")
    p.add_argument("--id", required=True)
    p.add_argument("--model", default="large-v3")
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

        ses = decode_audio(str(dosya), sampling_rate=ORNEK)
        sure_sn = len(ses) / ORNEK
        if a.model == "large-v3" and sure_sn > UZUN_SES:
            print(f"Ses çok uzun ({zaman(sure_sn)}): süre sınırına yetişmek için large-v3-turbo kullanılıyor")
            a.model = "large-v3-turbo"
        model = WhisperModel(a.model, device="cpu", compute_type="int8", cpu_threads=os.cpu_count() or 4)
        dil = a.dil if a.dil in DILLER else dil_bul(model, ses)

        segmentler, bilgi = model.transcribe(
            ses,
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
        parcalar = ayetleri_isle(model, ses, parcalar, dil)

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
            if x.get("arapca"):  # ayet / Arapça okuyuş ayrı paragraf
                if paragraf:
                    f.write(" ".join(paragraf) + "\n\n")
                    paragraf = []
                f.write(f"📖 [{zaman(x['bas'])}] {x['metin']}\n")
                if x.get("ayet", {}).get("meal"):
                    f.write(f"   Meal: {x['ayet']['meal']}\n")
                f.write("\n")
                son = x["son"]
                continue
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
            meal = x.get("ayet", {}).get("meal")
            f.write(f"{n}\n{zaman(x['bas'], True)} --> {zaman(x['son'], True)}\n{x['metin']}\n"
                    + (f"Meal: {meal}\n" if meal else "") + "\n")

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
