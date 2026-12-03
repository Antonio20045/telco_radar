"""Beleg am Verlaufspunkt: nur ein Bild, das die Zeile zeigt, und mit der Bildfolge.

Live-Abnahme 24.11.2026, Galaxy S26 256 GB, Vodafone:

1. Der Punkt Mobil L vom 21.11. (Tarif 32,70 €) zeigte als „Gegenprobe“ ein Bild
   „Mobil XL · 59,70 €“. Die Gegenprobe hatte gemeldet „Tarif Mobil L steht auf der
   Tarifauswahl nicht zur Wahl“ (Status `nicht_pruefbar`); ihr Bild ist die Seite mit
   den anderen Tarifen, nie ein Beleg der Zeile. Ohne passendes Bild steht „Kein
   passender Beleg“, nie ein fremdes Bild.
2. Der Punkt Mobil XS vom 24.11. zeigte nur den Preisstreifen „Mobil XS · 24 Raten ·
   49,20 €“. Das Manifest führt seit PR 231 die Bildfolge (Gerät und Speicher, Tarif,
   Raten, Preis); der Verlauf ließ sie aus.

Feste Tage im September 2026 (Fixture von `test_verlauf_belege`), kein Netz, keine Uhr.
"""

from __future__ import annotations

import re
from datetime import date

import pytest
from test_geraete_zeitreihe_ansicht import HEUTE, baue
from test_verlauf_belege import (
    ANBIETER,
    K13A,
    K13B,
    K14,
    MODELL,
    bezug,
    historie_aendern,
)

from telco_radar import beleg_archiv
from telco_radar import gegenprobe as gp
from telco_radar.beleg_folgen import Folgeninfo
from telco_radar.beleg_manifest import MANIFEST_NAME, baue_manifest, schreibe
from telco_radar.beleg_regeln import bogen_dateiname, tages_tag
from telco_radar.gegenprobe_ablage import url as bild_url
from telco_radar.gegenprobe_boegen import kennung_der_zeile
from telco_radar.geraete_config import lade_katalog, lade_quellen
from telco_radar.report import geraete_view, geraete_zeitreihe

BID = "buendel--vodafone--apple-iphone-17-pro-256gb-schwarz--vf:klein"
TAG = "2026-09-12"
FREMDES_BILD = "gegenprobe-2026-09-12-vodafone"
ANSICHTEN = {"geraet_speicher": "a1a1a1a1a1a1", "tarif": "b2b2b2b2b2b2"}
ANSICHTEN["laufzeit"] = "c3c3c3c3c3c3"
TEXTE = {
    "geraet_speicher": "Gerät und Speicher gewählt: iPhone 17 Pro · 256 GB",
    "tarif": "Tarif gewählt: Mobil XS",
    "laufzeit": "Laufzeit und Raten gewählt: 24 Monate",
    "preis": "Im Bild: monatlich 49,20 €",
}


def _vorlage(zr, tag: str) -> str:
    """Das Panel des Vodafone-Punkts (Tarif XS, 24 Raten) am Tag ``tag``."""
    for p in zr["paare"]:
        if (p["modell"], p["band"], p["laufzeit"]) == (MODELL, "xs", 24):
            muster = rf"<template data-anb='Vodafone' data-m='{tag}'>(.*?)</template>"
            treffer = re.search(muster, p["rechenweg_html"], re.S)
            assert treffer, (tag, p["rechenweg_html"][:300])
            return treffer.group(1)
    raise AssertionError("Paar fehlt")


def _gegenprobe(state, status, zeigt=None, ohne=None, grund=None):
    name = bogen_dateiname(
        MODELL,
        ANBIETER,
        date.fromisoformat(TAG),
        288,
        286,
        [kennung_der_zeile(BID, TAG)],
    )
    probe = gp.Ergebnis(
        datum=TAG,
        buendel_id=BID,
        anbieter="Vodafone",
        status=status,
        anlass=gp.ANLASS_FENSTER,
        bild=bild_url(FREMDES_BILD, name),
        geprueft_um=f"{TAG}T08:00:00+00:00",
        grund=grund,
        bild_zeigt=zeigt,
        bild_ohne=ohne,
    )
    gp.schreibe_tag(state / "gegenprobe" / f"{TAG}.jsonl", [probe])


def _punkt12(tmp_path, **probe) -> str:
    root, state = baue(tmp_path)
    _gegenprobe(state, **probe)
    g = geraete_view.aufbereiten(
        state, lade_quellen(root), lade_katalog(root), heute=HEUTE
    )
    return _vorlage(geraete_zeitreihe.aufbereiten(state, g["tco"]), TAG)


def test_gegenprobe_die_den_tarif_nicht_fand_zeigt_kein_bild(tmp_path):
    html = _punkt12(
        tmp_path,
        status=gp.NICHT_PRUEFBAR,
        grund="Tarif Mobil L steht auf der Tarifauswahl nicht zur Wahl",
    )
    assert FREMDES_BILD not in html and "<img" not in html
    assert "Kein passender Beleg" in html
    assert "Beleg nicht archiviert" not in html


def test_gegenprobe_deren_bild_den_tarif_nicht_zeigt_steht_mit_dem_grund_da(tmp_path):
    """Dasselbe Bild wie in der Preiszeile, mit demselben Grund: es zeigt die richtige
    Seite (die Zeile wurde gefunden), nur nicht alles; kein Beleg, aber kein
    „Kein passender Beleg“ (``geraete_belegbild.grund_ohne_beleg``)."""
    html = _punkt12(
        tmp_path,
        status=gp.BESTAETIGT,
        zeigt=["Gerät", "Raten", "Preis"],
        ohne=["Speicher", "Tarif"],
    )
    assert FREMDES_BILD in html and "<img" in html
    assert (
        "Gegenprobe vom 12.09.2026, 10:00 Uhr · nicht im Bild: Speicher, Tarif" in html
    )
    assert "Kein passender Beleg" not in html


@pytest.mark.parametrize(
    "zeigt",
    [["Gerät", "Speicher", "Tarif", "Raten", "Preis"], ["Tarif", "Preis"]],
)
def test_gegenprobe_mit_bild_der_zeile_bleibt_sichtbar(tmp_path, zeigt):
    """Gegenprobe: das Bild der geprüften Zeile (alles, was das Bündel hat, im Bild)
    steht weiter da."""
    html = _punkt12(
        tmp_path, status=gp.BESTAETIGT, zeigt=zeigt, ohne=[] if zeigt else None
    )
    assert FREMDES_BILD in html and "<img" in html
    assert "Gegenprobe vom 12.09.2026" in html
    assert "Kein passender Beleg" not in html


def test_altformat_nur_preisbereich_steht_mit_dem_grund_der_preiszeile_da(tmp_path):
    """Ein Bild nur vom Preisbereich (vor dem 22.11.2026, ohne Angabe) ist in der
    Preiszeile „kein Beleg dieser Zeile · nur Preisbereich“; der Verlauf zeigt es mit
    demselben Grund (``grund_ohne_beleg``), nicht als Beleg und nicht als „Kein
    passender Beleg“."""
    html = _punkt12(tmp_path, status=gp.BESTAETIGT, zeigt=None, ohne=None)
    assert FREMDES_BILD in html
    assert "· nur Preisbereich (Aufnahme vor dem 22.11.2026)" in html
    assert "Kein passender Beleg" not in html


def _panel_mit_folge(tmp_path, mit_ansichten: bool = True) -> str:
    root, state = baue(tmp_path)
    historie_aendern(state, bezug)
    tag = date(2026, 9, 14)
    streifen = bogen_dateiname(MODELL, ANBIETER, tag, 288, 286, [K14[:12]])
    namen = [streifen]
    if mit_ansichten:
        namen.append(
            bogen_dateiname(
                MODELL,
                ANBIETER,
                tag,
                800,
                899,
                [v[:6] for v in ANSICHTEN.values()],
                schritt="ansicht",
            )
        )
    folgen = {K14: Folgeninfo(TEXTE, {}, ANSICHTEN if mit_ansichten else {})}
    manifest = baue_manifest({tages_tag(tag): namen}, date(2026, 9, 16), folgen)
    schreibe(state / MANIFEST_NAME, manifest)
    alt = baue_manifest(
        {
            tages_tag(date(2026, 9, 13)): [
                bogen_dateiname(
                    MODELL,
                    ANBIETER,
                    date(2026, 9, 13),
                    288,
                    286,
                    [K13A[:12], K13B[:12]],
                )
            ]
        },
        date(2026, 9, 16),
        fenster=False,
    )
    assert beleg_archiv.schreibe_tag(
        state / beleg_archiv.ARCHIV_NAME, "2026-09-13", alt["belege"]
    )
    g = geraete_view.aufbereiten(
        state, lade_quellen(root), lade_katalog(root), heute=HEUTE
    )
    html = _vorlage(geraete_zeitreihe.aufbereiten(state, g["tco"]), "2026-09-14")
    assert "Davor, 13.09.2026" in html, "Voraussetzung: Preisänderung gegen den Vortag"
    return html.split("Davor, 13.09.2026")[0]


def test_der_punkt_zeigt_die_bildfolge_mit_geraet_tarif_raten_und_preis(tmp_path):
    html = _panel_mit_folge(tmp_path)
    for text in TEXTE.values():
        assert text in html, text
    assert html.count("<img") == 4, "vier Schritte, vier Bilder, kein doppelter Preis"
    assert html.index(TEXTE["geraet_speicher"]) < html.index(TEXTE["tarif"])
    assert html.index(TEXTE["tarif"]) < html.index(TEXTE["laufzeit"])
    assert html.index(TEXTE["laufzeit"]) < html.index(TEXTE["preis"])
    assert "bogen-ansicht" in html
    assert "Schritt 1 von 4" in html


def test_gegenprobe_ohne_ansichten_im_manifest_bleibt_der_preisstreifen(tmp_path):
    """Gegenprobe: fehlen die Ansichten im Release, steht nur der Preisstreifen und die
    Folge nennt ihre Lücken mit Grund, nie ein erfundenes Bild."""
    html = _panel_mit_folge(tmp_path, mit_ansichten=False)
    assert html.count("<img") == 1
    assert "bogen-ansicht" not in html
    assert TEXTE["geraet_speicher"] not in html
