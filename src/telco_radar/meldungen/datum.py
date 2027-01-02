"""Liest das Erscheinungsdatum aus Text oder Link, in den Sprachen der Betreiber."""

from __future__ import annotations

import re
from datetime import UTC, datetime, timedelta

_MONATE = {
    kuerzel: nummer
    for nummer, kuerzel_des_monats in enumerate(
        (
            "jan ene oca",
            "feb fev fév şub sub",
            "mar mär",
            "apr abr avr nis",
            "may mai mei",
            "jun haz",
            "jul tem",
            "aug ago agu ağu aoû aou",
            "sep set eyl",
            "oct okt out eki",
            "nov kas",
            "dec dez dic des déc ara",
        ),
        start=1,
    )
    for kuerzel in kuerzel_des_monats.split()
}
_TAG = r"(?P<tag>0?[1-9]|[12]\d|3[01])(?:st|nd|rd|th)?"
_JAHR = r"(?P<jahr>20\d{2})"
_WORT = r"[^\W\d_]{3,12}"
MUSTER = (
    re.compile(
        rf"\b{_TAG}[./\s]+(?:de\s+)?(?P<monat>0?[1-9]|1[0-2]|{_WORT})"
        rf"[./\s,]+(?:de\s+)?{_JAHR}\b",
        re.I,
    ),
    re.compile(
        r"\b(?P<monat>(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)\w*)\.?\s+"
        rf"{_TAG}[./\s,]+{_JAHR}\b",
        re.I,
    ),
    re.compile(
        rf"\b{_JAHR}[-/.](?P<monat>0[1-9]|1[0-2])[-/.](?P<tag>0[1-9]|[12]\d|3[01])"
        r"(?!\d)"
    ),
)
"""Tag vor Monat, Monat vor Tag, Jahr zuerst."""
_IM_LINK = (
    re.compile(
        rf"[/\-_]{_JAHR}[/\-_]?(?P<monat>0[1-9]|1[0-2])"
        r"(?:[/\-_]?(?P<tag>0[1-9]|[12]\d|3[01]))?(?!\d)"
    ),
    re.compile(
        rf"[/\-_](?P<monat>0[1-9]|1[0-2])[-_]{_JAHR}"
        r"(?:[-_/](?P<tag>0[1-9]|[12]\d|3[01]))?"
    ),
)


def lies_datum(text: str) -> datetime | None:
    """Das erste Datum im Text; ``None``, wenn keins zu erkennen ist."""
    try:
        genau = datetime.fromisoformat(text.strip())
        if genau.tzinfo in (None, UTC):
            return genau.replace(tzinfo=UTC)
    except ValueError:
        pass
    for muster in MUSTER:
        treffer = muster.search(text)
        if treffer and (datum := _baue(**treffer.groupdict())):
            return datum
    return None


def datum_aus_link(link: str, jetzt: datetime) -> tuple[datetime | None, bool]:
    """Das Datum im Link und ob es den Tag nennt; ein künftiges zählt nicht."""
    for muster in _IM_LINK:
        if treffer := muster.search(link):
            tag = treffer["tag"]
            datum = _baue(treffer["jahr"], treffer["monat"], tag or "1")
            if datum and datum <= jetzt + timedelta(days=1):
                return datum, tag is not None
            return None, False
    return None, False


def _baue(jahr: str, monat: str, tag: str) -> datetime | None:
    nummer = int(monat) if monat.isdigit() else _MONATE.get(monat[:3].lower())
    try:
        return datetime(int(jahr), nummer, int(tag), tzinfo=UTC) if nummer else None
    except ValueError:
        return None
