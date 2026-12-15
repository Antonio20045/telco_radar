"""o2-Farben ohne Deckel: jede angebotene Farbe wird gelesen.

Früher las die Vertiefung Farben nur für fehlende Katalogstufen und
höchstens zwölf je Lauf. Lauf #13 (15.12.2026) zeigte die Folge: Eine
Farbe, die der Shop anbietet, stand nur als einzelne Katalogzeile in
der Tabelle und verschwand ohne Ausgang, als die Vorgabe-Farbe
wechselte. Gewolltes Verhalten jetzt: alle Farben x Speicher x
Ratenzahlen, unabhängig von Reihenfolge und Katalogstufen; belegte
Lücken bleiben Sache des Wächters (`mit_katalogstufen`).
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from telco_radar.collect.geraete import buendel_prioritaet as bp
from telco_radar.collect.geraete.o2_folgeseiten import varianten_antworten

CONFIG = {
    "belegte_luecken": [
        {"anbieter": "o2", "modelle": ["google-pixel-11"],
         "speicher": ["512gb"], "bis": "2026-12-07"},
        {"anbieter": "Telekom", "modelle": ["apple-iphone-air"],
         "speicher": ["512gb"], "bis": "2026-12-07"},
    ]
}


def _opt(name, uri, selected=False):
    return {"displayValue": name, "selected": selected,
            "selectCall": {"link": {"uri": uri}}}


def _seiten():
    """S26-Ultra-Fall: 1 TB nur in Black, Startseite Cobalt Violet."""
    namen = ["Black", "Cobalt Violet", "Sky Blue", "White"]
    seiten = {}
    for farbe in namen:
        stufen = [256, 512, 1024] if farbe == "Black" else [256, 512]
        seiten[farbe] = {"hardware": {
            "colorOptions": [_opt(n, n, n == "Cobalt Violet") for n in namen],
            "storageOptions": [
                _opt(f"{g} GB", f"{farbe}/{g}", g == 256) for g in stufen],
            "paymentOptions": [
                _opt("36 Monate", f"{farbe}/36", True),
                _opt("24 Monate", f"{farbe}/24"),
            ],
        }}
        for g in stufen:
            seiten[f"{farbe}/{g}"] = seiten[farbe]
    return seiten


def test_stufe_in_anderer_farbe_wird_immer_erreicht():
    seiten = _seiten()
    start = seiten["Cobalt Violet"]

    def folge(seite, art):
        out = []
        for o in seite["hardware"][art]:
            if o.get("selected"):
                continue
            uri = o["selectCall"]["link"]["uri"]
            out.append((seiten.get(uri, seite), uri))
        return out

    z = {}
    antworten = varianten_antworten(start, "Cobalt Violet", folge, z)
    adressen = [u for _, u in antworten]
    assert "Black/1024" in adressen
    assert z["farbseiten"] == 3
    # Jede Farbe steht mit ihren Stufen in den Antworten.
    for farbe in ("Black", "Cobalt Violet", "Sky Blue", "White"):
        assert farbe in adressen


@pytest.fixture(autouse=True)
def _config(monkeypatch):
    monkeypatch.setattr(bp, "_abdeckung", lambda: CONFIG)


def test_belegte_luecke_nimmt_die_stufe_aus_der_erwartung():
    katalog = SimpleNamespace(
        nach_id=lambda gid: SimpleNamespace(speicher=[256, 512, 1024]))
    (satz,) = bp.mit_katalogstufen(
        [{"device_id": "google-pixel-11"}], katalog, "o2", "2026-11-24")
    assert satz["katalog_speicher"] == [256, 1024]
    (satz,) = bp.mit_katalogstufen(
        [{"device_id": "apple-iphone-air"}], katalog, "o2", "2026-11-24")
    assert satz["katalog_speicher"] == [256, 512, 1024]


def test_zeitvermerke_nennen_young_frist():
    assert bp.zeitvermerke({"young_frist": 5}, "https://x") == [
        "https://x: Young: 5 Geraete (Frist)"
    ]
    assert bp.zeitvermerke({}, "https://x") == []
