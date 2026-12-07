"""Telegram'dan gelen sesler çevrilince bota kısa "hazır" bildirimi gönderir (metin uygulamada okunur).
TG_METIN_GONDER=1 ise .txt dosyası da gönderilir."""
import json
import os
import sys
import urllib.request
import uuid
from pathlib import Path

TOKEN = os.environ.get("TG_BOT_TOKEN", "").strip()


def sure(sn):
    sn = int(sn or 0)
    return f"{sn // 3600}:{sn % 3600 // 60:02}:{sn % 60:02}" if sn >= 3600 else f"{sn // 60}:{sn % 60:02}"


def belge_gonder(chat, dosya: Path, aciklama: str, cevap_no=None):
    sinir = uuid.uuid4().hex
    parcalar = []

    def alan(ad, deger):
        parcalar.append(f'--{sinir}\r\nContent-Disposition: form-data; name="{ad}"\r\n\r\n{deger}\r\n'.encode())

    alan("chat_id", chat)
    alan("caption", aciklama[:1000])
    if cevap_no:
        alan("reply_to_message_id", cevap_no)
        alan("allow_sending_without_reply", "true")
    ad = dosya.name.replace('"', "")
    parcalar.append(
        f'--{sinir}\r\nContent-Disposition: form-data; name="document"; filename="{ad}"\r\n'
        f"Content-Type: text/plain; charset=utf-8\r\n\r\n".encode() + dosya.read_bytes() + b"\r\n")
    parcalar.append(f"--{sinir}--\r\n".encode())
    istek = urllib.request.Request(
        f"https://api.telegram.org/bot{TOKEN}/sendDocument", data=b"".join(parcalar),
        headers={"Content-Type": f"multipart/form-data; boundary={sinir}"})
    with urllib.request.urlopen(istek, timeout=120) as r:
        return json.load(r).get("ok")


def mesaj_gonder(chat, metin, cevap_no=None):
    veri = {"chat_id": chat, "text": metin}
    if cevap_no:
        veri.update(reply_to_message_id=int(cevap_no), allow_sending_without_reply=True)
    istek = urllib.request.Request(f"https://api.telegram.org/bot{TOKEN}/sendMessage", data=json.dumps(veri).encode(),
                                   headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(istek, timeout=60) as r:
        return json.load(r).get("ok")


def main(klasor):
    if not TOKEN:
        return
    sayi, bitenler = 0, set()
    for js in sorted(Path(klasor).rglob("*.json")) if Path(klasor).exists() else []:
        try:
            v = json.loads(js.read_text(encoding="utf-8"))
        except Exception:
            continue
        bitenler.add(v.get("id"))
        kaynak = v.get("kaynak") or ""
        if not kaynak.startswith("tg://"):
            continue
        chat, mesaj = kaynak[5:].split("/")[:2]
        txt = js.with_suffix(".txt")
        dil = {"tr": "Türkçe", "uz": "Özbekçe"}.get(v.get("dil"), "")
        ayet_say = sum(1 for x in v.get("parcalar") or [] if x.get("ayet"))
        aciklama = (f"✅ Metin hazır: {v.get('baslik')}\n{v.get('hoca')} · {sure(v.get('sure_sn'))} · {dil}"
                    + (f" · {ayet_say} ayet" if ayet_say else "") + "\n📱 Uygulamada açabilirsiniz.")
        try:
            if os.environ.get("TG_METIN_GONDER") == "1" and txt.exists():
                ok = belge_gonder(chat, txt, aciklama, mesaj)
            else:
                ok = mesaj_gonder(chat, aciklama, mesaj)
            if ok:
                sayi += 1
        except Exception as e:
            print("Gönderilemedi:", js.name, e)
    print(f"Telegram'a {sayi} bildirim gönderildi")
    # Bu turda çevrilemeyen Telegram seslerini bildir
    try:
        liste = json.loads(os.environ.get("LISTE") or "[]")
    except Exception:
        liste = []
    for x in liste:
        if x.get("id") in bitenler or not str(x.get("url", "")).startswith("tg://"):
            continue
        anahtar = x["id"] + (f"~{x['surum']}" if x.get("surum") else "")
        if Path("yarim", f"{anahtar}.json").exists():  # süre sınırında kaydedildi, kendiliğinden devam edecek
            continue
        bitenler.add(x["id"])  # bölünmüş seste her parça için ayrı mesaj gitmesin
        chat, mesaj = x["url"][5:].split("/")[:2]
        try:
            istek = urllib.request.Request(
                f"https://api.telegram.org/bot{TOKEN}/sendMessage",
                data=json.dumps({"chat_id": chat, "reply_to_message_id": int(mesaj), "allow_sending_without_reply": True,
                                 "text": f"❌ Çevrilemedi: {x.get('baslik') or 'bu ses'}\nSebebini ve yeniden denemeyi uygulamada görebilirsiniz."}).encode(),
                headers={"Content-Type": "application/json"})
            urllib.request.urlopen(istek, timeout=60).read()
        except Exception as e:
            print("Hata bildirimi gönderilemedi:", e)


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "metinler")
