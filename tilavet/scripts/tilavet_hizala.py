#!/usr/bin/env python3
"""Kullanıcının okuyuş sesini Kur'an'da bulur ve her kelimeye zaman verir.

1) faster-whisper large-v3 (Arapça, kelime zamanlı) sesi yazıya döker
2) Tanınan kelimeler 3'lü kelime grupları ile Kur'an'da aranır -> sure + ayet aralığı
3) Tanınan kelimeler Kur'an kelimeleriyle sıra sıra eşleştirilir (harf hatalarına toleranslı)
4) Eşleşmeyen Kur'an kelimelerine komşularından, harf uzunluğuna göre zaman dağıtılır

Çıktı (tilavet_video.py girdisi):
  {"sure":48, "ayetler":[{"a":4,"k":[[bas_ms,son_ms],...]}, ...], "guven":0.93}
Kullanım:  python tilavet_hizala.py ses.mp3 takip.json [--model large-v3]
"""
import difflib, json, os, re, sys
from collections import Counter, defaultdict

HERE = os.path.dirname(os.path.abspath(__file__))
D = os.path.join(HERE, "..", "data")
MARK = re.compile(r"^[ۖ-ۭ٠-٩۰-۹\d]+$")
_HAREKE = re.compile("[ؐ-ًؚ-ٰٟۖ-ۭـ]")
_HARF = str.maketrans({"أ": "ا", "إ": "ا", "آ": "ا", "ٱ": "ا", "ى": "ي", "ة": "ه", "ؤ": "و", "ئ": "ي", "ء": ""})


def normal(w):
    w = _HAREKE.sub("", w or "").translate(_HARF)
    return re.sub("[^ء-ي]", "", w)


def kuran():
    """Bütün Kur'an kelimeleri: (sure, ayet, sıra, yazı, sade)."""
    Q = json.load(open(os.path.join(D, "quran_ar.json"), encoding="utf-8"))
    out = []
    for s, sure in enumerate(Q, 1):
        for a, ayet in enumerate(sure, 1):
            i = 0
            for t in ayet.split():
                if MARK.match(t):
                    continue
                out.append((s, a, i, t, normal(t)))
                i += 1
    return out


from functools import lru_cache


@lru_cache(maxsize=500000)
def benzer(a, b):
    if a == b:
        return 1.0
    return difflib.SequenceMatcher(None, a, b, autojunk=False).ratio()


def yaziya_dok(ses, model="large-v3"):
    from faster_whisper import WhisperModel
    # Ses Metin'le aynı önbellek (~/.cache/sm/hf): model bir kez iner
    m = WhisperModel(model, device="cpu", compute_type="int8", cpu_threads=os.cpu_count() or 4,
                     download_root=os.path.expanduser("~/.cache/sm/hf"))
    segs, _ = m.transcribe(ses, language="ar", word_timestamps=True, beam_size=5,
                           vad_filter=True, condition_on_previous_text=False,
                           initial_prompt="بسم الله الرحمن الرحيم")
    out = []
    for sg in segs:
        for w in sg.words or []:
            for parca in w.word.split():
                n = normal(parca)
                if n:
                    out.append((n, int(w.start * 1000), int(w.end * 1000)))
    return out


_IDX = {}


def _indeks(K, n):
    if n not in _IDX:
        idx = defaultdict(list)
        for g in range(len(K) - n + 1):
            idx[tuple(K[g + x][4] for x in range(n))].append(g)
        _IDX[n] = idx
    return _IDX[n]


def adaylar(K, tan, kac=6):
    """Tanınan kelimelerin Kur'an'da olabileceği yerler (en çok oy alan köşegenler)."""
    oy = Counter()
    for n, agirlik, sinir in ((3, 1.0, 60), (2, 0.35, 25)):
        idx = _indeks(K, n)
        for i in range(len(tan) - n + 1):
            hits = idx.get(tuple(tan[i + x][0] for x in range(n)), [])
            if len(hits) > sinir:  # çok sık geçen kalıplar yanıltmasın
                continue
            for g in hits:
                oy[(g - i) // 8] += agirlik
    out = []
    for k, _ in oy.most_common(40):
        if all(abs(k - o) > 2 for o in out):
            out.append(k)
        if len(out) >= kac:
            break
    return [(max(0, k * 8 - 8), min(len(K) - 1, k * 8 + int(len(tan) * 1.3) + 24)) for k in out]


ONEK = [normal(x) for x in "اعوذ بالله من الشيطان الرجيم بسم الله الرحمن الرحيم".split()]


def onek_ayir(tan):
    """Baştaki eûzü-besmele kelimelerini ayırır (sure içinde yanlış yere yapışmasınlar)."""
    i = j = 0
    while i < len(tan) and j < len(ONEK):
        if benzer(tan[i][0], ONEK[j]) > 0.7:
            i += 1; j += 1
        elif j < len(ONEK) - 1 and benzer(tan[i][0], ONEK[j + 1]) > 0.7:
            j += 1
        else:
            break
    return i


def hizala(K, tan):
    k = onek_ayir(tan)
    if k and len(tan) - k >= 3:
        r = _hizala(K, tan[k:])
        # Fâtiha'da besmele 1. ayettir: o zaman besmeleyle yeniden
        if r["sure"] == 1 and r["ayetler"][0]["a"] <= 2:
            return _hizala(K, tan)
        return r
    return _hizala(K, tan)


def _hizala(K, tan):
    en_iyi = None
    for bas, son in adaylar(K, tan):
        try:
            puan, r = pencere(K, tan, bas, son)
        except ValueError:
            continue
        if not en_iyi or puan > en_iyi[0]:
            en_iyi = (puan, r)
    if not en_iyi:
        raise SystemExit("Okuyuş Kur'an'da bulunamadı.")
    return en_iyi[1]


def pencere(K, tan, bas, son):
    # ayet sınırlarına genişlet (1 ayet önce / sonra pay)
    while bas > 0 and K[bas][2] != 0:
        bas -= 1
    while son < len(K) - 1 and K[son + 1][2] != 0:
        son += 1
    parca = K[bas:son + 1]
    # Needleman-Wunsch benzeri dinamik eşleştirme (benzerlik > 0.6 ise eşleşme)
    n, m = len(tan), len(parca)
    GAP = -0.45
    import array
    sk = [array.array("f", [0.0] * (m + 1)) for _ in range(n + 1)]
    yon = [bytearray(m + 1) for _ in range(n + 1)]
    for i in range(1, n + 1):
        sk[i][0] = sk[i - 1][0] + GAP * 0.3  # baştaki fazla kelimeler (eûzü, besmele) ucuz
        yon[i][0] = 1
    for j in range(1, m + 1):
        sk[0][j] = 0.0  # Kur'an parçasının başı atlanabilir (serbest başlangıç)
        yon[0][j] = 2
    for i in range(1, n + 1):
        ti = tan[i - 1][0]
        si, sp, yi = sk[i], sk[i - 1], yon[i]
        for j in range(1, m + 1):
            b = benzer(ti, parca[j - 1][4])
            d = sp[j - 1] + (b * 2 - 1 if b > 0.6 else -0.8)
            u = sp[j] + GAP
            l = si[j - 1] + GAP
            if d >= u and d >= l:
                si[j], yi[j] = d, 0
            elif u >= l:
                si[j], yi[j] = u, 1
            else:
                si[j], yi[j] = l, 2
    # serbest bitiş: son satırdaki en iyi sütun
    j = max(range(m + 1), key=lambda c: sk[n][c])
    i = n
    eslesme = {}
    while i > 0 and j > 0:
        y = yon[i][j]
        if y == 0:
            b = benzer(tan[i - 1][0], parca[j - 1][4])
            if b > 0.6:
                eslesme[j - 1] = (tan[i - 1][1], tan[i - 1][2], b)
            i, j = i - 1, j - 1
        elif y == 1:
            i -= 1
        else:
            j -= 1
    if len(eslesme) < 2:
        raise ValueError("eşleşme yok")
    puan = sum(v[2] for v in eslesme.values())
    # kenarlarda tek başına kalan eşleşmeleri at (eûzü/besmele yanlış ayete yapışmasın)
    js = sorted(eslesme)
    while len(js) > 2 and (eslesme[js[0]][2] < 0.7 or js[1] - js[0] > 2):
        eslesme.pop(js.pop(0))
    while len(js) > 2 and (eslesme[js[-1]][2] < 0.7 or js[-1] - js[-2] > 2):
        eslesme.pop(js.pop())
    eslesme = {j: v[:2] for j, v in eslesme.items()}
    ilk, sonj = min(eslesme), max(eslesme)
    # okunan ilk/son ayetin tamamı
    while ilk > 0 and parca[ilk][2] != 0:
        ilk -= 1
    while sonj < m - 1 and parca[sonj + 1][2] != 0:
        sonj += 1
    zam = zaman_doldur(parca, ilk, sonj, eslesme)
    # en çok kelimesi olan sure (iki sureye taşan okuyuşta)
    sure = Counter(parca[x][0] for x in eslesme).most_common(1)[0][0]
    ayetler, cur = [], None
    for x in range(ilk, sonj + 1):
        s, a, wi, *_ = parca[x]
        if s != sure:
            continue
        if not cur or cur["a"] != a:
            cur = {"a": a, "k": []}
            ayetler.append(cur)
        cur["k"].append(zam[x])
    guven = round(len(eslesme) / (sonj - ilk + 1), 3)
    return puan, {"sure": sure, "ayetler": ayetler, "guven": guven,
                  "aralik": f"{sure}:{ayetler[0]['a']}-{ayetler[-1]['a']}"}


def zaman_doldur(parca, ilk, son, es):
    """Eşleşmeyen kelimelere komşu eşleşmeler arasında harf uzunluğuna göre zaman verir."""
    z = {}
    anchors = sorted(es)
    hiz = 90  # ms / harf (bilinmeyen kenarlar için)
    if len(anchors) > 1:
        tot_ms = es[anchors[-1]][1] - es[anchors[0]][0]
        tot_h = sum(len(parca[x][4]) or 1 for x in range(anchors[0], anchors[-1] + 1))
        hiz = max(40, min(250, tot_ms / max(1, tot_h)))
    for x in anchors:
        z[x] = list(es[x])
    # baştaki eşleşmesizler: geriye doğru
    t = es[anchors[0]][0]
    for x in range(anchors[0] - 1, ilk - 1, -1):
        d = (len(parca[x][4]) or 1) * hiz
        z[x] = [max(0, int(t - d)), int(t)]
        t = max(0, t - d)
    # sondakiler: ileri doğru
    t = es[anchors[-1]][1]
    for x in range(anchors[-1] + 1, son + 1):
        d = (len(parca[x][4]) or 1) * hiz
        z[x] = [int(t), int(t + d)]
        t += d
    # aradakiler
    for a, b in zip(anchors, anchors[1:]):
        if b - a < 2:
            continue
        t0, t1 = es[a][1], es[b][0]
        if t1 <= t0:
            t1 = t0 + 1
        h = [len(parca[x][4]) or 1 for x in range(a + 1, b)]
        top = sum(h)
        t = t0
        for k, x in enumerate(range(a + 1, b)):
            d = (t1 - t0) * h[k] / top
            z[x] = [int(t), int(t + d)]
            t += d
    # monoton ve boşluksuz olsun
    out, onceki = {}, 0
    for x in range(ilk, son + 1):
        b, e = z[x]
        b = max(b, onceki)
        e = max(e, b + 60)
        out[x] = [b, e]
        onceki = b
    return out


if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("ses")
    ap.add_argument("cikti")
    ap.add_argument("--model", default="large-v3")
    a = ap.parse_args()
    tan = yaziya_dok(a.ses, a.model)
    print(f"{len(tan)} kelime tanındı")
    sonuc = hizala(kuran(), tan)
    json.dump(sonuc, open(a.cikti, "w", encoding="utf-8"), ensure_ascii=False)
    print("Bulundu:", sonuc["aralik"], "güven", sonuc["guven"])
