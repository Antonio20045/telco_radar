"""Was heute fehlt, gegen den letzten Stand halten: weg oder nur nicht gelesen?

Ein Angebot ist weg, wenn der Shop heute sein Gerät und seinen Tarif zeigt, nur
nicht mehr zusammen. Alles andere kann an unserem Lesen liegen: Dann bleibt die
Zeile mit ihrem alten Datum stehen, höchstens `HOECHSTALTER_TAGE`.

Start: python -m telco_radar.preise.abgleich <anbieter>, direkt nach dem Lesen.
Exit 1: keine einzige Zeile von heute, der Anbieter gilt als nicht gelesen.
Exit 3: Der Anbieter verliert auf einen Schlag so viele Angebote, dass keinem
Wegfall geglaubt wird.
"""

from __future__ import annotations

import csv
import io
import json
import subprocess
import sys
from datetime import date

from telco_radar.geraete_model import normalisiere

from .lesen import HEUTE, ROOT, TEILE
from .zeilen import zeilen_schluessel

HOECHSTALTER_TAGE = 7
# Gemessen 11.12.2026 bis 02.01.2027: Ein Anbieter verliert an einem Tag
# unter 30 %. Am 01.01. antwortete die Telekom unvollständig: 69 %.
MASSENWEGFALL = 0.30
MASSENWEGFALL_AB_ZEILEN = 50  # darunter sagt ein Anteil nichts
EXIT_MASSENWEGFALL = 3

NICHT_GELESEN = {"blockiert", "keine_zeilen", "fehler"}
WEG = {"kein_angebot"}
AUSGANG_FELDER = (
    ("url", "quelle_url"),
    ("geraet", "geraet"),
    ("tarif_name", "tarif_name"),
    ("kundengruppe", "kundengruppe"),
    ("speicher_gb", "speicher_gb"),
    ("farbe", "farbe"),
    ("zahlweise", "zahlweise"),
    ("laufzeit_monate", "laufzeit_monate"),
)


def weiterfuehren(
    gestern: list[dict], heute: list[dict], bericht: dict, tag: str
) -> tuple[list[dict], bool]:
    """Die Zeilen von gestern, die stehen bleiben, und ob es ein Massenwegfall ist.

    `bericht` ist der Bericht des Lesers: Er nennt in `ausgaenge`, was er nicht
    lesen konnte oder was der Shop nicht mehr anbietet."""
    da = {zeilen_schluessel(z) for z in heute}
    geraete = {z["geraet"] for z in heute}
    tarife = {(z["anbieter"], z["tarif_name"]) for z in heute}
    liste_gelesen = bericht.get("modelle_gelesen") == bericht.get("modelle_soll")

    def ist_weg(zeile: dict) -> bool:
        ausgaenge = {
            a["ausgang"]
            for a in bericht.get("ausgaenge") or []
            if _gehoert_zu(a, zeile)
        }
        if ausgaenge & NICHT_GELESEN:
            return False
        if ausgaenge & WEG:
            return True
        return (zeile["anbieter"], zeile["tarif_name"]) in tarife and (
            zeile["geraet"] in geraete or liste_gelesen
        )

    fehlt = [z for z in gestern if zeilen_schluessel(z) not in da]
    # Zeigt der Shop dasselbe Angebot in anderer Farbe, ist es kein Verlust.
    andere_farbe = {_ohne_farbe(z) for z in heute}
    verlust = sum(_ohne_farbe(z) not in andere_farbe for z in fehlt)
    masse = verlust >= MASSENWEGFALL_AB_ZEILEN and verlust > MASSENWEGFALL * len(
        gestern
    )
    return [
        z for z in fehlt if (masse or not ist_weg(z)) and not _zu_alt(z, tag)
    ], masse


def _ohne_farbe(zeile: dict) -> tuple:
    return zeilen_schluessel({**zeile, "farbe": ""})


def _gehoert_zu(ausgang: dict, zeile: dict) -> bool:
    """Ein Ausgang gilt für alle Zeilen, denen er in keinem Feld widerspricht."""
    return all(
        normalisiere(str(ausgang[feld])) == normalisiere(str(zeile[spalte]))
        for feld, spalte in AUSGANG_FELDER
        if ausgang.get(feld) not in (None, "")
        and not (feld == "url" and ausgang.get("geraet"))
    )


def _zu_alt(zeile: dict, tag: str) -> bool:
    alter = date.fromisoformat(tag) - date.fromisoformat(zeile["abgerufen_am"])
    return alter.days > HOECHSTALTER_TAGE


def letzter_stand(anbieter: str) -> list[dict]:
    """Die zuletzt veröffentlichten Zeilen des Anbieters, aus git."""
    pfad = (TEILE / f"{anbieter}.csv").relative_to(ROOT).as_posix()
    text = subprocess.run(
        ["git", "show", f"HEAD:{pfad}"], cwd=ROOT, capture_output=True, check=True
    ).stdout.decode("utf-8")
    return list(csv.DictReader(io.StringIO(text)))


def main() -> int:
    """Schreibt die Datei des Anbieters neu: heutige und gebliebene Zeilen."""
    anbieter = sys.argv[1]
    datei = TEILE / f"{anbieter}.csv"
    with datei.open(newline="", encoding="utf-8") as f:
        leser = csv.DictReader(f)
        spalten = list(leser.fieldnames or [])
        # Der Telekom-Leser lässt alte Zeilen in der Datei stehen.
        heute = [z for z in leser if z["abgerufen_am"] == HEUTE]
    if not heute:
        print(f"{anbieter}: keine Zeile von heute")
        return 1
    bericht = json.loads((TEILE / f"{anbieter}.json").read_text(encoding="utf-8"))
    alte, masse = weiterfuehren(letzter_stand(anbieter), heute, bericht, HEUTE)
    with datei.open("w", newline="", encoding="utf-8") as f:
        schreiber = csv.DictWriter(f, spalten, restval="", extrasaction="ignore")
        schreiber.writeheader()
        schreiber.writerows(heute + alte)
    print(f"{anbieter}: {len(heute)} Zeilen von heute, {len(alte)} weitergeführt")
    for zeile in alte[:10]:
        print("  bleibt:", " / ".join(zeilen_schluessel(zeile)), zeile["abgerufen_am"])
    return EXIT_MASSENWEGFALL if masse else 0


if __name__ == "__main__":
    raise SystemExit(main())
