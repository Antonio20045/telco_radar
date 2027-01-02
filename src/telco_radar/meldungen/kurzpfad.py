"""Kurzpfad: der Kasten mit höchstens drei Zeilen für alle, die zwei Minuten haben."""

from __future__ import annotations

import re
from typing import Any

from ..textwerkzeug import ungedeckte_zahl
from .einordnung import DIREKT, UEBERTRAGBAR

ZEILEN = 3
WOERTER_HOECHSTENS = 20
_ZAHL = re.compile(r"(?<![\w.,])\d(?:[.,]?\d)+(?!\w)")
"""Mindestens zwei Ziffern; „17C“ ist ein Modellname und zählt nicht."""


def waehle_kurzpfad(meldungen: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Die Zeilen für Startseite und Mail: unser Markt zuerst, jeder Anbieter einmal.

    Zu lange Sätze fallen weg, statt gekürzt zu werden. Gibt es nichts zu sagen,
    bleibt der Kasten leer.
    """
    nach_datum = sorted(meldungen, key=lambda h: h.get("date") or "", reverse=True)
    zeilen: list[dict[str, Any]] = []
    anbieter: set[str] = set()
    for h in sorted(filter(_gehoert_hinein, nach_datum), key=_rang, reverse=True):
        name = (h.get("operator") or h.get("source") or "").lower()
        if name not in anbieter:
            zeilen.append(h)
        if name:
            anbieter.add(name)
    return zeilen[:ZEILEN]


def _gehoert_hinein(h: dict[str, Any]) -> bool:
    """Aus anderen Märkten zählt nur ein Satz mit einer Zahl aus der Quelle."""
    satz, stufe = h.get("ctm_satz") or "", int(h.get("ctm_bezug") or 0)
    if not satz or stufe < UEBERTRAGBAR or len(satz.split()) > WOERTER_HOECHSTENS:
        return False
    quelle = f"{h.get('title') or ''} {h.get('summary') or ''}"
    return stufe >= DIREKT or bool(
        _ZAHL.search(satz) and ungedeckte_zahl(satz, quelle) is None
    )


def _rang(h: dict[str, Any]) -> tuple[int, int, int]:
    return (
        int(h.get("ctm_bezug") or 0),
        int(h.get("relevance") or 0),
        int(h.get("quellenzahl") or 1),
    )
