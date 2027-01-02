"""Was schon einmal da war: gelesene Meldungen und berichtete Themen.

``seen.jsonl`` wächst nur: eine Zeile von 17 Byte je Meldung, davor je Lauf ein
Zeitstempel mit ``@``. Einträge verfallen nie, sonst stünde eine Meldung ohne Datum
später ein zweites Mal im Bericht.
"""

from __future__ import annotations

import json
from datetime import date, datetime
from pathlib import Path

from ..models import Item

RUECKSCHAU_HOECHSTENS = 21
_KOPFZEILE = (
    "# telco-radar seen-store v2 - ein Item-Hash je Zeile, '@' setzt den Zeitstempel\n"
)


class SeenStore:
    """Die Kennungen aller Meldungen, die je gelesen wurden."""

    def __init__(self, path: Path):
        self.path = path
        zeilen = path.read_text("utf-8").splitlines() if path.exists() else []
        self._bekannt = {z.strip() for z in zeilen if z.strip() and z[0] not in "#@"}

    def __len__(self) -> int:
        return len(self._bekannt)

    def __contains__(self, kennung: str) -> bool:
        return kennung in self._bekannt

    def filter_new(self, items: list[Item]) -> list[Item]:
        """Die unbekannten Meldungen, jede einmal."""
        neue: dict[str, Item] = {}
        for item in items:
            if item.id not in self._bekannt:
                neue.setdefault(item.id, item)
        return list(neue.values())

    def add(self, items: list[Item], jetzt: datetime) -> None:
        """Merkt sich die Meldungen; der nächste Lauf übergeht sie."""
        neue = [item.id for item in self.filter_new(items)]
        if not neue:
            return
        self._bekannt.update(neue)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        kopf = "" if self.path.exists() else _KOPFZEILE
        with self.path.open("a", encoding="utf-8") as datei:
            datei.write("\n".join([f"{kopf}@{jetzt.isoformat()}", *neue, ""]))


class ReportedTopics:
    """Worüber schon berichtet wurde, damit sich die Berichte nicht wiederholen."""

    def __init__(self, path: Path, max_entries: int = 300):
        self.path = path
        self.max_entries = max_entries
        self.topics: list[dict] = []
        if path.exists():
            with path.open(encoding="utf-8") as datei:
                for zeile in datei:
                    try:
                        satz = json.loads(zeile)
                    except json.JSONDecodeError:
                        continue
                    if isinstance(satz, dict):
                        self.topics.append(satz)

    def recent(self) -> list[str]:
        """Die letzten Themen, älteste zuerst."""
        return [t.get("topic", "") for t in self.topics[-self.max_entries :]]

    def add(self, topics: list[str], report_date: str) -> None:
        """Hängt die Themen eines Berichts an."""
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.path.open("a", encoding="utf-8") as datei:
            for topic in topics:
                satz = {"topic": topic[:200], "report": report_date}
                self.topics.append(satz)
                datei.write(json.dumps(satz, ensure_ascii=False) + "\n")


def filter_fresh(items: list[Item], lookback_days: int, jetzt: datetime) -> list[Item]:
    """Nur frische Meldungen; ohne Datum gilt eine unbekannte als frisch.

    Mehr als ein Tag in der Zukunft ist ein eingeplanter Eintrag und zählt nicht.
    """
    return [
        item
        for item in items
        if (alter := item.age_days(jetzt)) is None or -1 <= alter <= lookback_days
    ]


def rueckschau_tage(berichte: Path, heute: date, mindestens: int) -> int:
    """Wie weit der Lauf zurückschaut: nach einer Pause bis zum letzten Bericht."""
    tage = [p.stem for p in berichte.glob("????-??-??.json")]
    frueher = [t for t in map(date.fromisoformat, tage) if t < heute]
    pause = (heute - max(frueher)).days + 1 if frueher else 0
    return max(mindestens, min(pause, RUECKSCHAU_HOECHSTENS))
