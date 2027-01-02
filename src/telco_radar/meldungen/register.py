"""Führt Buch über jede Quelle und legt stille vorübergehend still.

Nach ``QUARANTAENE_NACH_LAEUFEN`` Läufen ohne Meldung wird eine Quelle nicht mehr
abgerufen, nach ``PROBE_ALLE_LAEUFE`` Läufen noch einmal; ein Erfolg holt sie zurück.
Manche Server sind nur zeitweise dicht.

``herkunft`` und ``abgenommen`` trägt ein Mensch in der YAML ein, der Rest ist gemessen.
"""

from __future__ import annotations

import json
import logging
from collections.abc import Iterator
from dataclasses import asdict, dataclass, fields
from pathlib import Path
from typing import Any

from ..config import Config, Source

log = logging.getLogger(__name__)

QUARANTAENE_NACH_LAEUFEN = 6
PROBE_ALLE_LAEUFE = 10
STILLGELEGT = "quarantaene"


@dataclass
class Quelleneintrag:
    """Was über eine Quelle bekannt ist."""

    url: str
    name: str = ""
    origin: str = ""
    kind: str = ""
    region: str = ""
    herkunft: str = ""
    abgenommen: str = ""
    erster_lauf: str = ""
    letzter_lauf: str = ""
    letzter_erfolg: str = ""
    laeufe: int = 0
    erfolge: int = 0
    meldungen_gesamt: int = 0
    neu_gesamt: int = 0
    fehlserie: int = 0
    quarantaene_seit: str = ""
    quarantaene_grund: str = ""
    laeufe_seit_abruf: int = PROBE_ALLE_LAEUFE

    def verbuche(self, ergebnis: dict[str, Any], heute: str) -> None:
        """Ein Abruf dieser Quelle."""
        for feld in ("name", "origin", "kind", "region"):
            setattr(self, feld, ergebnis[feld] or getattr(self, feld))
        self.letzter_lauf = heute
        self.laeufe_seit_abruf = 0
        self.laeufe += 1
        self.meldungen_gesamt += ergebnis["count"]
        self.neu_gesamt += ergebnis["new"]
        if ergebnis["count"]:
            self.erfolge += 1
            self.letzter_erfolg = heute
            self.fehlserie = 0
            self.quarantaene_seit = self.quarantaene_grund = ""
            return
        self.fehlserie += 1
        if not self.quarantaene_seit and self.fehlserie >= QUARANTAENE_NACH_LAEUFEN:
            fehler = f": {ergebnis['error'][:80]}" if ergebnis.get("error") else ""
            self.quarantaene_seit = heute
            self.quarantaene_grund = (
                f"{self.fehlserie} Laeufe ohne Meldung"
                f" (zuletzt {ergebnis['status']}{fehler})"
            )


class Quellenregister:
    """Alle Einträge, gespeichert als JSON unter der Adresse der Quelle."""

    def __init__(self, pfad: Path):
        self.pfad = pfad
        bekannt = {f.name for f in fields(Quelleneintrag)}
        self.eintraege = {
            url: Quelleneintrag(**{k: v for k, v in e.items() if k in bekannt})
            for url, e in _lade(pfad).items()
        }

    def stillgelegt(self, url: str) -> Quelleneintrag | None:
        """Der Eintrag, wenn diese Quelle heute nicht abgerufen wird."""
        eintrag = self.eintraege.get(url)
        if (
            eintrag
            and eintrag.quarantaene_seit
            and eintrag.laeufe_seit_abruf < PROBE_ALLE_LAEUFE
        ):
            return eintrag
        return None

    def verbuche_lauf(
        self, ergebnisse: list[dict[str, Any]], heute: str, cfg: Config
    ) -> dict[str, Any]:
        """Arbeitet einen Lauf ein, speichert und fasst für den Bericht zusammen."""
        vorher = self._stille()
        for ergebnis in ergebnisse:
            url = ergebnis["url"]
            if ergebnis["status"] == STILLGELEGT:
                self.eintraege[url].laeufe_seit_abruf += 1
                continue
            neu = Quelleneintrag(url, erster_lauf=heute)
            self.eintraege.setdefault(url, neu).verbuche(ergebnis, heute)
        for quelle in _alle_quellen(cfg):
            if eintrag := self.eintraege.get(quelle.url):
                eintrag.herkunft = quelle.herkunft or eintrag.herkunft
                eintrag.abgenommen = quelle.abgenommen or eintrag.abgenommen
        self._speichere()
        jetzt = self._stille()
        bilanz = {
            "bekannt": len(self.eintraege),
            "neu_stillgelegt": [u for u in jetzt if u not in vorher],
            "rehabilitiert": [u for u in vorher if u not in jetzt],
            "stillgelegt_gesamt": len(jetzt),
        }
        log.info("Quellenregister: %s", bilanz)
        return bilanz

    def _stille(self) -> list[str]:
        return [u for u, e in self.eintraege.items() if e.quarantaene_seit]

    def _speichere(self) -> None:
        self.pfad.parent.mkdir(parents=True, exist_ok=True)
        daten = {
            "hinweis": (
                "Automatisch gepflegt von der Pipeline. herkunft und "
                "abgenommen stammen aus der YAML, alles andere ist "
                "gemessen. Siehe src/telco_radar/meldungen/register.py."
            ),
            "quellen": {url: asdict(e) for url, e in sorted(self.eintraege.items())},
        }
        self.pfad.write_text(json.dumps(daten, ensure_ascii=False, indent=1), "utf-8")


def _lade(pfad: Path) -> dict[str, dict[str, Any]]:
    if not pfad.exists():
        return {}
    try:
        return json.loads(pfad.read_text("utf-8")).get("quellen") or {}
    except json.JSONDecodeError:
        log.warning("Quellenregister %s unlesbar - beginne neu", pfad)
        return {}


def _alle_quellen(cfg: Config) -> Iterator[Source]:
    for betreiber in cfg.operators:
        yield from betreiber.sources
    yield from cfg.news_sources
    yield from cfg.tech_sources
