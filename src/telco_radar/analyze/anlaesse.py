"""Feste Themenseiten fuer bekannte grosse Ereignisse (`config/anlaesse.yaml`).

Ohne Modell: ein Anlass wird zur Seite, sobald genug bewertete Meldungen
eines seiner Suchwoerter tragen. Gelesen werden die Berichte unter
`data/reports/`, also auch Meldungen frueherer Laeufe. Die Seite steht im
selben Speicher wie die erkannten Themen (`themen_store`), mit `art`
"anlass"; sie endet, wenn der Anlass vorbei ist oder zu wenig traegt.
"""

from __future__ import annotations

import json
import logging
import re
from datetime import date, timedelta
from pathlib import Path

import yaml

from .themen_store import lade_store, speichere_store

log = logging.getLogger(__name__)

DATEI = "anlaesse.yaml"
ART = "anlass"
LAUFEND_TAGE = 14
NACHLAUF_TAGE = 14
MIND_MELDUNGEN = 4
MAX_MELDUNGEN = 80
_TRENNER = re.compile(r"[-_/]+")


def lade(root: Path) -> list[dict]:
    """Die Anlaesse aus der Konfiguration; fehlt die Datei, keine."""
    pfad = Path(root) / "config" / DATEI
    if not pfad.exists():
        return []
    daten = yaml.safe_load(pfad.read_text(encoding="utf-8")) or {}
    return [a for a in daten.get("anlaesse") or [] if a.get("slug")]


def _norm(text: str) -> str:
    return " ".join(_TRENNER.sub(" ", (text or "").lower()).split())


def muster(suchwoerter) -> re.Pattern | None:
    """Ein Muster fuer alle Suchwoerter, Bindestrich gleich Leerzeichen."""
    teile = sorted({_norm(w) for w in suchwoerter or [] if _norm(w)}, key=len)
    if not teile:
        return None
    alternativen = "|".join(re.escape(t) for t in reversed(teile))
    return re.compile(r"(?<!\w)(?:" + alternativen + r")(?!\w)")


def trifft(h: dict, m: re.Pattern) -> bool:
    """Ob Schlagzeile, Originaltitel oder Kurztext ein Suchwort tragen."""
    text = " ".join(str(h.get(k) or "") for k in ("headline", "title", "summary"))
    return bool(m.search(_norm(text)))


def _md(jahr: int, wert: str) -> date:
    monat, tag = (int(x) for x in str(wert).split("-"))
    return date(jahr, monat, tag)


def fenster(anlass: dict, heute: date) -> tuple[date, date, bool]:
    """(von, bis, aktiv_moeglich): welche Meldungsdaten zaehlen, und ob
    der Anlass heute ueberhaupt laufen kann."""
    zeitraum = anlass.get("zeitraum")
    if not zeitraum:
        return heute - timedelta(days=LAUFEND_TAGE), heute, True
    von = _md(heute.year, zeitraum["von"])
    bis = _md(heute.year, zeitraum["bis"])
    if heute < von:
        von, bis = (
            _md(heute.year - 1, zeitraum["von"]),
            _md(heute.year - 1, zeitraum["bis"]),
        )
    return von, bis, von <= heute <= bis + timedelta(days=NACHLAUF_TAGE)


def berichts_meldungen(reports_dir: Path, ab: date) -> list[dict]:
    """Alle bewerteten Meldungen der Berichte ab `ab`, je Adresse einmal
    (die neueste Ausgabe gilt), jede mit `_woche` = Ausgabedatum."""
    out: list[dict] = []
    gesehen: set[str] = set()
    for pfad in sorted(Path(reports_dir).glob("*.json"), reverse=True):
        if (
            not re.fullmatch(r"\d{4}-\d{2}-\d{2}", pfad.stem)
            or pfad.stem < ab.isoformat()
        ):
            continue
        try:
            daten = json.loads(pfad.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            log.warning("Bericht unlesbar, fuer Anlaesse uebersprungen: %s", pfad)
            continue
        for bereich in (daten.get("regions") or {}).values():
            for h in (bereich or {}).get("highlights") or []:
                url = (h or {}).get("url") or ""
                if url and url not in gesehen:
                    gesehen.add(url)
                    out.append(dict(h, _woche=pfad.stem))
    return out


def _datum(h: dict) -> date | None:
    for wert in (h.get("date"), h.get("_woche")):
        try:
            return date.fromisoformat(str(wert or "")[:10])
        except ValueError:
            continue
    return None


def _eintrag(h: dict) -> dict:
    item = {
        k: h.get(k) or ""
        for k in ("url", "title", "headline", "summary", "operator", "source", "date")
    }
    item["week"] = h.get("_woche") or ""
    item["relevance"] = h.get("relevance") or 0
    for feld in ("image", "image_w", "image_h"):
        if h.get(feld):
            item[feld] = h[feld]
    return item


def pflege(
    state_dir: Path,
    reports_dir: Path,
    root: Path,
    heute: str,
    aktuelle: list[dict] | None = None,
) -> dict:
    """Ein Lauf Anlasspflege; schreibt den Themenspeicher, gibt eine Bilanz.

    `aktuelle` sind die Meldungen dieses Laufs, deren Bericht noch nicht
    geschrieben ist; sie gehen vor gleichlautenden Adressen aus dem Archiv."""
    tag = date.fromisoformat(heute)
    anlaesse = lade(root)
    store = lade_store(state_dir)
    themen: list[dict] = store.get("topics") or []
    fruehestes = min([fenster(a, tag)[0] for a in anlaesse], default=tag)
    neu = [dict(h, _woche=heute) for h in aktuelle or [] if h.get("url")]
    bekannt = {h["url"] for h in neu}
    meldungen = neu + [
        h
        for h in berichts_meldungen(reports_dir, fruehestes - timedelta(days=7))
        if h["url"] not in bekannt
    ]
    bilanz: dict[str, int] = {}
    for anlass in anlaesse:
        von, bis, moeglich = fenster(anlass, tag)
        m = muster(anlass.get("suchwoerter"))
        if m is None:
            continue
        passend = [
            h
            for h in meldungen
            if trifft(h, m) and (d := _datum(h)) is not None and von <= d <= bis
        ]
        slug = anlass["slug"] + (f"-{von.year}" if anlass.get("zeitraum") else "")
        thema = next((t for t in themen if t.get("slug") == slug), None)
        aktiv = moeglich and len(passend) >= int(
            anlass.get("mindestens") or MIND_MELDUNGEN
        )
        bilanz[slug] = len(passend) if aktiv else 0
        if not aktiv:
            if thema is not None and thema.get("status") == "aktiv":
                thema["status"] = "beendet"
                thema["ended"] = heute
            continue
        passend.sort(
            key=lambda h: (str(_datum(h)), int(h.get("relevance") or 0)), reverse=True
        )
        if thema is None:
            thema = {"slug": slug, "art": ART}
            themen.append(thema)
        thema.update(
            {
                "art": ART,
                "title": anlass.get("titel") or slug,
                "description": anlass.get("leitsatz") or "",
                "keywords": list(anlass.get("suchwoerter") or []),
                "first_seen": min(str(_datum(h)) for h in passend),
                "last_active": heute,
                "status": "aktiv",
                "runs_ohne_zuwachs": 0,
                "items": [_eintrag(h) for h in passend[:MAX_MELDUNGEN]],
            }
        )
        thema.pop("ended", None)
    store["topics"] = themen
    store["updated"] = heute
    speichere_store(state_dir, store)
    return bilanz
