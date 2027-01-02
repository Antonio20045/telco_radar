"""Monate benennen: wie viele Phasen einen Monat nennen, und Monatsspannen als Text.

Aus `tco_kosten` herausgelöst; die Lückenmeldungen der Kernzahl („Monat 25–36“)
benutzen sie.
"""

from __future__ import annotations

from .tarif_model import Preisphase


def monate_ohne_eindeutigen_preis(phasen: list[Preisphase], h: int) -> list[int]:
    """Die Monate 1 bis `h`, für die nicht genau eine Phase einen Preis nennt."""
    nennungen = [0] * (h + 1)
    for p in phasen:
        bis = h if p.bis_monat is None else min(p.bis_monat, h)
        for monat in range(max(p.von_monat, 1), bis + 1):
            nennungen[monat] += 1
    return [monat for monat in range(1, h + 1) if nennungen[monat] != 1]


def spannen(monate: list[int]) -> list[str]:
    """Aufeinanderfolgende Monate als „25–36“, ein einzelner als „25“."""
    reihen: list[list[int]] = []
    for monat in monate:
        if reihen and monat == reihen[-1][1] + 1:
            reihen[-1][1] = monat
        else:
            reihen.append([monat, monat])
    return [spanne(von, bis) for von, bis in reihen]


def spanne(von: int, bis: int) -> str:
    """„von–bis“, bei gleichem Anfang und Ende nur „von“."""
    return f"{von}–{bis}" if bis > von else f"{von}"
