"""Telegram botuna gönderilen/iletilen sesleri alır ve linkler.txt'ye ekler.

Bot komutları (bota yazılır):
  hoca: Ahmet Hoca   -> bundan sonraki sesler bu hocaya
  tr / uz / oto      -> bundan sonraki seslerin dili
  /durum             -> ayarlar + kaç ses bitti / sırada
  /ara kelime        -> tüm metinlerde arar (dakika:saniye ile)
  /liste             -> hocalar ve kayıt sayıları
Ses, sesli mesaj, video veya ses dosyası iletin; başlık = ses adı ya da açıklaması.
Gerekli: TG_BOT_TOKEN.  İsteğe bağlı: TG_SAHIP (sadece bu kullanıcı numaraları, virgülle).
"""
import json
import os
import re
import sys
import urllib.parse
import urllib.request
from pathlib import Path

KOK = Path(__file__).resolve().parent.parent
LINKLER = KOK / "linkler.txt"
DURUM = KOK / "telegram" / "durum.json"
TOKEN = os.environ.get("TG_BOT_TOKEN", "").strip()
SAHIPLER = {s.strip() for s in os.environ.get("TG_SAHIP", "").split(",") if s.strip()}
DILLER = {"tr": "Türkçe", "uz": "Özbekçe", "oto": "Otomatik"}
YARDIM = (
    "Assalomu alaykum! Ses kayıtlarını bana iletin, metne çevirip buraya gönderirim.\n\n"
    "• Önce hocayı yazın:  hoca: Ahmet Hoca\n"
    "• Dil için:  tr  /  uz  /  oto\n"
    "• Sonra sesleri toplu iletin (ses, sesli mesaj, video, mp3) ya da link atın.\n"
    "• /durum — ayarlar, kaç ses bitti, kaç tane sırada\n"
    "• /ara sabır — bütün metinlerde arar, dakika:saniye ile gösterir\n"
    "• /liste — hocalar ve kayıt sayıları\n"
    "• kuran — bundan sonraki sesler Tilavet Video'ya gider (Kur'an'da bulunur, kelime takipli video olur)\n"
    "• metin — tekrar Ses Metin'e döner (ya da tek bir sesin açıklamasına «kuran» yazın)\n"
    "• Açıklaması «zemin» olan video → Tilavet videolarının arka planında oynar\n\n"
    "Bot mesajlara birkaç dakikada bir bakar; cevap biraz gecikebilir.\n"
    "Gönderdikleriniz uygulamada «Gelenler»de görünür; çevirmek istediklerinizi oradan seçersiniz."
)
METINLER = KOK / "metinler"


def indeks():
    try:
        return json.loads((METINLER / "index.json").read_text(encoding="utf-8"))
    except Exception:
        return []


def sira_durumu():
    bitti = {x.get("id") for x in indeks()}
    sys.path.insert(0, str(KOK / "scripts"))
    import hazirla
    tum = {i["id"] for i in hazirla.oku()}
    return len(tum & bitti), len(tum - bitti - hazirla.hatalilar())


KIRIL = dict(zip("абвгдеёжзийклмнопрстуфхцчшщъыьэюяўқғҳ",
                 ["a", "b", "v", "g", "d", "e", "yo", "j", "z", "i", "y", "k", "l", "m", "n", "o", "p", "r", "s", "t",
                  "u", "f", "x", "ts", "ch", "sh", "sh", "", "i", "", "e", "yu", "ya", "o", "q", "g", "h"]))
TRH = str.maketrans("ışğüöçâîû", "isguocaiu")


def normal(s):
    s = (s or "").replace("İ", "i").lower()
    s = "".join(KIRIL.get(c, c) for c in s).translate(TRH)
    s = re.sub(r"[ʻʼ'’‘`´]", "", s)
    return re.sub(r"\s+", " ", re.sub(r"[^\w\s]", " ", s)).strip()


def zm(sn):
    sn = int(sn or 0)
    return f"{sn // 3600}:{sn % 3600 // 60:02}:{sn % 60:02}" if sn >= 3600 else f"{sn // 60}:{sn % 60:02}"


def ara(soru, en_fazla=12):
    kelimeler = normal(soru).split()
    if not kelimeler:
        return "Ne arayayım? Örnek: /ara sabır"
    sonuc, toplam = [], 0
    for kayit in indeks():
        try:
            v = json.loads((KOK / kayit["json"]).read_text(encoding="utf-8"))
        except Exception:
            continue
        p = v.get("parcalar") or []
        n = [normal(x["metin"]) for x in p]
        for i in range(len(p)):
            pencere = n[i] + " " + (n[i + 1] if i + 1 < len(p) else "")
            if all(k in pencere for k in kelimeler) and any(k in n[i] for k in kelimeler):
                toplam += 1
                if len(sonuc) < en_fazla:
                    parca = p[i]["metin"] + (" " + p[i + 1]["metin"] if i + 1 < len(p) else "")
                    sonuc.append(f"🔹 {kayit.get('baslik')} — {zm(p[i]['bas'])}\n{kayit.get('hoca')}\n«{parca[:220]}»")
    if not sonuc:
        return f"«{soru}» bulunamadı."
    bas = f"«{soru}»: {toplam} yerde geçiyor" + (f" (ilk {len(sonuc)} tanesi)" if toplam > len(sonuc) else "") + "\n\n"
    return bas + "\n\n".join(sonuc)


def hoca_listesi():
    say = {}
    for x in indeks():
        h = x.get("hoca") or "Genel"
        s = say.setdefault(h, [0, 0])
        s[0] += 1
        s[1] += x.get("sure_sn") or 0
    if not say:
        return "Henüz çevrilmiş metin yok."
    return "📚 Hocalar:\n" + "\n".join(f"• {h}: {a} kayıt, {zm(t)}" for h, (a, t) in sorted(say.items()))


def api(metod, **veri):
    url = f"https://api.telegram.org/bot{TOKEN}/{metod}"
    istek = urllib.request.Request(url, data=urllib.parse.urlencode(veri).encode())
    with urllib.request.urlopen(istek, timeout=60) as r:
        cevap = json.load(r)
    if not cevap.get("ok"):
        raise RuntimeError(cevap)
    return cevap["result"]


def yaz(chat, metin):
    try:
        for i in range(0, len(metin), 4000):
            api("sendMessage", chat_id=chat, text=metin[i:i + 4000], disable_web_page_preview="true")
    except Exception as e:
        print("Mesaj gönderilemedi:", e)


def temiz(s, n=120):
    s = re.sub(r"[|\r\n#]+", " ", s or "")
    s = re.sub(r"[^\w\s\-.,'()]", "", s, flags=re.UNICODE)
    return re.sub(r"\s+", " ", s).strip(" -.,")[:n]


def medya(m):
    """Mesajdaki ses/video ve tahmini başlığı döndürür."""
    for tur in ("audio", "voice", "video", "video_note", "document"):
        d = m.get(tur)
        if not d:
            continue
        if tur == "document" and not str(d.get("mime_type", "")).startswith(("audio/", "video/")):
            continue
        ad = ""
        if tur == "audio":
            ad = " - ".join(x for x in (d.get("performer"), d.get("title")) if x) or d.get("file_name", "")
        elif tur in ("video", "document"):
            ad = d.get("file_name", "")
        ad = re.sub(r"\.(mp3|m4a|ogg|oga|opus|wav|aac|mp4|mkv|webm|flac|amr)$", "", ad or "", flags=re.I)
        aciklama = (m.get("caption") or "").strip().split("\n")[0]
        bilgi = {"tur": "video" if tur in ("video", "video_note") or str(d.get("mime_type", "")).startswith("video/") else "ses",
                 "sure": d.get("duration"), "boyut": d.get("file_size"), "tarih": m.get("date")}
        return tur, temiz(aciklama or ad), bilgi
    return None, None, None


def kaynak_adi(m):
    o = m.get("forward_origin") or {}
    if o.get("chat"):
        return o["chat"].get("title") or ""
    if o.get("sender_user"):
        u = o["sender_user"]
        return " ".join(x for x in (u.get("first_name"), u.get("last_name")) if x)
    return o.get("sender_user_name") or ""


def main():
    if not TOKEN:
        print("TG_BOT_TOKEN yok, Telegram atlandı.")
        return
    DURUM.parent.mkdir(exist_ok=True)
    durum = json.loads(DURUM.read_text(encoding="utf-8")) if DURUM.exists() else {}
    offset = durum.get("offset", 0)
    kisiler = durum.setdefault("kisiler", {})  # chat_id -> {hoca, dil}

    DOSYALAR = KOK / "telegram" / "dosyalar.json"  # tür, süre, boyut (uygulama gösterir)
    dosyalar = json.loads(DOSYALAR.read_text(encoding="utf-8")) if DOSYALAR.exists() else {}
    guncellemeler = api("getUpdates", offset=offset, timeout=0, allowed_updates='["message"]')
    yeni = {}  # chat_id -> [(hoca, satır)]
    TILAVET = KOK / "tilavet" / "gelenler.json"  # Kur'an okuyuşları (Tilavet Video)
    tilavet = json.loads(TILAVET.read_text(encoding="utf-8")) if TILAVET.exists() else {}
    tilavet_yeni = []
    ZEMINLER = KOK / "tilavet" / "zeminler.json"  # arka planda oynayacak videolar
    zeminler = json.loads(ZEMINLER.read_text(encoding="utf-8")) if ZEMINLER.exists() else {}
    for g in guncellemeler:
        offset = g["update_id"] + 1
        m = g.get("message")
        if not m:
            continue
        chat = str(m["chat"]["id"])
        kim = str((m.get("from") or {}).get("id", ""))
        if SAHIPLER and kim not in SAHIPLER:
            yaz(chat, f"Bu bot özel. (Kullanıcı numaranız: {kim})")
            continue
        ayar = kisiler.setdefault(chat, {"hoca": "", "dil": "oto"})
        metin = (m.get("text") or "").strip()

        if metin:
            k = metin.lower()
            if k in ("/start", "/yardim", "/help"):
                yaz(chat, YARDIM + f"\n\nKullanıcı numaranız: {kim}")
            elif k.startswith("hoca:") or k.startswith("/hoca"):
                ayar["hoca"] = temiz(re.split(r"[:\s]", metin, 1)[1] if re.search(r"[:\s]", metin) else "", 60)
                yaz(chat, f"Tamam ✓ Bundan sonraki sesler: {ayar['hoca'] or '(hoca adı boş)'}")
            elif k in ("tr", "uz", "oto", "/tr", "/uz", "/oto"):
                ayar["dil"] = k.strip("/")
                yaz(chat, f"Dil: {DILLER[ayar['dil']]} ✓")
            elif k == "/durum":
                b, s_ = sira_durumu()
                yaz(chat, f"Hoca: {ayar['hoca'] or '(kaynak kanal adı)'}\nDil: {DILLER[ayar['dil']]}\n\n✅ {b} ses bitti · ⏳ {s_} ses sırada")
            elif k.startswith("/ara"):
                yaz(chat, ara(metin[4:].strip()))
            elif k == "/liste":
                yaz(chat, hoca_listesi())
            elif k in ("kuran", "/kuran", "tilavet", "/tilavet"):
                ayar["mod"] = "kuran"
                yaz(chat, "📖 Kur'an modu ✓\nGöndereceğiniz okuyuşlar Kur'an'da bulunup kelime takipli videoya hazırlanır "
                          "(Tilavet Video uygulamasında görünür).\nSes Metin'e dönmek için: metin")
            elif k in ("metin", "/metin"):
                ayar["mod"] = ""
                yaz(chat, "📝 Ses Metin modu ✓")
            else:
                linkler = re.findall(r"https?://\S+", metin)
                for u in linkler:  # bota düz link de atılabilir
                    yeni.setdefault(chat, []).append((ayar["hoca"] or "Telegram", ayar["dil"], "", u))
                if not linkler:
                    yaz(chat, "Anlamadım. /start yazın.")
            continue

        tur, baslik, bilgi = medya(m)
        if not tur:
            continue
        url = f"tg://{chat}/{m['message_id']}"
        if (m.get("caption") or "").strip().lower().startswith("zemin"):
            if bilgi["tur"] != "video":
                yaz(chat, "Zemin için video gönderin (açıklamasına «zemin» yazarak).")
                continue
            zeminler.setdefault(url, dict(bilgi, baslik=temiz((m.get("caption") or "")[5:]) or baslik, durum="bekliyor"))
            tilavet_yeni.append(chat)
            continue
        if ayar.get("mod") == "kuran" or (m.get("caption") or "").strip().lower().startswith(("kuran", "tilavet")):
            tilavet.setdefault(url, dict(bilgi, baslik=baslik, durum="bekliyor"))
            tilavet_yeni.append(chat)
            continue
        hoca = ayar["hoca"] or temiz(kaynak_adi(m), 60) or "Telegram"
        yeni.setdefault(chat, []).append((hoca, ayar["dil"], baslik, url))
        dosyalar[url] = bilgi

    toplam = 0
    if yeni:
        mevcut = LINKLER.read_text(encoding="utf-8") if LINKLER.exists() else ""
        ek = []
        for chat, liste in yeni.items():
            son_hoca = None
            for hoca, dil, baslik, url in liste:
                if url in mevcut:
                    continue
                if hoca != son_hoca:
                    ek.append(f"\nhoca: {hoca}")
                    son_hoca = hoca
                ek.append((f"{dil} " if dil in ("tr", "uz") else "") + (f"{baslik} | " if baslik else "") + url)
                toplam += 1
            hocalar = sorted({h for h, *_ in liste})
            yaz(chat, f"✅ {len(liste)} dosya alındı ({', '.join(hocalar)}).\n📱 Uygulamada «Gelenler» bölümünde görünür; çevirmek istediklerinizi oradan seçin.")
        if ek:
            LINKLER.write_text(mevcut.rstrip("\n") + "\n" + "\n".join(ek) + "\n", encoding="utf-8")

    for chat in sorted(set(tilavet_yeni)):
        yaz(chat, f"✅ {tilavet_yeni.count(chat)} dosya alındı (okuyuş / zemin). Hazırlanıyor; bitince haber veririm.")
    if tilavet_yeni:
        TILAVET.parent.mkdir(exist_ok=True)
        TILAVET.write_text(json.dumps(tilavet, ensure_ascii=False, indent=1), encoding="utf-8")
        ZEMINLER.write_text(json.dumps(zeminler, ensure_ascii=False, indent=1), encoding="utf-8")
    durum["offset"] = offset
    DURUM.write_text(json.dumps(durum, ensure_ascii=False, indent=1), encoding="utf-8")
    DOSYALAR.write_text(json.dumps(dosyalar, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"{len(guncellemeler)} güncelleme, {toplam} yeni ses eklendi.")
    cikis = os.environ.get("GITHUB_OUTPUT")
    if cikis:
        with open(cikis, "a") as f:
            f.write(f"yeni={toplam}\ntilavet={len(tilavet_yeni)}\n")


if __name__ == "__main__":
    try:
        main()
    except Exception as e:
        print("Hata:", e)
        sys.exit(1)
