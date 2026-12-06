"""Konuşma içindeki Arapça okuyuşu Kur'an metniyle eşleştirir.

Whisper'ın Arapça çıktısı birkaç harf hatalı olsa bile doğru ayeti bulur ve yerine
gerçek Kur'an metnini (harekeli), sure:ayet bilgisini ve meali koyar.
Kur'an metni ilk çalışmada api.alquran.cloud'dan indirilir ve önbelleğe yazılır.
"""
import difflib
import json
import re
import urllib.request
from collections import defaultdict
from pathlib import Path

ONBELLEK = Path.home() / ".cache" / "kuran" / "kuran_v1.json"
KAYNAK = "https://api.alquran.cloud/v1/quran/"
MEALLER = {"tr": "tr.diyanet", "uz": "uz.sodik"}

SURE_TR = ("Fâtiha Bakara Âl-i_İmrân Nisâ Mâide En'âm A'râf Enfâl Tevbe Yûnus Hûd Yûsuf Ra'd İbrâhîm Hicr Nahl "
           "İsrâ Kehf Meryem Tâhâ Enbiyâ Hac Mü'minûn Nûr Furkân Şuarâ Neml Kasas Ankebût Rûm Lokmân Secde Ahzâb "
           "Sebe' Fâtır Yâsîn Sâffât Sâd Zümer Mü'min Fussilet Şûrâ Zuhruf Duhân Câsiye Ahkâf Muhammed Fetih "
           "Hucurât Kâf Zâriyât Tûr Necm Kamer Rahmân Vâkıa Hadîd Mücâdele Haşr Mümtehine Saf Cuma Münâfikûn "
           "Teğâbün Talâk Tahrîm Mülk Kalem Hâkka Meâric Nûh Cin Müzzemmil Müddessir Kıyâme İnsân Mürselât Nebe' "
           "Nâziât Abese Tekvîr İnfitâr Mutaffifîn İnşikâk Bürûc Târık A'lâ Ğâşiye Fecr Beled Şems Leyl Duhâ "
           "İnşirâh Tîn Alak Kadr Beyyine Zilzâl Âdiyât Kâria Tekâsür Asr Hümeze Fîl Kureyş Mâûn Kevser Kâfirûn "
           "Nasr Tebbet İhlâs Felak Nâs").split()
SURE_TR = [x.replace("_", " ") for x in SURE_TR]
assert len(SURE_TR) == 114, len(SURE_TR)

_HAREKE = re.compile(r"[ؐ-ًؚ-ٰٟۖ-ۭـ]")
_HARF = str.maketrans({"أ": "ا", "إ": "ا", "آ": "ا", "ٱ": "ا", "ى": "ي", "ة": "ه", "ؤ": "و", "ئ": "ي", "ء": ""})


def normal(s: str) -> list:
    """Arapça metni karşılaştırma için sadeleştirip kelimelere böler."""
    s = _HAREKE.sub("", s or "").translate(_HARF)
    s = re.sub(r"[^ء-ي\s]", " ", s)
    return s.split()


def arapca_mi(s: str) -> bool:
    harf = re.findall(r"[^\W\d_]", s or "")
    return bool(harf) and sum("؀" <= c <= "ۿ" for c in harf) / len(harf) > 0.6


def _indir(baski):
    with urllib.request.urlopen(KAYNAK + baski, timeout=120) as r:
        return json.load(r)["data"]["surahs"]


def veri_hazirla():
    """{ayetler: [[sure, ayet, sade, harekeli, {dil: meal}], ...]} — bir kere indirilir."""
    if ONBELLEK.exists():
        return json.loads(ONBELLEK.read_text(encoding="utf-8"))
    sade, hareke = _indir("quran-simple-clean"), _indir("quran-simple")
    mealler = {}
    for dil, baski in MEALLER.items():
        try:
            mealler[dil] = {(s["number"], a["numberInSurah"]): a["text"] for s in _indir(baski) for a in s["ayahs"]}
        except Exception as e:
            print(f"Meal indirilemedi ({baski}): {e}")
    besmele = "بسم الله الرحمن الرحيم"
    ayetler = []
    for s1, s2 in zip(sade, hareke):
        for a1, a2 in zip(s1["ayahs"], s2["ayahs"]):
            no, t1, t2 = a1["numberInSurah"], a1["text"], a2["text"]
            # Bazı baskılarda her surenin 1. ayetinin başına besmele eklenmiş: ayıkla
            if s1["number"] not in (1, 9) and no == 1 and normal(t1)[:4] == normal(besmele):
                t1 = " ".join(t1.split()[4:])
                t2 = " ".join(t2.split()[4:])
            ayetler.append([s1["number"], no, t1, t2,
                            {d: m.get((s1["number"], no), "") for d, m in mealler.items()}])
    v = {"ayetler": ayetler}
    ONBELLEK.parent.mkdir(parents=True, exist_ok=True)
    ONBELLEK.write_text(json.dumps(v, ensure_ascii=False), encoding="utf-8")
    return v


class Kuran:
    def __init__(self, veri):
        self.ayetler = veri["ayetler"]
        self.kelime, self.goster, self.hangi = [], [], []  # sade kelime, harekeli kelime, ayet sırası
        for i, (_, _, sade, hareke, _) in enumerate(self.ayetler):
            k = normal(sade)
            g = [t for t in hareke.split() if normal(t)]  # tek başına duran vakıf işaretlerini at
            if len(g) != len(k):  # kelime sayısı tutmazsa sadeyi göster
                g = sade.split() if len(sade.split()) == len(k) else k
            self.kelime += k
            self.goster += g
            self.hangi += [i] * len(k)
        self.ikili = defaultdict(list)
        for p in range(len(self.kelime) - 1):
            self.ikili[(self.kelime[p], self.kelime[p + 1])].append(p)

    def bul(self, metin: str, esik=0.6):
        """Arapça metne en uyan Kur'an bölümünü döndürür (yoksa None)."""
        w = normal(metin)
        if len(w) < 3:
            return None
        oy = defaultdict(int)
        for j in range(len(w) - 1):
            konumlar = self.ikili.get((w[j], w[j + 1]), ())
            if len(konumlar) > 300:  # çok sık geçen ikililer (ör. "الله ان") ayırt etmez
                continue
            for p in konumlar:
                oy[p - j] += 1
        if not oy:
            return self._tekli(w, esik)
        en_iyi = None
        for bas, sayi in sorted(oy.items(), key=lambda x: -x[1])[:8]:
            if sayi < max(1, 0.25 * (len(w) - 1)):
                break
            for uz in {len(w), int(len(w) * 0.85), int(len(w) * 1.15) + 1}:
                for kay in (-2, -1, 0, 1, 2):
                    b = max(0, bas + kay)
                    pencere = self.kelime[b:b + uz]
                    oran = difflib.SequenceMatcher(None, w, pencere, autojunk=False).ratio()
                    if not en_iyi or oran > en_iyi[0]:
                        en_iyi = (oran, b, b + len(pencere))
        if not en_iyi or en_iyi[0] < esik:
            return None
        return self._sonuc(*en_iyi)

    def _tekli(self, w, esik):
        """İkili bulunamazsa (çok kısa / bozuk) kelime kelime yakın eşleşme dener."""
        if len(w) > 6:
            return None
        en_iyi = None
        for i, a in enumerate(self.ayetler):
            k = normal(a[2])
            if abs(len(k) - len(w)) > 2:
                continue
            oran = difflib.SequenceMatcher(None, " ".join(w), " ".join(k), autojunk=False).ratio()
            if not en_iyi or oran > en_iyi[0]:
                bas = self.hangi.index(i)
                en_iyi = (oran, bas, bas + len(k))
        return self._sonuc(*en_iyi) if en_iyi and en_iyi[0] >= max(esik, 0.75) else None

    def _sonuc(self, oran, bas, son):
        i1, i2 = self.hangi[bas], self.hangi[son - 1]
        a1, a2 = self.ayetler[i1], self.ayetler[i2]
        ayet_bas = self.hangi.index(i1)
        ayet_son = len(self.hangi) - 1 - self.hangi[::-1].index(i2)
        bas_eksik, son_eksik = bas > ayet_bas, son - 1 < ayet_son
        ref = f"{a1[0]}:{a1[1]}" + ("" if i1 == i2 else (f"-{a2[1]}" if a1[0] == a2[0] else f" – {a2[0]}:{a2[1]}"))
        return {
            "oran": round(oran, 2), "sure": a1[0], "sure_adi": SURE_TR[a1[0] - 1], "ref": ref,
            "metin": " ".join(self.goster[bas:son]), "eksik": bas_eksik or son_eksik,
            "bas_eksik": bas_eksik, "son_eksik": son_eksik,
            "meal": {d: " ".join(self.ayetler[i][4].get(d, "") for i in range(i1, i2 + 1)).strip()
                     for d in MEALLER},
        }


def bicimle(s: dict, dil: str) -> str:
    """Metne yazılacak ayet satırı."""
    ust = f"﴿{'… ' if s['bas_eksik'] else ''}{s['metin']}{' …' if s['son_eksik'] else ''}﴾ ({s['sure_adi']} {s['ref']})"
    meal = s["meal"].get(dil) or s["meal"].get("tr") or ""
    return ust + (f"\n  Meal: {meal}" if meal else "")
