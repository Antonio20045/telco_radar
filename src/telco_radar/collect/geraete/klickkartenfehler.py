"""Der Fehler einer unvollständigen oder falschen Klick-Karte (``klickkartentypen``)."""

from __future__ import annotations


class KlickkartenFehler(ValueError):
    """Die Karte ist unvollständig oder falsch geformt; ``feld`` nennt die Stelle."""

    def __init__(self, quelle: str, feld: str, grund: str) -> None:
        self.quelle = quelle
        self.feld = feld
        self.grund = grund
        stelle = f", Feld {feld}" if feld else ""
        super().__init__(f"Klick-Karte {quelle}{stelle}: {grund}")
