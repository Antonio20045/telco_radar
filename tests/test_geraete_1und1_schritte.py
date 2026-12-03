"""1&1: die Schritte neben dem Link folgen der Geräteseite (Stand Shop 20.11.2026).

Die Geräteseite wählt Farbe, Speicher und Zahlung (Reiter „36 Monate“, „24 Monate“);
den Tarif wählt erst die Tarifauswahl nach „Weiter zur Tarifauswahl“. Der Link der Zeile
öffnet die Geräteseite (``test_klick_1und1_produktlink``), die Schritte nennen darum den
Tarif zuletzt. Ein älterer Link mit ``tariffFirst=true`` behält seine Reihenfolge.
"""

from __future__ import annotations

from telco_radar.report.geraete_zeilen_angebot import HINWEIS_NICHTS, auswahl

GERAETESEITE = "https://mobile.1und1.de/iphone-17-pro"


def _karte(url: str) -> dict:
    return {
        "anbieter": "1&1",
        "quelle_url": url,
        "tarif": "1&1 All-Net-Flat L",
        "raten_laufzeit": 24,
        "buendel_id": "buendel--1-1--apple-iphone-17-pro-256gb-schwarz--x--24m",
    }


def test_geraeteseite_nennt_den_tarif_nach_der_tarifauswahl():
    hinweis, schritte = auswahl(_karte(GERAETESEITE), 256)

    assert hinweis == HINWEIS_NICHTS
    assert schritte == [
        "Farbe Schwarz wählen",
        "Speicher 256 GB wählen",
        "Zahlung „24 Monate“ wählen",
        "„Weiter zur Tarifauswahl“",
        "Tarif 1&1 All-Net-Flat L wählen",
    ]


def test_aelterer_link_mit_tariffFirst_behaelt_die_reihenfolge():
    _, schritte = auswahl(_karte(GERAETESEITE + "?tariffFirst=true"), 256)

    assert schritte == [
        "Tarif 1&1 All-Net-Flat L wählen",
        "Farbe Schwarz wählen",
        "Speicher 256 GB wählen",
        "24 Monatsraten wählen",
    ]
