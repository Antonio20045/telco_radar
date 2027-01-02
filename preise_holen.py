"""Preise holen - die eine Datei fuer den Tageslauf.

Was sie tut (in dieser Reihenfolge):
  1. Preise holen - je Anbieter frisch vom Shop, mit der neuen Loesung
     (kein Klicken, kein KI-Modell):
       Vodafone, o2, Telekom (im Browser, ohne sichtbares Fenster),
       congstar, MediaMarkt/Saturn Tarifwelt.
  2. Summen neu rechnen - jede Zeile mit der einen Rechenregel.
  3. Tabelle bauen - alle Anbieter in eine Tabelle.
  4. Tor pruefen - sind die Zeilen jedes Anbieters vollstaendig und
     richtig? Einzelne Zeilen, die der Shop heute nicht belegt hat,
     bleiben mit ihrem alten Datum stehen.
  5. Tabelle unter ihrem Messtag aufbewahren (Preisverlauf der Seite).
  6. Seite bauen.

Ein Anbieter, dessen Leser scheitert oder den das Tor zurueckhaelt,
behaelt als Ganzes seinen letzten Stand samt altem Datum. Die anderen
erscheinen mit den Preisen von heute.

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
import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent
TEILE = ROOT / "outputs" / "poc-daten" / "teile"
sys.path.insert(0, str(ROOT / "src"))

from telco_radar.preise.zeilen import (  # noqa: E402
    anbieter_schluessel,
    zeilen_schluessel,
)

TABELLE = ROOT / "outputs" / "poc-daten" / "tabelle-alle.csv"
VERLAUF = TABELLE.parent / "verlauf"
TOR_ERGEBNIS = ROOT / "outputs" / "poc-daten" / "tor-ergebnis.json"

# Die Leser je Anbieter (Module aus telco_radar.preise), in der Reihenfolge
# des Laufs. Der Schluessel ist der Name seiner Dateien unter teile/ und sein
# Name im Tor-Ergebnis.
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
SEITE_MIT_AUSFALL = 3  # Exit von telco_radar.report.bauen

# Die o2-Nachmessung merkt sich in o2_nachmessung.jsonl, welche Adressen
# sie schon gemessen hat, und misst nur neue oder fehlgeschlagene neu.
# Das bleibt so: Der Anschlusspreis ist eine feste Eigenschaft des
# Tarifs (0 EUR oder 39,99 EUR) und aendert sich nicht taeglich - die
# Summen prueft das Tor ohnehin an frischen Stichproben. Wuerde man die
# Datei jeden Tag leeren, muesste der Lauf rund 1.500 Adressen neu
# messen (rund 90 Minuten) und kaeme nicht mehr deutlich vor 07:00 Uhr
# fertig. So gebaut am 08./09.12.2026 (Tabelle 9.174 Zeilen).

# Der Ausgangs-Proxy dieser VM legt sein eigenes Zertifikat dazwischen.
# Nur hier vorhanden - auf GitHub gibt es die Datei nicht, dann laeuft
# der Lauf mit dem normalen Zertifikats-Buendel.
VM_ZERTIFIKAT = Path("/run/hatch/egress-tls/ca-bundle.pem")


def umgebung() -> dict:
    """Umgebung fuer alle Schritte (die Leser brauchen sie)."""
    umg = dict(os.environ)
    # httpx stolpert in dieser VM ueber NO_PROXY mit "[::1]" - nur
    # localhost ist hier richtig. Auf GitHub ist das harmlos.
    umg["NO_PROXY"] = "localhost,127.0.0.1"
    umg["no_proxy"] = "localhost,127.0.0.1"
    umg["PYTHONPATH"] = str(ROOT / "src")
    if VM_ZERTIFIKAT.exists():
        umg["POC_CA_BUNDLE"] = str(VM_ZERTIFIKAT)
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


def tabelle_bauen() -> None:
    """Summen, Berichte und Gesamttabelle aus den Anbieter-Dateien."""
    for skript in ("neu_berechnen", "berichte_neu_zaehlen", "zusammenfuehren"):
        schritt(skript, modul(skript))


def zeilen_eintragen(zeilen: list[dict]) -> None:
    """Weitergefuehrte Zeilen ersetzen oder ergaenzen ihre heutige."""
    je_anbieter: dict[str, list[dict]] = {}
    for zeile in zeilen:
        je_anbieter.setdefault(
            anbieter_schluessel(zeile["anbieter"]), []).append(zeile)
    for anbieter, alte in je_anbieter.items():
        datei = TEILE / f"{anbieter}.csv"
        with open(datei, newline="", encoding="utf-8") as f:
            leser = csv.DictReader(f)
            spalten, heute = list(leser.fieldnames or []), list(leser)
        ersetzt = {zeilen_schluessel(z) for z in alte}
        with open(datei, "w", newline="", encoding="utf-8") as f:
            schreiber = csv.DictWriter(f, spalten, restval="",
                                       extrasaction="ignore")
            schreiber.writeheader()
            schreiber.writerows(
                [z for z in heute if zeilen_schluessel(z) not in ersetzt]
                + alte)


def messtag_aufbewahren() -> None:
    """Die Tabelle von heute fuer die Kurven der Geraeteseite kopieren."""
    with open(TABELLE, newline="", encoding="utf-8") as f:
        tag = max(z["abgerufen_am"] for z in csv.DictReader(f))
    VERLAUF.mkdir(exist_ok=True)
    shutil.copyfile(TABELLE, VERLAUF / f"{tag}.csv")


def main() -> int:
    alt: set[str] = set()
    for anbieter, leser in LESER.items():
        try:
            for befehl in leser:
                schritt(" ".join(befehl), modul(*befehl))
            # Ein Rechenfehler soll nur diesen Anbieter aufhalten.
            schritt(f"{anbieter} nachrechnen",
                    modul("neu_berechnen", anbieter))
        except SchrittGescheitert as fehler:
            auf_altem_stand(anbieter, str(fehler))
            alt.add(anbieter)
    if alt == set(LESER):
        print("ABBRUCH - kein Anbieter war lesbar.", flush=True)
        return 1

    try:
        tabelle_bauen()
        # Das Ergebnis von gestern darf nie als das von heute gelten.
        TOR_ERGEBNIS.unlink(missing_ok=True)
        schritt("Tor", modul("tor"), erlaubt=(0, 1))
        if not TOR_ERGEBNIS.exists():
            raise SchrittGescheitert("Tor: kein Ergebnis geschrieben")
        tor = json.loads(TOR_ERGEBNIS.read_text(encoding="utf-8"))
        gescheitert = set(tor["gescheiterte_anbieter"])
        if gescheitert - set(LESER) or alt | gescheitert == set(LESER):
            raise SchrittGescheitert(
                f"Tor: haelt {', '.join(sorted(gescheitert))} zurueck")
        for anbieter in sorted(gescheitert - alt):
            auf_altem_stand(anbieter, "Tor ROT, siehe tor-bericht.md")
        alt |= gescheitert
        zeilen = [z for z in tor["weitergefuehrt"]
                  if anbieter_schluessel(z["anbieter"]) not in alt]
        if gescheitert or zeilen:
            zeilen_eintragen(zeilen)
            tabelle_bauen()
        messtag_aufbewahren()
        schritt("Seite bauen",
                ["-m", "telco_radar.report.bauen", "--root", "."],
                erlaubt=(0, SEITE_MIT_AUSFALL))
    except SchrittGescheitert as fehler:
        print(f"ABBRUCH - {fehler}. Nichts wird freigegeben.", flush=True)
        return 1
    for anbieter in tor["eingebrochen"]:
        print(f"::warning::{anbieter}: Massenwegfall, "
              "siehe tor-bericht.md", flush=True)
    print(f"\nFERTIG - {len(LESER) - len(alt)} von {len(LESER)} Anbietern "
          f"von heute, {len(zeilen)} einzelne Zeilen weitergefuehrt.",
          flush=True)
    return 3 if alt or tor["eingebrochen"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
