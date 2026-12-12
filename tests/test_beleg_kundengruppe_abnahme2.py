"""Abnahme 24.11.2026 (c): „Screenshots zu dieser Auswahl“ zeigt nur Folgen der Wahl.

Eine Zeile ohne Tarifstufe trug ``data-kombi=":24"``, also „unter jeder Wahl“ (so
standen alle acht Telekom-Young-Folgen unter jeder Stufe). Young erbt jetzt die
Stufe seines Grundtarifs (``test_band_kundengruppe_grundtarif_abnahme2``). Eine
Kundengruppen-Zeile ohne Volumen und Grundtarif steht unter keiner Stufe, eine
andere Zeile ohne Stufe (unbegrenzt ohne Beleg) bleibt, wie sie war.
Echtes Chromium mit dem echten ``app.js`` auf der Seite von ``test_beleg_kombi``.
Der Browser-Test klont eine Belegzeile; seit die Hauptansicht die Preis-Tabelle
liest, gibt es keine Belegzeilen mehr (keine ``beleg_id`` in der Tabelle) - er
steht strict xfail mit demselben Grund wie die Beleg-Tests dort, die
``kombi``-Schlüssel selbst bleiben oben geprüft.
"""

from __future__ import annotations

import functools
import http.server
import threading

import pytest
import test_beleg_kombi as seite_kombi
from test_beleg_kombi import site as kombi_site

from telco_radar.report.geraete_zeilenbelege import kombi

FIXTURES = (kombi_site,)
"""Die Seite von ``test_beleg_kombi`` lädt als Fixture mit."""
YOUNG = {
    "anbieter": "Telekom",
    "band": None,
    "laufzeit_sichtbar": 24,
    "nur_kundengruppe": True,
}
OHNE_STUFE = {**YOUNG, "nur_kundengruppe": False}


def test_young_ohne_stufe_traegt_keine_stufe_der_wahl():
    assert kombi(YOUNG) == "kundengruppe:24"


def test_gegenprobe_andere_zeilen_behalten_ihren_schluessel():
    assert kombi(OHNE_STUFE) == ":24"
    assert kombi({**YOUNG, "band": "xl"}) == "xl:24"
    assert kombi({**OHNE_STUFE, "band": "m", "laufzeit_sichtbar": 36}) == "m:36"


KLON = """(kombi) => {
  const li = [...document.querySelectorAll('#gr-bnd-gruppe .gr-beleg-paar')]
    .find(l => l.getAttribute('data-anbieter') === 'o2');
  const k = li.querySelector('.gr-beleg-zeile').cloneNode(true);
  k.setAttribute('data-kombi', kombi);
  k.querySelector('summary').textContent = 'KLON';
  li.appendChild(k);
}"""


def _klon_sichtbar(chromium, adresse: str, breite: int, kombi_klon: str) -> bool:
    ctx = chromium.new_context(viewport={"width": breite, "height": 900})
    try:
        s = ctx.new_page()
        s.goto(adresse, wait_until="domcontentloaded")
        s.click("#gr-zr-laufzeiten button[data-lz='36']")
        s.click("#gr-zr-laufzeiten button[data-lz='24']")
        s.evaluate(KLON, kombi_klon)
        s.click("#gr-zr-laufzeiten button[data-lz='36']")
        s.click("#gr-zr-laufzeiten button[data-lz='24']")
        return any("KLON" in z for z in seite_kombi._sichtbar(s, "o2")["zeilen"])
    finally:
        ctx.close()


@pytest.mark.browser
@seite_kombi.BELEG_XFAIL
def test_young_folge_steht_unter_keiner_gewaehlten_stufe(kombi_site, chromium):
    handler = functools.partial(
        http.server.SimpleHTTPRequestHandler, directory=str(kombi_site)
    )
    httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    try:
        adresse = f"http://127.0.0.1:{httpd.server_address[1]}/geraete.html"
        for breite in (1440, 390):
            assert not _klon_sichtbar(chromium, adresse, breite, kombi(YOUNG)), breite
            assert _klon_sichtbar(chromium, adresse, breite, kombi(OHNE_STUFE)), breite
    finally:
        httpd.shutdown()
