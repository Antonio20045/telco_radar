"""Dasselbe Ereignis aus mehreren Quellen ist eine Meldung mit Belegen.

Verglichen wird immer mit der führenden Meldung eines Ereignisses, nie mit einem
Beleg: Sonst verbinden einzelne gemeinsame Worte nach und nach alles mit allem.
"""

from __future__ import annotations

import json
import logging
from collections import defaultdict
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from itertools import zip_longest
from pathlib import Path
from typing import Any

from ..models import Item, normalize_url
from ..textwerkzeug import extract_json
from . import aehnlichkeit
from .aehnlichkeit import Merkmale, gemeinsam, worte

log = logging.getLogger(__name__)

ZEITFENSTER = timedelta(hours=72)
"""Was später kommt, ist eine neue Nachricht, etwa der Verkaufsstart nach der
Ankündigung."""
QUELLEN_HOECHSTENS = 8
FRAGEN_MINDESTENS, FRAGEN_HOECHSTENS = 40, 120
_KOPFZEILE = "# telco-radar Ereignisse - eines je Zeile\n"

Frage = Callable[[str, str], str]
"""Anweisung und Text hinein, Antwort der KI heraus."""

_ANWEISUNG = """\
Du pruefst, ob zwei Nachrichtenmeldungen DASSELBE EREIGNIS beschreiben.

Dasselbe Ereignis heisst: dieselbe Ankuendigung, derselbe Vertrag, dieselbe
Zahl, derselbe Vorfall - nur von zwei Redaktionen berichtet, moeglicherweise
in verschiedenen Sprachen.

NICHT dasselbe Ereignis sind:
- zwei Schritte derselben Sache (Ankuendigung und Verkaufsstart)
- zwei Meldungen ueber dieselbe Firma zu verschiedenen Themen
- eine Meldung und ein Hintergrundstueck, das sie nur erwaehnt

Antworte mit NUR diesem JSON, ohne Markdown:
{"gleich": true oder false}

Im Zweifel false.
"""


@dataclass(eq=False)
class Ereignis:
    """Eine führende Meldung und die weiteren, die dasselbe berichten."""

    meldung: Item
    merkmale: Merkmale
    belege: list[Item] = field(default_factory=list)

    @property
    def voll(self) -> bool:
        """Ob keine weitere Quelle mehr dazukommt."""
        return 1 + len(self.belege) >= QUELLEN_HOECHSTENS


class Ereignisgedaechtnis:
    """Worüber frühere Läufe berichtet haben; die Datei wächst nur."""

    def __init__(self, path: Path):
        self.path = path
        self._bekannt: dict[str, dict[str, Any]] = {}
        zeilen = path.read_text("utf-8").split("\n") if path.exists() else []
        for zeile in zeilen:
            try:
                satz = json.loads(zeile)
            except json.JSONDecodeError:
                continue
            if isinstance(satz, dict) and satz.get("canonical_url"):
                self._bekannt[satz["canonical_url"]] = satz

    def nachdrucke(self, ereignisse: list[Ereignis], jetzt: datetime) -> list[Ereignis]:
        """Die Ereignisse, über die in den letzten Tagen schon berichtet wurde."""
        frisch = [
            (frozenset(s.get("akteure") or []), worte(s.get("canonical_title") or ""))
            for s in self._bekannt.values()
            if _zuletzt(s) >= jetzt - ZEITFENSTER
        ]
        nachdrucke = []
        for e in ereignisse:
            namen = aehnlichkeit.namen(e.meldung)
            if any(
                namen & damals
                and gemeinsam(titel, e.merkmale.worte) >= aehnlichkeit.SICHER_AB
                for damals, titel in frisch
            ):
                nachdrucke.append(e)
        return nachdrucke

    def add(self, ereignisse: Iterable[Ereignis], jetzt: datetime) -> None:
        """Merkt sich die Ereignisse eines Laufs."""
        self.path.parent.mkdir(parents=True, exist_ok=True)
        zeilen = [] if self.path.exists() else [_KOPFZEILE]
        for e in ereignisse:
            namen = e.merkmale.namen or aehnlichkeit.namen(e.meldung)
            satz = {
                "canonical_url": normalize_url(e.meldung.url),
                "canonical_title": e.meldung.title[:200],
                "akteure": sorted(namen)[:8],
                "letztes_datum": jetzt.date().isoformat(),
            }
            zeilen.append(json.dumps(satz, ensure_ascii=False) + "\n")
        with self.path.open("a", encoding="utf-8") as datei:
            datei.writelines(zeilen)


def buendle(
    meldungen: list[Item], frage: Frage | None, fragen_hoechstens: int | None = None
) -> list[Ereignis]:
    """Fasst Meldungen zu Ereignissen zusammen; die neueste führt jedes an.

    Ähnliche Überschriften genügen. Zweifelsfälle, oft zwei Sprachen, entscheidet die
    KI; ohne ``frage`` bleiben sie getrennt.
    """
    meldungen = sorted(meldungen, key=_datum, reverse=True)
    ereignisse: list[Ereignis] = []
    zweifel: list[tuple[float, Ereignis, Ereignis]] = []
    for meldung, merkmale in zip(
        meldungen, aehnlichkeit.merkmale(meldungen), strict=True
    ):
        sicher, wert, ziel = _aehnlichstes(ereignisse, meldung, merkmale)
        if ziel and sicher:
            ziel.belege.append(meldung)
            continue
        neues = Ereignis(meldung, merkmale)
        ereignisse.append(neues)
        if ziel:
            zweifel.append((_aussicht(ziel.merkmale, merkmale, wert), ziel, neues))
    if frage:
        zweifel.sort(key=lambda z: z[0], reverse=True)
        if fragen_hoechstens is None:
            viertel = min(FRAGEN_HOECHSTENS, len(meldungen) // 4)
            fragen_hoechstens = max(FRAGEN_MINDESTENS, viertel)
        for _, ziel, neues in zweifel[: max(0, fragen_hoechstens)]:
            if ziel not in ereignisse or ziel.voll:
                continue
            if _ist_dasselbe(ziel.meldung, neues.meldung, frage):
                ziel.belege += [neues.meldung, *neues.belege]
                ereignisse.remove(neues)
    return ereignisse


def je_bereich(ereignisse: list[Ereignis]) -> dict[str, list[Item]]:
    """Die führenden Meldungen je Bereich, reihum eine aus jeder Quelle.

    So kommt auch bei einer Höchstmenge jede Quelle zu Wort.
    """
    bereiche: defaultdict[str, defaultdict[str, list[Item]]]
    bereiche = defaultdict(lambda: defaultdict(list))
    for m in (e.meldung for e in ereignisse):
        bereiche[m.region][m.operator or m.source_name].append(m)
    return {
        bereich: [m for runde in zip_longest(*quellen.values()) for m in runde if m]
        for bereich, quellen in bereiche.items()
    }


def _aehnlichstes(
    ereignisse: list[Ereignis], meldung: Item, merkmale: Merkmale
) -> tuple[bool, float, Ereignis | None]:
    """Ob es sicher dasselbe ist, wie ähnlich und welches; sonst ``None``."""
    bestes: tuple[bool, float, Ereignis | None] = (False, 0.0, None)
    for e in ereignisse:
        if e.voll or not _zeitlich_nah(e.meldung, meldung):
            continue
        if not aehnlichkeit.koennen_dasselbe_sein(e.merkmale, merkmale):
            continue
        wert = gemeinsam(e.merkmale.worte, merkmale.worte)
        sicher = wert >= aehnlichkeit.SICHER_AB or (
            wert >= aehnlichkeit.SICHER_MIT_ZAHL_AB
            and bool(e.merkmale.zahlen & merkmale.zahlen)
        )
        if wert >= aehnlichkeit.ZWEIFEL_AB and (sicher, wert) > bestes[:2]:
            bestes = (sicher, wert, e)
    return bestes


def _aussicht(a: Merkmale, b: Merkmale, wert: float) -> float:
    """Wie sehr sich die Frage an die KI lohnt.

    Zwei Sprachen teilen wenige Worte; gemeinsame Zahlen und Namen wiegen mehr.
    """
    weitere_namen = max(0, len(a.namen & b.namen) - 1)
    return wert + (0.25 if a.zahlen & b.zahlen else 0.0) + 0.10 * weitere_namen


def _ist_dasselbe(a: Item, b: Item, frage: Frage) -> bool:
    paar = {
        name: {"titel": m.title, "quelle": m.source_name, "auszug": m.summary[:300]}
        for name, m in (("A", a), ("B", b))
    }
    try:
        antwort = extract_json(frage(_ANWEISUNG, json.dumps(paar, ensure_ascii=False)))
    except (ValueError, RuntimeError, KeyError) as exc:
        log.warning("Ereignisse nicht verglichen, sie bleiben getrennt: %.120s", exc)
        return False
    ja = antwort.get("gleich") if isinstance(antwort, dict) else None
    return str(ja).strip().lower() in {"true", "ja"}


def _zeitlich_nah(a: Item, b: Item) -> bool:
    """Ohne Datum gilt eine Meldung als nah; sie ist in diesem Lauf aufgetaucht."""
    if a.published is None or b.published is None:
        return True
    return abs(_mit_zone(a.published) - _mit_zone(b.published)) <= ZEITFENSTER


def _datum(meldung: Item) -> str:
    return meldung.published.isoformat() if meldung.published else ""


def _zuletzt(satz: dict[str, Any]) -> datetime:
    try:
        return _mit_zone(datetime.fromisoformat(satz.get("letztes_datum") or ""))
    except ValueError:
        return datetime.min.replace(tzinfo=UTC)


def _mit_zone(zeit: datetime) -> datetime:
    return zeit if zeit.tzinfo else zeit.replace(tzinfo=UTC)
