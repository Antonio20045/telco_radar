"""Warten und Prüfen vor und nach dem Konfigurationsbild (``gegenprobe_bild``).

Der Preisbereich muss die gelesenen Beträge zeigen (``warte_auf_preis``: o2 füllt ihn
nach); eine Montage wartet einmal auf Netzruhe (``netzruhe``) und prüft nach der
letzten Scheibe, ob Wahl und Preis noch dieselben sind (``pruefe_zustand``).
"""

from __future__ import annotations

import logging
import re
import time
from typing import TYPE_CHECKING

from . import gegenprobe_bild_js as js
from .gegenprobe_merkmale import PREIS
from .gegenprobe_scheiben import GRUND_GEAENDERT, WIDERSPRUCH

if TYPE_CHECKING:
    from playwright.sync_api import Page

log = logging.getLogger(__name__)

PREIS_WARTEN_MS = 6_000
"""So lange wartet das Bild höchstens darauf, dass der Preisbereich die gelesenen
Beträge zeigt (o2 füllt ihn nach; Teil von ``ZEIT_JE_BUENDEL_S`` im Skript)."""
TAKT_MS = 250
NETZRUHE_MS = 1_500
"""So lange wartet die Montage vor den Scheiben auf Netzruhe (Seiten, die nie ruhen,
nach dieser Frist: die Prüfung nach der letzten Scheibe fängt Änderungen ab)."""
_BETRAG = re.compile(r"\d{1,4}(?:\.\d{3})*,(?:\d{2}|[–-]{1,2})")


def betraege(text: str) -> set[str]:
    """Die Euro-Beträge eines Texts („40,00“; „44,–“ als „44,00“)."""
    return {re.sub(r"[–-]+$", "00", b) for b in _BETRAG.findall(text or "")}


def preis_passt(im_bild: str | None, gelesen: str) -> bool:
    """Zeigt der Preisbereich Beträge, und stehen sie alle im gelesenen Text?"""
    eigene = betraege(im_bild or "")
    return bool(eigene) and (not gelesen or eigene <= betraege(gelesen))


def warte_auf_preis(seite: Page, gelesen: str, frist_ms: int = PREIS_WARTEN_MS) -> bool:
    """Wartet, bis der Preisbereich ``preis_passt``; höchstens ``frist_ms``."""
    ende = time.monotonic() + frist_ms / 1000
    while True:
        if preis_passt(seite.evaluate(js.PREISTEXT), gelesen):
            return True
        if time.monotonic() >= ende:
            return False
        seite.wait_for_timeout(TAKT_MS)


def netzruhe(seite: Page) -> None:
    """Einmal vor den Scheiben auf Netzruhe warten (höchstens ``NETZRUHE_MS``)."""
    from playwright.sync_api import TimeoutError as PlaywrightZeit

    try:
        seite.wait_for_load_state("networkidle", timeout=NETZRUHE_MS)
    except PlaywrightZeit:
        log.info("Gegenprobe: Seite wurde vor den Scheiben nicht ruhig")


def pruefe_zustand(
    seite: Page, jetzt: dict[str, bool], gelesen: str | None, befund: dict
) -> None:
    """Nach der letzten Scheibe: gilt jedes gezeigte Merkmal auf der Seite noch als
    gewählt (``jetzt``, ``gegenprobe_bild.gewaehlte``) und gleicht der Preis noch dem
    gelesenen Text? Sonst stammen die Scheiben aus verschiedenen Zuständen der Seite,
    und das Merkmal zählt nicht als gezeigt."""
    for m, grund in befund.items():
        if m not in (PREIS, WIDERSPRUCH) and grund == "" and not jetzt.get(m):
            befund[m] = GRUND_GEAENDERT
    if gelesen is None or befund.get(PREIS) != "":
        return
    if not preis_passt(seite.evaluate(js.PREISTEXT), gelesen):
        befund[PREIS] = GRUND_GEAENDERT
