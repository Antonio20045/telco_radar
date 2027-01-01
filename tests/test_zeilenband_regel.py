"""Die Regeln hinter der Stufe je Bündelzeile: Herkunft, Verlauf, Lesart.

Die Zusammenschau gegen echte Exportdaten steht in
``test_einsundeins_unlimited_rechenart``; hier die einzelnen Regeln.
"""

from __future__ import annotations


import pytest

from telco_radar.analyze.geraete_pruefstatus import (
    HERLEITUNG_SCHLUSSZAHLUNG,
    HERLEITUNG_TARIFRASTER,
    ist_gemessen,
)
from telco_radar.band_regel import Tarifbaender, band_fuer, unbegrenzt_ohne_beleg


@pytest.mark.parametrize(
    ("herleitung", "quelle_art", "gemessen"),
    [
        ("", "", True),
        ("", "klick", True),
        (HERLEITUNG_TARIFRASTER, "", False),
        (HERLEITUNG_TARIFRASTER, "klick", False),
        (HERLEITUNG_SCHLUSSZAHLUNG, "klick", True),
        (HERLEITUNG_SCHLUSSZAHLUNG, "", False),
        ("tarifsumme_minus_geraeterate", "", True),
    ],
)
def test_gemessen_ist_was_nicht_aus_dem_raster_stammt(herleitung, quelle_art, gemessen):
    assert ist_gemessen(herleitung, quelle_art) is gemessen


@pytest.mark.parametrize(
    ("gb", "belegt", "ohne"),
    [
        (float("inf"), False, True),
        (float("inf"), True, False),
        (150.0, False, False),
        (None, False, False),
    ],
)
def test_nur_unbegrenzt_braucht_einen_beleg(gb, belegt, ohne):
    assert unbegrenzt_ohne_beleg(gb, belegt) is ohne


def test_die_zeile_auf_der_liste_hat_keine_stufe_ihr_tarif_behaelt_sie():
    baender = Tarifbaender({"t": "xl"}, ohne_stufe={"b1"})
    assert band_fuer(baender, "t", "b1") is None
    assert band_fuer(baender, "t", "b2") == "xl"
    assert band_fuer(baender, "t", None) == "xl"
    assert band_fuer(baender, None, "b2") is None
    assert band_fuer({"t": "xl"}, "t", "b1") == "xl"
