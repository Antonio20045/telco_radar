"""Liest ``config/promo_sources.yaml``: welche Seiten welcher Marke gelesen werden."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml


@dataclass(frozen=True)
class Seite:
    """Eine Aktionsseite. ``kind``: ``static``, ``js`` (Browser) oder ``skip``."""

    url: str
    kind: str = "static"
    label: str = ""

    @property
    def crawlable(self) -> bool:
        """Ob die Seite automatisch gelesen wird."""
        return self.kind in ("static", "js")


@dataclass(frozen=True)
class Marke:
    """Eine Marke; ``url`` ist ihre Hauptseite und steht in ``pages`` vorn."""

    name: str
    url: str
    pages: tuple[Seite, ...]
    tier: int = 2
    group: str = ""
    internal_reference: bool = False
    note: str = ""
    reach: int | None = None
    rang: int | None = None

    @property
    def crawled_pages(self) -> list[Seite]:
        """Die Seiten, die jeder Lauf liest."""
        return [s for s in self.pages if s.crawlable]


def lade_quellen(wurzel: Path) -> list[Marke]:
    """Alle Marken; ohne Datei keine."""
    pfad = wurzel / "config/promo_sources.yaml"
    if not pfad.exists():
        return []
    roh = yaml.safe_load(pfad.read_text("utf-8")) or {}
    return [_marke(m) for m in roh.get("brands") or []]


def vergleichsform(url: str) -> str:
    """Die Adresse ohne Schema, ``www.`` und Schrägstrich am Ende."""
    ohne_schema = url.strip().lower().removeprefix("https://").removeprefix("http://")
    return ohne_schema.removeprefix("www.").rstrip("/")


def _marke(roh: dict[str, Any]) -> Marke:
    seiten = {
        vergleichsform(roh["url"]): Seite(
            roh["url"], roh.get("kind", "static"), "Übersicht"
        )
    }
    for s in roh.get("pages") or []:
        seite = Seite(s["url"], s.get("kind", "static"), s.get("label", ""))
        seiten.setdefault(vergleichsform(seite.url), seite)
    return Marke(
        name=roh["name"],
        url=roh["url"],
        pages=tuple(seiten.values()),
        tier=roh.get("tier", 2),
        group=roh.get("group", ""),
        internal_reference=roh.get("internal_reference", False),
        note=roh.get("note", ""),
        reach=roh.get("reach"),
        rang=roh.get("rang"),
    )
