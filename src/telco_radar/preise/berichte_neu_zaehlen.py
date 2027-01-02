"""Teil-Berichte nach einem Neubau aus der Tabelle selbst neu zählen.

Liest je Anbieter die CSV (`teile/{stamm}.csv`) und schreibt in
`teile/{stamm}.json` die Zahlen, die aus der Tabelle selbst kommen:
`zeilen` und `zeilen_mit_gesamtkosten`. Alles andere (Zählbasis,
Soll, Modell-Lücken, Fehler) gehört dem Lauf und wird nicht
angefasst.

Zwei Lücken werden mitgezählt, weil der Neubau sie schliesst:
- Telekom: Der Schlüssel „Zeitraum; Geräterate" zählt die Zeilen
  mit dieser Lücke (aus der Spalte `luecke`). Nach Antonios
  Einmalzahlungs-Entscheidung (08.12.2026) bekommen die
  Einmalzahlungs-Zeilen Summen - die Zählung fällt dann auf 0 und
  der Schlüssel wird entfernt, statt als stale Zahl stehen zu
  bleiben (luecken_zusammenfuehren.py veraltet Zeilen-Lücken sonst
  nicht).
- congstar: Der Schlüssel „Einmalzahlung mit Tarif nicht belegt"
  zählt die Modelle ohne Einmalzahlungs-Zeile. Nach dem
  Einmalzahlungs-Bau ist die Zählung 0 und der Schlüssel fällt weg.

Laufen lassen, nachdem `neu_berechnen.py` die Summen neu gebaut
hat und bevor `zusammenfuehren.py` die Tabelle zusammenbaut.
"""
from __future__ import annotations

import csv
import json
import sys
from pathlib import Path

TEILE = Path(__file__).resolve().parents[3] / "outputs" / "poc-daten" / "teile"
STAEMME = ("vodafone", "o2", "telekom", "congstar", "tarifwelt")


def zeilen_csv(stamm: str) -> list[dict]:
    pfad = TEILE / f"{stamm}.csv"
    with pfad.open(newline="", encoding="utf-8") as fh:
        return list(csv.DictReader(fh))


def main() -> int:
    for stamm in STAEMME:
        rows = zeilen_csv(stamm)
        mit_summe = sum(1 for z in rows
                        if (z.get("gesamtkosten_eur") or "").strip())
        pfad = TEILE / f"{stamm}.json"
        bericht = json.loads(pfad.read_text(encoding="utf-8"))
        alt_zeilen = bericht.get("zeilen")
        alt_summe = bericht.get("zeilen_mit_gesamtkosten")
        bericht["zeilen"] = len(rows)
        bericht["zeilen_mit_gesamtkosten"] = mit_summe
        if stamm == "telekom":
            luecken = bericht.get("luecken") or {}
            zaehlung = sum(1 for z in rows
                           if (z.get("luecke") or "").strip()
                           == "Zeitraum; Geräterate")
            if zaehlung:
                luecken["Zeitraum; Geräterate"] = zaehlung
            else:
                luecken.pop("Zeitraum; Geräterate", None)
            bericht["luecken"] = luecken
        if stamm == "congstar":
            luecken = bericht.get("luecken") or {}
            modelle = {z.get("geraet") or "" for z in rows}
            mit_einmal = {z.get("geraet") or "" for z in rows
                          if (z.get("zahlweise") or "")
                          == "Einmalzahlung mit Tarif"}
            offen = sorted(modelle - mit_einmal)
            if offen:
                luecken["Einmalzahlung mit Tarif nicht belegt"] = len(offen)
            else:
                luecken.pop("Einmalzahlung mit Tarif nicht belegt", None)
            bericht["luecken"] = luecken
        pfad.write_text(json.dumps(bericht, ensure_ascii=False, indent=2)
                        + "\n", encoding="utf-8")
        print(f"{stamm}: {alt_zeilen} -> {len(rows)} Zeilen, "
              f"{alt_summe} -> {mit_summe} mit Gesamtkosten")
    return 0


if __name__ == "__main__":
    sys.exit(main())
