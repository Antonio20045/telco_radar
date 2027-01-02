"""Die Kurve eines Geräts zeigt jeden Tag, an dem der Preislauf gemessen hat.

Vom 12.12.2026 bis 01.01.2027 bewahrte niemand die Tagespreise auf: Jede Kurve
sprang vom 11.12. auf heute, und neue Geräte hatten nie eine.
"""

from __future__ import annotations

import json

from bs4 import BeautifulSoup
from tabelle_testbestand import schreibe_tabelle
from tarifleiter_testbestand import leiter_saetze

from telco_radar.geraete_config import QuellenConfig
from telco_radar.geraete_model import Katalog
from telco_radar.report import geraete_view

SKU = "neues-geraet-256gb-schwarz"
TAG_1, TAG_2, HEUTE = "2026-12-22", "2026-12-23", "2026-12-30"


def _angebot(tag, rate, tarif_id="shop-vf"):
    """Zuzahlung 1 € und 24 Monate zu 50 € Tarif plus Geräterate."""
    return {
        "sku_id": SKU,
        "anbieter": "Vodafone",
        "tarif_name": "Tarif 40 GB",
        "tarif_id": tarif_id,
        "tarif_monatlich": 50.0,
        "geraet_monatsrate": rate,
        "geraet_zuzahlung": 1.0,
        "anschlusspreis": 0.0,
        "laufzeit_monate": 24,
        "quelle_url": "https://example.de/angebot",
        "abgerufen_am": tag,
    }


def _seite(wurzel, je_tag, heute):
    """Die Geräteseite aus den Tabellen früherer Tage und der von heute."""
    state = wurzel / "data" / "state"
    state.mkdir(parents=True)
    (state / "tarife.jsonl").write_text(
        "\n".join(map(json.dumps, leiter_saetze(HEUTE))), encoding="utf-8"
    )
    namen = {SKU: ("Neues Gerät", 256, "schwarz")}
    verlauf = wurzel / "outputs" / "poc-daten" / "verlauf"
    verlauf.mkdir(parents=True)
    for tag, angebote in je_tag.items():
        schreibe_tabelle(wurzel, angebote, namen).rename(verlauf / f"{tag}.csv")
    schreibe_tabelle(wurzel, heute, namen)
    return geraete_view.aufbereiten(
        state, QuellenConfig(), Katalog(geraete=[]), heute=HEUTE
    )


def _kurve(seite):
    """{Messtag: Gesamtkosten, die ein Klick auf den Punkt nennt}."""
    [paar] = [
        p
        for p in seite["zeitreihe"]["paare"]
        if (p["band"], p["laufzeit"]) == ("m", 24)
    ]
    punkte = BeautifulSoup(paar["svg_breit"], "html.parser").select(".gr-zr-punkt")
    wege = BeautifulSoup(paar["rechenweg_html"], "html.parser")
    return {
        p["data-m"]: wege.select_one(
            f"template[data-m='{p['data-m']}'] .gr-zr-rsumme b"
        ).string
        for p in punkte
    }


def test_kurve_zeigt_jeden_gemessenen_tag_mit_seinem_preis(tmp_path):
    """Vom 24. bis 29.12. lief nichts: Diese Tage bekommen keinen Punkt."""
    seite = _seite(
        tmp_path,
        {TAG_1: [_angebot(TAG_1, 20.0)], TAG_2: [_angebot(TAG_2, 30.0)]},
        [_angebot(HEUTE, 25.0)],
    )
    assert _kurve(seite) == {
        TAG_1: "1.681,00 €",
        TAG_2: "1.921,00 €",
        HEUTE: "1.801,00 €",
    }


def test_wechselt_der_shop_die_tarif_id_bleibt_die_kurve_ganz(tmp_path):
    seite = _seite(
        tmp_path,
        {TAG_1: [_angebot(TAG_1, 20.0, "shop-alt")]},
        [_angebot(HEUTE, 25.0, "shop-neu")],
    )
    assert _kurve(seite) == {TAG_1: "1.681,00 €", HEUTE: "1.801,00 €"}


def test_abgelaufene_aktion_nimmt_der_kurve_keinen_frueheren_preis(tmp_path):
    aktion = {
        "art": "tarifrabatt",
        "betrag": 10.0,
        "eingerechnet": True,
        "bedingung": "im Dezember",
        "gueltig_bis": TAG_2,
    }
    seite = _seite(
        tmp_path,
        {TAG_1: [_angebot(TAG_1, 20.0) | {"aktionen": [aktion]}]},
        [_angebot(HEUTE, 25.0)],
    )
    assert _kurve(seite) == {TAG_1: "1.681,00 €", HEUTE: "1.801,00 €"}


def test_eingestellter_tarif_zaehlt_nicht_zum_heutigen_angebot(tmp_path):
    frueher = _angebot(TAG_1, 20.0, "shop-alt") | {"tarif_name": "Tarif 85 GB"}
    seite = _seite(tmp_path, {TAG_1: [frueher]}, [_angebot(HEUTE, 25.0)])
    [modell] = seite["tco"]["modelle"]
    ohne = _seite(tmp_path / "ohne", {}, [_angebot(HEUTE, 25.0)])
    assert modell["stufen"] == ohne["tco"]["modelle"][0]["stufen"]


def test_nicht_neu_gelesener_preis_wird_keine_messung_des_naechsten_tags(tmp_path):
    """Steht ein Anbieter auf altem Stand, trägt seine Zeile das alte Datum."""
    alt = _angebot(TAG_1, 20.0)
    seite = _seite(tmp_path, {TAG_1: [alt], TAG_2: [alt]}, [_angebot(HEUTE, 25.0)])
    assert _kurve(seite) == {TAG_1: "1.681,00 €", HEUTE: "1.801,00 €"}


def test_unlesbarer_messtag_wird_genannt_und_kostet_nur_sich_selbst(tmp_path):
    seite = _seite(
        tmp_path,
        {TAG_1: [_angebot(TAG_1, 20.0)], TAG_2: []},
        [_angebot(HEUTE, 25.0)],
    )
    assert _kurve(seite) == {TAG_1: "1.681,00 €", HEUTE: "1.801,00 €"}
    assert [TAG_2 in a.grund for a in seite["ausfaelle"]] == [True]
