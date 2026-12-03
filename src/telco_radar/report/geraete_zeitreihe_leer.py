"""Der Zustand der Zeitreihe nach einer gescheiterten Aufbereitung.

Aus `geraete_zeitreihe` ausgelagert (Riesendatei-Basis); `geraete_zeitreihe.leer`
bleibt der Name, unter dem die Seite es ruft.
"""

from __future__ import annotations

from . import geraete_bewegung
from .geraete_laufzeit import ALLE_TEXT, LAUFZEIT_STANDARD, LAUFZEITEN


def leer() -> dict:
    """Der Zustand nach einer gescheiterten Aufbereitung.

    Kein "alles leer und gut": die Vorlage meldet den Ausfall sichtbar
    (hat_daten False, paare leer), die übrigen Reiter der Seite bleiben
    davon unberührt - dieselbe Trennung wie `geraete_tco_view.leer()`.
    """
    return {
        "hat_daten": False,
        "start": None,
        "start_block": None,
        "paare": [],
        "baender": {},
        "band_folge": [],
        "bewegung_woche": geraete_bewegung.ausfall(
            geraete_bewegung.AUSFALL_AUFBEREITUNG
        ),
        "suchindex": [],
        "daten": {
            "vorgabe": "",
            "start_band": "",
            "start_laufzeit": LAUFZEIT_STANDARD,
            "laufzeiten": list(LAUFZEITEN),
            "alle_text": ALLE_TEXT,
            "modelle_gesamt": 0,
            "suchindex": [],
            "erlaubt": {},
            "titel": {},
            "bnd_titel": {},
            "bnd_titel_ohne": {},
        },
    }
