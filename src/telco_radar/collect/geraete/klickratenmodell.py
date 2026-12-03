"""Die Zahlweise einer Klick-Karte (``ratenmodell``) und ihre ganze Zahl.

1&1 „N + 12 Monate Flex“: nach der gewählten Laufzeit folgen ``nachraten`` weitere
Raten. Das Format steht in ``klickkarte``; hier nur Lader und Prüfung der Zahl, damit
``klickkartenleser`` unverändert bleibt.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING

from .klickkartenteile import RATENMODELL_ARTEN, Ratenmodell

if TYPE_CHECKING:
    from .klickkartenleser import Kartenleser

RATENMODELLTEILE = ("art", "nachraten")
GRUND_GANZZAHL = "erwartet eine ganze Zahl über 0"
GRUND_ART = "unbekannte Art"


def ganzzahl(leser: Kartenleser, daten: Mapping, schluessel: str, feld: str) -> int:
    """Eine ganze Zahl über null an ``schluessel``; sonst ``KlickkartenFehler``."""
    wert = daten.get(schluessel)
    if isinstance(wert, bool) or not isinstance(wert, int) or wert <= 0:
        raise leser.fehler(f"{feld}.{schluessel}", GRUND_GANZZAHL)
    return wert


def lies_ratenmodell(leser: Kartenleser, roh: object) -> Ratenmodell | None:
    """Das Ratenmodell der Karte (``flex`` mit ``nachraten``) oder ``None`` ohne."""
    if roh is None:
        return None
    daten = leser.zuordnung(roh, "ratenmodell", RATENMODELLTEILE)
    art = leser.text(daten, "art", "ratenmodell")
    if art not in RATENMODELL_ARTEN:
        raise leser.fehler("ratenmodell.art", GRUND_ART)
    return Ratenmodell(art, ganzzahl(leser, daten, "nachraten", "ratenmodell"))
