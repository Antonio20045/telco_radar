"""Preise holen - die eine Datei fuer den Tageslauf.

Was sie tut (in dieser Reihenfolge):
  1. Preise holen - je Anbieter frisch vom Shop, mit der neuen Loesung
     (kein Klicken, kein KI-Modell):
       Vodafone, o2, Telekom (im Browser, ohne sichtbares Fenster),
       congstar, MediaMarkt/Saturn Tarifwelt.
  2. Summen neu rechnen - jede Zeile mit der einen Rechenregel.
  3. Tabelle bauen - alle Anbieter in eine Tabelle.
  4. Tor pruefen - ist die Tabelle vollstaendig und richtig?
  5. Nur wenn das Tor GRUEN ist: Seite bauen.

Bei ROT bricht sie laut ab (Exit 1) und baut keine Seite - die alten
Preise bleiben dann stehen, statt dass etwas Unvollstaendiges
veroeffentlicht wird.

Start im Repo-Wurzelverzeichnis:
    python preise_holen.py

Dauer: rund 3 Stunden (die Telekom braucht einen echten Browser und
liest jedes Geraet einzeln, mit Abstand zwischen den Abrufen).
"""

from __future__ import annotations

import csv
import os
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent
TEILE = ROOT / "outputs" / "poc-daten" / "teile"
TABELLE = ROOT / "outputs" / "poc-daten" / "tabelle-alle.csv"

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


def schritt(name: str, befehl: list[str], umg: dict) -> float:
    """Einen Schritt laufen lassen. Bricht bei Fehler laut ab."""
    start = time.monotonic()
    print(f"\n=== {name} ===", flush=True)
    ergebnis = subprocess.run(
        befehl, cwd=ROOT, env=umg, check=False,
    )
    dauer = time.monotonic() - start
    print(f"--- {name}: fertig nach {dauer / 60:.1f} Minuten "
          f"(Exit {ergebnis.returncode}) ---", flush=True)
    if ergebnis.returncode != 0:
        raise SystemExit(
            f"ABBRUCH - Schritt '{name}' ist fehlgeschlagen "
            f"(Exit {ergebnis.returncode}). Nichts wird freigegeben."
        )
    return dauer


def zaehle_tabelle() -> tuple[int, int]:
    """Zeilen und Zeilen mit Gesamtkosten aus der fertigen Tabelle."""
    with open(TABELLE, newline="", encoding="utf-8") as f:
        zeilen = list(csv.DictReader(f))
    mit_summe = sum(
        1 for z in zeilen if (z.get("gesamtkosten_eur") or "").strip()
    )
    return len(zeilen), mit_summe


def main() -> int:
    python = sys.executable
    umg = umgebung()
    zeiten: list[tuple[str, float]] = []

    # 1. Preise holen (frisch, je Anbieter).
    zeiten.append(("Vodafone", schritt(
        "Vodafone lesen", [python, str(TEILE / "vodafone_lauf.py")], umg)))
    zeiten.append(("o2", schritt(
        "o2 lesen", [python, str(TEILE / "o2_lauf.py")], umg)))
    zeiten.append(("o2 Anschlusspreis", schritt(
        "o2 Anschlusspreis nachmessen",
        [python, str(TEILE / "o2_nachmessen.py")], umg)))
    zeiten.append(("Telekom (Browser)", schritt(
        "Telekom im Browser lesen",
        [python, str(TEILE / "telekom_browser.py"), "--erneut"], umg)))
    zeiten.append(("Telekom Young (Browser)", schritt(
        "Telekom Young im Browser lesen",
        [python, str(TEILE / "telekom_browser.py"), "--young", "--erneut"],
        umg)))
    zeiten.append(("congstar", schritt(
        "congstar lesen", [python, str(TEILE / "congstar_lauf.py")], umg)))
    zeiten.append(("congstar Einmalzahlung", schritt(
        "congstar Einmalzahlung dazu",
        [python, str(TEILE / "congstar_einmalzahlung.py")], umg)))
    zeiten.append(("Tarifwelt", schritt(
        "Tarifwelt lesen", [python, str(TEILE / "tarifwelt_lauf.py")], umg)))

    # 2. Summen neu rechnen (eine Regel fuer alle).
    zeiten.append(("Summen neu rechnen", schritt(
        "Summen neu rechnen", [python, str(TEILE / "neu_berechnen.py")], umg)))
    zeiten.append(("Berichte neu zaehlen", schritt(
        "Berichte neu zaehlen",
        [python, str(TEILE / "berichte_neu_zaehlen.py")], umg)))

    # 3. Tabelle bauen.
    zeiten.append(("Tabelle bauen", schritt(
        "Tabelle bauen", [python, str(TEILE / "zusammenfuehren.py")], umg)))
    zeilen, mit_summe = zaehle_tabelle()
    print(f"Tabelle: {zeilen} Zeilen, {mit_summe} mit Gesamtkosten.",
          flush=True)

    # 4. Tor pruefen (Exit 0 = GRUEN, 1 = ROT).
    start = time.monotonic()
    print("\n=== Tor pruefen ===", flush=True)
    tor = subprocess.run(
        [python, str(TEILE / "tor.py")], cwd=ROOT, env=umg, check=False,
    )
    dauer = time.monotonic() - start
    zeiten.append(("Tor", dauer))
    print(f"--- Tor: fertig nach {dauer / 60:.1f} Minuten "
          f"(Exit {tor.returncode}) ---", flush=True)
    if tor.returncode != 0:
        print("Tor ist ROT - der Lauf bricht laut ab. Die alten Preise "
              "bleiben stehen, nichts wird freigegeben.", flush=True)
        _zusammenfassung(zeiten)
        return 1

    # 5. Nur bei GRUEN: Seite bauen.
    zeiten.append(("Seite bauen", schritt(
        "Seite bauen",
        [python, "-m", "telco_radar.report.bauen", "--root", "."],
        umg)))

    print("\nFERTIG - Tor GRUEN, Seite gebaut.", flush=True)
    _zusammenfassung(zeiten)
    return 0


def _zusammenfassung(zeiten: list[tuple[str, float]]) -> None:
    """Dauer je Schritt und gesamt (Minuten)."""
    gesamt = sum(d for _, d in zeiten)
    print("\nDauer je Schritt (Minuten):", flush=True)
    for name, dauer in zeiten:
        print(f"  {name}: {dauer / 60:.1f}", flush=True)
    print(f"Gesamt: {gesamt / 60:.1f} Minuten "
          f"({gesamt / 3600:.2f} Stunden).", flush=True)


if __name__ == "__main__":
    raise SystemExit(main())
