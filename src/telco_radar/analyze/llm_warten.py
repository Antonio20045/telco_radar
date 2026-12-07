"""Pausen zwischen schnellen Fehlschlägen (429/503) einer KI-Anfrage."""

from __future__ import annotations

import os


def billig_warten(fehlversuche: int, reihe: tuple[int, ...]) -> float:
    """Pause nach dem n-ten schnellen Fehlschlag. Ohne ``LLM_BACKOFF_MAX`` die
    feste ``reihe``; mit ihr wächst die Pause danach je Versuch um die Hälfte bis
    zu dieser Grenze (Gerätemethode: drei Jobs je Schlüssel sollen sich nicht
    gegenseitig aushungern)."""
    basis = float(reihe[min(fehlversuche, len(reihe)) - 1])
    try:
        grenze = float(os.environ.get("LLM_BACKOFF_MAX") or 0)
    except ValueError:
        return basis
    if fehlversuche <= len(reihe) or grenze <= basis:
        return basis
    return min(grenze, basis * 1.5 ** (fehlversuche - len(reihe)))
