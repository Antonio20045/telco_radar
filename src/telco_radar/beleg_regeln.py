"""Belegbilder zu gemessenen Preisen: Dateiname, Release-Tags, Schwelle, Anzeigefenster.

Der Klick-Tageslauf macht zu jedem Preis ein Bild der Anbieterseite. Die Bilder liegen
als Anhänge von GitHub-Releases, nie im Repo (öffentlich, die Historie wüchse für
immer): je Tag ein Release ``belege-JJJJ-MM-TT``, die großer Preisänderungen zusätzlich
in ``belege-gross-JJJJ-MM``.

Archiv (23.11.2026, Antonio: jeder Beleg bleibt abrufbar): **nichts wird gelöscht**,
weder Release noch Anhang; die frühere Löschfrist ist abgeschafft. Es bleiben nur
Anzeigefenster: ``ANZEIGE_TAGE`` und ``ANZEIGE_GROSS_TAGE`` bestimmen, was
``data/state/belege_manifest.json`` (die Bilder neben dem Angebot) auflistet; ältere
Belege stehen im Tagesarchiv ``data/state/geraete_lauf/belege/`` (``beleg_archiv``).

Warum das trägt (Manifest vom 23.11.2026, 8 Tage): ein Tag hat bis zu rund 1200
Anhänge, GitHub erlaubt 1000 je Release; je Tag gilt ``MAX_ANHAENGE_JE_RELEASE``, ab dem
900. Anhang beginnt ``belege-JJJJ-MM-TT-2``. Anhänge kosten keinen Platz im Repo; das
Stundenlimit des Tokens (rund 1000 Aufrufe, geteilt mit allen Workflows) trifft nur
Lesen und Hochladen: gelesen werden nur die jüngsten Tage
(``beleg_archiv.FRISCH_TAGE``), Älteres kommt aus dem Tagesarchiv im Repo, die Tags
sind aus Datum und Anbieter berechenbar (``beleg_archiv.lies_releases``).

Der Dateiname trägt die stabilen Schlüssel
``<geraet_id>__<anbieter_id>__<JJJJ-MM-TT>.webp``: ``geraet_id`` ist Gerät und Speicher
des Katalogs (``geraete_tco_karten.modell_schluessel``), ``anbieter_id`` der
ASCII-Schlüssel des Anbieternamens (``anbieter_schluessel``), nie ein Titeltext; die
Seite liest nur die Anhänge der Releases (``beleg_manifest``).

Ein altes Folgebild (``beleg_bildfolge``, bis 23.11.2026) heißt
``<geraet_id>__<anbieter_id>__<JJJJ-MM-TT>__<schritt>__<kennung>.webp``: ``schritt`` mit
Bindestrich (``geraet-speicher``), ``kennung`` die ersten ``KENNUNG_LAENGE`` Zeichen der
``beleg_id``; Datum und Fenster wie beim Einzelbild (``datum_der_datei``).

Bogen (22.11.2026): die Preisbilder eines (Gerät, Anbieter, Tag) liegen untereinander in
``<geraet_id>__<anbieter_id>__<JJJJ-MM-TT>__bogen__<BBBB><HHH><k1>…<kn>.webp``: Breite
``BBBB`` und Streifenhöhe ``HHH`` in Pixel (hex), dann die ersten ``KENNUNG_BOGEN``
Zeichen der ``beleg_id`` jedes Streifens von oben nach unten (``zerlege_bogenname``).
Ansichten (23.11.2026): ``…__bogen-ansicht__…`` (``Bogenname.schritt``), Raster mit
``BBBB`` und ``HHH`` je Zelle (``beleg_raster``).

Große Änderung: die Gesamtkosten über 24 Monate weichen von der letzten Messung
derselben Konfiguration um mindestens ``GROSS_PROZENT`` Prozent ODER ``GROSS_EURO`` Euro
ab. Ohne frühere Messung oder bei einer Lücke (``None``) ist die Änderung nie groß: was
nicht vergleichbar ist, fällt aus dem Vergleich (Clean Code 3, 4). Stdlib, kein Netz."""

from __future__ import annotations

import hashlib
import re
import unicodedata
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, timedelta

from .beleg_raster import ANSICHT, ansicht_spalten, pruefe_flaeche, spalten_von, zelle

REPO = "Antonio20045/telco_radar"
ANZEIGE_TAGE = 7
"""Das Manifest listet die Belege der letzten Tage, ältere liegen im Tagesarchiv."""
ANZEIGE_GROSS_TAGE = 90
"""Dasselbe Fenster für die großen Änderungen (die Bilder des Monats-Releases)."""
ANZEIGE_GROSS_ANZAHL = 3
"""Dazu höchstens so viele ältere große Änderungen (die jüngsten der 90 Tage)."""
GROSS_PROZENT = 5
GROSS_EURO = 50
MAX_ANHAENGE_JE_RELEASE = 900
"""GitHub erlaubt höchstens 1000 Anhänge je Release; der Rest ist Reserve."""

ENDUNG = ".webp"
TRENNER = "__"
TAG_TAG = "belege-"
TAG_GROSS = "belege-gross-"
_ID = r"[a-z0-9]+(?:-[a-z0-9]+)*"
_NAME = re.compile(
    rf"^({_ID}){TRENNER}({_ID}){TRENNER}(\d{{4}}-\d{{2}}-\d{{2}}){ENDUNG}$"
)
KENNUNG_LAENGE = 16
_KENNUNG = rf"[0-9a-f]{{{KENNUNG_LAENGE}}}"
_FOLGE = re.compile(
    rf"^({_ID}){TRENNER}({_ID}){TRENNER}(\d{{4}}-\d{{2}}-\d{{2}}){TRENNER}({_ID})"
    rf"{TRENNER}({_KENNUNG}){ENDUNG}$"
)
KENNUNG_BOGEN = 12
"""Zeichen der ``beleg_id``, die einen Streifen im Bogen nennen (48 Bit: im Paar eines
Tages ist eine Verwechslung ausgeschlossen, ``baue_boegen`` prüft es trotzdem)."""
KENNUNG_ANSICHT = 6
"""Zeichen der Kennung einer Ansicht im Bogennamen (24 Bit, mehr Streifen je Bogen);
zwei Ansichten eines Paares mit gleichem Anfang lädt der Job nicht hoch."""
BOGEN = "bogen"
MAX_NAME_LAENGE = 200
"""Längster Dateiname eines Bogens; mehr als 200 Zeichen ist bei GitHub nicht belegt."""
BOGEN_MAX_HOEHE = 16000
"""Höchste Bogenhöhe in Pixel (WebP erlaubt 16383)."""
_BOGEN = re.compile(
    rf"^({_ID}){TRENNER}({_ID}){TRENNER}(\d{{4}}-\d{{2}}-\d{{2}}){TRENNER}{BOGEN}"
    rf"(?:-({_ID}))?{TRENNER}([0-9a-f]{{4}})([0-9a-f]{{3}})"
    rf"((?:[0-9a-f]{{{KENNUNG_ANSICHT}}})+){ENDUNG}$"
)
_TAG = re.compile(r"^belege-(\d{4}-\d{2}-\d{2})(?:-(\d+))?$")
_TAG_GROSS = re.compile(r"^belege-gross-(\d{4})-(\d{2})(?:-(\d+))?$")
_ID_PRUEFUNG = re.compile(rf"^{_ID}$")


@dataclass(frozen=True)
class Dateiname:
    """Der zerlegte Dateiname eines Belegs."""

    geraet_id: str
    anbieter_id: str
    datum: date

    @property
    def schluessel(self) -> str:
        """Gerät und Anbieter ohne Datum."""
        return f"{self.geraet_id}{TRENNER}{self.anbieter_id}"


@dataclass(frozen=True)
class Folgename:
    """Der zerlegte Dateiname eines Folgebilds."""

    geraet_id: str
    anbieter_id: str
    datum: date
    schritt: str
    kennung: str

    @property
    def paar(self) -> tuple[str, str, str]:
        """Gerät, Anbieter und Tag: der Schlüssel des Einzelbilds."""
        return (self.geraet_id, self.anbieter_id, self.datum.isoformat())


@dataclass(frozen=True)
class Bogenname:
    """Der zerlegte Dateiname eines Bogens: Streifen von oben nach unten."""

    geraet_id: str
    anbieter_id: str
    datum: date
    breite: int
    hoehe: int
    kennungen: tuple[str, ...]
    schritt: str = "preis"

    @property
    def paar(self) -> tuple[str, str, str]:
        """Gerät, Anbieter und Tag wie ``Folgename.paar``."""
        return (self.geraet_id, self.anbieter_id, self.datum.isoformat())

    @property
    def spalten(self) -> int:
        """Spalten des Rasters (nur ein Ansichtsbogen hat mehr als eine)."""
        return spalten_von(self.schritt, len(self.kennungen), self.hoehe)

    def ausschnitt(self, nr: int) -> dict[str, int]:
        """Der Streifen ``nr`` im Bogen: ``x``, ``y``, ``b``, ``h`` und die Größe des
        ganzen Bogens ``bw``, ``bh`` (Pixel)."""
        return zelle(nr, len(self.kennungen), self.spalten, self.breite, self.hoehe)


def kennung_laenge(schritt: str) -> int:
    """Zeichen je Streifen im Namen eines Bogens dieses Schritts."""
    return KENNUNG_ANSICHT if schritt == ANSICHT else KENNUNG_BOGEN


def bogen_dateiname(
    geraet_id: str,
    anbieter_id: str,
    datum: date,
    breite: int,
    hoehe: int,
    kennungen: Sequence[str],
    schritt: str = "preis",
) -> str:
    """Name eines Bogens (Modulkopf); wirft bei unbrauchbarer ID, Größe, Kennung oder
    Schritt, bei zu vielen Streifen für ``MAX_NAME_LAENGE``, ``BOGEN_MAX_HOEHE`` (ein
    Ansichtsbogen: ``beleg_raster``) oder zu großer Fläche."""
    if not 0 < breite <= 0xFFFF or not 0 < hoehe <= 0xFFF:
        raise ValueError(f"Bogengröße unbrauchbar: {breite}x{hoehe}")
    if not kennungen or len(set(kennungen)) != len(kennungen):
        raise ValueError("Bogen ohne Streifen oder mit doppelter Kennung")
    for kennung in kennungen:
        if not re.fullmatch(rf"[0-9a-f]{{{kennung_laenge(schritt)}}}", kennung):
            raise ValueError(f"Kennung unbrauchbar: {kennung!r}")
    spalten = spalten_von(schritt, len(kennungen), hoehe)
    if hoehe * -(-len(kennungen) // spalten) > BOGEN_MAX_HOEHE:
        raise ValueError(f"Bogen höher als {BOGEN_MAX_HOEHE} Pixel")
    pruefe_flaeche(len(kennungen), spalten, breite, hoehe)
    if not _ID_PRUEFUNG.match(schritt.replace("_", "-")):
        raise ValueError(f"schritt unbrauchbar: {schritt!r}")
    kopf = BOGEN if schritt == "preis" else f"{BOGEN}-{schritt.replace('_', '-')}"
    einzel = dateiname(geraet_id, anbieter_id, datum).removesuffix(ENDUNG)
    name = (
        f"{einzel}{TRENNER}{kopf}{TRENNER}{breite:04x}{hoehe:03x}"
        f"{''.join(kennungen)}{ENDUNG}"
    )
    if len(name) > MAX_NAME_LAENGE:
        raise ValueError(f"Bogenname länger als {MAX_NAME_LAENGE} Zeichen")
    return name


def zerlege_bogenname(name: str) -> Bogenname | None:
    """Die Teile eines Bogen-Namens; ``None``, wenn er nicht im Schema liegt."""
    treffer = _BOGEN.match(name or "")
    if not treffer:
        return None
    try:
        datum = date.fromisoformat(treffer.group(3))
    except ValueError:
        return None
    schritt = (treffer.group(4) or "preis").replace("-", "_")
    hex_, n = treffer.group(7), kennung_laenge(schritt)
    kennungen = tuple(hex_[i : i + n] for i in range(0, len(hex_), n))
    breite, hoehe = int(treffer.group(5), 16), int(treffer.group(6), 16)
    if len(hex_) % n or not breite or not hoehe:
        return None
    if len(set(kennungen)) != len(kennungen):
        return None
    if schritt == ANSICHT and ansicht_spalten(len(kennungen), hoehe) is None:
        return None
    return Bogenname(
        treffer.group(1), treffer.group(2), datum, breite, hoehe, kennungen, schritt
    )


def anbieter_schluessel(anbieter: str) -> str:
    """Stabiler ASCII-Schlüssel eines Anbieternamens, immer im Schema von ``dateiname``.

    ``1&1`` wird ``1-1``, ``ALDI TALK`` wird ``aldi-talk``, ``Telefónica`` wird
    ``telefonica``. Bleibt nach dem Falten nichts übrig (nur Zeichen außerhalb von
    ASCII), ist der Schlüssel ``anbieter-<8 Zeichen Prüfsumme des Namens>``: stabil, nie
    leer, nie ein Fehler, der das Hochladen aller anderen Bilder stoppt. Seite und
    Hochladen rufen dieselbe Funktion (CLAUDE.md Clean Code 1).
    """
    gefaltet = unicodedata.normalize("NFKD", anbieter or "").encode("ascii", "ignore")
    schluessel = re.sub(r"[^a-z0-9]+", "-", gefaltet.decode("ascii").lower()).strip("-")
    if schluessel:
        return schluessel
    pruefsumme = hashlib.sha1((anbieter or "").encode("utf-8")).hexdigest()[:8]
    return f"anbieter-{pruefsumme}"


def dateiname(geraet_id: str, anbieter_id: str, datum: date) -> str:
    """``<geraet_id>__<anbieter_id>__<JJJJ-MM-TT>.webp``; wirft bei unbrauchbarer ID."""
    for name, wert in (("geraet_id", geraet_id), ("anbieter_id", anbieter_id)):
        if not _ID_PRUEFUNG.match(wert or ""):
            raise ValueError(f"{name} unbrauchbar: {wert!r}")
    return f"{geraet_id}{TRENNER}{anbieter_id}{TRENNER}{datum.isoformat()}{ENDUNG}"


def folge_dateiname(
    geraet_id: str, anbieter_id: str, datum: date, schritt: str, beleg_id: str
) -> str:
    """Name des Folgebilds eines Schritts; wirft bei unbrauchbarer ID, Schritt oder
    ``beleg_id``. ``schritt`` darf Unterstriche tragen (``geraet_speicher``)."""
    kennung = kennung_von(beleg_id)
    if not _ID_PRUEFUNG.match(schritt.replace("_", "-")):
        raise ValueError(f"schritt unbrauchbar: {schritt!r}")
    einzel = dateiname(geraet_id, anbieter_id, datum).removesuffix(ENDUNG)
    return f"{einzel}{TRENNER}{schritt.replace('_', '-')}{TRENNER}{kennung}{ENDUNG}"


def kennung_von(beleg_id: str) -> str:
    """Kennung einer Position im Dateinamen; wirft bei einer ``beleg_id`` ohne Hex."""
    kennung = (beleg_id or "")[:KENNUNG_LAENGE]
    if not re.fullmatch(_KENNUNG, kennung):
        raise ValueError(f"beleg_id unbrauchbar: {beleg_id!r}")
    return kennung


def zerlege_folgename(name: str) -> Folgename | None:
    """Die Teile eines Folgebild-Namens; ``None``, wenn er nicht im Schema liegt."""
    treffer = _FOLGE.match(name or "")
    if not treffer:
        return None
    try:
        datum = date.fromisoformat(treffer.group(3))
    except ValueError:
        return None
    schritt = treffer.group(4).replace("-", "_")
    return Folgename(
        treffer.group(1), treffer.group(2), datum, schritt, treffer.group(5)
    )


def datum_der_datei(name: str) -> date | None:
    """Das Datum im Namen eines Einzel- oder Folgebilds; sonst ``None``."""
    einzel = zerlege_dateiname(name)
    if einzel is not None:
        return einzel.datum
    folge = zerlege_folgename(name)
    if folge is not None:
        return folge.datum
    bogen = zerlege_bogenname(name)
    return None if bogen is None else bogen.datum


def zerlege_dateiname(name: str) -> Dateiname | None:
    """Die Schlüssel eines Dateinamens; ``None``, wenn er nicht im Schema liegt."""
    treffer = _NAME.match(name or "")
    if not treffer:
        return None
    try:
        datum = date.fromisoformat(treffer.group(3))
    except ValueError:
        return None
    return Dateiname(treffer.group(1), treffer.group(2), datum)


def tages_tag(tag: date, teil: int = 1) -> str:
    """``belege-JJJJ-MM-TT``; ab dem zweiten Teil mit Zähler (``…-2``)."""
    basis = f"{TAG_TAG}{tag.isoformat()}"
    return basis if teil <= 1 else f"{basis}-{teil}"


def gross_tag(tag: date, teil: int = 1) -> str:
    """``belege-gross-JJJJ-MM``; ab dem zweiten Teil mit Zähler."""
    basis = f"{TAG_GROSS}{tag:%Y-%m}"
    return basis if teil <= 1 else f"{basis}-{teil}"


def ist_gross_tag(tag: str) -> bool:
    """Ist es ein Monats-Release für große Änderungen?"""
    return bool(_TAG_GROSS.match(tag))


def ist_beleg_tag(tag: str) -> bool:
    """Gehört der Tag ins Schema? Fremde Releases fasst nichts an."""
    return bool(_TAG.match(tag) or _TAG_GROSS.match(tag))


def _cent(euro: float) -> int:
    return round(euro * 100)


def ist_grosse_aenderung(vorher: float | None, jetzt: float | None) -> bool:
    """Wahr bei mindestens ``GROSS_PROZENT`` % oder ``GROSS_EURO`` € Abweichung.

    Gerechnet in Cent, damit der Rand exakt trifft (50,00 € sind groß, 49,99 € nicht).
    """
    if vorher is None or jetzt is None:
        return False
    unterschied = abs(_cent(jetzt) - _cent(vorher))
    if unterschied == 0:
        return False
    if unterschied >= GROSS_EURO * 100:
        return True
    return unterschied * 100 >= GROSS_PROZENT * abs(_cent(vorher))


def ist_anzeige_neu(datum: date, heute: date) -> bool:
    """Gehört der Beleg zu den letzten ``ANZEIGE_TAGE`` Tagen? (Alter 7 ja, 8 nein.)"""
    return (heute - datum).days <= ANZEIGE_TAGE


def release_ende(tag: str) -> date | None:
    """Der letzte Tag, den ein Release im Schema abdeckt; sonst ``None``.

    Tages-Release: sein Tag. Monats-Release: der letzte Tag des Monats.
    """
    treffer = _TAG.match(tag)
    if treffer:
        try:
            return date.fromisoformat(treffer.group(1))
        except ValueError:
            return None
    treffer = _TAG_GROSS.match(tag)
    if treffer:
        jahr, monat = int(treffer.group(1)), int(treffer.group(2))
        if not 1 <= monat <= 12:
            return None
        return date(jahr + (monat == 12), monat % 12 + 1, 1) - timedelta(days=1)
    return None


def anzeige_tage(gross: bool) -> int:
    """Länge des Anzeigefensters in Tagen (kein Löschen, Modulkopf)."""
    return ANZEIGE_GROSS_TAGE if gross else ANZEIGE_TAGE


def ausserhalb_fenster(datum: date, heute: date, gross: bool) -> bool:
    """Liegt der Beleg hinter dem Anzeigefenster? Alter 7 bleibt in der Liste, Alter 8
    geht ins Tagesarchiv (große Änderung: 90 und 91); gelöscht wird nie etwas."""
    return (heute - datum).days > anzeige_tage(gross)


def release_ausserhalb_fenster(tag: str, heute: date) -> bool:
    """Liegt das Release ganz hinter dem Anzeigefenster? Nur Tags im Schema."""
    ende = release_ende(tag)
    return ende is not None and ausserhalb_fenster(ende, heute, ist_gross_tag(tag))


def ist_sichtbar(tag: str, datei: str, heute: date) -> bool:
    """Steht das Bild in der Liste des Manifests (``baue_manifest``)? Maßgeblich ist das
    Datum im Dateinamen, nicht das des Releases; Dateien und Releases außerhalb des
    Schemas stehen nie darin."""
    datum = datum_der_datei(datei)
    if datum is None or not ist_beleg_tag(tag):
        return False
    return not ausserhalb_fenster(datum, heute, ist_gross_tag(tag))
