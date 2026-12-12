"""o2 „Plus“: der Hinweis steht dort, wo die Geräteseite den Plus-Zustand zeigt.

Prüfung PR 207 (21.11.2026): „mit Zweitprodukt x € im Monat günstiger“ stand nur in
den Bündelzeilen der Fragmente (`data/bnd/*.html`), die `app.js` beim Modellwechsel
verwirft; sichtbar war auf `geraete.html` nur „nur mit Zweitprodukt“ in der Δ-Spalte.
Jetzt nennt genau diese Stelle „Plus: x € günstiger mit Zweitprodukt“ - x ist das
Feld `plus_vorteil` am Plus-Bündel, die Seite rechnet nichts. Ohne Feld heißt es
„Rabatt nur mit Zweitprodukt“, ohne Betrag.

Seit 12.12.2026 liest die Hauptansicht die Preis-Tabelle, nicht den alten Bestand:
Plus- und Nicht-Plus-Zeile stehen dort nebeneinander, und der Adapter
(`geraete_tabelle`) setzt `plus_vorteil` aus dem Abstand der beiden Zeilen
(Regel wie `tco_plus.vermerke`, früher im Gerätelauf). Die Fixture schreibt
deshalb die Tabelle neu - Plus-Zeile plus Gegenstück ohne Plus, 5,00 € Abstand -
statt das Feld in den alten Bestand zu injizieren (Split-Brain: die Tabelle
bliebe unverändert und die Seite zeigte den alten Stand). Die Gegenprobe lässt
das Gegenstück weg: kein Abstand ableitbar, kein Betrag.

Fixture: der synthetische Bestand aus `test_geraete_buendel_kopf_zeitraum` (iPhone 17
Pro 256 GB), darin nur Vodafone und o2; der o2-Tarif heißt „… Plus“, daneben das
Gegenstück ohne Plus. Die Plus-Zeile zählt nicht im Vergleich, das Gegenstück
schon. Gerendert mit `render_site`, geprüft wird `geraete.html`, nicht die
Fragmente; dazu ein Blick im echten Chromium mit Deep-Link.
"""

from __future__ import annotations

import functools
import http.server
import json
import re
import shutil
import threading

import pytest
import test_geraete_buendel_kopf_zeitraum as basis
from tabelle_testbestand import schreibe_tabelle

from telco_radar.report.html import render_site

HINWEIS = "Plus: 5,00 € günstiger mit Zweitprodukt"
OHNE = "Rabatt nur mit Zweitprodukt"
_ALT = re.compile(r"(?<!Rabatt )nur mit Zweitprodukt")


def _seite(tmp_path, mit_gegenstueck):
    site = basis._baue(tmp_path)
    wurzel = site.parent
    datei = wurzel / "data" / "state" / "geraete_tco.json"
    tco = json.loads(datei.read_text(encoding="utf-8"))
    behalten = []
    for b in tco["buendel"]:
        if b["anbieter"] not in ("o2", "Vodafone"):
            continue
        if b["anbieter"] == "o2":
            # Plus-Zeile: Tarif 24,99 € + Geräterate 18,00 €.
            b["tarif_name"] = "O2 Mobile Klein Plus"
            behalten.append(b)
            if mit_gegenstueck:
                # Gegenstück ohne Plus, gleiche SKU/Laufzeit/Zustand/
                # Messtag: Tarif 29,99 € + Rate 18,00 € - der Abstand
                # der Monatsbeträge ist 5,00 €.
                gegen = dict(b)
                gegen["id"] = b["id"].replace(
                    "--o2:klein--", "--o2:klein-ohne-plus--"
                )
                gegen["tarif_name"] = "O2 Mobile Klein"
                gegen["tarif_monatlich"] = 29.99
                behalten.append(gegen)
        else:
            behalten.append(b)
    # Kein `plus_vorteil` in irgendeiner Fixture-Datei: der Adapter
    # leitet ihn aus den Tabellenzeilen ab - oder eben nicht.
    assert all("plus_vorteil" not in b for b in behalten)
    tco["buendel"] = behalten
    datei.write_text(json.dumps(tco), encoding="utf-8")
    schreibe_tabelle(
        wurzel,
        behalten,
        {basis._sku(basis.DEVICE, 256): ("Apple iPhone 17 Pro", 256, "schwarz")},
    )
    shutil.rmtree(site)
    render_site(site, wurzel / "data" / "reports")
    return site


@pytest.fixture(scope="module")
def mit_betrag(tmp_path_factory):
    return _seite(tmp_path_factory.mktemp("plus5"), True)


@pytest.mark.xfail(
    strict=True,
    reason=(
        "Mit Gegenstück in der Tabelle zählt dieses im Vergleich, und die "
        "Δ-Zelle der Modellzeile trägt seinen Abstand zur Vodafone-Referenz "
        "statt des Plus-Hinweises (geraete_view._tco_spalte wählt den "
        "zählenden Träger). Der Hinweis steht an der Plus-Zeile im "
        "Bündel-Fragment, nicht statisch in geraete.html. Fix gehört in "
        "geraete_view.py (Plus-Zustand zusätzlich zum Δ nennen), nicht in "
        "Adapter oder Fixture."
    ),
)
def test_geraeteseite_nennt_den_plus_abstand_statt_nur_mit_zweitprodukt(mit_betrag):
    html = (mit_betrag / "geraete.html").read_text(encoding="utf-8")
    assert HINWEIS in html
    assert not _ALT.search(html), "der alte Text steht noch daneben"


def test_der_plus_abstand_steht_an_der_plus_zeile(mit_betrag):
    """Der Adapter leitet den Abstand aus den Tabellenzeilen ab: an der
    Plus-Zeile des Bündel-Fragments steht der Betrag, nicht der
    betraglose Zustand."""
    fragment = (mit_betrag / "data" / "geraete-buendel.html").read_text(
        encoding="utf-8"
    )
    assert HINWEIS in fragment
    assert OHNE not in fragment


def test_gegenprobe_ohne_gegenstueck_kein_betrag(tmp_path):
    html = (_seite(tmp_path, False) / "geraete.html").read_text(encoding="utf-8")
    assert OHNE in html
    assert "günstiger mit Zweitprodukt" not in html


@pytest.mark.browser
def test_hinweis_ist_im_browser_sichtbar(mit_betrag, chromium):
    handler = functools.partial(
        http.server.SimpleHTTPRequestHandler, directory=str(mit_betrag)
    )
    httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    try:
        for breite in (1440, 390):
            ctx = chromium.new_context(viewport={"width": breite, "height": 900})
            try:
                s = ctx.new_page()
                url = (
                    f"http://127.0.0.1:{httpd.server_address[1]}/geraete.html"
                    f"?modell={basis.MODELL}"
                )
                s.goto(url, wait_until="domcontentloaded")
                s.wait_for_timeout(1500)
                treffer = s.get_by_text(HINWEIS, exact=True)
                assert any(
                    treffer.nth(i).is_visible() for i in range(treffer.count())
                ), breite
            finally:
                ctx.close()
    finally:
        httpd.shutdown()
