"""Zweite Lesung je Besuch: dieselbe Produktseite mit einer zweiten Karte (1&1 „Flex“).

Nach ``Erkundungsziel.karte`` liest der Besuch mit ``Erkundungsziel.zweitkarte`` noch
einmal, im selben Job und am selben Tor (robots.txt, Crawl-delay, Frist). Die
Kombinationen der Zweitkarte hängen an den Lauf; trägt sie ein ``ratenmodell``
(``flex``), nennt jede den Nachweis ``nachraten`` mit der Zahl der Raten nach der
Laufzeit (``klickrohsatz_teile.nachraten_felder``). Bot-Schutz oder Sperre des zweiten
Laufs zählen wie die des ersten (der Anbieter wird nicht weiter angefragt); eine Seite
anderer Form in der zweiten Karte (etwa ohne Flex-Reiter) lässt nur ihre Kombinationen
als Befund oder nicht erfasst stehen und stört die Fix-Lesung nicht.
"""

from __future__ import annotations

from dataclasses import replace
from typing import TYPE_CHECKING

from .klicklauf import LAUF_GELESEN, STOERUNG_SEITE, Klicklauf

if TYPE_CHECKING:
    from .klickkarte import Klickkarte

NACHWEIS_NACHRATEN = "nachraten"


def mit_zweitlauf(lauf: Klicklauf, zweit: Klicklauf, karte: Klickkarte) -> Klicklauf:
    """``lauf`` samt den Kombinationen von ``zweit`` (gelesen mit ``karte``)."""
    modell = karte.ratenmodell
    nachweis = {} if modell is None else {NACHWEIS_NACHRATEN: str(modell.nachraten)}
    lauf.ergebnisse.extend(
        replace(e, nachweise={**e.nachweise, **nachweis}) for e in zweit.ergebnisse
    )
    lauf.verworfen.extend(zweit.verworfen)
    lauf.gescheitert.extend(zweit.gescheitert)
    if zweit.status != LAUF_GELESEN and zweit.stoerung != STOERUNG_SEITE:
        lauf.status, lauf.grund = zweit.status, zweit.grund
        lauf.stoerung, lauf.sperre = zweit.stoerung, zweit.sperre
    return lauf
