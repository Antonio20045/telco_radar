"""„Bei Telekom nicht im Angebot“ statt „kein Bündel erhoben“ (Pitch 4, Schnitt 4).

Die Klick-Ergebnisdatei ``telekom.json`` trägt ``uebersichten[]`` (``klickuebersicht``).
Ein Gerät bekommt den Satz „Bei Telekom nicht im Angebot (Übersicht vom 09.10.2026
ganz gelesen)“ nur, wenn am Tag der Datei alle Übersichten gelesen und vollständig
sind, kein Titel unbekannt blieb und das Gerät mit keinem Speicher in einer Übersicht
steht. Gegenproben: eine Übersicht unvollständig, gestört oder mit unbekanntem Titel,
oder das Gerät nur mit anderem Speicher in der Übersicht: kein Satz. Datum fest.
"""

from __future__ import annotations


import pytest
from bestand_pfad import lese_wurzel

from telco_radar.collect.geraete.klicklauf import LAUF_GELESEN
from telco_radar.collect.geraete.klickrohsatz import ausbeute
from telco_radar.geraete_config import lade_katalog

TAG = "2026-10-09"
X = "apple-iphone-17-pro"
Y = "apple-iphone-17"
TARIFE = ("MF_17791", "MF_17779", "MF_17785", "MF_17797", "MF_17803")
ADRESSE = "https://www.telekom.de/shop/geraete/smartphones?tariffId={}"


@pytest.fixture(scope="module")
def katalog():
    return lade_katalog(lese_wurzel())


def _satz(titel: str, gb: int) -> dict:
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
        "url": "https://www.telekom.de/shop/geraet/apple/apple-iphone-17/x-256-gb",
    }


def _uebersicht(tarif: str, saetze: list[dict], **felder) -> dict:
    eintrag = {
        "adresse": ADRESSE.format(tarif),
        "status": LAUF_GELESEN,
        "grund": None,
        "saetze": saetze,
        "seiten": [],
        "vollstaendig": True,
        "unvollstaendig": None,
    }
    return {**eintrag, **felder}


def _datei(*, dritte: dict | None = None, extra: list[dict] = ()) -> dict:
    """Fünf vollständige Übersichten; iPhone 17 (Y) steht in jeder, X in keiner."""
    uebersichten = [
        _uebersicht(t, [_satz("Apple iPhone 17 256 GB", 256), *extra]) for t in TARIFE
    ]
    if dritte is not None:
        uebersichten[2] = {**uebersichten[2], **dritte}
    return {
        "anbieter": "telekom",
        "name": "Telekom",
        "datum": TAG,
        "format": 1,
        "laufstatus": LAUF_GELESEN,
        "grund": None,
        "seiten": [],
        "uebersichten": uebersichten,
    }


def test_ausbeute_meldet_angebotene_geraete_und_vollstaendigkeit(katalog):
    daten = ausbeute(_datei(), katalog).als_daten()
    assert daten["angeboten"] == [Y]
    assert X in daten["nicht_im_angebot"]
    assert Y not in daten["nicht_im_angebot"]
