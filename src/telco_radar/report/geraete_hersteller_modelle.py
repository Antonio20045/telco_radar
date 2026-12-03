"""Welche Geräte die Herstellergrafik zeigt: die aktuelle Generation je Reihe."""

from __future__ import annotations

from ..geraete_model import serie_aus_modell


def _familie(g) -> str:
    """Erstes Wort des Modellnamens („iPhone“, „Galaxy“, „Pixel“)."""
    return (g.modell or "").split(" ")[0]


def aktuelle_geraete(katalog) -> list:
    """Katalogeinträge, die in ihrer (Hersteller, Reihe) die höchste Generation
    tragen; nur handgepflegte (`auto` leer), nur mit Generation.

    Eine Reihe ohne Zahl im Namen („iPhone Air“) ist keine eigene Zählung: sie
    trägt die Generation des Jahrgangs, in dem sie erschien, und wird an den
    nummerierten Reihen derselben Familie („iPhone 18 Pro“) gemessen. Ist dort
    eine höhere Generation da, ist sie nicht mehr aktuell (Antonio: das
    iPhone 17 ist nicht mehr relevant)."""
    geraete = [
        g
        for g in getattr(katalog, "geraete", None) or []
        if g.generation is not None and not g.auto
    ]
    beste: dict[tuple[str, str], int] = {}
    familie: dict[tuple[str, str], int] = {}
    for g in geraete:
        reihe = (g.hersteller, serie_aus_modell(g.modell))
        beste[reihe] = max(beste.get(reihe, 0), g.generation)
        if any(z.isdigit() for z in g.modell or ""):
            f = (g.hersteller, _familie(g))
            familie[f] = max(familie.get(f, 0), g.generation)
    aus = []
    for g in geraete:
        reihe = (g.hersteller, serie_aus_modell(g.modell))
        if g.generation != beste[reihe]:
            continue
        if not any(z.isdigit() for z in g.modell or "") and g.generation < familie.get(
            (g.hersteller, _familie(g)), 0
        ):
            continue
        aus.append(g)
    return aus
