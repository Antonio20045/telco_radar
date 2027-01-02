"""Feste Themenseiten für bekannte große Ereignisse, ohne KI.

``config/anlaesse.yaml`` nennt sie, etwa die Black Week. Ein Anlass wird zur Seite,
sobald genug Meldungen eines seiner Suchwörter tragen.
"""

from __future__ import annotations

import logging
import re
from datetime import date, timedelta
from pathlib import Path
from typing import Any

import yaml

from . import themenspeicher
from .themenspeicher import Eintrag

log = logging.getLogger(__name__)

LAUFEND_TAGE = 14
"""So weit blickt ein Anlass ohne Zeitraum zurück."""
NACHLAUF_TAGE = 14
MIND_MELDUNGEN = 4
VORLAUF_TAGE = 7
"""Ein Bericht kann älter sein als das Datum, das eine Meldung trägt."""

Anlass = dict[str, Any]


def pflege_anlaesse(
    highlights: list[dict[str, Any]],
    stand: Path,
    berichte: Path,
    heute: date,
    datei: Path,
) -> None:
    """Füllt die Seite jedes laufenden Anlasses neu und beendet die übrigen."""
    themen = themenspeicher.lade(stand)
    anlaesse = _lies(datei)
    neue = [
        themenspeicher.eintrag(h, heute.isoformat()) for h in highlights if h.get("url")
    ]
    beginn = min((_zeitraum(a, heute)[0] for a in anlaesse), default=heute)
    meldungen = neue + themenspeicher.aus_berichten(
        berichte, beginn - timedelta(days=VORLAUF_TAGE), ohne={m["url"] for m in neue}
    )
    for anlass in anlaesse:
        von, bis = _zeitraum(anlass, heute)
        gesucht = _muster(anlass["suchwoerter"])
        passend = [
            m for m in meldungen if von <= _tag(m) <= bis and gesucht.search(_text(m))
        ]
        adresse = anlass["slug"] + (f"-{von.year}" if anlass.get("zeitraum") else "")
        seite = next((t for t in themen if t.get("slug") == adresse), None)
        vorbei = heute > bis + timedelta(days=NACHLAUF_TAGE)
        if vorbei or len(passend) < int(anlass.get("mindestens") or MIND_MELDUNGEN):
            if seite and seite.get("status") == "aktiv":
                seite |= {"status": "beendet", "ended": heute.isoformat()}
            continue
        if seite is None:
            seite = {"slug": adresse}
            themen.append(seite)
        seite |= _inhalt(anlass, passend, heute)
        seite.pop("ended", None)
        log.info("Anlass %s: %d Meldungen", adresse, len(passend))
    themenspeicher.speichere(stand, themen, heute)


def _lies(datei: Path) -> list[Anlass]:
    if not datei.exists():
        return []
    daten = yaml.safe_load(datei.read_text("utf-8")) or {}
    anlaesse = [
        a
        | {
            "suchwoerter": [
                w for w in a.get("suchwoerter") or [] if _ohne_striche(w or "")
            ]
        }
        for a in daten.get("anlaesse") or []
    ]
    return [a for a in anlaesse if a.get("slug") and a["suchwoerter"]]


def _zeitraum(anlass: Anlass, heute: date) -> tuple[date, date]:
    """Von wann bis wann Meldungen zählen; vor dem Beginn gilt noch das Vorjahr."""
    zeitraum = anlass.get("zeitraum")
    if not zeitraum:
        return heute - timedelta(days=LAUFEND_TAGE), heute
    von, bis = ([int(z) for z in zeitraum[k].split("-")] for k in ("von", "bis"))
    jahr = heute.year if heute >= date(heute.year, *von) else heute.year - 1
    return date(jahr, *von), date(jahr, *bis)


def _muster(suchworte: list[str]) -> re.Pattern[str]:
    """Findet jedes Suchwort als ganzes Wort, mit Bindestrich oder ohne."""
    worte = "|".join(re.escape(_ohne_striche(w)) for w in suchworte)
    return re.compile(rf"(?<!\w)(?:{worte})(?!\w)")


def _text(m: Eintrag) -> str:
    return _ohne_striche(f"{m['headline']} {m['title']} {m['summary']}")


def _ohne_striche(text: str) -> str:
    return " ".join(re.sub(r"[-_/]+", " ", text.lower()).split())


def _tag(m: Eintrag) -> date:
    """Das Datum der Meldung, ohne eines das des Berichts."""
    try:
        return date.fromisoformat(str(m["date"])[:10])
    except ValueError:
        return date.fromisoformat(m["week"])


def _inhalt(anlass: Anlass, passend: list[Eintrag], heute: date) -> dict[str, Any]:
    neueste = sorted(
        passend, key=lambda m: (_tag(m), int(m["relevance"])), reverse=True
    )
    return {
        "art": "anlass",
        "title": anlass.get("titel") or anlass["slug"],
        "description": anlass.get("leitsatz") or "",
        "keywords": list(anlass["suchwoerter"]),
        "first_seen": _tag(neueste[-1]).isoformat(),
        "last_active": heute.isoformat(),
        "status": "aktiv",
        "runs_ohne_zuwachs": 0,
        "items": neueste[: themenspeicher.MELDUNGEN_HOECHSTENS],
    }
