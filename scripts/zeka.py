"""Yapay zekâ işleri (GitHub sunucusunda, açık kaynak modellerle):

- anlam: metni ~70 kelimelik parçalara böler, her parçanın anlam vektörünü çıkarır
  (intfloat/multilingual-e5-small, ONNX). Uygulama aynı modeli telefonda çalıştırıp
  "kelime değil anlam" araması yapar.
- ozet: Qwen3.5 4B (llama.cpp sunucusu, 127.0.0.1:8080) ile özet, ana maddeler,
  etiketler, kısa başlık ve kategori önerisi çıkarır. Kategori sadece önerilir;
  taşımayı kullanıcı yapar.

Kullanım: python scripts/zeka.py --idler id1,id2 --is hepsi|ozet|anlam --cikti zeka_cikti
"""
import argparse
import hashlib
import json
import os
import re
import time
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

import ilerleme  # aynı klasörde (scripts/); python scripts/zeka.py ile çalışır

KOK = Path(__file__).resolve().parent.parent
METINLER = KOK / "metinler"
ZEKA = KOK / "zeka"
ONBELLEK = Path.home() / ".cache" / "zeka"
BASLAMA = time.time()
SURE_SINIRI = 300 * 60  # 5 saatten sonra yeni metne başlama (kalanlar sonraki turda)

ANLAM_MODELI = "Xenova/multilingual-e5-small"
ANLAM_DOSYALAR = {"model.onnx": "onnx/model_quantized.onnx", "tokenizer.json": "tokenizer.json"}
OZET_MODELI = "qwen3.5-4b"
PARCA_KELIME = 70
DUZELTME = "duzeltilmis"  # anlamla düzeltilmiş sürümün adı: "Başlık [id~duzeltilmis].json"
VARSAYILAN_KATEGORILER = ["Akaid", "Fıkıh", "Tefsir", "Hadis", "Siyer", "Ahlak", "Tasavvuf", "Dua", "Nasihat"]


# ---------- ortak ----------
def kaynak_sec(id_, index, ana, duzeltmesiz=False):
    """Uygulamadaki kuralın aynısı: seçilen ana sürüm > birleşik > ilk çeviri > ilk bulunan.
    duzeltmesiz: anlamla düzeltilmiş sürümün kendisi kaynak olmasın (düzeltmeyi düzeltmeyelim)."""
    l = [x for x in index if x.get("id") == id_ and not (duzeltmesiz and x.get("surum") == DUZELTME)]
    if not l:
        return None
    t = ana.get(id_)
    return ((t is not None and next((x for x in l if (x.get("surum") or "") == t), None))
            or next((x for x in l if x.get("surum") == "birlesik"), None)
            or next((x for x in l if not x.get("surum")), None) or l[0])


def imza(yol: Path) -> str:
    return hashlib.sha1(yol.read_bytes()).hexdigest()[:12]


def oku_json(yol: Path, bos):
    try:
        return json.loads(yol.read_text(encoding="utf-8"))
    except Exception:
        return bos


def indir(url, hedef: Path):
    if hedef.exists() and hedef.stat().st_size > 0:
        return hedef
    hedef.parent.mkdir(parents=True, exist_ok=True)
    gecici = hedef.with_suffix(hedef.suffix + ".part")
    istek = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(istek, timeout=600) as r, open(gecici, "wb") as f:
        while True:
            b = r.read(1 << 20)
            if not b:
                break
            f.write(b)
    gecici.rename(hedef)
    return hedef


def okunur_parcalar(v):
    """Metin parçaları; ayetlerde meal (aramada ve özette anlamı taşır)."""
    for i, x in enumerate(v.get("parcalar") or []):
        if x.get("arapca"):
            a = x.get("ayet") or {}
            if a.get("meal"):
                yield i, x, f"[{a.get('sure_adi', '')} {a.get('ref', '')}] {a['meal']}"
            continue
        if (x.get("metin") or "").strip():
            yield i, x, x["metin"].strip()


# ---------- anlam ----------
class Anlam:
    def __init__(self):
        import numpy as np
        import onnxruntime as ort
        from tokenizers import Tokenizer
        k = ONBELLEK / "e5-small"
        for ad, yol in ANLAM_DOSYALAR.items():
            indir(f"https://huggingface.co/{ANLAM_MODELI}/resolve/main/{yol}", k / ad)
        self.np = np
        self.tok = Tokenizer.from_file(str(k / "tokenizer.json"))
        self.tok.enable_truncation(512)
        self.tok.enable_padding()
        sec = ort.SessionOptions()
        sec.intra_op_num_threads = os.cpu_count() or 4
        self.s = ort.InferenceSession(str(k / "model.onnx"), sec)
        self.tip = any(i.name == "token_type_ids" for i in self.s.get_inputs())

    def vektor(self, metinler):
        np = self.np
        e = self.tok.encode_batch(metinler)
        ids = np.array([x.ids for x in e], dtype=np.int64)
        m = np.array([x.attention_mask for x in e], dtype=np.int64)
        g = {"input_ids": ids, "attention_mask": m}
        if self.tip:
            g["token_type_ids"] = np.zeros_like(ids)
        h = self.s.run(None, g)[0]
        v = (h * m[..., None]).sum(1) / m.sum(1, keepdims=True)
        return v / np.linalg.norm(v, axis=1, keepdims=True)

    def isle(self, v):
        """[[ilk parça, son parça, başlangıç sn], ...] ve int8 vektörler (+ ölçek)."""
        np = self.np
        bloklar, metin, bas_i, kelime = [], [], None, 0
        for i, x, t in okunur_parcalar(v):
            if bas_i is None:
                bas_i, bas_t = i, x.get("bas", 0)
            metin.append(t)
            kelime += len(t.split())
            if kelime >= PARCA_KELIME:
                bloklar.append((bas_i, i, bas_t, " ".join(metin)))
                metin, bas_i, kelime = [], None, 0
        if metin:
            bloklar.append((bas_i, i, bas_t, " ".join(metin)))
        if not bloklar:
            return [], b""
        vek = []
        for k in range(0, len(bloklar), 16):
            vek.append(self.vektor(["passage: " + b[3] for b in bloklar[k:k + 16]]))
        vek = np.concatenate(vek).astype(np.float32)
        olcek = np.abs(vek).max(1) / 127.0
        q = np.clip(np.round(vek / olcek[:, None]), -127, 127).astype(np.int8)
        return [[b[0], b[1], round(float(b[2]), 2), float(f"{o:.6g}")] for b, o in zip(bloklar, olcek)], q.tobytes()


# ---------- özet ----------
SEMA = {
    "type": "object",
    "properties": {
        "ozet": {"type": "string"},
        "maddeler": {"type": "array", "items": {"type": "string"}},
        "etiketler": {"type": "array", "items": {"type": "string"}},
        "baslik": {"type": "string"},
        "kategori": {"type": "string"},
    },
    "required": ["ozet", "maddeler", "etiketler", "baslik", "kategori"],
}
DIL_TALIMAT = {
    "tr": "Cevabı sadece Türkçe yaz.",
    "uz": "Javobni faqat o'zbek tilida (lotin yozuvida) yoz.",
}


def sohbet(mesajlar, sema=None, en_fazla=900):
    g = {"messages": mesajlar, "temperature": 0.3, "top_p": 0.8, "max_tokens": en_fazla,
         "chat_template_kwargs": {"enable_thinking": False}}
    if sema:
        g["response_format"] = {"type": "json_schema", "json_schema": {"name": "cevap", "schema": sema}}
    istek = urllib.request.Request("http://127.0.0.1:8080/v1/chat/completions", json.dumps(g).encode(),
                                   {"Content-Type": "application/json"})
    with urllib.request.urlopen(istek, timeout=3600) as r:
        c = json.load(r)
    m = c["choices"][0]["message"]["content"] or ""
    return re.sub(r"<think>.*?</think>", "", m, flags=re.S).strip()


def json_coz(s):
    try:
        return json.loads(s)
    except Exception:
        m = re.search(r"\{.*\}", s, re.S)
        return json.loads(m.group(0)) if m else {}


def kategoriler():
    k = oku_json(METINLER / "kutuphane.json", {})
    l = []
    for h in k.get("hocalar") or []:
        l += h.get("kategoriler") or []
    return list(dict.fromkeys(l + VARSAYILAN_KATEGORILER))


class _Bos:
    def guncelle(self, *a, **k):
        pass

    def adim(self, *a, **k):
        pass


def ozetle(v, kat, il=_Bos()):
    dil = v.get("dil") if v.get("dil") in DIL_TALIMAT else "tr"
    sistem = ("Sen İslami ders ve sohbet kayıtlarının yazıya dökülmüş metnini özetleyen dikkatli bir yardımcısın. "
              "Metin ses tanıma ile çıkarıldığı için yazım hataları olabilir; anlamı koru, uydurma bilgi ekleme. "
              + DIL_TALIMAT[dil])
    kelimeler = " ".join(t for _, _, t in okunur_parcalar(v)).split()
    if not kelimeler:
        return None
    PAY = 4500
    if len(kelimeler) > PAY:  # uzun ders: önce bölüm bölüm not çıkar, sonra birleştir
        notlar = []
        bolum_sayisi = (len(kelimeler) + PAY - 1) // PAY
        for n in range(bolum_sayisi):
            parca = " ".join(kelimeler[n * PAY:(n + 1) * PAY])
            print(f"  bölüm {n + 1}/{bolum_sayisi} özetleniyor")
            il.guncelle("bölümler okunuyor", 100 * n / (bolum_sayisi + 1), ayrinti=f"{n + 1}/{bolum_sayisi} bölüm")
            notlar.append(sohbet([
                {"role": "system", "content": sistem},
                {"role": "user", "content": f"Bir dersin {n + 1}. bölümü ({bolum_sayisi} bölümden):\n\n{parca}\n\n"
                                            "Bu bölümde anlatılanları 4-7 kısa madde halinde yaz. Sadece maddeleri yaz."}],
                en_fazla=600))
        govde = "Dersin bölüm bölüm notları:\n\n" + "\n\n".join(f"Bölüm {i + 1}:\n{x}" for i, x in enumerate(notlar))
    else:
        govde = "Ders metni:\n\n" + " ".join(kelimeler)
    il.guncelle("özet yazılıyor", 100 * (len(kelimeler) // PAY) / (len(kelimeler) // PAY + 1), zorla=True)
    istek = (f"{govde}\n\n"
             "Şunları ver:\n"
             "- ozet: dersin 3-5 cümlelik özeti\n"
             "- maddeler: anlatılan ana konular, 3-8 kısa madde\n"
             "- etiketler: 3-6 anahtar kelime\n"
             "- baslik: dersin konusunu anlatan kısa başlık (en fazla 8 kelime)\n"
             f"- kategori: şu listeden en uygun olanı: {', '.join(kat)}. Hiçbiri uymuyorsa tek-iki kelimelik yeni bir kategori adı.")
    sonuc = json_coz(sohbet([{"role": "system", "content": sistem}, {"role": "user", "content": istek}], SEMA))
    temiz = lambda s: re.sub(r"\s+", " ", str(s or "")).strip()
    return {
        "ozet": temiz(sonuc.get("ozet")),
        "maddeler": [temiz(x) for x in (sonuc.get("maddeler") or []) if temiz(x)][:10],
        "etiketler": [temiz(x) for x in (sonuc.get("etiketler") or []) if temiz(x)][:8],
        "baslik": temiz(sonuc.get("baslik"))[:120],
        "kategori": temiz(sonuc.get("kategori")).strip(" .")[:40],
    }


# ---------- anlamla düzeltme ----------
DUZELT_TALIMAT = {
    "uz": ("The lines are an automatic speech-recognition transcript of an Islamic lesson in UZBEK (Latin script). "
           "Fix only clear recognition errors: misheard or misspelled Uzbek words, oʻ/gʻ apostrophes, wrongly joined or "
           "split words, punctuation and capitalization. The result must stay natural Uzbek. NEVER translate, NEVER turn "
           "words into Turkish, Kazakh or Russian, NEVER paraphrase, summarize, add or remove content. Keep Arabic/Islamic "
           "terms and names. If a line is already fine or you are unsure, return it unchanged."),
    "tr": ("The lines are an automatic speech-recognition transcript of an Islamic lesson in TURKISH. "
           "Fix only clear recognition errors: misheard or misspelled words, wrongly joined or split words, punctuation "
           "and capitalization, Turkish characters (ı, ş, ğ, ç, ö, ü). NEVER translate, NEVER paraphrase, summarize, add or "
           "remove content. Keep Arabic/Islamic terms and names. If a line is already fine or you are unsure, return it unchanged."),
}
DUZELT_PAKET = 20


def duzelt(v, il=_Bos()):
    """Her cümleyi anlamına bakarak düzeltir; zamanlar aynı kalır. Çok değişen satır güvenlik için eski haliyle kalır."""
    import difflib
    dil = v.get("dil") if v.get("dil") in DUZELT_TALIMAT else "tr"
    parcalar = [dict(x) for x in v.get("parcalar") or []]
    sira = [i for i, x in enumerate(parcalar) if not x.get("arapca") and (x.get("metin") or "").strip()]
    degisen = korunan = 0
    for n in range(0, len(sira), DUZELT_PAKET):
        if time.time() - BASLAMA > SURE_SINIRI:
            print("Süre sınırı: kalan satırlar düzeltilmeden bırakıldı")
            break
        paket = sira[n:n + DUZELT_PAKET]
        once = [parcalar[i]["metin"] for i in sira[max(0, n - 3):n]]
        satirlar = [parcalar[i]["metin"] for i in paket]
        sema = {"type": "object", "properties": {"satirlar": {"type": "array", "items": {"type": "string"},
                "minItems": len(satirlar), "maxItems": len(satirlar)}}, "required": ["satirlar"]}
        istek = ((f"Previous lines (context only, do not return):\n" + "\n".join(once) + "\n\n" if once else "")
                 + f"Correct these {len(satirlar)} lines. Return JSON {{\"satirlar\": [...]}} with exactly "
                 f"{len(satirlar)} strings in the same order:\n" + json.dumps(satirlar, ensure_ascii=False))
        try:
            yeni = json_coz(sohbet([{"role": "system", "content": DUZELT_TALIMAT[dil]}, {"role": "user", "content": istek}],
                                   sema, en_fazla=60 * len(satirlar) + 200)).get("satirlar") or []
        except Exception as e:
            print("  paket düzeltilemedi:", e)
            yeni = []
        if len(yeni) != len(satirlar):
            continue
        for i, eski, y in zip(paket, satirlar, yeni):
            y = re.sub(r"\s+", " ", str(y)).strip()
            if not y or y == eski:
                continue
            oran = difflib.SequenceMatcher(None, eski.lower(), y.lower()).ratio()
            if oran < 0.7 or not (0.7 <= len(y) / max(1, len(eski)) <= 1.4):
                korunan += 1  # çok değişmiş: uydurma riskine karşı eskisi kalır
                continue
            parcalar[i]["metin"] = y
            parcalar[i]["duzeltme"] = eski
            parcalar[i].pop("k", None)  # kelime güvenleri artık bu metne ait değil
            degisen += 1
        print(f"  {min(n + DUZELT_PAKET, len(sira))}/{len(sira)} satır · {degisen} düzeltildi, {korunan} korundu")
        il.guncelle("düzeltiliyor", 100 * min(n + DUZELT_PAKET, len(sira)) / max(1, len(sira)),
                    ayrinti=f"{min(n + DUZELT_PAKET, len(sira))}/{len(sira)} satır · {degisen} düzeltildi")
    return parcalar, degisen, korunan


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--idler", required=True)
    p.add_argument("--is", dest="is_", default="hepsi", choices=["hepsi", "ozet", "anlam", "duzelt"])
    p.add_argument("--cikti", default="zeka_cikti")
    a = p.parse_args()
    index = oku_json(METINLER / "index.json", [])
    ana = oku_json(METINLER / "ana_surum.json", {})
    cikti = Path(a.cikti)
    anlam = None
    kat = kategoriler()
    tarih = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    yeniden = os.environ.get("YENIDEN") == "true"
    IS_AD = {"hepsi": "Özet + anlam araması", "ozet": "Özet", "anlam": "Anlam araması", "duzelt": "Anlamla düzeltme"}
    liste = [x for x in a.idler.split(",") if x]
    # Uygulamanın "Yapay zekâ" sekmesi için: her metne bir ilerleme kaydı (önce "sırada")
    izler = {}
    for id_ in liste:
        x0 = kaynak_sec(id_, index, ana, duzeltmesiz=a.is_ == "duzelt") or {}
        izler[id_] = ilerleme.Ilerleme(f"zk_{id_}", x0.get("baslik") or id_, x0.get("hoca") or "", a.is_, aralik=60)
        izler[id_].guncelle("sırada", 0, zorla=True, is_ad=IS_AD[a.is_], metin_id=id_)
    for id_ in liste:
        il = izler[id_]
        if time.time() - BASLAMA > SURE_SINIRI:
            print("Süre sınırı: kalanlar sonraki turda yapılacak")
            break
        x = kaynak_sec(id_, index, ana, duzeltmesiz=a.is_ == "duzelt")
        if not x:
            print(f"{id_}: metin yok, atlandı")
            il.guncelle("hata", 0, zorla=True, hata="Metin bulunamadı")
            continue
        il.guncelle("başladı", 0, zorla=True, basladi=int(time.time()))
        yol = KOK / x["json"]
        v = oku_json(yol, {})
        im = imza(yol)
        ortak = {"id": id_, "surum": x.get("surum") or "", "imza": im, "tarih": tarih}
        guncel = lambda tur: not yeniden and oku_json(ZEKA / tur / f"{id_}.json", {}).get("imza") == im
        print(f"== {id_} · {x.get('baslik')} ({x.get('surum') or 'ilk'})")
        try:
            if a.is_ == "duzelt":
                import cikti as yazici
                t = time.time()
                il.guncelle("düzeltiliyor", 0, zorla=True)
                parcalar, degisen, korunan = duzelt(v, il)
                yazici.yaz(cikti / "metinler", v.get("hoca") or "Genel", v.get("baslik") or id_, f"{id_}~{DUZELTME}", {
                    **{k: v.get(k) for k in ("id", "baslik", "hoca", "kaynak", "dil", "sure_sn", "ses_dosyasi", "temizlendi")},
                    "surum": DUZELTME, "model": DUZELTME, "tarih": tarih, "parcalar": parcalar,
                    "duzeltme": {"kaynak_surum": x.get("surum") or "", "model": OZET_MODELI, "degisen": degisen,
                                 "korunan": korunan}})
                print(f"  anlamla düzeltme ({time.time() - t:.0f} sn): {degisen} satır düzeltildi, {korunan} korundu")
                il.adim(f"Anlamla düzeltme bitti · {degisen} satır düzeltildi, {korunan} satır korundu")
                il.guncelle("bitti", 100, zorla=True)
                continue
            if a.is_ in ("hepsi", "anlam") and not guncel("anlam"):
                il.guncelle("anlam vektörleri", 5, zorla=True)
                if anlam is None:
                    anlam = Anlam()
                t = time.time()
                bloklar, veri = anlam.isle(v)
                (cikti / "anlam").mkdir(parents=True, exist_ok=True)
                (cikti / "anlam" / f"{id_}.bin").write_bytes(veri)
                (cikti / "anlam" / f"{id_}.json").write_text(json.dumps(
                    {**ortak, "model": ANLAM_MODELI, "boyut": 384, "bloklar": bloklar}, ensure_ascii=False), encoding="utf-8")
                print(f"  anlam: {len(bloklar)} parça, {time.time() - t:.0f} sn")
                il.adim(f"Anlam araması hazır · {len(bloklar)} parça")
            if a.is_ in ("hepsi", "ozet") and not guncel("ozet"):
                t = time.time()
                # boş metin de (boş özetle) kaydedilir ki her turda yeniden denenmesin
                il.guncelle("özet başlıyor", 0, zorla=True)
                o = ozetle(v, kat, il) or {"ozet": "", "maddeler": [], "etiketler": [], "baslik": "", "kategori": ""}
                (cikti / "ozet").mkdir(parents=True, exist_ok=True)
                (cikti / "ozet" / f"{id_}.json").write_text(json.dumps(
                    {**ortak, "model": OZET_MODELI, **o}, ensure_ascii=False, indent=1), encoding="utf-8")
                print(f"  özet ({time.time() - t:.0f} sn): {o['baslik']} → {o['kategori']}")
                il.adim(f"Özet hazır · {o['baslik'] or '—'} → {o['kategori'] or '—'}")
            il.guncelle("bitti", 100, zorla=True)
        except Exception as e:  # bir metin bozuksa diğerleri devam etsin
            print(f"  HATA {id_}: {e}")
            il.guncelle("hata", 0, zorla=True, hata=str(e)[:200])


if __name__ == "__main__":
    main()
