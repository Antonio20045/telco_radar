"""Bildfolge 1&1: Produktseite vorab, Tarifkachel mit dem Namen ihrer Tarifwelt.

Befund 23.11.2026: 1&1 hatte 0 von 980 Preiszeilen mit vollständigem Beleg; die Karte
schrieb für Speicher, Tarif und Laufzeit `ohne`, jede Position trug nur den
Kachelstreifen. Jetzt nimmt der Crawler die Produktseite (Überschrift, Speicherwahl;
Kasten der Zahlweise mit Reiter und Zahlungsmodell) vor dem Klick auf „Weiter zur
Tarifauswahl“ auf (`vorab`) und je Kachel der Tarifauswahl den Namen der Tarifwelt samt
der Kachel selbst (`kachel: tariffbox`); die Kachel trägt keine Markierung und wird nie
geklickt. Fix und Flex (`1und1-flex`, `zweitkarte`) tragen dieselbe Bildfolge.

Die Seiten `einsundeins_*_20261120.html` sind FIXTURES aus der echten Probe vom
20.11.2026 (Herkunft in `_herkunft.json`); die Karten sind die echten Dateien unter
`config/klickkarten`.
"""

from __future__ import annotations

import io
from dataclasses import replace
from pathlib import Path

import pytest
import yaml
from PIL import Image

from telco_radar.collect.geraete.klickbildfolge import HOECHSTE_HOEHE, lies_folge
from telco_radar.collect.geraete.klickbildkachel import GRUND_KEINE_KACHEL
from telco_radar.collect.geraete.klickbildleser import Bildleser
from telco_radar.collect.geraete.klickkarte import (
    KlickkartenFehler,
    klickkarte_aus_daten,
)
from telco_radar.collect.geraete.klickkartenteile import Bildregel

WURZEL = Path(__file__).parent.parent
FIXTURES = Path(__file__).parent / "fixtures" / "klickcrawler"
PRODUKT = (FIXTURES / "einsundeins_produktseite_20261120.html").read_text("utf-8")
TARIF = (FIXTURES / "einsundeins_tarifauswahl_20261120.html").read_text("utf-8")
KARTEN = ("1und1", "1und1-flex")
WAHL = {"speicher": "256", "laufzeit": "36", "tarif": None}
NACHWEISE = {"tarifname": "1&1 All-Net-Flat S"}
FENSTER = {"width": 1440, "height": 900}
KACHELN = 7


def _roh(name: str) -> dict:
    return yaml.safe_load(
        (WURZEL / "config" / "klickkarten" / f"{name}.yaml").read_text()
    )


@pytest.fixture(scope="module", params=KARTEN)
def karte(request):
    return klickkarte_aus_daten(_roh(request.param), f"{request.param}.yaml")


def _seite(chromium, html):
    seite = chromium.new_page(viewport=dict(FENSTER))
    seite.set_content(html)
    return seite


def _hoehe(png: bytes) -> int:
    with Image.open(io.BytesIO(png)) as bild:
        return bild.height


def test_fix_und_flex_nehmen_die_produktseite_vorab_und_die_kachel_selbst(karte):
    regeln = karte.bildfolge_regeln
    assert regeln["geraet_speicher"].vorab and regeln["laufzeit"].vorab
    assert regeln["tarif"].kachel == "tariffbox" and not regeln["tarif"].vorab
    assert regeln["tarif"].text_aus == "tarifname"
    assert dict(karte.bildfolge_ohne) == {}, "kein Schritt mehr ohne Bild"


@pytest.mark.parametrize("klasse", ["ein Satz", "a>b", "tariff box"])
def test_eine_unbrauchbare_kachelklasse_ist_ein_kartenfehler(klasse):
    roh = _roh("1und1")
    roh["bildfolge"]["tarif"]["kachel"] = klasse
    with pytest.raises(KlickkartenFehler):
        klickkarte_aus_daten(roh, "1und1.yaml")


def test_die_produktseite_gibt_vorab_ueberschrift_speicher_und_zahlweise(
    chromium, karte
):
    seite = _seite(chromium, PRODUKT)
    try:
        bilder, luecken = lies_folge(seite, karte, WAHL, 5000, vorab=True)
    finally:
        seite.close()
    assert luecken == {}
    assert set(bilder) == {"geraet_speicher", "laufzeit"}
    assert _hoehe(bilder["geraet_speicher"].png) > _hoehe(bilder["laufzeit"].png)


def test_markiert_die_seite_einen_anderen_speicher_gibt_es_kein_bild(chromium, karte):
    """Gegenprobe: gewählt ist 256 GB, gemessen wurde 512."""
    seite = _seite(chromium, PRODUKT)
    try:
        bilder, luecken = lies_folge(
            seite, karte, {**WAHL, "speicher": "512"}, 5000, vorab=True
        )
    finally:
        seite.close()
    assert "geraet_speicher" not in bilder
    assert luecken["geraet_speicher"] == "Seite markiert ['256'] statt 512"
    assert "laufzeit" in bilder


@pytest.mark.parametrize("stelle", [0, KACHELN - 1], ids=["erste", "letzte"])
def test_jede_kachel_hat_ihr_bild_mit_dem_namen_der_tarifwelt(chromium, karte, stelle):
    seite = _seite(chromium, TARIF)
    bild = Bildleser(seite, karte, 5000)
    try:
        bild.nimm_bildfolge({**WAHL, "tarif": "x"}, NACHWEISE, stelle)
        assert seite.viewport_size == FENSTER, "die Seite ist wieder so hoch wie vorher"
    finally:
        seite.close()
    assert bild.folge_fehlt == {}
    assert set(bild.folge) == {"tarif"}
    assert bild.tarifname == "1&1 All-Net-Flat S", "der Name steht im Text des Schritts"
    assert _hoehe(bild.folge["tarif"].png) > 100


def test_eine_kachel_hinter_der_letzten_hat_kein_bild_und_nennt_den_grund(
    chromium, karte
):
    seite = _seite(chromium, TARIF)
    bild = Bildleser(seite, karte, 5000)
    try:
        bild.nimm_bildfolge({**WAHL, "tarif": "x"}, NACHWEISE, KACHELN)
    finally:
        seite.close()
    assert "tarif" not in bild.folge
    assert bild.folge_fehlt == {"tarif": GRUND_KEINE_KACHEL}
    assert bild.tarifname is None


def test_der_leser_haelt_die_bilder_der_startseite_bis_zur_kachel(chromium, karte):
    """Alle drei Schritte entstehen, obwohl die Tarifauswahl weder Speichertasten noch
    Reiter hat; ohne die Vorbilder bleibt nur die Kachel."""
    seite = _seite(chromium, PRODUKT)
    try:
        leser = Bildleser(seite, karte, 5000)
        leser.nimm_vorbilder(WAHL)
        seite.set_content(TARIF)
        leser.nimm_bildfolge({**WAHL, "tarif": "x"}, NACHWEISE, 2)
        ohne = Bildleser(seite, karte, 5000)
        ohne.nimm_bildfolge({**WAHL, "tarif": "x"}, NACHWEISE, 2)
    finally:
        seite.close()
    assert set(leser.folge) == {"geraet_speicher", "tarif", "laufzeit"}
    assert leser.folge_fehlt == {}
    assert set(ohne.folge) == {"tarif"}


def test_ohne_die_hoehe_der_karte_reicht_der_ausschnitt_nicht_bis_zur_letzten_kachel(
    chromium, karte
):
    """Gegenprobe zur Höhe: ohne ``hoehe`` gilt der alte Deckel ``HOECHSTE_HOEHE``, die
    vierte Kachel der zweiten Tarifwelt liegt dann außerhalb des Ausschnitts."""
    regel = karte.bildfolge_regeln["tarif"]
    schmal = replace(
        karte,
        bildfolge_regeln={
            "tarif": Bildregel(kachel=regel.kachel, text_aus="tarifname")
        },
    )
    seite = _seite(chromium, TARIF)
    try:
        bild = Bildleser(seite, schmal, 5000)
        bild.nimm_bildfolge({**WAHL, "tarif": "x"}, NACHWEISE, KACHELN - 1)
        voll = Bildleser(seite, karte, 5000)
        voll.nimm_bildfolge({**WAHL, "tarif": "x"}, NACHWEISE, KACHELN - 1)
    finally:
        seite.close()
    assert "tarif" not in bild.folge
    assert "nicht vollständig im Ausschnitt" in bild.folge_fehlt["tarif"]
    assert "tarif" in voll.folge and regel.hoehe > HOECHSTE_HOEHE
