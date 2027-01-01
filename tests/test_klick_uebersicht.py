"""Telekom-Übersicht im Klick-Tageslauf (Pitch 4, Schnitt 2).

Der Klick-Tageslauf liest für die Telekom vor den Produktseiten die Smartphone-Übersicht
je Tarif (``uebersichten:`` in ``config/klick_tageslauf.yaml``) im echten Browser, über
dasselbe Tor und dieselbe Wache wie eine Produktseite, und gibt ``page.content()`` an
``telekom.lies_buendel``. ``klickrohsatz.ausbeute`` macht daraus Rohsätze der Quelle
``klick``. Die Übersicht ist die gespeicherte echte Antwort
``tests/fixtures/geraete/telekom_kategorie_buendel_magentamobil_s.html.gz``
(MagentaMobil S, 08.09.2026), ausgeliefert von einem lokalen Server auf 127.0.0.1;
fremde Hosts sperrt robots.txt im Test, es geht nichts ins Netz. Seit Oktober 2026
liest die Telekom-Lesart die Datenantwort (``test_klick_uebersicht_liste``); die
Browsertests hier lesen mit der Lesart des serverseitigen Zustands (``ZUSTAND``).
"""

from __future__ import annotations


import pytest
from bestand_pfad import kachel_wurzel, lese_wurzel

from telco_radar.collect.geraete.klicklauf import (
    LAUF_GELESEN,
    LAUF_GESTOERT,
)
from telco_radar.collect.geraete.klickrohsatz import (
    LUECKE_GERAET,
    LUECKE_SEITE,
    ausbeute,
)
from telco_radar.collect.geraete.klickziele import (
    TAGESDATEI,
    ErkundungszielFehler,
    lade_ziele,
)
from telco_radar.geraete_config import lade_katalog

HEUTE = "2026-10-09"
UEBERSICHT_M = "https://www.telekom.de/shop/geraete/smartphones?tariffId=MF_17791"


@pytest.fixture(scope="module")
def katalog():
    return lade_katalog(lese_wurzel())


@pytest.fixture(scope="module")
def telekom():
    ziele = lade_ziele(kachel_wurzel(), TAGESDATEI, hoechste=None)
    return next(z for z in ziele if z.schluessel == "telekom")


def _uebersicht(saetze: list[dict], status: str = LAUF_GELESEN) -> dict:
    return {
        "adresse": UEBERSICHT_M,
        "status": status,
        "grund": None,
        "saetze": saetze,
        "beleg": {"seite": UEBERSICHT_M, "zeitpunkt": "2026-10-09T05:00:00Z"},
    }


def _satz(titel: str, gb: int | None = 256) -> dict:
    return {
        "titel": titel,
        "speicher_gb": gb,
        "tarif_name": "MagentaMobil M",
        "tarif_slug": "MF_17791",
        "tarif_monatlich": 49.95,
        "geraet_zuzahlung": 1.0,
        "geraet_monatsrate": 40.0,
        "anschlusspreis": 39.95,
        "laufzeit_monate": 36,
        "url": "https://www.telekom.de/shop/geraet/apple/apple-iphone-18-pro/x-256-gb",
    }


def test_auto_katalog_und_unbekannter_titel_als_luecke(katalog):
    saetze = [_satz("iPhone 18 Pro 256 GB kosmisch"), _satz("Beispielfon Z9 256 GB")]
    gestoert = _uebersicht([], LAUF_GESTOERT)
    daten = {
        "name": "Telekom",
        "datum": HEUTE,
        "seiten": [],
        "uebersichten": [_uebersicht(saetze), gestoert],
    }
    aus = ausbeute(daten, katalog)
    assert [s["device_id"] for s in aus.rohsaetze] == ["apple-iphone-18-pro"]
    assert aus.rohsaetze[0]["quelle_url"] == _satz("")["url"]
    assert aus.luecken[LUECKE_GERAET] == 1
    assert aus.luecken[LUECKE_SEITE] == 1


def test_tagesdatei_nennt_die_uebersicht_wortlich_aus_den_quellen(telekom):
    assert telekom.uebersichten[0] == UEBERSICHT_M


def test_zusammengesetzte_uebersicht_wird_abgelehnt(tmp_path):
    wurzel = lese_wurzel()
    (tmp_path / "config").mkdir()
    for name in ("geraete_quellen.yaml", "geraete_katalog.yaml"):
        (tmp_path / "config" / name).symlink_to(wurzel / "config" / name)
    text = (wurzel / TAGESDATEI).read_text(encoding="utf-8")
    falsch = text.replace(UEBERSICHT_M, UEBERSICHT_M + "&itemPerPage=96")
    (tmp_path / TAGESDATEI).write_text(falsch, encoding="utf-8")
    with pytest.raises(ErkundungszielFehler, match="uebersichten"):
        lade_ziele(tmp_path, TAGESDATEI, hoechste=None)
