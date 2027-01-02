"""Findet zu jeder Aktion das Bild, mit dem die Anbieterseite für sie wirbt.

Ein falsches Bild ist schlimmer als keines: Was sich nicht belegen lässt, bekommt
keins, und die Karte zeigt ihre Kernzahl.
"""

from __future__ import annotations

import logging
import re
import shutil
from collections import Counter
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from .. import bild_quellen
from .anbieterseite import Bild

log = logging.getLogger(__name__)

VERSUCHE_JE_AKTION = 3
MOTIV_MIND_BREITE = 700
BELEG_AB = 0.9
"""Ein Wort zählt 1 geteilt durch die Zahl der Bilder, bei denen es steht."""
ZU_HAEUFIG_AB_ANTEIL = 0.5
ABSTAND_DER_STUFEN = 10

ANGEBOT = "angebot"
MOTIV = "motiv"

_FELDER = ("image", "image_w", "image_h", "image_src", "image_kind")
_SIEGEL = re.compile(
    r"siegel|testsieg|auszeichnung|ausgezeichnet|bewertung|tüv|tuev|"
    r"note\s+sehr\s+gut|leserwahl|award",
    re.I,
)
_LABEL = re.compile(
    r"energielabel|energy[-_]?label|energieeffizienz|eprel|produktdatenblatt|"
    r"datenblatt",
    re.I,
)
_WORT = re.compile(r"[a-zäöüß0-9]{3,}")
_FUELLWOERTER = frozenset(
    [
        "und",
        "der",
        "die",
        "das",
        "mit",
        "fuer",
        "für",
        "von",
        "den",
        "dem",
        "ein",
        "eine",
        "einen",
        "bei",
        "auf",
        "aus",
        "zum",
        "zur",
        "des",
        "ist",
        "sind",
        "wird",
        "werden",
        "sich",
        "auch",
        "nur",
        "alle",
        "allen",
        "mehr",
        "jetzt",
        "neu",
        "neue",
        "neuen",
    ]
)

Ablage = Callable[[str, Path], tuple[str, int, int] | None]
"""Legt ein Bild ab: Dateiname, Breite, Höhe; ``None``, wenn es nicht taugt."""


@dataclass(frozen=True)
class Wahl:
    """Die Bilder einer Aktion, bestes zuerst, und was sie belegen."""

    art: str
    urls: list[str]


def _bildordner(wurzel: Path) -> Path:
    return wurzel / "data/state/promo_images"


def waehle(
    aktionen: list[dict[str, Any]], bilder: list[Bild], hauptseite: str
) -> dict[str, Wahl]:
    """Die Bilder je Aktion einer Marke; ``aktionen`` mit der stärksten zuerst.

    Belegt ist ein Bild im Link des Angebots, dann im Link auf dieselbe Seite mit
    anderen Parametern, dann mit einem seltenen Wort des Angebots im Bildtext. Wer
    leer ausgeht und auf seiner Seite am stärksten ist, bekommt deren allgemeines
    Motiv. Jedes Bild wird einmal vergeben.
    """
    bilder = [
        b for b in bilder if bild_quellen.taugt(b.url) and not _LABEL.search(b.url)
    ]
    haeufig = Counter(wort for b in bilder for wort in _worte(b.text))
    paare = [
        (guete, e["id"], b.url)
        for e in aktionen
        for b in bilder
        if (guete := _guete(e, b, haeufig, len(bilder)))
    ]
    wahl: dict[str, Wahl] = {}
    vergeben: set[str] = set()
    for _, kennung, url in sorted(paare, key=lambda p: -p[0]):
        urls = wahl.setdefault(kennung, Wahl(ANGEBOT, [])).urls
        if url not in vergeben and len(urls) < VERSUCHE_JE_AKTION:
            urls.append(url)
            vergeben.add(url)
    wahl = {kennung: w for kennung, w in wahl.items() if w.urls}

    for seite in dict.fromkeys(b.seite for b in bilder):
        leer = [
            e["id"]
            for e in aktionen
            if (e.get("source_url") or hauptseite) == seite and e["id"] not in wahl
        ]
        motive = [
            b.url
            for b in bilder
            if b.seite == seite and b.url not in vergeben and _ist_motiv(b)
        ][:VERSUCHE_JE_AKTION]
        if leer and motive:
            wahl[leer[0]] = Wahl(MOTIV, motive)
            vergeben.update(motive)
    return wahl


def hole(
    wurzel: Path,
    bestand: dict[str, dict[str, Any]],
    wahl: dict[str, Wahl],
    lege_ab: Ablage,
) -> None:
    """Legt je Aktion das erste brauchbare Bild ab; ohne eines hat sie keins mehr."""
    for kennung, w in wahl.items():
        eintrag = bestand[kennung]
        for feld in _FELDER:
            eintrag.pop(feld, None)
        for url in w.urls:
            try:
                abgelegt = lege_ab(url, _bildordner(wurzel))
            except Exception as exc:  # noqa: BLE001 - ein Bild hält den Lauf nicht auf
                log.warning("Bild %s nicht ladbar: %s", url, exc)
                continue
            if abgelegt:
                eintrag.update(zip(_FELDER, (*abgelegt, url, w.art), strict=True))
                break


def raeume_auf(wurzel: Path, bestand: Iterable[dict[str, Any]]) -> None:
    """Löscht Bilder, die keine Aktion mehr nennt, auch keine ausgelaufene."""
    ordner = _bildordner(wurzel)
    gebraucht = {e["image"] for e in bestand if e.get("image")}
    bild_quellen.behalte(ordner, gebraucht)
    for datei in ordner.glob("*"):
        if datei.name not in gebraucht:
            datei.unlink()


def ohne_fehlende(wurzel: Path, aktionen: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Die Aktionen; wer auf ein unbekanntes Bild zeigt, steht ohne Bild da."""
    bekannt = bild_quellen.vorhanden(_bildordner(wurzel))
    return [
        e
        if e.get("image") in bekannt
        else {k: v for k, v in e.items() if k not in _FELDER}
        for e in aktionen
    ]


def veroeffentliche(
    wurzel: Path, ziel: Path, aktionen: Iterable[dict[str, Any]]
) -> None:
    """Kopiert die gezeigten Bilder in die Website und entfernt dort alte."""
    namen = {e["image"] for e in aktionen if e.get("image")}
    ziel.mkdir(parents=True, exist_ok=True)
    for datei in ziel.iterdir():
        if datei.name not in namen:
            datei.unlink()
    for name in namen:
        quelle = _bildordner(wurzel) / name
        if quelle.exists():
            shutil.copyfile(quelle, ziel / name)


def _guete(e: dict[str, Any], bild: Bild, haeufig: Counter[str], anzahl: int) -> float:
    """Wie gut das Bild zur Aktion belegt ist, 0 ohne Beleg."""
    breite = min((bild.breite or 0) / 10_000, 1)
    if bild.ziel and bild.ziel == e["url"]:
        return 3 * ABSTAND_DER_STUFEN + breite
    if bild.ziel and _gleiche_unterseite(bild.ziel, e["url"]):
        return 2 * ABSTAND_DER_STUFEN + breite
    gemeinsam = _worte(f"{e['headline']} {e['description']}") & _worte(bild.text)
    grenze = max(2, int(anzahl * ZU_HAEUFIG_AB_ANTEIL))
    gewicht = sum(1 / haeufig[w] for w in gemeinsam if haeufig[w] <= grenze)
    return min(gewicht, ABSTAND_DER_STUFEN) + breite / 10 if gewicht >= BELEG_AB else 0


def _ist_motiv(bild: Bild) -> bool:
    gross = bild.breite is None or bild.breite >= MOTIV_MIND_BREITE
    return gross and not _SIEGEL.search(bild.text)


def _worte(text: str) -> set[str]:
    return set(_WORT.findall(text.lower())) - _FUELLWOERTER


def _gleiche_unterseite(a: str, b: str) -> bool:
    """Gleich bis auf Parameter. Die Startseite belegt nichts: Dorthin führt alles."""
    (host_a, pfad_a), (host_b, pfad_b) = (
        (t.netloc.lower(), t.path.rstrip("/").lower()) for t in map(urlsplit, (a, b))
    )
    return pfad_a != "" and (host_a, pfad_a) == (host_b, pfad_b)
