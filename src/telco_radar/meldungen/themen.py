"""Themenseiten auf Zeit: Melden viele Quellen dasselbe Ereignis, bekommt es eine Seite.

Die Suche nach Gruppen und das Nachführen laufen ohne KI; sie entscheidet nur, ob eine
Gruppe ein Ereignis ist. Fällt sie aus, entsteht an dem Tag kein neues Thema.
"""

from __future__ import annotations

import json
import logging
from collections import Counter
from datetime import date, timedelta
from pathlib import Path
from typing import Any

from ..textwerkzeug import extract_json, slug
from . import anweisungen, gruppen, themenspeicher
from .ereignisse import Frage
from .gruppen import Gruppe
from .themenspeicher import Eintrag, Thema

log = logging.getLogger(__name__)

RUECKBLICK_TAGE = 14
MIND_ZUWACHS = 2
STILLE_LAEUFE = 4
RUHE_TAGE = 14
"""Ein Thema endet erst, wenn beides erreicht ist: vier stille Läufe sind vier Tage."""
TERMIN_HOECHSTENS_TAGE = 90
"""Ein erfundener Termin in zwei Jahren hielte die Seite sonst zwei Jahre am Leben."""
NACH_TERMIN_TAGE = 7
SUCHWORTE_HOECHSTENS = 8
MELDUNGEN_FUER_KI = 12


def pflege_themen(
    highlights: list[dict[str, Any]],
    stand: Path,
    berichte: Path,
    heute: date,
    frage: Frage | None,
) -> None:
    """Führt laufende Themen nach, legt neue an und beendet, was ruht."""
    themen = themenspeicher.lade(stand)
    laufende = [t for t in themen if t.get("status") == "aktiv"]
    beendete = [t for t in themen if t.get("status") != "aktiv"]
    neue = [
        themenspeicher.eintrag(h, heute.isoformat()) for h in highlights if h.get("url")
    ]
    zuwachs = Counter({t["slug"]: _ordne_zu(t, neue) for t in laufende})

    fruehere = themenspeicher.aus_berichten(
        berichte, heute - timedelta(days=RUECKBLICK_TAGE), ohne={m["url"] for m in neue}
    )
    offene = [
        g
        for g in gruppen.finde_gruppen(neue, fruehere, heute)
        if not _mit_suchworten(g.worte, beendete) and not _schon_erfasst(g, laufende)
    ]
    for urteil, gruppe in _urteile(offene, laufende, frage):
        thema = _bekanntes(urteil, themen, laufende)
        if thema:
            zuwachs[thema["slug"]] += _nimm_auf(thema, gruppe.meldungen)
        else:
            thema = _neues(urteil, gruppe, heute)
            zuwachs[thema["slug"]] = len(gruppe.meldungen)
            themen.append(thema)
            laufende.append(thema)
            log.info("Neue Themenseite: %s", thema["title"])
        termin = _termin(urteil, heute)
        if termin and not thema.get("event_datum"):
            thema["event_datum"] = termin

    for thema in laufende:
        _altere(thema, zuwachs[thema["slug"]], heute)
    themenspeicher.speichere(stand, themen, heute)


def _ordne_zu(thema: Thema, neue: list[Eintrag]) -> int:
    passend = [
        m
        for m in neue
        if themenspeicher.passt_zum_thema(
            thema, m["headline"], m["operator"], m["title"], m["summary"]
        )
    ]
    return _nimm_auf(thema, passend)


def _nimm_auf(thema: Thema, meldungen: list[Eintrag]) -> int:
    """Behält die wichtigsten; liefert, wie viele Meldungen neu dazukamen."""
    bekannt = {m["url"] for m in thema["items"]}
    dazu: dict[str, Eintrag] = {}
    for m in meldungen:
        if m["url"] not in bekannt:
            dazu.setdefault(m["url"], m)
    if dazu:
        alle = sorted([*thema["items"], *dazu.values()], key=gruppen.rang, reverse=True)
        thema["items"] = alle[: themenspeicher.MELDUNGEN_HOECHSTENS]
    return len(dazu)


def _schon_erfasst(gruppe: Gruppe, laufende: list[Thema]) -> bool:
    """Das Archiv zeigt ein erkanntes Ereignis bei jedem Lauf wieder."""
    adressen = gruppe.adressen
    return any(
        len(adressen & {m["url"] for m in t["items"]}) / len(adressen)
        >= gruppen.DASSELBE_AB
        for t in laufende
    )


def _mit_suchworten(suchworte: list[str], themen: list[Thema]) -> Thema | None:
    """Ein Thema, das mindestens zwei dieser Suchwörter trägt."""
    gesucht = {w.lower().strip() for w in suchworte}
    for thema in themen:
        vorhanden = {str(w).lower().strip() for w in thema.get("keywords") or []}
        if len(gesucht & vorhanden) >= themenspeicher.MIND_SUCHWORTE:
            return thema
    return None


def _urteile(
    offene: list[Gruppe], laufende: list[Thema], frage: Frage | None
) -> list[tuple[dict[str, Any], Gruppe]]:
    """Die Gruppen, die laut KI ein Ereignis sind, mit Titel und Suchwörtern."""
    if not offene or frage is None:
        return []
    try:
        antwort = extract_json(
            frage(anweisungen.THEMENSEITE, _fragetext(offene, laufende))
        )
        if not isinstance(antwort, list):
            raise ValueError("keine Liste")
    except Exception as exc:  # noqa: BLE001 - die Pflege geht auch ohne KI weiter
        log.warning("Heute keine neue Themenseite, die KI fiel aus: %.200s", exc)
        return []
    urteile = []
    for urteil in antwort:
        if not isinstance(urteil, dict) or not urteil.get("thema"):
            continue
        try:
            nr = int(urteil["i"])
        except (KeyError, TypeError, ValueError, OverflowError):
            continue
        titel = " ".join(str(urteil.get("titel") or "").split())
        liste = urteil.get("suchwoerter")
        liste = liste if isinstance(liste, list) else []
        suchworte = [str(w) for w in liste if str(w).strip()]
        genug = len(suchworte) >= themenspeicher.MIND_SUCHWORTE
        if 0 <= nr < len(offene) and titel and genug:
            urteile.append(
                (urteil | {"titel": titel, "suchwoerter": suchworte}, offene[nr])
            )
    return urteile


def _fragetext(offene: list[Gruppe], laufende: list[Thema]) -> str:
    return json.dumps(
        {
            "laufende_themen": [
                {
                    "slug": t["slug"],
                    "titel": t.get("title"),
                    "suchwoerter": t.get("keywords") or [],
                }
                for t in laufende
            ],
            "kandidaten": [
                {
                    "i": nr,
                    "verbindende_woerter": g.worte,
                    "bevorstehendes_ereignis": g.bevorstehend,
                    "meldungen": [
                        {
                            "titel": m["headline"] or m["title"],
                            "zusammenfassung": m["summary"][:300],
                            "quelle": m["source"],
                        }
                        for m in g.meldungen[:MELDUNGEN_FUER_KI]
                    ],
                }
                for nr, g in enumerate(offene)
            ],
        },
        ensure_ascii=False,
    )


def _bekanntes(
    urteil: dict[str, Any], themen: list[Thema], laufende: list[Thema]
) -> Thema | None:
    """Das Thema, zu dem die Gruppe gehört: laut KI, nach Suchwörtern oder Titel.

    Nach dem Titel wird auch unter den beendeten gesucht, damit ein Ereignis nicht
    wiederkehrt.
    """
    for thema in laufende:
        if thema["slug"] == urteil.get("gehoert_zu"):
            return thema
    adresse = slug(urteil["titel"])
    return _mit_suchworten(urteil["suchwoerter"], laufende) or next(
        (t for t in themen if t.get("slug") == adresse), None
    )


def _neues(urteil: dict[str, Any], gruppe: Gruppe, heute: date) -> Thema:
    return {
        "slug": slug(urteil["titel"]),
        "title": urteil["titel"],
        "description": " ".join(str(urteil.get("leitsatz") or "").split()),
        "keywords": urteil["suchwoerter"][:SUCHWORTE_HOECHSTENS],
        "first_seen": heute.isoformat(),
        "last_active": heute.isoformat(),
        "runs_ohne_zuwachs": 0,
        "status": "aktiv",
        "items": gruppe.meldungen[: themenspeicher.MELDUNGEN_HOECHSTENS],
    }


def _termin(urteil: dict[str, Any], heute: date) -> str:
    """Der Tag eines bevorstehenden Ereignisses; Unglaubwürdiges zählt als keiner."""
    if not urteil.get("bevorstehend"):
        return ""
    try:
        termin = date.fromisoformat(str(urteil.get("event_datum")).strip())
    except ValueError:
        return ""
    bald = heute <= termin <= heute + timedelta(days=TERMIN_HOECHSTENS_TAGE)
    return termin.isoformat() if bald else ""


def _altere(thema: Thema, zuwachs: int, heute: date) -> None:
    """Zählt stille Läufe; rund um einen Termin nicht, das Echo kommt erst mit ihm."""
    if zuwachs >= MIND_ZUWACHS:
        thema["runs_ohne_zuwachs"] = 0
        thema["last_active"] = heute.isoformat()
        return
    termin = thema.get("event_datum")
    if termin and heute < date.fromisoformat(termin) + timedelta(days=NACH_TERMIN_TAGE):
        return
    thema["runs_ohne_zuwachs"] = int(thema.get("runs_ohne_zuwachs") or 0) + 1
    ruhe = heute - date.fromisoformat(thema["last_active"])
    if thema["runs_ohne_zuwachs"] >= STILLE_LAEUFE and ruhe.days >= RUHE_TAGE:
        thema["status"] = "beendet"
        thema["ended"] = heute.isoformat()
        log.info("Themenseite beendet: %s", thema.get("title"))
