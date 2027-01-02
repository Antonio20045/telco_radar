"""Redaktion: Die KI schreibt aus den bewerteten Meldungen den Bericht.

Taugt er nicht, bekommt sie einen zweiten Versuch. Danach erscheint die Liste der
Quellen, damit die Website auch ohne KI etwas Neues zeigt.
"""

from __future__ import annotations

import json
import logging
from collections import defaultdict
from dataclasses import dataclass, field

from ..config import Config
from ..models import Item
from . import anweisungen
from .bewerten import Ki, Urteil
from .ereignisse import Frage
from .vorsortieren import Bereiche

log = logging.getLogger(__name__)

JE_BETREIBER_HOECHSTENS = 10
THEMENABSCHNITT = "## Technologie, Geräte & Regulierung"
_PFLICHT = {
    "## auf einen blick",
    "## das wichtigste",
    "## die wichtigsten signale",
    "## muster der woche",
}
_ROHLISTE = "## wochenueberblick"
_RATSCHLAEGE = (
    "empfehlungen fuer vodafone",
    "fuer vodafone:",
    "vodafone sollte",
    "vodafone koennte",
)
"""Die Website berichtet, sie berät nicht."""

_AUSFALL = """\
## Redaktions-Fallback

> Die aktuelle Quellenliste konnte wegen einer vorübergehenden Störung des \
Analyse-Dienstes nicht redaktionell verdichtet werden. Die Links und Meldungen \
stammen trotzdem aus diesem Lauf; die automatische Redaktion wird im nächsten Lauf \
erneut versucht.

## Roh-Digest (ohne redaktionelle Verdichtung)

"""
_OHNE_KI = """\
## Roh-Digest (ohne KI-Analyse)

_In diesem Lauf hat keine KI gelesen. Dies ist die ungefilterte Liste aller neuen \
Meldungen mit ihren Originalquellen._

"""
_ERSTER_LAUF = """\
> **Erster Lauf (Baseline):** Alle Quellen wurden initial eingelesen. Ab dem \
naechsten Lauf erscheinen nur noch wirklich neue Meldungen.

"""
_NICHTS_NEUES = """\
## Wochenueberblick

_Keine neuen Meldungen in diesem Zeitraum._"""


@dataclass(frozen=True)
class Bericht:
    """Der Text in Markdown; ``themen`` soll die KI beim nächsten Mal auslassen."""

    text: str
    themen: list[str] = field(default_factory=list)
    von_ki: bool = False


def redigiere(
    urteil: Urteil,
    bereiche: Bereiche,
    cfg: Config,
    ki: Ki,
    berichtet: list[str],
    sprache: str,
) -> Bericht:
    """Der Bericht der KI, bei einem Ausfall die Liste der Quellen."""
    themenfelder = [
        name
        for name in cfg.theme_names.values()
        if urteil.bereiche.get(name, {}).get("highlights")
    ]
    zusatz = anweisungen.BERICHT_THEMENFELDER.format(themen='", "'.join(themenfelder))
    anweisung = anweisungen.BERICHT.format(
        language=sprache, themenabschnitt=zusatz if themenfelder else ""
    )
    eingabe = json.dumps(
        {"regional_analyses": urteil.bereiche, "already_covered_topics": berichtet},
        ensure_ascii=False,
    )
    try:
        return _schreibe(ki.redaktion, anweisung, eingabe, bool(themenfelder))
    except Exception as exc:  # noqa: BLE001 - die Quellenliste erscheint trotzdem
        log.warning("Kein Bericht der KI, es erscheint die Quellenliste: %.300s", exc)
        return Bericht(_AUSFALL + _quellenliste(bereiche, cfg))


def ohne_redaktion(bereiche: Bereiche, cfg: Config, erster_lauf: bool) -> Bericht:
    """Die Liste der Quellen, für einen Lauf ohne KI oder ohne neue Meldungen."""
    if any(bereiche.values()):
        text = _OHNE_KI + _quellenliste(bereiche, cfg)
    else:
        text = _NICHTS_NEUES
    return Bericht((_ERSTER_LAUF if erster_lauf else "") + text)


def _schreibe(frage: Frage, anweisung: str, eingabe: str, mit_themen: bool) -> Bericht:
    bericht = _lies(frage(anweisung, eingabe))
    mangel = _mangel(bericht.text, mit_themen)
    if mangel:
        art, stelle = mangel
        log.warning("Bericht abgelehnt (%s), zweiter Versuch: %s", art, stelle)
        hinweis = anweisungen.NACHFASSEN[art]
        if art == "gliederung" and mit_themen:
            hinweis += f"{THEMENABSCHNITT}\n"
        bericht = _lies(frage(anweisung + hinweis, eingabe))
        mangel = _mangel(bericht.text, mit_themen)
    if mangel:
        raise ValueError(f"auch der zweite Bericht taugt nicht: {mangel}")
    return bericht


def _lies(antwort: str) -> Bericht:
    """Trennt den Bericht von der Themenliste und packt ihn aus."""
    text, _, liste = antwort.partition("===TOPICS===")
    try:
        themen = json.loads(liste.strip().strip("`"))
    except json.JSONDecodeError:
        themen = None
    if not isinstance(themen, list):
        log.warning("Die KI nennt keine lesbare Themenliste")
        themen = []
    text = text.strip()
    if text.startswith("```"):
        text = text.partition("\n")[2].removesuffix("```").rstrip()
    return Bericht(text, [str(t) for t in themen], von_ki=True)


def _mangel(text: str, mit_themen: bool) -> tuple[str, str] | None:
    """Was am Bericht nicht stimmt, als Schlüssel in ``NACHFASSEN``, und wo."""
    klein = _ohne_umlaute(text)
    zeilen = (zeile.strip() for zeile in klein.splitlines())
    ueberschriften = {zeile for zeile in zeilen if zeile.startswith("## ")}
    pflicht = _PFLICHT | ({_ohne_umlaute(THEMENABSCHNITT)} if mit_themen else set())
    fehlend = pflicht - ueberschriften
    if fehlend or _ROHLISTE in ueberschriften:
        return "gliederung", f"es fehlt {sorted(fehlend)}, Anfang {text[:300]!r}"
    for ratschlag in _RATSCHLAEGE:
        stelle = klein.find(ratschlag)
        if stelle >= 0:
            umfeld = klein[max(0, stelle - 80) : stelle + 120]
            return "empfehlungen", repr(umfeld)
    return None


def _ohne_umlaute(text: str) -> str:
    return text.lower().replace("ä", "ae").replace("ö", "oe").replace("ü", "ue")


def _quellenliste(bereiche: Bereiche, cfg: Config) -> str:
    """Alle Meldungen je Bereich und Betreiber, der größte Bereich zuerst."""
    zeilen = []
    for bereich in sorted(bereiche, key=lambda b: -len(bereiche[b])):
        meldungen = bereiche[bereich]
        name = cfg.bereich_names.get(bereich, bereich)
        zeilen += [f"### {name} ({len(meldungen)} neu)", ""]
        je_betreiber: defaultdict[str, list[Item]] = defaultdict(list)
        for m in meldungen:
            je_betreiber[m.operator or m.source_name].append(m)
        for betreiber, seine in sorted(je_betreiber.items()):
            for m in seine[:JE_BETREIBER_HOECHSTENS]:
                tag = f" ({m.published.date().isoformat()})" if m.published else ""
                zeilen.append(f"- **{betreiber}**: [{m.title}]({m.url}){tag}")
            weitere = len(seine) - JE_BETREIBER_HOECHSTENS
            if weitere > 0:
                zeilen.append(f"  - _... und {weitere} weitere_")
        zeilen.append("")
    return "\n".join(zeilen)
