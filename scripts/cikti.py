"""Bitmiş bir çevirinin dosyalarını yazar: .txt (okumak için), .srt (altyazı), .json (uygulama)."""
import json
import re
from pathlib import Path

DILLER = {"tr": "Türkçe", "uz": "Özbekçe"}


def temiz_ad(ad: str, uzunluk=80) -> str:
    ad = re.sub(r"[^\w\s\-.]", "", ad or "", flags=re.UNICODE).strip()
    return re.sub(r"\s+", " ", ad)[:uzunluk].strip() or "ses"


def zaman(sn: float, srt=False) -> str:
    ms = int(round(sn * 1000))
    s, ms = divmod(ms, 1000)
    d, s = divmod(s, 60)
    sa, d = divmod(d, 60)
    return f"{sa:02}:{d:02}:{s:02},{ms:03}" if srt else f"{sa:02}:{d:02}:{s:02}"


def yaz(kok: Path, hoca, baslik, anahtar, v):
    """v: json içeriği (id, surum, baslik, hoca, kaynak, dil, sure_sn, model, tarih, ses_dosyasi, temizlendi, parcalar, tur)"""
    parcalar, dil = v["parcalar"], v["dil"]
    hedef = kok / temiz_ad(hoca)
    hedef.mkdir(parents=True, exist_ok=True)
    ad = f"{temiz_ad(baslik)} [{anahtar}]"
    sure = zaman(v["sure_sn"])

    # 1) Düz metin (okumak için)
    with open(hedef / f"{ad}.txt", "w", encoding="utf-8") as f:
        f.write(f"Başlık: {baslik}\nHoca: {hoca}\nKaynak: {v['kaynak']}\n")
        f.write(f"Dil: {DILLER.get(dil, dil)}  |  Süre: {sure}  |  Model: {v['model']}"
                f"{' (ses temizlendi)' if v.get('temizlendi') else ''}  |  Tarih: {v['tarih']}\n")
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

    # 2) Zamanlı altyazı
    with open(hedef / f"{ad}.srt", "w", encoding="utf-8") as f:
        for n, x in enumerate(parcalar, 1):
            meal = x.get("ayet", {}).get("meal")
            f.write(f"{n}\n{zaman(x['bas'], True)} --> {zaman(x['son'], True)}\n{x['metin']}\n"
                    + (f"Meal: {meal}\n" if meal else "") + "\n")

    # 3) Makine için (uygulama, arama)
    with open(hedef / f"{ad}.json", "w", encoding="utf-8") as f:
        json.dump(v, f, ensure_ascii=False, indent=1)
    print(f"Bitti: {hedef / ad} ({len(parcalar)} parça, {sure})")
