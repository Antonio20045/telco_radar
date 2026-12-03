"""Young ohne eigene Stufe steht unter der Stufe seines Grundtarifs (24.11.).

„MagentaMobil L Young“ bekommt die Stufe von „MagentaMobil L“, damit Antonio es samt
Beleg unter der Stufenwahl findet. Hat der Young-Tarif selbst eine Stufe (Volumen
belegt), gilt sie; ohne Volumen und ohne Grundtarif bleibt die Zeile ohne Stufe.
"""

from __future__ import annotations

import pytest

from telco_radar.band_regel import (
    Tarifbaender,
    band_der_karte,
    band_fuer,
    grundtarif_id,
)

BAENDER = {
    "telekom:magentamobil-s": "m",
    "telekom:magentamobil-l": "xl",
    "o2:o2-mobile-l": "l",
    "vodafone:gigamobil-young-xs": "xs",
}


@pytest.mark.parametrize(
    "tarif_id,grund",
    [
        ("telekom:magentamobil-l-young", "telekom:magentamobil-l"),
        ("telekom:magentamobil-xl-young", "telekom:magentamobil-xl"),
        ("o2:o2-mobile-l-junge-leute", "o2:o2-mobile-l"),
        ("vodafone:gigamobil-young-l", "vodafone:gigamobil-l"),
        ("telekom:magentamobil-l", None),
        ("", None),
    ],
)
def test_grundtarif_aus_der_tarif_id(tarif_id, grund):
    assert grundtarif_id(tarif_id) == grund


def test_young_erbt_die_stufe_des_grundtarifs():
    assert band_fuer(BAENDER, "telekom:magentamobil-l-young") == "xl"
    assert band_fuer(BAENDER, "telekom:magentamobil-s-young") == "m"
    assert band_fuer(BAENDER, "o2:o2-mobile-l-junge-leute") == "l"
    assert band_der_karte(BAENDER, {"tarif_id": "telekom:magentamobil-l-young"}) == "xl"


def test_gegenprobe_eigene_stufe_nach_volumen_geht_vor():
    baender = {**BAENDER, "telekom:magentamobil-l-young": "l"}
    assert band_fuer(baender, "telekom:magentamobil-l-young") == "l"
    assert band_fuer(BAENDER, "vodafone:gigamobil-young-xs") == "xs"


def test_gegenprobe_ohne_volumen_und_ohne_grundtarif_keine_stufe():
    assert band_fuer(BAENDER, "telekom:magentamobil-m-young") is None
    assert band_fuer(BAENDER, "vodafone:gigamobil-young-l") is None


def test_gegenprobe_ein_standardtarif_erbt_nie():
    assert band_fuer(BAENDER, "telekom:magentamobil-m") is None
    assert band_fuer(BAENDER, "telekom:magentamobil-xl") is None


def test_ohne_stufe_der_zeile_gilt_auch_fuer_young():
    baender = Tarifbaender(BAENDER, ["buendel-x"])
    assert band_fuer(baender, "telekom:magentamobil-l-young", "buendel-x") is None
