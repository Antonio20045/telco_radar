"""Die Summanden der Kernzahl: ein Rechenschritt je Posten (``tco_kosten``).

Gerät, Tarif, Vertrag, Raten danach, Anzahlung, Anschluss und Versand als
`Rechenschritt` (`anzahl` × `betrag`); `monatsschritte` legt Gerät und Tarif im
selben Monat zusammen, `tarifschritte` zerlegt den Tarif je Preisphase.
`tco_kosten` führt die Namen weiter.
"""

from __future__ import annotations

from dataclasses import dataclass

from .tarif_model import Preisphase

SCHRITT_GERAET = "geraet"
SCHRITT_TARIF = "tarif"
SCHRITT_VERTRAG = "vertrag"
SCHRITT_ANZAHLUNG = "anzahlung"
SCHRITT_ANSCHLUSS = "anschluss"
SCHRITT_VERSAND = "versand"
SCHRITT_BARPREIS = "barpreis"
SCHRITT_MONAT = "monat"
SCHRITT_NUR_GERAET = "nur_geraet"
SCHRITT_DANACH = "danach"
REIHENFOLGE_SCHRITTE = (
    SCHRITT_BARPREIS,
    SCHRITT_GERAET,
    SCHRITT_VERTRAG,
    SCHRITT_TARIF,
    SCHRITT_DANACH,
    SCHRITT_ANZAHLUNG,
    SCHRITT_ANSCHLUSS,
    SCHRITT_VERSAND,
)


@dataclass(frozen=True)
class Rechenschritt:
    """Ein Summand der Kernzahl, wie die Seite ihn zeigt: `anzahl` × `betrag`.

    `anzahl` ist None bei einem einmaligen Betrag; `summe` ist der Posten, den
    `kosten_ueber` addiert hat (bei Preisphasen ein Teil davon). `teile` nennt
    bei einem Monatspreis die Schritte Gerät und Tarif, aus denen er besteht.
    """

    art: str
    anzahl: int | None
    betrag: float
    summe: float
    teile: tuple[Rechenschritt, ...] = ()


def monatsschritte(schritte: list[Rechenschritt]) -> list[Rechenschritt]:
    """Gerät und Tarif im selben Monat als ein Monatspreis, wie der Anbieter ihn
    nennt; Gerät und Tarif bleiben als `teile`. Laufen die Raten länger als der
    Tarif, folgen die übrigen Monate als „nur Gerät“. Sonst unverändert."""
    geraet = [s for s in schritte if s.art == SCHRITT_GERAET]
    tarif = [s for s in schritte if s.art == SCHRITT_TARIF]
    if len(geraet) != 1 or len(tarif) != 1:
        return list(schritte)
    g, t = geraet[0], tarif[0]
    if g.anzahl is None or t.anzahl is None or g.anzahl < t.anzahl:
        return list(schritte)
    zusammen = round(g.betrag * t.anzahl, 2) if g.anzahl > t.anzahl else g.summe
    teil = Rechenschritt(SCHRITT_GERAET, t.anzahl, g.betrag, zusammen)
    neu = [
        Rechenschritt(
            SCHRITT_MONAT,
            t.anzahl,
            round(g.betrag + t.betrag, 2),
            round(zusammen + t.summe, 2),
            (teil, t),
        )
    ]
    if g.anzahl > t.anzahl:
        neu.append(
            Rechenschritt(
                SCHRITT_NUR_GERAET,
                g.anzahl - t.anzahl,
                g.betrag,
                round(g.summe - zusammen, 2),
            )
        )
    return [*neu, *(s for s in schritte if s is not g and s is not t)]


def tarifschritte(phasen: list[Preisphase], h: int) -> list[Rechenschritt]:
    """Je Preisphase ein Summand „Monate × Preis“; gleiche Preise in Folge zusammen.

    Wie `phasensumme` läuft der letzte Preis über Monate weiter, die keine Phase
    nennt; `kosten_ueber` ruft es nur für Monate, die eine Phase nennt (ohne
    Kernzahl für die belegten Monate vor der ersten Lücke).
    """
    paare: list[tuple[int, float]] = []
    for phase in sorted(phasen, key=lambda p: p.von_monat):
        if phase.monate(h) > 0:
            paare.append((phase.monate(h), phase.betrag))
    if paare and sum(m for m, _ in paare) < h:
        letzter = sorted(phasen, key=lambda p: p.von_monat)[-1].betrag
        paare.append((h - sum(m for m, _ in paare), letzter))
    schritte: list[Rechenschritt] = []
    for monate, betrag in paare:
        if schritte and schritte[-1].betrag == betrag:
            monate += schritte.pop().anzahl or 0
        schritte.append(
            Rechenschritt(SCHRITT_TARIF, monate, betrag, round(monate * betrag, 2))
        )
    return schritte
