"""Der Wochentext über die laufenden Aktionen, von der KI oder als schlichte Liste."""

from __future__ import annotations

import json
import re
from collections import defaultdict
from collections.abc import Callable
from typing import Any

from ..analyze.begriffe import DIGEST_MARKER

_ANWEISUNG = """\
Du bist Redakteur fuer einen deutschsprachigen woechentlichen Ueberblick ueber
aktuelle Tarif- und Kampagnenaktionen deutscher Mobilfunkanbieter -
Netzbetreiber UND ihre Discount-/Zweitmarken (Festnetz, Kabel und Glasfaser
werden hier bewusst nicht beobachtet).

Die Leser sind Vodafone-Manager ohne technischen Hintergrund. Ordne ein, was
gerade im deutschen Markt an Rabatt-, Bundle- und Wechsleraktionen laeuft -
gruppiere nach Themen oder Mustern (z. B. "Rabattschlacht bei den
Discountern", "Datenvolumen-Boni", "Wechslerpraemien"), nicht nach einzelnen
SKUs oder Anbietern der Reihe nach.

Nenne KEINE exakten Preise oder Rabattbetraege als dauerhaft gueltig - jede
Aktion aendert sich schnell. Beschreibe die Mechanik ("bietet befristet
zusaetzliches Datenvolumen", "senkt den Einstiegspreis fuer Neukunden",
"zahlt eine Wechslerpraemie") und verweise fuer die aktuelle Zahl auf die
Quelle. Erfinde nichts, was nicht in den gelieferten Daten steht.

Ordne kurz und neutral ein, warum eine Entwicklung fuer den deutschen Markt
bemerkenswert ist (z. B. weil mehrere Anbieter gleichzeitig nachziehen, oder
weil ein Discounter besonders aggressiv wird). Das ist Marktbeobachtung,
keine Handlungsempfehlung: keine Formulierungen wie "Vodafone sollte",
"Vodafone koennte" oder "Empfehlung".

Antworte ausschliesslich mit sauberem Markdown, ohne H1 und ohne Vorwort.
Verwende exakt diese H2-Ueberschriften:

## Was diese Woche auffaellt
3 bis 5 zusammenhaengende Absaetze. Beginne sofort mit den Anbietern und
Aktionen aus den Daten, gruppiert nach Themen/Mustern. Nenne Anbieter beim
Namen und verknuepfe jede konkrete Aussage mit der passenden Quelle.

## Quellenbasis
Liste die verwendeten Aktionen als [Anbieter – Kurzbezeichnung](URL), mit
Stand-Datum.

Regeln:
- Jede Aussage ueber einen Anbieter braucht einen Link auf eine exakte URL
  aus den gelieferten Daten.
- Keine erfundenen Preise, Rabattbetraege oder Enddaten.
- Keine Handlungsempfehlung fuer Vodafone ("Vodafone sollte/koennte").
- Manche Eintraege tragen ein Feld "wichtigkeit" (0-100). Nutze es nur als
  Hinweis darauf, womit du anfaengst - nenne die Zahl NIE im Text.
- Maximal etwa 900 Woerter.

Berichtssprache: Deutsch.
"""

_PFLICHTTEILE = {"## was diese woche auffaellt", "## quellenbasis"}
_RATSCHLAG = re.compile(r"vodafone (?:sollte|könnte|koennte|muss)|empfehlung:", re.I)
_LINK = re.compile(r"\[[^\]]*\]\([^)]*\)")
_UMLAUTE = str.maketrans({"ä": "ae", "ö": "oe", "ü": "ue", "ß": "ss"})


class BerichtUnbrauchbar(ValueError):
    """Dem Text der KI fehlt ein Pflichtteil oder er gibt Rat."""


def schreibe_bericht(
    aktive: list[dict[str, Any]], frage: Callable[[str, str], str]
) -> str:
    """Der Text der KI; ist er unbrauchbar, wirft der Aufruf."""
    nach_punkten = sorted(aktive, key=lambda e: -(e.get("score") or 0))
    auftrag = [
        {
            "anbieter": e["brand"],
            "titel": e["headline"],
            "beschreibung": e["description"],
            "gueltig_bis": e.get("valid_until") or "",
            "quelle": e["url"],
            "seit": e["first_seen"],
            "geprueft": e["last_verified"],
        }
        | ({"wichtigkeit": e["score"]} if e.get("score") is not None else {})
        for e in nach_punkten
    ]
    text = frage(_ANWEISUNG, json.dumps(auftrag, ensure_ascii=False)).strip()
    _pruefe(text)
    return text


def liste(aktive: list[dict[str, Any]]) -> str:
    """Die Aktionen ohne KI: je Marke höchstens vier, darunter die Quellen."""
    if not aktive:
        return """\
## Was diese Woche auffaellt

Im aktuellen Beobachtungszeitraum liegt keine belegte aktive Aktion vor.

## Quellenbasis

- Noch keine belegte aktive Aktion vorhanden.
"""
    neueste = sorted(
        aktive, key=lambda e: (e["last_verified"], e["first_seen"]), reverse=True
    )
    je_marke: defaultdict[str, list[str]] = defaultdict(list)
    for e in neueste:
        je_marke[e["brand"]].append(f"[{e['headline']}]({e['url']})")
    marken = [f"**{m}:** {'; '.join(links[:4])}.\n" for m, links in je_marke.items()]
    quellen = [
        f"- [{e['brand']} – {e['headline']}]({e['url']})"
        + (f" · gueltig bis {e['valid_until']}" if e.get("valid_until") else "")
        for e in neueste[:20]
    ]
    return "\n".join(
        [
            "## Was diese Woche auffaellt\n",
            f"{DIGEST_MARKER} Aufgelistet stehen die beobachteten Aktionen je "
            "Anbieter, unredigiert und mit Quelle.\n",
            *marken,
            "## Quellenbasis\n",
            *quellen,
            "",
        ]
    )


def _pruefe(text: str) -> None:
    zeilen = {z.strip().lower().translate(_UMLAUTE) for z in text.splitlines()}
    if fehlend := _PFLICHTTEILE - zeilen:
        raise BerichtUnbrauchbar(f"Es fehlt: {', '.join(sorted(fehlend))}")
    if not _LINK.search(text):
        raise BerichtUnbrauchbar("Kein Link auf eine Quelle")
    if _RATSCHLAG.search(_LINK.sub("", text)):
        raise BerichtUnbrauchbar("Der Text gibt Vodafone einen Rat")
