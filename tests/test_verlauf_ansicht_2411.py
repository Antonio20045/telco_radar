"""Jedes Bild im Preisverlauf ist ein Link auf eine Release-Adresse mit dem Titel der
Bildansicht (24.11.2026).

``app.js`` (#244) öffnet jeden Link auf ``…/releases/download/…<bild>`` in der Ansicht
(Vertrag: ``test_beleg_ansicht_browser``, jeder Link auf ein Belegbild der Seite),
auch die Schritte der neuen Bildfolge im Verlauf. Hier steht, was der Verlauf dafür
liefern muss: Adresse, Klasse und Titel aus ``geraete_verlauf_bild``.
"""

from __future__ import annotations

import re

from bs4 import BeautifulSoup

from telco_radar.report.geraete_verlauf_bild import bildfolge_html, vorschau

RELEASE = (
    "https://github.com/Antonio20045/telco_radar/releases/download/belege-2026-11-24/"
)
BELEGBILD = re.compile(r"/releases/download/[^?#]*\.(?:webp|png|jpe?g)(?:[?#]|$)", re.I)
AUSSCHNITT = {"b": 288, "h": 286, "x": 0, "y": 0, "bw": 800, "bh": 899}


def _schritt(name: str, ausschnitt: dict | None = None) -> dict:
    return {
        "schritt": name,
        "name": name,
        "text": "",
        "url": f"{RELEASE}{name}.webp",
        "fehlt": "",
        "ausschnitt": ausschnitt,
    }


def test_jedes_bild_im_verlauf_ist_ein_beleglink_mit_dem_titel_der_ansicht():
    folge = (_schritt("tarif"), _schritt("preis", AUSSCHNITT))
    html = vorschau({"url": RELEASE + "a.webp"}, "a")
    html += bildfolge_html(folge, "Screenshot")
    html += vorschau({"url": RELEASE + "b.webp", "ausschnitt": AUSSCHNITT}, "b")
    seite = BeautifulSoup(html, "html.parser")
    mit_bild = [a for a in seite.select("a") if a.select_one("img")]
    assert len(mit_bild) == 4
    assert all(BELEGBILD.search(a["href"]) for a in mit_bild)
    streifen = [a for a in mit_bild if "gr-ausschnitt-link" in a["class"]]
    assert len(streifen) == 2
    assert all(a["title"] == "Beleg ansehen" for a in streifen)
