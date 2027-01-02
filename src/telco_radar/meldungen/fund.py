"""Was ein Leser aus einer Quelle holt, bevor Betreiber und Region dazukommen."""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime

ANREISSER_LAENGE = 600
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
