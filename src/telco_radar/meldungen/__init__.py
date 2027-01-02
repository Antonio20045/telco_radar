"""Meldungen: sammelt, was Betreiber, Fachpresse und Themenquellen veröffentlichen.

Andere Teile des Programms benutzen nur, was hier in ``__all__`` steht. Der Bereich
kennt weder Netz noch Website; den Zugang zu den Quellen bekommt er gereicht.
"""

from __future__ import annotations

from .gedaechtnis import ReportedTopics, SeenStore, filter_fresh, rueckschau_tage
from .register import STILLGELEGT, Quellenregister
from .sammeln import Auftrag, Zugang, lies_quelle, sammle

__all__ = [
    "STILLGELEGT",
    "Auftrag",
    "Quellenregister",
    "ReportedTopics",
    "SeenStore",
    "Zugang",
    "filter_fresh",
    "lies_quelle",
    "rueckschau_tage",
    "sammle",
]
