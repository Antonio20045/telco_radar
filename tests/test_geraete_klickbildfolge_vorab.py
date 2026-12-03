"""Bildfolge Vodafone: Produktseite vorab, Tarifauswahl mit Gerätekopf und Tarifname.

Befund 23.11.2026: Vodafone 0 von 576 Preiszeilen mit vollständigem Beleg; jede Position
trug nur den Preisstreifen, die Karte schrieb für Gerät, Tarif und Raten ``ohne``.
Jetzt nimmt der Crawler die Produktseite (Farbe, Speicher, Ratenwahl, Angebotskarte) vor
dem Klick auf „Zur Tarifauswahl“ auf (``vorab``) und nach jedem Tarifklick die
Tarifauswahl samt Gerätekopf und Angebotskarte; dieses Bild gilt nur, wenn es den
Tarifnamen der Preisantwort nennt (``zeigt_nachweis``).

Die Seiten ``vodafone_*_probe_20261123.html`` sind FIXTURES aus der echten Probe vom
23.11.2026 (Struktur, Ids und Texte der Anbieterseite, Layout nachgebaut). Karte: die
echte ``config/klickkarten/vodafone.yaml``.
"""

from __future__ import annotations

import io
from dataclasses import replace
from pathlib import Path

import pytest
import yaml
from PIL import Image

from telco_radar.collect.geraete.klickbildfolge import (
    GRUND_WERT_UNBEKANNT,
    HOECHSTE_HOEHE,
    lies_folge,
)
from telco_radar.collect.geraete.klickbildleser import Bildleser
from telco_radar.collect.geraete.klickkarte import (
    KlickkartenFehler,
    klickkarte_aus_daten,
)
from telco_radar.collect.geraete.klickkartenteile import Bildregel

WURZEL = Path(__file__).parent.parent
FIXTURES = Path(__file__).parent / "fixtures" / "klickcrawler"
PRODUKT = (FIXTURES / "vodafone_produktseite_probe_20261123.html").read_text("utf-8")
TARIF = (FIXTURES / "vodafone_tarifauswahl_probe_20261123.html").read_text("utf-8")
KARTE_DATEI = WURZEL / "config" / "klickkarten" / "vodafone.yaml"
WAHL = {"speicher": "256 GB", "laufzeit": "24", "tarif": "268"}
NACHWEISE = {"tarifname": "Mobil S"}
FENSTER = {"width": 1440, "height": 900}


def _roh() -> dict:
    return yaml.safe_load(KARTE_DATEI.read_text("utf-8"))


@pytest.fixture(scope="module")
def karte():
    return klickkarte_aus_daten(_roh(), "vodafone.yaml")


def _seite(chromium, html):
    seite = chromium.new_page(viewport=dict(FENSTER))
    seite.set_content(html)
    return seite


def _hoehe(png: bytes) -> int:
    with Image.open(io.BytesIO(png)) as bild:
        return bild.height


def test_die_karte_nimmt_produktseite_vorab_und_nennt_den_tarifnamen(karte):
    regeln = karte.bildfolge_regeln
    assert regeln["geraet_speicher"] == Bildregel(vorab=True)
    assert regeln["laufzeit"] == Bildregel(vorab=True)
    assert regeln["tarif"] == Bildregel(
        nachweis="tarifname", hoehe=regeln["tarif"].hoehe
    )
    assert regeln["tarif"].hoehe > HOECHSTE_HOEHE
    assert dict(karte.bildfolge_ohne) == {}, "kein Schritt mehr ohne Bild"


@pytest.mark.parametrize(
    "teil",
    [{"hoehe": 0}, {"hoehe": "hoch"}, {"hoehe": 99999}, {"vorab": "ja"}],
    ids=["null", "text", "zu_gross", "kein_wahrheitswert"],
)
def test_unbrauchbare_angaben_der_bildregel_sind_ein_kartenfehler(teil):
    roh = _roh()
    roh["bildfolge"]["tarif"] = {**roh["bildfolge"]["tarif"], **teil}
    with pytest.raises(KlickkartenFehler):
        klickkarte_aus_daten(roh, "vodafone.yaml")


def test_die_produktseite_gibt_vorab_die_bilder_fuer_speicher_und_raten(
    chromium, karte
):
    seite = _seite(chromium, PRODUKT)
    try:
        bilder, luecken = lies_folge(seite, karte, WAHL, 5000, vorab=True)
    finally:
        seite.close()
    assert set(bilder) == {"geraet_speicher", "laufzeit"}
    assert luecken == {}
    assert _hoehe(bilder["geraet_speicher"].png) <= HOECHSTE_HOEHE


def test_ohne_vorab_nimmt_die_produktseite_keine_dieser_bilder_auf(chromium, karte):
    seite = _seite(chromium, PRODUKT)
    try:
        bilder, luecken = lies_folge(seite, karte, WAHL, 5000)
    finally:
        seite.close()
    assert not {"geraet_speicher", "laufzeit"} & (set(bilder) | set(luecken))


def test_markiert_die_seite_eine_andere_ratenzahl_gibt_es_kein_bild_dafuer(
    chromium, karte
):
    """Gegenprobe: gewählt ist 24 Raten, gemessen wurde 36."""
    seite = _seite(chromium, PRODUKT)
    try:
        bilder, luecken = lies_folge(
            seite, karte, {**WAHL, "laufzeit": "36"}, 5000, vorab=True
        )
    finally:
        seite.close()
    assert "laufzeit" not in bilder
    assert luecken["laufzeit"] == "Seite markiert ['24'] statt 36"
    assert "geraet_speicher" in bilder


def test_die_tarifauswahl_zeigt_geraetekopf_kachel_und_angebotskarte(chromium, karte):
    seite = _seite(chromium, TARIF)
    try:
        bilder, luecken = lies_folge(seite, karte, WAHL, 5000, nachweise=NACHWEISE)
        assert seite.viewport_size == FENSTER, "die Seite ist wieder so hoch wie vorher"
    finally:
        seite.close()
    assert luecken == {}
    assert set(bilder) == {"tarif"}
    assert _hoehe(bilder["tarif"].png) > HOECHSTE_HOEHE, "vom Gerätekopf bis zur Kachel"


def test_ohne_die_hoehe_der_karte_reicht_der_ausschnitt_nicht_bis_zum_kopf(
    chromium, karte
):
    """Gegenprobe zum alten Stand: höchstens ``HOECHSTE_HOEHE`` Pixel."""
    schmal = replace(karte, bildfolge_regeln={"tarif": Bildregel(nachweis="tarifname")})
    seite = _seite(chromium, TARIF)
    try:
        bilder, luecken = lies_folge(seite, schmal, WAHL, 5000, nachweise=NACHWEISE)
    finally:
        seite.close()
    assert "tarif" not in bilder or _hoehe(bilder["tarif"].png) <= HOECHSTE_HOEHE
    assert "tarif" in bilder or luecken["tarif"]


def test_das_bild_der_tarifauswahl_gilt_nur_mit_dem_namen_aus_der_antwort(
    chromium, karte
):
    seite = _seite(chromium, TARIF)
    try:
        falsch, grund = lies_folge(
            seite, karte, WAHL, 5000, nachweise={"tarifname": "Mobil XL"}
        )
        ohne, ohne_grund = lies_folge(seite, karte, WAHL, 5000)
    finally:
        seite.close()
    assert "tarif" not in falsch
    assert grund["tarif"] == "Bild nennt Mobil XL nicht"
    assert "tarif" not in ohne
    assert ohne_grund["tarif"] == GRUND_WERT_UNBEKANNT


def test_der_leser_haelt_die_bilder_der_startseite_bis_zur_tarifauswahl(
    chromium, karte
):
    """Alle drei Schritte entstehen, obwohl die Tarifauswahl keine Knöpfe von Speicher
    und Raten hat; der Tarifname geht in den Text des Schritts."""
    seite = _seite(chromium, PRODUKT)
    try:
        leser = Bildleser(seite, karte, 5000)
        leser.nimm_vorbilder({**WAHL, "tarif": None})
        seite.set_content(TARIF)
        leser.nimm_bildfolge(WAHL, NACHWEISE)
        ohne = Bildleser(seite, karte, 5000)
        ohne.nimm_bildfolge(WAHL, NACHWEISE)
    finally:
        seite.close()
    assert set(leser.folge) == {"geraet_speicher", "tarif", "laufzeit"}
    assert leser.folge_fehlt == {}
    assert leser.tarifname == "Mobil S"
    assert set(ohne.folge) == {"tarif"}, "ohne die Vorbilder fehlen zwei Schritte"
