"""1&1: der Quelllink einer Preiszeile öffnet die Geräteseite, nicht die Sitzungsseite.

Live-Abnahme 24.11.2026: der Link einer 1&1-Zeile (``tariffselect?...&traceId=...``)
landete auf der Tarif-Startseite (``https://mobile.1und1.de/?traceId=...``), ein
iPhone war nicht zu sehen: die Tarifauswahl gehört zu einem Warenkorb des Klick-Laufs
(``traceId``), ein Leser hat ihn nicht. Der Link der Zeile ist darum die Geräteseite,
die der Klick-Lauf öffnet (``seiten[].adresse``); die Folgeseite bleibt als Beleg im
Klick-Ergebnis.
"""

from __future__ import annotations

import json
from dataclasses import replace
from urllib.parse import parse_qs, urlsplit

import pytest
from bestand_pfad import WURZEL, lese_wurzel
from klickergebnisse import einsundeins_lesung, erfasst, ergebnisdatei, lauf

from telco_radar.collect.geraete.gegenprobe_einsundeins import produktseite
from telco_radar.collect.geraete.klickrohsatz import ausbeute
from telco_radar.collect.geraete.klickziele import Seitenziel
from telco_radar.geraete_config import lade_katalog

HEUTE = "2026-11-24"
GERAETESEITE = "https://mobile.1und1.de/iphone-16"
SITZUNGSSEITE = (
    "https://mobile.1und1.de/flow2/mobile/ssc-private/tariffselect"
    "?tariffChangeUrl=%2F%2Fmobile.1und1.de%2Fiphone-16"
    "&optionalPrecedingDocuments=%2F%2Fmobile.1und1.de%2Fiphone-16"
    "&traceId=158e359e-6368-4db9-bc34-3eee2c4ab9af"
)
AUFZEICHNUNG = "einsundeins_1und1-2_nacht_20261121.json"
"""Klick-Ergebnis des Nachtlaufs vom 21.11.2026 (Artefakt, unverändert)."""


@pytest.fixture(scope="module")
def katalog():
    return lade_katalog(lese_wurzel())


def _daten(beleg_seite: str | None) -> dict:
    ziel = Seitenziel("apple-iphone-16", None, GERAETESEITE)
    lesung = einsundeins_lesung("128")
    buendel = replace(lesung.buendel, buendelbetrag=25.99, einmalzahlung=140.0)
    kombination = erfasst(replace(lesung, buendel=buendel), "128", "tariff-anf-s-mvl")
    daten = ergebnisdatei(
        "1&1",
        "1und1",
        [(ziel, lauf(ziel, [kombination]))],
        HEUTE,
        vertragsform="ein_vertrag",
    )
    if beleg_seite is not None:
        daten["seiten"][0]["kombinationen"][0]["beleg"] = {"seite": beleg_seite}
    return daten


def test_zeile_mit_sitzungsseite_im_beleg_verlinkt_die_geraeteseite(katalog):
    (satz,) = ausbeute(_daten(SITZUNGSSEITE), katalog).rohsaetze

    assert satz["quelle_url"] == GERAETESEITE
    assert "traceId" not in parse_qs(urlsplit(satz["quelle_url"]).query)


def test_gegenprobe_findet_dieselbe_produktseite(katalog):
    """Die Gegenprobe leitet die Produktseite aus der Quelle ab (``produktseite``):
    die Geräteseite bleibt, was sie ist."""
    (satz,) = ausbeute(_daten(SITZUNGSSEITE), katalog).rohsaetze

    assert produktseite(satz["quelle_url"]) == produktseite(SITZUNGSSEITE)


def test_gegenprobe_der_beleg_seite_ohne_sitzung_bleibt(katalog):
    """Gegenprobe: eine Seite ohne Sitzungsangabe (Telekom mit installmentValue) ist
    weiter die Quelle."""
    seite = "https://www.telekom.de/shop/geraet/apple/x?tariffId=MF_1&instalmentId=24"

    (satz,) = ausbeute(_daten(seite), katalog).rohsaetze

    assert satz["quelle_url"] == seite


def test_alle_zeilen_der_aufzeichnung_verlinken_geraeteseiten(katalog):
    """Gegen echte Klickdaten: keine Quelle trägt eine Sitzungsangabe und jede ist die
    Geräteseite ihrer Seite; die Aufzeichnung trägt die Sitzungsseite im Beleg."""
    daten = json.loads(
        (WURZEL / "tests" / "fixtures" / "klickcrawler" / AUFZEICHNUNG).read_text(
            "utf-8"
        )
    )
    adressen = {s["adresse"] for s in daten["seiten"]}
    belege = [
        k["beleg"]["seite"]
        for s in daten["seiten"]
        for k in s["kombinationen"]
        if k.get("beleg")
    ]
    saetze = ausbeute(daten, katalog).rohsaetze

    assert any("traceId" in b for b in belege), "Aufzeichnung ohne Sitzungsseite"
    assert saetze, "ohne Rohsätze prüft der Test nichts"
    assert {s["quelle_url"] for s in saetze} <= adressen
    assert not [s for s in saetze if "traceId" in s["quelle_url"]]
