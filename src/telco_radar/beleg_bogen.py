"""Bildbögen: alle Preisbilder eines (Gerät, Anbieter, Tag) in EINER Datei.

Am 22.11.2026 scheiterten 313 von 1659 Preisbildern am Ratenlimit des Tokens
(``HTTP 403: API rate limit exceeded``, rund 1000 Aufrufe je Stunde und Repo, ein
Anhang ist ein Aufruf). Jetzt legt ``baue_boegen`` die Bilder eines Paares
untereinander in einen Bogen (WebP); jeder Streifen trägt über dem Bild seine
Beschriftung (Tarif, Raten), damit der Bogen auch allein lesbar ist. Der Dateiname
nennt Breite, Höhe und die Kennungen der Streifen (``beleg_regeln.bogen_dateiname``),
daraus ergibt sich der Ausschnitt jeder Zeile ohne weiteren Aufruf. Alle Streifen eines
Bogens sind gleich hoch (der höchste bestimmt es), kleinere Bilder stehen oben links,
nie vergrößert; ein zu breites oder zu hohes Bild wird verkleinert, nie beschnitten.
Ein Ansichtsbogen (Schritt ``ansicht``) ist ein Raster: die Zellen stehen zeilenweise
in so wenigen Spalten wie nötig (``beleg_regeln.ansicht_spalten``), denn ein Bogen ist
ein Upload und das Stundenlimit zählt Uploads; seine Bilder sind höchstens
``BREITE_ANSICHT`` Pixel breit (die Seite zeigt sie nie breiter als 640 px,
``.gr-ausschnitt-link``).

Ein Bild, das sich nicht lesen lässt, und eine doppelte Kennung stehen im Protokoll
(Clean Code 5); der Streifen fehlt dann, die Zeile hat kein Bild und die Seite nennt es.
Kein Netz, kein LLM, keine Uhr.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date
from pathlib import Path

from PIL import Image, ImageDraw, UnidentifiedImageError

from . import beleg_schrift
from .beleg_raster import ANSICHT
from .beleg_regeln import (
    BOGEN_MAX_HOEHE,
    bogen_dateiname,
    kennung_laenge,
    zerlege_bogenname,
)

BREITE_MAX = 1280
"""Breiter wird kein Bild im Bogen (wie ``collect.geraete.belegbild.BREITE_MAX``)."""
BREITE_ANSICHT = 800
"""Breiter wird kein Bild im Ansichtsbogen (Verkleinerung nur darüber): die Seite
zeigt einen Streifen höchstens 640 px breit, 800 px lassen Reserve für die Schrift."""
SCHRIFT_KLEIN, SCHRIFT_GROSS = 18, 26
"""Schriftgröße der Beschriftung bis und ab ``BREITE_GROSS`` Pixel Bogenbreite."""
BREITE_GROSS = 800
HOEHE_MAX = 0xFFF
"""Höchster Streifen: so viel fasst der Name (drei Hex-Ziffern)."""
RAND = 6
HINTERGRUND = (238, 241, 245)
BAND = (222, 229, 238)
TINTE = (24, 28, 34)
QUALITAET = 80
LUECKE_TEXT = "Tarif unbekannt"
GRUND_VERDECKT = "Preis im Bild verdeckt"
DUNKEL = 100
"""Helligkeit (0 bis 255), darunter gilt ein Pixel als dunkel."""
DUNKEL_ANTEIL = 0.7
"""Anteil dunkler Pixel einer Zeile, ab dem sie zum Kopfband zählt."""
VERDECKT_ANTEIL = 0.30
"""Kopfband über diesem Anteil der Bildhöhe: der Preis ist verdeckt."""
VERDECKT_GANZ = 0.9
"""Ab diesem Anteil ist das ganze Bild dunkel, kein Kopfband über einem Bild."""
ABKUERZUNG = "…"


@dataclass(frozen=True)
class Kachel:
    """Ein Preisbild mit der ``beleg_id`` seiner Messung und seiner Beschriftung."""

    beleg_id: str
    datei: Path
    text: str


@dataclass(frozen=True)
class Bogen:
    """Ein geschriebener Bogen und die ``beleg_id`` seiner Streifen von oben nach
    unten."""

    datei: Path
    beleg_ids: tuple[str, ...]


@dataclass(frozen=True)
class _Streifen:
    kachel: Kachel
    bild: Image.Image
    kennung: str


def beschriftung(tarif: str | None, raten: int | None) -> str:
    """Der Text über einem Streifen: Tarif und Zahl der Raten; eine Lücke heißt
    „Tarif unbekannt“ beziehungsweise fehlt, nie 0 Raten."""
    teile = [(tarif or "").strip() or LUECKE_TEXT]
    if raten:
        teile.append(f"{raten} Raten")
    return " · ".join(teile)


def _kuerze(text: str, schrift, breite: int) -> str:
    """Der Text, abgeschnitten mit „…“, wenn er nicht in ``breite`` Pixel passt."""
    if schrift.getlength(text) <= breite:
        return text
    while text and schrift.getlength(text + ABKUERZUNG) > breite:
        text = text[:-1]
    return text.rstrip() + ABKUERZUNG


def _oeffne(kachel: Kachel, breite_max: int = BREITE_MAX) -> Image.Image:
    """Das Bild, höchstens ``breite_max`` breit und so hoch, dass der Streifen in den
    Namen passt; wirft ``OSError`` oder ``ValueError`` bei einem unlesbaren Bild."""
    try:
        with Image.open(kachel.datei) as roh:
            bild = roh.convert("RGB")
    except UnidentifiedImageError as fehler:
        raise ValueError(f"kein Bild: {fehler}") from fehler
    faktor = min(1.0, breite_max / bild.width, (HOEHE_MAX // 2) / bild.height)
    if faktor < 1.0:
        bild = bild.resize(
            (max(1, round(bild.width * faktor)), max(1, round(bild.height * faktor))),
            Image.Resampling.LANCZOS,
        )
    return bild


def _verdeckt(bild: Image.Image) -> bool:
    """Liegt oben ein dunkles Kopfband über mehr als ``VERDECKT_ANTEIL`` der Höhe? Dann
    hat die feste Kopfzeile der Anbieterseite den Preis verdeckt (1&1, 22.11.2026: 142
    von 994 Bildern, Band über 38 % der Höhe, lesbare Bilder 0 bis 1 %)."""
    grau = bild.convert("L")
    breite, hoehe = grau.size
    zeilen = 0
    for y in range(hoehe):
        histogramm = grau.crop((0, y, breite, y + 1)).histogram()
        if sum(histogramm[:DUNKEL]) < DUNKEL_ANTEIL * breite:
            break
        zeilen += 1
    return VERDECKT_ANTEIL * hoehe < zeilen < VERDECKT_GANZ * hoehe


def _mass(streifen: Sequence[_Streifen]) -> tuple[int, int, int, int]:
    """Breite, Streifenhöhe, Schriftgröße und Höhe der Beschriftung eines Bogens."""
    breite = max(s.bild.width for s in streifen)
    groesse = SCHRIFT_GROSS if breite >= BREITE_GROSS else SCHRIFT_KLEIN
    kopf = round(groesse * 1.7)
    hoehe = kopf + max(s.bild.height for s in streifen) + RAND
    return breite, hoehe, groesse, kopf


def _passt(
    geraet_id: str, anbieter_id: str, datum: date, auswahl, schritt: str = "preis"
) -> bool:
    breite, hoehe, _, _ = _mass(auswahl)
    try:
        bogen_dateiname(
            geraet_id,
            anbieter_id,
            datum,
            breite,
            hoehe,
            [s.kennung for s in auswahl],
            schritt,
        )
    except ValueError:
        return False
    return True


def _zeichne(streifen: Sequence[_Streifen], ziel: Path, spalten: int = 1) -> None:
    breite, hoehe, groesse, kopf = _mass(streifen)
    zeilen = -(-len(streifen) // spalten)
    leinwand = Image.new("RGB", (breite * spalten, hoehe * zeilen), HINTERGRUND)
    stift = ImageDraw.Draw(leinwand)
    schrift = beleg_schrift.schrift(groesse)
    for nr, s in enumerate(streifen):
        links, oben = (nr % spalten) * breite, (nr // spalten) * hoehe
        stift.rectangle([links, oben, links + breite, oben + kopf - 1], fill=BAND)
        text = _kuerze(s.kachel.text, schrift, breite - 2 * RAND)
        stift.text(
            (links + RAND, oben + round(groesse * 0.35)), text, font=schrift, fill=TINTE
        )
        leinwand.paste(s.bild, (links, oben + kopf))
    ziel.parent.mkdir(parents=True, exist_ok=True)
    leinwand.save(ziel, "WEBP", quality=QUALITAET, method=4)


def baue_boegen(
    geraet_id: str,
    anbieter_id: str,
    datum: date,
    kacheln: Sequence[Kachel],
    ziel: Path,
    schritt: str = "preis",
) -> tuple[list[Bogen], list[str]]:
    """Die Bögen eines Paares nach ``ziel`` und das Protokoll (ein Satz je Auslassung).

    Reihenfolge nach ``beleg_id``: gleiche Eingabe, gleiche Namen. Passen die Streifen
    nicht in einen Namen (``MAX_NAME_LAENGE``) oder eine Höhe (``BOGEN_MAX_HOEHE``),
    folgt der nächste Bogen. Die Kennung eines Streifens sind die ersten
    ``KENNUNG_BOGEN`` Zeichen seiner ``beleg_id``; ist sie keine Hex-Zahl oder
    kommt sie im Paar doppelt vor, fehlt der Streifen (Protokoll). ``schritt`` nennt den
    Schritt der Bildfolge, dessen Ansichten der Bogen trägt (``beleg_regeln``); das
    verdeckte Kopfband prüft nur der Preisbogen (Ansichten haben Kopfbilder); in einem
    Ansichtsbogen stehen die Streifen nach Höhe geordnet (alle so hoch wie der höchste).
    """
    zeilen: list[str] = []
    streifen: list[_Streifen] = []
    gesehen: dict[str, str] = {}
    for kachel in sorted(kacheln, key=lambda k: k.beleg_id):
        laenge = kennung_laenge(schritt)
        kennung = kachel.beleg_id[:laenge]
        if len(kennung) < laenge or not all(c in "0123456789abcdef" for c in kennung):
            zeilen.append(f"{kachel.beleg_id[:16]}: keine Kennung, kein Streifen")
            continue
        if kennung in gesehen:
            zeilen.append(
                f"{kennung}: doppelt ({gesehen[kennung][:16]}, "
                f"{kachel.beleg_id[:16]}), zweiter Streifen fehlt"
            )
            continue
        try:
            bild = _oeffne(kachel, BREITE_ANSICHT if schritt == ANSICHT else BREITE_MAX)
        except (OSError, ValueError) as fehler:
            zeilen.append(f"{kennung}: Bild unlesbar ({fehler}), kein Streifen")
            continue
        if schritt == "preis" and _verdeckt(bild):
            zeilen.append(f"{kennung}: {GRUND_VERDECKT}, kein Streifen")
            continue
        gesehen[kennung] = kachel.beleg_id
        streifen.append(_Streifen(kachel, bild, kennung))
    if schritt != "preis":
        streifen.sort(key=lambda s: -s.bild.height)
    gruppen: list[list[_Streifen]] = []
    for s in streifen:
        if gruppen and _passt(
            geraet_id, anbieter_id, datum, [*gruppen[-1], s], schritt
        ):
            gruppen[-1].append(s)
        elif _passt(geraet_id, anbieter_id, datum, [s], schritt):
            gruppen.append([s])
        else:
            zeilen.append(f"{s.kennung}: Streifen passt in keinen Bogen, fehlt")
    boegen: list[Bogen] = []
    for gruppe in gruppen:
        breite, hoehe, _, _ = _mass(gruppe)
        name = bogen_dateiname(
            geraet_id,
            anbieter_id,
            datum,
            breite,
            hoehe,
            [s.kennung for s in gruppe],
            schritt,
        )
        gelesen = zerlege_bogenname(name)
        if (
            gelesen is None
            or gelesen.kennungen != tuple(s.kennung for s in gruppe)
            or gelesen.schritt != schritt
            or gelesen.breite != breite
            or gelesen.ausschnitt(0)["bh"] > BOGEN_MAX_HOEHE
        ):
            raise RuntimeError(f"Bogenname nicht umkehrbar: {name}")
        _zeichne(gruppe, ziel / name, gelesen.spalten)
        boegen.append(Bogen(ziel / name, tuple(s.kachel.beleg_id for s in gruppe)))
    return boegen, zeilen
