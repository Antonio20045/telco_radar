"""Klick-Karte 1&1 „N + 12 Monate Flex“ (Befund 23.11.2026, Cyber-Deal Galaxy S26).

Der Konfigurator nennt je Reiter zwei Zahlungsmodelle: „36 Monate Fix 24,– €/Mon.“ und
„36 + 12 Monate Flex 18,– €/Mon.“ (12 weitere Raten, 48 × 18 = 36 × 24). Die Karte
``1und1`` liest nur Fix und ließ Flex als Befund fallen; ``1und1-flex`` liest Flex.
Fixtures (Herkunft ``tests/fixtures/klickcrawler/_herkunft.json``, 20.11.2026): die
Produktseite beider Zahlungsmodelle (iPhone 17, 24 und 36 Monate) und die Tarifauswahl
„24 + 12 Monate Flex“ mit sieben Kacheln (256 GB, Geräterate 30,– €, Gesamtpreis
Hardware 1.080,– € = 36 × 30,– €).

Erwartete Beträge sind die sichtbaren der Seite: Geräterate 30,– € plus Tarifpreis der
Kachel (All-Net-Flat S 12,99, M 17,99, L 22,99, Unlimited on demand S 17,99, M 22,99, L
27,99, XL 37,99).
"""

from __future__ import annotations

import html as html_modul
import json
import re
import time
from datetime import UTC, datetime
from pathlib import Path

import pytest
import soupsieve
import yaml
from bestand_pfad import kachel_wurzel, lese_wurzel
from bs4 import BeautifulSoup

from telco_radar.collect.geraete import klicktageslauf
from telco_radar.collect.geraete.klickantwort import lies_antwort
from telco_radar.collect.geraete.klickbeleg import pfadtext
from telco_radar.collect.geraete.klickecho import Variante
from telco_radar.collect.geraete.klickkarte import (
    KlickkartenFehler,
    klickkarte_aus_daten,
    lade_klickkarte,
)
from telco_radar.collect.geraete.klicklauf import (
    ERFASST,
    LAUF_GELESEN,
    LAUF_GESPERRT,
    LAUF_GESTOERT,
    STOERUNG_SEITE,
    Klicklauf,
    Kombiergebnis,
)
from telco_radar.collect.geraete.klickoptionen import wert_nach_muster
from telco_radar.collect.geraete.klickquellen import Quellenleser
from telco_radar.collect.geraete.klickrohsatz import ausbeute
from telco_radar.collect.geraete.klickrohsatz_teile import LUECKE_NACHRATE
from telco_radar.collect.geraete.klicktageslauf import leser_im_browser
from telco_radar.collect.geraete.klicktextleser import Textleser
from telco_radar.collect.geraete.klickziele import TAGESDATEI, lade_ziele
from telco_radar.collect.geraete.klickziele_typen import Erkundungsziel, Seitenziel
from telco_radar.collect.geraete.klickzweitlauf import mit_zweitlauf
from telco_radar.geraete_config import lade_katalog

WURZEL = Path(__file__).resolve().parents[1]
FLEX = WURZEL / "config" / "klickkarten" / "1und1-flex.yaml"
FIX_KARTE = WURZEL / "config" / "klickkarten" / "1und1.yaml"
FIX = WURZEL / "tests" / "fixtures" / "klickcrawler"
PRODUKTSEITE = FIX / "einsundeins_produktseite_20261120.html"
TARIFAUSWAHL_FLEX = FIX / "einsundeins_tarifauswahl_flex_20261120.html"
TARIFAUSWAHL_FIX = FIX / "einsundeins_tarifauswahl_20261120.html"
TARIFPREISE = (12.99, 17.99, 22.99, 17.99, 22.99, 27.99, 37.99)
GERAETERATE = 30.0
BUENDEL_FLEX_24 = tuple(round(GERAETERATE + t, 2) for t in TARIFPREISE)


@pytest.fixture(scope="module")
def karte():
    return lade_klickkarte(FLEX)


@pytest.fixture(scope="module")
def fix_karte():
    return lade_klickkarte(FIX_KARTE)


@pytest.fixture(scope="module")
def produktseite() -> BeautifulSoup:
    return BeautifulSoup(PRODUKTSEITE.read_text(encoding="utf-8"), "html.parser")


@pytest.fixture(scope="module")
def tarifauswahl() -> BeautifulSoup:
    return BeautifulSoup(TARIFAUSWAHL_FLEX.read_text(encoding="utf-8"), "html.parser")


def _hinweise(karte, dom: BeautifulSoup) -> list[dict]:
    kacheln = dom.select(karte.knoepfe["tarif"].selektor)
    return [
        json.loads(k.select_one(karte.antwort.kachel)[karte.antwort.attribut])
        for k in kacheln
    ]


def test_flex_karte_nennt_ihr_ratenmodell_die_fix_karte_keins(karte, fix_karte):
    assert (karte.ratenmodell.art, karte.ratenmodell.nachraten) == ("flex", 12)
    assert fix_karte.ratenmodell is None
    assert karte.ein_vertrag
    assert karte.antwort.gleich == {"flex": True}
    assert fix_karte.antwort.gleich == {"flex": False}


def test_nachraten_der_karte_stehen_einmal_im_pfad_und_im_belegtext(karte):
    pfad = karte.antwort.pfade["einmalzahlung"]
    assert pfad.nachraten == karte.ratenmodell.nachraten
    assert pfadtext(pfad) == (
        "hardwareTotalPrice − (hardwareSelectedTermMonths + 12) × hardwarePricePerMonth"
    )


def _lade(aendere):
    roh = yaml.safe_load(FLEX.read_text(encoding="utf-8"))
    aendere(roh)
    return klickkarte_aus_daten(roh, "test")


def test_gegenprobe_nachraten_nur_am_abzug():
    def am_buendelbetrag(roh):
        roh["antwort"]["pfade"]["buendelbetrag"]["nachraten"] = 12

    with pytest.raises(
        KlickkartenFehler, match="buendelbetrag.nachraten.*nur mit abzug"
    ):
        _lade(am_buendelbetrag)


@pytest.mark.parametrize("zahl", [0, -12, 1.5, "zwölf", True])
def test_gegenprobe_nachraten_nur_ganzzahlig_ueber_null(zahl):
    def setze(roh):
        roh["ratenmodell"]["nachraten"] = zahl

    with pytest.raises(KlickkartenFehler, match="ratenmodell.nachraten"):
        _lade(setze)


def test_gegenprobe_ratenmodell_nur_flex():
    def setze(roh):
        roh["ratenmodell"]["art"] = "fix"

    with pytest.raises(KlickkartenFehler, match="ratenmodell.art"):
        _lade(setze)


def test_produktseite_beide_zahlungsmodelle_je_reiter(karte, produktseite):
    """Je Reiter „<n>-fix“ und „<n>-flex“; die Karte liest nur die Flex-Marke, und die
    zwölf Raten stehen im Namen der Wahl („36 + 12 Monate Flex“)."""
    laufzeit = karte.seite["laufzeit"]
    radios = {r["value"]: r for r in produktseite.select("input.toggle-label__radio")}
    assert set(radios) == {"36-fix", "36-flex", "24-fix", "24-flex"}
    assert wert_nach_muster("36-flex", laufzeit.muster) == "36"
    assert wert_nach_muster("24-flex", laufzeit.muster) == "24"
    assert wert_nach_muster("36-fix", laufzeit.muster) is None
    for wert in ("36-flex", "24-flex"):
        name = radios[wert].parent.select_one(".toggle-label__text").get_text(" ")
        n = wert.split("-")[0]
        assert re.fullmatch(rf"{n} \+ {karte.ratenmodell.nachraten} Monate Flex", name)


def test_vorbereitung_stellt_flex_her_und_wartet_auf_den_warenkorb(karte, produktseite):
    (schritt,) = karte.vorbereitung
    dom = BeautifulSoup(str(produktseite), "html.parser")
    knopf = dom.select_one("#price-summary-overlay-cta")
    flex = dom.select_one(schritt.pruefe)
    assert flex["value"] == "36-flex"

    flex["checked"] = "checked"
    assert soupsieve.match(schritt.bis, flex) is (
        '-36-flex"' in html_modul.unescape(knopf["config"])
    )
    knopf["config"] = knopf["config"].replace("36-flex", "36-fix")
    assert not soupsieve.match(schritt.bis, flex)
    knopf["config"] = knopf["config"].replace("36-fix", "36-flex")
    assert soupsieve.match(schritt.bis, flex)


def test_antwort_je_kachel_buendel_geraeterate_und_einmalzahlung_null(
    karte, tarifauswahl
):
    lesungen = [lies_antwort(h, karte.antwort) for h in _hinweise(karte, tarifauswahl)]

    assert [x.buendel.buendelbetrag for x in lesungen] == list(BUENDEL_FLEX_24)
    assert {x.variante["laufzeit"] for x in lesungen} == {24}
    assert {x.nachweise["geraeterate"] for x in lesungen} == {"30.0"}
    assert {x.nachweise["geraetegesamtpreis"] for x in lesungen} == {"1080.0"}
    assert {x.buendel.einmalzahlung for x in lesungen} == {0.0}


def test_gegenprobe_ohne_nachraten_waere_die_einmalzahlung_360(fix_karte, tarifauswahl):
    """Gegenprobe zur Rechnung: die Fix-Karte rechnet dieselbe Antwort mit 24 Raten."""
    hinweise = _hinweise(fix_karte, tarifauswahl)
    assert {
        lies_antwort(h, fix_karte.antwort).buendel.einmalzahlung for h in hinweise
    } == {360.0}


@pytest.fixture
def seite(chromium):
    seite = chromium.new_page(viewport={"width": 1440, "height": 1000})
    seite.set_content(TARIFAUSWAHL_FLEX.read_text(encoding="utf-8"))
    yield seite
    seite.close()


def test_sichtbarer_text_nennt_dieselbe_summe_und_dieselbe_einmalzahlung(karte, seite):
    """Text der Preisleiste („Ratenzahlung Hardware: 36 Monate“, Gesamtpreis 1.080,– €)
    und Antwort (24 + 12 Raten) kommen unabhängig auf 0,– € Einmalzahlung."""
    leser = Textleser(seite, karte, 2_000)
    kacheln = seite.locator(karte.textlesung.selektoren[0])
    assert kacheln.count() == 7
    im_text, einmal = [], []
    for stelle in range(7):
        text = leser.zusammenfassung(kacheln.nth(stelle))
        _, buendel, _ = leser.textwerte(text)
        im_text.append(buendel.buendelbetrag)
        einmal.append(buendel.einmalzahlung)

    assert im_text == list(BUENDEL_FLEX_24)
    assert set(einmal) == {0.0}


def test_flex_karte_lehnt_eine_fix_kachel_ab_und_umgekehrt(karte, fix_karte, chromium):
    """Die Zahlweise der Kachel (``flex`` im JSON) muss die der Karte sein: eine Fix-
    Seite unter der Flex-Karte (und Flex unter der Fix-Karte) ist ein Befund, nie ein
    Satz unter dem falschen Namen."""
    seite = chromium.new_page()
    try:
        for datei, leser_karte, grund in (
            (TARIFAUSWAHL_FIX, karte, "flex = False, verlangt True"),
            (TARIFAUSWAHL_FLEX, fix_karte, "flex = True, verlangt False"),
        ):
            seite.set_content(datei.read_text(encoding="utf-8"))
            kachel = seite.locator(leser_karte.textlesung.selektoren[0]).first
            platz = {"speicher": "256", "tarif": "tariff-anf-s-mvl", "laufzeit": "24"}
            gelesen = Quellenleser(seite, leser_karte, None).lies(
                0, False, platz, kachel=kachel
            )
            assert gelesen.lesung is None
            assert gelesen.befund is not None
            assert grund in gelesen.befund.grund
    finally:
        seite.close()


def _daten(nachweise: dict) -> dict:
    kombination = {
        "status": "erfasst",
        "variante": {"speicher": "256", "tarif": "tariff-anf-s-mvl", "laufzeit": 24},
        "werte": {},
        "buendel": {"buendelbetrag": 42.99, "einmalzahlung": 0.0},
        "nachweise": {"tarifname": "1&1 All-Net-Flat S", **nachweise},
    }
    return {
        "name": "1&1",
        "datum": "2026-11-20",
        "vertragsform": "ein_vertrag",
        "seiten": [
            {
                "adresse": "https://mobile.1und1.de/iphone-17",
                "geraet": "apple-iphone-17",
                "status": "gelesen",
                "kombinationen": [kombination],
            }
        ],
        "uebersichten": [],
    }


FLEX_NACHWEIS = {"nachraten": "12", "geraeterate": "30.0"}


def test_rohsatz_traegt_nachraten_und_geraeterate():
    katalog = lade_katalog(lese_wurzel())

    (satz,) = ausbeute(_daten(FLEX_NACHWEIS), katalog).rohsaetze

    assert (satz["laufzeit_monate"], satz["buendel_monatlich"]) == (24, 42.99)
    assert (satz["nachraten_monate"], satz["nachrate"]) == (12, 30.0)
    assert satz["geraet_zuzahlung"] == 0.0


def test_rohsatz_ohne_nachweis_nachraten_ist_fix():
    katalog = lade_katalog(lese_wurzel())

    (satz,) = ausbeute(_daten({"geraeterate": "30.0"}), katalog).rohsaetze

    assert "nachraten_monate" not in satz
    assert "nachrate" not in satz


@pytest.mark.parametrize(
    "nachweise",
    [
        pytest.param({"nachraten": "12"}, id="ohne-rate"),
        pytest.param({"nachraten": "12", "geraeterate": "keine Zahl"}, id="rate-text"),
        pytest.param({"nachraten": "12", "geraeterate": "-3.0"}, id="rate-negativ"),
        pytest.param({"nachraten": "0", "geraeterate": "30.0"}, id="null-raten"),
        pytest.param({"nachraten": "zwölf", "geraeterate": "30.0"}, id="raten-text"),
    ],
)
def test_flex_ohne_lesbare_rate_ist_eine_benannte_luecke_kein_fix_satz(nachweise):
    katalog = lade_katalog(lese_wurzel())

    ergebnis = ausbeute(_daten(nachweise), katalog)

    assert ergebnis.rohsaetze == []
    assert ergebnis.luecken[LUECKE_NACHRATE] == 1


def test_tagesdatei_beide_1und1_eintraege_lesen_nach_fix_noch_flex():
    """Flex läuft im selben Job (``zweitkarte``): keine neuen Matrixplätze."""
    ziele = {
        z.schluessel: z
        for z in lade_ziele(kachel_wurzel(), TAGESDATEI, hoechste=None)
        if z.name == "1&1"
    }

    assert list(ziele) == ["1und1", "1und1-2"]
    for ziel in ziele.values():
        assert ziel.kartenschluessel == "1und1"
        assert ziel.zweitkarte == "1und1-flex"
    assert lade_klickkarte(FLEX).ratenmodell is not None


def _lauf(status: str = LAUF_GELESEN, stoerung: str | None = None, n: int = 1):
    ergebnisse = [
        Kombiergebnis(Variante("256", f"t{i}", 36), ERFASST, nachweise={"a": "b"})
        for i in range(n)
    ]
    return Klicklauf(
        "1&1", "https://x", status, "grund", None, ergebnisse, stoerung=stoerung
    )


def test_zweitlauf_haengt_flex_kombinationen_mit_nachraten_an(karte):
    lauf = mit_zweitlauf(_lauf(n=2), _lauf(n=3), karte)

    assert len(lauf.ergebnisse) == 5
    assert [e.nachweise.get("nachraten") for e in lauf.ergebnisse] == [None] * 2 + [
        "12"
    ] * 3
    assert lauf.ergebnisse[2].nachweise["a"] == "b"
    assert lauf.status == LAUF_GELESEN


def test_zweitlauf_bot_schutz_beendet_den_anbieter_seitenform_nicht():
    flex = lade_klickkarte(FLEX)
    gesperrt = mit_zweitlauf(_lauf(), _lauf(LAUF_GESPERRT), flex)
    kaputt = mit_zweitlauf(_lauf(), _lauf(LAUF_GESTOERT, STOERUNG_SEITE), flex)
    nur_fix = mit_zweitlauf(_lauf(), _lauf(LAUF_GESTOERT, STOERUNG_SEITE, n=0), flex)

    assert gesperrt.status == LAUF_GESPERRT
    assert kaputt.status == nur_fix.status == LAUF_GELESEN


def _crawler(monkeypatch, karte, fix_status: str = LAUF_GELESEN):
    gelesen = []

    def klicke(browser, adresse, k, *args, **kwargs):
        gelesen.append(k)
        return _lauf(fix_status if len(gelesen) == 1 else LAUF_GELESEN, n=2)

    monkeypatch.setattr(klicktageslauf, "klicke_durch", klicke)
    ziel = Erkundungsziel("1und1", "1&1", (), None, 0.0, zweitkarte="1und1-flex")
    crawle, _ = leser_im_browser(
        object(),
        ziel,
        lade_klickkarte(FIX_KARTE),
        lambda: datetime(2026, 11, 23, 11, tzinfo=UTC),
        lambda url: (200, ""),
        karte,
    )
    seite = Seitenziel("apple-iphone-17", 256, "https://mobile.1und1.de/iphone-17")
    return crawle(seite, time.monotonic() + 600), gelesen


def test_crawler_liest_nach_fix_im_selben_besuch_flex(monkeypatch, karte):
    lauf, gelesen = _crawler(monkeypatch, karte)

    assert [k.ratenmodell is not None for k in gelesen] == [False, True]
    assert [e.nachweise.get("nachraten") for e in lauf.ergebnisse] == [
        None,
        None,
        "12",
        "12",
    ]


def test_crawler_liest_flex_nicht_nach_einer_gestoerten_fix_lesung(monkeypatch, karte):
    lauf, gelesen = _crawler(monkeypatch, karte, LAUF_GESTOERT)

    assert len(gelesen) == 1
    assert lauf.status == LAUF_GESTOERT


@pytest.mark.parametrize("datei", [TARIFAUSWAHL_FLEX, TARIFAUSWAHL_FIX])
def test_tarifpreis_danach_ist_der_anschliessend_preis_der_preisleiste(karte, datei):
    """Die Preisleiste nennt zum gewählten Tarif „Anschließend 24,99 €/Mon.“; die
    Antwort derselben Kachel (``tariffDiscount``) nennt denselben Betrag."""
    dom = BeautifulSoup(datei.read_text(encoding="utf-8"), "html.parser")
    leiste = " ".join(dom.select_one("#pso").get_text(" ", strip=True).split())
    anschliessend = re.search(r"Anschließend (\d+),(\d\d) €/Mon", leiste)
    gewaehlt = dom.select_one('input[name="tariff-plan"]:checked').parent
    hinweis = json.loads(
        gewaehlt.select_one(karte.antwort.kachel)[karte.antwort.attribut]
    )
    lesung = lies_antwort(hinweis, karte.antwort)

    betrag = float(f"{anschliessend[1]}.{anschliessend[2]}")
    assert betrag == 24.99
    assert lesung.nachweise["tarifpreis_danach"] == str(betrag)


def test_rohsatz_traegt_den_tarifpreis_danach_nur_mit_nachweis():
    katalog = lade_katalog(lese_wurzel())

    (mit,) = ausbeute(
        _daten({**FLEX_NACHWEIS, "tarifpreis_danach": "24.99"}), katalog
    ).rohsaetze
    (ohne,) = ausbeute(_daten(FLEX_NACHWEIS), katalog).rohsaetze

    assert mit["tarif_danach"] == 24.99
    assert "tarif_danach" not in ohne
