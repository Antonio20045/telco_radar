"""congstar-Einmalzahlungen als eigene Zeilen (Antonio, 08.12.2026).

Jede Modell-x-Tarif-Kombination bekommt eine Zeile
„Einmalzahlung mit Tarif": voller Gerätepreis auf einmal
(`einmalzahlung_mit_tarif`, je Tarif belegt), Finanzierung 0 €,
Zeitraum 24 Monate (Flex-Tarife haben keine Bindung - dann gelten
die 24 Vergleichsmonate, docs/geraete/gesamtkosten.md).

Die Vorlage ist die 24-Monate-Schwesterzeile derselben Kombination
(Anschluss, Tarifpreis und Tarifphasen sind dort dieselben wie bei
36 Monaten - nur die Phasen-Endmonate unterscheiden sich, und die
24-Monate-Phasen beschreiben genau den Zeitraum dieser Zeile).
`aktionen` bleibt leer: Der Eintausch-Bonus der Raten-Zeilen hängt
von der Ratenlaufzeit ab und ist für die Einmalzahlung nicht belegt
(er geht in keine Summe ein, „eingerechnet: nein").

Summen rechnet dieses Skript NICHT - das macht
`neu_berechnen.py` mit der einen Rechnung (`kosten_ueber`,
Einmalzahlung: Rate 0, Laufzeit 0, Zeitraum 24). Darum bleibt
`zeilen_mit_gesamtkosten` in congstar.json unverändert, bis
`neu_berechnen.py` lief; `zeilen` wächst um eine Zeile je
Kombination. Zweimal laufen geht nicht: Steht schon eine
Einmalzahlungs-Zeile da, bricht das Skript ab, statt doppelt zu
schreiben.

Start im Repo-Wurzelverzeichnis:
    ~/workspace/telco-radar/venv/bin/python \\
        outputs/poc-daten/teile/congstar_einmalzahlung.py
"""

from __future__ import annotations

import csv
import json
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
TEILE = ROOT / "outputs" / "poc-daten" / "teile"

SCHLUESSEL = (
    "geraet", "speicher_gb", "farbe", "tarif_name", "tarif_id",
    "netz", "kundengruppe",
)
# Felder, in denen die 24- und die 36-Monate-Schwesterzeile
# übereinstimmen müssen - sonst ist die Kombination nicht eindeutig.
GLEICH = (
    "einmalzahlung_mit_tarif", "geraet_gesamtbetrag", "anschlusspreis",
    "tarif_monatlich", "tarif_bindung_monate", "tarif_listenpreis",
    "quelle_url", "abgerufen_am",
)


def main() -> int:
    pfad = TEILE / "congstar.csv"
    with open(pfad, newline="", encoding="utf-8") as f:
        leser = csv.DictReader(f)
        spalten = list(leser.fieldnames or [])
        zeilen = list(leser)
    if any((z.get("zahlweise") or "") == "Einmalzahlung mit Tarif"
           for z in zeilen):
        print("ABBRUCH - congstar.csv hat schon Einmalzahlungs-Zeilen.")
        return 1
    gruppen: dict[tuple, list[dict]] = defaultdict(list)
    for zeile in zeilen:
        gruppen[tuple(zeile.get(k) or "" for k in SCHLUESSEL)].append(zeile)
    neu: list[dict] = []
    for schluessel, geschwister in sorted(gruppen.items()):
        laufzeiten = sorted(z.get("laufzeit_monate") or ""
                            for z in geschwister)
        if laufzeiten != ["24", "36"]:
            print(f"ABBRUCH - {schluessel}: Laufzeiten {laufzeiten} "
                  "statt ['24', '36'].")
            return 1
        vorlage = next(z for z in geschwister
                       if z.get("laufzeit_monate") == "24")
        andere = next(z for z in geschwister
                      if z.get("laufzeit_monate") == "36")
        for feld in GLEICH:
            if (vorlage.get(feld) or "") != (andere.get(feld) or ""):
                print(f"ABBRUCH - {schluessel}: {feld} weicht ab "
                      f"({vorlage.get(feld)!r} vs {andere.get(feld)!r}).")
                return 1
        einmal = (vorlage.get("einmalzahlung_mit_tarif") or "").strip()
        gesamtbetrag = (vorlage.get("geraet_gesamtbetrag") or "").strip()
        if not einmal or einmal != gesamtbetrag:
            print(f"ABBRUCH - {schluessel}: Einmalzahlung {einmal!r} "
                  f"gegen Gesamtbetrag {gesamtbetrag!r}.")
            return 1
        zeile = dict(vorlage)
        zeile["zahlweise"] = "Einmalzahlung mit Tarif"
        zeile["laufzeit_monate"] = ""
        zeile["geraet_zuzahlung"] = einmal
        zeile["geraet_monatsrate"] = ""
        zeile["geraet_gesamtbetrag"] = einmal
        zeile["einmalzahlung_mit_tarif"] = einmal
        zeile["gesamtkosten_eur"] = ""
        zeile["zeitraum_monate"] = ""
        zeile["monatlich_schnitt_eur"] = ""
        zeile["luecke"] = ""
        zeile["aktionen"] = ""
        neu.append(zeile)
    zeilen.extend(neu)
    with open(pfad, "w", newline="", encoding="utf-8") as f:
        schreiber = csv.DictWriter(f, fieldnames=spalten)
        schreiber.writeheader()
        schreiber.writerows(zeilen)
    bericht_pfad = TEILE / "congstar.json"
    with open(bericht_pfad, encoding="utf-8") as f:
        bericht = json.load(f)
    bericht["zeilen"] = len(zeilen)
    bericht["luecken"] = {
        k: v for k, v in (bericht.get("luecken") or {}).items()
        if k != "Einmalzahlung mit Tarif nicht belegt"
    }
    with open(bericht_pfad, "w", encoding="utf-8") as f:
        json.dump(bericht, f, ensure_ascii=False, indent=2)
    print(f"congstar: {len(neu)} Einmalzahlungs-Zeilen dazu "
          f"({len(zeilen)} Zeilen insgesamt, Summen rechnet "
          "neu_berechnen.py).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
