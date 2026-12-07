"""Parçalara bölünerek çevrilen uzun sesleri tek metinde birleştirir (kaydet adımında).

gelen/parca/<anahtar>.<k>.json  →  gelen/cikti/<hoca>/<başlık> [<anahtar>].{txt,srt,json}
Eksik parça varsa birleştirmez; gelen/hata/<anahtar>.json'a sebebini yazar.
"""
import json
from datetime import datetime, timezone
from pathlib import Path

import cikti

GELEN = Path("gelen")


def main():
    gruplar = {}
    for f in sorted((GELEN / "parca").glob("*.json")) if (GELEN / "parca").exists() else []:
        try:
            v = json.loads(f.read_text(encoding="utf-8"))
        except Exception:
            continue
        anahtar = v["id"] + (f"~{v['surum']}" if v.get("surum") else "")
        gruplar.setdefault(anahtar, {})[v["parca"]] = v
    hata_k = GELEN / "hata"
    for anahtar, p in gruplar.items():
        n = next(iter(p.values()))["parca_sayisi"]
        parca_hatalari = sorted(hata_k.glob(f"{anahtar}_p*.json")) if hata_k.exists() else []
        if len(p) < n:
            eksik = [str(k + 1) for k in range(n) if k not in p]
            ilk = ""
            for h in parca_hatalari:
                try:
                    ilk = ilk or json.loads(h.read_text(encoding="utf-8")).get("mesaj", "")
                except Exception:
                    pass
            hata_k.mkdir(parents=True, exist_ok=True)
            v0 = next(iter(p.values()))
            (hata_k / f"{anahtar}.json").write_text(json.dumps({
                "id": v0["id"], "surum": v0.get("surum", ""), "tur": "ParcaEksik",
                "mesaj": f"{n} parçanın {len(eksik)} tanesi çevrilemedi (parça {', '.join(eksik)}). " + ilk,
                "tarih": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M")}, ensure_ascii=False), encoding="utf-8")
            print(f"{anahtar}: eksik parça {eksik}, birleştirilmedi")
        else:
            sirali = [p[k] for k in range(n)]
            v0 = sirali[0]
            parcalar = [x for v in sirali for x in v["parcalar"]]
            parcalar.sort(key=lambda x: x["bas"])
            cikti.yaz(GELEN / "cikti", v0["hoca"], v0["baslik"], anahtar, {
                "id": v0["id"], "surum": v0.get("surum", ""), "baslik": v0["baslik"], "hoca": v0["hoca"],
                "kaynak": v0["kaynak"], "dil": v0["dil"], "sure_sn": v0["sure_sn"], "model": v0["model"],
                "tarih": datetime.now(timezone.utc).strftime("%Y-%m-%d"), "ses_dosyasi": v0.get("ses_dosyasi"),
                "temizlendi": bool(v0.get("temizle")), "parcalar": parcalar, "tur": 1, "parca_sayisi": n})
            print(f"{anahtar}: {n} parça birleştirildi ({len(parcalar)} cümle)")
        for h in parca_hatalari:  # parça hataları uygulamada tek kayıt olarak görünsün
            h.unlink()


if __name__ == "__main__":
    main()
