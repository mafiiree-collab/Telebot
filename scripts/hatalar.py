"""Bu turda çevrilemeyen işleri hatalar.txt'ye yazar; hazirla.py onları bir daha denemez."""
import json
import os
from pathlib import Path

KOK = Path(__file__).resolve().parent.parent


def main():
    try:
        liste = json.loads(os.environ.get("LISTE") or "[]")
    except Exception:
        liste = []
    biten = set()
    for js in (KOK / "metinler").rglob("*.json"):
        if js.name != "index.json":
            biten.update(p for p in js.stem.split("[")[-1:] if p.endswith("]"))
    biten = {b.rstrip("]") for b in biten}
    f = KOK / "hatalar.txt"
    eski = set(f.read_text(encoding="utf-8").split()) if f.exists() else set()
    yeni = {x["id"] for x in liste if x.get("id") not in biten} - eski
    with open(f, "a", encoding="utf-8") as h:  # dosya her zaman olsun
        h.write("".join(i + "\n" for i in sorted(yeni)))
    print(f"Çevrilemeyen: {len(yeni)}")


if __name__ == "__main__":
    main()
