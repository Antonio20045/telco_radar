"""Liest das Enddatum aus der Frist einer Aktion, wie die KI sie notiert hat."""

from __future__ import annotations

import re
from datetime import date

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


def enddatum(frist: str, heute: date) -> date | None:
    """Liest ``2026-08-31``, ``31.08.2026``, ``31.08.`` und ``6. August 2026``.

    Von einer Zeitspanne zählt das letzte Datum. Ohne Jahr gilt das Jahr, in dem der
    Tag am nächsten an ``heute`` liegt: Im Januar ist der 31.12. gerade vorbei.
    """
    if gefunden := _ISO.findall(frist):
        return _datum(*gefunden[-1])
    if gefunden := _PUNKTE.findall(frist):
        tag, monat, jahr = gefunden[-1]
    else:
        namen = [w for w in _WORT.findall(frist) if w[1].lower() in _MONATE]
        if not namen:
            return None
        tag, name, jahr = namen[-1]
        monat = str(_MONATE.index(name.lower()) + 1)
    if jahr:
        return _datum(jahr if len(jahr) == 4 else f"20{jahr}", monat, tag)
    jahre = (heute.year - 1, heute.year, heute.year + 1)
    moeglich = [ende for j in jahre if (ende := _datum(j, monat, tag))]
    return min(moeglich, key=lambda ende: abs(ende - heute), default=None)


def _datum(jahr: str | int, monat: str, tag: str) -> date | None:
    try:
        return date(int(jahr), int(monat), int(tag))
    except ValueError:
        return None
