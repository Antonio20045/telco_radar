"""Vodafone: das schwebende Chat-Symbol verdeckt den Preis nicht mehr (24.11.2026).

Live-Abnahme Klick-Lauf 45293506096: Im Preisbild (Schritt 4) lag das rote Chat-Symbol
von Vodafone (``.contact-flyout__drawer``, dazu das Etikett
``#tobi-chat-preview-label``) über dem Ende der Preiszeile „Einmal 1 €“ und der
durchgestrichenen Zahl darunter. Beide Elemente sind ``position: fixed`` am Fensterrand
und liegen im Ausschnitt, sobald der Preisbereich unten im Fenster steht. Die Karte
nennt sie jetzt unter ``aufnahme_ohne``; nur für die Dauer der Aufnahme sind sie
unsichtbar (``visibility: hidden``, Platz und Seite bleiben, Playwright ``style`` nimmt
das Stylesheet danach wieder weg). Das ist
keine Tarnung und umgeht keinen Bot-Schutz: der Besucher sieht das Symbol unverändert,
nur das Beweisbild zeigt den Preis ohne Verdeckung. Die Seiten sind die Fixtures der
echten Probe vom 23.11.2026, das Symbol ist nachgebaut (Farbe grün, damit es sich vom
roten Knopf der Seite unterscheidet). Karte: die echte ``vodafone.yaml``.
"""

from __future__ import annotations

import io
from pathlib import Path

import pytest
import yaml
from PIL import Image

from telco_radar.collect.geraete.klickbildfolge import lies_folge
from telco_radar.collect.geraete.klickbildleser import Bildleser
from telco_radar.collect.geraete.klickkarte import (
    KlickkartenFehler,
    klickkarte_aus_daten,
)

WURZEL = Path(__file__).parent.parent
FIXTURES = Path(__file__).parent / "fixtures" / "klickcrawler"
PRODUKT = (FIXTURES / "vodafone_produktseite_probe_20261123.html").read_text("utf-8")
TARIF = (FIXTURES / "vodafone_tarifauswahl_probe_20261123.html").read_text("utf-8")
KARTE_DATEI = WURZEL / "config" / "klickkarten" / "vodafone.yaml"
WAHL = {"speicher": "256 GB", "laufzeit": "24", "tarif": "268"}
NACHWEISE = {"tarifname": "Mobil S"}
FENSTER = {"width": 1440, "height": 900}
PREISTABELLE = "#ws10-offer-summary-card-price-table"
SYMBOL = (1, 200, 3)
SCHWEBEND = f"""
<div class="contact-flyout__drawer" style="position:fixed;z-index:100;
  background:rgb{SYMBOL};width:56px;height:56px"></div>
<div id="tobi-chat-preview-label" role="button" style="position:fixed;z-index:101;
  background:rgb{SYMBOL};width:108px;height:34px"></div>
"""


def _roh() -> dict:
    return yaml.safe_load(KARTE_DATEI.read_text("utf-8"))


@pytest.fixture(scope="module")
def karte():
    return klickkarte_aus_daten(_roh(), "vodafone.yaml")


@pytest.fixture(scope="module")
def karte_ohne_ausblenden():
    roh = _roh()
    roh.pop("aufnahme_ohne", None)
    return klickkarte_aus_daten(roh, "vodafone.yaml")


def _seite(chromium, html):
    seite = chromium.new_page(viewport=dict(FENSTER))
    seite.set_content(html.replace("</body>", SCHWEBEND + "</body>"))
    return seite


def _lege_symbole_ueber(seite, selektor: str) -> None:
    """Rollt ``selektor`` in die Fenstermitte und legt beide Symbole auf dessen rechte
    Hälfte, wie es Vodafones Symbol am Fensterrand tut, wenn der Bereich unten steht."""
    seite.locator(selektor).first.evaluate("e => e.scrollIntoView({block: 'center'})")
    r = seite.locator(selektor).first.bounding_box()
    seite.evaluate(
        """([x, y]) => {
          const a = document.querySelector('.contact-flyout__drawer');
          const b = document.querySelector('#tobi-chat-preview-label');
          a.style.left = x + 'px'; a.style.top = y + 'px';
          b.style.left = x + 'px'; b.style.top = (y + 60) + 'px';
        }""",
        [r["x"] + r["width"] - 70, r["y"] + 4],
    )


def _symbolpixel(png: bytes) -> int:
    with Image.open(io.BytesIO(png)) as bild:
        return sum(1 for p in bild.convert("RGB").getdata() if p == SYMBOL)


def test_die_karte_nennt_das_chat_symbol_und_sein_etikett(karte):
    assert karte.aufnahme_ohne == (
        ".contact-flyout__drawer",
        "#tobi-chat-preview-label",
    )


def test_die_preiszeile_im_bild_ist_ohne_das_symbol(chromium, karte):
    seite = _seite(chromium, TARIF)
    try:
        _lege_symbole_ueber(seite, PREISTABELLE)
        bild, befunde = Bildleser(seite, karte, 5000)._screenshot(
            seite.locator(PREISTABELLE)
        )
        sichtbar = seite.locator(".contact-flyout__drawer").evaluate(
            "e => getComputedStyle(e).visibility"
        )
    finally:
        seite.close()
    assert befunde == () and bild is not None
    assert _symbolpixel(bild) == 0
    assert sichtbar == "visible", "nach der Aufnahme steht das Symbol wieder da"


def test_gegenprobe_ohne_eintrag_in_der_karte_deckt_das_symbol_den_preis(
    chromium, karte_ohne_ausblenden
):
    seite = _seite(chromium, TARIF)
    try:
        _lege_symbole_ueber(seite, PREISTABELLE)
        bild, _ = Bildleser(seite, karte_ohne_ausblenden, 5000)._screenshot(
            seite.locator(PREISTABELLE)
        )
    finally:
        seite.close()
    assert bild is not None and _symbolpixel(bild) > 0


@pytest.mark.parametrize(
    ("html", "bereich", "vorab", "schritte"),
    [
        (PRODUKT, "#device-details-offer-summary-card", True, {"geraet_speicher"}),
        (TARIF, "#tariff-details-offer-summary-card", False, {"tarif"}),
    ],
    ids=["produktseite", "tarifauswahl"],
)
def test_auch_die_bilder_der_wahl_schritte_sind_ohne_das_symbol(
    chromium, karte, karte_ohne_ausblenden, html, bereich, vorab, schritte
):
    pixel = {}
    for name, k in (("mit", karte), ("ohne", karte_ohne_ausblenden)):
        seite = _seite(chromium, html)
        try:
            _lege_symbole_ueber(seite, bereich)
            bilder, _ = lies_folge(
                seite, k, WAHL, 5000, vorab=vorab, nachweise=NACHWEISE
            )
        finally:
            seite.close()
        assert schritte <= set(bilder)
        pixel[name] = {s: _symbolpixel(bilder[s].png) for s in schritte}
    assert all(n == 0 for n in pixel["mit"].values()), pixel
    assert all(n > 0 for n in pixel["ohne"].values()), (
        "Gegenprobe: ohne Eintrag sichtbar"
    )


@pytest.mark.parametrize(
    "wert",
    ["", "keine liste", [""], [3], [".ok", " "]],
    ids=["leer", "text", "leerer_selektor", "zahl", "blank"],
)
def test_unbrauchbare_angaben_zu_aufnahme_ohne_sind_ein_kartenfehler(wert):
    roh = _roh()
    roh["aufnahme_ohne"] = wert
    with pytest.raises(KlickkartenFehler):
        klickkarte_aus_daten(roh, "vodafone.yaml")


def test_andere_karten_blenden_nichts_aus():
    for datei in sorted((WURZEL / "config" / "klickkarten").glob("*.yaml")):
        if datei.stem == "vodafone":
            continue
        karte = klickkarte_aus_daten(
            yaml.safe_load(datei.read_text("utf-8")), datei.stem
        )
        assert karte.aufnahme_ohne == (), datei.stem
