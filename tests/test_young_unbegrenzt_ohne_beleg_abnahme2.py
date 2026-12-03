"""Prüfer #245 c): Young erbt die Stufe des Grundtarifs, aber nicht dessen Sperre
„unbegrenzt nur mit Beleg“ (geraete_zeilenband.zeilen_baender, band_regel).

Ist der Verlauf nicht gelesen (schwankend=None), trägt laut zeilen_baender „keine
Zeile eines unbegrenzten Tarifs eine Stufe“. Die Standardzeile von MagentaMobil L
(unbegrenzt) bleibt ohne Stufe, die Young-Zeile desselben Geräts erbt trotzdem XL,
weil zeilen_baender sie überspringt (ihre eigene Tarif-ID hat keine Stufe)."""

from __future__ import annotations

from telco_radar.analyze.geraete_pruefstatus import buendel_aus_satz
from telco_radar.band_regel import band_fuer
from telco_radar.report import geraete_tco_band
from telco_radar.report.geraete_zeilenband import zeilen_baender

INF = float("inf")
SKU = "apple-iphone-17-256gb-schwarz"
LEITER = {
    f"vodafone:mobil-{k.lower()}": {
        "anbieter": "Vodafone",
        "name": f"Vodafone Mobil {k} mit Smartphone",
        "datenvolumen_gb": gb,
        "grundgebuehr": preis,
    }
    for k, gb, preis in (
        ("XS", 15.0, 29.95),
        ("S", 30.0, 39.95),
        ("M", 60.0, 49.95),
        ("L", 120.0, 59.95),
        ("XL", INF, 79.95),
    )
}
TARIFE = {
    **LEITER,
    "telekom:magentamobil-l": {"anbieter": "Telekom", "datenvolumen_gb": INF},
}


def _satz(tarif_id: str, name: str, kundengruppe=None) -> dict:
    s = {
        "id": f"buendel--telekom--{SKU}--{tarif_id.split(':')[1]}--24m",
        "sku_id": SKU,
        "anbieter": "Telekom",
        "tarif_name": name,
        "tarif_id": tarif_id,
        "tarif_id_guete": "hoch",
        "tarif_monatlich": 29.95,
        "geraet_zuzahlung": 1.0,
        "geraet_monatsrate": 15.5,
        "laufzeit_monate": 24,
        "anschlusspreis": 39.95,
        "quelle_url": "https://www.telekom.de/shop/geraet/apple/apple-iphone-17",
        "abgerufen_am": "2026-11-24",
        "zustand": "neu",
        "herleitung": "",
        "rabatte": [],
        "aktionen": [],
        "quelle_art": "klick",
    }
    if kundengruppe:
        s["kundengruppe"] = kundengruppe
    return s


def test_vorbedingung_grundtarif_unbegrenzt_in_xl():
    assert TARIFE["telekom:magentamobil-l"]["datenvolumen_gb"] == INF
    assert geraete_tco_band.tarif_baender(TARIFE)["telekom:magentamobil-l"] == "xl"


def _stufen(schwankend):
    standard = buendel_aus_satz(_satz("telekom:magentamobil-l", "MagentaMobil L"))
    young = buendel_aus_satz(
        _satz("telekom:magentamobil-l-young", "MagentaMobil L Young", "young")
    )
    leiter = geraete_tco_band.tarifleiter(TARIFE)
    baender = zeilen_baender(TARIFE, [standard, young], schwankend, leiter)
    return (
        band_fuer(baender, standard.tarif_id, standard.id),
        band_fuer(baender, young.tarif_id, young.id),
    )


def test_ohne_gelesenen_verlauf_traegt_auch_young_keine_stufe():
    standard, young = _stufen(None)
    assert standard is None, standard
    assert young is None, f"Young erbt {young!r}, obwohl der Grundtarif gesperrt ist"


def test_springende_young_zeile_eines_unbegrenzten_tarifs_traegt_keine_stufe():
    standard_id = _satz("telekom:magentamobil-l", "")["id"]
    young_id = _satz("telekom:magentamobil-l-young", "")["id"]
    standard, young = _stufen([standard_id, young_id])
    assert standard is None, standard
    assert young is None, f"Young erbt {young!r} trotz springender Messung"


def test_gegenprobe_mit_gelesenem_verlauf_und_beleg_tragen_beide_xl():
    standard, young = _stufen([])
    assert (standard, young) == ("xl", "xl")


STUFEN = {"xl": {"label": "XL", "bereich": "unbegrenzt"}}
YOUNG = {
    "anbieter": "Telekom",
    "tarif": "MagentaMobil L Young",
    "band": "xl",
    "nur_kundengruppe": True,
}


def test_geerbte_stufe_heisst_stufe_wie_der_grundtarif():
    from telco_radar.report.geraete_zeilen_angebot import felder

    f = felder(YOUNG, None, STUFEN, 256)
    assert (f["stufe"], f["stufe_satz"]) == ("XL", "Stufe wie MagentaMobil L")


def test_gegenprobe_eigenes_volumen_und_standardtarif_nennen_keinen_grundtarif():
    from telco_radar.report.geraete_zeilen_angebot import felder

    assert "Stufe wie" not in felder(YOUNG, 90.0, STUFEN, 256)["stufe_satz"]
    standard = {**YOUNG, "tarif": "MagentaMobil L", "nur_kundengruppe": False}
    assert felder(standard, None, STUFEN, 256)["stufe_satz"] == ""
    ohne_stufe = {**YOUNG, "band": None}
    assert felder(ohne_stufe, None, STUFEN, 256)["stufe_satz"] == ""
