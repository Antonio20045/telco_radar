"""Was ein Leser aus einer Quelle holt, bevor Betreiber und Region dazukommen."""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime
from typing import Any

ANREISSER_LAENGE = 600
Satz = dict[str, Any]
"""Ein Datensatz aus JSON; jedes Feld kann fehlen oder etwas anderes sein."""
_MARKE = re.compile(r"<[^>]+>")


@dataclass(frozen=True)
class Fund:
    """Eine gefundene Meldung."""

    titel: str
    link: str
    datum: datetime | None
    anreisser: str = ""
    bild: str = ""
    volltext: str = ""


def ohne_marken(text: str) -> str:
    """Der Text ohne HTML-Marken und mehrfache Leerzeichen."""
    return " ".join(_MARKE.sub(" ", text).split())


def feld(
    satz: Satz, namen: tuple[str, ...], nicht: set[str] | frozenset[str] = frozenset()
) -> str:
    """Der erste Text unter diesen Namen, auch in ``rendered`` oder ``fields``."""
    for name in namen:
        wert = satz.get(name)
        if isinstance(wert, dict):
            wert = ohne_marken(str(wert.get("rendered") or ""))
        if isinstance(wert, str) and wert.strip() and wert.strip().lower() not in nicht:
            return wert.strip()
    innen = satz.get("fields")
    return feld(innen, namen, nicht) if isinstance(innen, dict) else ""
