"""Proof of Concept „Eine Methode für alle Anbieter“ (04.12.2026, nur zum Ausprobieren).

Kein Teil des Tagesbetriebs: schreibt nie nach ``data/`` oder ``site/``, nur in den
Ordner ``--aus``. Der Code kennt keinen Anbieter. Er bekommt nur eine Startadresse.

1. Entdecken: Übersicht öffnen, alle Links derselben Site sammeln, die KI wählt die
   Links zu Geräteseiten aus.
2. Auswahl erkennen: ``klickinventar.lies_inventar`` listet die Knopfgruppen, die KI
   sagt, welche Gruppe Speicher, Tarif und Laufzeit ist.
3. Durchklicken: der Code klickt jede Kombination (je Kombination frisch geladen),
   hält die Preistexte fest und macht ein Bildschirmfoto.
4. Auslesen: die KI füllt ein festes Schema; der Code prüft, dass jede Zahl wörtlich
   im Seitentext steht, und rechnet die Gesamtkosten selbst.
5. Soll und Ist: Soll = Zahl der Kombinationen aus Schritt 2, Ist = belegte Preise.

Aufruf (lokal, echter Browser, ehrliche Kennung):

    PYTHONPATH=src .venv/bin/python scripts/poc_eine_methode.py \
        --start https://www.telekom.de/shop/geraete/smartphones --geraete 3

KI: ``--modell`` nimmt jeden Namen, den ``analyze/llm.py`` versteht (etwa ein
``claude-…``-Modell mit ``ANTHROPIC_API_KEY``). Ohne ``--modell`` gilt die kostenlose
Kette aus ``config/settings.yaml`` (Stufe Mechanik).
"""

from __future__ import annotations

import argparse
import contextlib
import hashlib
import itertools
import json
import re
import sys
import time
from pathlib import Path
from urllib.parse import urljoin, urlsplit
from urllib.robotparser import RobotFileParser

from playwright.sync_api import Error as PlaywrightFehler
from playwright.sync_api import sync_playwright

from telco_radar.analyze import llm, llm_frei
from telco_radar.collect.geraete.klickinventar import lies_inventar, preis_kandidaten
from telco_radar.collect.geraete.klickproben import einwilligungsknopf
from telco_radar.config import load_config

KENNUNG = "TelcoRadar-PoC/0.1 (Wettbewerbsbeobachtung; ehrlicher Browser)"
PAUSE_S = 2.0
TEXT_GRENZE = 3000  # Zeichen Seitentext je Ausleseaufruf (~1.000 Token)
GRUPPEN_GRENZE = 6000  # Zeichen für Gruppen und Knöpfe (~2.000 Token)
ANTWORT_KLEIN = 600  # max_tokens für Gruppenwahl
ANTWORT_MITTEL = 1200  # max_tokens für Auslesen
ANTWORT_LINKS = 2500  # max_tokens für die Linkauswahl
AKTION = re.compile(r"ändern|entfernen|wechseln|bearbeiten|auswählen|anpassen", re.I)
HOECHSTE_PROBEN = 6  # Optionen je Gruppe, die auf Dialoge geprüft werden
DIALOG = "[role=dialog]:visible, [aria-modal=true]:visible"
INFO = re.compile(r"informationsblatt|details|mehr erfahren|\binfo\b|pdf|hinweis", re.I)
OEFFNEN = re.compile(r"ändern|wechseln|auswählen|anpassen", re.I)

SCHEMA = {
    "geraet": "Hersteller und Modell, nur wenn wörtlich im Text, sonst null",
    "speicher_gb": "Zahl oder null",
    "tarif": "Tarifname, nur wenn wörtlich im Text, sonst null",
    "laufzeit_monate": "Mindestlaufzeit des Tarifs in Monaten oder null",
    "einmalpreis_eur": "heute fällige Zahlung für das Gerät im MARKIERTEN Angebot "
    "(Anzahlung bei Ratenkauf, Kaufpreis nur wenn Einmalzahlung markiert ist)",
    "einmalig_gesamt_eur": "angezeigte einmalige Gesamtsumme (Gerät plus Anschluss)",
    "geraet_monatsrate_eur": "monatliche Geräterate oder null",
    "raten_anzahl": "Zahl der Raten oder null",
    "tarif_monatspreis_eur": "regulärer Monatspreis des Tarifs oder null",
    "tarif_aktionspreis_eur": "Aktionspreis der ersten Monate oder null",
    "tarif_aktionsmonate": "wie viele Monate der Aktionspreis gilt, oder null",
    "anschlusspreis_eur": "einmaliger Anschluss-/Bereitstellungspreis oder null",
    "rueckgabe_rabatt_eur": "Rabatt nur bei Altgerät-Rückgabe, sonst null",
    "schlussrate_eur": "letzte (Ballon-)Rate des Geräts oder null",
    "monatlich_gesamt_eur": "angezeigte Monatssumme Gerät plus Tarif oder null",
}
ZAHLFELDER = [k for k in SCHEMA if k.endswith(("_eur", "_gb", "_monate", "_anzahl"))]


# ---------------------------------------------------------------- KI ---------
class Ki:
    """Ein Modell, ein Zwischenspeicher je Fingerabdruck der Frage."""

    def __init__(self, modell: str | None, ablage: Path, rpm: float) -> None:
        self.rpm, self.zuletzt, self.messung = rpm, 0.0, []
        settings = load_config(Path(".")).settings
        if modell:
            self.modell = modell
        else:
            self.modell, _ = llm_frei.einrichten(
                settings, llm.set_model_chain, settings.get("model", "")
            )
        self.ablage = ablage
        self.cache: dict = json.loads(ablage.read_text()) if ablage.exists() else {}
        self.aufrufe = 0

    def frage(self, system: str, nutzer: str, max_tokens: int) -> object:
        schluessel = hashlib.sha256((system + "\n" + nutzer).encode()).hexdigest()
        if schluessel not in self.cache:
            self.aufrufe += 1
            warte = 60 / self.rpm - (time.time() - self.zuletzt)
            if warte > 0:
                time.sleep(warte)
            beginn = self.zuletzt = time.time()
            text = llm.complete(system, nutzer, self.modell, max_tokens=max_tokens)
            self.messung.append(
                {
                    "ein_zeichen": len(system) + len(nutzer),
                    "ein_token_ca": (len(system) + len(nutzer)) // 3,
                    "max_tokens": max_tokens,
                    "aus_zeichen": len(text),
                    "sekunden": round(time.time() - beginn, 1),
                }
            )
            self.cache[schluessel] = text
            self.ablage.write_text(json.dumps(self.cache, ensure_ascii=False))
        return json_aus(self.cache[schluessel])


def json_aus(text: str) -> object:
    """Das erste JSON-Objekt oder die erste Liste in einer KI-Antwort."""
    text = re.sub(r"<(thought|think)>.*?</\1>", "", text, flags=re.S)
    text = re.sub(r"```(?:json)?", "", text)
    for anfang, ende in (("{", "}"), ("[", "]")):
        a, e = text.find(anfang), text.rfind(ende)
        if a != -1 and e > a:
            try:
                return json.loads(text[a : e + 1])
            except json.JSONDecodeError:
                continue
    return None


# ------------------------------------------------------------ Browser --------
class Besuch:
    """Browser mit Höflichkeit: robots.txt, Pause zwischen Seiten, Cookie-Ablehnung."""

    def __init__(self, pw, start: str, sichtbar: bool) -> None:
        self.browser = pw.chromium.launch(headless=not sichtbar)
        self.kontext = self.browser.new_context(
            user_agent=None, locale="de-DE", viewport={"width": 1440, "height": 1000}
        )
        self.seite = self.kontext.new_page()
        teile = urlsplit(start)
        self.robots = RobotFileParser(f"{teile.scheme}://{teile.netloc}/robots.txt")
        try:
            self.robots.read()
        except OSError:
            self.robots = None
        self.zuletzt = 0.0
        self.zuletzt_geklickt: str | None = None

    def oeffne(self, url: str) -> bool:
        if self.robots is not None and not self.robots.can_fetch(KENNUNG, url):
            print(f"  robots.txt verbietet {url}")
            return False
        warte = PAUSE_S - (time.time() - self.zuletzt)
        if warte > 0:
            time.sleep(warte)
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

    def klicke(self, element: dict) -> bool:
        if "_folge" in element:
            ok = all(
                self.klicke({k: v for k, v in e.items() if k != "_folge"})
                for e in element["_folge"]
            )
            self.schliesse_dialog()
            self.zuletzt_geklickt = element.get("text")
            return ok
        element = self.an_stelle(element)
        self.zuletzt_geklickt = element.get("text")
        ort = self.seite.locator(element["pfad"]).first
        try:
            if ort.count() == 0 and element.get("text"):
                ort = self.seite.get_by_text(element["text"], exact=True).first
            ort.scroll_into_view_if_needed(timeout=5000)
            ort.click(timeout=8000)
        except PlaywrightFehler:
            return False
        self.ruhe()
        return True

    def an_stelle(self, element: dict) -> dict:
        """Dieselbe Stelle in derselben Gruppe, frisch gelesen: Texte können sich
        ändern (etwa Raten nach einem Speicherwechsel), die Position nicht."""
        if "_gruppe" not in element:
            return element
        inv = lies_inventar(self.seite)
        for g in inv.gruppen:
            if g.pfad != element["_gruppe"]:
                continue
            glieder = [inv.elemente[i] for i in g.elemente]
            glieder = [e for e in glieder if e["sichtbar"] and not e["deaktiviert"]]
            if element["_stelle"] < len(glieder):
                return glieder[element["_stelle"]]
        return element

    def markiert(self) -> list[str]:
        """Texte der Bedienelemente, die die Seite selbst als gewählt markiert."""
        inv = lies_inventar(self.seite)
        texte = [
            (e["text"] or "")[:60]
            for e in inv.elemente
            if e["gewaehlt"] and e["sichtbar"] and (e["text"] or "").strip()
        ]
        return list(dict.fromkeys(texte))[:20]

    def dialog_offen(self) -> bool:
        """Wahr, wenn ein Dialog (role=dialog oder aria-modal) sichtbar ist."""
        with contextlib.suppress(PlaywrightFehler):
            return self.seite.locator(DIALOG).count() > 0
        return False

    def schliesse_dialog(self) -> bool:
        """Schließt einen offenen Dialog: Escape, sonst sein Schließen-Knopf.

        Wahr, wenn danach kein Dialog mehr offen ist."""
        if not self.dialog_offen():
            return True
        with contextlib.suppress(PlaywrightFehler):
            self.seite.keyboard.press("Escape")
            self.ruhe()
        if self.dialog_offen():
            knopf = self.seite.locator(DIALOG).locator(
                "[aria-label*=chlie], [aria-label*=lose], [title*=chlie], "
                "button:has-text('×'), button:has-text('Schließen')"
            )
            with contextlib.suppress(PlaywrightFehler):
                if knopf.count():
                    knopf.first.click(timeout=5000)
                    self.ruhe()
        return not self.dialog_offen()

    def preistext(self) -> str:
        """Sichtbare Preise mit Kontext und die Überschrift, gekürzt."""
        zeilen, gesehen = [], set()
        h1 = self.seite.locator("h1").first
        if h1.count():
            zeilen.append("Überschrift: " + h1.inner_text().strip())
        for p in preis_kandidaten(self.seite)["preise"]:
            if not p["sichtbar"]:
                continue
            for zeile in (p["text"], p["kontext"]):
                if zeile and zeile not in gesehen:
                    gesehen.add(zeile)
                    zeilen.append(zeile)
        return "\n".join(zeilen)[:TEXT_GRENZE]


# ----------------------------------------------------------- Schritte --------
def entdecke(besuch: Besuch, ki: Ki, start: str, anzahl: int) -> list[str]:
    """Schritt 1: Links der Übersicht, die KI wählt die Geräteseiten."""
    if not besuch.oeffne(start):
        return []
    for _ in range(6):
        besuch.seite.mouse.wheel(0, 4000)
        besuch.ruhe()
    links = besuch.seite.eval_on_selector_all(
        "a[href]", "els => els.map(e => [e.href, (e.innerText||'').trim().slice(0,80)])"
    )
    host = urlsplit(start).netloc
    eindeutig = {}
    for href, text in links:
        if urlsplit(href).netloc == host and href not in eindeutig:
            eindeutig[href.split("#")[0]] = text.replace("\n", " ")
    pfade: dict[str, str] = {}
    for u in eindeutig:
        teile = urlsplit(u)
        # ohne Abfrageteil: keine vorgewählten Tarife oder Rückgabe-Rabatte
        pfade.setdefault(teile.path, f"{teile.scheme}://{teile.netloc}{teile.path}")
    texte = {urlsplit(u).path: t for u, t in eindeutig.items()}
    liste = "\n".join(f"{p} | {texte.get(p, '')[:40]}" for p in list(pfade)[:300])
    antwort = ki.frage(
        "Du bekommst Links einer Shopseite (Pfad | Linktext). Antworte nur mit "
        "einer JSON-Liste der Pfade, die auf die Produktseite EINES Smartphones "
        "führen (keine Kategorien, Filter, Zubehör, Tarifseiten). Jedes Modell nur "
        "einmal.",
        liste,
        max_tokens=ANTWORT_LINKS,
    )
    geraete = (
        [pfade[u] for u in antwort if isinstance(u, str) and u in pfade]
        if isinstance(antwort, list)
        else []
    )
    print(f"Schritt 1: {len(eindeutig)} Links, davon {len(geraete)} Geräteseiten (KI)")
    return geraete[:anzahl]


def gruppen_von(besuch: Besuch) -> tuple[list[dict], list[dict]]:
    """Knopfgruppen (2 bis 30 sichtbare Glieder) und einzelne kurze Knöpfe."""
    inv = lies_inventar(besuch.seite)
    gruppen = []
    for g in inv.gruppen:
        glieder = [inv.elemente[i] for i in g.elemente]
        glieder = [
            {**e, "_gruppe": g.pfad, "_stelle": i}
            for i, e in enumerate(
                e for e in glieder if e["sichtbar"] and not e["deaktiviert"]
            )
        ]
        if 2 <= len(glieder) <= 30:
            texte = [
                (e["text"] or e["aria"].get("aria-label", ""))[:60] for e in glieder
            ]
            gruppen.append(
                {
                    "nr": g.nummer,
                    "name": g.name,
                    "vorschlag": g.art,
                    "optionen": texte[:8],
                    "_glieder": glieder,
                }
            )
    knoepfe = [
        e
        for e in inv.elemente
        if e["sichtbar"] and not e["deaktiviert"] and 0 < len(e["text"] or "") <= 40
    ][:80]
    return gruppen, knoepfe


def frage_gruppen(ki: Ki, gruppen: list[dict], knoepfe: list[dict], zusatz: str):
    beschreibung = json.dumps(
        {
            "gruppen": [
                {k: v for k, v in g.items() if k != "_glieder"} for g in gruppen
            ],
            "knoepfe": [[i, e["text"]] for i, e in enumerate(knoepfe)],
        },
        ensure_ascii=False,
    )
    return ki.frage(
        "Du siehst die Knopfgruppen (nr, name, vorschlag, optionen) und einzelne "
        "Knöpfe [index, text] einer Smartphone-Produktseite. " + zusatz,
        beschreibung[:GRUPPEN_GRENZE],
        max_tokens=ANTWORT_KLEIN,
    )


def erkenne(besuch: Besuch, ki: Ki) -> dict[str, list[dict]]:
    """Schritt 2: Knopfgruppen, die KI benennt Speicher, Tarif, Laufzeit.

    Gibt es keine Tarifgruppe, aber einen Knopf, der die Tarifwahl öffnet (Dialog),
    öffnet der Code ihn, und die KI benennt die Tarifgruppe und den Bestätigen-Knopf
    darin. Jede Tarifoption wird dann eine Folge: öffnen, wählen, bestätigen.
    """
    gruppen, knoepfe = gruppen_von(besuch)
    antwort = frage_gruppen(
        ki,
        gruppen,
        knoepfe,
        'Antworte nur mit JSON {"speicher": nr|null, "tarif": nr|null, '
        '"laufzeit": nr|null, "tarif_oeffner": index|null}. speicher = Wahl der '
        "Speichergröße, tarif = Gruppe, deren Optionen Tarifnamen sind (nicht "
        "Aktionsknöpfe wie ändern/entfernen), laufzeit = Wahl der "
        "Ratenzahl, Zahlweise oder Vertragslaufzeit. tarif_oeffner = Knopf, der eine "
        "Tarifauswahl öffnet, nur wenn es keine Tarifgruppe gibt. Farbe, "
        "Navigation, Filter, Zusatzoptionen zählen nicht.",
    )
    nach_nr = {g["nr"]: g["_glieder"] for g in gruppen}
    wahl: dict[str, list[dict]] = {}
    antwort = antwort if isinstance(antwort, dict) else {}
    for art in ("speicher", "tarif", "laufzeit"):
        nr = antwort.get(art)
        if isinstance(nr, int) and nr in nach_nr:
            wahl[art] = nach_nr[nr]
    # eine Tarif-„Gruppe“ mit nur einem echten Eintrag kann ein Dialog-Öffner sein
    aktionen = {
        a: v
        for a, v in wahl.items()
        if len(echte_optionen(v)) < (1 if a == "tarif" else 2)
    }
    for art in aktionen:
        del wahl[art]
    if "tarif" not in wahl:
        knopf = next(
            (
                e
                for v in aktionen.values()
                for e in v
                if OEFFNEN.search(e["text"] or "")
            ),
            None,
        )
        if knopf is not None:
            wahl["tarif"] = tarif_im_dialog(besuch, ki, knopf)
            if not wahl["tarif"]:
                del wahl["tarif"]
    if "tarif" not in wahl:
        knopf = next(
            (
                e
                for e in knoepfe
                if re.search("tarif", e["text"] or "", re.I)
                and OEFFNEN.search(e["text"] or "")
            ),
            None,
        )
        if knopf is not None:
            wahl["tarif"] = tarif_im_dialog(besuch, ki, knopf)
            if not wahl["tarif"]:
                del wahl["tarif"]
    oeffner = antwort.get("tarif_oeffner")
    wahl = pruefe_auf_dialog(besuch, ki, wahl)
    if "tarif" not in wahl and isinstance(oeffner, int) and 0 <= oeffner < len(knoepfe):
        wahl["tarif"] = tarif_im_dialog(besuch, ki, knoepfe[oeffner])
        if not wahl["tarif"]:
            del wahl["tarif"]
    print(
        "  Schritt 2: "
        + ", ".join(f"{a} {len(v)} Optionen" for a, v in wahl.items())
        + f" (von {len(gruppen)} Gruppen)"
    )
    return wahl


def pruefe_auf_dialog(besuch: Besuch, ki: Ki, wahl: dict) -> dict:
    """Klickt jede Option einmal. Optionen, die einen Dialog öffnen (Info-Fenster,
    Tarifwahl), sind keine Wahl und fallen einzeln heraus; eine Gruppe bleibt Achse,
    solange mindestens zwei Optionen ohne Dialog übrig sind. Beim Tarif wird ein
    Dialog-Öffner selbst zur Achse (Öffner, Option, Bestätigen)."""
    adresse = besuch.seite.url
    for art in list(wahl):
        ohne, mit = [], []
        for option in (echte_optionen(wahl[art]) or wahl[art])[:HOECHSTE_PROBEN]:
            besuch.klicke(option)
            (mit if besuch.dialog_offen() else ohne).append(option)
            besuch.oeffne(adresse)
        if len(ohne) >= 2:
            wahl[art] = ohne
            continue
        del wahl[art]
        if art == "tarif" and mit:
            optionen = tarif_im_dialog(besuch, ki, mit[0])
            besuch.oeffne(adresse)
            if optionen:
                wahl["tarif"] = optionen
            else:
                print("  Tarifdialog: keine Tarife gefunden")
    return wahl


def echte_optionen(glieder: list[dict]) -> list[dict]:
    """Glieder, die eine Wahl sind: keine Aktionsknöpfe, keine Info-Links."""

    def rein(e: dict) -> str:
        # weiche Trennstriche und Leerraum entfernen („Produkt­informations­blatt“)
        return re.sub(r"[\u00ad\u200b\s]+", "", e["text"] or "")

    return [
        e for e in glieder if not AKTION.search(rein(e)) and not INFO.search(rein(e))
    ]


def tarif_im_dialog(besuch: Besuch, ki: Ki, oeffner: dict) -> list[dict]:
    """Öffnet die Tarifwahl; jede Option wird eine Klickfolge."""
    for _ in range(2):
        besuch.klicke(oeffner)
        if besuch.dialog_offen():
            break
    else:
        print("  Tarifdialog: Öffner öffnet keinen Dialog")
        return []
    gruppen, knoepfe = gruppen_von(besuch)
    antwort = frage_gruppen(
        ki,
        gruppen,
        knoepfe,
        "Gerade ist die Tarifauswahl geöffnet. Antworte nur mit JSON "
        '{"tarif": nr|null, "bestaetigen": index|null}. tarif = Gruppe, deren Optionen '
        "Tarifnamen sind (nicht Bestätigen/Schließen); "
        "bestaetigen = Knopf, der die Wahl übernimmt, "
        "falls nötig.",
    )
    antwort = antwort if isinstance(antwort, dict) else {}
    nach_nr = {g["nr"]: g["_glieder"] for g in gruppen}
    nr, ok = antwort.get("tarif"), antwort.get("bestaetigen")
    if not (isinstance(nr, int) and nr in nach_nr):
        return []
    bestaetigen = (
        knoepfe[ok] if isinstance(ok, int) and 0 <= ok < len(knoepfe) else None
    )
    return [
        {**e, "_folge": [x for x in (oeffner, e, bestaetigen) if x]}
        for e in nach_nr[nr]
    ]


def lies_aus(ki: Ki, text: str, markiert: list[str]) -> dict:
    """Schritt 4: die KI füllt das Schema, der Code prüft jede Zahl."""
    antwort = ki.frage(
        "Lies aus dem Seitentext eines Handyshops das Angebot, das gerade gewählt "
        "ist (siehe „markiert“; andere Optionen im Text sind NICHT gewählt). "
        "Antworte nur mit JSON mit genau diesen Feldern: "
        + json.dumps(SCHEMA, ensure_ascii=False)
        + ". Beträge als Zahl mit Punkt. Preise immer OHNE Rückgabe-/Trade-in-Rabatt; "
        "einen solchen Rabatt nur in rueckgabe_rabatt_eur nennen. "
        "Erfinde nichts: was nicht im Text steht, "
        "ist null.",
        f"Auf der Seite markiert: {markiert}\n\nSeitentext:\n{text}",
        max_tokens=ANTWORT_MITTEL,
    )
    werte = {
        k: als_zahl(v) if k in ZAHLFELDER else v
        for k, v in (antwort if isinstance(antwort, dict) else {}).items()
    }
    falsch = [
        f
        for f in ZAHLFELDER
        if werte.get(f) is not None and not zahl_steht_da(werte[f], text)
    ]
    falsch += summen_fehler(werte)
    return {
        "werte": werte,
        "nicht_belegt": falsch,
        "belegt": bool(werte) and not falsch,
    }


def summen_fehler(w: dict) -> list[str]:
    """Rate + Tarif muss die Monatssumme ergeben, Anzahlung + Anschluss die
    einmalige Summe (je auf 2 Cent), sofern die Seite die Summe zeigt."""

    def z(f: str) -> float:
        return w.get(f) or 0.0

    fehler = []
    if (
        w.get("monatlich_gesamt_eur") is not None
        and abs(
            z("geraet_monatsrate_eur")
            + z("tarif_monatspreis_eur")
            - z("monatlich_gesamt_eur")
        )
        > 0.02
    ):
        fehler.append("summe_monatlich")
    if (
        w.get("einmalig_gesamt_eur") is not None
        and abs(
            z("einmalpreis_eur") + z("anschlusspreis_eur") - z("einmalig_gesamt_eur")
        )
        > 0.02
    ):
        fehler.append("summe_einmalig")
    return fehler


def als_zahl(wert: object) -> float | None:
    """Zahl aus einer KI-Antwort; "null", "" und Unlesbares werden None."""
    if isinstance(wert, bool) or wert is None:
        return None
    if isinstance(wert, (int, float)):
        return float(wert)
    text = str(wert).strip().replace("€", "").replace(" ", "")
    if "," in text:
        text = text.replace(".", "").replace(",", ".")
    try:
        return float(text)
    except ValueError:
        return None


def zahl_steht_da(wert: object, text: str) -> bool:
    """Wahr, wenn die Zahl in deutscher oder technischer Schreibweise im Text steht."""
    try:
        z = float(wert)
    except (TypeError, ValueError):
        return False
    kandidaten = {f"{z:.2f}".replace(".", ","), f"{z:.2f}"}
    if z == int(z):
        kandidaten |= {str(int(z)), f"{int(z)},-", f"{int(z)},–"}
    if z >= 1000 and z == int(z):
        kandidaten.add(f"{int(z):,}".replace(",", "."))
    if z >= 1000:
        kandidaten.add(
            f"{z:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")
        )
    return any(
        re.search(rf"(?<![\d,.]){re.escape(k)}(?![\d])", text) for k in kandidaten
    )


def gesamtkosten(w: dict) -> float | None:
    """Einmal + Anschluss + Raten + Tarif über max(Raten, Laufzeit) Monate."""

    def n(f: str) -> float:
        return float(w.get(f) or 0)

    tarif = n("tarif_monatspreis_eur")
    if not (n("einmalpreis_eur") or tarif or n("geraet_monatsrate_eur")):
        return None
    raten = int(n("raten_anzahl") or 0)
    h = max(raten, int(n("laufzeit_monate") or 0), 1 if tarif == 0 else 24)
    aktion = min(int(n("tarif_aktionsmonate") or 0), h)
    tarifsumme = aktion * n("tarif_aktionspreis_eur") + (h - aktion) * tarif
    return round(
        n("einmalpreis_eur")
        + n("anschlusspreis_eur")
        + raten * n("geraet_monatsrate_eur")
        + n("schlussrate_eur")
        + tarifsumme,
        2,
    )


def geraet(besuch: Besuch, ki: Ki, url: str, aus: Path, grenze: int) -> dict:
    print(f"Gerät: {url}")
    ergebnis = {"url": url, "soll": 0, "kombinationen": []}
    if not besuch.oeffne(url):
        ergebnis["fehler"] = "nicht geladen"
        return ergebnis
    wahl = erkenne(besuch, ki)
    achsen = [(a, wahl[a]) for a in ("tarif", "speicher", "laufzeit") if a in wahl]
    alle = list(itertools.product(*[[(a, e) for e in v] for a, v in achsen]))
    ergebnis["soll"] = len(alle) if achsen else 1
    ergebnis["gruppen"] = {a: [e["text"] for e in v] for a, v in achsen}
    for nr, kombi in enumerate(
        alle[:: max(1, len(alle) // grenze)][:grenze] if achsen else [()]
    ):
        if nr and not besuch.oeffne(url):
            break
        gewaehlt, ok = {}, True
        for art, element in kombi:
            ok = besuch.klicke(element) and ok
            gewaehlt[art] = besuch.zuletzt_geklickt
        ok = besuch.schliesse_dialog() and ok
        text = besuch.preistext()
        bild = aus / f"{hashlib.md5((url + str(nr)).encode()).hexdigest()[:10]}.png"
        besuch.seite.screenshot(path=str(bild), full_page=False)
        if not ok:
            ergebnis["kombinationen"].append(
                {
                    "werte": {},
                    "nicht_belegt": [],
                    "belegt": False,
                    "gewaehlt": gewaehlt,
                    "klicks_ok": False,
                    "bild": bild.name,
                    "gesamtkosten": None,
                }
            )
            print(f"  {gewaehlt} -> NICHT geklickt, nicht ausgelesen")
            continue
        auslese = lies_aus(ki, text, besuch.markiert())
        auslese.update(
            gewaehlt=gewaehlt,
            klicks_ok=ok,
            adresse=besuch.seite.url,
            bild=bild.name,
            gesamtkosten=gesamtkosten(auslese["werte"]),
        )
        ergebnis["kombinationen"].append(auslese)
        zeichen = (
            "belegt" if auslese["belegt"] else f"NICHT belegt {auslese['nicht_belegt']}"
        )
        print(f"  {gewaehlt} -> {auslese['gesamtkosten']} € ({zeichen})")
    return ergebnis


def groessen(ki: Ki) -> str:
    """Größe und Dauer jedes KI-Aufrufs dieses Laufs (Token grob: Zeichen / 3)."""
    m = ki.messung
    if not m:
        return "Keine neuen KI-Aufrufe (alles aus dem Zwischenspeicher)."
    ein = sum(x["ein_token_ca"] for x in m)
    zeilen = [
        f"KI-Last: {len(m)} Aufrufe, Eingabe ca. {ein} Token, "
        f"größter Aufruf ca. {max(x['ein_token_ca'] for x in m)} Token, "
        f"max_tokens höchstens {max(x['max_tokens'] for x in m)}.",
        "",
        "| Aufruf | Eingabe (Token ca.) | max_tokens | Antwort (Zeichen) | Sekunden |",
        "|---|---|---|---|---|",
    ]
    for i, x in enumerate(m, 1):
        zeilen.append(
            f"| {i} | {x['ein_token_ca']} | {x['max_tokens']} | "
            f"{x['aus_zeichen']} | {x['sekunden']} |"
        )
    return "\n".join(zeilen)


def bericht(ergebnisse: list[dict], ki: Ki, dauer: float) -> str:
    zeilen = [
        "# PoC „Eine Methode“: Ergebnis",
        "",
        f"Modell: {ki.modell}, KI-Aufrufe: {ki.aufrufe}, Dauer: {dauer / 60:.1f} min",
        "",
        groessen(ki),
        "",
        "| Gerät | Soll | geklickt | belegt | Gruppen |",
        "|---|---|---|---|---|",
    ]
    for e in ergebnisse:
        k = e["kombinationen"]
        gruppen = "; ".join(f"{a}: {len(v)}" for a, v in e.get("gruppen", {}).items())
        zeilen.append(
            f"| {e['url']} | {e['soll']} | {len(k)} | "
            f"{sum(x['belegt'] for x in k)} | {gruppen or e.get('fehler', '-')} |"
        )
    zeilen += ["", "## Ausgelesene Angebote", ""]
    for e in ergebnisse:
        for x in e["kombinationen"]:
            zeilen.append(
                f"- {x['werte'].get('geraet')} {x['gewaehlt']}: "
                f"{x['gesamtkosten']} € gesamt, belegt={x['belegt']}, Bild {x['bild']}"
            )
    return "\n".join(zeilen) + "\n"


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--start", required=True, help="Übersichtsseite der Smartphones")
    ap.add_argument("--geraete", type=int, default=3)
    ap.add_argument("--kombis", type=int, default=12, help="höchstens je Gerät")
    ap.add_argument("--modell", default=None)
    ap.add_argument("--aus", default="outputs/poc")
    ap.add_argument("--rpm", type=float, default=10, help="KI-Aufrufe je Minute")
    ap.add_argument("--sichtbar", action="store_true", help="Browserfenster zeigen")
    args = ap.parse_args()
    aus = Path(args.aus) / urlsplit(args.start).netloc
    aus.mkdir(parents=True, exist_ok=True)
    ki = Ki(args.modell, aus / "ki_cache.json", args.rpm)
    beginn = time.time()
    with sync_playwright() as pw:
        besuch = Besuch(pw, args.start, args.sichtbar)
        urls = entdecke(besuch, ki, args.start, args.geraete)
        ergebnisse = [
            geraet(besuch, ki, urljoin(args.start, u), aus, args.kombis) for u in urls
        ]
        besuch.browser.close()
    (aus / "ergebnis.json").write_text(
        json.dumps(ergebnisse, ensure_ascii=False, indent=1)
    )
    text = bericht(ergebnisse, ki, time.time() - beginn)
    (aus / "bericht.md").write_text(text)
    print("\n" + text)
    return 0 if urls else 1


if __name__ == "__main__":
    sys.exit(main())
