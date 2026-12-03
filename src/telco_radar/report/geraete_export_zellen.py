"""Zellen des Exports (``geraete_export``): Prozentzahl und die Flex-Spalten.

1&1 „36 + 12 Monate Flex“ bekommt in `geraete-tco*.csv` zwei Spalten, aber nur, wenn ein
Bündel Nachraten hat; sonst bleibt die Datei, wie sie war, statt zweier Spalten, die in
jeder Zeile leer wären.
"""

from __future__ import annotations

from collections.abc import Callable

SPALTEN_TCO_FLEX = ["Zahlweise", "Raten danach EUR"]


def flex_zellen(zeile: dict, mit_flex: bool, zahl: Callable) -> list:
    """Die zwei Zellen einer Bündelzeile, leer ohne Flex in der Datei."""
    if not mit_flex:
        return []
    return [zeile.get("zahlweise", ""), zahl(zeile.get("danach_geschuldet"))]


def prozent(wert) -> str:
    """Eine Prozentzahl mit Dezimalkomma, einer Stelle - oder leer.

    Dasselbe Mass wie die Seite: eine Stelle reicht fuer 'um 10 % teurer',
    und mehr Stellen waeren eine Genauigkeit, die die Messung nicht hat.
    """
    if wert is None:
        return ""
    try:
        return f"{float(wert):.1f}".replace(".", ",")
    except (TypeError, ValueError):
        return ""
