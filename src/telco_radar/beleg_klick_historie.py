"""Klick-Ergebnisse früherer Stände aus der Git-Historie (Befund 24.11.2026).

Das Ergebnis im Arbeitsbaum (``data/state/klick``) trägt nur den jüngsten
Klick-Lauf, und der Geräte-Lauf liest es zu dem Stand, den sein Checkout hatte. Am
24.11. startete der Geräte-Lauf 23 Sekunden vor dem Klick-Commit (02:36:22 gegen
02:36:45): die Bilder lagen um 02:40 im Release, das Manifest baute der Lauf aber mit
den Ergebnissen vom Vortag und führte keine Bildfolge. Der zweite Lauf
(``workflow_run``) hatte die richtigen Ergebnisse, scheiterte jedoch am Push, weil
sein Checkout den ersten Commit nicht kannte.

Darum liest das Manifest zusätzlich den jüngsten Stand je Kalendertag der letzten
``FRISCH_TAGE`` Tage aus der Historie von ``origin/main`` (``geraete.yml`` holt sie
mit ``fetch-depth: 0``). Die Zuordnung ist je Kennung eindeutig (``beleg_folgen``),
mehr Ergebnisse ergänzen sie nur. Scheitert Git, bleibt es beim Arbeitsbaum und der
Grund steht in der Rückgabe, nie still (Clean Code 5). Kein Netz außer ``git fetch``.
"""

from __future__ import annotations

import subprocess
import tempfile
import time
from collections.abc import Callable
from datetime import date, timedelta
from pathlib import Path

from .klick_vertrag import ORDNER, lies_ergebnisse

FRISCH_TAGE = 3
"""So viele Tage zurück (wie ``beleg_archiv.FRISCH_TAGE``): der Zeitraum, den das
Manifest aus den Releases neu liest."""
REF = "origin/main"
FRIST_S = 60
"""Höchstens so lange je Git-Aufruf."""
GESAMT_FRIST_S = 120.0
"""Höchstens so lange alle Git-Aufrufe zusammen (Regel 8: sie teilen sich die Restzeit
des Jobs, ``belege`` in ``klick.yml`` und ``geraete.yml`` haben Reserven). Läuft sie ab,
entfällt nur diese Ergänzung, das Manifest entsteht aus Arbeitsbaum und Releases."""
HINWEIS_FRIST = "Bildfolgen der Vortage nicht gelesen: Frist von {s} s abgelaufen"
HINWEIS_NICHT_GELESEN = "Bildfolgen der Vortage nicht gelesen: {grund}"

Lauf = Callable[..., subprocess.CompletedProcess]


def _git(
    lauf: Lauf,
    root: Path,
    *argv: str,
    ende: float | None = None,
    uhr: Callable[[], float] = time.monotonic,
) -> str:
    """Ein Git-Aufruf mit der Restzeit der Gesamtfrist (``ende`` auf ``uhr``)."""
    frist = FRIST_S if ende is None else min(FRIST_S, ende - uhr())
    if frist <= 0:
        raise FristAbgelaufen
    fertig = lauf(
        ["git", *argv],
        cwd=root,
        capture_output=True,
        text=True,
        timeout=frist,
        check=False,
    )
    if fertig.returncode != 0:
        raise OSError(f"git {argv[0]}: {(fertig.stderr or '').strip()[:200]}")
    return fertig.stdout


class FristAbgelaufen(OSError):
    """Die Gesamtfrist aller Git-Aufrufe ist verbraucht."""


def staende(
    lauf: Lauf,
    root: Path,
    heute: date,
    ref: str,
    ende: float | None = None,
    uhr: Callable[[], float] = time.monotonic,
) -> list[str]:
    """Der jüngste Commit je Kalendertag, der ``data/state/klick`` änderte, für die
    letzten ``FRISCH_TAGE`` Tage bis ``heute``, ältester zuerst (bei gleicher Kennung
    gilt beim Lesen der zuletzt genannte, also der jüngste Stand)."""
    ab = heute - timedelta(days=FRISCH_TAGE)
    zeilen = _git(
        lauf,
        root,
        "log",
        f"--since={ab.isoformat()}T00:00:00Z",
        "--format=%H %cs",
        ref,
        "--",
        ORDNER.as_posix(),
        ende=ende,
        uhr=uhr,
    ).splitlines()
    je_tag: dict[str, str] = {}
    for zeile in zeilen:
        hash_, _, tag = zeile.partition(" ")
        if hash_ and tag:
            je_tag.setdefault(tag, hash_)
    return list(reversed(je_tag.values()))


def ergebnisse_der_historie(
    root: Path,
    heute: date,
    lauf: Lauf = subprocess.run,
    ref: str = REF,
    holen: bool = True,
    frist_s: float = GESAMT_FRIST_S,
    uhr: Callable[[], float] = time.monotonic,
) -> tuple[list[dict], list[str]]:
    """``(Ergebnisse, Hinweise)`` früherer Stände; ohne Git oder Historie leer mit
    Grund. Die Hinweise gehören ins Manifest und auf die Seite, nicht nur ins Log.

    ``holen``: vorher ``git fetch origin``, damit auch Commits sichtbar sind, die nach
    dem Checkout des Laufs entstanden. Ein Fehler dort ist ein Hinweis, kein Abbruch.
    Alle Aufrufe teilen sich ``frist_s``; danach bleibt, was gelesen ist (nur ganze
    Tage), und der Hinweis nennt die Frist."""
    ende = uhr() + frist_s
    hinweise: list[str] = []
    ergebnisse: list[dict] = []

    def git(*argv: str) -> str:
        return _git(lauf, root, *argv, ende=ende, uhr=uhr)

    try:
        if holen:
            try:
                git("fetch", "--quiet", "origin")
            except FristAbgelaufen:
                raise
            except (OSError, subprocess.SubprocessError) as fehler:
                hinweise.append(
                    HINWEIS_NICHT_GELESEN.format(grund=f"fetch gescheitert ({fehler})")
                )
        for hash_ in staende(lauf, root, heute, ref, ende, uhr):
            dateien = git(
                "ls-tree", "-r", "--name-only", hash_, ORDNER.as_posix()
            ).splitlines()
            with tempfile.TemporaryDirectory() as tmp:
                for datei in dateien:
                    ziel = Path(tmp) / Path(datei).name
                    ziel.write_text(git("show", f"{hash_}:{datei}"), encoding="utf-8")
                gelesen, unlesbar = lies_ergebnisse(Path(tmp))
            ergebnisse += gelesen
            hinweise += [f"Klick-Verlauf {hash_[:9]}: {z}" for z in unlesbar]
    except FristAbgelaufen:
        hinweise.append(HINWEIS_FRIST.format(s=int(frist_s)))
    except subprocess.TimeoutExpired:
        hinweise.append(HINWEIS_FRIST.format(s=int(frist_s)))
    except (OSError, subprocess.SubprocessError) as fehler:
        hinweise.append(HINWEIS_NICHT_GELESEN.format(grund=f"nicht lesbar: {fehler}"))
    return ergebnisse, hinweise
