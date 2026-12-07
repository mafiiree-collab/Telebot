"""linkler.txt dosyasını okur, henüz çevrilmemiş linkleri GitHub'a iş listesi olarak verir."""
import hashlib
import json
import math
import os
import re
from pathlib import Path

KOK = Path(__file__).resolve().parent.parent
LINKLER = KOK / "linkler.txt"
METINLER = KOK / "metinler"
EN_FAZLA = 250  # GitHub tek seferde en fazla 256 iş kabul eder
BOLME_ESIGI = 40 * 60   # bundan uzun sesler (süresi biliniyorsa) parçalara bölünür
PARCA_SURESI = 12 * 60  # hedef parça uzunluğu
EN_FAZLA_PARCA = 20     # GitHub aynı anda 20 iş çalıştırır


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
    return METINLER.exists() and any(METINLER.rglob(f"*[[]{i}[]].json"))


def hatalilar():
    """Daha önce çevrilemeyen linkler tekrar tekrar denenmesin (satırı silerek yeniden denenir)."""
    f = KOK / "hatalar.txt"
    return set(f.read_text(encoding="utf-8").split()) if f.exists() else set()


def yarim_bilgisi(anahtar: str):
    f = KOK / "yarim" / f"{anahtar}.json"
    try:
        return json.loads(f.read_text(encoding="utf-8")) if f.exists() else None
    except Exception:
        return None


def sureler():
    """Telegram botu ve uygulama yüklemeleri sesin süresini telegram/dosyalar.json'a yazar."""
    try:
        return {k: v.get("sure") for k, v in json.loads((KOK / "telegram" / "dosyalar.json").read_text(encoding="utf-8")).items()}
    except Exception:
        return {}


def bol(is_, sure, zorla=None):
    """Uzun sesi aynı anda çevrilecek parça işlerine çevirir (sonra kaydet adımında birleştirilir).
    zorla: 'id#4' gibi elle istenen parça sayısı."""
    if is_["devam"] or not (zorla or (sure and sure >= BOLME_ESIGI)):
        return [{**is_, "parca": "", "parca_sayisi": "", "ad_ek": ""}]
    n = max(2, min(EN_FAZLA_PARCA, zorla or math.ceil(sure / PARCA_SURESI)))
    return [{**is_, "parca": k, "parca_sayisi": n, "ad_ek": f" · {k + 1}/{n}"} for k in range(n)]


def surum_var_mi(i: str, model: str) -> bool:
    return METINLER.exists() and any(METINLER.rglob(f"*[[]{i}~{model}[]].json"))


def main():
    """SECILEN: 'hepsi' → bekleyen hepsi (hatalılar hariç)
                'id1,id2'     → sadece onlar (hatalı olsa da)
                'id@model'    → bitmiş bir sesi başka modelle çevir (yeni sürüm, eskisi silinmez)"""
    secilen = (os.environ.get("SECILEN") or "hepsi").strip()
    hepsi = secilen.lower() in ("", "hepsi")
    acik, surumler, zorla = set(), {}, {}
    for x in ([] if hepsi else secilen.split(",")):
        x = x.strip()
        if "#" in x:  # elle parça sayısı: id#4 ya da id@model#4
            x, n = x.split("#", 1)
            zorla[x.split("@")[0]] = int(n) if n.isdigit() else None
        if "@" in x:
            i, m = x.split("@", 1)
            surumler.setdefault(i, []).append(m)
        elif x:
            acik.add(x)
    gorulen = hatalilar() if hepsi else set()
    bolunsun = os.environ.get("BOL", "true") != "false"
    sure = sureler() if bolunsun else {}
    liste, eklenen = [], set()
    for is_ in oku():
        i = is_["id"]
        if i in eklenen:
            continue
        eklenen.add(i)
        # Yeni sürüm istekleri
        for m in surumler.get(i, []):
            if surum_var_mi(i, m):
                print(f"  {i}: '{m}' sürümü zaten var, atlandı")
                continue
            y = yarim_bilgisi(f"{i}~{m}")
            liste += bol({**is_, "model": m, "surum": m, "devam": bool(y)}, sure.get(is_["url"]), zorla.get(i))
        # Normal çeviri
        if (not hepsi and i not in acik) or i in gorulen or bitmis_mi(i):
            continue
        y = yarim_bilgisi(i)
        liste += bol({**is_, "model": (y or {}).get("model", ""), "surum": "", "devam": bool(y)}, sure.get(is_["url"]), zorla.get(i))
    liste = liste[:EN_FAZLA]
    print(f"Çevrilecek ses sayısı: {len(liste)}")
    for x in liste:
        print(f"  [{x['dil']}] {x['hoca']}: {x['url']}" + (f"  → yeni sürüm: {x['surum']}" if x["surum"] else "")
              + ("  (kaldığı yerden devam)" if x["devam"] else "") + (f"  parça{x['ad_ek']}" if x["ad_ek"] else ""))
    cikis = os.environ.get("GITHUB_OUTPUT")
    if cikis:
        with open(cikis, "a", encoding="utf-8") as f:
            f.write(f"liste={json.dumps(liste, ensure_ascii=False)}\n")
            f.write(f"sayi={len(liste)}\n")


if __name__ == "__main__":
    main()
