"""Pruefer PR #237: Mehrabrufe der Farbseiten gegen den o2-Bedarf (Regel 8).

Gemessen im letzten crawlenden Geraetelauf 45265635140 (23.11.2026, main ca1c20fdb):
o2-Vertiefung 73 Geraete, 209 Abrufe, 21:11:41-21:25:36 (rund 836 s, 3,9 s je Abruf,
derselbe Wert wie im Kommentar bei `sammelbedarf_sekunden`). Die Farbanzahl je Geraet
kommt aus dem echten Buendelkatalog (`o2_katalog_buendel.json.gz`, Feld `colors`).
"""

from __future__ import annotations

import gzip
import json
from pathlib import Path

import yaml

from telco_radar.collect.geraete.o2_folgeseiten import FARBSEITEN_HOECHSTENS, farbstufen

ROOT = Path(__file__).resolve().parents[1]
ABRUFE_GEMESSEN = 209
SEKUNDEN_JE_ABRUF = 3.9


def _farbseite(n: int) -> dict:
    farben = [
        {
            "displayValue": f"F{i}",
            "selected": i == 0,
            "selectCall": {"link": {"uri": f"https://x/rest/configuration/f{i}"}},
        }
        for i in range(n)
    ]
    stufen = [
        {
            "displayValue": "256 GB",
            "selected": True,
            "selectCall": {"link": {"uri": "https://x/rest/configuration/s"}},
        }
    ]
    return {"hardware": {"colorOptions": farben, "storageOptions": stufen}}


def _mehrabrufe_je_lauf() -> int:
    """Schlimmster Fall: jedes Gerät hat eine Katalogstufe (1 TB), die keine Farbe
    führt; ein Zähler `z` für den ganzen Lauf, wie im Betrieb."""
    pfad = ROOT / "tests" / "fixtures" / "geraete" / "o2_katalog_buendel.json.gz"
    with gzip.open(pfad) as fh:
        katalog = json.load(fh)["hardware"]
    extra, z = 0, {}
    for h in katalog:
        if "-mit-" in str(h.get("offerName") or ""):
            continue
        seite = _farbseite(len(h.get("colors") or []))
        abrufe = []

        def abruf(u, seite=seite, abrufe=abrufe):
            abrufe.append(u)
            return seite

        farbstufen(
            abruf,
            lambda o: o["selectCall"]["link"]["uri"],
            lambda: True,
            z,
            seite,
            {256},
            {256, 1024},
        )
        extra += len(abrufe)
    return extra


def _sammelbedarf_o2() -> float:
    quellen = yaml.safe_load((ROOT / "config" / "geraete_quellen.yaml").read_text())
    liste = quellen.get("anbieter") if isinstance(quellen, dict) else quellen
    o2 = next(a for a in liste if a.get("name") == "o2")
    return float(o2["sammelbedarf_sekunden"])


def test_farbseiten_passen_in_den_angegebenen_o2_bedarf():
    """Standard und Young zusammen, jeder höchstens `extra` Farbseiten."""
    extra = _mehrabrufe_je_lauf()
    bedarf = (ABRUFE_GEMESSEN + 2 * extra) * SEKUNDEN_JE_ABRUF
    assert bedarf <= _sammelbedarf_o2(), (
        f"o2 braucht mit Farbseiten {ABRUFE_GEMESSEN}+2x{extra} Abrufe = "
        f"{bedarf:.0f} s, sammelbedarf_sekunden sagt {_sammelbedarf_o2():.0f} s"
    )


def test_mehrabrufe_sind_im_schlimmsten_fall_der_deckel():
    extra = _mehrabrufe_je_lauf()
    assert extra == FARBSEITEN_HOECHSTENS
    assert extra <= 12, f"{extra} Farbseiten je Standardlauf"
