#!/usr/bin/env python3
"""Tilavet Video — kullanıcının kendi okuyuş sesinden kelime takipli MP4 üretir.

Girdi:
  --zaman takip.json   {"sure":48,"ayetler":[{"a":4,"k":[[bas_ms,son_ms],...]}, ...]}
                       (kelime sayısı = ayetteki kelime sayısı, durak işaretleri hariç)
  --ses   okuyus.mp3   (kullanıcının gönderdiği ses; video bu sesle çıkar)
  --boyut 9x16 | 16x9
  --meal  tr | en | tr+en | yok
  --cikti video.mp4

Sadece kelime değiştiğinde yeni kare çizilir; kareler ffmpeg concat ile süreleriyle
birleştirilir (hızlı, GitHub'ın CPU'sunda dakikalar değil saniyeler).
"""
import argparse, json, os, re, subprocess, tempfile, math
from PIL import Image, ImageDraw, ImageFont

HERE = os.path.dirname(os.path.abspath(__file__))
D = os.path.join(HERE, "..", "data")
MARK = re.compile(r"^[ۖ-ۭ٠-٩۰-۹\d]+$")

Q = json.load(open(os.path.join(D, "quran_ar.json"), encoding="utf-8"))
NAMES = json.load(open(os.path.join(D, "surah_names.json"), encoding="utf-8"))
TR = json.load(open(os.path.join(D, "translations.json"), encoding="utf-8"))
MEAL_KEY = {"tr": "tr.diyanet", "en": "en.sahih"}

# Renkler (paylaşılan görseldeki gibi)
BG = (255, 229, 204)
INK = (38, 34, 30)
CUR = (240, 160, 40)          # okunan kelime
TRC = (40, 104, 78)           # meal yeşili
TRC2 = (120, 92, 60)          # ikinci meal (kahverengi)
BAND = (52, 52, 26)           # başlık bandı koyu zeytin
GOLD = (214, 168, 64)
CREAM = (255, 236, 205)


def F(name, size):
    return ImageFont.truetype(os.path.join(D, name), size, layout_engine=ImageFont.Layout.RAQM)


def ar_digits(n):
    return str(n).translate(str.maketrans("0123456789", "٠١٢٣٤٥٦٧٨٩"))


def ayet_kelimeleri(s, a):
    return [t for t in Q[s - 1][a - 1].split() if not MARK.match(t)]


def strip_comment(t):
    prev = None
    while prev != t:
        prev = t
        t = re.sub(r"\s*\([^()]*\)", "", t)
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", "", t)).strip()


def meal(lang, s, a):
    v = TR[MEAL_KEY[lang]]
    x = v[sum(len(q) for q in Q[: s - 1]) + a - 1]  # 6236 ayetlik düz liste
    return strip_comment(x)


class Duzen:
    """Boyuta göre yerleşim ölçüleri."""
    def __init__(self, boyut):
        if boyut == "16x9":
            self.W, self.H = 1920, 1080
            self.card = (60, 40, 1860, 1040)
            self.band = (480, 60, 1440, 160)
            self.bism_y = 215
            self.ar_top, self.ar_size, self.ar_lh, self.ar_maxw = 290, 74, 1.7, 1560
            self.alt = 1000
            self.tr_size, self.tr_maxw = 34, 1600
            self.max_lines = 4
        else:
            self.W, self.H = 1080, 1920
            self.card = (40, 120, 1040, 1780)
            self.band = (90, 230, 990, 360)
            self.bism_y = 440
            self.ar_top, self.ar_size, self.ar_lh, self.ar_maxw = 520, 68, 1.85, 900
            self.alt = 1700
            self.tr_size, self.tr_maxw = 34, 880
            self.max_lines = 6


def kartus(d, box, fill, outline):
    """Uçları sivri krem kartuş (sure adı kutusu)."""
    x0, y0, x1, y1 = box
    h = y1 - y0
    p = [(x0, (y0 + y1) / 2), (x0 + h * 0.6, y0), (x1 - h * 0.6, y0), (x1, (y0 + y1) / 2),
         (x1 - h * 0.6, y1), (x0 + h * 0.6, y1)]
    d.polygon(p, fill=fill, outline=outline, width=4)


def rozet(d, cx, cy, r, col):
    """8 köşeli yıldız + iç halka: başlık bandındaki süs."""
    pts = []
    for i in range(16):
        rr = r if i % 2 == 0 else r * 0.55
        an = math.pi * i / 8
        pts.append((cx + rr * math.cos(an), cy + rr * math.sin(an)))
    d.polygon(pts, fill=col)
    d.ellipse((cx - r * 0.32, cy - r * 0.32, cx + r * 0.32, cy + r * 0.32), fill=BAND)
    d.ellipse((cx - r * 0.16, cy - r * 0.16, cx + r * 0.16, cy + r * 0.16), fill=col)


def baslik_bandi(img, L, s):
    d = ImageDraw.Draw(img)
    x0, y0, x1, y1 = L.band
    d.rounded_rectangle(L.band, 14, fill=BAND, outline=(20, 20, 10), width=4)
    d.rounded_rectangle((x0 + 8, y0 + 8, x1 - 8, y1 - 8), 10, outline=GOLD, width=3)
    h = y1 - y0
    # kenarlarda süs
    cw = (x1 - x0) * 0.44
    for k in range(3):
        for side in (0, 1):
            cx = x0 + h * 0.55 + k * h * 0.62 if side == 0 else x1 - h * 0.55 - k * h * 0.62
            if (side == 0 and cx > (x0 + x1) / 2 - cw / 2 - h * 0.3) or (side == 1 and cx < (x0 + x1) / 2 + cw / 2 + h * 0.3):
                continue
            rozet(d, cx, (y0 + y1) / 2, h * 0.28, GOLD if k % 2 == 0 else (236, 140, 50))
    cx0 = (x0 + x1) / 2 - cw / 2
    kartus(d, (cx0, y0 + 12, cx0 + cw, y1 - 12), CREAM, GOLD)
    f = F("Amiri-Bold.ttf", int(h * 0.42))
    t = "سُورَةُ " + NAMES["ar"][s - 1]
    d.text(((x0 + x1) / 2, (y0 + y1) / 2), t, font=f, fill=(30, 30, 20), anchor="mm", direction="rtl")


def satirla(words, font, maxw, space):
    lines, cur, w = [], [], 0
    for i, t in enumerate(words):
        tw = font.getlength(t, direction="rtl")
        if cur and w + space + tw > maxw:
            lines.append(cur); cur, w = [], 0
        cur.append((i, t, tw)); w += (space if len(cur) > 1 else 0) + tw
    if cur:
        lines.append(cur)
    return lines


def ltr_sar(text, font, maxw):
    out, cur = [], ""
    for t in text.split():
        x = (cur + " " + t).strip()
        if font.getlength(x) > maxw and cur:
            out.append(cur); cur = t
        else:
            cur = x
    if cur:
        out.append(cur)
    return out


class AyetKaresi:
    """Bir ayetin sayfası: kelime yerleri bir kez hesaplanır, her kelime için kare çizilir."""
    def __init__(self, L, base, s, a, meal_dilleri):
        self.L, self.base, self.s, self.a = L, base, s, a
        self.words = ayet_kelimeleri(s, a)
        size = L.ar_size
        while True:
            self.font = F("AmiriQuran-Regular.ttf", size)
            sp = size * 0.45
            nump = size * 0.95
            self.lines = satirla(self.words, self.font, L.ar_maxw, sp)
            if len(self.lines) <= L.max_lines or size < 40:
                break
            size -= 4
        self.sp, self.size = sp, size
        self.meals = [(lang, meal(lang, s, a)) for lang in meal_dilleri]
        tsize = L.tr_size
        while True:
            self.tfont = F("Inter-SemiBold.otf", tsize)
            self.tlines = [(lang, ltr_sar(m, self.tfont, L.tr_maxw)) for lang, m in self.meals]
            n = sum(len(x) for _, x in self.tlines)
            if n <= (7 if L.H > L.W else 4) or tsize <= 24:
                break
            tsize -= 2

    def ciz(self, aktif, ilerleme):
        """aktif: okunan kelimenin sırası (-1: başlamadı); ilerleme 0..1 meal görünürlüğü."""
        L = self.L
        img = self.base.copy()
        d = ImageDraw.Draw(img)
        lh = self.size * L.ar_lh
        lh2 = self.tfont.size * 1.45
        # bütün içerik (ayet + tüm meal) alanın ortasına
        blok = len(self.lines) * lh + self.size * 0.15 + sum((len(x) + 0.35) * lh2 for _, x in self.tlines)
        y = max(L.ar_top + self.size, L.ar_top + (L.alt - L.ar_top - blok) / 2 + self.size)
        cx = L.W / 2
        if ZEMIN:  # yarı saydam koyu kutu
            pad = self.size * 0.6
            kat = Image.new("RGBA", img.size, (0, 0, 0, 0))
            ImageDraw.Draw(kat).rounded_rectangle(
                (L.W * 0.04, y - self.size * 1.25 - pad * 0.3, L.W * 0.96, y - self.size + blok + pad * 0.5),
                28, fill=(10, 8, 4, 150))
            img = Image.alpha_composite(img, kat)
            d = ImageDraw.Draw(img)
        for li, line in enumerate(self.lines):
            total = sum(w for _, _, w in line) + self.sp * (len(line) - 1)
            son = li == len(self.lines) - 1
            nr = self.size * 0.62 if son else 0
            total += (nr * 2 + self.sp) if son else 0
            x = cx + total / 2
            for i, t, tw in line:
                col = CUR if i == aktif else INK
                d.text((x, y), t, font=self.font, fill=col, anchor="rs", direction="rtl")
                x -= tw + self.sp
            if son:  # ayet sonu: daire içinde numara
                r = nr
                ccx, ccy = x - r, y - self.size * 0.28
                d.ellipse((ccx - r, ccy - r, ccx + r, ccy + r), outline=INK, width=3)
                d.ellipse((ccx - r * 0.78, ccy - r * 0.78, ccx + r * 0.78, ccy + r * 0.78), outline=INK, width=2)
                nf = F("Inter-SemiBold.otf", int(r * 0.85))
                d.text((ccx, ccy), str(self.a), font=nf, fill=INK, anchor="mm")
            y += lh
        # meal: okundukça kelime kelime belirir (resimdeki gibi)
        y += self.size * 0.15
        for k, (lang, lines) in enumerate(self.tlines):
            col = TRC if k == 0 else TRC2
            allw = " ".join(lines).split()
            goster = max(1 if aktif >= 0 else 0, round(len(allw) * ilerleme))
            sayac = 0
            for ln in lines:
                ws = ln.split()
                vis = ws[: max(0, min(len(ws), goster - sayac))]
                sayac += len(ws)
                if vis:
                    full_w = self.tfont.getlength(ln)
                    d.text((L.W / 2 - full_w / 2, y), " ".join(vis), font=self.tfont, fill=col, anchor="ls")
                y += lh2
            y += lh2 * 0.35
        return img


ZEMIN = False


def renkleri_ayarla(zemin):
    """Zemin videosunda yazılar açık renk olur."""
    global ZEMIN, INK, TRC, TRC2
    ZEMIN = bool(zemin)
    if ZEMIN:
        INK, TRC, TRC2 = (255, 255, 255), (170, 232, 200), (255, 222, 180)
    else:
        INK, TRC, TRC2 = (38, 34, 30), (40, 104, 78), (120, 92, 60)


def taban(L, s, bismillah):
    img = Image.new("RGBA", (L.W, L.H), (0, 0, 0, 0) if ZEMIN else BG + (255,))
    baslik_bandi(img, L, s)
    if bismillah:
        d = ImageDraw.Draw(img)
        f = F("AmiriQuran-Regular.ttf", int(L.ar_size * 0.8))
        bx = (L.W / 2, L.bism_y)
        if ZEMIN:  # besmele için hafif gölge
            d.text((bx[0] + 2, bx[1] + 3), "بِسْمِ ٱللَّهِ ٱلرَّحْمَٰنِ ٱلرَّحِيمِ", font=f, fill=(0, 0, 0, 170), anchor="mm", direction="rtl")
        d.text(bx, "بِسْمِ ٱللَّهِ ٱلرَّحْمَٰنِ ٱلرَّحِيمِ", font=f, fill=INK, anchor="mm", direction="rtl")
    return img


def video(zaman, ses, boyut, meal_secim, cikti, alt_yazi="", zemin=None):
    """zemin: arka planda dönerek oynayacak video (yoksa krem zemin)."""
    renkleri_ayarla(zemin)
    L = Duzen(boyut)
    s = zaman["sure"]
    diller = [] if meal_secim == "yok" else meal_secim.split("+")
    base = taban(L, s, s not in (1, 9))
    if alt_yazi:
        d = ImageDraw.Draw(base)
        d.text((L.W / 2, L.H - 60), alt_yazi, font=F("Inter-Medium.otf", 30), fill=(150, 120, 90), anchor="mm")
    tmp = tempfile.mkdtemp()
    liste, onceki_son, n = [], 0, 0
    for ay in zaman["ayetler"]:
        sayfa = AyetKaresi(L, base, s, ay["a"], diller)
        ks = ay["k"]
        nk = len(sayfa.words)
        bas = ks[0][0]
        # ayet başlamadan önceki boşluk: önceki karede kalınır, ilk ayette boş sayfa
        if bas > onceki_son:
            p = os.path.join(tmp, f"{n:06d}.png"); n += 1
            sayfa.ciz(-1, 0).save(p)
            liste.append((p, (bas - onceki_son) / 1000))
        for i, (b, e) in enumerate(ks):
            e2 = ks[i + 1][0] if i + 1 < len(ks) else e
            p = os.path.join(tmp, f"{n:06d}.png"); n += 1
            sayfa.ciz(min(i, nk - 1), (i + 1) / len(ks)).save(p)
            liste.append((p, max(0.04, (e2 - b) / 1000)))
        onceki_son = ks[-1][1]
    # son kare biraz kalsın
    liste.append((liste[-1][0], 1.5))
    cl = os.path.join(tmp, "liste.txt")
    with open(cl, "w") as f:
        for p, dur in liste:
            f.write(f"file '{p}'\nduration {dur:.3f}\n")
        f.write(f"file '{liste[-1][0]}'\n")
    if zemin:
        W, H = L.W, L.H
        cmd = ["ffmpeg", "-y", "-loglevel", "error", "-stream_loop", "-1", "-i", zemin,
               "-f", "concat", "-safe", "0", "-i", cl]
        if ses:
            cmd += ["-i", ses]
        cmd += ["-filter_complex",
                f"[0:v]scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H},fps=25,"
                f"eq=brightness=-0.10:saturation=0.9,setsar=1[bg];"
                f"[1:v]fps=25,format=rgba[ust];[bg][ust]overlay=0:0:shortest=1,format=yuv420p[v]",
                "-map", "[v]"]
        if ses:
            cmd += ["-map", "2:a", "-c:a", "aac", "-b:a", "160k", "-shortest"]
        cmd += ["-c:v", "libx264", "-preset", "veryfast", "-crf", "23", "-movflags", "+faststart", cikti]
        subprocess.run(cmd, check=True)
        return cikti
    cmd = ["ffmpeg", "-y", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", cl]
    if ses:
        cmd += ["-i", ses, "-map", "0:v", "-map", "1:a", "-c:a", "aac", "-b:a", "160k", "-shortest"]
    cmd += ["-vf", "fps=25,format=yuv420p", "-c:v", "libx264", "-preset", "veryfast", "-crf", "22",
            "-tune", "stillimage", "-movflags", "+faststart", cikti]
    subprocess.run(cmd, check=True)
    return cikti


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--zaman", required=True)
    ap.add_argument("--ses")
    ap.add_argument("--boyut", default="9x16", choices=["9x16", "16x9"])
    ap.add_argument("--meal", default="tr", choices=["tr", "en", "tr+en", "yok"])
    ap.add_argument("--alt", default="")
    ap.add_argument("--zemin", help="arka plan videosu")
    ap.add_argument("--cikti", required=True)
    a = ap.parse_args()
    video(json.load(open(a.zaman, encoding="utf-8")), a.ses, a.boyut, a.meal, a.cikti, a.alt, a.zemin)
