"""Was von der 1&1-Flex-Ansicht bleibt, seit die Hauptansicht die Tabelle liest.

Gelöscht am 12.12.2026 (8 Tests: Fix/Flex-Karten, Nachraten-Rechnung,
Delta, Export-Spalten nur mit Flex, 1&1-Zeile, Flex-Zeile, Siegersatz
mit Flex): 1&1 ist nicht unter den sechs Anbietern der neuen Lösung
(Telekom, Vodafone, o2, MediaMarkt, Saturn, congstar) und steht
hinter einer Cloudflare-Prüfung; die Preis-Tabelle enthält keine
1&1-Zeilen und keine Spalten für Bündelmonatspreis
(`buendel_monatlich`), Nachraten (`nachraten_monate`/`nachrate`) oder
Tarif danach (`tarif_danach`). Das Flex-Verhalten stammt aus der
alten Klick-Methode und wird nicht mehr gewollt.

Geblieben: der Export ohne Flex, der Rechenweg einer Flex-Messung
(direkte Einheit, keine Tabellenzeile) und der Siegersatz ohne Flex
mit Durchschnitt - das Ø ist anbieterunabhängig gewollt, sein
Vehikel ist jetzt congstar statt 1&1-Fix.
"""

from __future__ import annotations

import csv
import io
import json
import re

import pytest
import test_laufzeit_vergleich as lv
from test_laufzeit_vergleich import (
    GESTERN,
    HEUTE,
    SKU,
    ansicht,
    bestand,
)

from telco_radar.report import geraete_export, geraete_rechenweg
from telco_radar.tco_model import buendel_id

TARIF = "All-Net-Flat S"


def _vertrag_36(rate: float, **flex) -> dict:
    flexion = bool(flex)
    return {
        "id": buendel_id(SKU, "1&1", TARIF, 36, flex.get("nachraten_monate")),
        "sku_id": SKU,
        "anbieter": "1&1",
        "tarif_name": TARIF,
        "tarif_id": "11:s",
        "tarif_id_guete": "hoch",
        "buendel_monatlich": round(rate + 10.99, 2),
        "geraet_zuzahlung": 0.0,
        "laufzeit_monate": 36,
        "anschlusspreis": 39.9,
        "zustand": "neu",
        "rabatte": [],
        "quelle_url": f"https://example.de/1und1/36{'-flex' if flexion else ''}",
        "abgerufen_am": HEUTE,
        "first_seen": GESTERN,
        "last_verified": HEUTE,
        **flex,
    }


FLEX = {"nachraten_monate": 12, "nachrate": 18.0}


@pytest.fixture(scope="module")
def g(tmp_path_factory):
    saetze = [*bestand(), _vertrag_36(24.0), _vertrag_36(18.0, **FLEX)]
    return ansicht(tmp_path_factory.mktemp("flex"), saetze)


def _export(g, tmp_path) -> list[dict]:
    info = geraete_export.schreibe_exporte(
        tmp_path, [], [], None, tco=g["tco"]["export"]
    )
    text = (tmp_path / info["tco"]["datei"]).read_text(encoding="utf-8-sig")
    return list(csv.DictReader(io.StringIO(text), delimiter=";"))


def test_export_ohne_flex_bleibt_wie_er_war(tmp_path):
    ohne = ansicht(tmp_path, bestand())
    (tmp_path / "x").mkdir()
    kopf = _export(ohne, tmp_path / "x")[0].keys()

    assert list(kopf) == geraete_export.SPALTEN_TCO


def _messung(rate_satz: dict) -> dict:
    stand = {k: rate_satz[k] for k in ("sku_id", "anbieter", "tarif_name")}
    satz = {**rate_satz, "datum": HEUTE}
    return {"satz": satz, "stand": stand}


def test_rechenweg_der_zeitreihe_zerlegt_wie_die_karte_und_geht_auf(g):
    flex = _vertrag_36(18.0, **FLEX)

    r = geraete_rechenweg._rechung(_messung(flex))

    assert [(p["label"], p["anzahl"], p["betrag"]) for p in r["posten"]] == [
        ("Gerätezuzahlung", None, 0.0),
        ("Anschlusspreis", None, 39.9),
        ("Bündelpreis (Tarif und Gerät zusammen)", 36, 1043.64),
        ("Raten danach", 12, 216.0),
    ]
    assert round(sum(p["betrag"] for p in r["posten"]), 2) == r["gesamt"] == 1299.54
    html = geraete_rechenweg._rechung_html("1&1", _messung(flex))
    assert (
        "12 × 18,00 €" in html and "Kosten über 36 Monate und 12 Raten danach" in html
    )
    assert json.dumps(r)


def _text(html: str) -> str:
    return " ".join(re.sub(r"<[^>]+>", " ", html or "").split())


def test_siegersatz_ohne_flex_behaelt_den_durchschnitt(tmp_path_factory):
    g = ansicht(tmp_path_factory.mktemp("fix"), bestand())

    satz = _text(lv._paar(g, 36)["antwort_html"])

    assert "1.477,00 € Kosten über 36 Monate, Ø 41,03 €/Monat" in satz
