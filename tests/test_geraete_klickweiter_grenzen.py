"""Grenzen des Weiter-Schritts im Lauf: Frist und Sperren (Prüferbefunde zu 6b9c3dd0).

BEISPIEL-Seiten aus ``test_geraete_klickweiter``. ``klicke_durch`` verspricht: schneidet
die Frist Kombinationen ab, ist der Lauf ``zeitgrenze``, und jede nicht besuchte heißt
„nicht besucht: Zeitgrenze erreicht“; das gilt auch, wenn die Frist genau nach dem
Warenkorb-POST abläuft und das Tor die Navigation in die Strecke verwirft. Gelesene
Kacheln bleiben, die Kachel 24 seit 08.10.2026 aus sich selbst (``klickkachel``).
Gegenprobe: derselbe Ablauf ohne ``weiter``. Nur eine Sperre von Dokument oder POST des
Klicks beendet den Lauf als gesperrt; sperrt robots.txt nur einen
Zähler, den die Seite beim Klick holt, heißt die Kombination „führt nirgends hin“, und
der nächste Speicher wird versucht. Keine Anfrage verlässt den Rechner.
"""

from __future__ import annotations

from urllib.parse import urlsplit

import pytest
import test_geraete_klickweiter as weiter
from klickbeispiel import karte, seite
from klickserver import Antwort, html, klickserver, laufe

pytestmark = pytest.mark.browser

ZAEHLER = weiter.START_SKRIPT.replace(
    'fetch("/korb"', 'fetch("/zaehler/klick"); if (false) fetch("/korb"'
)
NIRGENDS = "Weiter-Knopf führt nirgends hin: Adresse nach 1 s gleich"


def _mit_robots(chromium, skript: str, regeln: str):
    start = seite(weiter.START.replace("@TEXT@", "Weiter zur Tarifauswahl"), skript)

    def antworte(pfad: str) -> Antwort:
        return html(start) if urlsplit(pfad).path == "/handy/x" else Antwort(204)

    with klickserver(antworte) as server:
        k = karte(**weiter.KARTE)
        lauf = laufe(chromium, server.adresse("/handy/x"), k, regeln, frist_ms=3000)
    return lauf, server


def test_fremde_sperre_macht_den_lauf_nicht_gesperrt(chromium, monkeypatch):
    from telco_radar.collect.geraete import klickweiter

    monkeypatch.setattr(klickweiter, "WEITER_FRIST_MS", 1000)
    lauf, server = _mit_robots(
        chromium, ZAEHLER, "User-agent: *\nDisallow: /zaehler/\n"
    )

    assert lauf.status != "gesperrt", lauf.grund
    assert {(e.variante.speicher, e.grund) for e in lauf.ergebnisse} == {
        ("128", NIRGENDS),
        ("256", NIRGENDS),
    }
    assert [urlsplit(v.url).path for v in lauf.verworfen] == ["/zaehler/klick"] * 2
    assert server.mit("/zaehler") == []


def test_gegenprobe_gesperrter_warenkorb_post_sperrt_den_lauf(chromium, monkeypatch):
    from telco_radar.collect.geraete import klickweiter

    monkeypatch.setattr(klickweiter, "WEITER_FRIST_MS", 1000)
    skript = weiter.START_SKRIPT
    lauf, server = _mit_robots(chromium, skript, "User-agent: *\nDisallow: /korb\n")

    assert lauf.status == "gesperrt"
    assert lauf.grund.startswith(f"Weiter-Knopf: POST {server.adresse('/korb')} ")
    assert server.posts == []
    assert lauf.ergebnisse == []
