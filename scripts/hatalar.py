"""Bir çeviri turunun sonucunu toparlar.

- Biten işlerin yarım dosyalarını siler.
- Süre sınırında kendisi duran işleri 'devam' listesine koyar (iş akışı onları yeniden başlatır).
- Ne bitmiş ne yarım kalmış işleri hatalar.txt'ye yazar (bir daha kendiliğinden denenmez).
"""
import json
import os
from pathlib import Path

KOK = Path(__file__).resolve().parent.parent
EN_FAZLA_TUR = 6  # aynı ses en fazla bu kadar kez kendiliğinden devam ettirilir


def main():
    try:
        liste = json.loads(os.environ.get("LISTE") or "[]")
    except Exception:
        liste = []
    biten = set()
    for js in (KOK / "metinler").rglob("*.json"):
        if js.name != "index.json" and "[" in js.stem:
            biten.add(js.stem.rsplit("[", 1)[1].rstrip("]"))

    yarim_k = KOK / "yarim"
    yarim_k.mkdir(exist_ok=True)
    for i in biten:
        (yarim_k / f"{i}.json").unlink(missing_ok=True)
        (KOK / "hata_detay" / f"{i}.json").unlink(missing_ok=True)
    yarim = {}
    for f in yarim_k.glob("*.json"):
        try:
            yarim[f.stem] = json.loads(f.read_text(encoding="utf-8"))
        except Exception:
            pass

    devam, hata = [], set()
    for x in liste:
        i = x.get("id") + (f"~{x['surum']}" if x.get("surum") else "")  # sürümler "id~model"
        if i in biten:
            continue
        if i in yarim:
            y = yarim[i]
            if y.get("durdurma") == "otomatik" and y.get("tur", 1) < EN_FAZLA_TUR:
                devam.append(i.replace("~", "@"))  # yeniden başlatma biçimi: id ya da id@model
        elif not x.get("surum"):
            hata.add(i)

    f = KOK / "hatalar.txt"
    eski = set(f.read_text(encoding="utf-8").split()) if f.exists() else set()
    yeni = sorted(((eski - biten - set(yarim)) | hata))
    f.write_text("".join(i + "\n" for i in yeni), encoding="utf-8")
    print(f"Biten: {len(biten & {x.get('id') + (('~' + x['surum']) if x.get('surum') else '') for x in liste})}, yarım: {len(yarim)}, devam: {len(devam)}, hata: {len(hata)}")
    cikis = os.environ.get("GITHUB_OUTPUT")
    if cikis:
        with open(cikis, "a") as h:
            h.write(f"devam={','.join(devam)}\n")


if __name__ == "__main__":
    main()
