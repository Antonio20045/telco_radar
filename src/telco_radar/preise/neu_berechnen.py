"""Rechnet die Gesamtkosten jeder Zeile mit der einen Regel `kosten_ueber` nach.

Mit Anbieter als Argument (direkt nach seinem Leser) ist das eine Probe: Weicht
eine Summe vom Leser ab, ist eine Zeile unmöglich oder steht ein Angebot doppelt,
endet der Schritt mit Exit 1 und schreibt nichts. Ohne Argument rechnet er alle
Anbieter, auch Zeilen von früheren Tagen; hat sich die Regel seitdem geändert, gilt
die neue.

Eine Zeile „Einmalzahlung mit Tarif“ bekommt ihre Summe erst hier: Ihre Leser
nennen keine Laufzeit und damit keinen Zeitraum.

Start: python -m telco_radar.preise.neu_berechnen [<anbieter>]
"""

from __future__ import annotations

import csv
import re
import sys

from telco_radar.tarif_model import Preisphase
from telco_radar.tco_kosten import ZEITRAUM_OHNE_BINDUNG, kosten_ueber
from telco_radar.tco_model import Buendel

from .lesen import TEILE
from .zeilen import doppelte
from .zusammenfuehren import ANBIETER

EINMALZAHLUNG = "Einmalzahlung mit Tarif"
EINMAL_LUECKEN = {"Zeitraum", "Geräterate"}
"""Was der Leser bei einer Einmalzahlung als Lücke nennt und diese Rechnung schließt."""
PHASE = re.compile(r"Monat (\d+)-(offen|\d+): (\d+(?:\.\d+)?)")
BETRAEGE = (
    "tarif_monatlich",
    "tarif_listenpreis",
    "geraet_zuzahlung",
    "geraet_monatsrate",
    "anschlusspreis",
    "gesamtkosten_eur",
)


def nachrechnen(zeilen: list[dict]) -> list[str]:
    """Setzt Summe, Zeitraum, Schnitt und Lücke; gibt die Abweichungen zurück."""
    abweichungen = []
    for zeile in zeilen:
        summe, luecke = zeile["gesamtkosten_eur"], zeile["luecke"]
        kosten = kosten_ueber(_buendel(zeile))
        zeile["gesamtkosten_eur"] = _schreibweise(summe, kosten.gesamt)
        zeile["zeitraum_monate"] = _schreibweise(
            zeile["zeitraum_monate"], kosten.monate
        )
        zeile["monatlich_schnitt_eur"] = _schreibweise(
            zeile["monatlich_schnitt_eur"], kosten.monatlich
        )
        zeile["luecke"] = "; ".join(kosten.luecken)
        if summe and zeile["gesamtkosten_eur"] != summe:
            abweichungen.append(
                f"{zeile['sku_id']}: {summe} -> {zeile['gesamtkosten_eur'] or 'keine'}"
            )
        if zeile["luecke"] != _erwartete_luecke(luecke, zeile["zahlweise"]):
            abweichungen.append(
                f"{zeile['sku_id']}: Lücke {luecke!r} -> {zeile['luecke']!r}"
            )
    return abweichungen


def unmoeglich(zeile: dict) -> str | None:
    """Warum es diese Zeile nicht geben kann, oder None.

    Gegen die Summen des Shops haben die Leser sie schon geprüft."""
    if any((_zahl(zeile.get(feld)) or 0) < 0 for feld in BETRAEGE):
        return "negativer Betrag"
    if not (zeile.get("quelle_url") or "").startswith("https://"):
        return "ohne Quelle"
    if not zeile.get("abgerufen_am"):
        return "ohne Abrufdatum"
    return None


def _buendel(zeile: dict) -> Buendel:
    bindung = _ganzzahl(zeile["tarif_bindung_monate"])
    rate = _zahl(zeile["geraet_monatsrate"])
    laufzeit = _ganzzahl(zeile["laufzeit_monate"])
    if zeile["zahlweise"] == EINMALZAHLUNG:
        # Nichts wird finanziert: 0 € Rate über die Mindestlaufzeit des Tarifs.
        rate, laufzeit = 0.0, bindung or ZEITRAUM_OHNE_BINDUNG
    return Buendel(
        sku_id=zeile["sku_id"],
        anbieter=zeile["anbieter"],
        tarif_name=zeile["tarif_name"],
        tarif_id=zeile["tarif_id"],
        tarif_monatlich=_zahl(zeile["tarif_monatlich"]),
        tarif_listenpreis=_zahl(zeile["tarif_listenpreis"]),
        tarif_bindung_monate=bindung,
        tarif_phasen=_phasen(zeile["tarif_phasen"]),
        geraet_zuzahlung=_zahl(zeile["geraet_zuzahlung"]),
        geraet_monatsrate=rate,
        laufzeit_monate=laufzeit,
        anschlusspreis=_zahl(zeile["anschlusspreis"]),
        quelle_url=zeile["quelle_url"],
        abgerufen_am=zeile["abgerufen_am"],
        kundengruppe=zeile["kundengruppe"],
    )


def _zahl(text: str | None) -> float | None:
    return float(text) if text else None


def _ganzzahl(text: str) -> int | None:
    return int(text) if text else None


def _phasen(text: str) -> list[Preisphase]:
    """„Monat 1-24: 14.99; Monat 25-offen: 19.99“ als Phasen."""
    return [
        Preisphase(int(von), None if bis == "offen" else int(bis), float(betrag))
        for von, bis, betrag in PHASE.findall(text)
    ]


def _schreibweise(alt: str, neu: float | None) -> str:
    """Gleiche Zahlen behalten ihre alte Schreibweise („113.10“)."""
    if neu is None:
        return ""
    return alt if alt and float(alt) == float(neu) else str(neu)


def _erwartete_luecke(luecke: str, zahlweise: str) -> str:
    if zahlweise != EINMALZAHLUNG:
        return luecke
    return "; ".join(t for t in luecke.split("; ") if t not in EINMAL_LUECKEN)


def _pruefe(stamm: str, zeilen: list[dict]) -> list[str]:
    """Alles, was an den Zeilen eines Anbieters nicht stimmen kann."""
    befunde = nachrechnen(zeilen)
    befunde += [f"{z['sku_id']}: {grund}" for z in zeilen if (grund := unmoeglich(z))]
    if anzahl := doppelte(zeilen):
        befunde.append(f"{anzahl} Angebote stehen doppelt")
    print(f"{stamm}: {len(zeilen)} Zeilen nachgerechnet, {len(befunde)} Befunde")
    for befund in befunde[:10]:
        print(f"  {befund}")
    return befunde


def main() -> int:
    """Rechnet einen Anbieter (Argument) oder alle nach."""
    nur_einer = sys.argv[1:]
    for stamm in nur_einer or ANBIETER:
        datei = TEILE / f"{stamm}.csv"
        with datei.open(newline="", encoding="utf-8") as f:
            leser = csv.DictReader(f)
            spalten = list(leser.fieldnames or [])
            zeilen = list(leser)
        if _pruefe(stamm, zeilen) and nur_einer:
            return 1
        with datei.open("w", newline="", encoding="utf-8") as f:
            schreiber = csv.DictWriter(f, fieldnames=spalten)
            schreiber.writeheader()
            schreiber.writerows(zeilen)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
