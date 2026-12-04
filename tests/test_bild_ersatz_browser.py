"""Ein Fremdbild, das nicht laedt, wird zur Karte ohne Bild, nie zum kaputten Bild.

Seit 04.12.2026 holt Render die Fremdbilder beim Bau von ihrer Quelle. Am selben
Tag lieferte mobile.1und1.de dem Render-Bau 23 Promo-Bilder nicht; live standen
16 kaputte Bildsymbole auf Promo und Differenzierung. Hier wird die echte Seite
gebaut, dann fehlen ALLE Fremdbilder (der schlimmste Render-Bau), und Chromium
misst, was der Besucher sieht.
"""

from __future__ import annotations

import contextlib
import functools
import http.server
import shutil
import socket
import threading
from pathlib import Path

import pytest
from bestand_pfad import BILDER_ZUSTAND, abbild

from telco_radar.config import load_config
from telco_radar.report.html import render_site

_MESSUNG = """async () => {
  for (let y = 0; y < document.body.scrollHeight; y += 500) {
    window.scrollTo(0, y);
    await new Promise(r => setTimeout(r, 30));
  }
  await new Promise(r => setTimeout(r, 400));
  const fremd = [...document.querySelectorAll('img')].filter(
    b => /(^|\\/)images\\//.test(b.getAttribute('src') || ''));
  return {
    kaputt: fremd.filter(b => b.complete && !b.naturalWidth)
      .map(b => b.getAttribute('src')),
    flaechen: [...document.querySelectorAll('[data-bild-ersatz]')].filter(f => {
      const b = f.tagName === 'IMG' ? f : f.querySelector('img');
      return b && b.complete;
    }).length,
    typo: document.querySelectorAll('.pkarte .pk-bild--typo').length,
    typo_mit_zahl: [...document.querySelectorAll('.pkarte')].filter(
      k => k.querySelector('.pk-bild--typo') && k.querySelector('.pk-zahl')).length,
    mg_ohne_bild: document.querySelectorAll('.mg.mg--ohne-bild').length,
    mg_mit_bild: document.querySelectorAll('.mg .mg-bild').length,
  };
}"""


@contextlib.contextmanager
def _server(site: Path):
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    handler = functools.partial(
        http.server.SimpleHTTPRequestHandler, directory=str(site)
    )
    httpd = http.server.ThreadingHTTPServer(("127.0.0.1", port), handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    try:
        yield f"http://127.0.0.1:{port}"
    finally:
        httpd.shutdown()


@pytest.fixture(scope="module")
def _site(tmp_path_factory):
    """Die echte Seite mit Bildern gebaut; danach fehlt jedes Fremdbild."""
    wurzel = tmp_path_factory.mktemp("bildersatz")
    berichte = abbild(wurzel)
    for name in ("promo_images", "report_images"):
        shutil.copytree(BILDER_ZUSTAND / name, wurzel / "data" / "state" / name)
    site = wurzel / "site"
    render_site(site, berichte, load_config(wurzel))
    weg = 0
    for ordner in (site / "images", site / "promo" / "images"):
        for datei in ordner.glob("*.jpg"):
            datei.unlink()
            weg += 1
    assert weg > 20, "die Seite trug kaum Fremdbilder - der Test misst nichts"
    return site


def _miss(chromium, site: Path, pfad: str) -> dict:
    with _server(site) as wurzel:
        seite = chromium.new_page(viewport={"width": 1440, "height": 900})
        try:
            seite.goto(f"{wurzel}/{pfad}", wait_until="networkidle")
            return seite.evaluate(_MESSUNG)
        finally:
            seite.close()


def test_promo_ohne_geholte_bilder_zeigt_schriftkacheln(_site, chromium):
    m = _miss(chromium, _site, "promo/index.html")
    assert m["kaputt"] == [], f"kaputte Bilder auf Promo: {m['kaputt'][:5]}"
    assert m["flaechen"] == 0, "eine gescheiterte Bildflaeche blieb stehen"
    assert m["typo"] > 0
    assert m["typo_mit_zahl"] == 0, "Kachelzahl doppelt: im Motiv und darunter"


def test_meldungen_ohne_geholte_bilder_haben_die_form_ohne_bild(_site, chromium):
    m = _miss(chromium, _site, "meldungen.html")
    assert m["kaputt"] == [], f"kaputte Bilder auf Meldungen: {m['kaputt'][:5]}"
    assert m["mg_mit_bild"] == 0
    assert m["mg_ohne_bild"] > 0
