"""Blatt gegen Anbieter: die Preisphasen eines Bündels und ihr Widerspruch.

Aus `tarif_model` herausgelöst (Dateigrenze); `report.geraete_tco_karten.
tarif_anreichern` ruft `phasen_und_widerspruch`.
"""

from __future__ import annotations

from .tarif_model import Preisphase, buendelphasen

PRUEFHORIZONT_MONATE = 48
"""Bis zu diesem Monat vergleicht `phasen_und_widerspruch` Blatt und Bündel."""


def _preise_im_monat(phasen: list[Preisphase], monat: int) -> set[float]:
    return {
        round(p.betrag, 2)
        for p in phasen
        if p.von_monat <= monat and (p.bis_monat is None or monat <= p.bis_monat)
    }


def phasen_und_widerspruch(
    buendel, blatt: list[Preisphase]
) -> tuple[list[Preisphase], tuple[int, ...]]:
    """Die Preisphasen eines Buendels beim Anreichern und die Monate, in denen Blatt
    und Anbieter sich widersprechen.

    Was der Anbieter fuer dieses Buendel selbst nennt, geht einem Blatt vor, das nur
    den Grundpreis nennt (eine Phase ab Monat 1 ohne Ende). Eine Phasentabelle des
    Blatts nennt einzelne Monate ausdruecklich und bleibt stehen. Nennen aber beide
    fuer denselben Monat verschiedene Preise (Tabelle „ab Monat 25: 20 €“ gegen die
    Phase des Anbieters „Monat 1 bis 36: 15 €“), ist dieser Monat weder der eine noch
    der andere Preis: er faellt aus den Phasen heraus und wird als Widerspruch
    gemeldet (`Kosten.preiswiderspruch`), nie still entschieden."""
    nur_grundpreis = all(p.von_monat == 1 and p.bis_monat is None for p in blatt)
    eigene = buendelphasen(buendel.tarif_phasen)
    if nur_grundpreis:
        return (eigene or blatt), ()
    widerspruch = tuple(
        m
        for m in range(1, PRUEFHORIZONT_MONATE + 1)
        if (a := _preise_im_monat(blatt, m))
        and (b := _preise_im_monat(eigene, m))
        and a != b
    )
    if not widerspruch:
        return blatt, ()
    preise: dict[int, float] = {}
    for m in range(1, PRUEFHORIZONT_MONATE + 1):
        genannt = _preise_im_monat(blatt, m) or _preise_im_monat(eigene, m)
        if m not in widerspruch and len(genannt) == 1:
            preise[m] = next(iter(genannt))
    phasen: list[Preisphase] = []
    for monat, betrag in sorted(preise.items()):
        letzte = phasen[-1] if phasen else None
        if letzte and letzte.bis_monat == monat - 1 and letzte.betrag == betrag:
            letzte.bis_monat = monat
        else:
            phasen.append(Preisphase(monat, monat, betrag))
    return phasen, widerspruch
