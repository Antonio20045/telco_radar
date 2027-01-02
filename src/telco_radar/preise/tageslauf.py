"""Der tägliche Preislauf: alle Anbieter lesen, rechnen, abgleichen, Seite bauen.

1. Je Anbieter: lesen, nachrechnen (`neu_berechnen`) und mit gestern abgleichen
   (`abgleich`). Scheitert davon etwas, behält nur dieser Anbieter seinen letzten
   Stand samt altem Datum.
2. Für alle: rechnen, eine Tabelle daraus machen (`zusammenfuehren`), sie unter
   ihrem Messtag aufbewahren (Preisverlauf) und die Seite bauen.

Exit 0: alle Anbieter sind von heute.
Exit 3: mindestens einer blieb auf altem Stand oder verlor auf einen Schlag viele
        Zeilen (Zeile ::warning::).
Exit 1: nichts Brauchbares; es darf nichts veröffentlicht werden.

Start im Wurzelverzeichnis: PYTHONPATH=src python -m telco_radar.preise.tageslauf
Dauer: rund drei Stunden, weil die Telekom jedes Gerät einzeln im Browser braucht.
"""

from __future__ import annotations

import csv
import os
import shutil
import subprocess
import sys
import time

from .abgleich import EXIT_MASSENWEGFALL
from .lesen import HEUTE, ROOT, TEILE
from .zusammenfuehren import TABELLE

VERLAUF = TABELLE.parent / "verlauf"

LESER = {
    "vodafone": (["vodafone"],),
    "o2": (["o2"], ["o2_nachmessen"]),
    "telekom": (
        ["telekom_browser", "--erneut"],
        ["telekom_browser", "--young", "--erneut"],
    ),
    "congstar": (["congstar"], ["congstar_einmalzahlung"]),
    "tarifwelt": (["tarifwelt"],),
}
"""Die Module je Anbieter in der Reihenfolge des Laufs. Der Schlüssel ist der Name
seiner Dateien unter `teile/`."""

# Hängt ein Leser, müssen die anderen Anbieter noch in die 300 Minuten
# des Jobs passen; normal dauert der ganze Lauf rund 200. Gemessen Ende
# Dezember 2026: Telekom 85 und 70 Minuten, sonst keiner über 25.
SCHRITT_LIMIT_SEKUNDEN = 45 * 60
TELEKOM_LIMIT_SEKUNDEN = 120 * 60
SEITE_MIT_AUSFALL = 3  # Exit von telco_radar.report.bauen


class SchrittGescheitert(Exception):
    """Ein Schritt endete mit Fehler oder lief zu lange."""


def schritt(name: str, modul: list[str], erlaubt: tuple[int, ...] = (0,)) -> int:
    """Lässt ein Modul als eigenen Prozess laufen und meldet seinen Exit-Code."""
    limit = (
        TELEKOM_LIMIT_SEKUNDEN if "telekom_browser" in name else SCHRITT_LIMIT_SEKUNDEN
    )
    start = time.monotonic()
    print(f"\n=== {name} ===", flush=True)
    umgebung = {**os.environ, "PYTHONPATH": str(ROOT / "src"), "MESSTAG": HEUTE}
    try:
        code = subprocess.run(
            [sys.executable, "-m", *modul],
            cwd=ROOT,
            env=umgebung,
            check=False,
            timeout=limit,
        ).returncode
    except subprocess.TimeoutExpired as fehler:
        raise SchrittGescheitert(
            f"{name}: nach {limit / 60:.0f} Minuten abgebrochen"
        ) from fehler
    minuten = (time.monotonic() - start) / 60
    print(
        f"--- {name}: fertig nach {minuten:.1f} Minuten (Exit {code}) ---", flush=True
    )
    if code not in erlaubt:
        raise SchrittGescheitert(f"{name}: Exit {code}")
    return code


def preisschritt(name: str, *argumente: str, erlaubt: tuple[int, ...] = (0,)) -> int:
    """Ein Modul aus diesem Paket."""
    titel = " ".join((name, *argumente))
    return schritt(titel, [f"telco_radar.preise.{name}", *argumente], erlaubt)


def lies_anbieter(anbieter: str) -> bool:
    """Bringt einen Anbieter auf den Stand von heute; wahr bei einem Massenwegfall."""
    for leser in LESER[anbieter]:
        preisschritt(*leser)
    # Ein Rechenfehler soll nur diesen Anbieter aufhalten.
    preisschritt("neu_berechnen", anbieter)
    code = preisschritt("abgleich", anbieter, erlaubt=(0, EXIT_MASSENWEGFALL))
    return code == EXIT_MASSENWEGFALL


def auf_altem_stand(anbieter: str, grund: str) -> None:
    """Setzt die Dateien des Anbieters auf den letzten Commit zurück."""
    dateien = [str(TEILE / f"{anbieter}{endung}") for endung in (".csv", ".json")]
    subprocess.run(["git", "checkout", "HEAD", "--", *dateien], cwd=ROOT, check=True)
    print(f"::warning::{anbieter} bleibt auf dem letzten Stand: {grund}", flush=True)


def messtag_aufbewahren() -> None:
    """Kopiert die Tabelle von heute für die Kurven der Geräteseite."""
    with TABELLE.open(newline="", encoding="utf-8") as f:
        tag = max(z["abgerufen_am"] for z in csv.DictReader(f))
    VERLAUF.mkdir(exist_ok=True)
    shutil.copyfile(TABELLE, VERLAUF / f"{tag}.csv")


def main() -> int:
    """Der ganze Lauf; die Exit-Codes stehen im Kopf der Datei."""
    alt: set[str] = set()
    eingebrochen: list[str] = []
    for anbieter in LESER:
        try:
            if lies_anbieter(anbieter):
                eingebrochen.append(anbieter)
        except SchrittGescheitert as fehler:
            auf_altem_stand(anbieter, str(fehler))
            alt.add(anbieter)
    if alt == set(LESER):
        print("ABBRUCH - kein Anbieter war lesbar.", flush=True)
        return 1

    try:
        # Auch die Zeilen von früheren Tagen bekommen die heutige Rechenregel.
        preisschritt("neu_berechnen")
        preisschritt("zusammenfuehren")
        messtag_aufbewahren()
        schritt(
            "Seite bauen",
            ["telco_radar.report.bauen", "--root", "."],
            erlaubt=(0, SEITE_MIT_AUSFALL),
        )
    except SchrittGescheitert as fehler:
        print(f"ABBRUCH - {fehler}. Nichts wird freigegeben.", flush=True)
        return 1
    for anbieter in eingebrochen:
        print(
            f"::warning::{anbieter}: So viele Angebote fehlen auf einmal, "
            "dass die alten stehen bleiben.",
            flush=True,
        )
    print(
        f"\nFERTIG - {len(LESER) - len(alt)} von {len(LESER)} Anbietern von heute.",
        flush=True,
    )
    return 3 if alt or eingebrochen else 0


if __name__ == "__main__":
    raise SystemExit(main())
