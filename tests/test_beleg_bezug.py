"""Belegbezug der Historie (23.11.2026): jede Zeile trägt ihren Beleg, ein zweiter Lauf
am selben Tag ersetzt die Zeile, nie ihren Beleg. Feste Daten, nie das heutige Datum."""

from __future__ import annotations

import json
from pathlib import Path

from telco_radar import beleg_bezug as bb
from telco_radar import tco_historie
from telco_radar.analyze.tco_store import TcoDB
from telco_radar.tco_model import Buendel

TAG = "2026-11-20"
ALT = Path("x") / "geraete_tco_historie.jsonl"


def _buendel(**kw) -> Buendel:
    werte = dict(
        sku_id="sku",
        anbieter="Telekom",
        tarif_name="MagentaMobil M",
        tarif_id="telekom:m",
        tarif_monatlich=50.0,
        geraet_zuzahlung=1.0,
        geraet_monatsrate=20.0,
        laufzeit_monate=24,
        tarif_bindung_monate=24,
        anschlusspreis=40.0,
        quelle_url="https://www.telekom.de/x",
        abgerufen_am=TAG,
        quelle_art="klick",
        beleg_id="a" * 64,
        beleg_status="offen",
        beleg_zeit="2026-11-20T09:15:30Z",
    )
    werte.update(kw)
    return Buendel(**werte)


def test_die_historienzeile_traegt_den_belegbezug_der_messung():
    zeile = TcoDB._historie_zeile(_buendel(), TAG, "4711-1")
    assert zeile["beleg_id"] == "a" * 64
    assert zeile["quelle_art"] == "klick"
    assert zeile["abgerufen_um"] == "2026-11-20T09:15:30Z"
    assert zeile["lauf_id"] == "4711-1"
    assert zeile["beleg_status"] == "offen"


def test_adapterzeile_ohne_bild_traegt_keine_leeren_belegfelder():
    """Ein fehlender Beleg steht nicht als leerer Wert, der nach Bild aussähe."""
    zeile = TcoDB._historie_zeile(
        _buendel(beleg_id="", beleg_zeit="", quelle_art="", beleg_status=""), TAG, "7-1"
    )
    assert "beleg_id" not in zeile and "abgerufen_um" not in zeile
    assert "quelle_art" not in zeile and zeile["lauf_id"] == "7-1"
    assert not bb.hat_bezug(zeile)


def test_lauf_kennung_aus_actions_oder_lokal():
    assert bb.lauf_kennung({"GITHUB_RUN_ID": "99", "GITHUB_RUN_ATTEMPT": "2"}) == "99-2"
    assert bb.lauf_kennung({"GITHUB_RUN_ID": "99"}) == "99-1"
    assert bb.lauf_kennung({}) == "lokal"


def _tag_zeilen(tmp_path) -> list[dict]:
    pfad = tco_historie.tagesdatei(tmp_path / "geraete_tco_historie.jsonl", TAG)
    return [json.loads(z) for z in pfad.read_text("utf-8").splitlines()]


def test_zweiter_lauf_am_selben_tag_ersetzt_die_zeile_aber_keinen_beleg(tmp_path):
    alt = tmp_path / "geraete_tco_historie.jsonl"
    erste = TcoDB._historie_zeile(_buendel(), TAG, "1-1")
    zweite = TcoDB._historie_zeile(
        _buendel(
            beleg_id="b" * 64, beleg_zeit="2026-11-20T14:00:00Z", geraet_monatsrate=21.0
        ),
        TAG,
        "2-1",
    )
    assert tco_historie.schreibe_tag(alt, TAG, [erste])
    assert tco_historie.schreibe_tag(alt, TAG, [zweite])
    (zeile,) = _tag_zeilen(tmp_path)
    assert zeile["beleg_id"] == "b" * 64 and zeile["geraet_monatsrate"] == 21.0
    (frueher,) = zeile["tages_belege"]
    assert frueher["beleg_id"] == "a" * 64
    assert frueher["abgerufen_um"] == "2026-11-20T09:15:30Z"
    assert frueher["lauf_id"] == "1-1"
    assert frueher["geraet_monatsrate"] == 20.0, "damals erfasster Preisbestandteil"


def test_dritter_lauf_haengt_beide_fruehere_an_und_wiederholung_ist_still(tmp_path):
    alt = tmp_path / "geraete_tco_historie.jsonl"
    zeilen = [
        TcoDB._historie_zeile(
            _buendel(beleg_id=c * 64, beleg_zeit=f"2026-11-20T0{i}:00:00Z"),
            TAG,
            f"{i}-1",
        )
        for i, c in enumerate("abc", start=1)
    ]
    for z in zeilen:
        tco_historie.schreibe_tag(alt, TAG, [z])
    tco_historie.schreibe_tag(alt, TAG, [zeilen[-1]])
    (zeile,) = _tag_zeilen(tmp_path)
    assert [e["beleg_id"][0] for e in zeile["tages_belege"]] == ["a", "b"]
    assert zeile["beleg_id"][0] == "c"


def test_altbestand_ohne_bezug_bleibt_unveraendert_und_wird_nie_aufgefuellt(tmp_path):
    alt = tmp_path / "geraete_tco_historie.jsonl"
    vorher = {"id": "b1", "datum": TAG, "tarif_monatlich": 50.0, "gesamt": 1000.0}
    tco_historie.schreibe_tag(alt, TAG, [vorher])
    neu = TcoDB._historie_zeile(_buendel(), TAG, "5-1")
    neu["id"] = "b1"
    tco_historie.schreibe_tag(alt, TAG, [neu])
    (zeile,) = _tag_zeilen(tmp_path)
    assert "tages_belege" not in zeile, "ein Altsatz ohne Beleg hinterlässt keinen"
    tco_historie.schreibe_tag(alt, TAG, [{"id": "b2", "datum": TAG, "gesamt": 1.0}])
    assert {z["id"] for z in _tag_zeilen(tmp_path)} == {"b1", "b2"}
    b2 = next(z for z in _tag_zeilen(tmp_path) if z["id"] == "b2")
    assert not any(k in b2 for k in bb.BEZUGSFELDER)


def test_der_store_haelt_zwei_belege_desselben_buendels_im_selben_lauf(tmp_path):
    db = TcoDB(tmp_path / "geraete_tco.json")
    neu, gesehen = db.upsert_buendel([_buendel()], TAG)
    assert (neu, len(gesehen)) == (1, 1), "Rückgabe: Zahl der neuen und die IDs"
    db.upsert_buendel([_buendel(beleg_id="d" * 64)], TAG)
    zeile = db._historie_pendente[next(iter(db._historie_pendente))]
    assert zeile["beleg_id"] == "d" * 64
    assert [e["beleg_id"] for e in zeile["tages_belege"]] == ["a" * 64]
