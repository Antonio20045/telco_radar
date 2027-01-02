"""Erkennt, ob ein gelesenes Angebot neu ist, und lässt verschwundene auslaufen.

Die KI formuliert dasselbe Angebot jedes Mal etwas anders. Deshalb entscheidet nicht
der Titel, sondern Marke, Zielseite und die Zahlen der Beschreibung.
"""

from __future__ import annotations

import hashlib
import re
import unicodedata
from collections import defaultdict
from collections.abc import Container, Iterable
from dataclasses import dataclass
from datetime import date
from itertools import count
from typing import Any

from ..models import normalize_url
from .speicher import AKTIV, AUSGELAUFEN, VERMUTLICH_AUSGELAUFEN

GLEICHE_WORTE_AB = 0.6
_ZAHL = re.compile(r"\d+(?:\.\d+)?")
_Schluessel = tuple[str, str, tuple[str, ...]]


@dataclass(frozen=True)
class Bilanz:
    """Die Kennungen der neuen und der wiedergefundenen Angebote."""

    neu: set[str]
    bestaetigt: set[str]


def gleiche_ab(
    bestand: dict[str, dict[str, Any]], angebote: list[dict[str, Any]], heute: date
) -> Bilanz:
    """Trägt die Angebote einer Seite in den Bestand ein.

    Bekannt ist ein Angebot bei gleichem Schlüssel und Titel, dann bei gleichem
    Schlüssel, dann bei ähnlichem Titel auf derselben Zielseite. Kein Eintrag steht
    für zwei Angebote der Seite.
    """
    je_schluessel: defaultdict[_Schluessel, list[dict[str, Any]]] = defaultdict(list)
    for e in bestand.values():
        je_schluessel[_schluessel(e)].append(e)
    offen = {(_schluessel(a), _klein(a["headline"])): a for a in angebote}
    frei = dict(bestand)
    neu: set[str] = set()

    for (schluessel, titel), angebot in list(offen.items()):
        gleiche = [
            e
            for e in je_schluessel[schluessel]
            if e["id"] in frei and _klein(e["headline"]) == titel
        ]
        if gleiche:
            bekannt = max(gleiche, key=_rang)
            _bestaetige(frei.pop(bekannt["id"]), angebot, heute)
            del offen[schluessel, titel]

    for (schluessel, _), angebot in offen.items():
        gleiche = [e for e in je_schluessel[schluessel] if e["id"] in frei]
        treffer = _gleicher_schluessel(angebot, gleiche) or _aehnlicher_titel(
            angebot, schluessel, frei.values()
        )
        if treffer:
            _bestaetige(frei.pop(treffer["id"]), angebot, heute)
            continue
        kennung = _freie_kennung(schluessel, bestand)
        bestand[kennung] = {"id": kennung, "first_seen": heute.isoformat()}
        _bestaetige(bestand[kennung], angebot, heute)
        neu.add(kennung)
    return Bilanz(neu, bestand.keys() - frei.keys() - neu)


def lasse_auslaufen(
    bestand: Iterable[dict[str, Any]],
    gesehen: set[str],
    gelesen: set[tuple[str, str]],
    hauptseiten: dict[str, str],
    heute: date,
) -> None:
    """Fehlt ein Angebot auf seiner Seite, gilt es beim zweiten Mal als beendet.

    Ein einzelner Fehltreffer beweist nichts, die KI übersieht manchmal etwas.
    ``gelesen`` nennt Marke und Seite; Angebote ungelesener Seiten bleiben, wie sie
    sind. Alte Einträge ohne Seite gehören zur Hauptseite ihrer Marke.
    """
    for e in bestand:
        seite = e.get("source_url") or hauptseiten.get(e["brand"], "")
        if e["id"] in gesehen or (e["brand"], seite) not in gelesen:
            continue
        if e["status"] == AKTIV:
            e["status"] = VERMUTLICH_AUSGELAUFEN
            e["stale_since"] = heute.isoformat()
        elif e["status"] == VERMUTLICH_AUSGELAUFEN:
            e["status"] = AUSGELAUFEN
            e["ended_since"] = heute.isoformat()


def gleiches_angebot(titel_a: str, titel_b: str) -> bool:
    """Ob zwei Titel dasselbe meinen: viele gleiche Worte, keine fremden Zahlen."""
    aehnlich = _gleiche_worte(titel_a, titel_b) >= GLEICHE_WORTE_AB
    return aehnlich and not _andere_zahlen(titel_a, titel_b)


def _gleicher_schluessel(
    angebot: dict[str, Any], kandidaten: list[dict[str, Any]]
) -> dict[str, Any] | None:
    titel = angebot["headline"]
    passend = [e for e in kandidaten if not _andere_zahlen(titel, e["headline"])]
    return max(
        passend,
        key=lambda e: (gleiches_angebot(titel, e["headline"]), *_rang(e)),
        default=None,
    )


def _aehnlicher_titel(
    angebot: dict[str, Any],
    schluessel: _Schluessel,
    kandidaten: Iterable[dict[str, Any]],
) -> dict[str, Any] | None:
    titel = angebot["headline"]
    return max(
        (
            e
            for e in kandidaten
            if _schluessel(e)[:2] == schluessel[:2]
            and gleiches_angebot(titel, e["headline"])
        ),
        key=lambda e: _gleiche_worte(titel, e["headline"]),
        default=None,
    )


def _bestaetige(eintrag: dict[str, Any], angebot: dict[str, Any], heute: date) -> None:
    """Übernimmt das gelesene Angebot; was die KI diesmal nicht nennt, bleibt stehen."""
    eintrag.update({k: v for k, v in angebot.items() if v or k not in eintrag})
    eintrag.update(last_verified=heute.isoformat(), status=AKTIV)
    eintrag.pop("stale_since", None)


def _rang(e: dict[str, Any]) -> tuple[bool, str]:
    return e["status"] == AKTIV, e["last_verified"]


def _schluessel(e: dict[str, Any]) -> _Schluessel:
    """Marke, Zielseite und alle Zahlen der Beschreibung (``1.000,50`` ist 1000.5)."""
    ziel = e.get("url") or e.get("source_url") or ""
    text = unicodedata.normalize("NFKC", e.get("description") or "")
    text = re.sub(r"(?<=\d)\.(?=\d{3}(?!\d))", "", text)
    text = re.sub(r"(?<=\d),(?=\d)", ".", text)
    zahlen = {_ohne_nullen(z) for z in _ZAHL.findall(text)}
    return e["brand"].lower(), normalize_url(ziel), tuple(sorted(zahlen))


def _ohne_nullen(zahl: str) -> str:
    """``149.00`` wird ``149``, ``05`` wird ``5``."""
    ganz, _, rest = zahl.partition(".")
    rest = rest.rstrip("0")
    return (ganz.lstrip("0") or "0") + (f".{rest}" if rest else "")


def _freie_kennung(schluessel: _Schluessel, vergeben: Container[str]) -> str:
    marke, ziel, zahlen = schluessel
    nummern = (
        hashlib.sha1(f"{marke}|{ziel}|{','.join(zahlen)}|{n}".encode()).hexdigest()
        for n in count(1)
    )
    return next(n[:16] for n in nummern if n[:16] not in vergeben)


def _andere_zahlen(titel_a: str, titel_b: str) -> bool:
    """Beide nennen Zahlen, aber keine gemeinsame: 10 GB und 20 GB sind zweierlei."""
    a, b = (set(re.findall(r"\d+", t)) for t in (titel_a, titel_b))
    return bool(a and b) and a.isdisjoint(b)


def _gleiche_worte(titel_a: str, titel_b: str) -> float:
    a, b = set(_klein(titel_a).split()), set(_klein(titel_b).split())
    return len(a & b) / min(len(a), len(b))


def _klein(text: str) -> str:
    return " ".join(text.lower().split())
