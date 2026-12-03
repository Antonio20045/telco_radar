"""Gesamtkosten je Bündel und Messtag (``geraete_tco_historie``) für die Preiszeile.

Beleg-Panel (``geraete_preisbeleg``): ein früherer Beleg zum selben Preis heißt nur
dann „Preis seither gleich“, wenn die Historie jeden Tag seither belegt
(``geraete_zeilengegenprobe.Gegenbelege.frueher``). Rechnet nichts.
"""

from __future__ import annotations

import logging
from pathlib import Path

from .. import tco_historie

log = logging.getLogger(__name__)


class Preishistorie:
    """Die Gesamtkosten je Bündel und Messtag aus ``geraete_tco_historie``, beim ersten
    Gebrauch gelesen. Unlesbar heißt: keine Gleichheit belegbar (Log, nie geraten)."""

    def __init__(self, state_dir: Path) -> None:
        self.altdatei = state_dir / tco_historie.ALTDATEI
        self._je_buendel: dict[str, dict[str, float | None]] | None = None

    def __call__(self, buendel_id: str) -> dict[str, float | None]:
        """``{Tag: Gesamtkosten}`` des Bündels; leer ohne Eintrag."""
        if self._je_buendel is None:
            self._je_buendel = {}
            try:
                for tag, saetze in tco_historie.tage(self.altdatei):
                    for satz in saetze:
                        self._je_buendel.setdefault(str(satz.get("id")), {})[tag] = (
                            satz.get("gesamt")
                        )
            except OSError as fehler:
                log.error("Preisbelege: Historie unlesbar: %s", fehler)
                self._je_buendel = {}
        return self._je_buendel.get(buendel_id, {})
