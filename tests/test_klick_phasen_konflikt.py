"""Klick-Sätze mit leerer und gelesener Phasenliste auf demselben Schlüssel.

Telekom 22.11.2026: Der Kombinationssatz (Phasen gelesen, ``beleg_id``) und der
Übersichtssatz (``tarif_phasen: []``, nicht gelesen) nennen dieselben Preise. Eine leere
Phasenliste ist „nicht gelesen“ und kein Widerspruch; der Satz mit den meisten Angaben
gilt. Zwei verschieden gelesene Phasenlisten bleiben mehrdeutig. Ohne Netz, ohne Uhr.
"""

from __future__ import annotations

import copy

import pytest
from bestand_pfad import lese_wurzel
from klickergebnisse import TELEKOM_SEITE, erfasst, ergebnisdatei, lauf, telekom_lesung

from telco_radar.analyze.klick_zusammenfuehrung import (
    fuehre_zusammen,
    je_schluessel_ein_satz,
    klickschluessel,
    schluesseltext,
)
from telco_radar.geraete_config import lade_katalog
from telco_radar.report.geraete_tco_karten import geraet_aus_sku

HEUTE = "2026-09-29"
PHASEN = [{"von_monat": 1, "bis_monat": 36, "betrag": 59.99}]


@pytest.fixture(scope="module")
def kombination() -> dict:
    """Ein echter Telekom-Klick-Rohsatz (Kombination) mit gelesener Phase."""
    katalog = lade_katalog(lese_wurzel())
    kombi = erfasst(telekom_lesung("36", "199"), laufzeit=36)
    seiten = [(TELEKOM_SEITE, lauf(TELEKOM_SEITE, [kombi]))]
    datei = ergebnisdatei("Telekom", "telekom", seiten, HEUTE)
    zug = fuehre_zusammen(
        [], [datei], katalog, HEUTE, lambda sku: geraet_aus_sku(sku, katalog)
    )
    saetze = [s for s in zug.rohsaetze if s.get("quelle_art") == "klick"]
    assert len(saetze) == 1
    satz = copy.deepcopy(saetze[0])
    satz["beleg_id"] = satz.get("beleg_id") or "beleg-1"
    satz["tarif_phasen"] = copy.deepcopy(PHASEN)
    return satz


def _uebersicht(kombination: dict) -> dict:
    """Der Übersichtssatz zur Kombination: gleiche Preise, nichts weiter gelesen."""
    satz = copy.deepcopy(kombination)
    satz.update(
        beleg_id=None, tarif_phasen=[], quelle_url="https://x.example/uebersicht"
    )
    return satz


@pytest.mark.parametrize(
    "reihenfolge", [1, -1], ids=["kombination_zuerst", "uebersicht_zuerst"]
)
def test_leere_phasen_widersprechen_gelesenen_nicht(kombination, reihenfolge):
    saetze = [kombination, _uebersicht(kombination)][::reihenfolge]

    eindeutig, mehrdeutig = je_schluessel_ein_satz(saetze)

    assert mehrdeutig == []
    assert len(eindeutig) == 1
    assert eindeutig[0]["tarif_phasen"] == PHASEN
    assert eindeutig[0]["beleg_id"] == kombination["beleg_id"]


def test_verschieden_gelesene_phasen_bleiben_mehrdeutig(kombination):
    andere = copy.deepcopy(kombination)
    andere["tarif_phasen"] = [{"von_monat": 1, "bis_monat": 36, "betrag": 49.99}]

    eindeutig, mehrdeutig = je_schluessel_ein_satz(
        [kombination, andere, _uebersicht(kombination)]
    )

    assert eindeutig == []
    assert mehrdeutig == [
        schluesseltext(klickschluessel(kombination, mit_zustand=True))
    ]


def test_verschiedene_preise_bleiben_trotz_leerer_phasen_mehrdeutig(kombination):
    uebersicht = _uebersicht(kombination)
    uebersicht["geraet_monatsrate"] = (kombination["geraet_monatsrate"] or 0) + 1

    eindeutig, mehrdeutig = je_schluessel_ein_satz([kombination, uebersicht])

    assert eindeutig == []
    assert len(mehrdeutig) == 1


def test_zwei_leere_phasenlisten_mit_gleichen_preisen_sind_eindeutig(
    kombination,
):
    a = _uebersicht(kombination)
    eindeutig, mehrdeutig = je_schluessel_ein_satz([a, copy.deepcopy(a)])

    assert (len(eindeutig), mehrdeutig) == (1, [])
