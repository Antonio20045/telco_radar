"""Prüfer PR #233: Fix/Flex-ID aus einem Satz, kein Ø bei Flex, Ratenwort 36 + 12."""

from __future__ import annotations

import json
from pathlib import Path

from telco_radar import angebot_ende
from telco_radar.analyze import geraete_abnahme
from telco_radar.report import (
    geraete_antwort,
    geraete_export,
    geraete_laufzeit,
    geraete_view,
    html,
)
from telco_radar.report import geraete_preisbeleg as pb
from telco_radar.tco_model import TCO_HORIZONT, Buendel

SKU = "apple-iphone-17-256gb-schwarz"
TARIF = "All-Net-Flat M"
GESTERN, HEUTE = "2026-11-22", "2026-11-23"
FLEX = {"nachraten_monate": 12, "nachrate": 20.0}


def _b(**kw) -> Buendel:
    return Buendel(
        sku_id=SKU,
        anbieter="1&1",
        tarif_name=TARIF,
        laufzeit_monate=36,
        buendel_monatlich=34.99,
        **kw,
    )


ID_FIX, ID_FLEX = _b().id, _b(**FLEX).id


def _satz(**kw) -> dict:
    return {
        "anbieter": "1&1",
        "sku_id": SKU,
        "tarif_name": TARIF,
        "laufzeit_monate": 36,
        "buendel_monatlich": 34.99,
        "abgerufen_am": GESTERN,
        **kw,
    }


def test_ids_verschieden():
    assert ID_FIX != ID_FLEX and ID_FLEX.endswith("--36m-flex12")


def test_angebot_ende_flex_altert_nicht_wenn_flex_gelesen():
    roh = [_satz(**FLEX, abgerufen_am=HEUTE, angebot_vollstaendig=True)]
    bestand = [{**_satz(), "id": ID_FIX}, {**_satz(**FLEX), "id": ID_FLEX}]
    angebot_ende.markiere(bestand, angebot_ende.lesungen(roh), HEUTE)
    assert angebot_ende.FELD in bestand[0]
    assert angebot_ende.FELD not in bestand[1]


def test_angebot_ende_tarif_mit_leerzeichen_wie_bestand():
    """Vorher: tarif_name gestrippt; jetzt roh. Die Bestands-ID kommt aus Buendel."""
    roh = [
        _satz(tarif_name=f" {TARIF} ", abgerufen_am=HEUTE, angebot_vollstaendig=True)
    ]
    bestand = [{**_satz(), "id": ID_FIX}]
    assert angebot_ende.markiere(bestand, angebot_ende.lesungen(roh), HEUTE) == 0


def test_preisbeleg_beide_reihenfolgen(tmp_path: Path):
    fix = {**_satz(), "id": ID_FIX, "quelle_url": "https://x.de/fix"}
    flex = {**_satz(**FLEX), "id": ID_FLEX, "quelle_url": "https://x.de/flex"}
    for folge in ([fix, flex], [flex, fix]):
        (tmp_path / "geraete_tco.json").write_text(json.dumps({"buendel": folge}))
        belege = pb.Preisbelege(tmp_path, None, lambda _k: None)
        assert belege.satz(ID_FIX)["quelle_url"] == "https://x.de/fix"
        assert belege.satz(ID_FLEX)["quelle_url"] == "https://x.de/flex"


def test_abnahme_laufzeit_zaehlt_flex_als_getrennt():
    """Zweite Stelle, die das Laufzeit-Segment der ID ohne Nachraten bildet."""
    saetze = [{**_satz(), "id": ID_FIX}, {**_satz(**FLEX), "id": ID_FLEX}]
    punkt = geraete_abnahme._laufzeit(saetze)
    assert punkt.zahl == 100, punkt.grund


def _karte(anbieter: str, gesamt: float, monat: float, **kw) -> dict:
    return {
        "anbieter": anbieter,
        "gesamt": gesamt,
        "schnitt_monat": monat,
        "zustand": "neu",
        "vergleichbar": True,
        "belastbar": True,
        "naeherung": False,
        "delta": None,
        "delta_kurz": None,
        "band": "m",
        "eigen": False,
        "leitzahl_monate": TCO_HORIZONT,
        "delta_zustand": None,
        "laufzeit": TCO_HORIZONT,
        "raten_laufzeit": TCO_HORIZONT,
        "frisch": True,
        "quelle_url": f"https://x.de/{anbieter}",
        "sku_id": "s",
        "tarif": "T",
        **kw,
    }


def test_schnitt_flex_leer_fix_unveraendert_auch_null():
    assert (
        geraete_laufzeit.schnitt_anzeige(_karte("1&1", 900, 37.5, nachraten=12)) is None
    )
    assert geraete_laufzeit.schnitt_anzeige(_karte("o2", 900, 37.5)) == 37.5
    assert geraete_laufzeit.schnitt_anzeige(_karte("o2", 0.0, 0.0)) == 0.0
    assert geraete_laufzeit.schnitt_anzeige(_karte("o2", 900, None)) is None


def test_filter_schnitt_gleich_definition():
    env = html._env()
    flex = _karte("1&1", 900, 37.5, nachraten=12)
    fix = _karte("o2", 900, 37.5)
    t = env.from_string("{{ (k | schnitt) is none }}|{{ k | schnitt }}")
    assert t.render(k=flex) == "True|None"
    assert t.render(k=fix) == "False|37.5"


def test_tafel_und_export_gleich_bei_flex_und_fix():
    flex = _karte("1&1", 900.0, 37.5, nachraten=12)
    fix = _karte("o2", 960.0, 40.0)
    zeile_flex = geraete_view._tco_spalte({"karten": [flex, fix], "referenz": None})
    zeile_fix = geraete_view._tco_spalte({"karten": [fix], "referenz": None})
    assert zeile_flex["tco_ab"] == 900.0 and zeile_flex["tco_monat"] is None
    assert zeile_flex["tco_monat_grund"]
    assert zeile_fix["tco_monat"] == 40.0 and zeile_fix["tco_monat_grund"] is None
    text, _ = geraete_export.modell_tco_csv(
        [{"modell": "A", **zeile_flex}, {"modell": "B", **zeile_fix}]
    )
    zeilen = [z.split(";") for z in text.strip().splitlines()[1:]]
    kopf = text.splitlines()[0].lstrip("﻿").split(";")
    i_monat, i_status = kopf.index("Ø EUR/Monat"), kopf.index("Status")
    a = next(z for z in zeilen if z[1] == "A")
    b = next(z for z in zeilen if z[1] == "B")
    assert a[i_monat] == "" and zeile_flex["tco_monat_grund"] in a[i_status]
    assert b[i_monat] == "40,00"


def test_siegersatz_ohne_schnitt_bei_flex_mit_bei_fix():
    modell = {"titel": "Apple iPhone 17", "speicher": 256}
    flex = _karte("1&1", 900.0, 37.5, nachraten=12, leitzahl_monate=36)
    fix = _karte("o2", 960.0, 40.0)
    s_flex = geraete_antwort._antwort_html(modell, "m", [flex], {"label": "M"})
    s_fix = geraete_antwort._antwort_html(modell, "m", [fix], {"label": "M"})
    assert "Ø" not in s_flex
    assert "Ø <b class='gr-zr-zahl'>40,00 €/Monat</b>" in s_fix


def test_ratenwort():
    k = {"raten_laufzeit": 36, "buendel_monatlich": 34.99, "nachraten": 12}
    assert geraete_laufzeit.raten_text(k) == "36 + 12 Monatsraten"
    assert geraete_laufzeit.raten_text({"raten_laufzeit": 24}) == "24 Raten"
    assert (
        geraete_laufzeit.monatsangabe_zusatz(36, 34.99, 12)
        == " mit 36 + 12 Monatsraten"
    )
    assert geraete_laufzeit.monatsangabe_zusatz(36, 34.99) == " mit 36 Monatsraten"


def test_feld_schnitt_anzeige_wird_bei_leerem_preis_mitgeleert():
    """setze_ansicht schreibt k['schnitt_anzeige'] als zweite Kopie der Zahl; leert
    preis_anzeige den Preis, darf die Kopie keinen alten Betrag behalten."""
    from telco_radar.report.geraete_preisstand import anzeige as preis_anzeige

    k = _karte("o2", 960.0, 40.0, abgerufen_am="2026-11-20")
    k["nicht_mehr_im_angebot"] = True
    geraete_laufzeit.setze_ansicht([k])
    gezeigt = preis_anzeige(k)
    assert gezeigt["schnitt_monat"] is None
    assert gezeigt.get("schnitt_anzeige") is None, gezeigt.get("schnitt_anzeige")
