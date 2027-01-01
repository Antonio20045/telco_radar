"""Abnahme der Geräteseite ohne Netz: Stichprobe, Goldliste, Stand (Datenkonzept 11)."""

from __future__ import annotations

import sys
from pathlib import Path


from telco_radar.analyze.geraete_pruefstatus import satz_zaehlt
from telco_radar.report import geraete_notbremse as notbremse
from telco_radar.tco_model import buendel_id

WURZEL = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(WURZEL / "scripts"))
TAG = "2026-10-07"
ABGELAUFEN = {
    "art": "geraeterabatt",
    "bedingung": "Online-Rabatt",
    "quelle_url": "https://example.invalid/aktion",
    "betrag": 50.0,
    "eingerechnet": True,
    "gueltig_bis": "2026-10-01",
}


def _satz(
    anbieter: str = "o2",
    sku: str = "apple-iphone-17-pro-256gb-silber",
    tarif: str = "Tarif S",
    laufzeit: int | None = 24,
    **mehr: object,
) -> dict:
    return {
        "id": buendel_id(sku, anbieter, tarif, laufzeit),
        "sku_id": sku,
        "anbieter": anbieter,
        "tarif_name": tarif,
        "laufzeit_monate": laufzeit,
        "herleitung": "",
        "aktionen": [],
        **mehr,
    }


def test_seite_und_abnahme_zaehlen_dieselben_buendel():
    saetze = [
        _satz(),
        _satz(herleitung="tarifaufschlag"),
        _satz(aktionen=[ABGELAUFEN]),
        _satz(pruefung="gueltig"),
        _satz(pruefung="veraltet 16"),
        _satz(pruefung="unbekannt RuntimeError"),
    ]
    for tag in ("2026-09-30", TAG):
        seite = [notbremse.felder_aus_satz(s, tag)["zaehlt"] for s in saetze]
        assert [satz_zaehlt(s, tag) for s in saetze] == seite
    assert sum(satz_zaehlt(s, TAG) for s in saetze) == 2
