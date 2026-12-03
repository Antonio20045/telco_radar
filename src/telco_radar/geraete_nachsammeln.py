"""Der Nachsammel-Haken der Adapter, in der Restzeit des Jobs (CLAUDE.md Regel 8).

`geraete_pipeline.nachsammle_buendel` ruft ihn; was ueber die Standardabrufe hinaus
Zeit kostet (Vodafone Young, `collect.geraete.vodafone_young`), prueft diese Frist
selbst und bleibt sonst aus.
"""

from __future__ import annotations

import time

from .collect.http import deadline
from .geraete_tarifwelt import stufen_frist


def haken_in_restzeit(adapter, hole, anbieter, bilanz, beginn: float | None) -> int:
    """`adapter.loese_tarifnamen` unter der Frist `stufen_frist` seit `beginn`
    (`time.monotonic()` des Pipelinestarts); ohne `beginn` ohne Frist."""
    frist = None
    if beginn is not None:
        frist = max(stufen_frist(time.monotonic() - beginn), 1.0)
    with deadline(frist):
        return adapter.loese_tarifnamen(
            hole, dict(getattr(anbieter, "kopfzeilen", None) or {}), bilanz.buendel
        )
