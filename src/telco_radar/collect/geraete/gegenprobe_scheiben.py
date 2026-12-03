"""Scheiben und Montage des Konfigurationsbilds (``gegenprobe_bild``).

Liegt die Konfiguration einer Seite weiter auseinander, als ein Bild fasst (o2:
Überschrift, Speicher, Tarif und Raten über 1900 px), fotografiert ``montage`` je
Gruppe nahe beieinander liegender Merkmale eine Scheibe und den Preisbereich eine
eigene; ``montiere`` setzt die Scheiben links untereinander und den Preis rechts
daneben zu EINEM Bild. Von der Seite stammt jedes Pixel einer Scheibe; dazu kommen
schwarze Trennlinien in grauem Zwischenraum und ein schwarzes Band unten mit der
Beschriftung „zusammengesetzt aus N Ausschnitten derselben Seite“ (``beschriftung``);
die Zeile der Seite nennt es ebenfalls (``Lesung.bild_scheiben``). Jede Scheibe
prüft nur ihre eigenen Kacheln (``bild_zeigt`` nennt nur, was in einer Scheibe ganz
zu sehen ist). Der Preisbereich steht allein, weil er auf manchen
Seiten haftet (congstar) und nach dem Rollen woanders liegt als die Kacheln.
"""

from __future__ import annotations

import io
from collections.abc import Callable
from dataclasses import dataclass
from typing import TYPE_CHECKING

from PIL import Image, ImageDraw

from ...beleg_schrift import schrift
from .gegenprobe_merkmale import GERAET, PREIS, RATEN, SPEICHER, TARIF

if TYPE_CHECKING:
    from playwright.sync_api import Page

WIDERSPRUCH = "widersprüchlicher Preis"
ORDNUNG = (GERAET, SPEICHER, TARIF, RATEN, PREIS, WIDERSPRUCH)
EINZEL_HOECHSTENS_PX = 1_000
"""Bis zu dieser Höhe ist alles ein Bild; ist die Konfiguration weiter auseinander,
fotografiert ``aufnehme`` Scheiben (Modulkopf)."""
SCHEIBE_LUECKE_PX = 60
"""Merkmale näher beieinander als so viel Abstand teilen eine Scheibe."""
SCHEIBE_HOEHE_PX = 700
SCHEIBE_BREITE_MIN_PX = 320
"""Eine schmale Kachel wird auf diese Breite geweitet (die Seite rechts daneben)."""
SPALT_PX = 16
GRUND_FARBE = (205, 208, 214)
"""Zwischenraum der zusammengesetzten Scheiben (keine Farbe der Anbieterseite)."""
LINIE_FARBE = (0, 0, 0)
LINIE_PX = 2
BAND_PX = 26
SCHRIFT_PX = 16
HOEHE_BILD_PX = 1_100
"""Höher wird das fertige Bild nicht (es wird sonst verkleinert): so passen die
Streifen eines Bogens (``beleg_bogen``, 16 000 px) in mindestens so viele Bogen, wie
der Dateiname Kennungen fasst (``tests/test_gegenprobe_bildinhalt.py``)."""

Fotografie = Callable[..., "tuple[bytes, dict, dict]"]
"""``gegenprobe_bild._fotografiere``: (Seite, Rechteck, Merkmale, gelesener Text,
Mindestbreite, Widerspruch suchen) → Bild, Befund je Merkmal, gemessenes Rechteck."""
GRUND_GEAENDERT = "Auswahl änderte sich während der Aufnahme"
"""Zwischen den Scheiben war eine Wahl nicht mehr dieselbe: ein Bild aus zwei Zuständen
der Seite belegt nichts (``gegenprobe_bild.aufnehme`` prüft nach der letzten
Scheibe)."""


@dataclass(frozen=True)
class Scheibe:
    """Ein fotografierter Ausschnitt der Seite (Dokument-Koordinaten) und die Merkmale,
    deren Kacheln ganz darin liegen."""

    namen: tuple[str, ...]
    rechteck: dict[str, float]


def vereinige(kaesten: list[dict]) -> dict:
    """Das kleinste Rechteck um alle ``kaesten`` (x, y, w, h)."""
    x = min(k["x"] for k in kaesten)
    y = min(k["y"] for k in kaesten)
    x2 = max(k["x"] + k["w"] for k in kaesten)
    y2 = max(k["y"] + k["h"] for k in kaesten)
    return {"x": x, "y": y, "w": x2 - x, "h": y2 - y}


def zu_weit(gefunden: dict) -> bool:
    """Liegt die Konfiguration weiter auseinander, als ein Bild fasst?"""
    preis = gefunden.get("preis")
    kaesten = ([preis] if preis else []) + list(
        (gefunden.get("merkmale") or {}).values()
    )
    return len(kaesten) > 1 and vereinige(kaesten)["h"] > EINZEL_HOECHSTENS_PX


def plane_scheiben(gefunden: dict) -> tuple[list[list[str]], dict | None]:
    """Die Merkmale in Gruppen nahe beieinander (je Gruppe eine Scheibe, von oben nach
    unten) und der Preiskasten für sich."""
    merkmale = gefunden.get("merkmale") or {}
    gruppen: list[list[str]] = []
    for name in sorted(merkmale, key=lambda m: (merkmale[m]["y"], ORDNUNG.index(m))):
        if gruppen:
            bisher = vereinige([merkmale[n] for n in gruppen[-1]])
            neu = vereinige([bisher, merkmale[name]])
            nah = merkmale[name]["y"] - (bisher["y"] + bisher["h"]) <= SCHEIBE_LUECKE_PX
            if (
                nah
                and neu["h"] <= SCHEIBE_HOEHE_PX
                and neu["w"] <= 2 * SCHEIBE_HOEHE_PX
            ):
                gruppen[-1].append(name)
                continue
        gruppen.append([name])
    return gruppen, gefunden.get("preis")


def montage(
    seite: Page, gefunden: dict, gelesen: str | None, fotografiere: Fotografie
) -> tuple[bytes, dict, list[str], list[Scheibe]]:
    """Je Gruppe und für den Preis eine Scheibe fotografieren und zusammensetzen:
    Bild (PNG), Befund je Merkmal, die Merkmale darin und die Scheiben. Der Preis
    wartet auf die gelesenen Beträge; den Widerspruch (fremder Monatspreis) sucht jede
    Scheibe in ihrem eigenen Ausschnitt."""
    gruppen, preis = plane_scheiben(gefunden)
    merkmale = gefunden.get("merkmale") or {}
    links: list[bytes] = []
    befund: dict[str, str] = {}
    scheiben: list[Scheibe] = []
    for namen in gruppen:
        rechteck = vereinige([merkmale[n] for n in namen])
        png, b, r = fotografiere(
            seite, rechteck, namen, None, SCHEIBE_BREITE_MIN_PX, True
        )
        links.append(png)
        befund.update({n: b.get(n, "nicht gefunden") for n in namen})
        if WIDERSPRUCH in b:
            befund.setdefault(WIDERSPRUCH, b[WIDERSPRUCH])
        scheiben.append(Scheibe(tuple(namen), r))
    rechts = None
    if preis:
        rechts, b, r = fotografiere(seite, preis, [PREIS], gelesen, 0, True)
        befund[PREIS] = b.get(PREIS, "nicht gefunden")
        if WIDERSPRUCH in b:
            befund.setdefault(WIDERSPRUCH, b[WIDERSPRUCH])
        scheiben.append(Scheibe((PREIS,), r))
    drin = sorted((n for g in gruppen for n in g), key=ORDNUNG.index)
    return montiere(links, rechts), befund, drin + ([PREIS] if preis else []), scheiben


def beschriftung(n: int) -> str:
    """Der feste Text im Bild einer Montage aus ``n`` Ausschnitten."""
    return f"zusammengesetzt aus {n} Ausschnitten derselben Seite"


def montiere(links: list[bytes], rechts: bytes | None) -> bytes:
    """Die Scheiben links untereinander, der Preis rechts daneben (PNG), schwarze
    Linien im Zwischenraum und unten ein Band mit ``beschriftung``."""
    spalte = [Image.open(io.BytesIO(p)).convert("RGB") for p in links]
    preis = Image.open(io.BytesIO(rechts)).convert("RGB") if rechts else None
    breite_l = max((t.width for t in spalte), default=0)
    hoehe_l = sum(t.height for t in spalte) + SPALT_PX * max(len(spalte) - 1, 0)
    breite = breite_l + (preis.width if preis else 0)
    breite += SPALT_PX if preis and spalte else 0
    hoehe = max(hoehe_l, preis.height if preis else 0)
    leinwand = Image.new("RGB", (breite, hoehe + BAND_PX), GRUND_FARBE)
    stift = ImageDraw.Draw(leinwand)
    mitte = SPALT_PX // 2 - LINIE_PX // 2
    oben = 0
    for t in spalte:
        leinwand.paste(t, (0, oben))
        oben += t.height
        if t is not spalte[-1]:
            stift.rectangle(
                [0, oben + mitte, breite_l - 1, oben + mitte + LINIE_PX - 1],
                fill=LINIE_FARBE,
            )
        oben += SPALT_PX
    if preis:
        x = breite_l + (SPALT_PX if spalte else 0)
        leinwand.paste(preis, (x, 0))
        if spalte:
            stift.rectangle(
                [
                    x - SPALT_PX + mitte,
                    0,
                    x - SPALT_PX + mitte + LINIE_PX - 1,
                    hoehe - 1,
                ],
                fill=LINIE_FARBE,
            )
    stift.rectangle([0, hoehe, breite, hoehe + BAND_PX], fill=LINIE_FARBE)
    text = beschriftung(len(spalte) + (1 if preis else 0))
    stift.text((6, hoehe + 4), text, font=schrift(SCHRIFT_PX), fill=(255, 255, 255))
    ausgabe = io.BytesIO()
    leinwand.save(ausgabe, "PNG")
    return ausgabe.getvalue()
