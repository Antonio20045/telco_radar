"""Nachholen am selben Tag: ``nachholen`` im Bestand und der Anbieterfilter ``--nur``.

Befund 22.11.2026: o2 maß in der Nacht 0 Zeilen (Wartung); die Ersatztermine maßen nicht
nach, weil der Wächter nur ``updated`` verglich und ``TcoDB.save`` es bei jedem Lauf
setzt. Ohne Netz und ohne Uhr: ``hole`` ist ein Ersatz, der Tag ein fester Text.
"""

from __future__ import annotations

import json
from datetime import datetime

from bestand_pfad import WURZEL

from telco_radar.analyze.tco_store import TcoDB
from telco_radar.geraete_config import lade_quellen
from telco_radar.tco_model import Buendel

HEUTE = "2026-11-22"


def test_bestand_schreibt_und_liest_nachholen(tmp_path):
    tco = TcoDB(tmp_path / "geraete_tco.json")
    tco.upsert_buendel([_buendel("o2")], HEUTE)
    tco.nachholen = ["o2"]
    tco.save(HEUTE)
    assert json.loads((tmp_path / "geraete_tco.json").read_text("utf-8"))[
        "nachholen"
    ] == ["o2"]
    assert TcoDB(tmp_path / "geraete_tco.json").nachholen == ["o2"]


def test_leere_liste_wird_geschrieben_nicht_weggelassen(tmp_path):
    tco = TcoDB(tmp_path / "geraete_tco.json")
    tco.upsert_buendel([_buendel("o2")], HEUTE)
    tco.nachholen = []
    tco.save(HEUTE)
    assert (
        json.loads((tmp_path / "geraete_tco.json").read_text("utf-8"))["nachholen"]
        == []
    )


def test_nicht_bestimmt_fehlt_im_bestand(tmp_path):
    tco = TcoDB(tmp_path / "geraete_tco.json")
    tco.upsert_buendel([_buendel("o2")], HEUTE)
    tco.save(HEUTE)
    assert "nachholen" not in json.loads(
        (tmp_path / "geraete_tco.json").read_text("utf-8")
    )


def _buendel(anbieter: str) -> Buendel:
    return Buendel(
        sku_id="apple-iphone-17-256gb-schwarz",
        anbieter=anbieter,
        tarif_name="Tarif M",
        tarif_id=f"{anbieter}:tarif-m",
        tarif_monatlich=30.0,
        geraet_zuzahlung=1.0,
        geraet_monatsrate=20.0,
        laufzeit_monate=24,
        quelle_url="https://example.test/x",
        abgerufen_am=HEUTE,
    )


def test_soll_zaehlt_mit_nur_nur_die_genannten_zeilen():
    from datetime import UTC

    from telco_radar import geraete_soll
    from telco_radar.collect.geraete import laufuhr

    abgerufen: list[str] = []

    def hole(url, *a, **k):
        abgerufen.append(url)
        return (404, "")

    soll = geraete_soll.zaehle_alle(
        lade_quellen(WURZEL),
        hole,
        laufuhr(datetime(2026, 11, 22, 9, tzinfo=UTC)),
        None,
        lambda: 1e6,
        10.0,
        ("o2",),
    )
    assert set(soll) == {"o2"}
    assert all("o2online.de" in u for u in abgerufen)
