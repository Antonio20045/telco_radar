"""Der volle Gerätelauf schreibt ``nachholen`` in den Bestand (Befund 22.11.2026).

Gegen den alten Stand fachlich rot: ``geraete_tco.json`` kannte kein Feld ``nachholen``;
ein Ersatztermin sah nur ``updated == heute`` und maß o2 nicht nach. Nutzt nur Module,
die es vorher schon gab. Ohne Netz: ``hole`` antwortet auf alles mit 404.
"""

from __future__ import annotations

import json
import shutil
from pathlib import Path

import pytest
from bestand_pfad import WURZEL, ZUSTAND

from telco_radar import geraete_pipeline, geraete_tarifwelt
from telco_radar.analyze.tco_store import TcoDB
from telco_radar.tco_model import Buendel

HEUTE = "2026-11-22"
PFLICHT = ["Telekom", "Vodafone", "o2", "1&1", "congstar"]
O2 = """anbieter:
  - name: o2
    typ: netzbetreiber
    methode: o2_katalog
    basis_url: https://www.o2online.de
    rate_limit_sekunden: 0
    einstiege:
      - {url: "https://www.o2online.de/k", label: x, kind: buendel}
"""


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


def _wurzel(tmp_path: Path, anbieter: tuple[str, ...]) -> Path:
    root = tmp_path / "repo"
    (root / "config").mkdir(parents=True)
    for name in ("geraete_katalog.yaml", "farben.yaml", "geraete_abdeckung.yaml"):
        shutil.copy(WURZEL / "config" / name, root / "config" / name)
    (root / "config" / "geraete_quellen.yaml").write_text(O2, encoding="utf-8")
    zustand = root / "data" / "state"
    zustand.mkdir(parents=True)
    shutil.copy(ZUSTAND / "tarife.jsonl", zustand / "tarife.jsonl")
    tco = TcoDB(zustand / "geraete_tco.json")
    tco.upsert_buendel([_buendel(a) for a in anbieter], HEUTE)
    tco.save(HEUTE)
    return root


@pytest.fixture(autouse=True)
def _ohne_tarifwelt(monkeypatch):
    monkeypatch.delenv("TELCO_KLICK_ERGEBNISSE", raising=False)
    monkeypatch.setattr(geraete_tarifwelt, "stufe", lambda *a, **k: {"status": "aus"})


def _lauf(root: Path) -> dict:
    return geraete_pipeline.run_geraete_stage(
        root, {}, HEUTE, hole=lambda *a, **k: (404, "")
    )


def _tco(root: Path) -> dict:
    return json.loads((root / "data/state/geraete_tco.json").read_text("utf-8"))


def test_voller_lauf_nennt_o2_in_nachholen_wenn_o2_nichts_lieferte(tmp_path):
    root = _wurzel(tmp_path, ("Telekom", "Vodafone", "1&1", "congstar"))
    _lauf(root)
    assert _tco(root)["nachholen"] == ["o2"]


def test_gegenprobe_voller_tag_voller_lauf_nachholen_leer(tmp_path):
    root = _wurzel(tmp_path, tuple(PFLICHT))
    _lauf(root)
    assert _tco(root)["nachholen"] == []
