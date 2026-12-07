"""Uçtan uca deneme için sahte bir çeviri çıktısı yazar."""
import json
from pathlib import Path
cumleler = [
    "Bugün sabır konusunu konuşacağız kardeşlerim.",
    "Sabır, insanın başına gelen musibetlere Allah'a güvenerek katlanmasıdır.",
    "Peygamber efendimiz sabrın musibetin ilk anında olduğunu söylemiştir.",
    "Sabrın üç çeşidi vardır: ibadete sabır, günahtan uzak durmaya sabır ve belaya sabır.",
    "Namaz kılmak da bir sabırdır, çünkü her gün beş vakit devam ister.",
    "Oruç tutan kimse açlığa ve susuzluğa sabreder.",
    "Şimdi abdestin farzlarına geçelim: yüzü yıkamak, kolları dirseklerle birlikte yıkamak.",
    "Başın dörtte birini meshetmek ve ayakları topuklarla birlikte yıkamak da farzdır.",
    "Abdest bozulursa namaz için yeniden abdest almak gerekir.",
    "Kardeşlerim, şükür de sabır gibi imanın yarısıdır.",
]
parcalar, t = [], 0.0
for tur in range(8):
    for c in cumleler:
        parcalar.append({"bas": round(t, 2), "son": round(t + 5, 2), "metin": c}); t += 5.5
    parcalar.append({"bas": round(t, 2), "son": round(t + 6, 2), "metin": "إِنَّ اللَّهَ مَعَ الصَّابِرِينَ (Bakara 2:153)", "arapca": True,
                     "ayet": {"ref": "2:153", "sure": 2, "sure_adi": "Bakara", "meal": "Şüphesiz Allah sabredenlerle beraberdir."}})
    t += 7
d = Path("metinler/Deneme Hoca"); d.mkdir(parents=True, exist_ok=True)
v = {"id": "deneme0001", "surum": "", "baslik": "Sabır ve abdest", "hoca": "Deneme Hoca", "kaynak": "tg://x/1", "dil": "tr",
     "sure_sn": t, "model": "large-v3", "tarih": "2026-12-07", "ses_dosyasi": None, "parcalar": parcalar}
(d / "Sabır ve abdest [deneme0001].json").write_text(json.dumps(v, ensure_ascii=False), encoding="utf-8")
print(len(parcalar), "parça")
