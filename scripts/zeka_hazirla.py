"""Hangi metinlerin özeti / anlam vektörü eksik ya da eski? Onları en fazla 20 gruba böler.

Ortam: SECILEN ('hepsi' ya da virgülle kimlikler), IS (hepsi|ozet|anlam), YENIDEN ('true' ise var olanı da yeniden yap)
Çıktı (GITHUB_OUTPUT): gruplar=[{"grup":1,"idler":"a,b"},...], sayi, kalan
"""
import json
import math
import os

from zeka import KOK, METINLER, ZEKA, imza, kaynak_sec, oku_json

GRUP = 20
EN_FAZLA = 400  # bir turda; fazlası sonraki tura kalır


def main():
    secilen = (os.environ.get("SECILEN") or "hepsi").strip()
    is_ = os.environ.get("IS") or "hepsi"
    yeniden = os.environ.get("YENIDEN") == "true"
    index = oku_json(METINLER / "index.json", [])
    ana = oku_json(METINLER / "ana_surum.json", {})
    idler = list(dict.fromkeys(x["id"] for x in index if x.get("id")))
    if secilen not in ("", "hepsi"):
        istenen = {s.strip() for s in secilen.split(",")}
        idler = [i for i in idler if i in istenen]

    def eksik(tur, i, im):
        if yeniden:
            return True
        return oku_json(ZEKA / tur / f"{i}.json", {}).get("imza") != im

    is_listesi = []
    if is_ == "duzelt":  # anlamla düzeltme sadece istenen metinlere yapılır (kendiliğinden değil)
        if secilen in ("", "hepsi"):
            idler = []
        is_listesi = idler
        idler = []
    for i in idler:
        x = kaynak_sec(i, index, ana)
        yol = KOK / x["json"]
        if not yol.exists():
            continue
        im = imza(yol)
        lazim = [t for t in (["ozet", "anlam"] if is_ == "hepsi" else [is_]) if eksik(t, i, im)]
        if lazim:
            is_listesi.append(i)
    kalan = max(0, len(is_listesi) - EN_FAZLA)
    is_listesi = is_listesi[:EN_FAZLA]
    n = min(GRUP, len(is_listesi))
    gruplar = []
    if n:
        boy = math.ceil(len(is_listesi) / n)
        gruplar = [{"grup": g + 1, "idler": ",".join(is_listesi[g * boy:(g + 1) * boy])}
                   for g in range(n) if is_listesi[g * boy:(g + 1) * boy]]
    print(f"Yapılacak: {len(is_listesi)} metin, {len(gruplar)} grup (kalan {kalan})")
    cikis = os.environ.get("GITHUB_OUTPUT")
    if cikis:
        with open(cikis, "a") as h:
            h.write(f"gruplar={json.dumps(gruplar)}\nsayi={len(is_listesi)}\nkalan={kalan}\n")


if __name__ == "__main__":
    main()
