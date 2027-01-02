"""Welche Meldungen die Ausgabe eines Tages zeigt, wenn es nicht einfach die neuen sind.

Ein zweiter Lauf am selben Tag ergänzt den ersten. Ein Lauf ohne bewertete Meldung
lässt die letzte Ausgabe stehen: Eine leere Titelseite sähe für Leser wie Stillstand
aus, nicht wie ein vorübergehender Ausfall.
"""

from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import Any

log = logging.getLogger(__name__)

Bericht = dict[str, Any]
"""Ein Bericht, wie er in ``data/reports`` steht."""

_ABGELEHNT = ("http 401", "http 403", "authentication", "api key", "fehlt fuer")
_KONTINGENT = ("quota", "per day", "perday", "http 402", "http 429", "rate limit")


def anzahl_bewertete(regionen: dict[str, Any]) -> int:
    """Wie viele bewertete Meldungen in allen Regionen und Themenfeldern stehen."""
    return sum(len((r or {}).get("highlights") or []) for r in regionen.values())


def ergaenze_tagesbericht(
    regionen: dict[str, Any], berichte: Path, heute: str
) -> dict[str, Any]:
    """Nimmt die Meldungen eines früheren Laufs von heute dazu, die neuen zuerst."""
    frueher = _lies(berichte / f"{heute}.json")
    if frueher is None or frueher.get("redaktion_ausfall"):
        return regionen
    alle = {name: dict(r or {}) for name, r in regionen.items()}
    for name, region in (frueher.get("regions") or {}).items():
        region = region or {}
        ziel = alle.setdefault(name, region | {"highlights": []})
        meldungen = list(ziel.get("highlights") or [])
        vorhanden = {h.get("url") for h in meldungen}
        ziel["highlights"] = meldungen + [
            h for h in region.get("highlights") or [] if h.get("url") not in vorhanden
        ]
    return alle


def letzte_ausgabe(berichte: Path, heute: str) -> Bericht | None:
    """Der jüngste frühere Bericht, den die KI aus eigenen Meldungen schrieb.

    Übernommene Ausgaben zählen nicht, damit der Stand auf den echten Ursprung zeigt.
    """
    for pfad in sorted(berichte.glob("????-??-??.json"), reverse=True):
        if pfad.stem >= heute:
            continue
        bericht = _lies(pfad)
        if (
            bericht
            and not bericht.get("redaktion_ausfall")
            and (bericht.get("run") or {}).get("editor_used")
            and anzahl_bewertete(bericht.get("regions") or {})
        ):
            return {"date": pfad.stem} | bericht
    return None


def ausfallgrund(ausgefallen: dict[str, str], schluessel_da: bool) -> str:
    """Warum keine Meldung bewertet wurde, als Satzteil für die Website.

    ``ausgefallen`` nennt je KI-Modell, woran es scheiterte. Gesagt wird nur, was alle
    Gründe belegen.
    """
    if not schluessel_da:
        return "kein KI-Schlüssel ist hinterlegt"
    gruende = [grund.lower() for grund in ausgefallen.values()]
    if gruende and all(any(w in g for w in _ABGELEHNT) for g in gruende):
        return "der KI-Anbieter hat den Schlüssel abgelehnt"
    if any(w in g for g in gruende for w in _KONTINGENT):
        return "das kostenlose KI-Kontingent war aufgebraucht"
    return "eine vorübergehende Störung des Analyse-Dienstes"


def _lies(pfad: Path) -> Bericht | None:
    if not pfad.exists():
        return None
    try:
        bericht = json.loads(pfad.read_text("utf-8"))
    except (OSError, ValueError) as exc:
        log.warning("Bericht %s ist unlesbar und zählt nicht: %s", pfad.name, exc)
        return None
    return bericht if isinstance(bericht, dict) else None
