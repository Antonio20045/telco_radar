"""Die Themenseiten und ihre Meldungen auf der Platte.

``highlight_topics.json`` hält laufende und beendete Themen. Beendete bleiben stehen,
damit dasselbe Ereignis nicht noch einmal entdeckt wird.
"""

from __future__ import annotations

import json
import logging
import re
from datetime import date
from pathlib import Path
from typing import Any

log = logging.getLogger(__name__)

DATEI = "highlight_topics.json"
MELDUNGEN_HOECHSTENS = 80
MIND_SUCHWORTE = 2
"""Mit einem allein stünde unter einem Samsung-Thema alles, was Samsung nennt."""

Thema = dict[str, Any]
Eintrag = dict[str, Any]
"""Eine Meldung, wie sie auf der Themenseite steht."""


def lade_themen(stand: Path) -> list[Thema]:
    """Die Themen, die gerade eine Seite haben, das zuletzt aktive zuerst."""
    laufend = [t for t in lade(stand) if t.get("status") == "aktiv" and t.get("items")]
    return sorted(
        laufend,
        key=lambda t: (t.get("last_active") or "", len(t["items"])),
        reverse=True,
    )


def passt_zum_thema(thema: Thema, *texte: str) -> bool:
    """Ob mindestens zwei Suchwörter des Themas als ganze Worte darin stehen.

    Ein Suchwort aus zwei Worten zählt nur innerhalb eines Textes, nicht über die
    Grenze zwischen Überschrift und Meldung hinweg.
    """
    text = " | ".join(texte).lower()
    worte = [
        " ".join(str(w or "").lower().split()) for w in thema.get("keywords") or []
    ]
    treffer = [
        w
        for w in worte
        if len(w) >= 2 and re.search(rf"(?<!\w){re.escape(w)}(?!\w)", text)
    ]
    return len(treffer) >= MIND_SUCHWORTE


def lade(stand: Path) -> list[Thema]:
    """Alle Themen; ein unlesbarer Speicher fängt leer an, statt den Lauf zu stoppen."""
    pfad = stand / DATEI
    if not pfad.exists():
        return []
    try:
        daten = json.loads(pfad.read_text("utf-8"))
    except (OSError, json.JSONDecodeError):
        log.warning("%s unlesbar, die Themen fangen neu an", pfad)
        return []
    themen = daten.get("topics") if isinstance(daten, dict) else None
    return themen if isinstance(themen, list) else []


def speichere(stand: Path, themen: list[Thema], heute: date) -> None:
    """Schreibt alle Themen zurück."""
    stand.mkdir(parents=True, exist_ok=True)
    inhalt = {"updated": heute.isoformat(), "topics": themen}
    text = json.dumps(inhalt, ensure_ascii=False, indent=1)
    (stand / DATEI).write_text(text, "utf-8")


def eintrag(meldung: dict[str, Any], woche: str) -> Eintrag:
    """Nur diese Felder: ``why_it_matters`` ist intern, die Themenseite öffentlich."""
    text = ("url", "title", "headline", "summary", "operator", "source", "date")
    bild = ("image", "image_w", "image_h")
    return {
        **{feld: meldung.get(feld) or "" for feld in text},
        "week": woche,
        "relevance": meldung.get("relevance") or 0,
        **{feld: meldung[feld] for feld in bild if meldung.get(feld)},
    }


def aus_berichten(berichte: Path, ab: date, ohne: set[str]) -> list[Eintrag]:
    """Die Meldungen der Berichte seit ``ab``, neueste zuerst, jede Adresse einmal.

    Was in ``ohne`` steht, hat der Lauf schon.
    """
    gesehen = set(ohne)
    gefunden = []
    for pfad in sorted(berichte.glob("????-??-??.json"), reverse=True):
        if pfad.stem < ab.isoformat():
            break
        try:
            daten = json.loads(pfad.read_text("utf-8"))
        except (OSError, ValueError):
            log.warning("Bericht unlesbar, für die Themen übergangen: %s", pfad)
            continue
        for bereich in (daten.get("regions") or {}).values():
            for meldung in (bereich or {}).get("highlights") or []:
                url = (meldung or {}).get("url")
                if url and url not in gesehen:
                    gesehen.add(url)
                    gefunden.append(eintrag(meldung, pfad.stem))
    return gefunden
