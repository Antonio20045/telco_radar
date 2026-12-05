"""Das Gegenprobe-Bild als zweite Belegquelle der Preiszeile (23.11.2026).

Vorher zählte und zeigte die Seite nur Klick-Screenshots: am 23.11. hatte die Gegenprobe
für alle 659 Saturn/MediaMarkt-Zeilen und für hunderte congstar-, o2- und Telekom-Zeilen
ein bestätigtes Bild, das an keiner Zeile stand. Jetzt zeigt eine Zeile das Bild der
Gegenprobe, wenn es genau ihre Kombination und ihre Preise am selben Tag zeigt, und die
Quote nennt je Anbieter und zusammen, warum die anderen keins haben.

Die Sätze unter ``tests/fixtures/gegenprobe_belege/2026-11-23.jsonl`` sind echte Zeilen
von ``data/state/gegenprobe/2026-11-23.jsonl`` (unverändert, eine je Fall). Wo die Seite
andere Zeilen braucht, leitet ``abgeleitet`` sie aus einer echten ab (Schlüssel, Preis,
Bild-Adresse ersetzt). Feste Daten, nie das heutige Datum (CLAUDE.md Regel 7).
"""

from __future__ import annotations

import functools
import http.server
import json
import re
import threading
from pathlib import Path

import pytest
import test_beleg_position as pos
import test_geraete_buendel_kopf_zeitraum as kopf_zeitraum
from bestand_pfad import lese_wurzel
from bs4 import BeautifulSoup
from test_belege_je_zeile_seite import beleg, bildname

from telco_radar import gegenprobe as gp
from telco_radar.analyze.beleg_position import GEBUNDEN
from telco_radar.beleg_manifest import MANIFEST_NAME, baue_manifest, schreibe
from telco_radar.beleg_regeln import KENNUNG_BOGEN, bogen_dateiname
from telco_radar.gegenprobe_fenster import Gegenproben
from telco_radar.geraete_config import lade_katalog
from telco_radar.report import geraete_zeilenbelege as zeilen
from telco_radar.report import geraete_zeilengegenprobe as gz
from telco_radar.report import geraete_zeilenindex as indexbau
from telco_radar.report import geraete_zeilenquote as quote_modul
from telco_radar.report.html import render_site
from telco_radar.tco_model import buendel_id as bilde_buendel_id

FIXTURE = Path(__file__).parent / "fixtures" / "gegenprobe_belege" / "2026-11-23.jsonl"
TAG = "2026-11-23"
AUSWAHL = {
    "saturn": lambda z: (
        z["anbieter"].startswith("Saturn")
        and z["status"] == gp.BESTAETIGT
        and not z["bild_ohne"]
    ),
    "saturn_ohne_speicher": lambda z: z["bild_ohne"] == ["Speicher"],
    "congstar": lambda z: z["anbieter"] == "congstar" and z["status"] == gp.BESTAETIGT,
    "congstar_gescheitert": lambda z: z["status"] == gp.NICHT_PRUEFBAR,
    "o2_abweichend": lambda z: z["status"] == gp.ABWEICHEND,
    "o2_luecke": lambda z: z["status"] == gp.ERFASSUNGSLUECKE,
    "telekom": lambda z: z["anbieter"] == "Telekom",
}


def echte_saetze() -> dict[str, dict]:
    """Je Fall die echte Zeile der Fixture (``AUSWAHL``), genau eine je Fall."""
    zeilen_ = [json.loads(z) for z in FIXTURE.read_text("utf-8").splitlines()]
    erg = {}
    for name, passt in AUSWAHL.items():
        treffer = [z for z in zeilen_ if passt(z)]
        assert len(treffer) == 1, (name, len(treffer))
        erg[name] = treffer[0]
    return erg


@pytest.fixture(scope="module")
def echt() -> dict[str, dict]:
    return echte_saetze()


def gegenbelege(*saetze: dict) -> gz.Gegenbelege:
    return gz.Gegenbelege(
        Gegenproben(gp.Ergebnis(**s) for s in saetze), None, lambda: TAG
    )


def karte(satz: dict, **abweichung) -> dict:
    """Die Preiszeile zur Gegenprobe: dasselbe Bündel, derselbe Tag, derselbe Preis."""
    gesamt = satz["gesamt_gespeichert"]
    posten = satz["gespeichert"]
    return {
        "buendel_id": satz["buendel_id"],
        "abgerufen_am": satz["datum"],
        "gesamt": gesamt if gesamt is not None else 100.0,
        "beleg_id": "",
        "quelle_url": "https://example.de/angebot",
        "monatlich": posten["tarif_monatlich"],
        "rate": posten["geraet_monatsrate"],
        "zuzahlung": posten["geraet_zuzahlung"],
        "anschlusspreis": posten["anschlusspreis"],
        "buendel_monatlich": posten["buendel_monatlich"],
        "raten_laufzeit": posten["laufzeit_monate"],
        **abweichung,
    }


def test_eine_bestaetigte_gegenprobe_gibt_der_zeile_ihr_bild(echt):
    satz = echt["saturn"]
    beleg = gegenbelege(satz).bild(karte(satz))
    assert beleg is not None
    assert (
        beleg["url"].startswith("https://github.com/") and satz["bild"] in beleg["url"]
    )
    assert beleg["datum"] == TAG
    assert beleg["uhrzeit"] == "03:53 Uhr"
    assert beleg["herkunft"] == "Gegenprobe im Browser"
    assert beleg["zeigt"] == "Gerät, Speicher, Tarif, Preis"
    assert beleg["quelle"] == "tarife.mediamarkt.de"
    assert beleg["quelle_url"] == satz["seite"]
    assert beleg["ausschnitt"] and beleg["hinweis"] == ""


def test_ein_bild_von_heute_belegt_nie_eine_aeltere_messung(echt):
    """Die Zeile wurde gestern gemessen, die Gegenprobe zeigt den Preis von heute: kein
    Beleg, auch bei gleichem Preis."""
    satz = echt["saturn"]
    probe = gegenbelege(satz)
    assert probe.bild(karte(satz, abgerufen_am="2026-11-22")) is None
    assert probe.grund(karte(satz, abgerufen_am="2026-11-22")) == gz.GRUND_MESSUNG_OHNE


def test_der_preis_muss_auf_den_cent_gleich_sein(echt):
    satz = echt["congstar"]
    probe = gegenbelege(satz)
    gesamt = satz["gesamt_gespeichert"]
    assert probe.bild(karte(satz)) is not None
    assert probe.bild(karte(satz, gesamt=round(gesamt + 0.001, 3))) is not None
    for abweichung in (0.01, -0.01, 5.0):
        zeile = karte(satz, gesamt=round(gesamt + abweichung, 2))
        assert probe.bild(zeile) is None, abweichung
        assert probe.grund(zeile) == gz.GRUND_NICHT_BESTAETIGT


def test_ein_bild_ohne_ganze_konfiguration_ist_kein_beleg(echt):
    """Das Bild der Saturn-Zeile zeigt Gerät, Tarif und Preis, aber nicht den Speicher:
    es belegt nicht genau diese Kombination."""
    satz = echt["saturn_ohne_speicher"]
    assert satz["status"] == gp.BESTAETIGT and satz["bild_ohne"] == ["Speicher"]
    probe = gegenbelege(satz)
    assert probe.bild(karte(satz)) is None
    assert probe.grund(karte(satz)) == gz.GRUND_ANDERE_KOMBINATION


def test_ein_bild_vor_dem_22_11_ohne_inhaltspruefung_ist_kein_beleg(echt):
    satz = {**echt["congstar"], "bild_zeigt": None, "bild_ohne": None}
    probe = gegenbelege(satz)
    assert probe.bild(karte(satz)) is None
    assert probe.grund(karte(satz)) == gz.GRUND_ANDERE_KOMBINATION


@pytest.mark.parametrize(
    ("schluessel", "grund"),
    [
        ("congstar_gescheitert", gz.GRUND_GESCHEITERT),
        ("o2_abweichend", gz.GRUND_NICHT_BESTAETIGT),
        ("o2_luecke", gz.GRUND_NICHT_BESTAETIGT),
    ],
)
def test_wo_die_gegenprobe_nicht_bestaetigt_hat_steht_kein_bild(
    echt, schluessel, grund
):
    """Gescheitert, abweichend, Erfassungslücke: auch mit Bild kein Beleg; der Grund
    steht in Alltagsworten."""
    satz = echt[schluessel]
    assert satz["bild"], "echte Zeile mit Bild"
    probe = gegenbelege(satz)
    assert probe.bild(karte(satz)) is None
    assert probe.grund(karte(satz)) == grund


def test_ohne_gegenprobe_unterscheidet_der_grund_klick_messung_und_den_rest(echt):
    leer = gegenbelege()
    assert leer.grund(karte(echt["congstar"])) == gz.GRUND_MESSUNG_OHNE
    mit_klick = karte(echt["congstar"], beleg_id="ab" * 32)
    assert leer.grund(mit_klick) == gz.GRUND_TAG_FEHLT


def schwarz(satz: dict, **abweichung) -> dict:
    return karte(
        satz,
        buendel_id=satz["buendel_id"].replace("-weiss--", "-schwarz--"),
        **abweichung,
    )


def test_andere_farbe_mit_gleichen_posten_gilt_mit_dem_hinweis_auf_ihre_farbe(echt):
    satz = echt["congstar"]
    probe = gegenbelege(satz)
    beleg = probe.bild(schwarz(satz))
    assert beleg is not None
    assert beleg["hinweis"] == "Bild zeigt Farbe weiss, gleicher Preis"
    assert probe.bild(karte(satz))["hinweis"] == ""
    teurer = schwarz(satz, gesamt=satz["gesamt_gespeichert"] + 10.0)
    assert probe.bild(teurer) is None, "anderer Preis: nicht dasselbe Angebot"


@pytest.mark.parametrize(
    "abweichung",
    [
        {"rate": 23.0, "zuzahlung": 25.0},
        {"rate": 25.0},
        {"zuzahlung": 2.0},
        {"monatlich": 21.0},
        {"anschlusspreis": 10.0},
        {"raten_laufzeit": 24},
    ],
)
def test_andere_farbe_mit_gleicher_summe_aber_anderen_posten_ist_kein_beleg(
    echt, abweichung
):
    """Das Bild der weißen Variante zeigt 24,00 € Rate und 1,00 € einmalig; die
    schwarze Zeile hat dieselbe Summe, aber andere Einzelposten: das Bild zeigt nicht
    ihre Preise (Prüferbefund PR 226)."""
    satz = echt["congstar"]
    probe = gegenbelege(satz)
    assert probe.bild(schwarz(satz, **abweichung)) is None


def test_andere_farbe_ohne_posten_an_der_karte_ist_nicht_pruefbar(echt):
    satz = echt["congstar"]
    probe = gegenbelege(satz)
    ohne = schwarz(satz)
    del ohne["rate"]
    assert probe.bild(ohne) is None


def test_farbhinweis_nennt_die_farbe_des_bilds_oder_dass_sie_fehlt(echt):
    satz = echt["congstar"]
    ohne = gp.Ergebnis(
        **{
            **satz,
            "buendel_id": satz["buendel_id"].replace("-weiss--", "-ohne-farbe--"),
        }
    )
    assert gz.farbhinweis(ohne, karte(satz)) == zeilen.HINWEIS_FARBE
    assert gz.farbhinweis(gp.Ergebnis(**satz), karte(satz)) == ""


def test_ein_bild_aus_dem_fremden_bogen_ist_kein_beleg(echt):
    """Der Bogen nennt die Kennung der Zeile nicht: kein fremder Streifen."""
    satz = echt["congstar"]
    fremd = {**satz, "bild": echt["saturn"]["bild"]}
    probe = gegenbelege(fremd)
    assert probe.bild(karte(satz)) is None
    assert probe.grund(karte(satz)) == gz.GRUND_BILD_WEG


def klick_beleg(*, vollstaendig: bool) -> dict:
    return {
        "url": "klick",
        "datum": TAG,
        "gross": False,
        "zeigt": "Gerät, Speicher, Tarif, Raten, Preis" if vollstaendig else "Preis",
        "vollstaendig": vollstaendig,
    }


def test_ein_klick_streifen_verdraengt_kein_vollstaendiges_gegenprobe_bild(echt):
    """Der Klick-Streifen zeigt nur den Preisbereich; das Gegenprobe-Bild die ganze
    Kombination. Beide stehen an der Zeile, der vollständige zuerst (Prüferbefund
    PR 226: vorher stand nur der Streifen da)."""
    satz = echt["congstar"]
    teil = klick_beleg(vollstaendig=False)
    fuer = gz.zusammen(lambda k: teil if k.get("klickt") else None, gegenbelege(satz))
    belege = fuer(karte(satz, klickt=True))
    assert [b.get("herkunft") for b in belege] == [gz.HERKUNFT, None]
    assert belege[0]["vollstaendig"] and not belege[1]["vollstaendig"]
    assert fuer(karte(satz))[0]["herkunft"] == gz.HERKUNFT
    assert fuer(karte(echt["congstar_gescheitert"])) == []


def test_ein_vollstaendiger_klick_beleg_und_die_gegenprobe_stehen_beide_da(echt):
    satz = echt["congstar"]
    ganz = klick_beleg(vollstaendig=True)
    fuer = gz.zusammen(lambda k: ganz if k.get("klickt") else None, gegenbelege(satz))
    belege = fuer(karte(satz, klickt=True))
    assert belege[0] is ganz and belege[1]["herkunft"] == gz.HERKUNFT


def modell(*zeilen_: dict) -> dict:
    return {"zeilen_band": list(zeilen_), "zeilen_ohne_band": []}


def preiszeile(satz: dict, anbieter: str, **abweichung) -> dict:
    return {
        **karte(satz),
        "anbieter": anbieter,
        "belastbar": True,
        "veraltet_pruefung": False,
        **abweichung,
    }


def test_die_quote_nennt_je_anbieter_und_zusammen_die_gruende(echt):
    """Drei congstar-Zeilen (eine mit Bild, eine ohne Messung des Tages, eine mit
    gescheiterter Gegenprobe) und eine Saturn-Zeile mit Bild ohne Speicher."""
    probe = gegenbelege(
        echt["congstar"], echt["congstar_gescheitert"], echt["saturn_ohne_speicher"]
    )
    ohne_messung = preiszeile(
        {**echt["congstar"], "buendel_id": "buendel--congstar--x--y--24m"}, "congstar"
    )
    modelle = [
        modell(
            preiszeile(echt["congstar"], "congstar"),
            preiszeile(echt["congstar_gescheitert"], "congstar"),
            ohne_messung,
            preiszeile(
                echt["saturn_ohne_speicher"], "Saturn/MediaMarkt · Vodafone-Netz"
            ),
        )
    ]
    ergebnis = quote_modul.quote(probe.bild, modelle, True, probe.grund)
    je = {e["anbieter"]: e for e in ergebnis["je_anbieter"]}
    assert (je["congstar"]["mit"], je["congstar"]["gesamt"]) == (1, 3)
    assert je["congstar"]["ohne"] == (
        "1 Gegenprobe des Tages gescheitert · 1 Messung ohne Screenshot"
    )
    saturn = je["Saturn/MediaMarkt · Vodafone-Netz"]
    assert (saturn["mit"], saturn["gesamt"]) == (0, 1)
    assert saturn["ohne"] == "1 Bild zeigt andere Kombination"
    assert (ergebnis["mit"], ergebnis["gesamt"]) == (1, 4)
    assert "zusammen 1 von 4." in ergebnis["satz"]
    assert "congstar 1 von 3" in ergebnis["satz"]
    zusammen = ergebnis["gruende"][-1]
    assert zusammen["anbieter"] == "zusammen"
    assert zusammen["ohne"] == (
        "1 Bild zeigt andere Kombination · 1 Gegenprobe des Tages gescheitert"
        " · 1 Messung ohne Screenshot"
    )
    assert [g["anbieter"] for g in ergebnis["gruende"]] == [
        "congstar",
        "Saturn/MediaMarkt · Vodafone-Netz",
        "zusammen",
    ]


def test_eine_unlesbare_gegenprobe_steht_im_satz_statt_im_grund(echt):
    ergebnis = quote_modul.quote(
        lambda k: None,
        [modell(preiszeile(echt["congstar"], "congstar"))],
        True,
        gz.Gegenbelege().grund,
        False,
    )
    assert "Gegenprobe ist derzeit nicht lesbar" in ergebnis["satz"]


KATALOG_SKU = "apple-iphone-17-pro-256gb-ohne-farbe"
KATALOG_FARBE = "apple-iphone-17-pro-256gb-orange"


@pytest.fixture(scope="module")
def katalog():
    return lade_katalog(lese_wurzel())


def klick(sku: str, rate: float = 12.0) -> dict:
    from test_belege_je_zeile_index import beleg

    return pos._satz("Telekom", "S", "tk:S", 24, rate, beleg(1), sku=sku)


def duo_karte(satz: dict) -> dict:
    return {
        "beleg_id": satz["beleg_id"],
        "modell_id": pos.MODELL,
        "anbieter": "Telekom",
        "sku_id": satz["sku_id"],
        "tarif": satz["tarif_name"],
        "tarif_id": satz["tarif_id"],
        "raten_laufzeit": satz["laufzeit_monate"],
    }


def duo_bild() -> dict:
    from test_belege_je_zeile_index import bild

    return bild("telekom", 1)


@pytest.mark.parametrize("farbe_zuerst", [False, True])
def test_telekom_zeile_mit_farbe_nimmt_die_messung_ohne_farbe(katalog, farbe_zuerst):
    """Dieselbe Messung (Kennung, Tarif, Laufzeit, Preise) steht für „…-ohne-farbe“ und
    für die Farb-SKU: beide Zeilen zeigen das Bild, die Farbzeile mit dem Hinweis. In
    welcher Reihenfolge der Bestand sie nennt, ist gleich."""
    ohne, farbe = klick(KATALOG_SKU), klick(KATALOG_FARBE)
    saetze = [farbe, ohne] if farbe_zuerst else [ohne, farbe]
    index, gruende = indexbau.baue_index(
        saetze, {(pos.MODELL, "telekom"): [duo_bild()]}, katalog
    )
    fuer = zeilen.zeilenbeleg_fuer(index)
    assert fuer(duo_karte(ohne)) is not None
    mit_farbe = fuer(duo_karte(farbe))
    assert mit_farbe is not None and mit_farbe["hinweis"] == zeilen.HINWEIS_FARBE
    assert fuer(duo_karte(ohne))["hinweis"] == ""
    assert gruende == {}


def test_telekom_farbzeile_mit_anderem_preis_bekommt_das_bild_nicht(katalog):
    ohne, farbe = klick(KATALOG_SKU), klick(KATALOG_FARBE, rate=13.0)
    index, _ = indexbau.baue_index(
        [ohne, farbe], {(pos.MODELL, "telekom"): [duo_bild()]}, katalog
    )
    fuer = zeilen.zeilenbeleg_fuer(index)
    assert fuer(duo_karte(ohne)) is not None
    assert fuer(duo_karte(farbe)) is None


def test_telekom_farbzeile_mit_anderem_tarif_oder_laufzeit_bekommt_das_bild_nicht(
    katalog,
):
    ohne = klick(KATALOG_SKU)
    for abweichung in ({"tarif_name": "M"}, {"laufzeit_monate": 36}):
        farbe = {**klick(KATALOG_FARBE), **abweichung}
        index, _ = indexbau.baue_index(
            [ohne, farbe], {(pos.MODELL, "telekom"): [duo_bild()]}, katalog
        )
        assert zeilen.zeilenbeleg_fuer(index)(duo_karte(farbe)) is None, abweichung


def test_eine_gebundene_adapterzeile_mit_farbe_bleibt_wie_vorher(katalog):
    """Vodafone (``gebunden``) hat ihren Weg schon; die Farbregel der Klick-Zeilen
    ändert nichts an ihm."""
    ohne = klick(KATALOG_SKU)
    adapter = {
        **klick(KATALOG_FARBE),
        "quelle_art": "adapter",
        "beleg_status": GEBUNDEN,
    }
    index, _ = indexbau.baue_index(
        [ohne, adapter], {(pos.MODELL, "telekom"): [duo_bild()]}, katalog
    )
    mit = zeilen.zeilenbeleg_fuer(index)(duo_karte(adapter))
    assert mit is not None and mit["hinweis"] == zeilen.HINWEIS_FARBE


def abgeleitet(echt_satz: dict, tarif: str, bid: str, gesamt: float) -> dict:
    """Die echte congstar-Zeile, auf ein Bündel der Seiten-Fixture gesetzt: Schlüssel,
    Tarif, Preis und Bild-Adresse (Bogen mit der Kennung dieses Bündels)."""
    kennung = gp.kennung(bid, pos.HEUTE)[:KENNUNG_BOGEN]
    name = bogen_dateiname(
        "apple-iphone-17-pro-256gb", "congstar", pos.TAG, 426, 589, [kennung]
    )
    return {
        **echt_satz,
        "datum": pos.HEUTE,
        "gemessen_um": f"{pos.HEUTE}T02:44+00:00",
        "geprueft_um": f"{pos.HEUTE}T02:53:47+00:00",
        "buendel_id": bid,
        "sku_id": "apple-iphone-17-pro-256gb-ohne-farbe",
        "tarif_name": tarif,
        "laufzeit_monate": 24,
        "gesamt_gespeichert": gesamt,
        "bild": "https://github.com/Antonio20045/telco_radar/releases/download/"
        f"gegenprobe-{pos.HEUTE}-congstar/{name}",
    }


KLICK = (0, 3)
TARIFE = ("Allnet Flat XS", "Allnet Flat S", "Allnet Flat M", "Allnet Flat L")


@pytest.fixture(scope="module")
def site(tmp_path_factory, echt) -> Path:
    """congstar mit vier Zeilen: (1) Gegenprobe vom Tag mit gleichem Preis UND ein
    Klick-Streifen, (2) Gegenprobe vom Tag, gespeicherter Preis um 1 Cent anders,
    (3) vor dem Tag gemessen, (4) nur ein Klick-Streifen."""
    seite = kopf_zeitraum._baue(tmp_path_factory.mktemp("gegenprobe_zeile"))
    wurzel = seite.parent
    state = wurzel / "data" / "state"
    alt = json.loads((state / "geraete_tco.json").read_text(encoding="utf-8"))
    vodafone = [b for b in alt["buendel"] if b["anbieter"] == "Vodafone"]
    saetze = [
        {
            **pos._satz("congstar", t, f"cs:{n}", 24, 15.0 + n, ""),
            "quelle_art": "klick" if n in KLICK else None,
            "beleg_status": "offen" if n in KLICK else None,
            "beleg_id": beleg(n + 1) if n in KLICK else "",
            "abgerufen_am": pos.GESTERN.isoformat() if n == 2 else pos.HEUTE,
        }
        for n, t in enumerate(TARIFE)
    ]
    (state / "geraete_tco.json").write_text(
        json.dumps(
            {"updated": pos.HEUTE, "buendel": [*saetze, *vodafone], "sim_only": []}
        ),
        encoding="utf-8",
    )
    schreibe(
        state / MANIFEST_NAME,
        baue_manifest(
            {f"belege-{pos.HEUTE}": [bildname("congstar", n + 1) for n in KLICK]},
            pos.TAG,
        ),
    )
    render_site(seite, wurzel / "data" / "reports")
    lager = BeautifulSoup(
        (seite / "data" / "geraete-buendel.html").read_text(encoding="utf-8"),
        "html.parser",
    )
    gesamt = {
        tarif: float(z["data-gesamt"])
        for z in lager.select(".gr-bnd[data-anbieter='congstar']")
        for tarif in TARIFE
        if z.select_one(".gr-bnd-tarif").get_text().startswith(tarif)
    }
    assert sorted(gesamt) == sorted(TARIFE), gesamt
    ids = {
        t: bilde_buendel_id("apple-iphone-17-pro-256gb-ohne-farbe", "congstar", t, 24)
        for t in TARIFE
    }
    proben = [
        abgeleitet(echt["congstar"], TARIFE[0], ids[TARIFE[0]], gesamt[TARIFE[0]]),
        abgeleitet(
            echt["congstar"], TARIFE[1], ids[TARIFE[1]], gesamt[TARIFE[1]] + 0.01
        ),
        abgeleitet(echt["congstar"], TARIFE[2], ids[TARIFE[2]], gesamt[TARIFE[2]]),
    ]
    ordner = state / "gegenprobe"
    ordner.mkdir()
    (ordner / f"{pos.HEUTE}.jsonl").write_text(
        "".join(json.dumps(p, ensure_ascii=False) + "\n" for p in proben),
        encoding="utf-8",
    )
    render_site(seite, wurzel / "data" / "reports")
    return seite


@pytest.fixture(scope="module")
def seite(site) -> BeautifulSoup:
    return BeautifulSoup(
        (site / "geraete.html").read_text(encoding="utf-8"), "html.parser"
    )


def test_die_seite_zeigt_das_gegenprobe_bild_direkt_beim_angebot(seite):
    li = pos._paare(seite)["congstar"]
    zeilen_ = li.select(".gr-beleg-zeile")
    ganz = [z for z in zeilen_ if z.select_one(".gr-beleg-zu:not(.gr-beleg-zu--teil)")]
    assert len(ganz) == 1, "nur Zeile 1 hat Gegenprobe vom selben Tag und Preis"
    titel = pos._text(ganz[0].summary)
    assert re.fullmatch(
        r"Beleg: Screenshot vom .+, \d\d:\d\d Uhr · Gegenprobe im Browser", titel
    ), titel
    zu = pos._text(ganz[0].select_one(".gr-beleg-zu"))
    assert zu.startswith("Gegenprobe im Browser: ")
    assert TARIFE[0] in zu and "24 Raten" in zu and "€" in zu
    assert "Bild zeigt Gerät, Speicher, Tarif, Raten, Preis" in zu
    assert "Quelle: " in zu
    assert (
        ganz[0]
        .select_one("img[data-src]")["data-src"]
        .startswith("https://github.com/")
    )
    assert ganz[0].select_one(".gr-ausschnitt"), "gleiche Optik wie der Klick-Beleg"


def test_ein_klick_streifen_steht_hinter_dem_vollstaendigen_bild_und_ist_benannt(seite):
    """Zeile 1 hat beide: das Gegenprobe-Bild zuerst, dahinter der Klick-Streifen, der
    nur den Preis zeigt und das sagt. Zeile 4 hat nur den Streifen (Prüferbefund PR
    226: er darf das vollständige Bild nicht verdrängen)."""
    zeilen_ = pos._paare(seite)["congstar"].select(".gr-beleg-zeile")
    zu = [pos._text(z.select_one(".gr-beleg-zu")) for z in zeilen_]
    assert [x.split(":")[0] for x in zu] == [
        "Gegenprobe im Browser",
        "Zuordnung über die Messung",
        "Zuordnung über die Messung",
    ]
    assert TARIFE[0] in zu[0] and TARIFE[0] in zu[1] and TARIFE[3] in zu[2]
    for text in zu[1:]:
        assert "Screenshot zeigt nur einen Teil der Auswahl: nur Preis" in text
        assert "Bild zeigt" not in text
    for z in zeilen_[1:]:
        assert z.select_one(".gr-beleg-zu--teil") is not None
        assert pos._text(z.summary).endswith("zeigt nur einen Teil")


def test_die_seite_zaehlt_nur_vollstaendige_belege_und_nennt_die_gruende(seite):
    quote = seite.select_one("#gr-zeilenquote").get_text(strip=True)
    assert "Preiszeilen mit vollständigem Screenshot" in quote
    assert re.search(r"congstar 1 von 4\b", quote), quote
    assert re.search(
        r"Teilbeleg, der Screenshot zeigt nur einen Teil.*congstar 1;", quote
    )
    gruende = seite.select_one("#gr-zeilenquote-gruende")
    assert gruende is not None and gruende.name == "details"
    zeilen_ = {
        li.b.get_text(strip=True): li.get_text(" ", strip=True)
        for li in gruende.select("li")
    }
    assert "1 Gegenprobe bestätigt den Preis nicht" in zeilen_["congstar"]
    assert "1 Messung ohne Screenshot" in zeilen_["congstar"]
    assert "1 Screenshot zeigt nur einen Teil der Auswahl" in zeilen_["congstar"]
    assert "zusammen" in zeilen_


def test_kein_bild_unter_einer_zeile_mit_anderem_preis_oder_tag(seite):
    """Zeile 2 (1 Cent Abweichung) und Zeile 3 (Messung von gestern) haben keinen
    Beleg-Aufklapper; das Bild von heute steht nur an Zeile 1."""
    li = pos._paare(seite)["congstar"]
    texte = " ".join(pos._text(z) for z in li.select(".gr-beleg-zu"))
    assert TARIFE[0] in texte
    assert TARIFE[1] not in texte and TARIFE[2] not in texte


@pytest.mark.browser
def test_gegenprobe_beleg_im_echten_chromium_sichtbar_und_aufklappbar(site, chromium):
    """Playwright (1440 und 390 px): der Beleg der Gegenprobe ist sichtbar, öffnet das
    Bild samt Zeile mit Herkunft und Quelle, nichts läuft über den Rand, die Konsole
    bleibt leer; die Gründe der Quote klappen auf."""
    handler = functools.partial(
        http.server.SimpleHTTPRequestHandler, directory=str(site)
    )
    httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    try:
        adresse = f"http://127.0.0.1:{httpd.server_address[1]}/geraete.html"
        for breite in (1440, 390):
            assert _pruefe_gegenprobe(chromium, adresse, breite) == [], breite
    finally:
        httpd.shutdown()


def _pruefe_gegenprobe(chromium, adresse: str, breite: int) -> list[str]:
    meldungen: list[str] = []
    ctx = chromium.new_context(viewport={"width": breite, "height": 900})
    try:
        ctx.route(
            "https://github.com/**",
            lambda r: r.fulfill(body=pos.PNG, content_type="image/png"),
        )
        s = ctx.new_page()
        s.on("console", lambda m: meldungen.append(m.text))
        s.on("pageerror", lambda e: meldungen.append(str(e)))
        s.goto(adresse, wait_until="domcontentloaded")
        kopf = s.locator(
            "#gr-bnd-gruppe .gr-beleg-zeile:not([hidden]) details > summary",
            has_text="Gegenprobe im Browser",
        ).first
        assert kopf.is_visible(), breite
        assert kopf.bounding_box()["height"] > 0
        kopf.click()
        offen = "#gr-bnd-gruppe .gr-belege--zeile[open] img"
        # Erst sichtbar, wenn das Bild geladen ist: vorher hat es 0 px Hoehe,
        # und is_visible() fiel in CI je nach Tempo mal so, mal so aus.
        s.wait_for_function(
            f"(() => {{ const i = document.querySelector('{offen}');"
            " return !!i && i.complete && i.naturalWidth > 0; })()"
        )
        assert s.locator(offen).is_visible(), breite
        zu = s.locator("#gr-bnd-gruppe .gr-belege--zeile[open] .gr-beleg-zu")
        assert zu.is_visible() and "Gegenprobe im Browser" in zu.inner_text()
        assert zu.locator("a").first.is_visible()
        assert s.evaluate("document.documentElement.scrollWidth") <= breite
        gruende = s.locator("#gr-zeilenquote-gruende > summary")
        assert gruende.is_visible()
        gruende.click()
        assert s.locator("#gr-zeilenquote-gruende li").first.is_visible()
        assert s.evaluate("document.documentElement.scrollWidth") <= breite
    finally:
        ctx.close()
    return meldungen
