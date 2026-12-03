"""Release-Anhänge lesen, Tagesarchiv schreiben, Manifest für die Seite schreiben
(``geraete.yml``).

AUFRUF
------
    PYTHONPATH=src python scripts/belege_manifest.py [--root .] [--heute JJJJ-MM-TT]
        [--nur-lesen] [--melde-ausfall GRUND]

Die Anhänge der Releases ``belege-JJJJ-MM-TT`` und ``belege-gross-JJJJ-MM`` sind die
einzige Quelle der Wahrheit (``beleg_ablage``). Gelesen wird nicht die Liste aller
Releases mit allen Anhängen (22.11.2026: rund 15.000 Anhänge, 28 MB, „stream error“)
und nicht die Liste ihrer Namen (ohne Löschen wüchse sie ohne Grenze), sondern ein
Aufruf je Release nach berechnetem Namen (``beleg_archiv.lies_releases``). **Gelöscht
wird nichts** (``beleg_regeln``, 23.11.2026: Archiv statt Löschfrist). Damit das Lesen
nicht mit dem Archiv wächst, liest ein Lauf nur die Tages-Releases der letzten
``FRISCH_TAGE`` Tage, die Monats-Releases im Fenster der großen Änderungen und
höchstens ``NACHHOL_JE_LAUF`` ältere Tage, deren Archivdatei fehlt (``beleg_archiv``);
jeder Tag, der älter als ``FRISCH_TAGE`` ist, bekommt einmal seine Datei
``data/state/geraete_lauf/belege/JJJJ-MM-TT.json``, die nie überschrieben wird.
``data/state/belege_manifest.json`` (``beleg_manifest``) listet das Anzeigefenster
(``ANZEIGE_TAGE``, große Änderungen 90 Tage), zusammengesetzt aus dem frisch Gelesenen
und den Archivdateien. Von Hand hochgeladene Bilder mit richtigem Namen stehen nach
dem nächsten Lauf auf der Seite. Jede Position (Kennung im Namen) eines Paares und
Tages ist ein eigener Eintrag, weil jede Preiszeile ihr eigenes Bild hat; ein zweiter
Klick-Lauf am selben Tag legt neue Positionen daneben (andere Kennung, anderer
Dateiname), die früheren bleiben liegen und hängen am Verlauf der Messung, die sie
belegen. ``--nur-lesen`` schreibt kein Archiv.
``--melde-ausfall GRUND`` rührt kein GitHub an und vermerkt nur im bestehenden
Manifest, dass es nicht erneuert wurde (Handarbeit und Notweg); die Seite nennt den
Grund als Ausfall.

Die Ansichten der Positionen (Streifen im Ansichtsbogen) ordnet das Klick-Ergebnis zu;
weil es nur den jüngsten Lauf trägt, sichert ``beleg_zuordnung`` die Zuordnung je Tag
nach ``data/state/geraete_lauf/belege/ansichten/`` (``geraete.yml`` committet den
Ordner).

Bilder der Gegenprobe (``gegenprobe-*``, ``gegenprobe_ablage``): auch sie werden nicht
mehr gelöscht und nicht mehr gelesen; ihre Adressen stehen in den Tagesdateien der
Gegenprobe. Der Abschnitt ``gegenprobe`` des Manifests bleibt als eingefrorener Stand
der früheren Löschfrist unverändert stehen (``uebernimm_gegenprobe``).

Frist und Exit-Code: Der Schritt in ``geraete.yml`` hat 5 min und darf den Commit
des Messtags nie sperren, und die Workflow-Datei bleibt, wie sie ist. Deshalb hält
das Skript selbst ``GESAMT_FRIST_S`` ein: Das Timeout jedes ``gh``-Aufrufs ist die
Restzeit (``beleg_ablage.runner_mit_frist``), ein Alarm (``wachhund``) beendet auch
alles andere. Jeder Fehler, auch ein Zeitüberschreiten, steht auf stderr und als
``ausfall`` im Manifest (die Seite nennt ihn; die letzten Bilder bleiben stehen,
CLAUDE.md Clean Code 5), und der Exit-Code ist 0. Nur ein falscher Aufruf (argparse)
endet mit 2. Das Token liegt nur in ``GH_TOKEN``. Der Workflow committet die
Manifestdatei und (als Teil von ``data/state/geraete_lauf``) das Archiv, nicht
dieses Skript.
"""

from __future__ import annotations

import argparse
import json
import re
import signal
import subprocess
import sys
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from datetime import UTC, date, datetime
from pathlib import Path

from telco_radar.beleg_ablage import (
    Gh,
    GhFehler,
    Releases,
    runner_mit_frist,
)
from telco_radar.beleg_archiv import (
    ARCHIV_ORDNER,
    LESEN_SCHAETZUNG,
    archiviere,
    fenster_liste,
    lies_releases,
    vorhandene_tage,
)
from telco_radar.beleg_folgen import lies_folgen
from telco_radar.beleg_klick_historie import ergebnisse_der_historie
from telco_radar.beleg_limit import lesen_erlaubt
from telco_radar.beleg_manifest import (
    MANIFEST_DATEI,
    baue_manifest,
    markiere_ausfall,
    schreibe,
)
from telco_radar.beleg_zuordnung import ORDNER as ZUORDNUNG_ORDNER
from telco_radar.beleg_zuordnung import (
    ergaenze,
    lies_tage,
    schreibe_tage,
    zuordnung_je_tag,
)
from telco_radar.gegenprobe_ablage import SCHLUESSEL as GEGENPROBE
from telco_radar.klick_vertrag import ORDNER as KLICK_ORDNER
from telco_radar.klick_vertrag import lies_ergebnisse

SCHRITT_FRIST_S = 300
"""``timeout-minutes`` des Schritts „Belege-Manifest“ in ``geraete.yml`` (5 min)."""
GESAMT_FRIST_S = 200
"""Harte Frist des ganzen Skripts, deutlich unter ``SCHRITT_FRIST_S`` (ein Wächter
prüft es): dann ist der Schritt fertig, bevor GitHub ihn abbricht und der Commit des
Messtags verlorengeht."""
SCHREIB_RESERVE_S = 20
"""Davon gehen die ``gh``-Aufrufe nicht auf: Platz für Manifest und Ausfallvermerk."""
OK = 0
FEHLER_FRIST_ODER_LAUF = (
    GhFehler,
    OSError,
    ValueError,
    KeyError,
    TypeError,
    subprocess.SubprocessError,
)
"""Alles, was ein Lauf über ``gh`` und Dateien erwartbar wirft: wird Ausfall im
Manifest, nie ein Abbruch des Schritts. Programmierfehler gehören nicht dazu."""


VERSUCHE_GH = 3
"""Höchstens so viele Versuche je einzelnem ``gh``-Aufruf dieses Skripts."""
PAUSEN_GH_S = (2.0, 5.0)
"""Pause vor dem 2. und 3. Versuch (Lauf 43581672834: ein einzelner 502 bei
``gh release delete`` machte den Schritt und danach „Render site“ rot)."""
_WIEDERHOLBAR_MUSTER = re.compile(
    r"HTTP 5\d\d|connection reset|connection refused|timed? ?out", re.IGNORECASE
)
"""5xx und Netzfehler lohnen eine Wiederholung; 403/404 sind Logikfehler und laufen
unverändert durch."""


class Gesamtfrist(Exception):
    """``GESAMT_FRIST_S`` ist abgelaufen, bevor das Skript fertig war."""


@contextmanager
def wachhund(sekunden: float) -> Iterator[None]:
    """Wirft nach ``sekunden`` ``Gesamtfrist`` im Hauptfaden (wo ``gh`` auch hängt).

    Ohne ``SIGALRM`` (Windows) bleibt nur das Timeout der einzelnen Aufrufe."""
    if not hasattr(signal, "SIGALRM"):
        yield
        return

    def alarm(signum: int, frame: object) -> None:
        raise Gesamtfrist(f"Gesamtfrist von {sekunden:.0f} s überschritten")

    alt = signal.signal(signal.SIGALRM, alarm)
    signal.setitimer(signal.ITIMER_REAL, sekunden)
    try:
        yield
    finally:
        signal.setitimer(signal.ITIMER_REAL, 0)
        signal.signal(signal.SIGALRM, alt)


def lauf_mit_wiederholung(
    lauf: Callable[..., subprocess.CompletedProcess[str]],
    schlaf: Callable[[float], None] | None = None,
) -> Callable[..., subprocess.CompletedProcess[str]]:
    """Wiederholt einen einzelnen ``gh``-Aufruf (``VERSUCHE_GH``, ``PAUSEN_GH_S``),
    nur bei einem vorübergehenden Fehler (5xx/Netzfehler); 403/404 und andere
    Logikfehler gehen beim ersten Versuch durch. ``main`` legt die Wiederholung UM
    ``runner_mit_frist``: jeder Versuch rechnet sein Timeout aus der Restzeit neu
    (vorher galt für alle drei Versuche das Timeout des ersten, Lauf 44858465074)."""
    schlaf = schlaf or time.sleep

    def aufruf(argv: list[str], **kwargs: object) -> subprocess.CompletedProcess[str]:
        fertig = lauf(argv, **kwargs)
        for pause in PAUSEN_GH_S:
            if fertig.returncode == 0 or not _WIEDERHOLBAR_MUSTER.search(
                fertig.stderr or ""
            ):
                break
            schlaf(pause)
            fertig = lauf(argv, **kwargs)
        return fertig

    return aufruf


def uebernimm_gegenprobe(pfad: Path, manifest: dict) -> str | None:
    """Behält den Abschnitt ``gegenprobe`` des bisherigen Manifests (eingefrorener
    Stand der früheren Löschfrist). Fehlt die Datei oder der Abschnitt, bleibt er weg
    (dann gilt jedes Bild als vorhanden, ``gegenprobe_ablage.liste``); eine unlesbare
    Datei nennt der Rückgabewert als Grund (Protokoll und Ausfall), nie still."""
    if not pfad.is_file():
        return None
    try:
        alt = json.loads(pfad.read_text(encoding="utf-8")).get(GEGENPROBE)
    except (OSError, ValueError, AttributeError) as fehler:
        return f"Manifest unlesbar, Abschnitt gegenprobe nicht übernommen: {fehler}"
    if alt is not None:
        manifest[GEGENPROBE] = alt
    return None


def erneuere(
    root: Path,
    heute: date,
    nur_lesen: bool,
    gh: Releases,
) -> str | None:
    """Liest, archiviert, schreibt das Manifest; gibt den Ausfallgrund zurück oder
    ``None``.

    Gelöscht wird nichts (Modulkopf)."""
    archiv = root / ARCHIV_ORDNER
    try:
        if (erlaubt := lesen_erlaubt(gh, LESEN_SCHAETZUNG)) < LESEN_SCHAETZUNG:
            return (
                f"Releases nicht lesbar: Ratenlimit des Tokens (Reserve gewahrt), "
                f"mindestens {LESEN_SCHAETZUNG} Aufrufe nötig, {erlaubt} frei"
            )
        gelesen, nachgeholt, ungelesen = lies_releases(
            gh, heute, vorhandene_tage(archiv)
        )
    except GhFehler as fehler:
        return f"Releases nicht lesbar: {fehler}"
    ergebnisse, unlesbar = lies_ergebnisse(root / KLICK_ORDNER)
    for zeile in unlesbar:
        print(
            f"Belege: Klick-Ergebnis für die Beschriftung unlesbar: {zeile}",
            file=sys.stderr,
        )
    fruehere, hinweise = ergebnisse_der_historie(root, heute)
    for zeile in hinweise:
        print(f"Belege: {zeile}", file=sys.stderr)
    neue_folgen = lies_folgen([*fruehere, *ergebnisse])
    zuordnung = root / ZUORDNUNG_ORDNER
    if not nur_lesen:
        schreibe_tage(zuordnung, zuordnung_je_tag([*fruehere, *ergebnisse]))
    gesichert, kaputt = lies_tage(zuordnung)
    for zeile in kaputt:
        print(f"Belege: Zuordnung der Ansichten unlesbar: {zeile}", file=sys.stderr)
    folgen = ergaenze(neue_folgen, gesichert)
    voll = baue_manifest(gelesen, heute, folgen, fenster=False)
    neue_tage: list[str] = []
    if not nur_lesen:
        neue_tage = archiviere(voll["belege"], nachgeholt, archiv)
    manifest = {**voll, "belege": fenster_liste(voll["belege"], archiv, heute)}
    if hinweise:
        manifest["hinweise"] = hinweise
    manifest["belege"].sort(
        key=lambda b: (b["geraet_id"], b["anbieter_id"], b.get("kennung", ""))
    )
    manifest["belege"].sort(key=lambda b: b["datum"], reverse=True)
    grund = uebernimm_gegenprobe(root / MANIFEST_DATEI, manifest)
    schreibe(root / MANIFEST_DATEI, manifest)
    gross = sum(1 for b in manifest["belege"] if b["gross"])
    print(
        f"Belege: {len(manifest['belege'])} Bilder im Manifest, davon {gross} große "
        f"Änderungen, {sum(1 for b in manifest['belege'] if b.get('bildfolge'))} mit "
        f"Bildfolge, {manifest['fremd']} fremde Dateien; {len(gelesen)} Releases "
        f"gelesen, {ungelesen} alte ohne Archivdatei ungelesen (nächster Lauf), "
        f"{len(neue_tage)} Tage neu im Archiv ({', '.join(neue_tage) or 'keiner'}); "
        "kein Beleg gelöscht"
    )
    return grund


def vermerke_ausfall(root: Path, grund: str, heute: date) -> None:
    """Grund auf stderr und im Manifest; scheitert auch das, steht es im Log."""
    print(f"::error::Belege-Manifest nicht erneuert: {grund}", file=sys.stderr)
    try:
        markiere_ausfall(root / MANIFEST_DATEI, grund, heute)
    except OSError as fehler:
        print(f"Belege: Ausfallvermerk nicht geschrieben: {fehler}", file=sys.stderr)


def main(
    argumente: list[str] | None = None,
    gh: Releases | None = None,
    lauf: Callable[..., subprocess.CompletedProcess[str]] = subprocess.run,
) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--root", default=".", type=Path)
    parser.add_argument("--heute", type=date.fromisoformat)
    parser.add_argument("--nur-lesen", action="store_true")
    parser.add_argument("--melde-ausfall", metavar="GRUND")
    args = parser.parse_args(argumente)
    heute = args.heute or datetime.now(UTC).date()
    if args.melde_ausfall:
        vermerke_ausfall(args.root, args.melde_ausfall, heute)
        return OK
    ende = time.monotonic() + GESAMT_FRIST_S - SCHREIB_RESERVE_S
    if gh is None:
        gh = Gh(lauf_mit_wiederholung(runner_mit_frist(ende, lauf=lauf)))
    try:
        with wachhund(GESAMT_FRIST_S):
            grund = erneuere(args.root, heute, args.nur_lesen, gh)
    except (Gesamtfrist, *FEHLER_FRIST_ODER_LAUF) as fehler:
        grund = f"{type(fehler).__name__}: {fehler}"
    if grund:
        vermerke_ausfall(args.root, grund, heute)
    return OK


if __name__ == "__main__":
    sys.exit(main())
