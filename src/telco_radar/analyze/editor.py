"""Editor agent: synthesizes regional analyses into one global market report.

Gets the list of previously reported topics as "do not repeat" memory.
If no LLM is available, build_digest() produces a deterministic raw digest
so the pipeline always delivers something useful.
"""

from __future__ import annotations

import json
import logging
from collections import defaultdict
from datetime import date

from ..models import Item
from .llm import complete

log = logging.getLogger(__name__)


class EditorialBriefingError(RuntimeError):
    """Raised when the editor output is not a publishable weekly briefing.

    `grund` benennt maschinenlesbar, WAS nicht stimmte ("gliederung" oder
    "empfehlungen"). Der Korrekturversuch braucht das: einem Bericht, der an
    den Vodafone-Empfehlungen scheitert, die Ueberschriften zu diktieren,
    laesst ihn ein zweites Mal am selben Punkt scheitern - genau das ist im
    Test vom 04.08.2026 passiert.
    """

    def __init__(self, message: str, grund: str = "gliederung"):
        super().__init__(message)
        self.grund = grund


EDITOR_SYSTEM = """\
You are the chief editor of "Telco Radar", a weekly global
competitive-intelligence briefing. The point of this briefing is simple:
show what telecommunications companies around the world did this week and
which patterns become visible across regions and operators.

You receive the assessments of your regional analyst team (JSON) plus a list
of topics ALREADY covered in previous editions.

Write the briefing in {language} as clean Markdown (no top-level H1; start
with H2 sections). Your readers are managers WITHOUT a technical or AI
background: write plainly, spell out abbreviations on first use, and explain
the concrete customer offer or project. This is market observation, not a
recommendation memo. Direct, factual sentences.
No filler, no marketing phrases, no "in der heutigen schnelllebigen Welt".

Structure exactly:

## Auf einen Blick
Exactly 3 bullet points, one sentence each: the three things a manager with
30 seconds must take away this week.

## Das Wichtigste
4-6 sentences: the most important competitor developments worldwide this week
and the overall picture they form. Name operators and concrete moves.

## Die wichtigsten Signale
The 6-10 most relevant items across all regions (relevance 5 first, then 4).
Per item:
**Operator - Titel** (Kategorie, Dringlichkeit X/5)
2-3 sentences of detail (what happened, with numbers/prices/dates when given).
Source as [Quelle](url).

## <one H2 section per region that has highlights, using the region name>
2-3 sentence regional summary, then the remaining items compact
(1-2 sentences each, always with [Quelle](url)).

{themenabschnitt}
## Muster der Woche
2-4 cross-regional patterns in this week's data (e.g. "mehrere Betreiber
buendeln KI-Assistenten in Consumer-Tarife"). Reference the supporting
operators by name.

Rules:
- NEVER re-report a topic from the "already covered" list unless there is a
  genuinely NEW development - then frame it explicitly as "Update zu ...".
- No invented facts, no padding. If a region has nothing relevant, omit it.
- Every factual claim that has a source must carry its [Quelle](url).
- Do not write recommendations, action items or "Fuer Vodafone" sections.
- Keep the whole briefing under ~1900 words.

After the Markdown, output the line ===TOPICS=== followed by a JSON array of
short topic strings (operator + subject) for every item you covered, so the
system can remember them and never repeat them.
"""

THEMEN_ABSCHNITT = """
## Technologie, Geräte & Regulierung
The theme sections below ("{themen}") are NOT operators - they are suppliers,
device and chip makers, AI providers, satellite operators and regulators.
Give them ONE joint section of 4-8 sentences: what changed in the operators'
supply chain, in the devices their customers buy and in the rules they work
under, and what those changes have in common. Name the companies and the
concrete announcement, always with [Quelle](url). Do NOT list every item -
pick what actually moves a network operator. Never present these companies as
Vodafone's competitors.
"""

THEMEN_UEBERSCHRIFT = "## technologie, geraete & regulierung"


def synthesize(
    regional: dict[str, dict],
    already_covered: list[str],
    model: str,
    language: str = "Deutsch",
    themenbereiche: list[str] | None = None,
) -> tuple[str, list[str]]:
    """Run the editor. Returns (markdown_report, covered_topics).

    `themenbereiche` sind die Anzeigenamen der Themenfelder, die in DIESEM
    Lauf bewertete Meldungen haben (z. B. ["KI & Modelle", "Netzausruester"]).
    Ist die Liste leer, verhaelt sich der Editor exakt wie vorher.
    """
    payload = {
        "regional_analyses": regional,
        "already_covered_topics": already_covered[-300:],
    }
    user = json.dumps(payload, ensure_ascii=False)
    n_highlights = sum(len(r.get("highlights") or []) for r in regional.values())
    log.info(
        "Editor prompt: %d highlights, %.0f KB (~%dk tokens), model=%s",
        n_highlights,
        len(user) / 1024,
        len(user) // 4000,
        model,
    )
    themen = [t for t in (themenbereiche or []) if t]
    system = EDITOR_SYSTEM.format(
        language=language,
        themenabschnitt=(
            THEMEN_ABSCHNITT.format(themen='", "'.join(themen)) if themen else ""
        ),
    )
    pflicht = frozenset({THEMEN_UEBERSCHRIFT}) if themen else frozenset()
    try:
        return _ein_versuch(system, user, model, pflicht)
    except EditorialBriefingError as exc:
        log.warning("Editor-Ausgabe abgelehnt (%s) - ein Korrekturversuch", exc)
        nachfassen = NACHFASSEN[exc.grund]
        if exc.grund == "gliederung" and themen:
            nachfassen += "## Technologie, Geräte & Regulierung\n"
        return _ein_versuch(system + nachfassen, user, model, pflicht)


NACHFASSEN = {
    "gliederung": """

WICHTIG - der vorherige Versuch wurde verworfen, weil die Gliederung nicht
stimmte. Die Ueberschriften muessen WOERTLICH und als H2 ("## ") vorkommen,
in genau dieser Schreibweise, ohne Nummerierung und ohne Zusaetze:

## Auf einen Blick
## Das Wichtigste
## Die wichtigsten Signale
## Muster der Woche

Beginne die Antwort unmittelbar mit "## Auf einen Blick" - kein Vorwort, kein
Titel, kein Code-Block darum.
""",
    "empfehlungen": """

WICHTIG - der vorherige Versuch wurde verworfen, weil er Vodafone Ratschlaege
gegeben hat. Dieser Bericht ist reine Marktbeobachtung fuer ein Publikum, das
selbst entscheidet. Verboten sind deshalb:
  - jeder Abschnitt oder Satz, der sagt, was Vodafone tun sollte oder koennte
  - Formulierungen wie "Empfehlungen fuer Vodafone", "Fuer Vodafone:",
    "Vodafone sollte", "Vodafone koennte"
  - Handlungsempfehlungen, Massnahmen, To-dos, "Implikationen fuer uns"

Vodafone darf vorkommen - aber nur als beobachteter Marktteilnehmer, genau
wie jeder andere Betreiber ("Vodafone hat X angekuendigt"). Schreibe, WAS
passiert ist, nicht, was jemand daraus machen soll.
""",
}

EDITOR_MAX_TOKENS = 32000


def _ein_versuch(
    system: str, user: str, model: str, zusatz_pflicht: frozenset[str] = frozenset()
) -> tuple[str, list[str]]:
    raw = complete(system, user, model=model, max_tokens=EDITOR_MAX_TOKENS)

    topics: list[str] = []
    markdown = raw
    if "===TOPICS===" in raw:
        markdown, _, tail = raw.partition("===TOPICS===")
        try:
            parsed = json.loads(tail.strip().strip("`"))
            if isinstance(parsed, list):
                topics = [str(t) for t in parsed]
        except json.JSONDecodeError:
            log.warning("Editor topic list unparseable - continuing without")
    markdown = markdown.strip()
    if markdown.startswith("```"):
        markdown = markdown.split("\n", 1)[-1]
        if markdown.rstrip().endswith("```"):
            markdown = markdown.rstrip()[:-3].rstrip()
    validate_editorial_briefing(markdown, zusatz_pflicht)
    return markdown, topics


def validate_editorial_briefing(
    markdown: str, zusatz_pflicht: frozenset[str] = frozenset()
) -> None:
    """Reject a raw source list before it can replace the public report.

    A technical outage at the free model provider must leave the last good
    briefing online, not turn the homepage into a list of collected links.

    `zusatz_pflicht` enthaelt Ueberschriften, die NUR in bestimmten Laeufen
    Pflicht sind - aktuell der Themenabschnitt, der genau dann verlangt wird,
    wenn synthesize() ihn auch in den Prompt geschrieben hat. Prompt und
    Pruefung haengen deshalb am selben Schalter; wer den einen aendert, aendert
    den anderen mit.
    """
    headings = {
        line.strip().lower().replace("ä", "ae").replace("ö", "oe").replace("ü", "ue")
        for line in markdown.splitlines()
        if line.strip().startswith("## ")
    }
    required = {
        "## auf einen blick",
        "## das wichtigste",
        "## die wichtigsten signale",
        "## muster der woche",
    } | set(zusatz_pflicht)
    missing = required - headings
    if missing or "## wochenueberblick" in headings:
        detail = ", ".join(sorted(missing)) or "Roh-Digest erkannt"
        gefunden = ", ".join(sorted(headings)[:8]) or "keine H2-Ueberschrift"
        anfang = " ".join(markdown[:300].split())
        raise EditorialBriefingError(
            f"Editor output is not a publishable weekly briefing ({detail}). "
            f"Gefunden: {gefunden}. Anfang: {anfang!r}"
        )
    lowered = markdown.lower().replace("ä", "ae").replace("ö", "oe").replace("ü", "ue")
    for phrase in (
        "empfehlungen fuer vodafone",
        "fuer vodafone:",
        "vodafone sollte",
        "vodafone koennte",
    ):
        pos = lowered.find(phrase)
        if pos < 0:
            continue
        stelle = " ".join(markdown[max(0, pos - 80) : pos + 120].split())
        raise EditorialBriefingError(
            f"Editor output contains Vodafone recommendations "
            f"({phrase!r}). Stelle: ...{stelle}...",
            grund="empfehlungen",
        )


def build_digest(
    items_by_region: dict[str, list[Item]],
    region_names: dict[str, str],
    llm_was_available: bool = False,
    include_note: bool = True,
) -> tuple[str, list[str]]:
    """No-LLM fallback: deterministic digest of all new items.

    `include_note` is False when the caller already explains upstream why the
    digest is raw - otherwise the page carries two notes that say the same
    thing in different words.
    """
    if llm_was_available:
        lines = ["## Wochenueberblick", ""]
    elif not include_note:
        lines = ["## Roh-Digest (ohne redaktionelle Verdichtung)", ""]
    else:
        lines = [
            "## Roh-Digest (ohne KI-Analyse)",
            "",
            "_In diesem Lauf hat keine KI gelesen. Dies ist die ungefilterte Liste "
            "aller neuen Meldungen mit ihren Originalquellen._",
            "",
        ]
    topics: list[str] = []
    for region_key in sorted(items_by_region, key=lambda k: -len(items_by_region[k])):
        items = items_by_region[region_key]
        if not items:
            continue
        lines.append(
            f"### {region_names.get(region_key, region_key)} ({len(items)} neu)"
        )
        lines.append("")
        by_op: dict[str, list[Item]] = defaultdict(list)
        for item in items:
            by_op[item.operator or item.source_name].append(item)
        for op in sorted(by_op):
            for item in by_op[op][:10]:
                dt = f" ({item.published.date().isoformat()})" if item.published else ""
                lines.append(f"- **{op}**: [{item.title}]({item.url}){dt}")
                topics.append(f"{op}: {item.title[:120]}")
            if len(by_op[op]) > 10:
                lines.append(f"  - _... und {len(by_op[op]) - 10} weitere_")
        lines.append("")
    if not topics:
        lines.append("_Keine neuen Meldungen in diesem Zeitraum._")
    return "\n".join(lines), topics


def report_header(report_date: date, stats: dict) -> str:
    return (
        f"# Telco Radar - {report_date.isoformat()}\n\n"
        f"_Quellen abgefragt: {stats.get('sources_ok', 0)} ok / "
        f"{stats.get('sources_failed', 0)} fehlgeschlagen · "
        f"Meldungen gesammelt: {stats.get('collected', 0)} · "
        f"davon neu: {stats.get('new', 0)}_\n\n"
    )
