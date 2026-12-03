"""Die Übersichten eines Anbieters im Klick-Tageslauf (``klicktageslauf``).

``lies_uebersichten`` liest sie unter den Grenzen und Stopps des Laufs (``_Gang``),
``als_seiten`` bringt eine Übersicht in die Form, die ``laufstatus`` liest.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import TYPE_CHECKING, Any

from .klickergebnis import SEITE_NICHT_BESUCHT
from .klicklauf import ERFASST
from .klickspur import ohne_geheimnisse

if TYPE_CHECKING:
    from .klickziele import Erkundungsziel

Gang = Any
"""Der Lauf mit Abstand, Zeitbudget und Stopp (``klicktageslauf._Gang``)."""
Uebersichtsleser = Callable[[str, float], dict]


def _nicht_besucht(adresse: str, grund: str) -> dict:
    return {
        "adresse": ohne_geheimnisse(adresse),
        "status": SEITE_NICHT_BESUCHT,
        "grund": grund,
        "saetze": [],
        "vollstaendig": False,
    }


def als_seiten(uebersicht: dict) -> list[dict]:
    """Eine Übersicht in der Form, die ``laufstatus`` liest: jeder Satz erfasst,
    jede Folgeseite eine Seite ohne Kombination."""
    erfasst = [{"status": ERFASST} for _ in uebersicht.get("saetze") or []]
    folge = (uebersicht.get("seiten") or [])[1:]
    return [{**uebersicht, "kombinationen": erfasst}] + [
        {**s, "kombinationen": []} for s in folge
    ]


def lies_uebersichten(
    ziel: Erkundungsziel,
    gang: Gang,
    lies_uebersicht: Uebersichtsleser | None,
    uebersichten: list[dict],
) -> None:
    """Die Übersichten des Anbieters unter den Grenzen und Stopps von ``gang``."""
    if lies_uebersicht is None:
        return
    for adresse in ziel.uebersichten:
        stopp = gang.vor()
        if stopp is not None:
            uebersichten.append(_nicht_besucht(adresse, stopp))
            continue
        ergebnis = lies_uebersicht(adresse, gang.grenze())
        uebersichten.append(ergebnis)
        for teil in ergebnis.get("seiten") or [ergebnis]:
            gang.nach(teil["status"], teil.get("stoerung"), teil["grund"])
