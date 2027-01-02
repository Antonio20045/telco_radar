"""Wettbewerber: Die KI fasst zusammen, was unsere Hauptkonkurrenten gerade tun."""

from __future__ import annotations

import json
import logging
from concurrent.futures import ThreadPoolExecutor
from typing import Any

from ..config import Config
from ..models import Item
from ..textwerkzeug import begriffs_muster, extract_json
from . import anweisungen
from .ereignisse import Frage

log = logging.getLogger(__name__)

ARTIKEL_HOECHSTENS = 16
THEMEN_HOECHSTENS = 6
SCHRITTE_HOECHSTENS = 8
ANRISS_ZEICHEN = 240

Profil = dict[str, Any]


def beschreibe_wettbewerber(
    cfg: Config, meldungen: list[Item], frage: Frage, sprache: str
) -> list[Profil]:
    """Je Wettbewerber aus den Einstellungen ein Profil; ein Ausfall steht darin."""
    wettbewerber = [w for w in cfg.focus_competitors if w.get("name")]
    gleichzeitig = max(1, int(cfg.settings.get("llm_max_workers", 4)))
    with ThreadPoolExecutor(gleichzeitig) as pool:
        return list(
            pool.map(lambda w: _profil(w, meldungen, frage, sprache), wettbewerber)
        )


def _profil(
    wettbewerber: dict[str, Any], meldungen: list[Item], frage: Frage, sprache: str
) -> Profil:
    name = wettbewerber["name"]
    profil: Profil = {
        "name": name,
        "n_items": 0,
        "moves": [],
        "summary": "",
        "themes": [],
        "error": "",
    }
    anweisung = anweisungen.WETTBEWERBER.format(name=name, language=sprache)
    kopf = f'Recent telecom trade-press articles mentioning "{name}":\n'
    try:
        namen = [name, *(wettbewerber.get("aliases") or [])]
        artikel = _artikel_ueber(namen, meldungen)
        profil["n_items"] = len(artikel)
        if not artikel:
            return profil
        return profil | _lies(frage(anweisung, kopf + _als_text(artikel)))
    except Exception as exc:  # noqa: BLE001 - die Seite nennt den Ausfall
        log.error("Kein Profil zu %s: %s", name, exc)
        return profil | {"error": f"{type(exc).__name__}: {exc}"}


def _artikel_ueber(namen: list[str], meldungen: list[Item]) -> list[Item]:
    """Die neuesten Artikel, die einen der Namen nennen; undatierte stehen hinten."""
    muster = begriffs_muster(namen)
    treffer: dict[str, Item] = {}
    for m in meldungen:
        if muster and muster.search(f"{m.title} {m.summary or ''}"):
            treffer.setdefault(m.url, m)
    neueste = sorted(
        treffer.values(),
        key=lambda m: m.published.timestamp() if m.published else 0,
        reverse=True,
    )
    return neueste[:ARTIKEL_HOECHSTENS]


def _als_text(artikel: list[Item]) -> str:
    zeilen = [
        {
            "title": m.title,
            "source": m.source_name,
            "date": m.published.date().isoformat() if m.published else None,
            "url": m.url,
            "snippet": m.summary[:ANRISS_ZEICHEN],
        }
        for m in artikel
    ]
    return json.dumps(zeilen, ensure_ascii=False)


def _lies(antwort: str) -> Profil:
    angaben = extract_json(antwort)
    schritte = [s for s in angaben.get("moves") or [] if isinstance(s, dict)]
    return {
        "summary": str(angaben.get("summary") or ""),
        "themes": [str(t) for t in angaben.get("themes") or []][:THEMEN_HOECHSTENS],
        "moves": [
            {
                "title": str(s.get("title") or ""),
                "url": str(s.get("url") or ""),
                "category": str(s.get("category") or "Sonstiges"),
                "note": str(s.get("note") or ""),
            }
            for s in schritte[:SCHRITTE_HOECHSTENS]
        ],
    }
