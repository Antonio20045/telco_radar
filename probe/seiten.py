"""Seiten, die der Radar täglich im Browser liest: kommt ohne Schalter Inhalt?"""
import re
import sys
from types import SimpleNamespace

sys.path.insert(0, "src")
from telco_radar.collect.http import BROWSER_UA
from telco_radar.collect.newsroom_js import render_html
from telco_radar.collect.schutz import ist_challenge

for url in sys.argv[1:]:
    try:
        html = render_html(url, 25, BROWSER_UA)
        schutz = ist_challenge(SimpleNamespace(headers={}, status_code=200, text=html))
        print(f"{url}: {len(html)} Zeichen, {len(re.findall('<a ', html))} Links, Prüfseite={schutz}", flush=True)
    except Exception as exc:
        print(f"{url}: FEHLER {type(exc).__name__} {str(exc)[:150]}", flush=True)
