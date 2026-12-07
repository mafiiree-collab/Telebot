"""metinler/ klasöründeki tüm kayıtların listesini metinler/index.json olarak yazar (uygulama bunu okur)."""
import json
from pathlib import Path

KOK = Path(__file__).resolve().parent.parent
METINLER = KOK / "metinler"


def main():
    liste = []
    for js in sorted(METINLER.rglob("*.json")):
        if "[" not in js.stem:  # index.json, kutuphane.json, ana_surum.json metin değil
            continue
        try:
            v = json.loads(js.read_text(encoding="utf-8"))
        except Exception as e:  # bozuk dosyayı atla
            print(f"Atlandı: {js} ({e})")
            continue
        yol = js.relative_to(KOK).as_posix()
        liste.append({
            "id": v.get("id"), "surum": v.get("surum", ""), "model": v.get("model"),
            "baslik": v.get("baslik"), "hoca": v.get("hoca"),
            "kaynak": v.get("kaynak"), "dil": v.get("dil"), "sure_sn": v.get("sure_sn"),
            "tarih": v.get("tarih"), "ses_dosyasi": v.get("ses_dosyasi"), "temizlendi": bool(v.get("temizlendi")),
            "parca_sayisi": len(v.get("parcalar") or []),
            "json": yol, "txt": yol[:-5] + ".txt",
            "boyut": js.stat().st_size,  # bayt
            "boyut_txt": js.with_suffix(".txt").stat().st_size if js.with_suffix(".txt").exists() else None,
        })
    liste.sort(key=lambda x: (x["hoca"] or "", x["tarih"] or "", x["baslik"] or ""))
    METINLER.mkdir(exist_ok=True)
    (METINLER / "index.json").write_text(json.dumps(liste, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"index.json: {len(liste)} kayıt")


if __name__ == "__main__":
    main()
