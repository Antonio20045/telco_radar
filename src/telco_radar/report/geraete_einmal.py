"""Einmalzahlung mit Tarif: die zweite Ansicht der Geraeteseite.

Die Einmalzahlungs-Zeilen stehen in der Tabelle
``outputs/poc-daten/tabelle-alle.csv`` (Zweig ``probe/daten-poc``):
Geraet einmalig, Finanzierung 0 Euro, Tarif ueber 24 Monate. Die
Hauptansicht („Geraet mit Tarif und Finanzierung", Raten) bleibt davon
unberuehrt; diese Ansicht zeigt die Einmalzahlung - je Geraet, Speicher,
Farbe, Tarif, mit Gesamtkosten.

Eine Zeile gilt nur, wenn ihre Bausteine aufgehen: Geraet einmalig +
Tarif x 24 Monate + Anschluss + Versand = Gesamtkosten. Der Versand
kommt aus der Zeile selbst (Gesamtkosten minus die anderen Bausteine)
und muss dem belegten Festwert je Anbieter (``config/versandkosten.yaml``)
entsprechen - sonst ist die Zeile ungueltig und faellt raus, statt mit
einer geratenen Zahl zu erscheinen. Fehlt die Tabelle ganz, gibt es
keine Zeilen und einen benannten Fehler, nie eine leere Ansicht ohne
Wort.
"""

from __future__ import annotations

import csv
import logging
import re
from collections import Counter
from pathlib import Path

from ..geraete_model import zustand_aus_feldern, zustand_aus_titel
from ..versandkosten import versand_fuer

log = logging.getLogger(__name__)

TABELLE_RELATIV = Path("outputs") / "poc-daten" / "tabelle-alle.csv"
ZAHLWEISE_EINMAL = "Einmalzahlung mit Tarif"
ZEITRAUM_MONATE = 24

KEINE_EINMALZAHLUNG = "keine Einmalzahlung mit Tarif gemessen"

_MARKEN = {
    "apple": "Apple",
    "samsung": "Samsung",
    "google": "Google",
    "xiaomi": "Xiaomi",
    "motorola": "Motorola",
    "fairphone": "Fairphone",
    "nothing": "Nothing",
    "telekom": "Telekom",
    "leica": "Leica",
    "honor": "HONOR",
    "oneplus": "OnePlus",
    "realme": "realme",
}


def tabelle_pfad(repo_wurzel) -> Path:
    """Die Tabelle, gemessen an der Wurzel des Repos."""
    return Path(repo_wurzel) / TABELLE_RELATIV


def geraetename(zeile: dict) -> str:
    """Der Geraetename einer Tabellen-Zeile, bei erneuerten Geraeten immer
    mit Zusatz: congstar nennt den Zustand nur in der Adresse
    („…/apple-iphone-15-refurbished-premium/")."""
    name = (zeile.get("geraet") or "").strip()
    nach_adresse = zustand_aus_feldern(name, zeile.get("quelle_url"))
    if name and zustand_aus_titel(name) == "neu" and nach_adresse == "refurbished":
        return f"{name} (Erneuert)"
    return name


def norm_modellname(name: str) -> str:
    """Der Vergleichsschluessel eines Geraetenamens.

    Klein, ohne Marke vorn und mit „Enterprise Edition" als „EE" -
    damit trifft „Apple iPhone 17" auf den Katalogeintrag „iPhone 17"
    und „Samsung Galaxy XCover7 Pro Enterprise Edition" auf
    „Galaxy XCover7 Pro EE". Was danach nicht gleich ist, ist ein
    anderes Angebot und wird nicht angeglichen: „iPhone 15 Erneuert" ist
    nicht „iPhone 15", „Galaxy A17 5G" ist nicht „Galaxy A17".
    """
    s = (name or "").lower()
    s = s.replace("enterprise edition", "ee")
    teile = [t for t in re.split(r"[^a-z0-9+]+", s) if t]
    while teile and teile[0] in _MARKEN:
        teile.pop(0)
    return "".join(teile)


def hersteller_von(name: str) -> str:
    """Der Hersteller aus dem ersten Wort des Geraetenamens."""
    teile = [t for t in re.split(r"[^a-z0-9+]+", (name or "").lower()) if t]
    if not teile:
        return ""
    return _MARKEN.get(teile[0], "")


def _zahl(wert) -> float | None:
    try:
        if wert is None or str(wert).strip() == "":
            return None
        return float(str(wert).strip())
    except (TypeError, ValueError):
        return None


def _speicher(zeile: dict) -> int | None:
    """Die Speicherstufe einer Tabellen-Zeile.

    Steht sie nicht in der Spalte, steht sie manchmal nur im
    Geraetenamen („Galaxy S26 FE 128 GB Enterprise Edition") - belegt,
    nicht geraten. EINE Stelle fuer Leser und Rohzaehlung, damit beide
    dieselbe Gruppenbildung zaehlen."""
    speicher = _zahl(zeile.get("speicher_gb"))
    if speicher is not None:
        return int(speicher)
    treffer = re.search(r"(\d+)\s*gb", (zeile.get("geraet") or "").lower())
    return int(treffer.group(1)) if treffer else None


def rohzaehlung(repo_wurzel) -> dict:
    """Die rohen Einmalzahlungs-Zeilen der Tabelle, unabhaengig vom Leser.

    Zaehlt jede Zeile mit ``zahlweise`` „Einmalzahlung mit Tarif“ -
    Zeilen, Gruppen (Geraet, Speicher mit demselben Namens-Fallback wie
    der Leser), je Anbieter und je Abrufdatum. Gegen diese Zaehlung
    haelt der Test den Leser: keine Zeile darf still verloren gehen,
    egal wie gross die Tabelle des Tages ist."""
    zeilen = 0
    gruppen: set[tuple] = set()
    je_anbieter: Counter = Counter()
    je_datum: Counter = Counter()
    with tabelle_pfad(repo_wurzel).open(newline="", encoding="utf-8") as handle:
        for zeile in csv.DictReader(handle):
            if (zeile.get("zahlweise") or "").strip() != ZAHLWEISE_EINMAL:
                continue
            zeilen += 1
            gruppen.add(((zeile.get("geraet") or "").strip(), _speicher(zeile)))
            je_anbieter[(zeile.get("anbieter") or "").strip()] += 1
            je_datum[(zeile.get("abgerufen_am") or "").strip()] += 1
    return {
        "zeilen": zeilen,
        "gruppen": len(gruppen),
        "je_anbieter": je_anbieter,
        "je_datum": je_datum,
    }


def _titel(geraet: str, speicher) -> str:
    """„Geraet Speicher GB" - ohne die Stufe zu verdoppeln."""
    name = (geraet or "").strip()
    if speicher:
        stufe = f"{int(speicher)} GB"
        if re.search(rf"\b{int(speicher)}\s*gb\b", name.lower()):
            return name
        return f"{name} {stufe}"
    return name


def lies_einmalzahlung(repo_wurzel) -> tuple[list[dict], str]:
    """Die Einmalzahlungs-Zeilen der Tabelle, gruppiert je (Geraet, Speicher).

    Gibt (gruppen, fehler) zurueck: ``fehler`` ist leer, wenn die Tabelle
    gelesen wurde und mindestens eine gueltige Zeile traegt; sonst nennt
    er den Grund, und die Gruppen sind leer. Eine Zeile ohne belegte
    Bausteine oder mit einem Versand, der nicht zum Festwert des
    Anbieters passt, zaehlt nicht mit und wird gezaehlt gemeldet.
    """
    pfad = tabelle_pfad(repo_wurzel)
    try:
        handle = pfad.open(newline="", encoding="utf-8")
    except OSError as exc:
        return [], (
            "Die Einmalzahlungs-Tabelle konnte nicht gelesen werden "
            f"({TABELLE_RELATIV}: {exc.strerror or exc})."
        )
    gruppen: dict[tuple, dict] = {}
    ungueltig = 0
    with handle:
        for zeile in csv.DictReader(handle):
            if (zeile.get("zahlweise") or "").strip() != ZAHLWEISE_EINMAL:
                continue
            zuzahlung = _zahl(zeile.get("geraet_zuzahlung"))
            tarif = _zahl(zeile.get("tarif_monatlich"))
            anschluss = _zahl(zeile.get("anschlusspreis"))
            gesamt = _zahl(zeile.get("gesamtkosten_eur"))
            speicher = _speicher(zeile)
            if None in (zuzahlung, tarif, anschluss, gesamt, speicher):
                ungueltig += 1
                continue
            zeitraum = _zahl(zeile.get("zeitraum_monate")) or ZEITRAUM_MONATE
            versand = round(gesamt - zuzahlung - tarif * zeitraum - anschluss, 2)
            festwert = versand_fuer(zeile.get("anbieter") or "").betrag
            if versand < 0 or (festwert is not None and versand != festwert):
                ungueltig += 1
                log.warning(
                    "Einmalzahlung verworfen (%s %s, %s): Versand %.2f, Festwert %s",
                    zeile.get("geraet"),
                    zeile.get("speicher_gb"),
                    zeile.get("tarif_name"),
                    versand,
                    festwert,
                )
                continue
            geraet = geraetename(zeile)
            schluessel = (geraet, int(speicher))
            gruppe = gruppen.get(schluessel)
            if gruppe is None:
                gruppe = {
                    "schluessel": (f"einmal:{norm_modellname(geraet)}-{int(speicher)}"),
                    "geraet": geraet,
                    "speicher": int(speicher),
                    "hersteller": hersteller_von(geraet),
                    "titel": _titel(geraet, speicher),
                    "zeilen": [],
                }
                gruppen[schluessel] = gruppe
            gruppe["zeilen"].append(
                {
                    "anbieter": (zeile.get("anbieter") or "").strip(),
                    "geraet": geraet,
                    "speicher": int(speicher),
                    "farbe": (zeile.get("farbe") or "").strip(),
                    "tarif": (zeile.get("tarif_name") or "").strip(),
                    "geraet_einmalig": zuzahlung,
                    "tarif_monatlich": tarif,
                    "anschlusspreis": anschluss,
                    "versand": versand,
                    "gesamtkosten": gesamt,
                    "zeitraum_monate": int(zeitraum),
                    "quelle_url": (zeile.get("quelle_url") or "").strip(),
                    "abgerufen_am": (zeile.get("abgerufen_am") or "").strip(),
                }
            )
    if ungueltig:
        log.warning("Einmalzahlung: %d Zeilen verworfen", ungueltig)
    if not gruppen:
        return [], (
            "Die Einmalzahlungs-Tabelle enthaelt keine gueltige Einmalzahlungs-Zeile."
        )
    for gruppe in gruppen.values():
        gruppe["zeilen"].sort(
            key=lambda z: (
                z["gesamtkosten"],
                z["anbieter"],
                z["tarif"],
                z["farbe"],
            )
        )
        erste = gruppe["zeilen"][0]
        gruppe["ab_gesamt"] = erste["gesamtkosten"]
        gruppe["ab_anbieter"] = erste["anbieter"]
        gruppe["ab_beleg"] = {
            "quelle_url": erste["quelle_url"],
            "abgerufen_am": erste["abgerufen_am"],
        }
        gruppe["anbieter"] = sorted({z["anbieter"] for z in gruppe["zeilen"]})
        gruppe["farben"] = sorted({z["farbe"] for z in gruppe["zeilen"] if z["farbe"]})
    return sorted(
        gruppen.values(), key=lambda g: (g["titel"].lower(), g["speicher"])
    ), ""
