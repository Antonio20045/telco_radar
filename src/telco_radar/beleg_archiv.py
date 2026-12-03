"""Tagesarchiv der Belegbilder: je Tag eine Datei, nie überschrieben, nie gelöscht.

Die Bilder liegen als Anhänge der Releases ``belege-JJJJ-MM-TT`` und bleiben dort für
immer (``beleg_regeln``: Archiv statt Löschfrist, 23.11.2026). Damit das Lesen nicht mit
dem Archiv wächst (ein Aufruf je Release, rund 1000 je Stunde für den ganzen Token),
schreibt ``scripts/belege_manifest.py`` die Liste eines Tages nach ``FRISCH_TAGE``
Tagen einmal nach ``data/state/geraete_lauf/belege/JJJJ-MM-TT.json``; danach liest
niemand dieses Release mehr.

Warum dieser Ort (23.11.2026): der Schritt „Commit state“ in ``geraete.yml`` nimmt
``data/state/geraete_lauf`` als ganzes Verzeichnis mit; ein Unterordner kommt ohne
Änderung der Workflow-Datei ins Repo (nur Antonio ändert Workflows). Die Leser des
Ordners stört er nicht: ``geraete_lauf.juengster_tag`` globbt nicht rekursiv
(``*.json``), sonst liest und zählt niemand Dateien dieses Ordners.

Die Datei hat dasselbe Format wie die Einträge des Manifests
(``beleg_manifest.baue_manifest``): Gerät, Anbieter, Tag, Kennung, Adresse, Ausschnitt.

Eine vorhandene Tagesdatei wird nie ersetzt (``schreibe_tag``); fehlt sie, liest der
nächste Lauf das Release wieder und legt sie an. Ein Tag, den ein Lauf nach
``FRISCH_TAGE`` noch mit neuen Bildern ergänzt (Nachholen), fehlt dann in der Datei;
``NACHHOL_JE_LAUF`` begrenzt, wie viele alte Releases ein Lauf lesen darf, um Lücken
zu füllen (Bestand vor der ersten Archivdatei).

Die Seite liest das Archiv nur über ``lade_bedarf``: sie nennt die Belege, die der
Verlauf braucht (Tag, Gerät, Anbieter, Kennung), und bekommt genau diese Einträge, nie
das ganze Archiv im Speicher. Kein Netz; eine unlesbare Tagesdatei ist ein benannter
Fehler (``ArchivFehler``), nie ein leerer Tag (Clean Code 5).
"""

from __future__ import annotations

import json
import logging
from collections.abc import Iterable, Mapping
from datetime import date, timedelta
from pathlib import Path

from .beleg_ablage import Releases, lies_teile
from .beleg_regeln import (
    ANZEIGE_TAGE,
    KENNUNG_BOGEN,
    ausserhalb_fenster,
    gross_tag,
    tages_tag,
)

log = logging.getLogger(__name__)

ARCHIV_NAME = "geraete_lauf/belege"
ARCHIV_ORDNER = Path("data") / "state" / ARCHIV_NAME
FRISCH_TAGE = 3
"""So alt (Tage) darf ein Tag sein, damit der Lauf sein Release noch liest: spätere
Uploads (Nachholen, zweiter Lauf) landen noch im Manifest, bevor die Datei entsteht."""
FRUEHESTER_TAG = date(2026, 11, 1)
"""Davor gab es kein Archiv der Belege; frühere Tage liest niemand nach."""
NACHHOL_JE_LAUF = 12
"""Höchstens so viele Tages-Releases jenseits von ``FRISCH_TAGE``, die noch keine
Archivdatei haben, liest ein Lauf (Bestand der Tage vor der ersten Archivdatei)."""
LESEN_SCHAETZUNG = FRISCH_TAGE + 1 + NACHHOL_JE_LAUF + 5
"""Aufrufe, die ein Lauf höchstens braucht (Tage, Nachholen, Monats-Releases; ein Teil
``…-2`` kostet einen weiteren): vorher prüft ``beleg_limit.lesen_erlaubt`` das Limit."""
FORMAT = 1
Bedarf = tuple[str, str, str, str]
"""``(datum, geraet_id, anbieter_id, kennung)``; die Kennung zählt mit ihren ersten
``KENNUNG_BOGEN`` Zeichen (ein Bogen nennt nur so viele)."""


class ArchivFehler(ValueError):
    """Eine Tagesdatei des Archivs ist unlesbar oder hat ein fremdes Format."""


def tagesdatei(ordner: Path, datum: str) -> Path:
    """Die Archivdatei des Tags ``datum`` (``JJJJ-MM-TT``)."""
    return Path(ordner) / f"{datum}.json"


def kurz(kennung: str) -> str:
    """Die Vergleichsform einer Kennung (Bogen: 12 Zeichen, Folgebild: 16)."""
    return (kennung or "")[:KENNUNG_BOGEN]


def eintrags_schluessel(eintrag: Mapping) -> tuple[str, str, str, str]:
    """Der Schlüssel eines Eintrags: Tag, Gerät, Anbieter, Kennung (kurz)."""
    return (
        str(eintrag["datum"]),
        str(eintrag["geraet_id"]),
        str(eintrag["anbieter_id"]),
        kurz(str(eintrag.get("kennung") or "")),
    )


def lies_tag(ordner: Path, datum: str) -> list[dict]:
    """Die Einträge der Tagesdatei; fehlt sie, ``[]``; unlesbar: ``ArchivFehler``."""
    pfad = tagesdatei(ordner, datum)
    if not pfad.is_file():
        return []
    try:
        daten = json.loads(pfad.read_text(encoding="utf-8"))
        if daten["format"] != FORMAT or daten["datum"] != datum:
            raise ArchivFehler(f"{pfad.name}: Format oder Datum fremd")
        eintraege = daten["belege"]
        if not isinstance(eintraege, list):
            raise ArchivFehler(f"{pfad.name}: belege ist keine Liste")
    except (OSError, ValueError, KeyError, TypeError) as fehler:
        if isinstance(fehler, ArchivFehler):
            raise
        raise ArchivFehler(f"{pfad.name}: {fehler}") from fehler
    return eintraege


def vorhandene_tage(ordner: Path) -> set[str]:
    """Die Tage, für die es eine Archivdatei gibt."""
    ordner = Path(ordner)
    return {p.stem for p in ordner.glob("*.json")} if ordner.is_dir() else set()


def schreibe_tag(
    ordner: Path, datum: str, eintraege: list[dict], auch_leer: bool = False
) -> bool:
    """Legt die Tagesdatei an; wahr, wenn geschrieben. Eine vorhandene Datei bleibt, wie
    sie ist: der Archivtag wird nie überschrieben. Eine leere Liste schreibt nur mit
    ``auch_leer`` (der Tag ist gelesen, es liegt nichts da: kein erneutes Lesen)."""
    pfad = tagesdatei(ordner, datum)
    if pfad.exists() or (not eintraege and not auch_leer):
        return False
    pfad.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(
        {"format": FORMAT, "datum": datum, "belege": eintraege},
        ensure_ascii=False,
        separators=(",", ":"),
        sort_keys=True,
    )
    pfad.write_text(text + "\n", encoding="utf-8")
    return True


def archiviere(
    eintraege: Iterable[Mapping], tage: Iterable[str], ordner: Path
) -> list[str]:
    """Schreibt die fehlenden Tagesdateien für ``tage`` (nur Tage, deren Releases dieser
    Lauf ganz gelesen hat, ``lies_releases``); gibt die neuen Tage zurück."""
    je_tag: dict[str, list[dict]] = {}
    for eintrag in eintraege:
        je_tag.setdefault(str(eintrag["datum"]), []).append(dict(eintrag))
    return [
        tag
        for tag in sorted(set(tage))
        if schreibe_tag(ordner, tag, je_tag.get(tag, []), auch_leer=True)
    ]


def lade_bedarf(
    ordner: Path, manifest_eintraege: Iterable[Mapping], bedarf: set[Bedarf]
) -> tuple[dict[Bedarf, dict], list[str]]:
    """Die Einträge zu ``bedarf``: erst das Tagesarchiv, dann die Liste des Manifests.

    Gibt ``(Einträge, Fehler)`` zurück; ein Tag mit unlesbarer Datei steht in den
    Fehlern (benannt) und liefert nichts. Je Tag wird die Datei einmal gelesen und nur
    behalten, was gebraucht wird. Ist ein Beleg in beiden, gilt der des Archivs (er ist
    die abgeschlossene Fassung des Tags)."""
    gefunden: dict[Bedarf, dict] = {}
    fehler: list[str] = []
    je_tag: dict[str, set[Bedarf]] = {}
    for eins in bedarf:
        je_tag.setdefault(eins[0], set()).add(eins)
    for datum, gesucht in sorted(je_tag.items()):
        try:
            tagesliste = lies_tag(ordner, datum)
        except ArchivFehler as grund:
            fehler.append(str(grund))
            continue
        for eintrag in tagesliste:
            schluessel = eintrags_schluessel(eintrag)
            if schluessel in gesucht:
                gefunden.setdefault(schluessel, dict(eintrag))
    for roh in manifest_eintraege:
        schluessel = eintrags_schluessel(roh)
        if schluessel in bedarf:
            gefunden.setdefault(schluessel, dict(roh))
    return gefunden, fehler


def lies_releases(
    gh: Releases, heute: date, archiviert: set[str]
) -> tuple[dict[str, list[str]], list[str], int]:
    """Liest die Releases dieses Laufs nach berechneten Namen, nie die Liste aller (sie
    wüchse ohne Löschen ohne Grenze): ``(Anhänge, nachgeholte Tage, ungelesen)``.

    Immer: die Tages-Releases der letzten ``FRISCH_TAGE`` Tage und die Monats-Releases
    im Fenster der großen Änderungen. Dazu, jüngste zuerst, höchstens
    ``NACHHOL_JE_LAUF`` ältere Tage ohne Archivdatei bis ``FRUEHESTER_TAG``. Jeder Tag
    wird mit allen Teilen gelesen (``beleg_ablage.lies_teile``: ``…-2`` ab dem
    900. Anhang); ``GhFehler`` bei einem Lesefehler, dann steht nichts halb da."""
    frisch_ab = heute - timedelta(days=FRISCH_TAGE)
    offen = [
        tag
        for n in range((frisch_ab - FRUEHESTER_TAG).days)
        if (tag := frisch_ab - timedelta(days=n + 1)).isoformat() not in archiviert
    ]
    nachholen = offen[:NACHHOL_JE_LAUF]
    gelesen: dict[str, list[str]] = {}
    for tag in [heute - timedelta(days=n) for n in range(FRISCH_TAGE + 1)] + nachholen:
        gelesen.update(lies_teile(gh, tages_tag, tag))
    monat = date(heute.year, heute.month, 1)
    while True:
        ende = date(monat.year + (monat.month == 12), monat.month % 12 + 1, 1)
        if ausserhalb_fenster(ende - timedelta(days=1), heute, True):
            break
        gelesen.update(lies_teile(gh, gross_tag, monat))
        monat = (monat - timedelta(days=1)).replace(day=1)
    return gelesen, [t.isoformat() for t in nachholen], len(offen) - len(nachholen)


def im_fenster(eintrag: dict, heute: date) -> bool:
    """Steht der Eintrag im Anzeigefenster des Manifests?"""
    return not ausserhalb_fenster(
        date.fromisoformat(eintrag["datum"]), heute, bool(eintrag.get("gross"))
    )


def fenster_liste(voll: list[dict], archiv: Path, heute: date) -> list[dict]:
    """Die Einträge des Manifests: das frisch Gelesene und, was das Fenster der letzten
    ``ANZEIGE_TAGE`` Tage aus der Archivdatei dazugibt; ein Beleg steht einmal, der
    frisch gelesene gilt. ``ArchivFehler`` bei einer unlesbaren Tagesdatei."""
    eintraege = {eintrags_schluessel(e): e for e in voll}
    for tag in sorted(vorhandene_tage(archiv)):
        if (heute - date.fromisoformat(tag)).days > ANZEIGE_TAGE:
            continue
        for eintrag in lies_tag(archiv, tag):
            eintraege.setdefault(eintrags_schluessel(eintrag), eintrag)
    return [e for e in eintraege.values() if im_fenster(e, heute)]
