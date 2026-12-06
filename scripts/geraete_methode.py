"""Gerätepreise aller Anbieter mit einer einzigen Methode (seit 04.12.2026).

Grundsatz: Der Code kann nur öffnen, klicken und prüfen. Alles, was eine Seite
besonders macht, entscheidet die KI, immer mit denselben drei Fragen:

  A. Welche Wahlmöglichkeiten (Speicher, Tarif, Zahlweise) gibt es hier?
     Die KI darf stattdessen sagen „erst dieses Element klicken“, um mehr zu sehen.
  B. Nach einem Klick ist ein Fenster offen: welches Element führt weiter?
  C. Was kostet das, was gerade gewählt ist? (wörtliches Zitat des Kostenkastens)

Der Code prüft danach nur: Das Zitat steht im Seitentext, jeder Betrag im Zitat.
Es gibt keine Regeln für einzelne Anbieter, Knopftexte oder Seitenaufbauten; je
Anbieter ist nur die Startseite bekannt (``config/geraete_methode.yaml``).
Jeder Lauf nimmt je Anbieter die nächsten Geräte und eine täglich wechselnde
Stichprobe der Kombinationen, sodass über die Tage alles drankommt.

    PYTHONPATH=src .venv/bin/python scripts/geraete_methode.py \
        --anbieter config/geraete_methode.yaml --ziel data/state/geraete_methode
    PYTHONPATH=src .venv/bin/python scripts/geraete_methode.py \
        --start https://www.congstar.de/geraete/ --geraete 2   # ein Anbieter zur Probe
"""

from __future__ import annotations

import argparse
import hashlib
import itertools
import json
import random
import re
import sys
import time
from datetime import date, datetime
from pathlib import Path
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo

import yaml
from playwright.sync_api import Error as PlaywrightFehler
from playwright.sync_api import sync_playwright

from telco_radar.analyze import llm, llm_frei
from telco_radar.collect.eine_methode import (
    Browser,
    als_zahl,
    bericht,
    json_aus,
    liste,
    steht_da,
    waehle_geraete,
    zitat_belegt,
)
from telco_radar.collect.eine_methode_schritte import (
    SCHRITTE,
    entdecke,
    uebernommen,
    waehle,
)
from telco_radar.config import load_config

ACHSEN = ("speicher", "tarif", "zahlweise")
FELDER = {
    "geraet": "Hersteller und Modell, nur wenn wörtlich im Text",
    "speicher_gb": "gewählter Speicher in GB",
    "tarif": "gewählter Tarifname, nur wenn wörtlich im Text",
    "laufzeit_monate": "Mindestlaufzeit des Tarifs",
    "heute_eur": "heute fällige Zahlung für das Gerät (Anzahlung oder Kaufpreis)",
    "anschluss_eur": "einmaliger Anschluss-/Bereitstellungspreis",
    "rate_eur": "monatliche Geräterate",
    "raten": "Zahl der Raten",
    "schlussrate_eur": "letzte Rate, falls abweichend",
    "tarif_eur": "regulärer Monatspreis des Tarifs",
    "monat_gesamt_eur": "Monatspreis Gerät und Tarif zusammen, nur wenn nur so genannt",
}
ZAHLEN = [f for f in FELDER if f not in ("geraet", "tarif")]


class Ki:
    """Ein Modell, Zwischenspeicher je Frage, Taktung, Messung jedes Aufrufs."""

    def __init__(self, modell: str | None, ablage: Path, rpm: float) -> None:
        s = load_config(Path(".")).settings
        kette, _ = llm_frei.einrichten(s, llm.set_model_chain, s["model"])
        self.modell = modell or kette
        self.ablage, self.rpm, self.zuletzt, self.messung = ablage, rpm, 0.0, []
        self.cache: dict = json.loads(ablage.read_text()) if ablage.exists() else {}

    def frage(self, aufgabe: str, inhalt: str, max_tokens: int = 1000) -> object:
        schluessel = hashlib.sha256((aufgabe + inhalt).encode()).hexdigest()
        if schluessel not in self.cache:
            time.sleep(max(0.0, 60 / self.rpm - (time.time() - self.zuletzt)))
            beginn = self.zuletzt = time.time()
            text = self.mit_geduld(
                aufgabe + " Antworte nur mit JSON.", inhalt, max_tokens
            )
            self.messung.append((len(aufgabe + inhalt) // 3, time.time() - beginn))
            self.cache[schluessel] = text
            self.ablage.write_text(json.dumps(self.cache, ensure_ascii=False))
        return json_aus(self.cache[schluessel])

    def mit_geduld(self, aufgabe: str, inhalt: str, max_tokens: int) -> str:
        """Ist die KI besetzt oder antwortet leer, wird gewartet und erneut gefragt,
        statt den ganzen Anbieter abzubrechen."""
        for versuch in range(KI_VERSUCHE):
            try:
                return llm.complete(aufgabe, inhalt, self.modell, max_tokens)
            except (RuntimeError, ValueError) as fehler:
                if versuch == KI_VERSUCHE - 1:
                    raise
                print(f"  KI besetzt ({type(fehler).__name__}), warte {KI_PAUSE} s")
                time.sleep(KI_PAUSE)
        raise RuntimeError("unerreichbar")


KI_VERSUCHE = 4
KI_PAUSE = 90


def hat_preis(werte: dict) -> bool:
    """Belegt zählt nur, wenn mindestens ein Betrag gelesen wurde."""
    return any(als_zahl(werte.get(f)) is not None for f in ZAHLEN if f.endswith("_eur"))


def schreibe(pfad: Path, text: str) -> None:
    """Erst in eine Nebendatei, dann umbenennen: ein Abbruch hinterlässt nie
    eine halbe Datei."""
    neben = pfad.with_suffix(pfad.suffix + ".neu")
    neben.write_text(text)
    neben.replace(pfad)


def heute() -> date:
    """Heutiges Datum in Berlin; danach heißen die Datenordner."""
    return datetime.now(ZoneInfo("Europe/Berlin")).date()


def achsen(b: Browser, ki: Ki) -> dict[str, list[dict]]:
    """Frage A: Wahlmöglichkeiten. Jede Option ist ein Weg aus Klicks und ihr Text.
    Nennt die KI ein Element, nach dessen Klick eine Wahl erst sichtbar wird, wird
    es geklickt und Frage A für das Neue gestellt (höchstens SCHRITTE mal)."""
    gefunden: dict[str, list[dict]] = {}
    weg: list[dict] = []
    for _ in range(SCHRITTE):
        elemente = b.elemente(b.fenster())
        antwort = ki.frage(
            "Elemente einer Smartphone-Produktseite (Nummer: Text). Antworte "
            '{"speicher": [Nummern], "tarif": [Nummern], "zahlweise": [Nummern], '
            '"erst_klicken": Nummer|null}. Nur Elemente, die eine Wahl sind; '
            "zahlweise = Einmalkauf oder Ratenpläne; tarif = einzelne Tarife, keine "
            "Reiter oder Filter, die nur die angezeigte Liste umschalten (etwa "
            "Tarifgruppen); Kundenart (Neu- oder "
            "Bestandskunde) ist keine Wahl. Ist eine Wahl erst nach einem "
            "Klick sichtbar (etwa „Tarif ändern“), nenne dieses Element in "
            "erst_klicken.",
            liste(elemente),
            600,
        )
        if not isinstance(antwort, dict):
            break
        for a in ACHSEN:
            optionen: dict[str, dict] = {}
            for n in antwort.get(a) or []:
                if isinstance(n, int) and 0 <= n < len(elemente):
                    optionen.setdefault(
                        elemente[n]["text"],
                        {"weg": [*weg, elemente[n]], "text": elemente[n]["text"]},
                    )
            if len(optionen) >= 2 and a not in gefunden:
                gefunden[a] = list(optionen.values())
        nr = antwort.get("erst_klicken")
        if not isinstance(nr, int) or not 0 <= nr < len(elemente):
            break
        vorher = urlsplit(b.seite.url).path
        b.klicke(elemente[nr])
        if urlsplit(b.seite.url).path != vorher:
            print(f"  „{elemente[nr]['text'][:40]}“ verlässt die Geräteseite")
            break
        weg = [*weg, elemente[nr]]
    return gefunden


def waehle_option(b: Browser, ki: Ki, option: dict) -> bool:
    """Klickt den Weg einer Option; danach führt Frage B durch offene Fenster."""
    return all(b.klicke(p) for p in option["weg"]) and waehle(b, ki, option["text"])


def lies(b: Browser, ki: Ki) -> dict:
    """Frage C. Die KI zitiert den Kostenkasten des gewählten Angebots wörtlich;
    geprüft wird nur: das Zitat steht im Seitentext, jede Zahl steht im Zitat.
    So zählen Preise anderer Tarife oder Varianten auf derselben Seite nicht."""
    text = b.preistext()
    markiert = [e["text"] for e in b.elemente() if e["markiert"]][:20]
    antwort = ki.frage(
        "Seitentext eines Handyshops. Lies das Angebot, das gerade gewählt ist "
        "(markierte Elemente; andere Optionen im Text sind nicht gewählt). Felder: "
        + json.dumps(FELDER, ensure_ascii=False)
        + ". Zusätzlich Feld kasten: der wörtlich kopierte Textausschnitt mit den "
        "Kosten des gewählten Angebots (Zusammenfassung). Alle Zahlen nur aus "
        "diesem Ausschnitt. Beträge als Zahl, Fehlendes null, nichts erfinden.",
        f"Markiert: {markiert}\n\n{text}",
        800,
    )
    werte = antwort if isinstance(antwort, dict) else {}
    kasten = str(werte.get("kasten") or "")
    seite = " ".join(b.seite.inner_text("body").split())
    falsch = [] if zitat_belegt(kasten, seite) else ["kasten"]
    quelle = kasten + "\n" + "\n".join(markiert)
    falsch += [
        f
        for f in ZAHLEN
        if f.endswith("_eur")
        and als_zahl(werte.get(f))
        and not steht_da(werte[f], quelle)
    ]
    return {
        "werte": werte,
        "nicht_belegt": falsch,
        "belegt": hat_preis(werte) and not falsch,
    }


KASTEN_JS = """kasten => {
  const norm = t => (t || "").replace(/\\s+/g, " ").trim();
  const w = norm(kasten).split(" ");
  const kopf = w.slice(0, 4).join(" "), fuss = w.slice(-4).join(" ");
  let best = null, laenge = 1e9;
  for (const e of document.body.querySelectorAll("*")) {
    const t = norm(e.innerText);
    if (t.length < laenge && t.includes(kopf) && t.includes(fuss)) {
      best = e; laenge = t.length;
    }
  }
  if (!best || laenge > 3 * norm(kasten).length + 200) return null;
  const pfad = [];
  for (let e = best; e && e !== document.body; e = e.parentElement) {
    let i = 1;
    for (let s = e.previousElementSibling; s; s = s.previousElementSibling)
      if (s.tagName === e.tagName) i++;
    pfad.unshift(e.tagName.toLowerCase() + ":nth-of-type(" + i + ")");
  }
  return "body > " + pfad.join(" > ");
}"""
GRUPPE = 10


def kasten_finden(b: Browser, kasten: str) -> str | None:
    """Ort des Kostenkastens auf der Seite, nachdem die KI ihn einmal zitiert hat."""
    try:
        return b.seite.evaluate(KASTEN_JS, kasten) if kasten else None
    except PlaywrightFehler:
        return None


def kasten_lesen(b: Browser, pfad: str) -> str:
    """Text des Kostenkastens an seinem Ort; leer, wenn er dort nicht mehr ist."""
    try:
        knoten = b.seite.query_selector(pfad)
        return " ".join(knoten.inner_text().split()) if knoten else ""
    except PlaywrightFehler:
        return ""


def zuordnen(ki: Ki, offen: list[dict]) -> None:
    """Eine KI-Frage für bis zu GRUPPE Kostenkästen eines Geräts. Belegt ist ein
    Wert nur, wenn jede Zahl im Kasten oder in den gewählten Optionen steht."""
    for i in range(0, len(offen), GRUPPE):
        teil = offen[i : i + GRUPPE]
        antwort = ki.frage(
            "Kostenkästen eines Handyshops, je einer pro gewählter Kombination "
            "(Nummer, gewählte Optionen, Kastentext). Antworte mit einer Liste, "
            "je Kasten ein Objekt mit den Feldern "
            + json.dumps(FELDER, ensure_ascii=False)
            + ". Zahlen nur aus dem jeweiligen Kasten oder den gewählten Optionen. "
            "Beträge als Zahl, Fehlendes null, nichts erfinden.",
            "\n\n".join(
                f"{n}: gewählt {x['gewaehlt']}\n{x['werte']['kasten']}"
                for n, x in enumerate(teil)
            ),
            300 * len(teil) + 300,
        )
        liste_ = antwort if isinstance(antwort, list) else []
        for x, werte in zip(teil, liste_ + [None] * len(teil), strict=False):
            werte = werte if isinstance(werte, dict) else {}
            quelle = x["werte"]["kasten"] + "\n" + "\n".join(x["gewaehlt"])
            falsch = [
                f
                for f in ZAHLEN
                if f.endswith("_eur")
                and als_zahl(werte.get(f))
                and not steht_da(werte[f], quelle)
            ]
            x["werte"] = {**werte, "kasten": x["werte"]["kasten"]}
            x["nicht_belegt"] = falsch
            x["belegt"] = hat_preis(werte) and not falsch


def geraet(
    b: Browser, ki: Ki, url: str, aus: Path, grenze: int, tag: int, ende: float
) -> dict:
    print(f"Gerät: {url}")
    if not b.oeffne(url):
        return {"url": url, "soll": 0, "kombinationen": [], "fehler": "nicht geladen"}
    gefunden = achsen(b, ki)
    alle = list(itertools.product(*gefunden.values())) or [()]
    print("  Wahl: " + ", ".join(f"{a} {len(v)}" for a, v in gefunden.items()))
    ergebnis = {
        "url": url,
        "soll": len(alle),
        "achsen": {a: [o["text"] for o in v] for a, v in gefunden.items()},
        "kombinationen": [],
    }
    zufall = random.Random(f"{tag}{url}")
    auswahl = sorted(zufall.sample(range(len(alle)), min(grenze, len(alle))))
    pfad: str | None = None
    offen: list[dict] = []
    gesehen: set[str] = set()
    for nr, kombi in enumerate(alle[i] for i in auswahl):
        if time.time() > ende:
            print("  Zeit für diesen Anbieter um")
            break
        if not b.oeffne(url):
            break
        reihe = sorted(kombi, key=lambda o: -len(o["weg"]))
        ok = all(waehle_option(b, ki, o) for o in reihe) and uebernommen(b, kombi)
        bild = aus / f"{hashlib.md5(f'{url}{nr}'.encode()).hexdigest()[:10]}.png"
        b.seite.screenshot(path=str(bild))
        gewaehlt = [o["text"] for o in kombi]
        text = kasten_lesen(b, pfad) if ok and pfad else ""
        if text in gesehen:
            text = ""
        gesehen.add(text)
        if text:
            x = {"werte": {"kasten": text}, "nicht_belegt": [], "belegt": False}
            offen.append(x)
        elif ok:
            x = lies(b, ki)
            if x["belegt"] and not pfad:
                pfad = kasten_finden(b, str(x["werte"].get("kasten") or ""))
        else:
            x = {"werte": {}, "nicht_belegt": [], "belegt": False}
        x.update(geklickt=ok, bild=bild.name, gewaehlt=gewaehlt)
        ergebnis["kombinationen"].append(x)
        print(f"  {nr}: geklickt={ok} belegt={x['belegt']} {x['werte']}")
    if offen:
        zuordnen(ki, offen)
        print(
            f"  Kasten vom Code gelesen: {len(offen)}, davon belegt "
            f"{sum(x['belegt'] for x in offen)}"
        )
    return ergebnis


FEHLER = (
    PlaywrightFehler,
    llm.LLMAnfrageZuGross,
    OSError,
    RuntimeError,
    ValueError,
    KeyError,
    TypeError,
)


def ein_anbieter(pw, ki: Ki, name: str, start: str, args, aus: Path, sichern) -> dict:
    """Ein Anbieter. Nach jedem Gerät wird der Stand gesichert; ein Fehler bei
    einem Gerät kostet nur dieses Gerät, nicht die schon gelesenen Preise."""
    tag = heute().toordinal()
    lauf: dict = {
        "anbieter": name,
        "start": start,
        "datum": heute().isoformat(),
        "modell": ki.modell,
        "geraete_gefunden": 0,
        "geraete": [],
    }
    b = Browser(pw, start, args.sichtbar)
    try:
        alle = entdecke(b, ki, start)
        lauf["geraete_gefunden"] = len(alle)
        b.seite.screenshot(path=str(aus / "start.png"))
        teil, teile = (int(x) for x in args.teil.split("/"))
        urls = waehle_geraete(alle[teil::teile], args.geraete, tag)
        ende = time.time() + args.minuten * 60
        for u in urls:
            if time.time() > ende:
                break
            try:
                lauf["geraete"].append(geraet(b, ki, u, aus, args.kombis, tag, ende))
            except FEHLER as fehler:
                print(f"  Gerät abgebrochen: {type(fehler).__name__}: {fehler}"[:300])
                lauf["geraete"].append(
                    {
                        "url": u,
                        "soll": 0,
                        "kombinationen": [],
                        "fehler": str(fehler)[:300],
                    }
                )
            sichern(lauf)
    finally:
        b.browser.close()
    return lauf


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--start", help="Übersichtsseite der Smartphones (ein Anbieter)")
    ap.add_argument("--anbieter", help="YAML mit Anbietern und Startseiten")
    ap.add_argument("--nur", nargs="*", help="nur diese Anbieter aus --anbieter")
    ap.add_argument(
        "--geraete", type=int, default=2, help="Geräte je Anbieter und Lauf"
    )
    ap.add_argument("--kombis", type=int, default=12, help="höchstens je Gerät")
    ap.add_argument("--modell", default=None)
    ap.add_argument("--rpm", type=float, default=10, help="KI-Aufrufe je Minute")
    ap.add_argument("--aus", default="outputs/geraete_methode", help="Bilder, Bericht")
    ap.add_argument(
        "--ziel", help="Ordner für die Ergebnisdaten (eine Datei je Anbieter)"
    )
    ap.add_argument("--minuten", type=float, default=30, help="Zeit je Anbieter")
    ap.add_argument("--teil", default="0/1", help="i/n: nur jedes n-te Gerät ab i")
    ap.add_argument("--sichtbar", action="store_true")
    args = ap.parse_args()
    if args.anbieter:
        liste_ = yaml.safe_load(Path(args.anbieter).read_text())["anbieter"]
        ziele = [(a["name"], a["start"]) for a in liste_ if a.get("start")]
        if args.nur:
            ziele = [z for z in ziele if z[0] in args.nur]
    elif args.start:
        ziele = [(urlsplit(args.start).netloc, args.start)]
    else:
        ap.error("--start oder --anbieter angeben")
    beginn = time.time()
    laeufe = []
    with sync_playwright() as pw:
        for name, start in ziele:
            aus = Path(args.aus) / urlsplit(start).netloc
            aus.mkdir(parents=True, exist_ok=True)
            ki = Ki(args.modell, aus / "ki_cache.json", args.rpm)
            print(f"=== {name}: {start}")

            def sichern(lauf: dict, aus: Path = aus, name: str = name) -> None:
                schreibe(
                    aus / "ergebnis.json",
                    json.dumps(lauf, ensure_ascii=False, indent=1),
                )
                if args.ziel:
                    ordner = Path(args.ziel) / lauf["datum"]
                    ordner.mkdir(parents=True, exist_ok=True)
                    slug = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")
                    schreibe(
                        ordner / f"{slug}.json",
                        json.dumps(lauf, ensure_ascii=False, indent=1) + "\n",
                    )

            try:
                lauf = ein_anbieter(pw, ki, name, start, args, aus, sichern)
            except FEHLER as fehler:
                print(
                    f"  Anbieter abgebrochen: {type(fehler).__name__}: {fehler}"[:300]
                )
                lauf = {
                    "anbieter": name,
                    "start": start,
                    "geraete": [],
                    "datum": heute().isoformat(),
                    "fehler": str(fehler)[:300],
                }
            sichern(lauf)
            text = bericht(lauf["geraete"], ki, time.time() - beginn)
            (aus / "bericht.md").write_text(text)
            print("\n" + text)
            laeufe.append(lauf)
    return 0 if any(lauf["geraete"] for lauf in laeufe) else 1


if __name__ == "__main__":
    sys.exit(main())
