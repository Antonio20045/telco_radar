"""Die Preis-Tabelle als Bündel-Quelle der Hauptansicht (12.12.2026).

Die Hauptansicht las den alten Bestand der Klick-Methode; der
Tageslauf schreibt aber die Tabelle. Diese Tests halten fest, was der
Adapter (`geraete_tabelle`) leisten muss: Raten-Zeilen werden Bündel,
Einmalzahlung bleibt draußen, die Gesamtkosten der einen Regel
(`kosten_ueber`) treffen die Tabellen-Summe, Modell-Identität kommt
aus der Tabelle (Katalog-Treffer oder eigener Eintrag unter echtem
Namen), und ohne Tabelle gibt es eine benannte Lücke statt alter Werte.
"""

from __future__ import annotations

import csv
from pathlib import Path

from telco_radar.geraete_model import Geraet, Katalog
from telco_radar.report import geraete_messdatum, geraete_tabelle
from telco_radar.report.geraete_tco_view import _BUENDEL_FELDER, _aus_speicher
from telco_radar.tco_model import Buendel, kosten_ueber

SPALTEN = [
    "anbieter", "geraet", "speicher_gb", "farbe", "sku_id", "tarif_name",
    "tarif_id", "netz", "kundengruppe", "zahlweise", "laufzeit_monate",
    "tarif_bindung_monate", "tarif_monatlich", "tarif_listenpreis",
    "tarif_phasen", "geraet_zuzahlung", "geraet_monatsrate",
    "anschlusspreis", "gesamtkosten_eur", "zeitraum_monate",
    "monatlich_schnitt_eur", "luecke", "aktionen", "quelle_url",
    "abgerufen_am", "geraet_gesamtbetrag", "einmalzahlung_mit_tarif",
    "shop_einmal_summe", "shop_monat_summe",
]


def _zeile(**werte):
    zeile = {spalte: "" for spalte in SPALTEN}
    zeile.update(
        anbieter="Vodafone",
        geraet="iPhone 17",
        speicher_gb="256",
        farbe="schwarz",
        sku_id="iphone-17-256gb-schwarz",
        tarif_name="GigaMobil XS",
        tarif_id="vodafone-xs",
        kundengruppe="Standard",
        zahlweise="Raten 24 Monate",
        laufzeit_monate="24",
        tarif_monatlich="21.45",
        geraet_zuzahlung="99.90",
        geraet_monatsrate="20.00",
        anschlusspreis="0.00",
        quelle_url="https://www.vodafone.de/beispiel",
        abgerufen_am="2026-12-09",
    )
    zeile.update(werte)
    return zeile


def _wurzel(tmp_path: Path, zeilen) -> Path:
    ziel = tmp_path / "outputs" / "poc-daten"
    ziel.mkdir(parents=True)
    with (ziel / "tabelle-alle.csv").open("w", newline="", encoding="utf-8") as f:
        schreiber = csv.DictWriter(f, fieldnames=SPALTEN)
        schreiber.writeheader()
        schreiber.writerows(zeilen)
    return tmp_path


def _katalog() -> Katalog:
    return Katalog(
        geraete=[
            Geraet(hersteller="Apple", modell="iPhone 17", speicher=[256]),
            Geraet(
                hersteller="Fairphone",
                modell="6+",
                aliase=["Fairphone (Gen. 6+)"],
            ),
        ]
    )


def test_raten_werden_buendel_einmalzahlung_bleibt_draussen(tmp_path):
    wurzel = _wurzel(
        tmp_path,
        [
            _zeile(),
            _zeile(
                zahlweise="Einmalzahlung mit Tarif",
                laufzeit_monate="",
                geraet_monatsrate="0.00",
                geraet_zuzahlung="1063.00",
            ),
        ],
    )
    stand = geraete_tabelle.lies(wurzel, _katalog())
    assert stand.lesbar and stand.fehler == ""
    assert stand.updated == "2026-12-09"
    assert len(stand.buendel) == 1
    assert stand.buendel[0]["anbieter"] == "Vodafone"
    assert stand.buendel[0]["abgerufen_am"] == "2026-12-09"
    assert len(stand.eintraege) == 1
    assert stand.eintraege[0]["device_id"] == "apple-iphone-17"


def test_gesamtkosten_treffen_die_tabellen_summe(tmp_path):
    # Phasen über 36 Monate: 24 x 30,35 + 12 x 50,95 Tarif, Gerät
    # 1,00 + 36 x 10,00, Anschluss 0 - die eine Regel muss die Summe
    # der Tabelle treffen, nicht flach weiterrechnen.
    zeile = _zeile(
        zahlweise="Raten 36 Monate",
        laufzeit_monate="36",
        tarif_monatlich="30.35",
        tarif_phasen="Monat 1-24: 30.35; Monat 25-36: 50.95; Monat 37-offen: 51.95",
        geraet_zuzahlung="1.00",
        geraet_monatsrate="10.00",
        gesamtkosten_eur="1700.80",
        zeitraum_monate="36",
    )
    stand = geraete_tabelle.lies(_wurzel(tmp_path, [zeile]), _katalog())
    buendel = _aus_speicher(stand.buendel, Buendel, _BUENDEL_FELDER)
    assert len(buendel) == 1
    kosten = kosten_ueber(buendel[0])
    assert kosten.gesamt == 1700.80
    assert kosten.monate == 36


def test_luecken_zeile_bleibt_benannte_luecke(tmp_path):
    zeile = _zeile(anschlusspreis="", luecke="Anschlusspreis")
    stand = geraete_tabelle.lies(_wurzel(tmp_path, [zeile]), _katalog())
    assert len(stand.buendel) == 1
    buendel = _aus_speicher(stand.buendel, Buendel, _BUENDEL_FELDER)
    kosten = kosten_ueber(buendel[0])
    assert kosten.gesamt is None
    assert kosten.luecken


def test_young_und_aktion_und_zustand(tmp_path):
    zeile = _zeile(
        anbieter="o2",
        geraet="Samsung Galaxy S25 (gebraucht)",
        sku_id="samsung-galaxy-s25-gebraucht",
        tarif_name="O2 Mobile M",
        kundengruppe="young",
        aktionen=(
            "wechselbonus (50.00 EUR, eingerechnet: nein): "
            "Bei Rufnummernmitnahme"
        ),
    )
    stand = geraete_tabelle.lies(_wurzel(tmp_path, [zeile]), _katalog())
    satz = stand.buendel[0]
    assert satz["kundengruppe"] == "young"
    assert satz["zustand"] == "refurbished"
    assert satz["aktionen"][0]["art"] == "wechselbonus"
    assert satz["aktionen"][0]["eingerechnet"] is False
    assert satz["aktionen"][0]["quelle_url"] == zeile["quelle_url"]


def test_modell_ohne_katalog_steht_unter_echtem_namen(tmp_path):
    zeile = _zeile(
        geraet="Samsung Galaxy A17 5G",
        sku_id="samsung-galaxy-a17-5g-128gb",
        speicher_gb="128",
    )
    stand = geraete_tabelle.lies(_wurzel(tmp_path, [zeile]), _katalog())
    assert [g.device_id for g in stand.katalog_zusaetze] == [
        "samsung-galaxy-a17-5g"
    ]
    zusatz = stand.katalog_zusaetze[0]
    assert (zusatz.hersteller, zusatz.modell) == ("Samsung", "Galaxy A17 5G")
    assert zusatz.speicher == [128]
    assert stand.eintraege[0]["device_id"] == "samsung-galaxy-a17-5g"


def test_katalog_alias_trifft(tmp_path):
    zeilen = [
        _zeile(geraet="Fairphone (Gen. 6+)", sku_id="fairphone-gen-6-plus"),
        _zeile(geraet="Fairphone 6+", sku_id="fairphone-6-plus"),
    ]
    stand = geraete_tabelle.lies(_wurzel(tmp_path, zeilen), _katalog())
    ids = {e["sku_id"]: e["device_id"] for e in stand.eintraege}
    # Beide Schreibweisen stehen im Katalog (Name und Alias) - sie
    # treffen denselben Eintrag, ohne dass der Adapter rät.
    assert ids["fairphone-gen-6-plus"] == "fairphone-6"
    assert ids["fairphone-6-plus"] == "fairphone-6"
    assert stand.katalog_zusaetze == []


def test_ohne_tabelle_benannte_luecke_statt_alter_werte(tmp_path):
    stand = geraete_tabelle.lies(tmp_path, _katalog())
    assert not stand.lesbar
    assert stand.buendel == [] and stand.eintraege == []
    assert "nicht gelesen" in stand.fehler


def test_messdatum_aus_der_tabelle_und_1und1_benannt(tmp_path):
    zeilen = [
        _zeile(),
        _zeile(
            anbieter="Telekom",
            tarif_name="MagentaMobil XS",
            sku_id="iphone-17-256gb-telekom",
        ),
    ]
    stand = geraete_tabelle.lies(_wurzel(tmp_path, zeilen), _katalog())
    karten = [
        {"anbieter": b["anbieter"], "abgerufen_am": b["abgerufen_am"]}
        for b in stand.buendel
    ]
    messdatum = geraete_messdatum.je_anbieter(karten, "2026-12-09")
    saetze = {z["name"]: z["satz"] for z in messdatum["zeilen"]}
    assert saetze["Vodafone"] == "Vodafone: zuletzt gemessen am 09.12.2026"
    assert saetze["Telekom"] == "Telekom: zuletzt gemessen am 09.12.2026"
    assert saetze["1&1"] == "1&1: Messdatum unbekannt"
