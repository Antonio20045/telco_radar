"""SIM-only-Referenzen des Tageslaufs: 1&1-Messung einmischen, Bestand ersetzen.

Aus ``geraete_pipeline.run_geraete_stage`` herausgelöst (Nachhollauf, ``--nur``): ein
Teil-Lauf misst keine Referenzen und ersetzt sie nicht, sonst ginge die 1&1-Messung
des Morgens verloren.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from datetime import datetime
from typing import Any

from .analyze.tco_store import TcoDB
from .collect.tarif_einsundeins_simonly import ANBIETER as SIMONLY_ANBIETER
from .collect.tarif_einsundeins_simonly import sammle as sammle_simonly

log = logging.getLogger(__name__)


def _ohne_simonly(exc: Exception) -> tuple[list, dict]:
    log.warning("1&1 SIM-only-Messung gescheitert (%s) - Bestandsableitung bleibt", exc)
    return [], {}


def ersetze_referenzen(
    tco: TcoDB,
    referenzen: list,
    hole: Callable,
    heute: str,
    uhr: Callable[[], datetime],
    abgesichert: Callable[[Callable[[], Any], Callable[[Exception], Any]], Any],
) -> list:
    """Die Referenzen aus dem Tarifbestand, mit der 1&1-SIM-only-Messung des Tages
    ersetzt, im Bestand ``tco`` ablegen; gibt die abgelegten zurück."""
    simonly_refs, simonly_protokoll = abgesichert(
        lambda: sammle_simonly(hole, heute, uhr), _ohne_simonly
    )
    if simonly_refs:
        gemessen = {r.tarif_name for r in simonly_refs}
        zurueckgefallen = sum(
            1
            for r in referenzen
            if r.anbieter == SIMONLY_ANBIETER and r.tarif_name not in gemessen
        )
        referenzen = [
            r
            for r in referenzen
            if r.anbieter != SIMONLY_ANBIETER or r.tarif_name not in gemessen
        ] + simonly_refs
        log.info(
            "1&1 SIM-only: %d Referenzen von der SIM-only-Seite "
            "(%s, %d Tarifdetails gelesen%s)",
            len(simonly_refs),
            simonly_protokoll.get("seite", ""),
            simonly_protokoll.get("details", 0),
            f", {zurueckgefallen} nur im Bestand" if zurueckgefallen else "",
        )
    _, entfernt = tco.ersetze_referenzen(referenzen, heute)
    if entfernt:
        log.info("Tarif-Referenzen: %d nicht mehr im Tarifbestand - entfernt", entfernt)
    return referenzen
