"""Belege am Preisverlauf (23.11.2026): jeder Eintrag öffnet seinen damaligen Beleg.

Antonio: der Beleg hängt dauerhaft an der Messung; bei mehreren Läufen am Tag bleiben
alle, bei einer Preisänderung vorher und nachher; Altbestand heißt „Beleg nicht
archiviert“; ein heutiges Bild erscheint nie als früherer Beleg; ein Ausfall ist eine
benannte Lücke mit dem Tag der letzten erfolgreichen Beobachtung. Feste Daten, nie das
heutige Datum; gegen den alten Stand rot (kein Beleg im Panel, keine Lücke am Tag).
"""

from __future__ import annotations

import json
import re
from datetime import date

import pytest
from test_geraete_zeitreihe_ansicht import HEUTE, baue, nur_historie

from telco_radar import beleg_archiv
from telco_radar.beleg_manifest import MANIFEST_NAME, baue_manifest, schreibe
from telco_radar.beleg_regeln import bogen_dateiname, tages_tag
from telco_radar.geraete_config import lade_katalog, lade_quellen
from telco_radar.report import geraete_view, geraete_zeitreihe
from telco_radar.report import geraete_zeitreihe_geometrie as geo

MODELL = "apple-iphone-17-pro-256"
ANBIETER = "vodafone"
K12, K13A, K13B, K14 = ("a" * 64, "b" * 64, "c" * 64, "d" * 64)
HEUTIGES_BILD = "e" * 64


def bogen(tag: str, *kennungen: str) -> str:
    return bogen_dateiname(
        MODELL, ANBIETER, date.fromisoformat(tag), 288, 286, [k[:12] for k in kennungen]
    )


def historie_aendern(state, aenderung) -> None:
    """Gibt den Vodafone-Zeilen der drei Messtage ihren Belegbezug (``aenderung``)."""
    pfad = state / "geraete_tco_historie.jsonl"
    zeilen = [json.loads(z) for z in pfad.read_text("utf-8").splitlines()]
    for zeile in zeilen:
        if "vodafone" in zeile["id"] and "--vf:klein" in zeile["id"]:
            aenderung(zeile)
    pfad.write_text("\n".join(json.dumps(z) for z in zeilen) + "\n", encoding="utf-8")


def bezug(zeile: dict) -> None:
    tag = zeile["datum"]
    if tag == "2026-09-13":
        zeile.update(
            beleg_id=K13B,
            quelle_art="klick",
            abgerufen_um="2026-09-13T15:30:00Z",
            lauf_id="22-1",
            tages_belege=[
                {
                    "beleg_id": K13A,
                    "quelle_art": "klick",
                    "abgerufen_um": "2026-09-13T08:00:00Z",
                    "lauf_id": "21-1",
                    "geraet_monatsrate": 25.0,
                    "tarif_monatlich": 20.0,
                }
            ],
        )
    elif tag == "2026-09-14":
        zeile.update(
            beleg_id=K14,
            quelle_art="klick",
            abgerufen_um="2026-09-14T08:00:00Z",
            lauf_id="23-1",
        )


@pytest.fixture(scope="module")
def panel(tmp_path_factory):
    root, state = baue(tmp_path_factory.mktemp("belege"))
    historie_aendern(state, bezug)
    gh = {
        tages_tag(date(2026, 9, 14)): [bogen("2026-09-14", K14)],
        tages_tag(date(2026, 9, 16)): [bogen("2026-09-16", K14)],
    }
    schreibe(state / MANIFEST_NAME, baue_manifest(gh, date(2026, 9, 16)))
    archiv = baue_manifest(
        {tages_tag(date(2026, 9, 13)): [bogen("2026-09-13", K13A, K13B)]},
        date(2026, 9, 16),
        fenster=False,
    )
    assert beleg_archiv.schreibe_tag(
        state / beleg_archiv.ARCHIV_NAME, "2026-09-13", archiv["belege"]
    )
    g = geraete_view.aufbereiten(
        state, lade_quellen(root), lade_katalog(root), heute=HEUTE
    )
    zr = geraete_zeitreihe.aufbereiten(state, nur_historie(g["tco"]))
    return zr, state


def _vorlage(zr, tag: str, anbieter: str = "Vodafone") -> str:
    for p in zr["paare"]:
        if (p["modell"], p["band"], p["laufzeit"]) == (MODELL, "xs", 24):
            muster = rf"<template data-anb='{anbieter}' data-m='{tag}'>(.*?)</template>"
            treffer = re.search(muster, p["rechenweg_html"], re.S)
            assert treffer, (tag, p["rechenweg_html"][:300])
            return treffer.group(1)
    raise AssertionError("Paar fehlt")


def test_der_punkt_oeffnet_den_damaligen_screenshot(panel):
    html = _vorlage(panel[0], "2026-09-14")
    assert "Screenshot vom 14.09.2026, 10:00 Uhr" in html, html
    assert "releases/download/belege-2026-09-14/" in html
    assert K14[:12] in html and "gr-ausschnitt" in html


def test_ein_heutiges_bild_erscheint_nie_als_frueherer_beleg(panel):
    """Dieselbe Kennung liegt auch im Bild vom 16.9. (heute): das Panel des 14.9.
    verlinkt den Anhang SEINES Tages, nie den von heute."""
    html = _vorlage(panel[0], "2026-09-14")
    assert "belege-2026-09-16" not in html
    assert "2026-09-16" not in html


def test_bei_preisaenderung_stehen_vorheriger_und_neuer_beleg(panel):
    html = _vorlage(panel[0], "2026-09-14")
    assert "Davor, 13.09.2026" in html
    assert "belege-2026-09-13/" in html, "Beleg des Tages davor (aus dem Archiv)"
    assert html.index("Screenshots") < html.index("Davor")


def test_mehrere_laeufe_am_selben_tag_bleiben_alle_erhalten(panel):
    html = _vorlage(panel[0], "2026-09-13")
    assert "Screenshot vom 13.09.2026, 17:30 Uhr" in html
    assert "Screenshot vom 13.09.2026, 10:00 Uhr" in html
    assert "früherer Lauf des Tages" in html and "Rate 25,00 €" in html
    assert html.count("belege-2026-09-13/") >= 2 or html.count("<img") >= 2


def test_altbestand_ohne_bezug_heisst_beleg_nicht_archiviert(panel):
    html = _vorlage(panel[0], "2026-09-12")
    assert "Beleg nicht archiviert" in html
    assert "<img" not in html, "nie mit einem heutigen Bild aufgefüllt"


def test_bezug_ohne_bild_im_archiv_ist_eine_benannte_luecke(tmp_path):
    root, state = baue(tmp_path)
    historie_aendern(state, bezug)
    schreibe(state / MANIFEST_NAME, baue_manifest({}, date(2026, 9, 16)))
    g = geraete_view.aufbereiten(
        state, lade_quellen(root), lade_katalog(root), heute=HEUTE
    )
    zr = geraete_zeitreihe.aufbereiten(state, nur_historie(g["tco"]))
    html = _vorlage(zr, "2026-09-14")
    assert "Screenshot nicht im Archiv" in html and "<img" not in html


def test_ein_kaputtes_archiv_ist_ein_ausfall_der_seite_nie_ein_leerer_tag(tmp_path):
    root, state = baue(tmp_path)
    historie_aendern(state, bezug)
    ordner = state / beleg_archiv.ARCHIV_NAME
    ordner.mkdir(parents=True)
    (ordner / "2026-09-13.json").write_text("{kaputt", encoding="utf-8")
    g = geraete_view.aufbereiten(
        state, lade_quellen(root), lade_katalog(root), heute=HEUTE
    )
    zr = geraete_zeitreihe.aufbereiten(state, nur_historie(g["tco"]))
    assert any("2026-09-13.json" in a.grund for a in zr["ausfaelle"])
    assert any(
        a.teil == "Belege im Preisverlauf" and "2026-09-13.json" in a.grund
        for a in g["ausfaelle"]
    )


def test_ein_tag_ohne_messung_ist_eine_luecke_mit_dem_letzten_beobachtungstag():
    serien = {
        "Vodafone": [("2026-09-12", 900.0), ("2026-09-14", 950.0)],
        "o2": [("2026-09-12", 880.0), ("2026-09-13", 880.0), ("2026-09-14", 880.0)],
    }
    satz = geo._luecken_satz(serien)
    assert "Vodafone 12.9.–14.9. ohne gespeicherten Preis" in satz
    assert "letzter Punkt davor am 12.9." in satz
    assert "o2" not in satz


def test_ein_ausfall_am_ende_nennt_den_letzten_erfolgreichen_tag():
    serien = {
        "Vodafone": [("2026-09-12", 900.0), ("2026-09-13", 950.0)],
        "o2": [("2026-09-12", 880.0), ("2026-09-13", 880.0), ("2026-09-14", 880.0)],
    }
    satz = geo._luecken_satz(serien)
    assert "Vodafone seit 14.9. nicht gemessen" in satz
    assert "zuletzt erfolgreich beobachtet am 13.9." in satz


def test_ohne_ausfall_keine_luecke_gegenprobe():
    tage = ["2026-09-12", "2026-09-13", "2026-09-14"]
    serien = {a: [(t, 900.0) for t in tage] for a in ("Vodafone", "o2")}
    assert geo._luecken_satz(serien) == ""
    allein = {"Vodafone": [("2026-09-12", 900.0), ("2026-09-14", 910.0)]}
    assert geo._luecken_satz(allein) == "", "ein einzelner Anbieter hat keinen Messtag"


def test_die_stufe_ueber_einen_ausfalltag_ist_gepunktet_nicht_gehalten():
    punkte = [(0.0, 10.0, 900.0), (100.0, 12.0, 910.0)]
    tage = ["2026-09-12", "2026-09-14"]
    ohne = geo._linien_laeufe(punkte, tage)
    assert [luecke for _, luecke in ohne] == [False]
    mit = geo._linien_laeufe(
        punkte, tage, messtage=["2026-09-12", "2026-09-13", "2026-09-14"]
    )
    assert [luecke for _, luecke in mit] == [True]


KLEIN, MITTEL = "1" * 64, "2" * 64


@pytest.fixture(scope="module")
def zwei_buendel(tmp_path_factory):
    """Zwei Bündel desselben Geräts, Anbieters und Tags (congstar, 12.9., zwei Tarife in
    zwei Bändern), verschiedene Kennungen, beide Streifen im selben Bogen."""
    root, state = baue(tmp_path_factory.mktemp("zweibuendel"))
    kennung = {"cs:klein": KLEIN, "cs:mittel": MITTEL}

    def zuordnen(zeile: dict) -> None:
        for tarif, k in kennung.items():
            if zeile["id"].endswith(f"--{tarif}") and zeile["datum"] == "2026-09-12":
                zeile.update(beleg_id=k, quelle_art="klick", lauf_id="1-1")

    pfad = state / "geraete_tco_historie.jsonl"
    zeilen = [json.loads(z) for z in pfad.read_text("utf-8").splitlines()]
    for zeile in zeilen:
        zuordnen(zeile)
    pfad.write_text("\n".join(json.dumps(z) for z in zeilen) + "\n", encoding="utf-8")
    name = bogen_dateiname(
        MODELL, "congstar", date(2026, 9, 12), 288, 286, [KLEIN[:12], MITTEL[:12]]
    )
    gh = {tages_tag(date(2026, 9, 12)): [name]}
    schreibe(state / MANIFEST_NAME, baue_manifest(gh, date(2026, 9, 16)))
    g = geraete_view.aufbereiten(
        state, lade_quellen(root), lade_katalog(root), heute=HEUTE
    )
    return geraete_zeitreihe.aufbereiten(state, nur_historie(g["tco"]))


def _panels(zr, tag: str) -> dict[str, str]:
    """Je Band das Panel von congstar am ``tag`` (Laufzeit 24)."""
    out = {}
    for p in zr["paare"]:
        if p["modell"] == MODELL and p["laufzeit"] == 24:
            treffer = re.search(
                rf"<template data-anb='congstar' data-m='{tag}'>(.*?)</template>",
                p["rechenweg_html"],
                re.S,
            )
            if treffer:
                out[p["band"]] = treffer.group(1)
    return out


def test_jedes_panel_zeigt_nur_das_bild_seines_buendels(zwei_buendel):
    """Zwei Bündel, zwei Kennungen im selben Bogen: der Streifen ist der der eigenen
    ``beleg_id`` (y 0 für die erste Kennung, y 286 für die zweite), nie der des anderen.
    Gegenprobe: ohne Kennungsschlüssel (nur Gerät, Anbieter, Tag) sähen beide Panels
    dasselbe Bild."""
    panels = _panels(zwei_buendel, "2026-09-12")
    assert len(panels) == 2, sorted(panels)
    streifen = {band: re.findall(r"--y:(\d+)", html) for band, html in panels.items()}
    assert sorted(map(tuple, streifen.values())) == [("0",), ("286",)], streifen
    for html in panels.values():
        assert html.count("<img") == 1
        assert "Beleg nicht archiviert" not in html


def test_die_gegenprobe_des_tages_ist_am_verlaufspunkt_oeffenbar(tmp_path):
    """Gegenprobe-Bilder werden nicht mehr gelöscht (23.11.2026): ihr Bild steht über
    Bündel und Tag in der Tagesdatei der Gegenprobe. Der Punkt des 12.9. zeigt seine
    Gegenprobe; die des 13.9. erscheint nicht an einem anderen Tag. Das Bild trägt, was
    es zeigt (seit 22.11.2026): ein Bild nur vom Preisbereich ist in Preiszeile und
    Verlauf kein Beleg (``zeigt_die_zeile``)."""
    from telco_radar import gegenprobe as gp
    from telco_radar.gegenprobe_ablage import url as bild_url
    from telco_radar.gegenprobe_boegen import kennung_der_zeile

    root, state = baue(tmp_path)
    bid = "buendel--vodafone--apple-iphone-17-pro-256gb-schwarz--vf:klein"
    for tag in ("2026-09-12", "2026-09-13"):
        name = bogen_dateiname(
            MODELL,
            ANBIETER,
            date.fromisoformat(tag),
            288,
            286,
            [kennung_der_zeile(bid, tag)],
        )
        probe = gp.Ergebnis(
            datum=tag,
            buendel_id=bid,
            anbieter="Vodafone",
            status=gp.BESTAETIGT,
            anlass=gp.ANLASS_FENSTER,
            bild=bild_url(f"gegenprobe-{tag}-vodafone", name),
            geprueft_um=f"{tag}T08:00:00+00:00",
            bild_zeigt=["Gerät", "Speicher", "Tarif", "Raten", "Preis"],
            bild_ohne=[],
        )
        gp.schreibe_tag(state / "gegenprobe" / f"{tag}.jsonl", [probe])
    g = geraete_view.aufbereiten(
        state, lade_quellen(root), lade_katalog(root), heute=HEUTE
    )
    zr = geraete_zeitreihe.aufbereiten(state, nur_historie(g["tco"]))
    zwoelf = _vorlage(zr, "2026-09-12")
    assert "Gegenprobe vom 12.09.2026, 10:00 Uhr" in zwoelf
    assert "gegenprobe-2026-09-12-vodafone" in zwoelf
    assert "gegenprobe-2026-09-13" not in zwoelf
    assert "Beleg nicht archiviert" not in zwoelf
    assert "gegenprobe-2026-09-14" not in _vorlage(zr, "2026-09-14")


def test_ausfall_eines_alleinstehenden_anbieters_ist_eine_sichtbare_luecke(tmp_path):
    """Am 14.9. lief der Gerätelauf (Vodafone, o2 gemessen), congstar fiel aus. In der
    Grafik iPhone 17 Pro, Band M, steht nur congstar (12., 13., 15.9.): die Lücke
    13.9.–15.9. steht mit dem letzten erfolgreich beobachteten Tag da, obwohl dort kein
    anderer Anbieter ist (Messtage kommen aus dem ganzen Lauf, nicht aus der Grafik)."""
    root, state = baue(tmp_path)
    pfad = state / "geraete_tco_historie.jsonl"
    zeilen = [json.loads(z) for z in pfad.read_text("utf-8").splitlines()]
    mittel = next(z for z in zeilen if z["id"].endswith("cs:mittel"))
    zeilen = [
        z
        for z in zeilen
        if not (
            z["id"].startswith("buendel--congstar--") and z["datum"] == "2026-09-14"
        )
    ]
    zeilen.append({**mittel, "datum": "2026-09-15", "abgerufen_am": "2026-09-15"})
    pfad.write_text("\n".join(json.dumps(z) for z in zeilen) + "\n", encoding="utf-8")
    g = geraete_view.aufbereiten(
        state, lade_quellen(root), lade_katalog(root), heute=HEUTE
    )
    zr = geraete_zeitreihe.aufbereiten(state, nur_historie(g["tco"]))
    (paar,) = [
        p
        for p in zr["paare"]
        if (p["modell"], p["band"], p["laufzeit"]) == (MODELL, "m", 24)
    ]
    assert paar["anbieter"] == ["congstar"] and paar["punkte"] == 3
    saetze = re.findall(
        r"Gepunktet: kein Preis im Verlauf[^<]*", json.dumps(paar, ensure_ascii=False)
    )
    assert any(
        "congstar 13.9.–15.9." in s and "davor am 13.9." in s for s in saetze
    )
    assert "gr-zr-linie--luecke" in paar["svg_breit"]
