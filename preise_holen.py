"""Preise holen - die eine Datei fuer den Tageslauf.

Was sie tut (in dieser Reihenfolge):
  1. Preise holen - je Anbieter frisch vom Shop, mit der neuen Loesung
     (kein Klicken, kein KI-Modell):
       Vodafone, o2, Telekom (im Browser, ohne sichtbares Fenster),
       congstar, MediaMarkt/Saturn Tarifwelt.
  2. Nachrechnen - jede Zeile mit der einen Rechenregel.
  3. Abgleichen - was seit gestern fehlt, ist weg oder nur nicht gelesen.
     Nicht Gelesenes bleibt bis zu 7 Tage mit altem Datum stehen.
  4. Tabelle bauen - alle Anbieter in eine Tabelle.
  5. Tabelle unter ihrem Messtag aufbewahren (Preisverlauf der Seite).
  6. Seite bauen.

Ein Anbieter, bei dem Schritt 1 bis 3 scheitert, behaelt als Ganzes
seinen letzten Stand samt altem Datum. Die anderen erscheinen mit den
Preisen von heute.

Exit 0: alle Anbieter sind von heute.
Exit 3: mindestens einer blieb auf altem Stand oder verlor auf einen
        Schlag viele Zeilen (Zeile ::warning::).
Exit 1: nichts Brauchbares; es darf nichts veroeffentlicht werden.

Start im Repo-Wurzelverzeichnis:
    python preise_holen.py

Dauer: rund 3 Stunden (die Telekom braucht einen echten Browser und
liest jedes Geraet einzeln, mit Abstand zwischen den Abrufen).
"""

from __future__ import annotations

import csv
import os
import shutil
import subprocess
import sys
import time
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent
TEILE = ROOT / "outputs" / "poc-daten" / "teile"

TABELLE = ROOT / "outputs" / "poc-daten" / "tabelle-alle.csv"
VERLAUF = TABELLE.parent / "verlauf"
MESSTAG = datetime.now(UTC).strftime("%Y-%m-%d")

# Die Leser je Anbieter (Module aus telco_radar.preise), in der Reihenfolge
# des Laufs. Der Schluessel ist der Name seiner Dateien unter teile/.
LESER = {
    "vodafone": (["vodafone"],),
    "o2": (["o2"], ["o2_nachmessen"]),
    "telekom": (["telekom_browser", "--erneut"],
                ["telekom_browser", "--young", "--erneut"]),
    "congstar": (["congstar"], ["congstar_einmalzahlung"]),
    "tarifwelt": (["tarifwelt"],),
}
# Haengt ein Leser, muessen die anderen Anbieter noch in die 300 Minuten
# des Jobs passen; normal dauert der ganze Lauf rund 200. Gemessen Ende
# Dezember 2026: Telekom 85 und 70 Minuten, sonst keiner ueber 25.
SCHRITT_LIMIT_SEKUNDEN = 45 * 60
TELEKOM_LIMIT_SEKUNDEN = 120 * 60
MASSENWEGFALL = 3  # Exit von telco_radar.preise.abgleich
SEITE_MIT_AUSFALL = 3  # Exit von telco_radar.report.bauen

# Die o2-Nachmessung merkt sich in o2_nachmessung.jsonl, welche Adressen
# sie schon gemessen hat, und misst nur neue oder fehlgeschlagene neu.
# Das bleibt so: Der Anschlusspreis ist eine feste Eigenschaft des
# Tarifs (0 EUR oder 39,99 EUR) und aendert sich nicht taeglich. Wuerde man die
# Datei jeden Tag leeren, muesste der Lauf rund 1.500 Adressen neu
# messen (rund 90 Minuten) und kaeme nicht mehr deutlich vor 07:00 Uhr
# fertig. So gebaut am 08./09.12.2026 (Tabelle 9.174 Zeilen).

def umgebung() -> dict:
    """Umgebung fuer alle Schritte (die Leser brauchen sie)."""
    umg = dict(os.environ)
    umg["PYTHONPATH"] = str(ROOT / "src")
    umg.setdefault("MESSTAG", MESSTAG)
    return umg


class SchrittGescheitert(Exception):
    """Ein Schritt endete mit Fehler oder lief zu lange."""


def schritt(name: str, befehl: list[str], erlaubt: tuple[int, ...] = (0,)) -> int:
    """Einen Schritt laufen lassen und seinen Exit-Code melden."""
    limit = (TELEKOM_LIMIT_SEKUNDEN if "telekom_browser" in name
             else SCHRITT_LIMIT_SEKUNDEN)
    start = time.monotonic()
    print(f"\n=== {name} ===", flush=True)
    try:
        code = subprocess.run(
            [sys.executable, *befehl], cwd=ROOT, env=umgebung(), check=False,
            timeout=limit).returncode
    except subprocess.TimeoutExpired as fehler:
        raise SchrittGescheitert(
            f"{name}: nach {limit / 60:.0f} Minuten "
            "abgebrochen") from fehler
    print(f"--- {name}: fertig nach {(time.monotonic() - start) / 60:.1f} "
          f"Minuten (Exit {code}) ---", flush=True)
    if code not in erlaubt:
        raise SchrittGescheitert(f"{name}: Exit {code}")
    return code


def auf_altem_stand(anbieter: str, grund: str) -> None:
    """Die Dateien des Anbieters auf den letzten Commit zuruecksetzen."""
    subprocess.run(
        ["git", "checkout", "HEAD", "--",
         *(str(TEILE / f"{anbieter}{endung}") for endung in (".csv", ".json"))],
        cwd=ROOT, check=True)
    print(f"::warning::{anbieter} bleibt auf dem letzten Stand: {grund}",
          flush=True)


def modul(name: str, *argumente: str) -> list[str]:
    """Der Aufruf eines Schritts aus telco_radar.preise."""
    return ["-m", f"telco_radar.preise.{name}", *argumente]


def messtag_aufbewahren() -> None:
    """Die Tabelle von heute fuer die Kurven der Geraeteseite kopieren."""
    with open(TABELLE, newline="", encoding="utf-8") as f:
        tag = max(z["abgerufen_am"] for z in csv.DictReader(f))
    VERLAUF.mkdir(exist_ok=True)
    shutil.copyfile(TABELLE, VERLAUF / f"{tag}.csv")


def main() -> int:
    alt: set[str] = set()
    eingebrochen: list[str] = []
    for anbieter, leser in LESER.items():
        try:
            for befehl in leser:
                schritt(" ".join(befehl), modul(*befehl))
            # Ein Rechenfehler soll nur diesen Anbieter aufhalten.
            schritt(f"{anbieter} nachrechnen",
                    modul("neu_berechnen", anbieter))
            if schritt(f"{anbieter} abgleichen", modul("abgleich", anbieter),
                       erlaubt=(0, MASSENWEGFALL)) == MASSENWEGFALL:
                eingebrochen.append(anbieter)
        except SchrittGescheitert as fehler:
            auf_altem_stand(anbieter, str(fehler))
            alt.add(anbieter)
    if alt == set(LESER):
        print("ABBRUCH - kein Anbieter war lesbar.", flush=True)
        return 1

    try:
        # Summen, Berichte und Gesamttabelle aus den Anbieter-Dateien.
        for skript in ("neu_berechnen", "berichte_neu_zaehlen", "zusammenfuehren"):
            schritt(skript, modul(skript))
        messtag_aufbewahren()
        schritt("Seite bauen",
                ["-m", "telco_radar.report.bauen", "--root", "."],
                erlaubt=(0, SEITE_MIT_AUSFALL))
    except SchrittGescheitert as fehler:
        print(f"ABBRUCH - {fehler}. Nichts wird freigegeben.", flush=True)
        return 1
    for anbieter in eingebrochen:
        print(f"::warning::{anbieter}: So viele Angebote fehlen auf einmal, "
              "dass die alten stehen bleiben.", flush=True)
    print(f"\nFERTIG - {len(LESER) - len(alt)} von {len(LESER)} Anbietern "
          "von heute.", flush=True)
    return 3 if alt or eingebrochen else 0


if __name__ == "__main__":
    raise SystemExit(main())
