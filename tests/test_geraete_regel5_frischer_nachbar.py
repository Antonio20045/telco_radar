"""Regel 5: ein veralteter Speicher-Nachbar sperrt nicht, wenn die Stufe frisch ist.

Abnahme 24.11.: o2 Galaxy S26 Ultra 1 TB fehlte auf der Seite, obwohl gemessen. Die
256-GB-Stufe hatte eine frische Farbe (black-bw) und zwei veraltete (cobalt-violet,
ohne-farbe); die veralteten reichten, das frische 1-TB-Bündel ohne Vortag in
Quarantäne 5 zu setzen.
Die Sätze sind die echten Zeilen des Messtags (``tests/fixtures/geraete``).
"""

from __future__ import annotations

import json
import re
from pathlib import Path

from telco_radar.analyze.geraete_pruefstatus import GUELTIG, QUARANTAENE, Kontext
from telco_radar.analyze.geraete_regeln import pruefe_bestand

FIXTURE = Path(__file__).parent / "fixtures/geraete/o2_s26_ultra_1tb_2411.json"
HEUTE = "2026-11-24"
GROSS = "samsung-galaxy-s26-ultra-1024gb-schwarz"
KLEIN_FRISCH = "samsung-galaxy-s26-ultra-256gb-black-bw"
KLEIN_ALT = (
    "samsung-galaxy-s26-ultra-256gb-cobalt-violet",
    "samsung-galaxy-s26-ultra-256gb-ohne-farbe",
)


def _speicher(sku: str) -> tuple[str, int | None]:
    treffer = re.search(r"-(\d+)gb-", sku)
    return ("samsung-galaxy-s26-ultra", int(treffer.group(1)) if treffer else None)


def _pruefe(saetze: list[dict]) -> dict[str, dict]:
    k = Kontext(
        heute=HEUTE,
        frisch=lambda abgerufen, heute, _herleitung="": abgerufen == heute,
        geraet_von=_speicher,
    )
    return {b: e.als_feld() for b, e in pruefe_bestand(saetze, k).items()}


def _echte_saetze() -> list[dict]:
    return json.loads(FIXTURE.read_text(encoding="utf-8"))


def _status(saetze: list[dict], sku: str) -> set[str]:
    felder = _pruefe(saetze)
    return {felder[s["id"]]["status"] for s in saetze if s["sku_id"] == sku}


def test_o2_1_tb_bleibt_neben_frischer_256er_stufe_gueltig():
    assert _status(_echte_saetze(), GROSS) == {GUELTIG}


def test_gegenprobe_ohne_frische_256er_stufe_bleibt_1_tb_in_quarantaene():
    """Nur veraltete Nachbarn: kein Vergleichspartner, fail-closed wie bisher."""
    saetze = [s for s in _echte_saetze() if s["sku_id"] != KLEIN_FRISCH]
    assert {s["sku_id"] for s in saetze} >= {GROSS, *KLEIN_ALT}
    assert _status(saetze, GROSS) == {QUARANTAENE}


def test_gegenprobe_frischer_falsch_billiger_1_tb_bleibt_in_quarantaene():
    """Der frische Nachbar wird weiter verglichen: 1 TB unter 256 GB ist verletzt."""
    saetze = _echte_saetze()
    for s in saetze:
        if s["sku_id"] == GROSS:
            s["geraet_monatsrate"] = 20.0
    assert _status(saetze, GROSS) == {QUARANTAENE}
