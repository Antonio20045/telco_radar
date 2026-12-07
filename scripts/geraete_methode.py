"""Gerätepreise aller Anbieter mit einer einzigen Methode (seit 04.12.2026).

Grundsatz: Der Code kann nur öffnen, klicken und prüfen. Alles, was eine Seite
besonders macht, entscheidet die KI, immer mit denselben drei Fragen:

  A. Welche Wahlmöglichkeiten (Speicher, Tarif, Zahlweise) gibt es hier?
     Die KI darf stattdessen sagen „erst dieses Element klicken“, um mehr zu sehen;
     führt das auf eine andere Seite des Shops, ist das eine neue Stufe.
  B. Nach einem Klick ist ein Fenster offen: welches Element führt weiter?
  C. Was kostet das, was gerade gewählt ist? (wörtliches Zitat des Kostenkastens)

Der Code prüft danach nur: Das Zitat steht im Seitentext, jeder Betrag im Zitat.
Es gibt keine Regeln für einzelne Anbieter, Knopftexte oder Seitenaufbauten; je
Anbieter ist nur die Startseite bekannt (``config/geraete_methode.yaml``).

Große Anbieter laufen in Teilen: ``--erkennen`` schreibt einmal die Geräteliste,
jeder Teil liest sie mit ``--liste`` und nimmt ``liste[teil::teile]`` (disjunkt).
Ein Gerät mit KI-Ausfall kommt ans Ende der Warteschlange des Jobs und wird
frühestens nach ``KI_RUHE_S`` erneut versucht, höchstens ``KI_RUNDEN`` mal.
``--minuten`` zählt ab Prozessstart; vor jeder KI-Frage wird es geprüft, nach
jeder Kombination gesichert, und ein SIGTERM (``timeout``) sichert noch einmal.

    PYTHONPATH=src .venv/bin/python scripts/geraete_methode.py \
        --anbieter config/geraete_methode.yaml --ziel data/state/geraete_methode
    PYTHONPATH=src .venv/bin/python scripts/geraete_methode.py \
        --start https://www.congstar.de/geraete/ --geraete 2   # ein Anbieter zur Probe
"""

from __future__ import annotations

import argparse
import contextlib
import json
import os
import re
import signal
import sys
import time
from collections import deque
from datetime import UTC, date, datetime
from pathlib import Path
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo

import yaml
from playwright.sync_api import Error as PlaywrightFehler
from playwright.sync_api import sync_playwright

from telco_radar.analyze import llm
from telco_radar.analyze.geraete_ki import KI_BUDGET_S, Ki, ZeitUm
from telco_radar.collect.eine_methode import (
    KI_AUSFALL,
    Browser,
    bericht,
    waehle_geraete,
)
from telco_radar.collect.eine_methode_geraet import geraet
from telco_radar.collect.eine_methode_schritte import entdecke
from telco_radar.config import load_config

KONFIG = Path("config/geraete_methode.yaml")
KI_RUNDEN = 3
KI_RUHE_S = 180.0
KEINE_GERAETE = "keine Geräteseite gefunden"
FEHLER = (
    PlaywrightFehler,
    llm.LLMAnfrageZuGross,
    OSError,
    RuntimeError,
    ValueError,
    KeyError,
    TypeError,
)


class Abbruch(Exception):
    """SIGTERM (etwa von ``timeout``): Stand sichern und beenden."""


def _abbrechen(signum: int, _rahmen: object) -> None:
    raise Abbruch(f"Signal {signum}")


def schreibe(pfad: Path, text: str) -> None:
    """Erst in eine Nebendatei, dann umbenennen: ein Abbruch hinterlässt nie
    eine halbe Datei."""
    neben = pfad.with_suffix(pfad.suffix + ".neu")
    neben.write_text(text)
    neben.replace(pfad)


def heute() -> date:
    """Heutiges Datum in Berlin; danach heißen die Datenordner."""
    return datetime.now(ZoneInfo("Europe/Berlin")).date()


def kette(konfig: dict, modell: str | None) -> list[dict]:
    """Startmodell des Jobs, dann derselbe Kimi über die anderen Schlüssel aus
    ``ki.schluessel`` als Ersatz (nur wenn der eigene unbrauchbar ist), danach
    die Ausweich-Glieder aus der Konfiguration."""
    ki = konfig.get("ki") or {}
    start = modell or ki["modell"]
    eigener, _, name = start.partition(":")
    ersatz = []
    if name == ki["modell"].partition(":")[2]:
        ersatz = [
            {"modell": f"{s}:{name}", "ersatz": True}
            for s in ki.get("schluessel") or []
            if s != eigener
        ]
    return [{"modell": start}, *ersatz] + [
        g for g in ki.get("ausweich") or [] if g["modell"] != start
    ]


def geraeteliste(b: Browser, ki: Ki, eintrag: dict, args) -> tuple[list[str], str]:
    """Geräteseiten des Anbieters und, wenn keine, der Grund (benannte Lücke).
    Mit ``--liste`` aus der Datei des Erkennungsschritts, sonst Schritt 1."""
    luecke = eintrag.get("luecke") or KEINE_GERAETE
    if not args.liste:
        alle = entdecke(b, ki, eintrag["start"])
        return alle, "" if alle else luecke
    daten = json.loads(Path(args.liste).read_text())
    if daten.get("anbieter") != eintrag["name"]:
        raise ValueError(f"Geräteliste gehört zu {daten.get('anbieter')!r}")
    if daten.get("fehler"):
        raise RuntimeError(f"Erkennung gescheitert: {daten['fehler']}")
    alle = list(daten.get("geraete") or [])
    return alle, "" if alle else daten.get("luecke") or luecke


Erledigt = dict[str, dict[tuple[str, ...], str]]


def lies_erledigt(pfad: str | None) -> Erledigt:
    """``--erledigt``: je Geräte-URL die schon belegten Kombinationen als Paare
    [gewählte Texte, Kostenkasten] (vom Restlauf-Plan); sie werden nicht geklickt."""
    if not pfad:
        return {}
    daten = json.loads(Path(pfad).read_text())
    return {
        url: {tuple(gewaehlt): kasten for gewaehlt, kasten in paare}
        for url, paare in daten.items()
    }


def ein_anbieter(
    pw,
    ki: Ki,
    eintrag: dict,
    args,
    aus: Path,
    sichern,
    erledigt: Erledigt | None = None,
) -> dict:
    """Ein Anbieter. Gesichert wird nach jeder Kombination und am Ende, auch bei
    Zeitende, Fehler oder SIGTERM; ein Fehler bei einem Gerät kostet nur dieses."""
    erledigt = erledigt or {}
    lauf: dict = {
        "anbieter": eintrag["name"],
        "start": eintrag["start"],
        "datum": heute().isoformat(),
        "teil": args.teil,
        "modell": ki.modell,
        "geraete_gefunden": 0,
        "geraete": [],
    }
    b: Browser | None = None
    try:
        b = Browser(pw, eintrag["start"], args.sichtbar, uhr=lambda: datetime.now(UTC))
        alle, luecke = geraeteliste(b, ki, eintrag, args)
        lauf["geraete_gefunden"] = len(alle)
        if luecke:
            lauf["luecke"] = luecke
        with contextlib.suppress(PlaywrightFehler):
            b.seite.screenshot(path=str(aus / "start.png"))
        teil, teile = (int(x) for x in args.teil.split("/"))
        geraete_reihe(
            b,
            ki,
            lauf,
            waehle_geraete(alle[teil::teile], args.geraete, heute().toordinal()),
            args,
            aus,
            sichern,
            erledigt,
        )
    except (ZeitUm, Abbruch) as halt:
        print(f"  Ende: {halt}; Stand gesichert")
        lauf["abbruch"] = str(halt)
        if isinstance(halt, Abbruch):
            raise
    except FEHLER as fehler:
        print(f"  Anbieter abgebrochen: {type(fehler).__name__}: {fehler}"[:300])
        lauf["fehler"] = str(fehler)[:300]
    finally:
        lauf["ki"] = ki.stand()
        sichern(lauf)
        if b is not None:
            with contextlib.suppress(PlaywrightFehler):
                b.browser.close()
    return lauf


def geraete_reihe(
    b: Browser,
    ki: Ki,
    lauf: dict,
    urls: list[str],
    args,
    aus: Path,
    sichern,
    erledigt: Erledigt,
) -> None:
    """Die Geräte des Jobs der Reihe nach. Ein Gerät mit KI-Ausfall kommt ans
    Ende und wird nach einer Pause erneut versucht (höchstens KI_RUNDEN mal),
    solange Zeit ist; schon gelesene Kombinationen bleiben dabei stehen."""
    tag = heute().toordinal()
    reihe: deque[tuple[str, float]] = deque((u, 0.0) for u in urls)
    ergebnisse: dict[str, dict] = {}
    runden: dict[str, int] = {}
    while reihe:
        u, ab = reihe.popleft()
        if time.monotonic() > ki.ende:
            lauf["abbruch"] = "Zeit um"
            break
        warte = min(ab, ki.ende) - time.monotonic()
        if warte > 0:
            time.sleep(warte)
        ergebnis = ergebnisse.get(u)
        if ergebnis is None:
            ergebnis = {"url": u, "soll": 0, "kombinationen": []}
            ergebnisse[u] = ergebnis
            lauf["geraete"].append(ergebnis)
        try:
            geraet(
                b,
                ki,
                ergebnis,
                aus,
                args.kombis,
                tag,
                ki.ende,
                lambda: sichern(lauf),
                erledigt=erledigt.get(u),
            )
        except llm.LLMModelUnavailable:
            raise
        except FEHLER as fehler:
            print(f"  Gerät abgebrochen: {type(fehler).__name__}: {fehler}"[:300])
            ergebnis["fehler"] = str(fehler)[:300]
        if ergebnis.get("fehler") == KI_AUSFALL and runden.get(u, 0) < KI_RUNDEN:
            runden[u] = runden.get(u, 0) + 1
            ergebnis["ki_runden"] = runden[u]
            print(f"  KI-Ausfall: {u} später erneut ({runden[u]}/{KI_RUNDEN})")
            reihe.append((u, time.monotonic() + KI_RUHE_S))
        sichern(lauf)


def erkennen(pw, ki: Ki, eintrag: dict, args, ziel: Path) -> int:
    """Nur Schritt 1: schreibt die Geräteliste eines Anbieters für alle Teile."""
    daten: dict = {
        "anbieter": eintrag["name"],
        "start": eintrag["start"],
        "datum": heute().isoformat(),
        "geraete": [],
    }
    b: Browser | None = None
    try:
        b = Browser(pw, eintrag["start"], args.sichtbar, uhr=lambda: datetime.now(UTC))
        daten["geraete"], luecke = geraeteliste(b, ki, eintrag, args)
        if luecke:
            daten["luecke"] = luecke
    except (ZeitUm, Abbruch, *FEHLER) as fehler:
        daten["fehler"] = f"{type(fehler).__name__}: {fehler}"[:300]
    finally:
        daten["ki"] = ki.stand()
        ziel.parent.mkdir(parents=True, exist_ok=True)
        schreibe(ziel, json.dumps(daten, ensure_ascii=False, indent=1) + "\n")
        if b is not None:
            with contextlib.suppress(PlaywrightFehler):
                b.browser.close()
    print(f"Erkennung {eintrag['name']}: {len(daten['geraete'])} Geräte")
    return 0 if daten["geraete"] else 1


def _argumente() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    ap.add_argument("--start", help="Übersichtsseite der Smartphones (ein Anbieter)")
    ap.add_argument("--anbieter", help="YAML mit Anbietern und Startseiten")
    ap.add_argument("--nur", nargs="*", help="nur diese Anbieter aus --anbieter")
    ap.add_argument("--geraete", type=int, default=2, help="Geräte je Anbieter")
    ap.add_argument("--kombis", type=int, default=12, help="höchstens je Gerät")
    ap.add_argument("--modell", default=None, help="Startmodell der Kette")
    ap.add_argument("--rpm", type=float, default=10, help="KI-Aufrufe je Minute")
    ap.add_argument("--aus", default="outputs/geraete_methode", help="Bilder, Bericht")
    ap.add_argument("--ziel", help="Ordner für die Ergebnisdaten")
    ap.add_argument("--minuten", type=float, default=30, help="Zeit ab Prozessstart")
    ap.add_argument("--teil", default="0/1", help="i/n: nur jedes n-te Gerät ab i")
    ap.add_argument("--erkennen", help="nur Schritt 1, Geräteliste in diese Datei")
    ap.add_argument("--liste", help="Geräteliste aus --erkennen statt Schritt 1")
    ap.add_argument("--erledigt", help="JSON: je URL schon belegte Kombinationen")
    ap.add_argument("--sichtbar", action="store_true")
    return ap


def main() -> int:
    ende = time.monotonic()
    ap = _argumente()
    args = ap.parse_args()
    ende += args.minuten * 60
    signal.signal(signal.SIGTERM, _abbrechen)
    os.environ.setdefault("LLM_CALL_BUDGET", str(KI_BUDGET_S))
    konfig = yaml.safe_load(Path(args.anbieter or KONFIG).read_text())
    if args.anbieter:
        ziele = [a for a in konfig["anbieter"] if a.get("start")]
        if args.nur:
            ziele = [z for z in ziele if z["name"] in args.nur]
    elif args.start:
        ziele = [{"name": urlsplit(args.start).netloc, "start": args.start}]
    else:
        ap.error("--start oder --anbieter angeben")
    if (args.erkennen or args.liste) and len(ziele) != 1:
        ap.error("--erkennen und --liste gelten für genau einen Anbieter")
    settings = load_config(Path(".")).settings
    erledigt = lies_erledigt(args.erledigt)
    laeufe = []
    with sync_playwright() as pw:
        for eintrag in ziele:
            name = eintrag["name"]
            aus = Path(args.aus) / urlsplit(eintrag["start"]).netloc
            aus.mkdir(parents=True, exist_ok=True)
            ablage = aus / "ki_cache.json"
            ki = Ki(kette(konfig, args.modell), settings, ablage, args.rpm, ende)
            print(f"=== {name}: {eintrag['start']} (Kette {ki.stand()['kette']})")
            if args.erkennen:
                return erkennen(pw, ki, eintrag, args, Path(args.erkennen))

            def sichern(lauf: dict, aus: Path = aus, name: str = name) -> None:
                text = json.dumps(lauf, ensure_ascii=False, indent=1)
                schreibe(aus / "ergebnis.json", text)
                if args.ziel:
                    ordner = Path(args.ziel) / lauf["datum"]
                    ordner.mkdir(parents=True, exist_ok=True)
                    slug = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")
                    teil, teile = args.teil.split("/")
                    slug += f"-teil-{teil}" if int(teile) > 1 else ""
                    schreibe(ordner / f"{slug}.json", text + "\n")

            try:
                lauf = ein_anbieter(pw, ki, eintrag, args, aus, sichern, erledigt)
            except Abbruch:
                print("SIGTERM: Stand gesichert, Ende")
                return 0
            dauer = args.minuten * 60 - ki.rest()
            text = bericht(lauf["geraete"], ki, dauer)
            (aus / "bericht.md").write_text(text)
            print("\n" + text)
            laeufe.append(lauf)
    return 0 if any(lauf["geraete"] for lauf in laeufe) else 1


if __name__ == "__main__":
    sys.exit(main())
