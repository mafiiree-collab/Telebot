"""Canlı ilerleme: her çeviri işi, 'ilerleme' etiketli issue'ya kendi yorumunu yazar ve günceller.

Uygulama bu yorumları okuyup yüzdeyi gösterir. Uygulama yoruma "dur": true eklerse
iş bunu görür, o ana kadarki kısmı kaydedip durur.
Kullanım (CLI):  python3 ilerleme.py temizle   (LISTE ve ISSUE ortam değişkenleriyle)
"""
import json
import os
import re
import sys
import time
import urllib.request

API = "https://api.github.com"
ISARET = "<!--sesmetin:{}-->"


def _istek(yontem, yol, veri=None):
    token, depo = os.environ.get("GH_TOKEN"), os.environ.get("GITHUB_REPOSITORY")
    if not (token and depo):
        return None
    istek = urllib.request.Request(
        f"{API}/repos/{depo}{yol}", method=yontem,
        data=json.dumps(veri).encode() if veri is not None else None,
        headers={"Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json",
                 "Content-Type": "application/json", "User-Agent": "sesmetin"})
    with urllib.request.urlopen(istek, timeout=30) as r:
        govde = r.read()
        return json.loads(govde) if govde else {}


def govde_yap(id_, bilgi):
    return ISARET.format(id_) + "\n```json\n" + json.dumps(bilgi, ensure_ascii=False) + "\n```"


def govde_coz(metin):
    m = re.search(r"```json\s*(\{.*\})\s*```", metin or "", re.S)
    try:
        return json.loads(m.group(1)) if m else {}
    except Exception:
        return {}


class Ilerleme:
    """Bir işin yüzdesini en fazla `aralik` saniyede bir günceller (GitHub istek sınırı için)."""

    def __init__(self, id_, baslik, hoca, model, aralik=180):
        self.id, self.aralik = id_, aralik
        self.issue = os.environ.get("ILERLEME_ISSUE")
        self.bilgi = {"id": id_, "baslik": baslik, "hoca": hoca, "model": model, "asama": "başlıyor", "yuzde": 0,
                      "basladi": int(os.environ.get("BASLANGIC") or time.time()),
                      "run": os.environ.get("GITHUB_RUN_ID"), "dur": False}
        self.yorum, self.son = None, 0
        self.dur_istendi = False
        try:
            if self.issue:
                self.yorum = _istek("POST", f"/issues/{self.issue}/comments", {"body": govde_yap(id_, self.bilgi)})["id"]
        except Exception as e:
            print("İlerleme yorumu açılamadı:", e)

    def guncelle(self, asama=None, yuzde=None, zorla=False, **ek):
        if asama is not None:
            if asama != self.bilgi["asama"] and "ayrinti" not in ek:
                self.bilgi.pop("ayrinti", None)  # yeni aşamada eski sayaç görünmesin
            zorla = zorla or asama != self.bilgi["asama"]
            self.bilgi["asama"] = asama
        if yuzde is not None:
            self.bilgi["yuzde"] = round(max(0.0, min(100.0, yuzde)), 1)
        self.bilgi.update(ek)
        if not self.yorum or (not zorla and time.time() - self.son < self.aralik):
            return
        self.son = time.time()
        try:
            # Önce uygulama "dur" dedi mi bak, sonra güncelle (bayrağı silmeden)
            simdiki = govde_coz(_istek("GET", f"/issues/comments/{self.yorum}").get("body"))
            if simdiki.get("dur"):
                self.dur_istendi = True
                self.bilgi["dur"] = True
            _istek("PATCH", f"/issues/comments/{self.yorum}", {"body": govde_yap(self.id, self.bilgi)})
        except Exception as e:
            print("İlerleme güncellenemedi:", e)

    def adim(self, metin):
        """Biten bir adımı uygulamadaki zaman çizelgesine yazar (ör. "Metne çevirme bitti · 210 cümle")."""
        print("✓", metin)
        l = self.bilgi.setdefault("adimlar", [])
        l.append([int(time.time()), metin])
        del l[:-15]
        self.guncelle(zorla=True)

    def bitir(self, basarili=True):
        try:
            if self.yorum and self.bilgi.get("parca") is not None:
                # bölünmüş seste biten parça yüzdesini korur (uygulama toplam yüzdeyi hesaplar); pano sonda temizlenir
                self.guncelle("parça bitti" if basarili else "parça hatalı", 100 if basarili else self.bilgi["yuzde"], zorla=True)
            elif self.yorum:
                _istek("DELETE", f"/issues/comments/{self.yorum}")
        except Exception as e:
            print("İlerleme yorumu silinemedi:", e)


def temizle():
    """İş çökmüş/iptal edilmişse kalan yorumları siler."""
    issue = os.environ.get("ISSUE")
    try:
        ids = {x["id"] for x in json.loads(os.environ.get("LISTE") or "[]")}
    except Exception:
        ids = set()
    if not issue or not ids:
        return
    sayfa = 1
    while True:
        yorumlar = _istek("GET", f"/issues/{issue}/comments?per_page=100&page={sayfa}") or []
        for y in yorumlar:
            m = re.match(r"<!--sesmetin:(\w+)-->", y.get("body") or "")
            if m and re.sub(r"_p\d+$", "", m.group(1)) in ids:
                _istek("DELETE", f"/issues/comments/{y['id']}")
        if len(yorumlar) < 100:
            break
        sayfa += 1


def temizle_onek(onek):
    """Bu çalışmanın (GITHUB_RUN_ID) 'onek' ile başlayan yorumlarını siler (yapay zekâ işleri için)."""
    issue, run = os.environ.get("ISSUE"), os.environ.get("GITHUB_RUN_ID")
    if not issue:
        return
    sayfa = 1
    while True:
        yorumlar = _istek("GET", f"/issues/{issue}/comments?per_page=100&page={sayfa}") or []
        for y in yorumlar:
            m = re.match(r"<!--sesmetin:(\w+)-->", y.get("body") or "")
            if m and m.group(1).startswith(onek) and str(govde_coz(y.get("body")).get("run")) == str(run):
                _istek("DELETE", f"/issues/comments/{y['id']}")
        if len(yorumlar) < 100:
            break
        sayfa += 1


if __name__ == "__main__" and sys.argv[1:] == ["temizle"]:
    temizle()
if __name__ == "__main__" and sys.argv[1:2] == ["temizle_onek"]:
    temizle_onek(sys.argv[2])
