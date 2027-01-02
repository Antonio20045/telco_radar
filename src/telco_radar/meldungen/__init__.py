"""Meldungen: sammelt und bewertet, was Betreiber, Fachpresse und Themenquellen melden,
und schreibt daraus den Bericht.

Andere Teile des Programms benutzen nur, was hier in ``__all__`` steht. Der Bereich
kennt weder Netz noch Website; Quellen und KI bekommt er gereicht (Zugang, Ki).
"""

from __future__ import annotations

from .anlaesse import pflege_anlaesse
from .ausgabe import (
    anzahl_bewertete,
    ausfallgrund,
    ergaenze_tagesbericht,
    letzte_ausgabe,
)
from .bewerten import (
    Ki,
    Urteil,
    bewerte,
    ergaenze_herkunft,
    merke_gelesenes,
    ohne_urteil,
)
from .ereignisse import Ereignis, Ereignisgedaechtnis, buendle, je_bereich
from .gedaechtnis import ReportedTopics, SeenStore, filter_fresh, rueckschau_tage
from .redaktion import Bericht, ohne_redaktion, redigiere
from .register import STILLGELEGT, Quellenregister
from .sammeln import Auftrag, Zugang, lies_quelle, sammle
from .themen import pflege_themen
from .themenspeicher import lade_themen, passt_zum_thema
from .vorsortieren import sortiere_vor

__all__ = [
    "STILLGELEGT",
    "Auftrag",
    "Bericht",
    "Ereignis",
    "Ereignisgedaechtnis",
    "Ki",
    "Quellenregister",
    "ReportedTopics",
    "SeenStore",
    "Urteil",
    "Zugang",
    "anzahl_bewertete",
    "ausfallgrund",
    "bewerte",
    "buendle",
    "ergaenze_herkunft",
    "ergaenze_tagesbericht",
    "filter_fresh",
    "je_bereich",
    "lade_themen",
    "letzte_ausgabe",
    "lies_quelle",
    "merke_gelesenes",
    "ohne_redaktion",
    "ohne_urteil",
    "passt_zum_thema",
    "pflege_anlaesse",
    "pflege_themen",
    "redigiere",
    "rueckschau_tage",
    "sammle",
    "sortiere_vor",
]
