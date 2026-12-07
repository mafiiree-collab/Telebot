"""Bir ses linkini indirir, Türkçe/Özbekçe metne çevirir; .txt, .srt ve .json yazar."""
import argparse
import json
import os
import re
import subprocess
import tempfile
import time

BASLAMA = time.time()
from datetime import datetime, timezone
from pathlib import Path

import yt_dlp
from faster_whisper import decode_audio

import ayet
import cikti
import ilerleme
import modeller

ORNEK = 16000  # Whisper 16 kHz ses ister
# GitHub bir işi en fazla 6 saat (360 dk) çalıştırır. Yarıda kesilip emek boşa gitmesin diye:
CEVIRI_SINIRI = 290 * 60   # 4 sa 50 dk: çeviriyi durdur, o ana kadarkini kaydet, kalanı sonra devam etsin
AYET_SINIRI = 305 * 60     # bundan sonra ayet aramasına başlama (sonraki turda yapılır)
SON_SINIR = 335 * 60       # ayet araması da en geç burada biter
TEMIZLEME_SINIRI = 150 * 60  # ses temizleme en geç burada biter; kalan kısım ham sesle çevrilir
TEMIZLEME_PARCA = 600      # sn; temizleme 10 dakikalık parçalarla yapılır (bellek sınırlı)


def gecen():
    return time.time() - float(os.environ.get("BASLANGIC") or BASLAMA)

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


def telegram_indir(url: str, klasor: Path, kanca=None, kanal=None):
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
    api_id = api_id.strip()
    if not api_id.isdigit():
        raise SystemExit("TG_API_ID sadece rakamlardan oluşmalı (my.telegram.org'daki App api_id). "
                         "Girilen değer sayı değil; api_hash ile karışmış olabilir.")

    async def calis():
        istemci = TelegramClient(StringSession(), int(api_id), api_hash, flood_sleep_threshold=600)
        await istemci.start(bot_token=token)
        try:
            # Özel sohbetteki mesajlar numarayla doğrudan alınabilir
            m = await istemci.get_messages(kanal, ids=mesaj_no)  # kanal None: bota gelen mesaj
            if not m or not m.media:
                raise SystemExit("Telegram mesajı bulunamadı (silinmiş olabilir)")
            son = [0]

            def ilerleme(alinan, toplam):
                y = int(alinan * 100 / (toplam or 1))
                if kanca:
                    kanca(alinan * 100 / (toplam or 1))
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


MEDYA_UZANTI = re.compile(r"\.(mp3|m4a|aac|ogg|oga|opus|wav|flac|amr|wma|mp4|mkv|webm|mov|3gp|avi)(\?|$)", re.I)


def dogrudan_indir(url: str, klasor: Path, kanca=None):
    """Doğrudan dosya linki (uygulamadan yüklenenler GitHub Release'te durur): yt-dlp'siz indir."""
    import urllib.parse
    import urllib.request
    ad = urllib.parse.unquote(url.split("?")[0].rstrip("/").split("/")[-1]) or "ses"
    uzanti = Path(ad).suffix or ".bin"
    hedef = klasor / f"ses{uzanti}"
    istek = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(istek, timeout=120) as r, open(hedef, "wb") as f:
        toplam, alinan = int(r.headers.get("Content-Length") or 0), 0
        while True:
            parca = r.read(1 << 20)
            if not parca:
                break
            f.write(parca)
            alinan += len(parca)
            if kanca and toplam:
                kanca(alinan * 100 / toplam)
    return hedef, re.sub(r"^ses_\d+_\d+$", "", Path(ad).stem)


TME = re.compile(r"https?://(?:www\.)?(?:t|telegram)\.me/(?:s/)?([A-Za-z0-9_]{4,})/(\d+)")


def telegram_link_indir(url: str, klasor: Path, kanca=None):
    """https://t.me/kanal/123 — herkese açık kanaldaki ses/video.
    Sırayla dener: 1) Telegram'ın açık önizleme sayfasındaki dosya, 2) bot (Telethon), 3) yt-dlp."""
    import html
    import urllib.request
    kanal, no = TME.match(url).groups()
    hatalar = []
    # 1) Önizleme sayfası: sesli mesaj ve videoların doğrudan dosya adresi burada olur
    try:
        istek = urllib.request.Request(f"https://t.me/{kanal}/{no}?embed=1&mode=tme", headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(istek, timeout=60) as r:
            sayfa = r.read().decode("utf-8", "replace")
        m = re.search(r'<(?:audio|video)[^>]+src="([^"]+)"', sayfa)
        if m:
            baslik = ""
            t = re.search(r'class="tgme_widget_message_text[^"]*"[^>]*>(.*?)</div>', sayfa, re.S)
            if t:
                baslik = html.unescape(re.sub(r"<[^>]+>", " ", t.group(1))).strip().split("\n")[0][:80]
            dosya, _ = dogrudan_indir(html.unescape(m.group(1)), klasor, kanca)
            return dosya, baslik or f"{kanal} {no}"
        hatalar.append("önizlemede dosya yok")
    except Exception as e:
        hatalar.append(f"önizleme: {e}")
    # 2) Bot ile (mp3 gibi dosyalar önizlemede çıkmaz)
    try:
        return telegram_indir(f"tg://{kanal}/{no}", klasor, kanca, kanal=kanal)
    except BaseException as e:
        hatalar.append(f"bot: {e}")
    # 3) yt-dlp (açık kanal videoları)
    try:
        return ytdlp_indir(url, klasor, kanca)
    except Exception as e:
        hatalar.append(f"yt-dlp: {e}")
    raise SystemExit("Telegram linkinden indirilemedi (gizli kanal olabilir; dosyayı bota iletin). " + " | ".join(hatalar))


def indir(url: str, klasor: Path, kanca=None):
    if url.startswith("tg://"):
        return telegram_indir(url, klasor, kanca)
    if TME.match(url):
        return telegram_link_indir(url, klasor, kanca)
    if "/releases/download/" in url or MEDYA_UZANTI.search(url):
        return dogrudan_indir(url, klasor, kanca)
    return ytdlp_indir(url, klasor, kanca)


def ytdlp_indir(url: str, klasor: Path, kanca=None):

    def ytdlp_kanca(d):
        if kanca and d.get("status") == "downloading":
            toplam = d.get("total_bytes") or d.get("total_bytes_estimate") or 0
            if toplam:
                kanca(d.get("downloaded_bytes", 0) * 100 / toplam)

    ayar = {
        "progress_hooks": [ytdlp_kanca],
        "format": "bestaudio/best",
        "outtmpl": str(klasor / "ses.%(ext)s"),
        "quiet": True,
        "noplaylist": True,
        "retries": 5,
    }
    with yt_dlp.YoutubeDL(ayar) as ydl:
        bilgi = ydl.extract_info(url, download=True)
        if not bilgi:
            raise RuntimeError("bu linkte indirilebilir ses/video bulunamadı")
        dosya = Path(ydl.prepare_filename(bilgi))
    if not dosya.exists():  # bazen uzantı değişir
        dosya = next(klasor.glob("ses.*"))
    return dosya, bilgi.get("title") or ""


# Whisper Özbekçeyi sık sık Kazakça, Kırgızca, Türkmence... sanır; Türkçeyi ise Azerice ile karıştırabilir.
UZ_AILESI = ("uz", "kk", "ky", "tk", "tt", "ba", "ug", "tg")
TR_AILESI = ("tr", "az")


def baslik_dili(baslik):
    """Başlık Kiril ya da Özbek Latin harfleriyle yazılmışsa ses büyük ihtimalle Özbekçedir."""
    b = baslik or ""
    if re.search(r"[ўқғҳЎҚҒҲ]", b) or len(re.findall(r"[а-яёА-ЯЁ]", b)) >= 3:
        return "uz"
    if re.search(r"\b\w*(o['ʻ‘’`]|g['ʻ‘’`])\w*", b, re.I):  # o'zbek, g'azal
        return "uz"
    if re.search(r"[şŞğĞıİçÇöÖüÜ]", b):
        return "tr"
    return None


def dil_bul(model, ses, baslik="") -> str:
    """Türkçe ile Özbekçe arasında karar verir. Sesin başından, ortasından ve sonundan 30'ar sn'lik
    birkaç pencere oylanır (başta dua/hutbe ya da Arapça okuyuş yanıltmasın)."""
    sure = len(ses) / ORNEK
    noktalar = [t for t in (60, sure * 0.25, sure * 0.5, sure * 0.75, sure - 120) if 0 <= t and t + 30 <= sure] or [0]
    tr = uz = 0.0
    for t in dict.fromkeys(round(x) for x in noktalar):
        try:
            _, _, olas = model.detect_language(audio=ses[int(t * ORNEK):int((t + 30) * ORNEK)])
        except Exception as e:
            print("Dil tespiti yapılamadı:", e)
            continue
        d = dict(olas)
        a, b = sum(d.get(k, 0.0) for k in TR_AILESI), sum(d.get(k, 0.0) for k in UZ_AILESI)
        en = sorted(d.items(), key=lambda x: -x[1])[:3]
        print(f"  {zaman(t)}: Türkçe ailesi {a:.2f}, Özbekçe ailesi {b:.2f}  (en olası: {', '.join(f'{k} {v:.2f}' for k, v in en)})")
        tr, uz = tr + a, uz + b
    ipucu = baslik_dili(baslik)
    if ipucu:
        print(f"  Başlık ipucu: {DILLER[ipucu]}")
        if ipucu == "uz":
            uz += 0.5 * max(1.0, tr + uz)
        else:
            tr += 0.5 * max(1.0, tr + uz)
    secilen = "uz" if uz > tr else "tr"
    print(f"Dil tahmini -> Türkçe: {tr:.2f}, Özbekçe: {uz:.2f}  =>  {DILLER[secilen]}")
    return secilen


def ipucu_yankisi(metin, dil):
    """Whisper bazen başta, kendisine verilen ipucu cümlesini 'duymuş' gibi yazar; onları ayıkla."""
    m = re.sub(r"\W+", " ", metin.lower()).strip()
    if len(m) < 12:
        return False
    k = m.split()
    for ip in IPUCU.values():
        ik = set(re.sub(r"\W+", " ", ip.lower()).split())
        if len(k) >= 4 and sum(w in ik for w in k) / len(k) >= 0.8:
            return True
    return False


# Whisper Arapça okuyuşu Türkçe/Özbekçe harflerle yazınca sık çıkan kelimeler
OKUYUS = re.compile(r"\b(ellezi\w*|elle[zd]ine|amen[uû]|inn?all?ah\w*|rabb?i\w*|rabbena|bismill\w*|elhamd\w*|"
                    r"h[uü]vall?ah\w*|eyy[uü]h\w*|aleyhi\w*|lillah\w*|illall?ah\w*|yevm\w*|kul\b|kalu\b|"
                    r"mu'?min\w*|salat\w*|vessal\w*|bissab\w*|sabir[iu]n|abd\w*|semava\w*|ard\b|ve'?l\w+|"
                    r"alla?h[uü]mm\w*|subhan\w*|ya eyy\w*|innehu|innema|kitab\w*)", re.I)


def sure_yaz(sn):
    d = int(sn // 60)
    return f"{d // 60} sa {d % 60} dk" if d >= 60 else f"{d} dk"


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


def ayetleri_isle(model, ses, parcalar, dil, il=None, lid=None):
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

    # 1a) Hızlı tarama: ~12 sn'lik pencereler küçük modelle (ya da okunuş ipucuyla) işaretlenir
    pencereler, i = [], 0
    while i < len(parcalar):
        j = i
        while j + 1 < len(parcalar) and parcalar[j + 1]["son"] - parcalar[i]["bas"] <= 12:
            j += 1
        pencereler.append((i, j))
        i = j + 1
    if il:
        il.guncelle("hızlı ayet taraması", 90, zorla=True, ayrinti=f"0/{len(pencereler)} pencere")
    supheli = []
    for n, (i, j) in enumerate(pencereler):
        if gecen() > SON_SINIR:
            print("Süre sınırı: ayet taramasının kalanı atlandı")
            break
        if il:
            il.guncelle("hızlı ayet taraması", 90 + 4 * n / len(pencereler), ayrinti=f"{n}/{len(pencereler)} pencere")
        if any(suphe[i:j + 1]):
            supheli.append((i, j))
            continue
        p_ar, p_dil = dil_olasiligi(lid or model, kes(parcalar[i]["bas"], parcalar[j]["son"]), dil)
        if p_ar >= 0.1 or (p_ar >= 0.05 and p_ar > p_dil * 0.4):
            supheli.append((i, j))
    if il:
        il.adim(f"Hızlı ayet taraması bitti · {len(supheli)} şüpheli yer")

    # 1b) Kesin karar: şüpheli pencerelerdeki her cümleye büyük modelle bakılır
    for n, (i, j) in enumerate(supheli):
        if gecen() > SON_SINIR:
            break
        if il:
            il.guncelle("büyük model kontrol ediyor", 94 + 2 * n / max(1, len(supheli)), ayrinti=f"{n}/{len(supheli)} yer")
        for k in range(i, j + 1):
            x = parcalar[k]
            if x["son"] - x["bas"] >= 1.0 and not arapca[k]:
                a_, d_ = dil_olasiligi(model, kes(x["bas"], x["son"]), dil)
                arapca[k] = a_ > d_ and a_ >= 0.3  # başka bir dil sanılan konuşma Arapça sayılmasın
    bloklar = sum(1 for k in range(len(parcalar)) if arapca[k] and (k == 0 or not arapca[k - 1]))
    if il and supheli:
        il.adim(f"Büyük model kontrolü bitti · {bloklar} Arapça bölüm")

    # 2) Art arda Arapça parçaları blok yap, Arapça olarak yeniden çevir, ayet ara
    sonuc, k, ayet_sayisi, blok_no = [], 0, 0, 0
    if il and bloklar:
        il.guncelle("ayetler eşleştiriliyor", 96, zorla=True, ayrinti=f"0/{bloklar} bölüm")
    while k < len(parcalar):
        if not arapca[k]:
            sonuc.append(parcalar[k])
            k += 1
            continue
        m = k
        while m + 1 < len(parcalar) and arapca[m + 1] and parcalar[m + 1]["bas"] - parcalar[m]["son"] <= 3:
            m += 1
        bas, son = parcalar[k]["bas"], parcalar[m]["son"]
        if il:
            il.guncelle("ayetler eşleştiriliyor", 96 + 3 * blok_no / max(1, bloklar), ayrinti=f"{blok_no}/{bloklar} bölüm")
        blok_no += 1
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
    if il:
        il.adim(f"{ayet_sayisi} ayet bulundu" if ayet_sayisi else "Ayet bulunmadı")
    return sonuc


def sesi_temizle(dosya, ses, offset, il, bitis=None):
    """Demucs (htdemucs, açık kaynak) ile konuşmayı yankı, gürültü ve müzikten ayırır.
    offset'ten sonrasını temizlenmiş sesle değiştirir (devam turunda baştan temizlemez)."""
    os.environ.setdefault("TORCH_HOME", str(Path.home() / ".cache" / "sm" / "torch"))
    try:
        import demucs  # noqa: F401
    except ImportError:
        modeller._pip("torch", "torchaudio", ek=("--index-url", "https://download.pytorch.org/whl/cpu"))
        modeller._pip("demucs")
    import numpy as np
    import julius
    import torch
    from demucs.apply import apply_model
    from demucs.pretrained import get_model

    torch.set_num_threads(os.cpu_count() or 4)
    m = get_model("htdemucs")
    m.eval()
    vi, sr = m.sources.index("vocals"), m.samplerate
    ses = np.array(ses, dtype=np.float32, copy=True)
    toplam, bas, t0 = min(len(ses) / ORNEK, bitis or 1e12), offset, time.time()
    while bas < toplam:
        if gecen() > TEMIZLEME_SINIRI:
            print(f"Süre: ses temizleme {zaman(bas)}'de bırakıldı, kalan kısım ham sesle çevrilecek")
            break
        il.guncelle(f"ses temizleniyor %{int(100 * (bas - offset) / max(1, toplam - offset))}", 0)
        ham = subprocess.run(["ffmpeg", "-loglevel", "error", "-ss", str(bas), "-t", str(min(TEMIZLEME_PARCA, toplam - bas)), "-i", str(dosya),
                              "-vn", "-f", "f32le", "-ac", "2", "-ar", str(sr), "-"], capture_output=True).stdout
        x = np.frombuffer(ham, np.float32)
        if x.size < 2 * sr:
            break
        w = torch.from_numpy(x[: x.size // 2 * 2].reshape(-1, 2).T.copy())
        ref = w.mean(0)
        ort, sap = ref.mean(), ref.std() + 1e-8
        with torch.no_grad():
            o = apply_model(m, ((w - ort) / sap)[None], device="cpu", split=True, overlap=0.25, shifts=0, progress=False)[0]
        v = julius.resample_frac((o[vi] * sap + ort).mean(0), sr, ORNEK).numpy()
        i0 = int(bas * ORNEK)
        n = min(len(v), len(ses) - i0)
        ses[i0:i0 + n] = v[:n]
        print(f"  temizlendi: {zaman(bas)} – {zaman(bas + n / ORNEK)} ({time.time() - t0:.0f} sn geçti)")
        bas += TEMIZLEME_PARCA
    return ses


def parca_sinirlari(ses, n):
    """Sesi n parçaya böler; her sınır, eşit bölme noktasının ±20 sn çevresindeki en sessiz ana kaydırılır
    (kelime ortadan kesilmesin). Aynı ses için her iş aynı sonucu bulur."""
    import numpy as np
    sure = len(ses) / ORNEK
    sinir = [0.0]
    pen = int(0.4 * ORNEK)  # 0,4 sn'lik pencereler
    for k in range(1, n):
        hedef = sure * k / n
        i0, i1 = int(max(0, hedef - 20) * ORNEK), int(min(sure, hedef + 20) * ORNEK)
        x = np.asarray(ses[i0:i1], dtype=np.float32)
        m = len(x) // pen
        if m < 2:
            sinir.append(hedef)
            continue
        enerji = (x[:m * pen].reshape(m, pen) ** 2).mean(1)
        j = int(np.argmin(enerji))
        sinir.append(round((i0 + j * pen + pen / 2) / ORNEK, 2))
    sinir.append(sure)
    return sinir


def anahtar(a):
    """Dosya anahtarı: ilk çeviri 'id', başka modelle yapılan sürüm 'id~model'."""
    return f"{a.id}~{a.surum}" if a.surum else a.id


def yarim_kaydet(a, baslik, dil, parcalar, offset, sure_sn, durdurma, onceki, ceviri_bitti=False):
    """Süre dolunca / durdurulunca o ana kadarki metni saklar; sonraki turda kaldığı yerden devam edilir."""
    Path("yarim").mkdir(exist_ok=True)
    v = {"id": a.id, "surum": a.surum, "url": a.url, "baslik": baslik, "hoca": a.hoca, "dil": dil, "model": a.model,
         "offset": round(offset, 2), "sure_sn": round(sure_sn, 1), "durdurma": durdurma,
         "ceviri_bitti": ceviri_bitti, "temizle": getattr(a, "temizle", False), "tur": (onceki or {}).get("tur", 0) + 1,
         "tarih": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M"), "parcalar": parcalar}
    Path("yarim", f"{anahtar(a)}.json").write_text(json.dumps(v, ensure_ascii=False), encoding="utf-8")
    print(f"YARIM KAYDEDİLDİ ({durdurma}): {zaman(offset)} / {zaman(sure_sn)} — {len(parcalar)} parça")


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--url", required=True)
    p.add_argument("--dil", default="oto", choices=["oto", "tr", "uz"])
    p.add_argument("--hoca", default="Genel")
    p.add_argument("--baslik", default="", help="Boşsa kaynağın kendi başlığı kullanılır")
    p.add_argument("--id", required=True)
    p.add_argument("--model", default="large-v3")
    p.add_argument("--cikti", default="cikti")
    p.add_argument("--parca", default="", help="Uzun ses bölündüyse bu işin parça numarası (0'dan)")
    p.add_argument("--parca-sayisi", default="")
    p.add_argument("--surum", default="", help="Doluysa bitmiş sesin bu modelle yeni sürümü yapılır (eskisi kalır)")
    a = p.parse_args()
    a.parca = int(a.parca) if str(a.parca).strip() != "" else None
    a.parca_sayisi = int(a.parca_sayisi) if a.parca is not None else None
    # "+t" eki: ses önce Demucs ile temizlenir (yeni sürüm adı da bunu taşır: id~large-v3+t)
    a.temizle = a.model.endswith("+t") or a.surum.endswith("+t") or (not a.surum and os.environ.get("TEMIZLE") == "true")
    a.model = a.model.removesuffix("+t")

    # Daha önce yarım kaldıysa kaldığı yerden devam
    onceki = None
    yf = Path(__file__).resolve().parent.parent / "yarim" / f"{anahtar(a)}.json"
    if yf.exists() and a.parca is None:
        onceki = json.loads(yf.read_text(encoding="utf-8"))
        a.model = (onceki.get("model") or a.model).removesuffix("+t")
        a.temizle = onceki.get("temizle", a.temizle)
        print(f"Kaldığı yerden devam: {zaman(onceki.get('offset', 0))} (tur {onceki.get('tur', 1) + 1})")

    il = ilerleme.Ilerleme(a.id if a.parca is None else f"{a.id}_p{a.parca}", a.baslik or (onceki or {}).get("baslik") or "", a.hoca, a.model)
    if a.surum:
        il.guncelle(surum=a.surum)
    if a.parca is not None:
        il.guncelle(parca=a.parca, parca_sayisi=a.parca_sayisi)
    basarili = False
    try:
        _calis(a, il, onceki)
        basarili = True
    finally:
        il.bitir(basarili)


def _calis(a, il, onceki):
    with tempfile.TemporaryDirectory() as tmp:
        print(f"İndiriliyor: {a.url}")
        il.guncelle("indiriliyor", 0, zorla=True)
        dosya, kaynak_baslik = indir(a.url, Path(tmp), kanca=lambda y: il.guncelle("indiriliyor", 0, indirme=round(y)))
        baslik = a.baslik.strip() or (onceki or {}).get("baslik") or kaynak_baslik
        il.guncelle(baslik=baslik)
        il.adim(f"Ses indirildi · {Path(dosya).stat().st_size / 1e6:.1f} MB")
        print(f"Başlık: {baslik}")

        # Uygulamada dinlemek için küçük, her telefonda çalan bir kopya (mono 32 kbps AAC)
        ses_klasor = Path("ses")
        ses_klasor.mkdir(exist_ok=True)
        ses_dosyasi = f"{a.id}.m4a"
        r = subprocess.CompletedProcess([], 0) if a.parca else subprocess.run(
            ["ffmpeg", "-y", "-loglevel", "error", "-i", str(dosya), "-vn", "-ac", "1",
             "-ar", "22050", "-c:a", "aac", "-b:a", "32k", str(ses_klasor / ses_dosyasi)])
        if r.returncode != 0:
            print("Uyarı: dinleme kopyası yapılamadı")
            ses_dosyasi = None

        il.guncelle("model yükleniyor", 0, zorla=True)
        ses = decode_audio(str(dosya), sampling_rate=ORNEK)
        sure_sn = len(ses) / ORNEK
        p_bas, p_son = 0.0, sure_sn
        if a.parca is not None:
            sinir = parca_sinirlari(ses, a.parca_sayisi)
            p_bas, p_son = sinir[a.parca], sinir[a.parca + 1]
            print(f"Parça {a.parca + 1}/{a.parca_sayisi}: {zaman(p_bas)} – {zaman(p_son)}")
            il.adim(f"Parça {a.parca + 1}/{a.parca_sayisi}: {zaman(p_bas)} – {zaman(p_son)} arası")
        if not modeller.gecerli(a.model):
            print(f"Bilinmeyen model '{a.model}', large-v3 kullanılıyor")
            a.model = "large-v3"
        # Dil: önce kayıt/kullanıcı, sonra modelin tek dili, en son genel large-v3 ile tespit
        dil_kaynak = ("önceki turdan" if (onceki or {}).get("dil") else "siz seçtiniz" if a.dil in DILLER
                      else "modelin dili" if modeller.tek_dil(a.model) else "sesten otomatik bulundu")
        if dil_kaynak == "sesten otomatik bulundu":
            il.guncelle("dil bulunuyor", 0, zorla=True)
        dil = ((onceki or {}).get("dil") or (a.dil if a.dil in DILLER else None)
               or modeller.tek_dil(a.model) or dil_bul(modeller.yardimci(), ses, baslik))
        il.adim(f"Dil: {DILLER[dil]} ({dil_kaynak})")
        # (dil temizlemeden önce bulunur: bölünmüş seste her parça işi aynı dili bulsun)
        if a.temizle and not (onceki or {}).get("ceviri_bitti"):
            il.guncelle("ses temizleniyor", 0, zorla=True)
            print("Ses temizleniyor (Demucs htdemucs)…")
            try:
                ses = sesi_temizle(dosya, ses, max(p_bas, float((onceki or {}).get("offset") or 0)), il, p_son)
                il.adim("Ses temizlendi (yankı ve gürültü ayrıldı)")
            except Exception as e:  # temizleme olmazsa ham sesle devam
                print("Ses temizlenemedi, ham sesle devam:", e)
        if a.model == "oto":
            a.model = modeller.OTO[dil]
            print(f"Otomatik model seçimi: {DILLER[dil]} → {a.model}")
            il.guncelle(model=a.model)
        il.guncelle("model yükleniyor", 0, zorla=True)
        model = modeller.yukle(a.model)
        il.adim(f"Model hazır: {a.model}")

        parcalar = list((onceki or {}).get("parcalar") or [])
        offset = float((onceki or {}).get("offset") or 0) or p_bas
        yuzde = lambda t: 90 * (t - p_bas) / max(1.0, p_son - p_bas)
        durdurma = None
        if not (onceki or {}).get("ceviri_bitti"):
            il.guncelle("çevriliyor", yuzde(offset), zorla=True, sure_sn=round(p_son - p_bas))
            segmentler, _ = model.transcribe(
                ses[int(offset * ORNEK):int(p_son * ORNEK)],
                language=dil,
                beam_size=5,
                vad_filter=True,
                initial_prompt=IPUCU[dil],
                condition_on_previous_text=False,
                **({"word_timestamps": True} if hasattr(model, "m") else {}),  # kelime güven puanları (Birleştir için)
            )
            son = offset
            for s in segmentler:
                metin = s.text.strip()
                bas, bit = s.start + offset, s.end + offset
                if metin and bas < 90 and ipucu_yankisi(metin, dil):
                    print(f"[{zaman(bas)}] (ipucu yankısı atlandı) {metin}")
                    metin = ""
                if metin:
                    x = {"bas": round(bas, 2), "son": round(bit, 2), "metin": metin}
                    if getattr(s, "words", None):  # [kelime, başlangıç, bitiş, güven]
                        x["k"] = [[w.word.strip(), round(w.start + offset, 2), round(w.end + offset, 2), round(w.probability, 3)]
                                  for w in s.words if w.word.strip()]
                    parcalar.append(x)
                    print(f"[{zaman(bas)}] {metin}")
                son = bit
                il.guncelle("çevriliyor", yuzde(bit), ayrinti=f"{zaman(bit)} / {zaman(p_son)}")
                if il.dur_istendi or (gecen() > CEVIRI_SINIRI and a.parca is None):
                    durdurma = "elle" if il.dur_istendi else "otomatik"
                    break
            if durdurma and a.parca is not None:
                raise RuntimeError("Parça elle durduruldu; ses yeniden çevrilmeli")
            if durdurma:
                il.guncelle("yarıda kaydedildi", 90 * son / sure_sn, zorla=True)
                yarim_kaydet(a, baslik, dil, parcalar, son, sure_sn, durdurma, onceki)
                return

        if not (onceki or {}).get("ceviri_bitti"):
            il.adim(f"Metne çevirme bitti · {len(parcalar)} cümle · {sure_yaz(gecen())} geçti")
        if gecen() > AYET_SINIRI and a.parca is None:  # çeviri bitti ama ayet aramasına vakit yok: sonraki tura bırak
            yarim_kaydet(a, baslik, dil, parcalar, sure_sn, sure_sn, "otomatik", onceki, ceviri_bitti=True)
            return
        il.guncelle("ayetler aranıyor", 90, zorla=True)
        parcalar = ayetleri_isle(modeller.ayet_modeli(a.model), ses, parcalar, dil, il, lid=modeller.dil_ayirici())
        il.guncelle("kaydediliyor", 99, zorla=True)
        il.adim("Metin kaydediliyor")

    if a.parca is not None:  # parça işi: birleştirilmek üzere ham sonuç yazılır
        Path("parca").mkdir(exist_ok=True)
        Path("parca", f"{anahtar(a)}.{a.parca}.json").write_text(json.dumps({
            "id": a.id, "surum": a.surum, "parca": a.parca, "parca_sayisi": a.parca_sayisi, "aralik": [p_bas, p_son],
            "baslik": baslik, "hoca": a.hoca, "kaynak": a.url, "dil": dil, "sure_sn": round(sure_sn, 1),
            "model": a.model, "temizle": a.temizle, "ses_dosyasi": ses_dosyasi, "parcalar": parcalar,
        }, ensure_ascii=False), encoding="utf-8")
        print(f"Parça {a.parca + 1}/{a.parca_sayisi} bitti: {zaman(p_bas)}–{zaman(p_son)}, {len(parcalar)} cümle")
        return
    cikti.yaz(Path(a.cikti), a.hoca, baslik, anahtar(a), {
        "id": a.id, "surum": a.surum, "baslik": baslik, "hoca": a.hoca, "kaynak": a.url,
        "dil": dil, "sure_sn": round(sure_sn, 1), "model": a.model,
        "tarih": datetime.now(timezone.utc).strftime("%Y-%m-%d"), "ses_dosyasi": ses_dosyasi,
        "temizlendi": a.temizle, "parcalar": parcalar, "tur": (onceki or {}).get("tur", 0) + 1})


def hata_kaydet(e):
    """İş başarısız olursa sebebini hata/<anahtar>.json'a yazar (uygulama gösterir)."""
    import sys
    arg = dict(zip(sys.argv[1::2], sys.argv[2::2]))
    kimlik = arg.get("--id", "bilinmeyen") + (f"~{arg['--surum']}" if arg.get("--surum") else "")
    if (arg.get("--parca") or "").strip():
        kimlik += f"_p{arg['--parca'].strip()}"
    Path("hata").mkdir(exist_ok=True)
    mesaj = str(e) or type(e).__name__
    # Hata kaydı herkese açık depoya yazılır: gizli anahtarlar asla görünmesin
    for ad in ("TG_BOT_TOKEN", "TG_API_ID", "TG_API_HASH", "TG_SAHIP", "GH_TOKEN", "GITHUB_TOKEN"):
        d = (os.environ.get(ad) or "").strip()
        if len(d) >= 4:
            mesaj = mesaj.replace(d, f"<{ad} gizlendi>")
    Path("hata", f"{kimlik}.json").write_text(json.dumps({
        "id": arg.get("--id"), "surum": arg.get("--surum", ""), "mesaj": mesaj[:800], "tur": type(e).__name__,
        "tarih": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M")}, ensure_ascii=False), encoding="utf-8")


if __name__ == "__main__":
    try:
        main()
    except BaseException as e:
        if not isinstance(e, KeyboardInterrupt):
            hata_kaydet(e)
        raise
