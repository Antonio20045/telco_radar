"""Tabellen neu berechnen (PoC): die vier Rechenspalten aus den Zeilen.

Liest `teile/{vodafone,o2,telekom,congstar,tarifwelt}.csv`, baut je Zeile
ein Buendel aus den Spalten (Tarifphasen aus dem Text
„Monat 1-24: 14.99; Monat 25-offen: 19.99“ zurueckgelesen) und rechnet
mit `tco_kosten.kosten_ueber` neu. Schreibt `gesamtkosten_eur`,
`zeitraum_monate`, `monatlich_schnitt_eur` und `luecke` zurueck.
Sonst aendert sich nichts an den Zeilen.

Grund: die Regel aenderte sich am 08.12.2026 (Antonio) - der flache
Tarifpreis gilt bis zur letzten Rate, nicht nur bis Ende der Bindung.
Die Laeufe selbst werden nicht wiederholt (keine neuen Abrufe).

Aktionen stehen in den Zeilen als „eingerechnet: nein“; sie gehen in
keine Summe ein und werden beim Neubau weggelassen. Nachraten stehen
in keiner Spalte und gab es in den Laeufen nicht (die Pruefung unten
wuerde eine Abweichung melden).

Pruefung: Jede Zeile wird mit ihrem alten Wert verglichen. Erlaubt ist
nur, dass eine Zeile eine Summe BEKOMMT (die 462 Zeilen mit der Luecke
„Tarifgrundpreis Monat 25–36“) oder - seit Antonio, 08.12.2026 - dass
eine Zeile „Einmalzahlung mit Tarif" eine Summe bekommt und dabei die
Luecke „Zeitraum; Geräterate" verliert (Finanzierung 0 €, Zeitraum 24
Monate). Eine verlorene Summe, ein veraenderter Betrag oder eine andere
Lueckenaenderung heisst: Der Neubau stimmt nicht mit dem Leser ueberein.
Mit Anbieter als Argument (gleich nach seinem Leser) endet das wie eine
doppelte oder unmoegliche Zeile (`unmoeglich`) mit Exit 1, und es wird
NICHTS geschrieben. Ohne Argument
rechnet das Skript alle Anbieter, auch Zeilen von frueheren Tagen; aendert
sich dort die Summe, weil sich die Rechenregel oder der Versandpreis
geaendert hat, gilt die neue.

Einmalzahlung mit Tarif (`_buendel`): Die Zeile traegt keine Rate und
keine Laufzeit - das ist kein fehlender Preis, sondern die Zahlweise
selbst (Finanzierung 0 €). Darum baut `_buendel` sie als Rate 0 € ueber
die Mindestlaufzeit des Tarifs (ohne Bindung 24 Vergleichsmonate, wie
`mindestlaufzeit()`): Der Zeitraum ist dann die Mindestlaufzeit, und
die Summe ist Einmalzahlung + Tarif x Zeitraum + Anschluss + Versand.
Die 0-EUR-Rate traegt einen Posten von 0,00 EUR bei - sie aendert
nichts. Die Formel selbst (`kosten_ueber`) wird nicht geaendert. (Rate 0 ueber 0 Monate ginge nicht: Das Modell lehnt 0 als
Ratenlaufzeit ab, und ohne Laufzeit meldet die Rechnung die Luecke
„Laufzeit".)

Start: python -m telco_radar.preise.neu_berechnen
"""

from __future__ import annotations

import csv
import re
import sys

from telco_radar.tarif_model import Preisphase  # noqa: E402
from telco_radar.tco_kosten import kosten_ueber  # noqa: E402
from telco_radar.tco_model import Buendel  # noqa: E402

from .lesen import TEILE
from .zeilen import doppelte  # noqa: E402

STAEMME = ["vodafone", "o2", "telekom", "congstar", "tarifwelt"]
PHASE = re.compile(r"Monat (\d+)-(offen|\d+): (\d+(?:\.\d+)?)")
LUECKE_MONAT_25 = "Tarifgrundpreis Monat 25–36"


def _zahl(text: str) -> float | None:
    text = (text or "").strip()
    return float(text) if text else None


def _monate(text: str) -> int | None:
    text = (text or "").strip()
    return int(text) if text else None


def _phasen(text: str) -> list[Preisphase]:
    return [
        Preisphase(
            int(von),
            None if bis == "offen" else int(bis),
            float(betrag),
        )
        for von, bis, betrag in PHASE.findall(text or "")
    ]


def _buendel(zeile: dict) -> Buendel:
    # Einmalzahlung mit Tarif: keine Rate, keine Finanzierung - das ist
    # die Zahlweise selbst, kein fehlender Preis (Antonio, 08.12.2026).
    # Die Formel bleibt unveraendert: Die Rate ist 0 EUR, sie laeuft
    # ueber die Mindestlaufzeit des Tarifs (ohne Bindung 24
    # Vergleichsmonate, wie mindestlaufzeit()). Der Zeitraum ist dann
    # max(Mindestlaufzeit, 0-EUR-Rate) = Mindestlaufzeit, die Summe ist
    # Einmalzahlung + Tarif x Zeitraum + Anschluss + Versand. Die
    # 0-EUR-Rate traegt einen Posten von 0,00 EUR bei - sie aendert
    # nichts. laufzeit_monate=None ginge nicht: Dann meldet die
    # Rechnung die Luecke „Laufzeit", und 0 lehnt das Modell ab
    # (keine Ratenlaufzeit).
    einmal = (zeile.get("zahlweise") or "").strip() == "Einmalzahlung mit Tarif"
    bindung = _monate(zeile.get("tarif_bindung_monate") or "")
    return Buendel(
        sku_id=zeile.get("sku_id") or "",
        anbieter=zeile.get("anbieter") or "",
        tarif_name=zeile.get("tarif_name") or "",
        tarif_id=zeile.get("tarif_id") or "",
        tarif_monatlich=_zahl(zeile.get("tarif_monatlich") or ""),
        tarif_listenpreis=_zahl(zeile.get("tarif_listenpreis") or ""),
        tarif_bindung_monate=bindung,
        tarif_phasen=_phasen(zeile.get("tarif_phasen") or ""),
        geraet_zuzahlung=_zahl(zeile.get("geraet_zuzahlung") or ""),
        geraet_monatsrate=0.0 if einmal else _zahl(zeile.get("geraet_monatsrate") or ""),
        laufzeit_monate=(bindung if bindung else 24) if einmal else _monate(zeile.get("laufzeit_monate") or ""),
        anschlusspreis=_zahl(zeile.get("anschlusspreis") or ""),
        quelle_url=zeile.get("quelle_url") or "",
        abgerufen_am=zeile.get("abgerufen_am") or "",
        kundengruppe=zeile.get("kundengruppe") or "",
    )


def _text(wert: float | int | None) -> str:
    return "" if wert is None else str(wert)


def _behalte_alt(alt: str, neu_wert: float | int | None) -> str:
    """Zahlen, die sich nicht geaendert haben, behalten ihre alte Schreibweise
    (z. B. „113.10“ statt „113.1“) - sonst entstuende reine Format-Diff."""
    if neu_wert is None:
        return "" if not (alt or "").strip() else alt
    if (alt or "").strip():
        try:
            if float(alt) == float(neu_wert):
                return alt
        except ValueError:
            pass
    return _text(neu_wert)


EINMAL_LUECKEN = ("Zeitraum", "Geräterate")
"""Luecken-Anteile, die eine Einmalzahlungs-Zeile beim Neubau verliert
(Antonio, 08.12.2026): Ohne Rate und Laufzeit nannte die Rechnung
„Zeitraum" und „Geräterate" - mit Finanzierung 0 € und Zeitraum 24
gibt es beide Luecken nicht mehr."""


def _erwartet_alt(luecke: str, zahlweise: str) -> str:
    """Die alte Luecke ohne die Anteile, die der Neubau schliessen darf:
    immer den Monat-25-Anteil (flacher Preis, 08.12.2026), bei
    Einmalzahlung mit Tarif zusaetzlich „Zeitraum" und „Geräterate"."""
    teile = [t for t in (luecke or "").split("; ") if t and t != LUECKE_MONAT_25]
    if (zahlweise or "").strip() == "Einmalzahlung mit Tarif":
        teile = [t for t in teile if t not in EINMAL_LUECKEN]
    return "; ".join(teile)


BETRAEGE = (
    "tarif_monatlich", "tarif_listenpreis", "geraet_zuzahlung",
    "geraet_monatsrate", "anschlusspreis", "gesamtkosten_eur",
)


def unmoeglich(zeile: dict) -> str | None:
    """Warum es diese Zeile nicht geben kann, oder None. Gegen die Summen des
    Shops haben die Leser sie schon geprueft."""
    if any((_zahl(zeile.get(feld) or "") or 0) < 0 for feld in BETRAEGE):
        return "negativer Betrag"
    if not (zeile.get("quelle_url") or "").startswith("https://"):
        return "ohne Quelle"
    if not zeile.get("abgerufen_am"):
        return "ohne Abrufdatum"
    return None


def main() -> int:
    fehler: list[str] = []
    neu: dict[str, tuple[list[str], list[dict]]] = {}
    staemme = sys.argv[1:] or STAEMME
    for stamm in staemme:
        pfad = TEILE / f"{stamm}.csv"
        with open(pfad, newline="", encoding="utf-8") as f:
            leser = csv.DictReader(f)
            spalten = list(leser.fieldnames or [])
            zeilen = list(leser)
        neu_mit_summe = 0
        bekommen = 0
        verloren: list[str] = []
        geaendert: list[str] = []
        for zeile in zeilen:
            alt_summe = (zeile.get("gesamtkosten_eur") or "").strip()
            alt_luecke = (zeile.get("luecke") or "").strip()
            kosten = kosten_ueber(_buendel(zeile))
            neu_summe = _text(kosten.gesamt)
            neu_luecke = "; ".join(kosten.luecken)
            if neu_summe:
                neu_mit_summe += 1
            if not alt_summe and neu_summe:
                bekommen += 1
            if alt_summe and not neu_summe:
                verloren.append(zeile.get("sku_id") or "?")
            if alt_summe and neu_summe and alt_summe != neu_summe:
                geaendert.append(
                    f"{zeile.get('sku_id')}: {alt_summe} -> {neu_summe}"
                )
            if neu_luecke != _erwartet_alt(
                alt_luecke, zeile.get("zahlweise") or ""
            ):
                geaendert.append(
                    f"{zeile.get('sku_id')}: Luecke "
                    f"{alt_luecke!r} -> {neu_luecke!r}"
                )
            zeile["gesamtkosten_eur"] = _behalte_alt(
                zeile.get("gesamtkosten_eur") or "", kosten.gesamt
            )
            zeile["zeitraum_monate"] = _behalte_alt(
                zeile.get("zeitraum_monate") or "", kosten.monate
            )
            zeile["monatlich_schnitt_eur"] = _behalte_alt(
                zeile.get("monatlich_schnitt_eur") or "", kosten.monatlich
            )
            zeile["luecke"] = neu_luecke
        print(
            f"{stamm}: {len(zeilen)} Zeilen, {neu_mit_summe} mit Summe "
            f"(+{bekommen} neu), verloren: {len(verloren)}, "
            f"geaendert: {len(geaendert)}"
        )
        if verloren:
            fehler.append(f"{stamm}: Summe verloren bei {verloren[:5]}")
        if geaendert:
            fehler.append(f"{stamm}: {geaendert[:5]}")
        falsch = [f"{z.get('sku_id')}: {grund}" for z in zeilen
                  if (grund := unmoeglich(z))]
        if falsch:
            fehler.append(f"{stamm}: {len(falsch)} unmoeglich, {falsch[:5]}")
        if doppelte(zeilen):
            fehler.append(f"{stamm}: {doppelte(zeilen)} doppelte Zeilen")
        neu[stamm] = (spalten, zeilen)
    for meldung in fehler:
        print("ABWEICHUNG", meldung)
    if fehler and sys.argv[1:]:
        print("ABBRUCH - nichts wurde geschrieben.")
        return 1
    for stamm, (spalten, zeilen) in neu.items():
        with open(TEILE / f"{stamm}.csv", "w", newline="", encoding="utf-8") as f:
            schreiber = csv.DictWriter(f, fieldnames=spalten)
            schreiber.writeheader()
            schreiber.writerows(zeilen)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
