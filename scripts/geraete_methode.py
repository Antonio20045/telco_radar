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
import contextlib
import hashlib
import itertools
import json
import random
import re
import sys
import time
from datetime import datetime
from pathlib import Path
from urllib.parse import urlsplit
from urllib.robotparser import RobotFileParser
from zoneinfo import ZoneInfo

import yaml
from playwright.sync_api import Error as PlaywrightFehler
from playwright.sync_api import sync_playwright

from telco_radar.analyze import llm, llm_frei
from telco_radar.collect.geraete.klickproben import einwilligungsknopf
from telco_radar.config import load_config

KENNUNG = "TelcoRadar/1.0 (Wettbewerbsbeobachtung; ehrlicher Browser)"
PAUSE_S = 2.0  # Abstand zwischen zwei Seitenaufrufen
ELEMENTE = 150  # höchstens so viele Elemente gehen in eine Frage
TEXT = 3000  # Zeichen Preistext je Frage
SCHRITTE = 3  # höchstens so viele Fenster-Schritte nach einem Klick
DIALOG = "[role=dialog]:visible, [aria-modal=true]:visible"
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
    "rueckgabe_rabatt_eur": "Rabatt nur bei Rückgabe eines Altgeräts",
}
ZAHLEN = [f for f in FELDER if f not in ("geraet", "tarif")]

# Sichtbare, bedienbare Elemente unter einer Wurzel, mit eindeutigem Pfad.
_ELEMENTE_JS = r"""
(wurzel) => {
  const sichtbar = (e) => {
    const r = e.getBoundingClientRect();
    return r.width > 0 && r.height > 0 && getComputedStyle(e).visibility !== "hidden";
  };
  // Bei verschachtelten Fenstern das äußerste nehmen, damit der Fußbereich dabei ist
  const kandidaten = wurzel
    ? [...document.querySelectorAll(wurzel)].filter(sichtbar) : [document.body];
  const root = kandidaten.find(
    (e) => !kandidaten.some((o) => o !== e && o.contains(e)));
  if (!root) return [];
  const pfad = (e) => {
    const t = [];
    for (let k = e; k && k !== document.body; k = k.parentElement) {
      // Zufalls-ids (Ziffern, react, ":") wechseln beim Neuladen: nicht nutzen
      if (k.id && !/\d{3}|react|:/i.test(k.id)
          && document.querySelectorAll("#" + CSS.escape(k.id)).length === 1) {
        t.unshift("#" + CSS.escape(k.id)); return t.join(" > ");
      }
      let n = 1;
      for (let s = k.previousElementSibling; s; s = s.previousElementSibling)
        if (s.tagName === k.tagName) n++;
      t.unshift(k.tagName.toLowerCase() + ":nth-of-type(" + n + ")");
    }
    return "body > " + t.join(" > ");
  };
  // Text des nächsten Vorfahren mit Text, für Eingaben ohne eigene Beschriftung
  const umgebung = (e) => {
    for (let k = e.parentElement, i = 0; k && i < 4; k = k.parentElement, i++)
      if ((k.innerText || "").trim()) return k.innerText;
    return "";
  };
  const sel = "button, a[href], input[type=radio], label, select, [role=button], "
    + "[role=radio], [role=tab], [role=option], [aria-pressed], [aria-checked]";
  return [...root.querySelectorAll(sel)]
    .filter((e) => sichtbar(e) && !e.disabled).map((e) => ({
    text: (e.innerText || (e.labels && e.labels[0] && e.labels[0].innerText)
      || e.getAttribute("aria-label")
      || umgebung(e) || e.value || "")
      .replace(/[\s­]+/g, " ").trim().slice(0, 80),
    markiert: e.checked === true || ["aria-pressed", "aria-checked", "aria-selected"]
      .some((a) => e.getAttribute(a) === "true"),
    pfad: pfad(e),
  })).filter((e) => e.text);
}
"""


class Ki:
    """Ein Modell, Zwischenspeicher je Frage, Taktung, Messung jedes Aufrufs."""

    def __init__(self, modell: str | None, ablage: Path, rpm: float) -> None:
        if modell:
            self.modell = modell
        else:
            s = load_config(Path(".")).settings
            self.modell, _ = llm_frei.einrichten(s, llm.set_model_chain, s["model"])
        self.ablage, self.rpm, self.zuletzt, self.messung = ablage, rpm, 0.0, []
        self.cache: dict = json.loads(ablage.read_text()) if ablage.exists() else {}

    def frage(self, aufgabe: str, inhalt: str, max_tokens: int = 1000) -> object:
        schluessel = hashlib.sha256((aufgabe + inhalt).encode()).hexdigest()
        if schluessel not in self.cache:
            time.sleep(max(0.0, 60 / self.rpm - (time.time() - self.zuletzt)))
            beginn = self.zuletzt = time.time()
            text = llm.complete(
                aufgabe + " Antworte nur mit JSON.", inhalt, self.modell, max_tokens
            )
            self.messung.append((len(aufgabe + inhalt) // 3, time.time() - beginn))
            self.cache[schluessel] = text
            self.ablage.write_text(json.dumps(self.cache, ensure_ascii=False))
        return json_aus(self.cache[schluessel])


def json_aus(text: str) -> object:
    """Erstes JSON-Objekt oder erste Liste einer Antwort, ohne Denkspur."""
    text = re.sub(r"<(thought|think)>.*?</\1>|```(?:json)?", "", text, flags=re.S)
    for a, e in (("{", "}"), ("[", "]")):
        i, j = text.find(a), text.rfind(e)
        with contextlib.suppress(json.JSONDecodeError):
            if -1 < i < j:
                return json.loads(text[i : j + 1])
    return None


class Browser:
    """Öffnen (robots.txt, Pause, Cookie-Ablehnung), Elemente lesen, klicken."""

    def __init__(self, pw, start: str, sichtbar: bool) -> None:
        self.browser = pw.chromium.launch(headless=not sichtbar)
        self.seite = self.browser.new_page(
            locale="de-DE", viewport={"width": 1440, "height": 1000}
        )
        teile = urlsplit(start)
        self.robots = RobotFileParser(f"{teile.scheme}://{teile.netloc}/robots.txt")
        with contextlib.suppress(OSError):
            self.robots.read()
        self.zuletzt = 0.0

    def oeffne(self, url: str) -> bool:
        if not self.robots.can_fetch(KENNUNG, url):
            print(f"  robots.txt verbietet {url}")
            return False
        time.sleep(max(0.0, PAUSE_S - (time.time() - self.zuletzt)))
        self.zuletzt = time.time()
        try:
            self.seite.goto(url, wait_until="domcontentloaded", timeout=45000)
        except PlaywrightFehler as fehler:
            print(f"  Laden gescheitert: {str(fehler)[:120]}")
            return False
        self.ruhe()
        knopf = einwilligungsknopf(self.seite)
        if knopf is not None:
            with contextlib.suppress(PlaywrightFehler):
                knopf.click(timeout=5000)
                self.ruhe()
        return True

    def ruhe(self) -> None:
        with contextlib.suppress(PlaywrightFehler):
            self.seite.wait_for_load_state("networkidle", timeout=10000)
        time.sleep(1.0)

    def fenster(self) -> str | None:
        """CSS-Auswahl des offenen Fensters, sonst None."""
        with contextlib.suppress(PlaywrightFehler):
            if self.seite.locator(DIALOG).count():
                return "[role=dialog], [aria-modal=true]"
        return None

    def elemente(self, wurzel: str | None = None) -> list[dict]:
        return self.seite.evaluate(_ELEMENTE_JS, wurzel)[:ELEMENTE]

    def klicke(self, element: dict) -> bool:
        """Klickt das Element: am gemerkten Pfad, wenn dort sichtbar dasselbe steht,
        sonst den ersten SICHTBAREN Treffer mit demselben Text (Menüs und mobile
        Varianten enthalten oft unsichtbare Doppelgänger)."""
        ort = self.seite.locator(element["pfad"]).first
        # Die ersten Wörter genügen; Kacheltexte sind oft lange Verkettungen
        kurz = " ".join(element["text"].split()[:3])
        with contextlib.suppress(PlaywrightFehler):
            if not (ort.is_visible() and kurz in " ".join(ort.inner_text().split())):
                treffer = self.seite.get_by_text(kurz)
                for i in range(min(treffer.count(), 10)):
                    if treffer.nth(i).is_visible():
                        ort = treffer.nth(i)
                        break
        try:
            ort.click(timeout=8000)
        except PlaywrightFehler as fehler:
            try:
                ort.click(timeout=5000, force=True)
            except PlaywrightFehler:
                grund = [z for z in str(fehler).splitlines() if z.strip()][:6]
                print("    Klick gescheitert: " + " | ".join(grund)[:400])
                return False
        self.ruhe()
        return True

    def preistext(self) -> str:
        """Zeilen mit € oder GB, jeweils mit der Zeile davor (ihrer Beschriftung)."""
        zeilen = [z.strip() for z in self.seite.inner_text("body").splitlines()]
        zeilen = [z for z in zeilen if z]
        auswahl = [
            f"{zeilen[i - 1]} {z}" if i else z
            for i, z in enumerate(zeilen)
            if "€" in z or "GB" in z
        ]
        return "\n".join(dict.fromkeys(auswahl))[:TEXT]


def liste(elemente: list[dict]) -> str:
    return "\n".join(
        f"{i}: {e['text']}{' [markiert]' if e['markiert'] else ''}"
        for i, e in enumerate(elemente)
    )


def entdecke(b: Browser, ki: Ki, start: str) -> list[str]:
    """Schritt 1: die KI wählt aus allen Links die Geräteseiten."""
    if not b.oeffne(start):
        return []
    for _ in range(6):
        b.seite.mouse.wheel(0, 4000)
        b.ruhe()
    links = b.seite.eval_on_selector_all(
        "a[href]", "els => els.map(e => [e.href, (e.innerText||'').trim().slice(0,40)])"
    )
    host = urlsplit(start).netloc
    pfade = {}
    for href, text in links:
        t = urlsplit(href)
        if t.netloc == host:
            pfade.setdefault(t.path, (f"{t.scheme}://{t.netloc}{t.path}", text))
    antwort = ki.frage(
        "Liste (Pfad | Linktext) eines Handyshops. Nenne als JSON-Liste die Pfade, "
        "die zur Produktseite genau eines Smartphones führen, jedes Modell einmal.",
        "\n".join(f"{p} | {t}" for p, (_, t) in list(pfade.items())[:300]),
        2500,
    )
    treffer = [pfade[p][0] for p in antwort or [] if isinstance(p, str) and p in pfade]
    print(f"Schritt 1: {len(pfade)} Links, davon {len(treffer)} Geräteseiten")
    return sorted(dict.fromkeys(treffer))


def waehle(b: Browser, ki: Ki, ziel: str) -> bool:
    """Frage B: Ist nach einem Klick ein Fenster offen, sagt die KI, was weiterführt."""
    geklickt: list[str] = []  # was in diesem Fenster schon geklickt wurde
    for _ in range(SCHRITTE):
        wurzel = b.fenster()
        if wurzel is None:
            return True
        elemente = b.elemente(wurzel)
        schon = f" Schon geklickt: {' / '.join(geklickt)}." if geklickt else ""
        antwort = ki.frage(
            f"Auf einer Handy-Shopseite ist ein Fenster offen. Ziel: „{ziel}“ wählen "
            f"und das Fenster damit bestätigen.{schon} Antworte "
            '{"klicke": Nummer} für das nächste Element, oder {"klicke": null}, '
            "wenn das Fenster nur geschlossen werden soll.",
            liste(elemente),
            200,
        )
        nr = antwort.get("klicke") if isinstance(antwort, dict) else None
        if not isinstance(nr, int) or not 0 <= nr < len(elemente):
            b.seite.keyboard.press("Escape")
            b.ruhe()
            if b.fenster() is not None:
                _fenster_offen(f"KI-Antwort {antwort!r}, Escape half nicht", elemente)
                return False
            return True
        wahl = elemente[nr]["text"][:60]
        print(f"    Fenster: {len(elemente)} Elemente, KI wählt {nr}: {wahl}")
        geklickt.append(f"„{wahl}“")
        if not b.klicke(elemente[nr]):
            _fenster_offen(f"Klick auf Nr. {nr} gescheitert", elemente)
    if b.fenster() is not None:
        _fenster_offen(f"nach {SCHRITTE} Schritten", b.elemente(b.fenster()))
        return False
    return True


def _fenster_offen(grund: str, elemente: list[dict]) -> None:
    angebot = " | ".join(e["text"][:30] for e in elemente)
    print(
        f"    Fenster bleibt offen ({grund}). {len(elemente)} angeboten: {angebot}"[
            :3000
        ]
    )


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
            "zahlweise = Einmalkauf oder Ratenpläne. Ist eine Wahl erst nach einem "
            "Klick sichtbar (etwa „Tarif ändern“), nenne dieses Element in "
            "erst_klicken.",
            liste(elemente),
            600,
        )
        if not isinstance(antwort, dict):
            break
        for a in ACHSEN:
            optionen = [
                {"weg": [*weg, elemente[n]], "text": elemente[n]["text"]}
                for n in antwort.get(a) or []
                if isinstance(n, int) and 0 <= n < len(elemente)
            ]
            if len(optionen) >= 2 and a not in gefunden:
                gefunden[a] = optionen
        nr = antwort.get("erst_klicken")
        if not isinstance(nr, int) or not 0 <= nr < len(elemente):
            break
        weg = [*weg, elemente[nr]]
        b.klicke(weg[-1])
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
    seite = " ".join(text.split())
    teile = [" ".join(t.split()) for t in re.split(r"\n| / ", kasten) if t.strip()]
    ganz = " ".join(kasten.split())
    belegt = teile and (all(t in seite for t in teile) or ganz in seite)
    falsch = [] if belegt else ["kasten"]
    # Geldbeträge müssen im Zitat stehen; Speicher, Laufzeit und 0 nicht
    falsch += [
        f
        for f in ZAHLEN
        if f.endswith("_eur")
        and als_zahl(werte.get(f))
        and not steht_da(werte[f], kasten)
    ]
    return {
        "werte": werte,
        "nicht_belegt": falsch,
        "belegt": bool(werte) and not falsch,
    }


def als_zahl(wert: object) -> float | None:
    with contextlib.suppress(TypeError, ValueError):
        return float(str(wert).replace(",", "."))
    return None


def steht_da(wert: object, text: str) -> bool:
    """Wahr, wenn die Zahl in einer üblichen Schreibweise im Text steht."""
    try:
        z = float(str(wert).replace(",", "."))
    except ValueError:
        return False
    deutsch = f"{z:,.2f}".replace(",", " ").replace(".", ",").replace(" ", ".")
    formen = {f"{z:.2f}".replace(".", ","), deutsch}
    if z == int(z):
        formen |= {str(int(z)), f"{int(z):,}".replace(",", "."), f"{int(z)},-"}
    return any(re.search(rf"(?<![\d,.]){re.escape(f)}(?![\d])", text) for f in formen)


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
    # Startwert wechselt täglich, damit über die Tage alle Kombinationen drankommen
    zufall = random.Random(f"{tag}{url}")
    auswahl = sorted(zufall.sample(range(len(alle)), min(grenze, len(alle))))
    for nr, kombi in enumerate(alle[i] for i in auswahl):
        if time.time() > ende:
            print("  Zeit für diesen Anbieter um")
            break
        if nr and not b.oeffne(url):
            break
        reihe = sorted(kombi, key=lambda o: -len(o["weg"]))
        ok = all(waehle_option(b, ki, o) for o in reihe)
        bild = aus / f"{hashlib.md5(f'{url}{nr}'.encode()).hexdigest()[:10]}.png"
        b.seite.screenshot(path=str(bild))
        x = lies(b, ki) if ok else {"werte": {}, "nicht_belegt": [], "belegt": False}
        x.update(geklickt=ok, bild=bild.name, gewaehlt=[o["text"] for o in kombi])
        ergebnis["kombinationen"].append(x)
        print(f"  {nr}: geklickt={ok} belegt={x['belegt']} {x['werte']}")
    return ergebnis


def bericht(ergebnisse: list[dict], ki: Ki, dauer: float) -> str:
    m = ki.messung
    z = [
        "# Gerätepreise, eine Methode",
        "",
        f"Modell {ki.modell}; {len(m)} KI-Aufrufe, Eingabe ca. "
        f"{sum(t for t, _ in m)} Token, größter {max((t for t, _ in m), default=0)}, "
        f"längster {max((s for _, s in m), default=0):.0f} s; "
        f"Dauer {dauer / 60:.1f} min",
        "",
        "| Gerät | Achsen | Soll | geklickt | belegt |",
        "|---|---|---|---|---|",
    ]
    for e in ergebnisse:
        k = e["kombinationen"]
        z.append(
            f"| {e['url']} | {e.get('achsen', e.get('fehler'))} | {e['soll']} | "
            f"{sum(x['geklickt'] for x in k)}/{len(k)} | "
            f"{sum(x['belegt'] for x in k)} |"
        )
    return "\n".join(z) + "\n"


def heute():
    return datetime.now(ZoneInfo("Europe/Berlin")).date()


def waehle_geraete(urls: list[str], anzahl: int, tag: int) -> list[str]:
    """Jeden Tag die nächsten ``anzahl`` Geräte, damit über die Tage alle drankommen."""
    if len(urls) <= anzahl:
        return urls
    start = (tag * anzahl) % len(urls)
    return (urls[start:] + urls[:start])[:anzahl]


def ein_anbieter(pw, ki: Ki, name: str, start: str, args, aus: Path) -> dict:
    tag = heute().toordinal()
    b = Browser(pw, start, args.sichtbar)
    try:
        alle = entdecke(b, ki, start)
        b.seite.screenshot(path=str(aus / "start.png"))
        urls = waehle_geraete(alle, args.geraete, tag)
        ende = time.time() + args.minuten * 60
        ergebnisse = [
            geraet(b, ki, u, aus, args.kombis, tag, ende)
            for u in urls
            if time.time() < ende
        ]
    finally:
        b.browser.close()
    return {
        "anbieter": name,
        "start": start,
        "datum": heute().isoformat(),
        "modell": ki.modell,
        "geraete_gefunden": len(alle),
        "geraete": ergebnisse,
    }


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
            try:
                lauf = ein_anbieter(pw, ki, name, start, args, aus)
            except Exception as fehler:  # noqa: BLE001 - ein Anbieter darf nicht alle kosten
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
            (aus / "ergebnis.json").write_text(
                json.dumps(lauf, ensure_ascii=False, indent=1)
            )
            if args.ziel:
                ordner = Path(args.ziel) / lauf["datum"]
                ordner.mkdir(parents=True, exist_ok=True)
                slug = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")
                (ordner / f"{slug}.json").write_text(
                    json.dumps(lauf, ensure_ascii=False, indent=1) + "\n"
                )
            text = bericht(lauf["geraete"], ki, time.time() - beginn)
            (aus / "bericht.md").write_text(text)
            print("\n" + text)
            laeufe.append(lauf)
    return 0 if any(lauf["geraete"] for lauf in laeufe) else 1


if __name__ == "__main__":
    sys.exit(main())
