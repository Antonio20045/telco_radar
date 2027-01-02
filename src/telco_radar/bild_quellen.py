"""Herkunft der Fremdbilder: Dateiname -> Quell-URL, Zielbreite, Maße.

Fremde Bilder (Meldungen, Differenzierung, Promo, KI-Videos) liegen nicht im
Repo (`.gitignore`, Neustart 02.12.2026). Im Repo steht je Bildordner nur diese
Liste unter ``data/state/bild_quellen/<ordner>.json``; Render holt die Bilder beim
Bau von der Quelle und rechnet sie gleich herunter (``scripts/bilder_holen.py``).
Für die Seite gilt ein Bild als vorhanden, wenn die Datei liegt oder die Liste es
nennt (``vorhanden``).
"""

from __future__ import annotations

import json
import logging
import re
import threading
from pathlib import Path
from urllib.parse import urlsplit

log = logging.getLogger(__name__)

ORDNER = "bild_quellen"
ZEITUNG = "zeitung"
YOUTUBE = "youtube"
ARTEN = (ZEITUNG, YOUTUBE)

_SPERRE = threading.Lock()
_KEIN_INHALT = re.compile(
    r"(logo|sprite|favicon|/icons?[-_/.]|placeholder|avatar|1x1|"
    r"pixel|spacer|blank)",
    re.I,
)


class QuellenUnlesbar(ValueError):
    """Die Quellenliste eines Bildordners ist kein lesbares JSON-Objekt."""


def taugt(url: str) -> bool:
    """Ob die Adresse nach einem Inhaltsbild aussieht, nicht nach Logo oder Zählpixel."""
    if not url.startswith(("http://", "https://")):
        return False
    try:
        pfad = urlsplit(url).path
    except ValueError:
        return False
    return not _KEIN_INHALT.search(pfad)


def datei(bildordner: Path) -> Path:
    """Die Quellenliste eines Bildordners: ``bild_quellen/<ordner>.json`` daneben."""
    bildordner = Path(bildordner)
    return bildordner.parent / ORDNER / f"{bildordner.name}.json"


def lade(bildordner: Path) -> dict[str, dict]:
    """{dateiname: {url, breite, w, h, art}}; ohne Liste ein leeres Verzeichnis."""
    pfad = datei(bildordner)
    if not pfad.is_file():
        return {}
    try:
        daten = json.loads(pfad.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise QuellenUnlesbar(f"{pfad}: {exc}") from exc
    if not isinstance(daten, dict):
        raise QuellenUnlesbar(f"{pfad}: kein Objekt")
    return daten


def _schreibe(bildordner: Path, eintraege: dict[str, dict]) -> None:
    pfad = datei(bildordner)
    pfad.parent.mkdir(parents=True, exist_ok=True)
    neu = pfad.with_suffix(".json.neu")
    neu.write_text(
        json.dumps(dict(sorted(eintraege.items())), ensure_ascii=False, indent=0),
        encoding="utf-8",
    )
    neu.replace(pfad)


def merke(
    bildordner: Path,
    name: str,
    url: str,
    breite: int,
    w: int,
    h: int,
    art: str = ZEITUNG,
) -> None:
    """Trägt die Quelle eines gerade abgelegten Bildes ein."""
    if art not in ARTEN:
        raise ValueError(f"unbekannte Bildart {art!r}")
    with _SPERRE:
        eintraege = lade(bildordner)
        eintraege[name] = {"url": url, "breite": breite, "w": w, "h": h, "art": art}
        _schreibe(bildordner, eintraege)


def eintrag(bildordner: Path, name: str) -> dict | None:
    """Die Quelle eines Bildes oder ``None``."""
    with _SPERRE:
        return lade(bildordner).get(name)


def vorhanden(*bildordner: Path) -> set[str]:
    """Namen, die die Seite zeigen darf: liegende Datei oder bekannte Quelle."""
    namen: set[str] = set()
    for ordner in map(Path, bildordner):
        if ordner.is_dir():
            namen |= {b.name for b in ordner.iterdir() if b.is_file()}
        with _SPERRE:
            try:
                namen |= set(lade(ordner))
            except QuellenUnlesbar:
                log.exception("Bildquellen unlesbar, nur liegende Dateien zählen")
    return namen


def behalte(bildordner: Path, namen: set[str]) -> int:
    """Streicht jede Quelle, deren Bild niemand mehr nennt; gibt die Zahl zurück."""
    with _SPERRE:
        eintraege = lade(bildordner)
        weg = [n for n in eintraege if n not in namen]
        if weg:
            for n in weg:
                del eintraege[n]
            _schreibe(bildordner, eintraege)
    return len(weg)
