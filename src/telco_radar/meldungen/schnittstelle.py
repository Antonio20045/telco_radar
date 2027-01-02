"""Liest die JSON-Schnittstelle hinter einer Presseseite, ohne Browser.

Jeder Betreiber nennt seine Felder anders; die Listen unten decken alle ab, die in
``config/`` eingetragen sind.
"""

from __future__ import annotations

import json
from collections.abc import Iterator
from datetime import UTC, datetime
from html import unescape
from typing import Any
from urllib.parse import urljoin

from .datum import lies_datum
from .fund import ANREISSER_LAENGE, Fund, ohne_marken

HOECHSTENS = 40
_GELESEN_HOECHSTENS = 400
_TITEL = ("newsTitle", "title", "headline", "name", "articleSubtitle", "alternative")
_LINK = ("newsUrl", "url", "link", "href", "path")
_DATUM = (
    "newsDate",
    "date",
    "published",
    "publishedDate",
    "pubDate",
    "releaseDate",
    "publishedAt",
    "field_news_date_raw",
    "publishDate",
    "publication_date",
    "publicationDate",
    "publication_date_display",
    "datePublished",
    "date_published",
    "news_date",
    "post_date",
    "createdDt",
    "created_at",
    "createdAt",
)
_ANREISSER = ("newsDesc", "description", "summary", "excerpt", "field_summary")
_LISTEN = ("data", "items", "results", "news", "articles", "entries")
_KEIN_TITEL = {
    "details",
    "read more",
    "more",
    "more details",
    "learn more",
    "view details",
    "click here",
}
_OHNE_DATUM = datetime(1970, 1, 1, tzinfo=UTC)

_Satz = dict[str, Any]


def lies_schnittstelle(roh: bytes, adresse: str, vorlage: str | None) -> list[Fund]:
    """Die neuesten Meldungen; ``vorlage`` baut den Link aus Feldern des Satzes."""
    funde = []
    for satz in _saetze(json.loads(roh))[:_GELESEN_HOECHSTENS]:
        anreisser = ohne_marken(unescape(_feld(satz, _ANREISSER)))
        titel = unescape(_feld(satz, _TITEL, _KEIN_TITEL)) or anreisser
        link = _aus_vorlage(satz, vorlage) or _feld(satz, _LINK)
        if titel and link:
            link = urljoin(urljoin(adresse, "/"), link)
            kurz = anreisser[:ANREISSER_LAENGE]
            funde.append(Fund(titel, link, _datum(satz), kurz))
    funde.sort(key=lambda f: f.datum or _OHNE_DATUM, reverse=True)
    return funde[:HOECHSTENS]


def _feld(
    satz: _Satz, namen: tuple[str, ...], nicht: set[str] | frozenset[str] = frozenset()
) -> str:
    """Der erste Text unter diesen Namen, auch in ``rendered`` oder ``fields``."""
    for name in namen:
        wert = satz.get(name)
        if isinstance(wert, dict):
            wert = ohne_marken(str(wert.get("rendered") or ""))
        if isinstance(wert, str) and wert.strip() and wert.strip().lower() not in nicht:
            return wert.strip()
    innen = satz.get("fields")
    return _feld(innen, namen, nicht) if isinstance(innen, dict) else ""


def _aus_vorlage(satz: _Satz, vorlage: str | None) -> str:
    try:
        return vorlage.format_map(satz) if vorlage else ""
    except (KeyError, IndexError):
        return ""


def _datum(satz: _Satz) -> datetime | None:
    teile = (satz.get(k) or satz.get(k.title()) for k in ("day", "month", "year"))
    return lies_datum(_feld(satz, _DATUM) or " ".join(map(str, teile)))


def _saetze(antwort: Any) -> list[_Satz]:
    """Die Meldungen der Antwort: eine Liste, bekannt benannt oder tief vergraben."""
    if isinstance(antwort, dict):
        for name in _LISTEN:
            if isinstance(antwort.get(name), list):
                antwort = antwort[name]
                break
    if isinstance(antwort, list) and (direkt := _nur_saetze(antwort)):
        return direkt
    je_titel: dict[str, _Satz] = {}
    for satz in _vergrabene(antwort):
        je_titel.setdefault(_feld(satz, _TITEL) or str(id(satz)), satz)
    return list(je_titel.values())


def _nur_saetze(liste: list[Any]) -> list[_Satz]:
    return [s for s in liste if isinstance(s, dict)]


def _vergrabene(knoten: Any) -> Iterator[_Satz]:
    """Sucht Listen, deren Sätze mindestens zur Hälfte einen Titel tragen."""
    if isinstance(knoten, dict):
        for wert in knoten.values():
            yield from _vergrabene(wert)
    elif isinstance(knoten, list):
        saetze = _nur_saetze(knoten)
        mit_titel = sum(any(t in s for t in _TITEL) for s in saetze)
        if saetze and mit_titel >= max(1, len(saetze) // 2):
            yield from saetze
            return
        for wert in knoten:
            yield from _vergrabene(wert)
