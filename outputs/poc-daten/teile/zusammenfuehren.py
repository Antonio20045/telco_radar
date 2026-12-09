"""Gesamttabelle aus den Anbieter-Tabellen zusammenfuehren.

Liest `teile/{vodafone,o2,telekom,congstar,tarifwelt}.csv` und schreibt
`tabelle-alle.csv` sowie `zusammenfassung-alle.json` aus den
Anbieter-Berichten (`teile/*.json`). Keine Preise werden hier neu
berechnet oder veraendert - nur zusammengezaehlt und geprueft
(Zeilenzahl je Anbieter stimmt mit der Datei ueberein, keine
doppelten Zeilen innerhalb eines Anbieters).

Spalten: Die 25 Grundspalten stehen zuerst. Einzelne Anbieter
duerfen zusaetzliche Spalten haben (congstar: geraet_gesamtbetrag,
einmalzahlung_mit_tarif - die Shop-Summe paymentVariants[].total;
Tarifwelt: shop_einmal_summe, shop_monat_summe - die Shop-Summen
oneTimeCosts.totalAmount und monthlyCosts.totalAmount). Sie werden
in fester Reihenfolge hinten angehaengt und bleiben bei den anderen
Anbietern leer.

Start im Repo-Wurzelverzeichnis:
    ~/workspace/telco-radar/venv/bin/python \\
        outputs/poc-daten/teile/zusammenfuehren.py
"""

from __future__ import annotations

import csv
import json
from collections import Counter
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
TEILE = ROOT / "outputs" / "poc-daten" / "teile"
AUSGABE = ROOT / "outputs" / "poc-daten"

ANBIETER = [
    ("Vodafone", "vodafone"),
    ("o2", "o2"),
    ("Telekom", "telekom"),
    ("congstar", "congstar"),
    ("MediaMarkt/Saturn Tarifwelt", "tarifwelt"),
]
HEUTE = date.today().isoformat()


def main() -> int:
    alle_zeilen: list[dict] = []
    spalten: list[str] | None = None
    berichte: dict = {}
    for name, stamm in ANBIETER:
        pfad = TEILE / f"{stamm}.csv"
        with open(pfad, newline="", encoding="utf-8") as f:
            leser = csv.DictReader(f)
            if spalten is None:
                spalten = list(leser.fieldnames or [])
            else:
                # Zusaetzliche Spalten eines Anbieters werden hinten
                # angehaengt (feste Reihenfolge, s. Modul-Docstring).
                # Fehlende Grundspalten brechen den Lauf ab.
                for feld in leser.fieldnames or []:
                    if feld not in spalten:
                        spalten.append(feld)
                # Nur die 25 Grundspalten muessen ueberall stehen;
                # Zusatzspalten duerfen bei anderen Anbietern fehlen.
                grund = spalten[:25]
                fehlend_grund = [s for s in grund if s not in (leser.fieldnames or [])]
                if fehlend_grund:
                    raise SystemExit(f"{pfad}: Grundspalten fehlen: {fehlend_grund}")
            zeilen = list(leser)
        bericht_pfad = TEILE / f"{stamm}.json"
        with open(bericht_pfad, encoding="utf-8") as f:
            bericht = json.load(f)
        # Pruefung: Bericht und Datei zaehlen gleich.
        if bericht.get("zeilen") != len(zeilen):
            raise SystemExit(
                f"{name}: Bericht nennt {bericht.get('zeilen')} Zeilen, "
                f"Datei hat {len(zeilen)}"
            )
        mit_summe = sum(1 for z in zeilen if (z.get("gesamtkosten_eur") or "").strip())
        if bericht.get("zeilen_mit_gesamtkosten") != mit_summe:
            raise SystemExit(
                f"{name}: Bericht nennt {bericht.get('zeilen_mit_gesamtkosten')} "
                f"Zeilen mit Gesamtkosten, Datei hat {mit_summe}"
            )
        # Pruefung: keine doppelten Zeilen innerhalb des Anbieters.
        schluessel = Counter(
            (
                z.get("geraet") or "",
                z.get("speicher_gb") or "",
                z.get("farbe") or "",
                z.get("tarif_name") or "",
                z.get("tarif_id") or "",
                z.get("netz") or "",
                z.get("zahlweise") or "",
                z.get("laufzeit_monate") or "",
            )
            for z in zeilen
        )
        doppelt = sum(1 for n in schluessel.values() if n > 1)
        if doppelt:
            raise SystemExit(f"{name}: {doppelt} doppelte Zeilen-Schluessel")
        alle_zeilen.extend(zeilen)
        berichte[name] = {
            "status": bericht.get("status", "ok"),
            "zaehlbasis": bericht.get("zaehlbasis"),
            "modelle_soll": bericht.get("modelle_soll"),
            "modelle_gelesen": bericht.get("modelle_gelesen"),
            "zeilen": len(zeilen),
            "zeilen_mit_gesamtkosten": mit_summe,
            "zeilen_mit_luecke": sum(1 for z in zeilen if (z.get("luecke") or "").strip()),
            "luecken": bericht.get("luecken") or {},
            "fehler": bericht.get("fehler") or [],
        }
        print(f"{name}: {len(zeilen)} Zeilen, {mit_summe} mit Gesamtkosten", flush=True)
    assert spalten is not None
    with open(AUSGABE / "tabelle-alle.csv", "w", newline="", encoding="utf-8") as f:
        schreiber = csv.DictWriter(f, fieldnames=spalten)
        schreiber.writeheader()
        schreiber.writerows(alle_zeilen)
    gesamt_mit_summe = sum(b["zeilen_mit_gesamtkosten"] for b in berichte.values())
    zusammenfassung = {
        "abgerufen_am": HEUTE,
        "zeilen_gesamt": len(alle_zeilen),
        "zeilen_mit_gesamtkosten": gesamt_mit_summe,
        "anbieter": berichte,
    }
    with open(AUSGABE / "zusammenfassung-alle.json", "w", encoding="utf-8") as f:
        json.dump(zusammenfassung, f, ensure_ascii=False, indent=2)
    print(
        f"Gesamt: {len(alle_zeilen)} Zeilen, {gesamt_mit_summe} mit Gesamtkosten",
        flush=True,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
