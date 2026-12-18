"""congstar-Einmalzahlungen als eigene Zeilen (Antonio, 08.12.2026).

Jede Modell-x-Tarif-Kombination bekommt eine Zeile
„Einmalzahlung mit Tarif": voller Gerätepreis auf einmal
(`einmalzahlung_mit_tarif`, je Tarif belegt), Finanzierung 0 €,
Zeitraum 24 Monate (Flex-Tarife haben keine Bindung - dann gelten
die 24 Vergleichsmonate, docs/geraete/gesamtkosten.md).

Die Vorlage ist die 24-Monate-Schwesterzeile derselben Kombination,
falls der Shop sie nennt, sonst die kürzeste genannte Ratenlaufzeit
(Anschluss, Tarifpreis und Tarifphasen sind dort dieselben; die
Phasen beschreiben den Zeitraum dieser Zeile mit). Der Shop muss
nicht jede Laufzeit nennen: Lauf #23 (18.12.2026) brach hier ab,
weil congstar das iPhone 15 refurbished nur mit 24 statt 24/36
Monaten führt - eine fehlende Laufzeit ist ein Sortimentsbefund
fürs Tor (Inventar in congstar.json), kein Programmabbruch.
`aktionen` bleibt leer: Der Eintausch-Bonus der Raten-Zeilen hängt
von der Ratenlaufzeit ab und ist für die Einmalzahlung nicht belegt
(er geht in keine Summe ein, „eingerechnet: nein").

Ist eine Kombination nicht eindeutig (doppelte Laufzeit,
widersprüchliche Schwesterzeilen, Einmalzahlung nicht belegt),
entsteht keine Zeile, sondern ein strukturierter Ausgang
`keine_zeilen` mit Grund in congstar.json - das Tor entscheidet
dann (ROT mit Grund, wenn die Zeile gestern stand), statt dass
der Lauf vor dem Tor abbricht.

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
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
TEILE = ROOT / "outputs" / "poc-daten" / "teile"

SCHLUESSEL = (
    "geraet", "speicher_gb", "farbe", "tarif_name", "tarif_id",
    "netz", "kundengruppe",
)
# Felder, in denen alle Schwesterzeilen übereinstimmen müssen -
# sonst ist die Kombination nicht eindeutig.
GLEICH = (
    "einmalzahlung_mit_tarif", "geraet_gesamtbetrag", "anschlusspreis",
    "tarif_monatlich", "tarif_bindung_monate", "tarif_listenpreis",
    "quelle_url", "abgerufen_am",
)


def _ausgang(schluessel: tuple, vorlage: dict, grund: str) -> dict:
    return {
        "geraet": schluessel[0],
        "tarif_name": schluessel[3],
        "kundengruppe": schluessel[6] or "Standard",
        "speicher_gb": schluessel[1],
        "farbe": schluessel[2],
        "zahlweise": "Einmalzahlung mit Tarif",
        "laufzeit_monate": "",
        "ausgang": "keine_zeilen",
        "grund": grund,
        "url": vorlage.get("quelle_url") or "",
    }


def einmalzeilen(zeilen: list[dict]) -> tuple[list[dict], list[dict]]:
    """Einmalzahlungs-Zeilen plus Ausgänge für Kombinationen ohne
    eindeutige Vorlage. Eine fehlende Ratenlaufzeit (nur 24 oder
    nur 36 Monate genannt) ist kein Fehler."""
    gruppen: dict[tuple, list[dict]] = defaultdict(list)
    for zeile in zeilen:
        gruppen[tuple(zeile.get(k) or "" for k in SCHLUESSEL)].append(zeile)
    neu: list[dict] = []
    ausgaenge: list[dict] = []
    for schluessel, geschwister in sorted(gruppen.items()):
        laufzeiten = [z.get("laufzeit_monate") or "" for z in geschwister]
        vorlage = min(
            geschwister,
            key=lambda z: (z.get("laufzeit_monate") != "24",
                           int(z["laufzeit_monate"])
                           if (z.get("laufzeit_monate") or "").isdigit()
                           else 999))
        if len(set(laufzeiten)) != len(laufzeiten) or "" in laufzeiten:
            ausgaenge.append(_ausgang(
                schluessel, vorlage,
                "Einmalzahlung nicht eindeutig: Laufzeiten "
                f"{sorted(laufzeiten)}"))
            continue
        abweichung = next(
            (feld for feld in GLEICH for z in geschwister
             if (z.get(feld) or "") != (vorlage.get(feld) or "")),
            None)
        if abweichung:
            ausgaenge.append(_ausgang(
                schluessel, vorlage,
                f"Einmalzahlung nicht eindeutig: {abweichung} "
                "weicht zwischen den Schwesterzeilen ab"))
            continue
        einmal = (vorlage.get("einmalzahlung_mit_tarif") or "").strip()
        gesamtbetrag = (vorlage.get("geraet_gesamtbetrag") or "").strip()
        if not einmal or einmal != gesamtbetrag:
            ausgaenge.append(_ausgang(
                schluessel, vorlage,
                f"Einmalzahlung {einmal!r} gegen Gesamtbetrag "
                f"{gesamtbetrag!r} nicht belegt"))
            continue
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
    return neu, ausgaenge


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
    neu, ausgaenge = einmalzeilen(zeilen)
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
    for ausgang in ausgaenge:
        grund = ausgang["grund"]
        bericht["luecken"][grund] = bericht["luecken"].get(grund, 0) + 1
    bericht["ausgaenge"] = list(bericht.get("ausgaenge") or []) + ausgaenge
    with open(bericht_pfad, "w", encoding="utf-8") as f:
        json.dump(bericht, f, ensure_ascii=False, indent=2)
    print(f"congstar: {len(neu)} Einmalzahlungs-Zeilen dazu, "
          f"{len(ausgaenge)} Kombinationen ohne eindeutige Vorlage "
          f"als Ausgang benannt ({len(zeilen)} Zeilen insgesamt, "
          "Summen rechnet neu_berechnen.py).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
