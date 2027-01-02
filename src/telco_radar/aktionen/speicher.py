"""Was von Lauf zu Lauf bleibt: die Aktionen und der zuletzt gelesene Seitenstand."""

from __future__ import annotations

import json
import logging
from datetime import date
from pathlib import Path
from typing import Any

log = logging.getLogger(__name__)

AKTIV = "aktiv"
VERMUTLICH_AUSGELAUFEN = "evtl. ausgelaufen"
AUSGELAUFEN = "ausgelaufen"

_AKTIONEN = "data/state/promo_db.json"
_SEITENSTAENDE = "data/state/promo_snapshots.json"
_BAUART_DER_KENNUNGEN = {"idSchluessel": "marke-zielseite-konditionen"}
"""Liest nur noch die Fassung vor dem Umzug: Ohne den Vermerk legte sie nach einer
Rücknahme des Umzugs den ganzen Bestand neu zusammen. Ab Februar 2027 entbehrlich."""


def lade_aktionen(wurzel: Path) -> tuple[list[dict[str, Any]], str]:
    """Alle je gesehenen Aktionen und der Tag des letzten Laufs.

    Ist die Datei unlesbar, scheitert der Aufruf. Gälte sie als leer, würde der
    nächste Lauf den Bestand überschreiben.
    """
    daten = _lies(wurzel / _AKTIONEN)
    return daten.get("entries", []), daten.get("updated", "")


def speichere_aktionen(
    wurzel: Path, aktionen: list[dict[str, Any]], heute: date
) -> None:
    """Schreibt alle Aktionen, auch die ausgelaufenen."""
    sortiert = sorted(aktionen, key=lambda e: (e["brand"], e["first_seen"]))
    kopf = {"updated": heute.isoformat()} | _BAUART_DER_KENNUNGEN
    _schreibe(wurzel / _AKTIONEN, kopf | {"entries": sortiert})


def lade_seitenstaende(wurzel: Path) -> dict[str, dict[str, str]]:
    """Je Seite der Fingerabdruck des letzten Laufs: Ohne Änderung keine KI-Anfrage."""
    try:
        return _lies(wurzel / _SEITENSTAENDE)
    except json.JSONDecodeError:
        log.warning("Seitenstände unlesbar, alle Seiten werden neu gelesen")
        return {}


def speichere_seitenstaende(wurzel: Path, staende: dict[str, dict[str, str]]) -> None:
    """Schreibt die Fingerabdrücke der eingetragenen Seiten."""
    _schreibe(wurzel / _SEITENSTAENDE, staende)


def _lies(pfad: Path) -> dict[str, Any]:
    if not pfad.exists():
        return {}
    daten: dict[str, Any] = json.loads(pfad.read_text("utf-8"))
    return daten


def _schreibe(pfad: Path, daten: dict[str, Any]) -> None:
    pfad.parent.mkdir(parents=True, exist_ok=True)
    pfad.write_text(json.dumps(daten, ensure_ascii=False, indent=1), "utf-8")
