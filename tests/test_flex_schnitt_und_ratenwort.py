"""Was vom Flex-Schnitt/Ratenwort bleibt, seit die Hauptansicht die Tabelle liest.

Gelöscht am 12.12.2026 (6 Tests: Ratenwort „36 + 12“ an Karte und
Bündelzeile, Ø leer bei Flex, Vergleichswert/Sortierung mit Flex,
Bündelzeile ohne Ø bei Flex, Modellzeile mit Flex als bestem Angebot):
1&1 ist nicht unter den sechs Anbietern der neuen Lösung (Telekom,
Vodafone, o2, MediaMarkt, Saturn, congstar); die Preis-Tabelle enthält
keine 1&1-Zeilen und keine Spalten für Bündelmonatspreis
(`buendel_monatlich`) oder Nachraten (`nachraten_monate`/`nachrate`).
Das „36 + 12 Monate Flex“-Verhalten stammt aus der alten Klick-Methode
und wird nicht mehr gewollt. Gekürzt statt gelöscht sind die Tests, die
daneben generisches Verhalten prüften (Ratenwort ohne Bündelbetrag,
Monatsangabe, Export-Ø, Ø einer Karte ohne Nachraten): ihre
Flex-/1&1-Hälften sind raus, die generischen Aussagen bleiben.

Geblieben ist das anbieterunabhängige Ø €/Monat: eine Modellzeile und
der Modellexport tragen den Durchschnitt der besten Karte, eine Karte
ohne Nachraten hat immer ihren Durchschnitt, und das Ratenwort einer
getrennten Rate heißt „Raten“, nie „Monatsraten“.
"""

from __future__ import annotations

import csv
import io

from telco_radar.geraete_model import Geraet, Katalog, device_id
from telco_radar.report import geraete_export, geraete_laufzeit, geraete_view
from telco_radar.report.geraete_tco_karten import modell_schluessel
from telco_radar.tco_model import TCO_HORIZONT


def _katalog() -> Katalog:
    return Katalog(
        geraete=[
            Geraet(
                hersteller="Apple", modell="Apple X", generation=1, segment="flagship"
            )
        ]
    )


def _listung() -> dict:
    did = device_id("Apple", "Apple X")
    return {
        "id": f"a--{did}",
        "sku_id": f"{did}-256gb-a",
        "device_id": did,
        "anbieter": "A",
        "anbieter_typ": "handel",
        "speicher_gb": 256,
        "farbe_roh": "Schwarz",
        "farbe_normalisiert": "schwarz",
        "zustand": "neu",
        "status": "aktiv",
        "missed_checks": 0,
        "preis_ohne_vertrag": 1000.0,
        "zuzahlung": None,
        "quelle_url": "https://example.de/a",
        "abgerufen_am": "2026-09-17",
        "verfuegbarkeit": "lieferbar",
    }


def _karte(anbieter: str, gesamt: float, monat: float = 41.0, **kw) -> dict:
    return {
        "anbieter": anbieter,
        "gesamt": gesamt,
        "schnitt_monat": monat,
        "zustand": "neu",
        "vergleichbar": True,
        "belastbar": True,
        "naeherung": False,
        "delta": None,
        "delta_kurz": None,
        "band": "xs",
        "eigen": False,
        "leitzahl_monate": TCO_HORIZONT,
        "delta_zustand": None,
        "laufzeit": TCO_HORIZONT,
        "raten_laufzeit": TCO_HORIZONT,
        "frisch": True,
        "quelle_url": f"https://example.de/{anbieter}",
        "sku_id": "s",
        **kw,
    }


def test_ratenwort_ohne_buendelbetrag_bleibt_bei_raten():
    assert geraete_laufzeit.raten_text({"raten_laufzeit": 36}) == "36 Raten"


def test_monatsangabe_zusatz_nennt_die_raten():
    assert geraete_laufzeit.monatsangabe_zusatz(24, None) == " mit 24 Raten"
    assert geraete_laufzeit.monatsangabe_zusatz(None, None) == ""


MID = modell_schluessel(device_id("Apple", "Apple X"), 256)


def _zeile(karten) -> dict:
    tco = {"id": MID, "titel": MID, "karten": karten, "referenz": None}
    (zeile,) = geraete_view.katalog_modellzeilen(
        [_listung()], _katalog(), tco_modelle=[tco]
    )
    return zeile


def test_modellzeile_behaelt_den_durchschnitt():
    zeile = _zeile([_karte("o2", 1100.0, monat=45.83)])

    assert zeile["tco_monat"] == 45.83
    assert zeile["tco_monat_grund"] is None


def test_modellexport_traegt_den_durchschnitt():
    fix = _zeile([_karte("o2", 1100.0, monat=45.83)])

    text, anzahl = geraete_export.modell_tco_csv([fix])

    zeilen = list(csv.DictReader(io.StringIO(text), delimiter=";"))
    assert anzahl == 1
    assert zeilen[0]["Ø EUR/Monat"] == "45,83"
    assert geraete_laufzeit.SCHNITT_OHNE_GRUND not in zeilen[0]["Status"]


def test_eine_karte_hat_ihren_durchschnitt():
    assert geraete_laufzeit.schnitt_anzeige(_karte("o2", 1000.0, monat=41.67)) == (
        41.67
    )
    assert geraete_laufzeit.schnitt_anzeige({"schnitt_monat": None}) is None
