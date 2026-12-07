"""Browser der einen Gerätemethode: öffnen, Elemente lesen, klicken, Preistext.

Kein Wissen über einzelne Anbieter. robots.txt gilt je Host und wird mit derselben
ehrlichen Kennung gelesen wie die Seiten; eine Cookie-Abfrage wird abgelehnt.
"""

from __future__ import annotations

import contextlib
import json
import re
import time
from collections.abc import Callable
from datetime import datetime
from typing import Any
from urllib.parse import urlsplit
from urllib.robotparser import RobotFileParser

from playwright.sync_api import Error as PlaywrightFehler

from telco_radar.collect.eine_methode_text import (
    besuchszeit,
    in_besuchszeit,
    zahlen_fuegen,
)

EINWILLIGUNG_AB = re.compile(
    r"^\s*(?:alle\s+)?(?:cookies\s+)?ablehnen|nur\s+(?:notwendige|erforderliche)"
    r"|weiter\s+ohne\s+(?:zustimmung|einwilligung|cookies|akzeptieren)"
    r"|verweigern|^\s*reject",
    re.I,
)
BOT_RAHMEN = re.compile(
    r"challenges\.cloudflare\.com|/cdn-cgi/challenge|captcha|perimeterx|datadome", re.I
)
KENNUNG = "TelcoRadar/1.0 (Wettbewerbsbeobachtung; ehrlicher Browser)"
PAUSE_S = 2.0
ELEMENTE = 150
TEXT = 3000
DIALOG = "[role=dialog]:visible, [aria-modal=true]:visible"
KI_AUSFALL = "ki_ausfall"


class KiAusfall(RuntimeError):
    """Die KI hat nicht geantwortet (besetzt, Timeout) oder nichts Lesbares: kein
    Befund „keine Wahl“ oder „kein Preis“, sondern eine Lücke, die später noch
    einmal versucht wird (Befund Nachtlauf 07.12.2026)."""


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
  // Ein Eingabefeld mit sichtbarer Beschriftung nicht doppelt aufnehmen: geklickt
  // wird wie von einem Menschen die Beschriftung (das Feld selbst ist oft 1×1 Pixel
  // groß und verdeckt). Die Beschriftung erbt dafür den Zustand ihres Feldes.
  const doppelt = (e) => e.tagName === "INPUT" && e.labels
    && [...e.labels].some((l) => sichtbar(l) && (l.innerText || "").trim());
  const zustand = (e) => {
    const feld = e.tagName === "LABEL" ? e.control : e;
    return (feld && feld.checked === true)
      || ["aria-pressed", "aria-checked", "aria-selected"]
        .some((a) => e.getAttribute(a) === "true");
  };
  return [...root.querySelectorAll(sel)]
    .filter((e) => sichtbar(e) && !e.disabled && !doppelt(e)).map((e) => ({
    text: (e.innerText || (e.labels && e.labels[0] && e.labels[0].innerText)
      || e.getAttribute("aria-label")
      || umgebung(e) || e.value || "")
      .replace(/[\s­]+/g, " ").trim().slice(0, 80),
    markiert: zustand(e),
    pfad: pfad(e),
    href: e.tagName === "A" && e.href ? e.href : null,
    y: Math.round(e.getBoundingClientRect().top + window.scrollY),
  })).filter((e) => e.text);
}
"""


class Browser:
    """Öffnen (robots.txt, Pause, Cookie-Ablehnung), Elemente lesen, klicken."""

    def __init__(
        self,
        pw,
        start: str,
        sichtbar: bool,
        chromium: Any = None,
        uhr: Callable[[], datetime] | None = None,
    ) -> None:
        """``uhr`` liefert die Zeit in UTC für die robots.txt-Besuchszeit; ohne
        sie gilt jede Seite mit Besuchszeit als gesperrt."""
        self.uhr = uhr
        self.browser = chromium or pw.chromium.launch(headless=not sichtbar)
        self.seite = self.browser.new_page(
            locale="de-DE", viewport={"width": 1440, "height": 1000}
        )
        self.robots: dict[str, RobotFileParser] = {}
        self.fenster_utc: dict[str, tuple[int, int] | None] = {}
        self.gesperrt: set[str] = set()
        self.zuletzt = 0.0

    def regeln(self, url: str) -> RobotFileParser:
        """robots.txt je Host, mit derselben ehrlichen Kennung wie die Seiten
        (nicht „Python-urllib“, das manche Anbieter abweisen)."""
        teile = urlsplit(url)
        if teile.netloc in self.robots:
            return self.robots[teile.netloc]
        adresse = f"{teile.scheme}://{teile.netloc}/robots.txt"
        regeln = RobotFileParser(adresse)
        try:
            antwort = self.seite.request.get(
                adresse, headers={"User-Agent": KENNUNG}, timeout=20000
            )
            if antwort.ok:
                text = antwort.text()
                regeln.parse(text.splitlines())
                self.fenster_utc[teile.netloc] = besuchszeit(text)
            elif antwort.status in (401, 403):
                regeln.parse(["User-agent: *", "Disallow: /"])
                self.gesperrt.add(teile.netloc)
            elif 400 <= antwort.status < 500:
                regeln.parse([])
            regeln.modified()
        except PlaywrightFehler:
            self.gesperrt.add(teile.netloc)
        self.robots[teile.netloc] = regeln
        return regeln

    def oeffne(self, url: str) -> bool:
        """Öffnet eine Seite, wenn robots.txt es erlaubt; lehnt Cookies ab."""
        if not self.regeln(url).can_fetch(KENNUNG, url):
            if urlsplit(url).netloc in self.gesperrt:
                print(f"  Bot-Schutz: schon robots.txt abgewiesen, {url} übersprungen")
            else:
                print(f"  robots.txt verbietet {url}")
            return False
        fenster = self.fenster_utc.get(urlsplit(url).netloc)
        if fenster and (self.uhr is None or not in_besuchszeit(fenster, self.uhr())):
            a, e = fenster
            print(
                f"  robots.txt Visit-time {a // 60:02d}{a % 60:02d}-{e // 60:02d}"
                f"{e % 60:02d} UTC: {url} jetzt nicht"
            )
            return False
        verzug = self.regeln(url).crawl_delay(KENNUNG)
        pause = max(PAUSE_S, float(verzug or 0))
        time.sleep(max(0.0, pause - (time.monotonic() - self.zuletzt)))
        self.zuletzt = time.monotonic()
        try:
            self.seite.goto(url, wait_until="domcontentloaded", timeout=45000)
        except PlaywrightFehler as fehler:
            print(f"  Laden gescheitert: {str(fehler)[:120]}")
            return False
        self.ruhe()
        if self.bot_schutz():
            print(f"  Bot-Schutz auf {url}: übersprungen, wird nicht umgangen")
            return False
        with contextlib.suppress(PlaywrightFehler):
            knoepfe = self.seite.get_by_role("button", name=EINWILLIGUNG_AB)
            for i in range(min(knoepfe.count(), 5)):
                if knoepfe.nth(i).is_visible():
                    knoepfe.nth(i).click(timeout=5000)
                    self.ruhe()
                    break
        return True

    def bot_schutz(self) -> bool:
        """Wahr, wenn statt der Seite eine Prüfung „Sind Sie ein Mensch?“ steht
        (Captcha- oder Challenge-Rahmen). Solche Seiten werden nie umgangen."""
        for f in self.seite.frames[1:]:
            if not BOT_RAHMEN.search(f.url):
                continue
            with contextlib.suppress(PlaywrightFehler):
                box = f.frame_element().bounding_box()
                if box and box["width"] > 50 and box["height"] > 30:
                    return True
        return False

    def ruhe(self) -> None:
        """Wartet, bis die Seite nach einem Klick zur Ruhe kommt."""
        with contextlib.suppress(PlaywrightFehler):
            self.seite.wait_for_load_state("networkidle", timeout=10000)
        time.sleep(1.0)

    def fenster(self) -> str | None:
        """CSS-Auswahl des offenen Fensters, sonst None."""
        with contextlib.suppress(PlaywrightFehler):
            if self.seite.locator(DIALOG).count():
                return "[role=dialog], [aria-modal=true]"
        return None

    def elemente(self, wurzel: str | None = None, ende: bool = False) -> list[dict]:
        """Sichtbare, klickbare Elemente (im offenen Fenster, sonst der Seite);
        mit ``ende`` die letzten statt der ersten, etwa für „mehr laden“ unten."""
        alle = self.seite.evaluate(_ELEMENTE_JS, wurzel)
        return alle[-ELEMENTE:] if ende else alle[:ELEMENTE]

    def klicke(self, element: dict) -> bool:
        """Klickt das Element am gemerkten Pfad. Gibt es den Pfad nicht mehr, den
        sichtbaren Treffer mit denselben ersten Wörtern, der der alten Stelle am
        nächsten liegt (Menüs tragen oft dieselben Wörter). Ein verstecktes Eingabe-
        feld klickt zuletzt seine Beschriftung, wie es ein Mensch tun würde."""
        ort = self.seite.locator(element["pfad"]).first
        with contextlib.suppress(PlaywrightFehler):
            if ort.count() == 0:
                ort = self._naechster_treffer(element) or ort
        try:
            ort.click(timeout=8000)
        except PlaywrightFehler as fehler:
            try:
                ort.click(timeout=5000, force=True)
            except PlaywrightFehler:
                try:
                    ort.evaluate("e => ((e.labels && e.labels[0]) || e).click()")
                except PlaywrightFehler:
                    grund = [z for z in str(fehler).splitlines() if z.strip()][:6]
                    print("    Klick gescheitert: " + " | ".join(grund)[:400])
                    return False
        self.ruhe()
        return True

    def _naechster_treffer(self, element: dict):
        kurz = " ".join(element["text"].split()[:3])
        treffer = self.seite.get_by_text(kurz)
        oben = self.seite.evaluate("window.scrollY")
        beste, abstand = None, float("inf")
        for i in range(min(treffer.count(), 20)):
            t = treffer.nth(i)
            box = t.bounding_box() if t.is_visible() else None
            if box and abs(box["y"] + oben - element.get("y", 0)) < abstand:
                beste, abstand = t, abs(box["y"] + oben - element.get("y", 0))
        return beste

    def preistext(self) -> str:
        """Zeilen mit € oder GB, jeweils mit der Zeile davor (ihrer Beschriftung);
        zerlegte Beträge vorher zusammengefügt."""
        zeilen = [z.strip() for z in self.seite.inner_text("body").splitlines()]
        zeilen = zahlen_fuegen([z for z in zeilen if z])
        auswahl = [
            f"{zeilen[i - 1]} {z}" if i else z
            for i, z in enumerate(zeilen)
            if "€" in z or "GB" in z
        ]
        return "\n".join(dict.fromkeys(auswahl))[:TEXT]


def liste(elemente: list[dict]) -> str:
    """Elemente als nummerierte Liste für eine KI-Frage."""
    return "\n".join(
        f"{i}: {e['text']}{' [markiert]' if e['markiert'] else ''}"
        for i, e in enumerate(elemente)
    )


def als_zahl(wert: object) -> float | None:
    """Ein Wert aus einer KI-Antwort als Zahl, sonst None."""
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
    formen = {f"{z:.2f}".replace(".", ","), deutsch, f"{z:.2f}"}
    if z == int(z):
        formen |= {str(int(z)), f"{int(z):,}".replace(",", "."), f"{int(z)},-"}
        formen |= {f"{int(z)}.-"}
    return any(re.search(rf"(?<![\d,.]){re.escape(f)}(?![\d])", text) for f in formen)


def zitat_belegt(zitat: str, seite: str, mindest: int = 3) -> bool:
    """Wahr, wenn das Zitat aus Stücken des Seitentexts besteht. Die KI darf Zeilen
    aus mehreren Stellen (gewählte Kachel, Kostenkasten) aneinanderreihen; jedes
    Stück muss aber wörtlich auf der Seite stehen und mindestens ``mindest`` Wörter
    lang sein, damit kein Zitat aus Einzelwörtern zusammengesetzt wird."""
    woerter = zitat.split()
    if not woerter:
        return False
    i = 0
    while i < len(woerter):
        laenge = 0
        for j in range(len(woerter), i, -1):
            if " ".join(woerter[i:j]) in seite:
                laenge = j - i
                break
        if laenge == 0 or (laenge < mindest and i + laenge < len(woerter)):
            return False
        i += laenge
    return True


def json_aus(text: str) -> object:
    """Erstes JSON-Objekt oder erste Liste einer Antwort, ohne Denkspur."""
    text = re.sub(r"<(thought|think)>.*?</\1>|```(?:json)?", "", text, flags=re.S)
    for a, e in (("{", "}"), ("[", "]")):
        i, j = text.find(a), text.rfind(e)
        with contextlib.suppress(json.JSONDecodeError):
            if -1 < i < j:
                return json.loads(text[i : j + 1])
    return None


def bericht(ergebnisse: list[dict], ki: Any, dauer: float) -> str:
    """Kurzbericht eines Laufs: KI-Verbrauch und je Gerät geklickt/belegt."""
    m = ki.messung
    z = [
        "# Gerätepreise, eine Methode",
        "",
        f"Modell {ki.modell}; {len(m)} KI-Aufrufe, Eingabe ca. "
        f"{sum(t for t, _ in m)} Token, größter {max((t for t, _ in m), default=0)}, "
        f"längster {max((s for _, s in m), default=0):.0f} s; "
        f"Dauer {dauer / 60:.1f} min",
        "",
        "| Gerät | Achsen | Soll | geklickt | belegt | KI-Ausfall |",
        "|---|---|---|---|---|---|",
    ]
    for e in ergebnisse:
        k = e["kombinationen"]
        z.append(
            f"| {e['url']} | {e.get('achsen', e.get('fehler'))} | {e['soll']} | "
            f"{sum(x['geklickt'] for x in k)}/{len(k)} | "
            f"{sum(x['belegt'] for x in k)} | {e.get('ki_ausfall') or '–'} |"
        )
    soll = sum(e["soll"] for e in ergebnisse)
    belegt = sum(x["belegt"] for e in ergebnisse for x in e["kombinationen"])
    ausfall = sum(1 for e in ergebnisse if e.get("fehler") == KI_AUSFALL)
    z.append(f"\nQuote: {belegt} von {soll} Kombinationen mit belegtem Preis")
    z.append(f"KI-Ausfall (nicht gezählt, nicht geklickt): {ausfall} Geräte")
    return "\n".join(z) + "\n"


def waehle_geraete(urls: list[str], anzahl: int, tag: int) -> list[str]:
    """Jeden Tag die nächsten ``anzahl`` Geräte, damit über die Tage alle drankommen."""
    if len(urls) <= anzahl:
        return urls
    start = (tag * anzahl) % len(urls)
    return (urls[start:] + urls[:start])[:anzahl]
