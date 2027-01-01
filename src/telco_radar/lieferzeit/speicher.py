"""Lädt und speichert die Messungen: ``data/state/lieferzeit.json``."""

from __future__ import annotations

import json
import logging
from dataclasses import asdict
from pathlib import Path
from typing import Any

from .messung import Messung

log = logging.getLogger(__name__)

MAX_MESSUNGEN_JE_REIHE = 120
_DATEI = "data/state/lieferzeit.json"


def lade_messungen(wurzel: Path) -> tuple[list[Messung], str]:
    """Alle Messungen, je Reihe die älteste zuerst, und der Tag der letzten."""
    pfad = wurzel / _DATEI
    if not pfad.exists():
        return [], ""
    try:
        daten = json.loads(pfad.read_text("utf-8"))
    except json.JSONDecodeError:
        log.warning("%s unlesbar - weiter ohne alte Messungen", pfad.name)
        return [], ""
    reihen = daten.get("reihen", {}).values()
    return [Messung(**m) for reihe in reihen for m in reihe], daten.get("stand", "")


def speichere_messungen(wurzel: Path, messungen: list[Messung], stand: str) -> None:
    """Schreibt je Produkt und Anbieter eine Reihe mit den jüngsten Messungen."""
    reihen: dict[str, list[dict[str, Any]]] = {}
    for m in messungen:
        reihen.setdefault(f"{m.produkt_ref}|{m.anbieter}", []).append(asdict(m))
    for reihe in reihen.values():
        del reihe[:-MAX_MESSUNGEN_JE_REIHE]
    pfad = wurzel / _DATEI
    pfad.parent.mkdir(parents=True, exist_ok=True)
    daten = {"reihen": reihen, "stand": stand}
    pfad.write_text(json.dumps(daten, ensure_ascii=False, indent=1), "utf-8")
