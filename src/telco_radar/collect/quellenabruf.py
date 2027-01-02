"""Der Zugang der Meldungen zum Netz: Abruf, Browser und die Frist je Quelle."""

from __future__ import annotations

from datetime import datetime
from functools import partial
from typing import Any

from ..config import Source
from ..meldungen import Auftrag, Zugang, lies_quelle
from ..models import Item
from . import http, newsroom_js

QUELLEN_FRIST = 75.0
"""Sekunden; die Sammelphase dauert so lange wie ihre langsamste Quelle."""


def zugang(settings: dict[str, Any]) -> Zugang:
    """Stellt die Drosselung je Server ein und liefert den Zugang für einen Lauf."""
    http.configure_throttle(
        int(settings.get("collect_host_max_parallel") or 2),
        float(settings.get("collect_host_min_interval_seconds") or 0.0),
    )
    return _zugang(settings.get("http", {}))


def lies_einzeln(
    quelle: Source,
    region: str,
    betreiber: str | None,
    herkunft: str,
    http_cfg: dict[str, Any],
    *,
    jetzt: datetime,
) -> list[Item]:
    """Eine Quelle auf genau dem Weg des Laufs, für die Prüfskripte."""
    auftrag = Auftrag(quelle, region, betreiber, herkunft)
    return lies_quelle(auftrag, _zugang(http_cfg), http_cfg, jetzt)


def _zugang(http_cfg: dict[str, Any]) -> Zugang:
    return Zugang(
        hole=lambda q: http.fetch(q.url, http_cfg, q.timeout_seconds, q.headers),
        zeige=lambda url: newsroom_js.hole_html(url, "js", http_cfg),
        frist=partial(http.deadline, QUELLEN_FRIST),
    )
