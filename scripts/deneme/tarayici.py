"""Telefondaki aramanın aynısı: transformers.js (WASM) ile tarayıcıda sorgu vektörü; Python'daki vektörle karşılaştırır."""
import http.server, json, sys, threading, numpy as np
from playwright.sync_api import sync_playwright
sayfa = """<!doctype html><meta charset=utf-8><script type=module>
try{const t=await import("https://cdn.jsdelivr.net/npm/@huggingface/transformers@3.8.1");t.env.allowLocalModels=false;
const b=await t.pipeline("feature-extraction","Xenova/multilingual-e5-small",{dtype:"q8"});
const v=(await b("query: sabır",{pooling:"mean",normalize:true})).data;window.SONUC=JSON.stringify(Array.from(v));}
catch(e){window.SONUC="HATA "+e}</script>"""
open("s.html", "w").write(sayfa)
h = http.server.ThreadingHTTPServer(("127.0.0.1", 8765), http.server.SimpleHTTPRequestHandler)
threading.Thread(target=h.serve_forever, daemon=True).start()
with sync_playwright() as p:
    b = p.chromium.launch(channel="chrome")
    s = b.new_page(); s.on("console", lambda m: print("konsol:", m.text))
    s.goto("http://127.0.0.1:8765/s.html"); s.wait_for_function("window.SONUC", timeout=300000)
    r = s.evaluate("window.SONUC"); b.close()
if r.startswith("HATA"):
    print(r); sys.exit(1)
js = np.array(json.loads(r))
sys.path.insert(0, "scripts"); import zeka
py = zeka.Anlam().vektor(["query: sabır"])[0]
print("tarayıcı ilk 5:", js[:5]); print("python ilk 5:", py[:5]); print("benzerlik (1'e yakın olmalı):", float(js @ py))
