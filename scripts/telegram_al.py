"""Telegram botuna gönderilen/iletilen sesleri alır ve linkler.txt'ye ekler.

Bot komutları (bota yazılır):
  hoca: Ahmet Hoca   -> bundan sonraki sesler bu hocaya
  tr / uz / oto      -> bundan sonraki seslerin dili
  /durum             -> ayarları gösterir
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
    "• Sonra sesleri toplu iletin (ses, sesli mesaj, video, mp3).\n"
    "• /durum  — şu anki ayarlar\n\n"
    "Sesler 10 dakika içinde sıraya alınır; çeviri bitince .txt dosyası gelir."
)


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
        api("sendMessage", chat_id=chat, text=metin, disable_web_page_preview="true")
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
        return tur, temiz(aciklama or ad)
    return None, None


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

    guncellemeler = api("getUpdates", offset=offset, timeout=0, allowed_updates='["message"]')
    yeni = {}  # chat_id -> [(hoca, satır)]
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
                yaz(chat, f"Hoca: {ayar['hoca'] or '(kaynak kanal adı)'}\nDil: {DILLER[ayar['dil']]}")
            else:
                linkler = re.findall(r"https?://\S+", metin)
                for u in linkler:  # bota düz link de atılabilir
                    yeni.setdefault(chat, []).append((ayar["hoca"] or "Telegram", ayar["dil"], "", u))
                if not linkler:
                    yaz(chat, "Anlamadım. /start yazın.")
            continue

        tur, baslik = medya(m)
        if not tur:
            continue
        hoca = ayar["hoca"] or temiz(kaynak_adi(m), 60) or "Telegram"
        url = f"tg://{chat}/{m['message_id']}"
        yeni.setdefault(chat, []).append((hoca, ayar["dil"], baslik, url))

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
            yaz(chat, f"✅ {len(liste)} ses sıraya alındı ({', '.join(hocalar)}).\nÇeviri bitince metinler buraya gelecek.")
        if ek:
            LINKLER.write_text(mevcut.rstrip("\n") + "\n" + "\n".join(ek) + "\n", encoding="utf-8")

    durum["offset"] = offset
    DURUM.write_text(json.dumps(durum, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"{len(guncellemeler)} güncelleme, {toplam} yeni ses eklendi.")
    cikis = os.environ.get("GITHUB_OUTPUT")
    if cikis:
        with open(cikis, "a") as f:
            f.write(f"yeni={toplam}\n")


if __name__ == "__main__":
    try:
        main()
    except Exception as e:
        print("Hata:", e)
        sys.exit(1)
