"""Liest einen RSS- oder Atom-Feed; Feeds sind die beste Quelle, sie tragen Daten."""

from __future__ import annotations

import re
from calendar import timegm
from datetime import UTC, datetime
from typing import Any

import feedparser
from bs4 import BeautifulSoup

from .datum import datum_aus_link, lies_datum
from .fund import ANREISSER_LAENGE, Fund

VOLLTEXT_MINDESTLAENGE = 1200
_BILD_IM_TEXT = re.compile(r'<img[^>]+src=["\']([^"\']+)', re.I)


def lies_feed(roh: bytes, hoechstens: int) -> list[Fund]:
    """Die ersten Einträge; ``ValueError``, wenn das kein Feed ist."""
    feed = feedparser.parse(roh)
    if feed.bozo and not feed.entries:
        raise ValueError(f"unparseable feed: {feed.bozo_exception}")
    if not feed.get("version"):
        raise ValueError("kein Feed, sondern eine andere Seite")
    funde = []
    for eintrag in feed.entries[:hoechstens]:
        titel, link = _text(eintrag.get("title")), (eintrag.get("link") or "").strip()
        if not titel or not link:
            continue
        anreisser = _text(eintrag.get("summary"))
        funde.append(
            Fund(
                titel,
                link,
                _datum(eintrag, link),
                anreisser[:ANREISSER_LAENGE],
                _bild(eintrag),
                _volltext(eintrag, anreisser),
            )
        )
    return funde


def _text(roh: str | None) -> str:
    if not roh or "<" not in roh:
        return (roh or "").strip()
    return BeautifulSoup(roh, "html.parser").get_text(" ", strip=True)


def _datum(eintrag: Any, link: str) -> datetime | None:
    for feld in ("published", "updated"):
        try:
            if gelesen := eintrag.get(f"{feld}_parsed"):
                return datetime.fromtimestamp(timegm(gelesen), UTC)
        except (ValueError, OverflowError):
            continue
    for feld in ("published", "updated"):
        if datum := lies_datum(eintrag.get(feld) or ""):
            return datum
    datum, mit_tag = datum_aus_link(link)
    return datum if mit_tag else None


def _bild(eintrag: Any) -> str:
    """Feeds liefern Bilder auf vier Arten, je nach Redaktionssystem."""
    kandidaten = [
        b.get("url")
        for feld in ("media_content", "media_thumbnail")
        for b in eintrag.get(feld) or []
    ]
    kandidaten += [
        a.get("href")
        for a in eintrag.get("links") or []
        if a.get("rel") == "enclosure" and str(a.get("type")).startswith("image")
    ]
    inhalte = [c.get("value") or "" for c in eintrag.get("content") or []]
    kandidaten += _BILD_IM_TEXT.findall(
        " ".join([eintrag.get("summary", ""), *inhalte])
    )
    return next((k.strip() for k in kandidaten if k and k.strip()), "")


def _volltext(eintrag: Any, anreisser: str) -> str:
    """Der ganze Artikel, wenn der Feed ihn mitliefert: im eigenen Feld oder vorn."""
    texte = [_text(c.get("value")) for c in eintrag.get("content") or []]
    laengster = max([*texte, anreisser], key=len)
    return laengster if len(laengster) >= VOLLTEXT_MINDESTLAENGE else ""
