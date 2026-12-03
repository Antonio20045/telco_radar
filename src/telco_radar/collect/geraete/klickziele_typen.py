"""Die Typen der Ziele der Klick-Erkundung (``klickziele``): Seiten und Anbieter.

``klickziele`` führt diese Namen weiter; hier stehen nur Datentypen und der Fehler,
damit das Laden der Ziele (``lade_ziele``) in einer Datei Platz hat.
"""

from __future__ import annotations

from dataclasses import dataclass

ZUSTAND_NEU = "neu"


class ErkundungszielFehler(ValueError):
    """Die Erkundungskonfiguration ist unvollständig oder widerspricht den Quellen."""


@dataclass(frozen=True)
class Weiter:
    """Der eine Knopf oder Link zur Folgeseite: CSS-Selektor, erwarteter Text und,
    wenn angegeben, der CSS-Selektor der Optionen für Proben auf der Folgeseite."""

    selektor: str
    text: str | None = None
    proben: str | None = None


@dataclass(frozen=True)
class Seitenziel:
    """Eine Produktseite: Gerät aus dem Katalog, Speicherstufe, Adresse, Weiter, Modell.

    ``modell`` ist der Name für ``{modell}`` im Kanarienwert: das Feld ``modell`` der
    Seite (wie die Anbieterseite das Gerät nennt), sonst der Modellname aus dem Katalog.
    ``modell_auch`` ist der Katalogname, wenn die Seite das Gerät anders nennt („Galaxy
    S26+“ gegen „Galaxy S26 Plus“): der Kanarienwert gilt mit einem von beiden.
    ``zustand`` ist der Zustand des Geräts auf der Seite (``refurbished`` bei
    „Erneuert“), Vorgabe ``neu``.
    """

    geraet: str
    speicher_gb: int | None
    adresse: str
    weiter: Weiter | None = None
    modell: str | None = None
    zustand: str = ZUSTAND_NEU
    modell_auch: str | None = None


@dataclass(frozen=True)
class Erkundungsziel:
    """Ein Anbieter mit seinen Seiten, Kennung, Abrufabstand und Seitenabstand."""

    schluessel: str
    name: str
    seiten: tuple[Seitenziel, ...]
    kennung: str | None
    rate_limit_sekunden: float
    seitenabstand_sekunden: float = 0.0
    uebersichten: tuple[str, ...] = ()
    karte: str | None = None
    zweitkarte: str | None = None
    seitenquelle: str | None = None
    seitengrund: str | None = None
    seiten_rueckfall: bool = False
    seiten_stand: dict[str, str | None] | None = None
    uebersichten_zuletzt: bool = False

    @property
    def kartenschluessel(self) -> str:
        """Name der Klick-Karte unter ``KARTEN``, ohne Endung."""
        return self.schluessel if self.karte is None else self.karte
