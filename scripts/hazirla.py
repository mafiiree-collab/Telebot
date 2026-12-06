"""linkler.txt dosyasını okur, henüz çevrilmemiş linkleri GitHub'a iş listesi olarak verir."""
import hashlib
import json
import os
import re
from pathlib import Path

KOK = Path(__file__).resolve().parent.parent
LINKLER = KOK / "linkler.txt"
METINLER = KOK / "metinler"
EN_FAZLA = 200  # tek seferde en fazla bu kadar ses


def temiz_ad(ad: str) -> str:
    ad = re.sub(r"[^\w\s\-.]", "", ad, flags=re.UNICODE).strip()
    return re.sub(r"\s+", " ", ad) or "Bilinmeyen"


def link_id(url: str) -> str:
    return hashlib.sha1(url.strip().encode("utf-8")).hexdigest()[:10]


def oku():
    hoca = "Genel"
    isler = []
    for satir in LINKLER.read_text(encoding="utf-8").splitlines():
        satir = satir.strip()
        if not satir or satir.startswith("#"):
            continue
        if satir.lower().startswith("hoca:"):
            hoca = temiz_ad(satir.split(":", 1)[1])
            continue
        # Biçim:  [tr|uz] [Başlık |] https://...
        dil = "oto"
        m = re.match(r"^(tr|uz)\s+(.+)$", satir, re.I)
        if m:
            dil, satir = m.group(1).lower(), m.group(2).strip()
        u = re.search(r"(?:https?|tg)://\S+", satir)
        if not u:
            continue
        url = u.group(0)
        baslik = (satir[:u.start()] + " " + satir[u.end():]).replace("|", " ")
        baslik = re.sub(r"\s+", " ", baslik).strip(" -–:\t")
        isler.append({"id": link_id(url), "url": url, "dil": dil, "hoca": hoca, "baslik": baslik})
    return isler


def bitmis_mi(i: str) -> bool:
    return METINLER.exists() and any(METINLER.rglob(f"*{i}*.json"))


def hatalilar():
    """Daha önce çevrilemeyen linkler tekrar tekrar denenmesin (satırı silerek yeniden denenir)."""
    f = KOK / "hatalar.txt"
    return set(f.read_text(encoding="utf-8").split()) if f.exists() else set()


def main():
    gorulen, liste = hatalilar(), []
    for is_ in oku():
        if is_["id"] in gorulen or bitmis_mi(is_["id"]):
            continue
        gorulen.add(is_["id"])
        liste.append(is_)
    liste = liste[:EN_FAZLA]
    print(f"Çevrilecek ses sayısı: {len(liste)}")
    for x in liste:
        print(f"  [{x['dil']}] {x['hoca']}: {x['url']}")
    cikis = os.environ.get("GITHUB_OUTPUT")
    if cikis:
        with open(cikis, "a", encoding="utf-8") as f:
            f.write(f"liste={json.dumps(liste, ensure_ascii=False)}\n")
            f.write(f"sayi={len(liste)}\n")


if __name__ == "__main__":
    main()
