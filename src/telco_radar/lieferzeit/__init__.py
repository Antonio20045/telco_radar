"""Lieferzeiten: misst, wie schnell Anbieter liefern, und bereitet die Seite dazu auf.

Andere Teile des Programms benutzen nur ``messe`` und ``ansicht``. Der Bereich selbst
kennt weder die Sammler noch die Website; den Abruf bekommt ``messe`` hereingereicht.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from datetime import datetime
from pathlib import Path
from typing import Any

from .messung import lies
from .seite import baue_ansicht
from .speicher import lade_messungen, speichere_messungen
from .warenkorb import lade_warenkorb

__all__ = ["ansicht", "messe"]

log = logging.getLogger(__name__)


def messe(wurzel: Path, hole: Callable[[str], str], jetzt: datetime) -> dict[str, int]:
    """Misst jede Shopseite des Warenkorbs; ``hole`` liefert ihr HTML.

    Das Ergebnis zählt, was aus den Seiten geworden ist.
    """
    korb = lade_warenkorb(wurzel)
    messungen, _ = lade_messungen(wurzel)
    bilanz = {"seiten": len(korb.seiten), "gemessen": 0, "quarantaene": 0, "fehler": 0}
    for seite in korb.seiten:
        produkt = korb.produkte.get(seite.produkt_ref)
        if produkt is None:
            log.warning("%s: unbekanntes Produkt %r", seite.url, seite.produkt_ref)
            continue
        try:
            html = hole(seite.url)
        except Exception as exc:  # noqa: BLE001 - ein Shop hält die anderen nicht auf
            bilanz["fehler"] += 1
            log.info("%s nicht abrufbar: %s", seite.url, str(exc)[:110])
            continue
        messung = lies(html, seite, produkt, korb.test_plz, jetzt)
        messungen.append(messung)
        bilanz["quarantaene" if messung.quarantaene else "gemessen"] += 1
    speichere_messungen(wurzel, messungen, stand=jetzt.date().isoformat())
    log.info("Lieferzeit-Radar: %s", bilanz)
    return bilanz


def ansicht(wurzel: Path, ersatz_stand: str) -> dict[str, Any]:
    """Die Werte für ``seite.html.j2``; ``ersatz_stand`` gilt vor der ersten Messung."""
    messungen, stand = lade_messungen(wurzel)
    return baue_ansicht(lade_warenkorb(wurzel), messungen, stand or ersatz_stand)
