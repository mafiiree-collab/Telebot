#!/usr/bin/env python3
"""Bulunan bir okuyuştan MP4 yapar ve release 'tilavet'e koyar (uygulama oradan telefona indirir).

Ortam: ID (kimlik), BOYUT (9x16 | 16x9), MEAL (tr | en | tr+en | yok), GH_TOKEN, TG_BOT_TOKEN
Çıktı adı: <Sure>_<a1-a2>_<boyut>_<meal>_<id>.mp4
"""
import json, os, subprocess, sys, tempfile, urllib.request
from pathlib import Path

KOK = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(Path(__file__).parent))
import tilavet_video as V

i, boyut, meal = os.environ["ID"], os.environ.get("BOYUT", "9x16"), os.environ.get("MEAL", "tr")
zid = (os.environ.get("ZEMIN") or "").strip()
takip = json.loads((KOK / "tilavet" / "takip" / f"{i}.json").read_text(encoding="utf-8"))
s = takip["sure"]
a1, a2 = takip["ayetler"][0]["a"], takip["ayetler"][-1]["a"]
ad = V.NAMES["tr"][s - 1].replace("'", "").replace(" ", "-")
ad = f"{ad}_{a1}-{a2}_{boyut}_{meal.replace('+', '-')}" + (f"_z{zid}" if zid else "") + f"_{i}.mp4"

with tempfile.TemporaryDirectory() as tmp:
    ses = os.path.join(tmp, f"ses_{i}.m4a")
    subprocess.run(["gh", "release", "download", "tilavet", "-p", f"ses_{i}.m4a", "-D", tmp, "--clobber"], check=True)
    zemin = None
    if zid:
        subprocess.run(["gh", "release", "download", "tilavet", "-p", f"zemin_{zid}.mp4", "-D", tmp, "--clobber"], check=True)
        zemin = os.path.join(tmp, f"zemin_{zid}.mp4")
    cikti = os.path.join(tmp, ad)
    V.video(takip, ses, boyut, meal, cikti, zemin=zemin)
    subprocess.run(["gh", "release", "upload", "tilavet", cikti, "--clobber"], check=True)
    print("Hazır:", ad, os.path.getsize(cikti) // 1024, "KB")
    # Telegram'a da gönder (50 MB'a kadar)
    tok = os.environ.get("TG_BOT_TOKEN")
    g = json.loads((KOK / "tilavet" / "gelenler.json").read_text(encoding="utf-8"))
    url = next((u for u, v in g.items() if v.get("id") == i), "")
    if tok and url and os.path.getsize(cikti) < 49 * 1024 * 1024:
        chat = url[5:].split("/")[0]
        subprocess.run(["curl", "-s", "-o", "/dev/null", f"https://api.telegram.org/bot{tok}/sendVideo",
                        "--form-string", f"chat_id={chat}", "-F", f"video=@{cikti}",
                        "--form-string", "supports_streaming=true",
                        "--form-string", f"caption=📖 {V.NAMES['tr'][s - 1]} {s}:{a1}-{a2}"])
