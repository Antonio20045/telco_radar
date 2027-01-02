"""Aktionen: liest die Aktionsseiten der Anbieter und bereitet die Seite dazu auf.

Andere Teile des Programms benutzen nur, was hier in ``__all__`` steht. Der Bereich
kennt weder Netz noch Website; Seiten, Bilder und die KI bekommt ``sammle`` gereicht.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Any

from .abgleich import gleiche_ab, lasse_auslaufen
from .anbieterseite import Anbieterseite, zerlege
from .angebote import lies_angebote
from .bericht import liste, schreibe_bericht
from .bewertung import bewerte
from .bilder import Ablage, hole, ohne_fehlende, raeume_auf, veroeffentliche, waehle
from .quellen import Marke, Seite, lade_quellen, vergleichsform
from .seite import anker, baue_ansicht
from .speicher import (
    AKTIV,
    AUSGELAUFEN,
    lade_aktionen,
    lade_seitenstaende,
    speichere_aktionen,
    speichere_seitenstaende,
)

__all__ = [
    "Ki",
    "Zugang",
    "anker",
    "ansicht",
    "lade_quellen",
    "sammle",
    "vergleichsform",
    "veroeffentliche",
    "zerlege",
]

log = logging.getLogger(__name__)

GLEICHZEITIG = 4
_BERICHTE = "data/reports/promo"


@dataclass(frozen=True)
class Ki:
    """``lies`` und ``schreibe`` bekommen Anweisung und Text und liefern die Antwort.

    ``modell`` nennt das Modell hinter ``lies``: Mit einem neuen wird neu beurteilt.
    """

    lies: Callable[[str, str], str]
    schreibe: Callable[[str, str], str]
    modell: str


@dataclass(frozen=True)
class Zugang:
    """Was von außen kommt: das HTML einer Seite, ein abgelegtes Bild, die KI."""

    hole_seite: Callable[[str, str], str]
    lege_bild_ab: Ablage
    ki: Ki | None


def sammle(wurzel: Path, zugang: Zugang, heute: date) -> dict[str, int]:
    """Ein Lauf: lesen, abgleichen, bewerten, bebildern, berichten.

    Das Ergebnis zählt gelesene Seiten, neue und bestätigte Aktionen und die Seiten,
    an denen die KI gescheitert ist.
    """
    marken = [m for m in lade_quellen(wurzel) if m.crawled_pages]
    seiten = _hole_seiten(marken, zugang)
    gespeichert, _ = lade_aktionen(wurzel)
    bestand = {e["id"]: e for e in gespeichert}
    bilanz = _lies_neues(wurzel, bestand, seiten, marken, zugang.ki, heute)

    ki = zugang.ki
    urteil = (ki.lies, ki.modell) if ki else None
    bewerte(bestand.values(), marken, heute, urteil)
    for marke in marken:
        _bebildere(wurzel, bestand, marke, seiten, zugang.lege_bild_ab)
    raeume_auf(wurzel, bestand.values())
    speichere_aktionen(wurzel, list(bestand.values()), heute)

    aktive = [e for e in bestand.values() if e["status"] == AKTIV]
    _berichte(wurzel, aktive, ki, heute)
    log.info("Aktionen: %s, %d laufend", bilanz, len(aktive))
    return bilanz


def ansicht(wurzel: Path, ersatz_stand: str) -> dict[str, Any]:
    """Die Werte für ``seite.html.j2``; ``ersatz_stand`` gilt vor dem ersten Lauf.

    ``alle`` sind sämtliche Aktionen für Suche, Wettbewerb und Themenseiten.
    """
    gespeichert, stand = lade_aktionen(wurzel)
    stand = stand or ersatz_stand
    alle = ohne_fehlende(wurzel, gespeichert)
    quellen = lade_quellen(wurzel)
    tag = date.fromisoformat(stand) if stand else None
    bericht = max((wurzel / _BERICHTE).glob("????-??-??.md"), default=None)
    return baue_ansicht(alle, quellen, tag) | {
        "alle": alle,
        "quellen": quellen,
        "stand": stand,
        "bericht": bericht.read_text("utf-8") if bericht else "",
        "bericht_vom": bericht.stem if bericht else "",
    }


_Seiten = dict[tuple[str, str], Anbieterseite]
"""Je Marke und Adresse die gelesene Seite; was nicht abrufbar war, fehlt."""


def _hole_seiten(marken: list[Marke], zugang: Zugang) -> _Seiten:
    def lies(marke: Marke, seite: Seite) -> Anbieterseite | None:
        try:
            return zerlege(zugang.hole_seite(seite.url, seite.kind), seite.url)
        except Exception as exc:  # noqa: BLE001 - eine Seite hält die anderen nicht auf
            log.warning("%s (%s) nicht lesbar: %s", seite.url, marke.name, exc)
            return None

    auftraege = [(m, s) for m in marken for s in m.crawled_pages]
    with ThreadPoolExecutor(GLEICHZEITIG) as pool:
        gelesen = list(pool.map(lambda a: lies(*a), auftraege))
    return {
        (marke.name, seite.url): inhalt
        for (marke, seite), inhalt in zip(auftraege, gelesen, strict=True)
        if inhalt
    }


def _lies_neues(
    wurzel: Path,
    bestand: dict[str, dict[str, Any]],
    seiten: _Seiten,
    marken: list[Marke],
    ki: Ki | None,
    heute: date,
) -> dict[str, int]:
    """Lässt die KI jede geänderte Seite lesen und führt den Bestand nach.

    Was sie nicht lesen konnte, gilt weiter als geändert und kommt morgen dran.
    """
    staende = lade_seitenstaende(wurzel)
    tier = {m.name: m.tier for m in marken}
    bilanz = {"seiten_gelesen": len(seiten), "neu": 0, "bestaetigt": 0, "fehler": 0}
    gelesen: set[tuple[str, str]] = set()
    gesehen: set[str] = set()
    for (marke, url), seite in seiten.items():
        schluessel = f"{marke} | {url}"
        stand = {"hash": seite.fingerabdruck, "fetched_at": heute.isoformat()}
        if staende.get(schluessel, {}).get("hash") == stand["hash"]:
            staende[schluessel] = stand
            continue
        if not ki or not seite.text:
            continue
        try:
            angebote = lies_angebote(marke, seite, url, ki.lies)
        except Exception as exc:  # noqa: BLE001 - ungelesen heißt: nichts altert
            bilanz["fehler"] += 1
            log.warning("KI konnte %s (%s) nicht lesen: %s", url, marke, exc)
            continue
        staende[schluessel] = stand
        herkunft = {"brand": marke, "tier": tier[marke], "source_url": url}
        abgleich = gleiche_ab(bestand, [herkunft | a for a in angebote], heute)
        bilanz["neu"] += len(abgleich.neu)
        bilanz["bestaetigt"] += len(abgleich.bestaetigt)
        gelesen.add((marke, url))
        gesehen |= abgleich.neu | abgleich.bestaetigt
    lasse_auslaufen(
        bestand.values(), gesehen, gelesen, {m.name: m.url for m in marken}, heute
    )
    eingetragen = {f"{m.name} | {s.url}" for m in marken for s in m.crawled_pages}
    speichere_seitenstaende(
        wurzel, {k: v for k, v in staende.items() if k in eingetragen}
    )
    return bilanz


def _bebildere(
    wurzel: Path,
    bestand: dict[str, dict[str, Any]],
    marke: Marke,
    seiten: _Seiten,
    lege_ab: Ablage,
) -> None:
    sichtbare = [
        e
        for e in bestand.values()
        if e["brand"] == marke.name and e["status"] != AUSGELAUFEN
    ]
    sichtbare.sort(key=lambda e: -(e.get("score") or 0))
    bilder = [
        b for (name, _), s in seiten.items() if name == marke.name for b in s.bilder
    ]
    hole(wurzel, bestand, waehle(sichtbare, bilder, marke.url), lege_ab)


def _berichte(
    wurzel: Path, aktive: list[dict[str, Any]], ki: Ki | None, heute: date
) -> None:
    text = liste(aktive)
    if ki and aktive:
        try:
            text = schreibe_bericht(aktive, ki.schreibe)
        except Exception as exc:  # noqa: BLE001 - dann steht die schlichte Liste da
            log.warning("Aktionsbericht der KI unbrauchbar, Liste stattdessen: %s", exc)
    pfad = wurzel / _BERICHTE / f"{heute.isoformat()}.md"
    pfad.parent.mkdir(parents=True, exist_ok=True)
    pfad.write_text(text, "utf-8")
