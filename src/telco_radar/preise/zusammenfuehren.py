"""Macht aus den Tabellen der Anbieter die eine Tabelle der Geräteseite.

Liest `teile/<anbieter>.csv` und schreibt `tabelle-alle.csv`, dazu
`zusammenfassung-alle.json` mit dem Messtag und den Zahlen je Anbieter. Preise
ändert dieser Schritt nicht. Ein Anbieter darf eigene Spalten haben; sie stehen
hinten und bleiben bei den anderen leer.

Start: python -m telco_radar.preise.zusammenfuehren
"""

from __future__ import annotations

import csv
import json

from .lesen import HEUTE, SPALTEN, TEILE
from .zeilen import doppelte

TABELLE = TEILE.parent / "tabelle-alle.csv"
ZUSAMMENFASSUNG = TEILE.parent / "zusammenfassung-alle.json"
ANBIETER = {
    "vodafone": "Vodafone",
    "o2": "o2",
    "telekom": "Telekom",
    "congstar": "congstar",
    "tarifwelt": "MediaMarkt/Saturn Tarifwelt",
}
"""Dateiname unter `teile/` und Name in der Zusammenfassung."""


def main() -> int:
    """Bricht ab, wenn einer Tabelle Spalten fehlen oder Angebote doppelt stehen."""
    alle: list[dict] = []
    spalten = list(SPALTEN)
    je_anbieter: dict[str, dict] = {}
    for stamm, name in ANBIETER.items():
        with (TEILE / f"{stamm}.csv").open(newline="", encoding="utf-8") as f:
            leser = csv.DictReader(f)
            eigene = list(leser.fieldnames or [])
            zeilen = list(leser)
        if fehlend := [s for s in SPALTEN if s not in eigene]:
            raise SystemExit(f"{name}: Spalten fehlen: {fehlend}")
        if doppelt := doppelte(zeilen):
            raise SystemExit(f"{name}: {doppelt} Angebote stehen doppelt")
        spalten += [s for s in eigene if s not in spalten]
        alle += zeilen
        je_anbieter[name] = _zahlen(stamm, zeilen)
        print(f"{name}: {len(zeilen)} Zeilen", flush=True)
    with TABELLE.open("w", newline="", encoding="utf-8") as f:
        schreiber = csv.DictWriter(f, fieldnames=spalten)
        schreiber.writeheader()
        schreiber.writerows(alle)
    zusammenfassung = {
        "abgerufen_am": HEUTE,
        "zeilen_gesamt": len(alle),
        "zeilen_mit_gesamtkosten": _mit_summe(alle),
        "anbieter": je_anbieter,
    }
    with ZUSAMMENFASSUNG.open("w", encoding="utf-8") as f:
        json.dump(zusammenfassung, f, ensure_ascii=False, indent=2)
    print(f"Gesamt: {len(alle)} Zeilen", flush=True)
    return 0


def _zahlen(stamm: str, zeilen: list[dict]) -> dict:
    bericht = json.loads((TEILE / f"{stamm}.json").read_text(encoding="utf-8"))
    return {
        "modelle_soll": bericht.get("modelle_soll"),
        "modelle_gelesen": bericht.get("modelle_gelesen"),
        "zeilen": len(zeilen),
        "zeilen_mit_gesamtkosten": _mit_summe(zeilen),
        "luecken": bericht.get("luecken") or {},
        "fehler": bericht.get("fehler") or [],
    }


def _mit_summe(zeilen: list[dict]) -> int:
    return sum(1 for z in zeilen if z["gesamtkosten_eur"])


if __name__ == "__main__":
    raise SystemExit(main())
