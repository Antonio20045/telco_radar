"""Liest das Enddatum aus der Frist einer Aktion, wie die KI sie notiert hat."""

from __future__ import annotations

import re
from datetime import date, timedelta

_MONATE = [
    "januar",
    "februar",
    "märz",
    "april",
    "mai",
    "juni",
    "juli",
    "august",
    "september",
    "oktober",
    "november",
    "dezember",
]
_ISO = re.compile(r"(\d{4})-(\d{2})-(\d{2})")
_PUNKTE = re.compile(r"(\d{1,2})\.(\d{1,2})\.(\d{4}|\d{2})?")
_WORT = re.compile(r"(\d{1,2})\.\s*([a-zä]+)(?:\s+(\d{4}))?", re.I)
_HALBES_JAHR = timedelta(days=183)


def enddatum(frist: str, heute: date) -> date | None:
    """Liest ``2026-08-31``, ``31.08.2026``, ``31.08.`` und ``6. August 2026``.

    Ohne Jahr gilt das laufende; läge der Tag dann über ein halbes Jahr zurück, ist
    der nächste Januar gemeint und nicht der letzte.
    """
    if m := _ISO.search(frist):
        return _datum(m[1], m[2], m[3])
    if m := _PUNKTE.search(frist):
        jahr, monat = m[3], m[2]
    elif (m := _WORT.search(frist)) and m[2].lower() in _MONATE:
        jahr, monat = m[3], str(_MONATE.index(m[2].lower()) + 1)
    else:
        return None
    if jahr:
        return _datum(jahr if len(jahr) == 4 else f"20{jahr}", monat, m[1])
    ende = _datum(heute.year, monat, m[1])
    if ende and heute - ende > _HALBES_JAHR:
        return _datum(heute.year + 1, monat, m[1])
    return ende


def _datum(jahr: str | int, monat: str, tag: str) -> date | None:
    try:
        return date(int(jahr), int(monat), int(tag))
    except ValueError:
        return None
