#!/usr/bin/env python3
"""Bekleyen Kur'an okuyuşlarını indirir, Kur'an'da bulur, kelime zamanlarını çıkarır.

tilavet/gelenler.json:  { "tg://chat/mesaj": {baslik, sure, tarih, durum, ...} }
  durum: bekliyor -> bulundu (takip: tilavet/takip/<id>.json, ses: release 'tilavet') | hata
Ortam: TG_BOT_TOKEN, TG_API_ID, TG_API_HASH, GH_TOKEN, MODEL (vars. large-v3)
"""
import hashlib, json, os, subprocess, sys, tempfile, traceback, urllib.parse, urllib.request
from pathlib import Path

KOK = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(KOK / "scripts"))
sys.path.insert(0, str(Path(__file__).parent))
import tilavet_hizala as H

GEL = KOK / "tilavet" / "gelenler.json"
ZEM = KOK / "tilavet" / "zeminler.json"
TAKIP = KOK / "tilavet" / "takip"
NAMES = json.load(open(KOK / "tilavet" / "data" / "surah_names.json", encoding="utf-8"))


def kimlik(url):
    return hashlib.sha1(url.encode()).hexdigest()[:10]


def tg(metod, **veri):
    tok = os.environ.get("TG_BOT_TOKEN")
    if not tok:
        return
    try:
        r = urllib.request.Request(f"https://api.telegram.org/bot{tok}/{metod}",
                                   data=urllib.parse.urlencode(veri).encode())
        urllib.request.urlopen(r, timeout=60).read()
    except Exception as e:
        print("Telegram:", e)


def kaydet(g):
    GEL.write_text(json.dumps(g, ensure_ascii=False, indent=1), encoding="utf-8")


def release_hazir():
    subprocess.run(["gh", "release", "view", "tilavet"], capture_output=True).returncode == 0 or \
        subprocess.run(["gh", "release", "create", "tilavet", "-t", "Tilavet Video",
                        "-n", "Okuyuş sesleri, zemin videoları ve hazırlanan videolar"], check=True)


def zeminleri_isle():
    """Açıklaması «zemin» olan videoları küçültüp (sessiz, en fazla 3 dk) release'e koyar."""
    z = json.loads(ZEM.read_text(encoding="utf-8")) if ZEM.exists() else {}
    bekleyen = [u for u, v in z.items() if v.get("durum") == "bekliyor"]
    if not bekleyen:
        return
    import cevir
    release_hazir()
    for url in bekleyen:
        v, i = z[url], kimlik(url)
        chat = url[5:].split("/")[0]
        try:
            with tempfile.TemporaryDirectory() as tmp:
                yol, ad = cevir.telegram_indir(url, Path(tmp))
                mp4, jpg = Path(tmp) / f"zemin_{i}.mp4", Path(tmp) / f"zemin_{i}.jpg"
                subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(yol), "-t", "180", "-an",
                                "-vf", "scale='if(gt(iw,ih),-2,1080)':'if(gt(iw,ih),1080,-2)',fps=25",
                                "-c:v", "libx264", "-preset", "veryfast", "-crf", "21", "-movflags", "+faststart",
                                str(mp4)], check=True)
                subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-ss", "1", "-i", str(mp4), "-frames:v", "1",
                                "-vf", "scale=320:-2", str(jpg)], check=True)
                subprocess.run(["gh", "release", "upload", "tilavet", str(mp4), str(jpg), "--clobber"], check=True)
            v.update(durum="hazir", id=i, baslik=v.get("baslik") or ad or "Zemin")
            tg("sendMessage", chat_id=chat, text="🎞 Zemin videosu hazır. Uygulamada «Video yap»tan önce zemin olarak seçebilirsiniz.")
        except BaseException as e:
            traceback.print_exc()
            v.update(durum="hata", id=i, hata=str(e)[:300])
            tg("sendMessage", chat_id=chat, text=f"⚠️ Zemin videosu hazırlanamadı: {str(e)[:200]}")
        ZEM.write_text(json.dumps(z, ensure_ascii=False, indent=1), encoding="utf-8")


def main():
    zeminleri_isle()
    g = json.loads(GEL.read_text(encoding="utf-8")) if GEL.exists() else {}
    secilen = [u for u, v in g.items() if v.get("durum") in ("bekliyor", "yeniden")]
    if not secilen:
        print("Bekleyen okuyuş yok."); return
    import cevir  # Ses Metin'in Telegram indiricisi
    K = H.kuran()
    model = os.environ.get("MODEL") or "large-v3"
    release_hazir()
    for url in secilen:
        v, i = g[url], kimlik(url)
        chat = url[5:].split("/")[0]
        print("==", url, v.get("baslik"))
        try:
            with tempfile.TemporaryDirectory() as tmp:
                yol, ad = cevir.telegram_indir(url, Path(tmp))
                ses = Path(tmp) / f"ses_{i}.m4a"
                subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(yol), "-vn", "-ac", "1",
                                "-c:a", "aac", "-b:a", "128k", str(ses)], check=True)
                tan = H.yaziya_dok(str(ses), model)
                r = H.hizala(K, tan)
                subprocess.run(["gh", "release", "upload", "tilavet", str(ses), "--clobber"], check=True)
            TAKIP.mkdir(exist_ok=True)
            (TAKIP / f"{i}.json").write_text(json.dumps(r, ensure_ascii=False), encoding="utf-8")
            s = r["sure"]
            v.update(durum="bulundu", id=i, sure_no=s, aralik=r["aralik"], guven=r["guven"],
                     ad_tr=NAMES["tr"][s - 1], ad_ar=NAMES["ar"][s - 1], baslik=v.get("baslik") or ad)
            a1, a2 = r["ayetler"][0]["a"], r["ayetler"][-1]["a"]
            tg("sendMessage", chat_id=chat, text=(
                f"✅ Bulundu: {NAMES['tr'][s - 1]} {s}:{a1}" + (f"-{a2}" if a2 != a1 else "") +
                f"  (eşleşme %{round(r['guven'] * 100)})\n📱 Tilavet Video uygulamasında boyut ve meali seçip «Video yap»a basın."))
        except BaseException as e:
            traceback.print_exc()
            v.update(durum="hata", id=i, hata=str(e)[:300])
            tg("sendMessage", chat_id=chat, text=f"⚠️ Okuyuş Kur'an'da bulunamadı: {str(e)[:200]}")
        kaydet(g)


if __name__ == "__main__":
    main()
