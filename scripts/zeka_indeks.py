"""zeka/ozetler.json (uygulama özetleri ve kategori önerilerini buradan okur) ve
zeka/anlam.json (anlam araması yapılabilecek metinler) dosyalarını yazar.
Artık kütüphanede olmayan metinlerin yapay zekâ dosyalarını siler."""
import json

from zeka import METINLER, ZEKA, oku_json


def main():
    var = {x.get("id") for x in oku_json(METINLER / "index.json", [])}
    ozetler, anlam = {}, {}
    for f in sorted((ZEKA / "ozet").glob("*.json")) if (ZEKA / "ozet").exists() else []:
        if f.stem not in var:
            f.unlink()
            continue
        v = oku_json(f, {})
        ozetler[f.stem] = {k: v.get(k) for k in ("surum", "imza", "ozet", "maddeler", "etiketler", "baslik", "kategori", "tarih")}
    for f in sorted((ZEKA / "anlam").glob("*.json")) if (ZEKA / "anlam").exists() else []:
        if f.stem not in var:
            f.unlink()
            f.with_suffix(".bin").unlink(missing_ok=True)
            continue
        v = oku_json(f, {})
        anlam[f.stem] = {"surum": v.get("surum"), "imza": v.get("imza"), "n": len(v.get("bloklar") or []),
                         "model": v.get("model")}
    ZEKA.mkdir(exist_ok=True)
    (ZEKA / "ozetler.json").write_text(json.dumps(ozetler, ensure_ascii=False, indent=1), encoding="utf-8")
    (ZEKA / "anlam.json").write_text(json.dumps(anlam, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"özet: {len(ozetler)}, anlam: {len(anlam)}")


if __name__ == "__main__":
    main()
