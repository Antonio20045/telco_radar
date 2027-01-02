"""Vollstaendigkeits-Tor fuer den Telco-Radar-Geraetebau.

Ein Skript, ein Urteil (GRUEN/ROT), eine Liste benannter Luecken.
Laeuft nach jedem Bau. ROT haelt die Zeilen des genannten Anbieters
zurueck: Er behaelt seinen letzten Stand (`gescheiterte_anbieter`), die
anderen erscheinen. Was das Tor keinem Anbieter zuordnen kann, heisst
"alle" und haelt den ganzen Lauf auf.

Die 8 Regeln (jeweils ein Befund, ROT heisst: Anbieter zurueckgehalten):

1. Soll gegen Ist je Anbieter: die eigene Liste des Shops gegen die
   gebauten Zeilen. Stimmt es nicht ueberein, nennt das Tor die
   fehlenden Modelle.
2. Zweite, unabhaengige Liste je Anbieter (Sitemap oder die Anzahl,
   die der Shop selbst nennt) gegen das Soll. Widerspruch heisst ROT.
3. Summen-Tor je Zeile (Stichprobe, 3 je Anbieter): unsere Summe
   gegen die Summe, die der Shop selbst nennt - Telekom
   (Summen-Probe des Leser-Laufs gegen totalPrices: einmalige Zahlung
   + monatliche Bündelsumme je Ratenstufe; die rohe Produktseite
   liefert ohne Browser keine Preisdaten), Tarifwelt
   (oneTimeCosts.totalAmount + 24 x monthlyCosts.totalAmount),
   congstar (paymentVariants[].total), Vodafone
   (totalMonthlyRatePrice + Geraete-total), o2 (totalPrice +
   monthlyCharges). Abweichung heisst: Zeile wird nicht
   veroeffentlicht. Versand steht in keiner Shop-Summe - er bleibt
   ein extern belegter Festwert je Anbieter und wird je Lauf gegen
   seine Quelle (config/versandkosten.yaml) geprueft.
4. Nichts wird still uebersprungen: jedes uebersprungene Modell und
   jede uebersprungene Zeile steht mit Grund in einer Lueckenliste.
   Ein Sprung ohne Grund heisst ROT. Eine Luecke zaehlt nur mit
   Shop-belegtem Grund (z. B. "nicht vorraetig") - eine eigene
   Filter- oder Leser-Entscheidung heisst ROT.
5. Jeder Preis hat einen Beleg (Quelle + Abrufzeit). Ein Preis ohne
   Beleg kommt nicht in die Tabelle.
6. Stichproben als Tor: 3 Preise je Anbieter werden gegen die
   sichtbare Seite bzw. die Shop-Daten geprueft (derselbe Neuabruf
   wie Regel 3). Eine Abweichung heisst ROT.
7. Vergleich mit der Tabelle von gestern: Eine Zeile, deren Wegfall
   oder Preissprung ueber 25 % der Shop heute nicht belegt, bleibt
   mit ihrem alten Datum stehen, hoechstens 7 Tage.
8. Alle Zahlen in der Zusammenfassung werden aus der Tabelle selbst
   neu gezaehlt, nie aus einer Zusammenfassung abgeschrieben. Die
   Tabelle nennt immer ihre Zaehlbasis (z. B. "55 von 55 aus der
   Shop-Liste, Stand ..."). Jede Zeilensumme wird mit der einen
   Rechenregel (tco_kosten.kosten_ueber) aus ihren eigenen Bausteinen
   neu gerechnet.

Erster Testfall (Young): Telekom liefert Young mit Geraet (S/M/L/XL
Young, zwei Phasen, tariffCategoryId=page-1679), der Leser ruft es
nur nicht ab - 14 Modelle benannt. o2 Young ist nicht belegbar, wo
es ausfiel (kein young_*-Zaehler in den Outputs) - der Young-Lauf
muss nachweisbar sein (Zaehler erhalten). Young steht in der
Soll-Pruefung, damit es nie wieder unbemerkt vorbeigehen kann.

Start im Repo-Wurzelverzeichnis:
    ~/workspace/telco-radar/venv/bin/python \\
        outputs/poc-daten/teile/tor.py [--ohne-abruf]

Ergebnis: outputs/poc-daten/tor-ergebnis.json (Maschine) und
outputs/poc-daten/tor-bericht.md (Mensch, deutsch).
Rueckgabe 0 = GRUEN, 1 = ROT (oder unvollstaendig geprueft).

Hinweis VM: Die Umgebungsvariable NO_PROXY enthaelt hier [::1],
was httpx mit "Invalid port" scheitern laesst. Das Tor setzt
NO_PROXY selbst auf localhost,127.0.0.1, bevor httpx geladen wird.
"""

from __future__ import annotations

import argparse
import csv
import json
import os
import re
import subprocess
import sys
import time
import xml.etree.ElementTree as ET
from datetime import date, datetime, timezone
from pathlib import Path
from types import SimpleNamespace
from urllib.parse import urlparse, parse_qs

# Vor jedem httpx-Import: NO_PROXY reparieren (siehe Modul-Docstring).
os.environ["NO_PROXY"] = "localhost,127.0.0.1"
os.environ["no_proxy"] = "localhost,127.0.0.1"

ROOT = Path(__file__).resolve().parents[3]
TEILE = ROOT / "outputs" / "poc-daten" / "teile"
AUSGABE = ROOT / "outputs" / "poc-daten"
BERICHT = AUSGABE / "tor-bericht.md"
ERGEBNIS = AUSGABE / "tor-ergebnis.json"
SOLL_TELEKOM = AUSGABE / "tor-soll-telekom.json"
HEUTE = date.today().isoformat()

sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(TEILE))

import yaml  # noqa: E402
from telco_radar.collect.geraete import (  # noqa: E402
    congstar, o2, tarifwelt, telekom, vodafone,
)
from telco_radar.collect.geraete.basis import GeraeteAbrufFehler  # noqa: E402
from telco_radar.collect.http import SchutzAntwort  # noqa: E402
from telco_radar.collect.geraete.o2_referenz import modellname  # noqa: E402
from telco_radar.collect.geraete.tarifwelt_modelle import (  # noqa: E402
    AUSGESCHLOSSEN,
    AUSSCHLUSS_GRUND,
    MODELL_SLUGS,
)
from telco_radar.geraete_abruf import hole_fabrik, hole_fuer_anbieter  # noqa: E402
from telco_radar.geraete_model import normalisiere  # noqa: E402
from telco_radar.tco_kosten import kosten_ueber  # noqa: E402

import neu_berechnen as _nb  # noqa: E402  (_buendel/_phasen wiederverwenden)
import o2_nachmessen as _o2nm  # noqa: E402  (bestaetigt, konfiguration)
from zeilen import anbieter_schluessel, zeilen_schluessel  # noqa: E402

TOLERANZ = 0.01          # Cent-Toleranz bei Summenvergleichen
PREIS_SPRUNG = 0.25      # Preisänderung über 25 % braucht einen Grund
# Verliert ein Anbieter an einem Tag mehr Zeilen, glaubt das Tor keinem
# gemeldeten Wegfall. Gemessen 11.12.2026 bis 01.01.2027: normal höchstens
# 19 %, bei der unvollständigen Telekom-Antwort vom 01.01. waren es 69 %.
MASSENWEGFALL = 0.30
MASSENWEGFALL_AB_ZEILEN = 50  # darunter sagt ein Anteil nichts
MAX_BELEG_ALTER_TAGE = 7  # ein Preisbeleg darf höchstens 7 Tage alt sein

# congstar: dieselben Filter wie congstar_lauf.finde_geraete
GERAET_URL_RE = re.compile(r"^https://www\.congstar\.de/geraete/[^/]+/[^/]+/$")
AUSSCHLUSS = ("-watch-", "/airpods-", "-ipad-", "-galaxy-tab-", "-buds",
              "/anio/", "/xplora/")
# o2: derselbe Zubehör-Filter wie o2_lauf.ist_zubehoer
_BUENDEL_RE = re.compile(r"\bmit\b", re.IGNORECASE)

LISTE_VODAFONE = (
    "https://api.vodafone.de/glados/v2/hardware/v2"
    "?businessTransaction=newContract&salesChannel=Online.Consumer"
)
KATALOG_O2 = (
    "https://www.o2online.de/e-shop/rest/catalog/o2shop/privatkunden"
    "/ratenzahlung/default/__not-specified__/__not-specified__"
    "/__not-specified__"
)
SITEMAP_CONGSTAR = "https://www.congstar.de/sitemap/devices.xml"
UEBERSICHT_CONGSTAR = "https://www.congstar.de/geraete/"
KATEGORIE_TELEKOM = "https://www.telekom.de/shop/geraete/smartphones/ohne-vertrag"
SITEMAP_O2_ESHOP = "https://www.o2online.de/e-shop/sitemap.xml"
ROBOTS_VODAFONE = "https://www.vodafone.de/robots.txt"
KENNUNG_TARIFWELT = "TelcoRadar/1.0 (+https://telco-radar.onrender.com/ueber)"
DETAIL_TARIFWELT = "https://tarife-api2.mediamarkt.de/v1/productdetail/{slug}"

# Telekom Young: IDs aus dem Fixture tests/fixtures/geraete/
# telekom_young_tarife_20261123.json (S/M/L/XL Young, zwei Phasen).
YOUNG_TELEKOM_IDS = {"MF_17731": "S Young", "MF_17737": "M Young",
                     "MF_17743": "L Young", "MF_17749": "XL Young"}
YOUNG_TELEKOM_KATEGORIE = "page-1679"

# Tabelle: Anbieterwerte -> Anbieter-Schlüssel (Tarifwelt hat 3 Netz-Zeilen).
BEFUNDE: list[dict] = []
WEITERGEFUEHRT: list[dict] = []
"""Zeilen von gestern, die stehen bleiben, weil der Shop heute weder ihren
Preis noch ihren Wegfall belegt hat. `preise_holen.py` trägt sie ein."""
EINGEBROCHEN: list[str] = []
"""Anbieter mit einem Massenwegfall; `preise_holen.py` endet dann rot."""


def befund(regel: int, anbieter: str, art: str, text: str) -> None:
    """Ein Befund. art: ROT (Anbieter bleibt auf altem Stand), OK (geprüft, in Ordnung),
    LUECKE (benannte Lücke mit Shop-belegtem Grund, kein Fehler)."""
    BEFUNDE.append({"regel": regel, "anbieter": anbieter, "art": art,
                    "text": text})


def rot(regel: int, anbieter: str, text: str) -> None:
    befund(regel, anbieter, "ROT", text)


def rot_je_anbieter(regel: int, faelle: list[tuple[dict, str]],
                    text: str) -> None:
    """Zeilen-Befunde je Anbieter: Eine falsche Zeile hält nur die
    Zeilen ihres Anbieters zurück."""
    je_anbieter: dict[str, list[str]] = {}
    for zeile, fall in faelle:
        je_anbieter.setdefault(
            anbieter_schluessel(zeile.get("anbieter") or ""), []).append(fall)
    for anbieter, eigene in je_anbieter.items():
        rot(regel, anbieter, f"{len(eigene)} {text}, z. B. {eigene[:3]}")


def _zu_alt(zeile: dict) -> bool:
    """Darf der Preis wegen seines Alters nicht länger stehen bleiben?"""
    try:
        tag = date.fromisoformat((zeile.get("abgerufen_am") or "")[:10])
    except ValueError:
        return True
    return (date.fromisoformat(HEUTE) - tag).days > MAX_BELEG_ALTER_TAGE


def weiterfuehren(zeilen: list[dict], text: str) -> None:
    """Zeilen von gestern mit ihrem alten Datum stehen lassen, höchstens
    `MAX_BELEG_ALTER_TAGE` lang. `text` nennt den Grund."""
    bleibt = [z for z in zeilen if not _zu_alt(z)]
    bekannt = {zeilen_schluessel(z) for z in WEITERGEFUEHRT}
    WEITERGEFUEHRT.extend(
        z for z in bleibt if zeilen_schluessel(z) not in bekannt)
    if bleibt:
        luecke(7, "alle", f"{len(bleibt)} Zeilen von gestern "
               f"weitergeführt: {text}")
    if len(bleibt) < len(zeilen):
        luecke(7, "alle", f"{len(zeilen) - len(bleibt)} Zeilen entfallen, "
               f"zuletzt vor über {MAX_BELEG_ALTER_TAGE} Tagen belegt: {text}")


def ok(regel: int, anbieter: str, text: str) -> None:
    befund(regel, anbieter, "OK", text)


def luecke(regel: int, anbieter: str, text: str) -> None:
    befund(regel, anbieter, "LUECKE", text)


def norm(name: str) -> str:
    return " ".join(str(name or "").split()).lower()


def zahl(text) -> float | None:
    text = (text or "").strip() if isinstance(text, str) else text
    if text is None or text == "":
        return None
    try:
        return float(text)
    except (TypeError, ValueError):
        return None


def nah(a: float | None, b: float | None, toleranz: float = TOLERANZ) -> bool:
    if a is None or b is None:
        return False
    return abs(a - b) <= toleranz


def lese_csv(pfad: Path) -> list[dict]:
    with open(pfad, newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def lese_json(pfad: Path) -> dict:
    with open(pfad, encoding="utf-8") as f:
        return json.load(f)


def lade_quellen() -> dict:
    with open(ROOT / "config" / "geraete_quellen.yaml", encoding="utf-8") as f:
        return {a["name"]: a for a in yaml.safe_load(f)["anbieter"]}


def lade_http_cfg() -> dict:
    with open(ROOT / "config" / "settings.yaml", encoding="utf-8") as f:
        return yaml.safe_load(f).get("http", {})


def uhr() -> datetime:
    return datetime.now(timezone.utc)


def loch(http_cfg: dict, quellen: dict, name: str, timeout: int | None = None):
    """Abruf mit Bremsung (robots.txt, Rate-Limit) für einen Anbieter."""
    cfg = dict(http_cfg)
    if timeout:
        cfg["timeout_seconds"] = timeout
    roh = hole_fabrik(cfg)
    eintrag = quellen.get(name) or {}
    anbieter = SimpleNamespace(
        user_agent=(eintrag.get("user_agent") or "").strip(),
        rate_limit_sekunden=float(eintrag.get("rate_limit_sekunden") or 0.0),
    )
    return hole_fuer_anbieter(roh, anbieter, uhr)


def hole_mit_wiederholung(hole, url: str, warte=time.sleep, **kwargs):
    """Ein Tor-Neuabruf; reinen Serverfehler begrenzt wiederholen.

    Die Tarifwelt-Neuabrufe des Tors laufen `einmalig=True` (eine
    Anfrage, ehrliche Kennung, kein Wechsel). Ein vorübergehender
    HTTP 500/502/503 ohne Challenge darf darum nicht den Tageslauf
    kippen: höchstens 3 Versuche mit Pause, gleiche Kennung. Eine
    Schutzantwort (`schutz`-Merkmal, 403/406/429) wird nie wiederholt
    und bleibt, was sie ist: Blockade, kein Wegfall-Beleg. Bleibt es
    beim Serverfehler, steht die letzte Antwort da und das Tor urteilt
    ROT mit Grund."""
    antwort = None
    for versuch in range(1, 4):
        antwort = hole(url, **kwargs)
        status = antwort[0] if antwort else None
        if status not in (500, 502, 503) or getattr(antwort, "schutz", False):
            return antwort
        if versuch < 3:
            warte((4.0, 9.0)[versuch - 1])
    return antwort


def _congstar_uebersicht_urls(text: str) -> set[str]:
    """Geräte-Adressen aus der congstar-Übersicht /geraete/.

    Die Übersicht nennt die Geräte als relative Links
    (href="/geraete/<marke>/<slug>/?deviceVariantId=..."),
    serverseitig gerendert - absolute Adressen sucht man dort
    vergeblich (das war der alte ROT-Befund). Nur echte
    Geräte-Adressen (Buchstaben/Ziffern/Bindestrich): die Seite
    enthält auch Markdown-Reste wie ".../geraete/tablet/)**/" -
    die sind keine Adressen. Zubehör-Filter wie im Leser."""
    gefunden = set(re.findall(
        r"https://www\.congstar\.de/geraete/[^\"' ]+/?", text or ""))
    gefunden |= {
        "https://www.congstar.de" + pfad
        for pfad in re.findall(
            r'href="(/geraete/[a-z0-9\-]+/[a-z0-9\-]+/)', text or "")
    }
    gueltig = re.compile(
        r"^https://www\.congstar\.de/geraete/[a-z0-9\-]+/[a-z0-9\-]+/$")
    uebersicht = set()
    for u in gefunden:
        u = u if u.endswith("/") else u + "/"
        if gueltig.match(u) and not any(a in u for a in AUSSCHLUSS):
            uebersicht.add(u)
    return uebersicht


def _congstar_angebot(url: str, hole) -> bool | None:
    """Liefert die Produktseite noch ein Angebot? Geprüft mit
    demselben Leser wie der Lauf (congstar.lies_buendel).

    True: Bündel gelesen. False: kein Angebot (HTTP 404 oder echte
    congstar-Seite ohne Bündelantwort, z. B. congstars „Error
    404"-Seite mit HTTP 200 für aus dem Verkauf genommene Geräte -
    der Leser wirft dafür KeineBuendelantwort). None: nicht prüfbar
    (Blockade/Abruffehler/Seite ohne Nutzlast) - dann ist nichts
    belegt."""
    try:
        status, text = hole(url)
    except Exception:  # noqa: BLE001 - Blockade ist kein Beleg
        return None
    if status == 404:
        return False
    if not 200 <= status < 300:
        return None
    try:
        saetze = congstar.lies_buendel(text or "", url)
    except congstar.KeineBuendelantwort:
        return False
    except Exception:  # noqa: BLE001 - unlesbar ist kein Beleg
        return None
    return bool(saetze)


def _congstar_leser_ausgang(url: str, daten: dict | None) -> str | None:
    """Was der Leser dieses Laufs fuer ein Modell ohne Zeilen frisch
    gemessen hat (congstar.json, modelle_ohne_zeilen.ausgang):
    „kein_angebot" (HTTP 404 / Seite ohne Buendelantwort),
    „blockiert" (Schutzantwort), „keine_zeilen" (Plaene da, keine
    Zeilen) oder „fehler". None: der Leser hat das Modell nicht als
    ohne Zeilen gefuehrt (Zeilen da oder gar nicht versucht).

    Aeltere congstar.json ohne ausgang-Feld (Lauf #10, 15.12.2026)
    wird streng am Grund eingeordnet - nur die eindeutigen Enden
    zaehlen, alles andere ist „fehler" und belegt nichts."""
    cg_json = ((daten or {}).get("teile_json") or {}).get("congstar") or {}
    for eintrag in cg_json.get("modelle_ohne_zeilen") or []:
        if str(eintrag.get("url") or "") != url:
            continue
        ausgang = str(eintrag.get("ausgang") or "")
        if ausgang in ("kein_angebot", "blockiert", "keine_zeilen",
                       "fehler"):
            return ausgang
        grund = str(eintrag.get("grund") or "")
        if grund.endswith("keine Buendelantwort") or \
                grund.endswith(": HTTP 404"):
            return "kein_angebot"
        if re.search(r": HTTP (403|406|429|503)$", grund) or \
                "SchutzAntwort" in grund:
            return "blockiert"
        if grund.endswith(": keine Buendel gelesen"):
            return "keine_zeilen"
        return "fehler"
    return None


def _congstar_verkaufswegfall(url: str, http_cfg: dict, quellen: dict,
                              live: dict,
                              daten: dict | None = None) -> str | None:
    """Belegtext, wenn ein Sitemap-Gerät belegt aus dem Verkauf ist:
    es steht nicht mehr in der Übersicht UND seine Produktseite
    liefert kein Angebot mehr (congstar lässt weggefallene Geräte
    in der Sitemap stehen, iPhone 17e am 14.12.2026: Übersicht 32,
    Sitemap 33, Produktseite „Error 404" ohne Bündel).

    Der Angebots-Beleg ist zuerst das, was der Leser dieses Laufs
    selbst frisch gemessen hat (congstar.json, Ausgang
    „kein_angebot"): In Lauf #10 (15.12.2026) hatte der Leser das
    genau so belegt, aber der zweite Abruf des Tors lieferte keinen
    Beleg mehr (Blockade in der Lauf-Umgebung) und vetoete den
    vorhandenen Beleg - 9 ROT fuer ein belegtes Wegfallen. Der
    Neuabruf bleibt zusaetzliche Bestaetigung: Zeigt er Preise, ist
    das ein Widerspruch und es bleibt ROT; wird er blockiert,
    vetoet er den Lauf-Beleg nicht. War der Leser selbst blockiert
    oder fehlerhaft, bleibt es ROT - Blockade belegt nichts, auch
    nicht per Neuabruf. Nur wenn der Leser das Modell gar nicht als
    ohne Zeilen gefuehrt hat, entscheidet der Neuabruf allein.
    Sonst None: steht das Gerät wieder in der Übersicht oder
    liefert die Seite Preise, ist das Fehlen in der Tabelle ein
    Fehler (ROT), keine Lücke. Übersicht und Prüfung werden je
    Lauf zwischengespeichert."""
    cg = live.setdefault("congstar", {})
    cache = cg.setdefault("wegfall_geprueft", {})
    if url in cache:
        return cache[url]
    beleg = None
    uebersicht = cg.get("uebersicht_urls")
    if uebersicht is None:
        try:
            status, text = loch(http_cfg, quellen, "congstar")(
                UEBERSICHT_CONGSTAR)
            if 200 <= status < 300:
                uebersicht = _congstar_uebersicht_urls(text)
                cg["uebersicht_urls"] = uebersicht
        except Exception:  # noqa: BLE001 - ohne Übersicht kein Beleg
            uebersicht = None
    if uebersicht and url not in uebersicht:
        ausgang = _congstar_leser_ausgang(url, daten)
        if ausgang == "kein_angebot":
            hole = loch(http_cfg, quellen, "congstar")
            neuabruf = _congstar_angebot(url, hole)
            if neuabruf is False:
                beleg = (f"nicht in der Übersicht, Produktseite ohne "
                         f"Angebot (Leser des Laufs und Neuabruf "
                         f"{HEUTE})")
            elif neuabruf is None:
                beleg = (f"nicht in der Übersicht, Produktseite ohne "
                         f"Angebot (Leser des Laufs {HEUTE}, Neuabruf "
                         f"nicht prüfbar)")
            # neuabruf True: Seite liefert wieder Preise - Widerspruch,
            # kein Beleg, bleibt ROT.
        elif ausgang is None:
            hole = loch(http_cfg, quellen, "congstar")
            if _congstar_angebot(url, hole) is False:
                beleg = (f"nicht in der Übersicht, Produktseite ohne "
                         f"Angebot (Neuabruf {HEUTE})")
        # ausgang blockiert/fehler/keine_zeilen: der Leser hat kein
        # „kein Angebot" gemessen - kein Beleg, bleibt ROT.
    cache[url] = beleg
    return beleg


def _tarifwelt_detail_url(zeile: dict) -> str:
    """Detail-Adresse der Tarifwelt-Schnittstelle zu einer Tabellen-
    Zeile: Modell-Slug aus der Beleg-Adresse, Speicher und die IDs
    (ogi/ofi/tfi/hwi) aus ihren Fragen - dieselbe Adresse, die der
    Leser abgerufen hat. Regel 3 (Stichprobe) und Regel 7 (Sprung-
    Bestätigung) rufen sie erneut ab."""
    url = zeile.get("quelle_url") or ""
    teile = urlparse(url)
    slug = teile.path.rstrip("/").rsplit("/", 1)[-1]
    fragen = parse_qs(teile.query)

    def _eins(name: str) -> str:
        werte = fragen.get(name) or []
        return werte[0] if werte else ""

    speicher = _eins("speicher") or str(
        int(zahl(zeile.get("speicher_gb")) or 0))
    return (DETAIL_TARIFWELT.format(slug=slug)
            + f"?storage={speicher}"
            + f"&ogi={_eins('ogi')}&ofi={_eins('ofi')}"
            + f"&tfi={_eins('tfi')}&hwi={_eins('hwi')}")


def stichprobe(zeilen: list[dict], anzahl: int = 3) -> list[dict]:
    """Feste Stichprobe: erste, mittlere, letzte Zeile (sortiert) -
    damit ist die Prüfung bei jedem Lauf dieselbe."""
    sortiert = sorted(
        zeilen,
        key=lambda z: (z.get("geraet") or "", z.get("tarif_name") or "",
                       z.get("zahlweise") or "", z.get("laufzeit_monate") or ""),
    )
    if not sortiert:
        return []
    if len(sortiert) <= anzahl:
        return sortiert
    auswahl = [sortiert[0], sortiert[len(sortiert) // 2], sortiert[-1]]
    # Vodafone: eine Young-Zeile muss dabei sein (Young ist der Testfall).
    if not any((z.get("kundengruppe") or "").strip().lower() == "young"
               for z in auswahl):
        young = [z for z in sortiert
                 if (z.get("kundengruppe") or "").strip().lower() == "young"]
        if young:
            auswahl[-1] = young[0]
    return auswahl


# ----------------------------------------------------------------------
# Tabelle laden (einmal, für alle Regeln)
# ----------------------------------------------------------------------

def lade_tabelle() -> dict:
    tabelle = lese_csv(AUSGABE / "tabelle-alle.csv")
    teile_csv = {}
    teile_json = {}
    for stamm in ("vodafone", "o2", "telekom", "congstar", "tarifwelt"):
        teile_csv[stamm] = lese_csv(TEILE / f"{stamm}.csv")
        teile_json[stamm] = lese_json(TEILE / f"{stamm}.json")
    zusammenfassung = lese_json(AUSGABE / "zusammenfassung-alle.json")
    with open(ROOT / "config" / "versandkosten.yaml", encoding="utf-8") as f:
        versand = yaml.safe_load(f).get("anbieter") or {}
    return {"tabelle": tabelle, "teile_csv": teile_csv,
            "teile_json": teile_json, "zusammenfassung": zusammenfassung,
            "versand": versand}


def luecken_text(teile_json: dict, stamm: str) -> str:
    """Alle Lückentexte eines Anbieters als ein Text (zum Suchen)."""
    eintrag = teile_json.get(stamm) or {}
    luecken = eintrag.get("luecken") or {}
    return "\n".join(str(k) for k in luecken)


# ----------------------------------------------------------------------
# Regel 4: Nichts wird still übersprungen (nur Tabelle, kein Abruf)
# ----------------------------------------------------------------------

def regel4_tabelle(daten: dict) -> dict:
    tabelle = daten["tabelle"]
    teile_json = daten["teile_json"]
    # a) Zeilen ohne Summe brauchen eine benannte Lücke, Zeilen mit
    #    Summe dürfen keine Lücke haben.
    ohne_summe_ohne_luecke = []
    mit_summe_mit_luecke = []
    negativ = []
    unvollstaendig = []
    for zeile in tabelle:
        summe = (zeile.get("gesamtkosten_eur") or "").strip()
        luecke_text = (zeile.get("luecke") or "").strip()
        if not summe and not luecke_text:
            ohne_summe_ohne_luecke.append((zeile, zeile.get("sku_id") or "?"))
        if summe and luecke_text:
            mit_summe_mit_luecke.append((zeile, zeile.get("sku_id") or "?"))
        for feld in ("tarif_monatlich", "geraet_monatsrate",
                     "geraet_zuzahlung", "anschlusspreis", "tarif_listenpreis"):
            wert = zahl(zeile.get(feld))
            if wert is not None and wert < 0:
                negativ.append((zeile, f"{zeile.get('sku_id')}: {feld}={wert}"))
        if summe:
            fehlt = [f for f in ("tarif_monatlich", "geraet_zuzahlung",
                                 "anschlusspreis")
                     if zahl(zeile.get(f)) is None]
            if (zeile.get("zahlweise") or "") not in (
                    "Einmalzahlung", "Einmalzahlung mit Tarif") and \
                    zahl(zeile.get("geraet_monatsrate")) is None:
                fehlt.append("geraet_monatsrate")
            if fehlt:
                unvollstaendig.append((zeile,
                    f"{zeile.get('sku_id')}: fehlt {', '.join(fehlt)}"))
    if ohne_summe_ohne_luecke:
        rot_je_anbieter(4, ohne_summe_ohne_luecke,
                        "Zeilen ohne Summe und ohne benannte Lücke")
    else:
        ok(4, "alle", "Jede Zeile ohne Summe hat eine benannte Lücke.")
    rot_je_anbieter(4, mit_summe_mit_luecke,
                    "Zeilen mit Summe tragen trotzdem eine Lücke")
    rot_je_anbieter(4, negativ, "negative Preise")
    rot_je_anbieter(4, unvollstaendig,
                    "Zeilen mit Summe haben fehlende Bausteine")
    # b) Doppelte Zeilenschlüssel (gleiche Kombination zweimal).
    gesehen: dict = {}
    doppelt = []
    for zeile in tabelle:
        schluessel = zeilen_schluessel(zeile)
        if schluessel in gesehen:
            doppelt.append((zeile, str(schluessel)))
        gesehen[schluessel] = True
    if doppelt:
        rot_je_anbieter(4, doppelt, "doppelte Zeilen")
    else:
        ok(4, "alle", "Keine doppelte Zeile.")
    # c) Young-Zählung je Anbieter (Testfall).
    young_je_anbieter: dict[str, int] = {}
    for zeile in tabelle:
        if (zeile.get("kundengruppe") or "").strip().lower() == "young":
            schluessel = anbieter_schluessel(zeile.get("anbieter") or "")
            young_je_anbieter[schluessel] = \
                young_je_anbieter.get(schluessel, 0) + 1
    for stamm, name in (("vodafone", "Vodafone"), ("o2", "o2"),
                        ("telekom", "Telekom"), ("congstar", "congstar"),
                        ("tarifwelt", "Tarifwelt")):
        anzahl = young_je_anbieter.get(stamm, 0)
        befund(4, name, "OK" if anzahl or stamm in ("congstar",) else "ROT",
               f"Young-Zeilen: {anzahl}" + (
                   " (Shop bietet kein Young mit Gerät an)"
                   if stamm == "congstar" else ""))
    # d) Telekom Young: Jedes Modell braucht Young-Zeilen oder eine
    #    benannte Young-Lücke - sonst geht Young still vorbei. (Früher
    #    zählte diese Prüfung „Young-Tarif nicht belegt"-Lücken gegen
    #    die Modellzahl - seit Young bei allen 55 Modellen steht, war
    #    sie falsch: 0 Lücken hiess 55 stumme Modelle.)
    telekom_json = teile_json.get("telekom") or {}
    telekom_luecken = telekom_json.get("luecken") or {}
    telekom_modelle = {z.get("geraet") or ""
                       for z in daten["teile_csv"]["telekom"]}
    young_modelle = {z.get("geraet") or ""
                     for z in daten["teile_csv"]["telekom"]
                     if (z.get("kundengruppe") or "").strip().lower() == "young"}
    stumm = sorted(
        m for m in telekom_modelle - young_modelle
        if not any(str(k).startswith(f"Telekom {m}: Young")
                   for k in telekom_luecken)
    )
    if stumm:
        rot(4, "Telekom", f"Young: {len(stumm)} Modelle ohne "
            f"Young-Zeilen und ohne benannte Young-Lücke: {stumm[:5]} - "
            f"Young geht dort still vorbei (Shop liefert Young mit "
            f"Gerät: S/M/L/XL, tariffCategoryId={YOUNG_TELEKOM_KATEGORIE}, "
            f"IDs {', '.join(sorted(YOUNG_TELEKOM_IDS))}).")
    else:
        ok(4, "Telekom", f"Young: {len(young_modelle)} Modelle mit "
           "Young-Zeilen - kein Modell geht still vorbei.")
    # e) o2 Young: kein Zähler in den Outputs - nicht nachweisbar.
    o2_json = teile_json.get("o2") or {}
    o2_text = json.dumps(o2_json, ensure_ascii=False)
    if "young" not in o2_text.lower():
        rot(4, "o2", "Young-Lauf nicht nachweisbar: kein young_*-Zähler "
            "in den Outputs (o2.json). Nicht unterscheidbar, ob kein "
            "Gerät einen Young-Link hatte, die 600-s-Reserve aufgebraucht "
            "war oder die Young-Referenz scheiterte - Zähler erhalten.")
    # f) Eigene Filter-Entscheidungen sind keine Shop-Lücken.
    tarifwelt_luecken = (teile_json.get("tarifwelt") or {}).get("luecken") or {}
    if tarifwelt_luecken.get("aussortiert: Tarifname mit young"):
        rot(4, "Tarifwelt", f"{tarifwelt_luecken['aussortiert: Tarifname mit young']} "
            "Young-Tarife existieren im Shop und werden aussortiert "
            "(Leser-Entscheidung, keine Shop-Lücke).")
    if tarifwelt_luecken.get("aussortiert: unbekanntes Netz"):
        rot(4, "Tarifwelt", f"{tarifwelt_luecken['aussortiert: unbekanntes Netz']} "
            "Tarife mit unbekanntem Netz aussortiert (Shop liefert sie, "
            "wir kennen nur o2 / freenet-Telekom / freenet-Vodafone - "
            "welche Netze sind das?).")
    return young_je_anbieter


# ----------------------------------------------------------------------
# Regel 5: Jeder Preis hat einen Beleg (nur Tabelle, kein Abruf)
# ----------------------------------------------------------------------

def regel5_belege(daten: dict) -> None:
    tabelle = daten["tabelle"]
    ohne_quelle = []
    ohne_datum = []
    alt = []
    fremd = []
    heute = date.fromisoformat(HEUTE)
    for zeile in tabelle:
        url = (zeile.get("quelle_url") or "").strip()
        datum_text = (zeile.get("abgerufen_am") or "").strip()
        if not url or not url.startswith("https://"):
            ohne_quelle.append((zeile, zeile.get("sku_id") or "?"))
            continue
        host = urlparse(url).netloc.lower()
        erlaubt = ("vodafone.de", "o2online.de", "telekom.de",
                   "congstar.de", "mediamarkt.de", "saturn.de",
                   "tarife-api2.mediamarkt.de", "tarife.mediamarkt.de")
        if not any(h in host for h in erlaubt):
            fremd.append((zeile, f"{zeile.get('sku_id')}: {url[:80]}"))
        if not datum_text:
            ohne_datum.append((zeile, zeile.get("sku_id") or "?"))
            continue
        try:
            tag = date.fromisoformat(datum_text[:10])
        except ValueError:
            ohne_datum.append((zeile, zeile.get("sku_id") or "?"))
            continue
        if tag > heute:
            alt.append((zeile, f"{zeile.get('sku_id')}: Datum in der Zukunft"))
        elif (heute - tag).days > MAX_BELEG_ALTER_TAGE:
            alt.append((zeile, f"{zeile.get('sku_id')}: Beleg vom {datum_text}"))
    rot_je_anbieter(5, ohne_quelle, "Zeilen ohne Quelle")
    rot_je_anbieter(5, ohne_datum, "Zeilen ohne Abrufdatum")
    rot_je_anbieter(5, alt, "Belege mit falschem oder zu altem Datum")
    rot_je_anbieter(5, fremd, "Quellen ausserhalb der Shops")
    if not (ohne_quelle or ohne_datum or alt or fremd):
        ok(5, "alle", "Jede Zeile hat Quelle (Shop-Adresse) und "
           "Abrufdatum (nicht älter als 7 Tage, nicht in der Zukunft).")


# ----------------------------------------------------------------------
# Regel 8: Alle Zahlen aus der Tabelle neu zählen + Summen neu rechnen
# ----------------------------------------------------------------------

def regel8_zaehlen(daten: dict) -> dict:
    tabelle = daten["tabelle"]
    zusammenfassung = daten["zusammenfassung"]
    teile_json = daten["teile_json"]
    # a) Zahlen aus der Tabelle selbst.
    gesamt = len(tabelle)
    mit_summe = sum(1 for z in tabelle if (z.get("gesamtkosten_eur") or "").strip())
    je_anbieter: dict[str, dict] = {}
    for zeile in tabelle:
        schluessel = anbieter_schluessel(zeile.get("anbieter") or "")
        eintrag = je_anbieter.setdefault(
            schluessel, {"zeilen": 0, "mit_summe": 0, "modelle": set(),
                         "luecken": 0})
        eintrag["zeilen"] += 1
        if (zeile.get("gesamtkosten_eur") or "").strip():
            eintrag["mit_summe"] += 1
        else:
            eintrag["luecken"] += 1
        eintrag["modelle"].add(zeile.get("geraet") or "")
    if zusammenfassung.get("zeilen_gesamt") != gesamt:
        rot(8, "alle", f"Zusammenfassung sagt "
            f"{zusammenfassung.get('zeilen_gesamt')} Zeilen, die Tabelle "
            f"hat {gesamt}.")
    if zusammenfassung.get("zeilen_mit_gesamtkosten") != mit_summe:
        rot(8, "alle", f"Zusammenfassung sagt "
            f"{zusammenfassung.get('zeilen_mit_gesamtkosten')} Zeilen mit "
            f"Summe, die Tabelle hat {mit_summe}.")
    # b) Je Anbieter gegen die Zusammenfassung und die Teil-Dateien.
    summen_anbieter = zusammenfassung.get("anbieter") or {}
    for stamm, eintrag in sorted(je_anbieter.items()):
        name = {"vodafone": "Vodafone", "o2": "o2", "telekom": "Telekom",
                "congstar": "congstar"}.get(stamm)
        if stamm == "tarifwelt":
            name = next((k for k in summen_anbieter
                         if "MediaMarkt" in k or "Saturn" in k), None)
        teil = teile_json.get(stamm) or {}
        summe_eintrag = summen_anbieter.get(name) if name else None
        for quelle, zahlen in (("Zusammenfassung", summe_eintrag),
                               ("Teil-Datei", teil)):
            if zahlen is None:
                rot(8, name or stamm, f"Kein Eintrag in der {quelle}.")
                continue
            if zahlen.get("zeilen") != eintrag["zeilen"]:
                rot(8, name or stamm, f"{quelle} sagt "
                    f"{zahlen.get('zeilen')} Zeilen, die Tabelle hat "
                    f"{eintrag['zeilen']}.")
            if zahlen.get("zeilen_mit_gesamtkosten") != eintrag["mit_summe"]:
                rot(8, name or stamm, f"{quelle} sagt "
                    f"{zahlen.get('zeilen_mit_gesamtkosten')} Zeilen mit "
                    f"Summe, die Tabelle hat {eintrag['mit_summe']}.")
    if not any(b["art"] == "ROT" and b["regel"] == 8 for b in BEFUNDE):
        ok(8, "alle", f"Alle Zahlen neu gezählt: {gesamt} Zeilen, "
           f"{mit_summe} mit Summe - stimmen mit Zusammenfassung und "
           f"Teil-Dateien überein.")
    # c) Jede Zeilensumme mit der einen Rechenregel neu rechnen.
    falsch = []
    for zeile in tabelle:
        try:
            kosten = kosten_ueber(_nb._buendel(zeile))
        except Exception as exc:  # noqa: BLE001 - Rechenfehler ist ein Befund
            falsch.append((zeile, f"{zeile.get('sku_id')}: Rechenfehler {exc}"))
            continue
        alt_summe = (zeile.get("gesamtkosten_eur") or "").strip()
        neu_summe = "" if kosten.gesamt is None else str(kosten.gesamt)
        if bool(alt_summe) != bool(neu_summe):
            falsch.append((zeile, f"{zeile.get('sku_id')}: Summe "
                          f"{alt_summe or 'keine'} -> {neu_summe or 'keine'}"))
        elif alt_summe and not nah(float(alt_summe), float(neu_summe)):
            falsch.append((zeile, f"{zeile.get('sku_id')}: Summe "
                          f"{alt_summe} -> {neu_summe}"))
        elif alt_summe and (zeile.get("zeitraum_monate") or "").strip() \
                and str(kosten.monate) != (zeile.get("zeitraum_monate") or "").strip():
            falsch.append((zeile, f"{zeile.get('sku_id')}: Zeitraum "
                          f"{zeile.get('zeitraum_monate')} -> {kosten.monate}"))
        neu_luecke = "; ".join(kosten.luecken)
        if neu_luecke != (zeile.get("luecke") or "").strip():
            falsch.append((zeile, f"{zeile.get('sku_id')}: Lücke "
                          f"{(zeile.get('luecke') or '')!r} -> {neu_luecke!r}"))
    if falsch:
        rot_je_anbieter(8, falsch, "Zeilen rechnen anders als die Tabelle")
    else:
        ok(8, "alle", "Jede Zeilensumme rechnet mit der einen Regel "
           "aus ihren eigenen Bausteinen gleich nach.")
    # d) Versand: extern belegter Festwert je Anbieter, mit Quelle.
    versand = daten["versand"]
    tabelle_anbieter = {z.get("anbieter") or "" for z in tabelle}
    for anbieter_wert in sorted(tabelle_anbieter):
        eintrag = versand.get(anbieter_wert)
        if not eintrag:
            rot(8, anbieter_wert, "Kein Versandwert in "
                "config/versandkosten.yaml.")
            continue
        betrag = eintrag.get("betrag")
        if betrag is None or not isinstance(betrag, (int, float)):
            rot(8, anbieter_wert, "Versandbetrag nicht belegt (null) - "
                "dann zählt der Versand 0 EUR und die Seite nennt die "
                "Lücke, hier fehlt der Eintrag.")
        elif not (eintrag.get("quelle") or "").strip() \
                or not (eintrag.get("datum") or "").strip():
            rot(8, anbieter_wert, "Versandwert ohne Quelle oder Datum.")
    if not any(b["art"] == "ROT" and b["regel"] == 8
               and "Versand" in b["text"] for b in BEFUNDE):
        ok(8, "alle", "Versand je Anbieter in config/versandkosten.yaml "
           "mit Betrag, Quelle und Datum belegt (steht in keiner "
           "Shop-Summe, deshalb Festwert).")
    # e) Zählbasis: die Zusammenfassung muss sie je Anbieter nennen.
    basis_fehlt = [k for k in summen_anbieter
                   if "zählbasis" not in (summen_anbieter[k] or {})
                   and "zaehlbasis" not in (summen_anbieter[k] or {})]
    if basis_fehlt:
        rot(8, "alle", "Die Zusammenfassung nennt keine Zählbasis "
            f"({', '.join(basis_fehlt)}). Jede Zahl braucht ihre Basis, "
            "z. B. '55 von 55 aus der Shop-Liste, Stand 2026-12-08'.")
    return je_anbieter


# ----------------------------------------------------------------------
# Regel 1: Soll gegen Ist (mit Abruf) + Regel 2: zweite Liste
# ----------------------------------------------------------------------

def _sitemap_urls(text: str) -> list[str]:
    """Alle <loc>-Adressen einer Sitemap (auch aus einem Index).
    Per Regex statt XML-Namensraum: Vodafone nutzt
    http://www.google.com/schemas/sitemap/0.9 statt des Standards."""
    return [u.strip() for u in re.findall(r"<loc>([^<]+)</loc>", text or "")
            if u.strip()]



def _vodafone_liste_eintraege(text: str) -> list[dict]:
    """Geräteliste der Schnittstelle als Einträge (Name, ID,
    Hubpage), eine Zeile je virtualItemId - dieselbe Form wie der
    Snapshot des Lesers (vodafone_lauf.geraeteliste_snapshot), damit
    Leserliste und frische Liste vergleichbar sind."""
    try:
        daten = json.loads(text or "")
    except ValueError:
        return []
    geraete = (daten.get("data") or {}).get("devices") or []
    eintraege: list[dict] = []
    gesehen: set[str] = set()
    for geraet in geraete:
        if not isinstance(geraet, dict):
            continue
        vid = str(geraet.get("virtualItemId") or "").strip()
        if not vid or vid in gesehen:
            continue
        gesehen.add(vid)
        hubpage = str(
            ((geraet.get("hubpage") or {}).get("href")) or "").strip()
        if hubpage.startswith("/"):
            hubpage = "https://www.vodafone.de" + hubpage
        eintraege.append({
            "name": str(geraet.get("modelName") or "").strip(),
            "virtualItemId": vid,
            "hubpage": hubpage,
        })
    return eintraege


def _vodafone_snapshot(teile_json: dict) -> list[dict]:
    """Die Geräteliste, die der Leser dieses Laufs gesehen hat
    (vodafone.json, geraeteliste.modelle). Leer bei älteren
    Berichten ohne Snapshot - dann gibt es keinen Beleg und
    Zeilen ohne frischen Listeneintrag bleiben ROT."""
    vf_json = (teile_json or {}).get("vodafone") or {}
    modelle = (vf_json.get("geraeteliste") or {}).get("modelle") or []
    return [e for e in modelle if isinstance(e, dict)
            and str(e.get("virtualItemId") or "").strip()
            and str(e.get("name") or "").strip()]


def _vodafone_angebot_beleg(eintrag: dict, hole, kopfzeilen: dict):
    """Verkauft Vodafone ein Gerät noch, das in der frischen
    Geräteliste fehlt? Geprüft über die ID aus der Leserliste:
    Detailantwort (Modellname muss stimmen, Varianten da) plus
    Tarifantwort (buchbare Tarife da), je Kanal Consumer und
    Young, mit denselben Lesern wie der Lauf.

    Rückgabe (art, belegtext):
    - "verkauft_weiter": Detail und Tarife liefern Angebote -
      Listen-Widerspruch des Shops, Zeilen bleiben, benannte Lücke.
    - "kein_angebot": beide Kanäle ohne Angebot (404, keine
      Varianten oder keine Tarife) - aus dem Verkauf genommen,
      die Zeilen des Laufs sind veraltet, ROT.
    - "nicht_pruefbar": Blockade/Abruffehler/falsches Modell -
      nichts belegt, ROT."""
    vid = str(eintrag.get("virtualItemId") or "").strip()
    name = str(eintrag.get("name") or "").strip()
    if not vid or not name:
        return "nicht_pruefbar", "keine ID in der Leserliste"
    ohne_angebot = []
    for kanal in ("Online.Consumer", "Online.Young"):
        try:
            status, text = hole(
                "https://api.vodafone.de/glados/v2/hardware/v2/"
                f"virtualItem/{vid}?businessTransaction=newContract"
                f"&salesChannel={kanal}",
                kopfzeilen=kopfzeilen)
        except Exception as exc:  # noqa: BLE001 - Blockade belegt nichts
            return ("nicht_pruefbar",
                    f"Detailabruf {kanal} gescheitert "
                    f"({type(exc).__name__})")
        if status == 404:
            ohne_angebot.append(f"{kanal}: Detail HTTP 404")
            continue
        if not 200 <= status < 300:
            return ("nicht_pruefbar",
                    f"Detailabruf {kanal} HTTP {status}")
        try:
            knoten = (json.loads(text).get("data") or {})
        except ValueError:
            return ("nicht_pruefbar",
                    f"Detailantwort {kanal} nicht lesbar")
        modell = str(knoten.get("modelName") or "").strip()
        if norm(modell) != norm(name):
            return ("nicht_pruefbar",
                    f"Detailantwort {kanal} nennt {modell!r} "
                    f"statt {name!r}")
        hw_ids = sorted({str(a.get("hardwareId") or "").strip()
                         for a in knoten.get("atomics") or []
                         if isinstance(a, dict)} - {""})
        if not hw_ids:
            ohne_angebot.append(f"{kanal}: keine Varianten")
            continue
        try:
            status2, text2 = hole(
                "https://api.vodafone.de/glados/v2/tariff/v2/hardware"
                f"?hardwareId={','.join(hw_ids)}&"
                "businessTransaction=newContract"
                f"&salesChannel={kanal}",
                kopfzeilen=kopfzeilen)
        except Exception as exc:  # noqa: BLE001
            return ("nicht_pruefbar",
                    f"Tarifabruf {kanal} gescheitert "
                    f"({type(exc).__name__})")
        if status2 == 404:
            ohne_angebot.append(f"{kanal}: Tarife HTTP 404")
            continue
        if not 200 <= status2 < 300:
            return ("nicht_pruefbar",
                    f"Tarifabruf {kanal} HTTP {status2}")
        angebote = vodafone._buendel_aus_tarifantwort(text2)
        paare = [paar for hwid in hw_ids
                 for paar in angebote.get(hwid) or []]
        if paare:
            tarife = sorted({name_t for name_t, _ in paare})
            return ("verkauft_weiter",
                    f"Detail und Tarife liefern weiter Angebote "
                    f"({kanal}: {len(hw_ids)} Varianten, "
                    f"{len(paare)} Tarifangebote, Tarife "
                    f"{', '.join(tarife[:5])}, Neuabruf {HEUTE})")
        ohne_angebot.append(f"{kanal}: keine Tarifangebote")
    return "kein_angebot", "; ".join(ohne_angebot)


def _vodafone_vid(live: dict, geraet: str) -> str | None:
    """virtualItemId eines Geräts: frische Liste, sonst Leserliste
    (Listen-Widerspruch: Gerät fehlt frisch, wird aber weiter
    verkauft - Stichprobe und Sprung-Bestätigung brauchen die ID
    aus dem Snapshot, nie eine hochgezählte)."""
    vf = live.get("vodafone") or {}
    vid = (vf.get("soll_ids") or {}).get(norm(geraet))
    if vid:
        return vid
    return (vf.get("snapshot_ids") or {}).get(norm(geraet))


def _vodafone_saetze_neuabruf(http_cfg: dict, quellen: dict, live: dict,
                              zeile: dict, cache: dict | None = None):
    """Alle Bündelsätze eines Vodafone-Geräts im Neuabruf, mit
    denselben Lesern wie der Lauf: Detailantwort (Modellname muss
    zur Zeile passen, Varianten mit Speicher/Farbe) plus
    Tarifantwort im Kanal der Kundengruppe (Standard/Young),
    ausgewertet über `_buendel_aus_tarifantwort` und
    `_buendelsatz_aus_komposition` (Monats- und Gesamtbetrags-Probe
    des Shops inklusive). Geräte-ID aus frischer Liste oder
    Leserliste (`_vodafone_vid`), nie hochgezählt.

    Rückgabe (saetze, None) oder (None, Grund). Ein Grund heißt:
    nichts bestätigt - Blockade, falsches Modell oder Abruffehler
    belegen keinen Preis. Ergebnis je Gerät und Kanal im Cache,
    damit Sprung-Gruppen nicht je Zeile neu abrufen."""
    geraet = zeile.get("geraet") or ""
    vid = _vodafone_vid(live, geraet)
    if not vid:
        return None, (f"{geraet} nicht in der Geräteliste - "
                      "kein Neuabruf möglich")
    kanal = ("Online.Young"
             if (zeile.get("kundengruppe") or "").strip().lower() == "young"
             else "Online.Consumer")
    schluessel = ("vodafone-saetze", vid, kanal)
    if cache is not None and schluessel in cache:
        return cache[schluessel]
    ergebnis = _vodafone_saetze_holen(http_cfg, quellen, zeile, vid, kanal)
    if cache is not None:
        cache[schluessel] = ergebnis
    return ergebnis


def _vodafone_saetze_holen(http_cfg: dict, quellen: dict, zeile: dict,
                           vid: str, kanal: str):
    geraet = zeile.get("geraet") or ""
    hole_vf = loch(http_cfg, quellen, "Vodafone", timeout=90)
    kopfzeilen = dict((quellen.get("Vodafone") or {}).get("kopfzeilen") or {})
    try:
        status, text = hole_vf(
            "https://api.vodafone.de/glados/v2/hardware/v2/virtualItem/"
            f"{vid}?businessTransaction=newContract"
            f"&salesChannel={kanal}",
            kopfzeilen=kopfzeilen)
    except Exception as exc:  # noqa: BLE001 - Abruffehler ist ein Befund
        return None, f"Detailabruf gescheitert ({type(exc).__name__})"
    if status in (403, 406, 429):
        return None, (f"Detailabruf blockiert (HTTP {status}) - "
                      "harter Abbruch, kein Umgehen")
    if not 200 <= status < 300:
        return None, f"Detailabruf HTTP {status}"
    try:
        knoten = (json.loads(text).get("data") or {})
    except ValueError:
        return None, "Detailantwort nicht lesbar"
    modell = str(knoten.get("modelName") or "").strip()
    if norm(modell) != norm(geraet):
        return None, (f"Detailantwort nennt {modell!r} "
                      f"statt {geraet!r}")
    hubpage = str(vodafone._pfad(knoten, "hubpage", "href") or "").strip()
    if hubpage.startswith("/"):
        hubpage = "https://www.vodafone.de" + hubpage
    hw_map = {}
    for atom in knoten.get("atomics") or []:
        if not isinstance(atom, dict):
            continue
        hwid = str(atom.get("hardwareId") or "").strip()
        if not hwid:
            continue
        speicher = vodafone._speicher_gb(str(
            vodafone._pfad(atom, "capacity", "displayLabel") or ""))
        farbe = str(vodafone._pfad(atom, "color", "displayLabel") or "").strip()
        hw_map[hwid] = (farbe, speicher)
    if not hw_map:
        return None, "Detailantwort nennt keine Varianten"
    try:
        status2, text2 = hole_vf(
            "https://api.vodafone.de/glados/v2/tariff/v2/hardware"
            f"?hardwareId={','.join(sorted(hw_map))}&"
            f"businessTransaction=newContract&salesChannel={kanal}",
            kopfzeilen=kopfzeilen)
    except Exception as exc:  # noqa: BLE001 - Abruffehler ist ein Befund
        return None, f"Tarifabruf gescheitert ({type(exc).__name__})"
    if status2 in (403, 406, 429):
        return None, (f"Tarifabruf blockiert (HTTP {status2}) - "
                      "harter Abbruch, kein Umgehen")
    if not 200 <= status2 < 300:
        return None, f"Tarifabruf HTTP {status2}"
    angebote = vodafone._buendel_aus_tarifantwort(text2)
    saetze = []
    for hwid, paare in angebote.items():
        farbe, speicher = hw_map.get(hwid, ("", None))
        for name, komposition in paare:
            satz = vodafone._buendelsatz_aus_komposition(
                geraet, hubpage or zeile.get("quelle_url") or "",
                hwid, farbe, speicher, komposition)
            if satz is None:
                continue
            satz["tarif_name"] = name
            satz["_komposition"] = komposition
            saetze.append(satz)
    return saetze, None

def regel1_soll(daten: dict, http_cfg: dict, quellen: dict,
                ohne_abruf: bool) -> dict:
    """Live-Soll je Anbieter gegen die gebauten Zeilen. Gibt die
    Live-Soll-Daten zurück (für Regel 7)."""
    live: dict[str, dict] = {}
    teile_csv = daten["teile_csv"]
    teile_json = daten["teile_json"]
    if ohne_abruf:
        rot(1, "alle", "Ohne Abruf nicht prüfbar - das Tor kann ohne "
            "die Listen der Shops kein Urteil geben.")
        return live
    # --- Vodafone: Geräteliste der Schnittstelle ---
    try:
        hole_vf = loch(http_cfg, quellen, "Vodafone", timeout=90)
        kopfzeilen = dict((quellen.get("Vodafone") or {}).get("kopfzeilen") or {})
        try:
            status, text = hole_vf(LISTE_VODAFONE, kopfzeilen=kopfzeilen)
        except Exception:  # noqa: BLE001 - langsame Liste einmal wiederholen
            status, text = hole_vf(LISTE_VODAFONE, kopfzeilen=kopfzeilen)
        if status == 403:
            import time as _time
            _time.sleep(60)
            status, text = hole_vf(LISTE_VODAFONE, kopfzeilen=kopfzeilen)
        if not 200 <= status < 300:
            rot(1, "Vodafone", f"Geräteliste nicht lesbar (HTTP {status}) - "
                "Soll nicht prüfbar.")
        else:
            # Frische Liste gegen Zeilen UND gegen die Leserliste
            # dieses Laufs: Der Lauf dauert rund 3 Stunden, Vodafone
            # liest zuerst, das Tor prüft zuletzt. Ändert der Shop
            # die Liste dazwischen (Lauf #11, 15.12.2026: Leserliste
            # 46 mit iPhone 17 Pro Max, frische Liste 45 ohne), ist
            # das kein Leserfehler. Zeilen ohne frischen
            # Listeneintrag zählen nur mit Beleg: Stand das Gerät in
            # der Leserliste und liefern Detail und Tarife im
            # Neuabruf weiter Angebote, ist es ein
            # Listen-Widerspruch des Shops (benannte Lücke, Zeilen
            # bleiben). Ohne Snapshot, ohne Angebot oder nicht
            # prüfbar bleibt es ROT - veraltete Zeilen gehen nicht
            # still raus.
            eintraege = _vodafone_liste_eintraege(text)
            soll_namen = {norm(e["name"]): e["name"] for e in eintraege}
            soll_ids = {norm(e["name"]): e["virtualItemId"]
                        for e in eintraege}
            snapshot = _vodafone_snapshot(teile_json)
            snapshot_namen = {norm(e["name"]): e for e in snapshot}
            snapshot_ids = {norm(e["name"]): str(e["virtualItemId"])
                            for e in snapshot}
            ist_namen = {norm(z.get("geraet")) for z in teile_csv["vodafone"]}
            ist_klar = {}
            for z in teile_csv["vodafone"]:
                ist_klar.setdefault(norm(z.get("geraet")),
                                    str(z.get("geraet") or ""))
            fehlt = sorted(set(soll_namen) - ist_namen)
            extra = sorted(set(ist_namen) - set(soll_namen))
            live["vodafone"] = {"soll_namen": set(soll_namen.values()),
                                "soll_ids": soll_ids,
                                "snapshot_ids": snapshot_ids,
                                "anzahl": len(eintraege)}
            luecken = luecken_text(teile_json, "vodafone")
            for name in fehlt:
                klar = soll_namen[name]
                if norm(klar) in norm(luecken):
                    luecke(1, "Vodafone", f"Fehlt in den Zeilen, benannt: {klar}")
                else:
                    rot(1, "Vodafone", f"Fehlt in den Zeilen, in keiner "
                        f"Lückenliste benannt: {klar} (Grund nur in "
                        f"gegenpruefung.md reicht nicht).")
            for name in extra:
                klar = ist_klar.get(name) or name
                eintrag = snapshot_namen.get(name)
                if eintrag is None:
                    rot(1, "Vodafone", f"Zeilen ohne Listeneintrag: "
                        f"{klar} - steht weder in der frischen "
                        f"Geräteliste ({len(eintraege)}) noch in der "
                        f"Leserliste dieses Laufs ({len(snapshot)}), "
                        f"kein Beleg.")
                    continue
                art, beleg = _vodafone_angebot_beleg(
                    eintrag, hole_vf, kopfzeilen)
                if art == "verkauft_weiter":
                    luecke(1, "Vodafone", f"Zeilen ohne frischen "
                           f"Listeneintrag, belegt: {klar} stand in "
                           f"der Leserliste ({len(snapshot)} Geräte), "
                           f"fehlt in der frischen Geräteliste "
                           f"({len(eintraege)}), {beleg} - "
                           f"Listen-Widerspruch des Shops, Zeilen "
                           f"bleiben.")
                elif art == "kein_angebot":
                    rot(1, "Vodafone", f"Zeilen ohne Listeneintrag: "
                        f"{klar} stand in der Leserliste "
                        f"({len(snapshot)} Geräte), fehlt in der "
                        f"frischen Geräteliste ({len(eintraege)}) und "
                        f"liefert kein Angebot mehr ({beleg}) - aus "
                        f"dem Verkauf genommen, Zeilen veraltet.")
                else:
                    rot(1, "Vodafone", f"Zeilen ohne Listeneintrag: "
                        f"{klar} stand in der Leserliste "
                        f"({len(snapshot)} Geräte), fehlt in der "
                        f"frischen Geräteliste ({len(eintraege)}), "
                        f"Angebot nicht prüfbar ({beleg}).")
            if not fehlt and not extra:
                ok(1, "Vodafone", f"Soll = Ist: {len(eintraege)} Modelle "
                   "aus der Geräteliste, alle mit Zeilen.")
            soll_konstante = (teile_json.get("vodafone") or {}).get("modelle_soll")
            if snapshot:
                # Das Soll des Lesers muss zu seiner eigenen Liste
                # stimmen; die frische Liste darf sich seitdem
                # geändert haben - die Änderung steht oben je Gerät
                # benannt, die Zahl allein ist kein ROT mehr.
                if soll_konstante != len(snapshot):
                    rot(1, "Vodafone", f"Soll-Zahl widerspricht der "
                        f"Leserliste: vodafone.json sagt "
                        f"{soll_konstante}, die Leserliste trägt "
                        f"{len(snapshot)} Geräte.")
                elif len(eintraege) != len(snapshot):
                    verschwunden = sorted(
                        str(e["name"]) for e in snapshot
                        if norm(e["name"]) not in soll_namen)
                    neu = sorted(
                        e["name"] for e in eintraege
                        if norm(e["name"]) not in snapshot_namen)
                    luecke(1, "Vodafone", f"Geräteliste seit dem "
                           f"Leser geändert: Leserliste "
                           f"{len(snapshot)}, frische Liste "
                           f"{len(eintraege)}; verschwunden: "
                           f"{verschwunden or 'keine'}, neu: "
                           f"{neu or 'keine'} (Stand {HEUTE}).")
            elif soll_konstante != len(eintraege):
                rot(1, "Vodafone", f"Soll-Konstante veraltet: "
                    f"vodafone.json sagt {soll_konstante}, der Shop nennt "
                    f"{len(eintraege)} und der Bericht trägt keine "
                    f"Leserliste als Beleg - das Soll muss aus der "
                    f"Liste kommen, nicht aus einer festen Zahl.")
            ok(1, "Vodafone", f"Zählbasis: {len(ist_namen)} Modelle "
               f"mit Zeilen, frische Geräteliste {len(eintraege)}, "
               f"Leserliste {len(snapshot) if snapshot else soll_konstante} "
               f"(api.vodafone.de), Stand {HEUTE}.")
    except SchutzAntwort as exc:
        rot(1, "Vodafone", f"Abruf blockiert (Bot-Schutz): {exc} - "
            "Soll nicht prüfbar, Lauf gestoppt (kein Umgehen).")
    except Exception as exc:  # noqa: BLE001 - Abruffehler ist ein Befund
        rot(1, "Vodafone", f"Geräteliste nicht lesbar "
            f"({type(exc).__name__}: {exc}) - Soll nicht prüfbar.")
    # --- o2: Katalog ---
    try:
        hole_o2 = loch(http_cfg, quellen, "o2")
        status, text = hole_o2(KATALOG_O2)
        if not 200 <= status < 300:
            rot(1, "o2", f"Katalog nicht lesbar (HTTP {status}) - "
                "Soll nicht prüfbar.")
        else:
            eintraege = (json.loads(text).get("hardware") or [])
            soll_namen = set()
            for eintrag in eintraege:
                if not isinstance(eintrag, dict):
                    continue
                name = modellname(eintrag) or ""
                angebot = str(eintrag.get("offerName") or "")
                if _BUENDEL_RE.search(name) or _BUENDEL_RE.search(angebot):
                    continue
                if name.strip():
                    soll_namen.add(norm(name))
            ist_namen = {norm(z.get("geraet")) for z in teile_csv["o2"]}
            fehlt = sorted(soll_namen - ist_namen)
            extra = sorted(ist_namen - soll_namen)
            live["o2"] = {"soll_namen": soll_namen,
                          "anzahl": len(soll_namen),
                          "katalog_text": text}
            if fehlt:
                rot(1, "o2", f"Fehlen in den Zeilen: {fehlt[:5]} "
                    f"({len(fehlt)} von {len(soll_namen)} Katalog-Geräten).")
            if extra:
                rot(1, "o2", f"Zeilen ohne Katalogeintrag: {extra[:5]}")
            if not fehlt and not extra:
                ok(1, "o2", f"Soll = Ist: {len(soll_namen)} Geräte aus "
                   "dem Katalog, alle mit Zeilen.")
            soll_konstante = (teile_json.get("o2") or {}).get("modelle_soll")
            if soll_konstante != len(soll_namen):
                rot(1, "o2", f"Soll-Konstante veraltet: o2.json sagt "
                    f"{soll_konstante}, der Katalog nennt "
                    f"{len(soll_namen)} - das Soll muss aus dem Katalog "
                    f"kommen.")
            ok(1, "o2", f"Zählbasis: {len(soll_namen)} von "
               f"{len(soll_namen)} aus dem Katalog, Stand {HEUTE}.")
    except SchutzAntwort as exc:
        rot(1, "o2", f"Abruf blockiert (Bot-Schutz): {exc} - "
            "Soll nicht prüfbar, Lauf gestoppt (kein Umgehen).")
    except Exception as exc:  # noqa: BLE001 - Abruffehler ist ein Befund
        rot(1, "o2", f"Katalog nicht lesbar ({type(exc).__name__}: {exc}) "
            "- Soll nicht prüfbar.")
    # --- Telekom: Kategorieseite (Anzahl) + Snapshot (Namen) ---
    try:
        hole_tk = loch(http_cfg, quellen, "Telekom")
        status, text = hole_tk(KATEGORIE_TELEKOM)
        if not 200 <= status < 300:
            rot(1, "Telekom", f"Kategorieseite nicht lesbar "
                f"(HTTP {status}) - Soll nicht prüfbar.")
        else:
            zustand = telekom.zustand(text)
            anzahl_live = None
            for schluessel in ("totalItems", "resultCount", "total"):
                if isinstance(zustand.get(schluessel), int):
                    anzahl_live = zustand[schluessel]
                    break
            if anzahl_live is None:
                liste = zustand.get("productList") or {}
                anzahl_live = liste.get("counter") or liste.get("totalItems")
            snapshot = lese_json(SOLL_TELEKOM) if SOLL_TELEKOM.exists() else {}
            soll_namen_snapshot = snapshot.get("modelle") or []
            soll_anzahl_snapshot = snapshot.get("resultCount") or len(soll_namen_snapshot)
            live["telekom"] = {"soll_namen": set(soll_namen_snapshot),
                               "anzahl": soll_anzahl_snapshot,
                               "anzahl_live": anzahl_live}
            if anzahl_live is not None and anzahl_live != soll_anzahl_snapshot:
                rot(1, "Telekom", f"Das Soll hat sich geändert: "
                    f"Kategorieseite nennt {anzahl_live} Modelle, der "
                    f"Snapshot {soll_anzahl_snapshot} - Snapshot neu "
                    f"erstellen, kein stilles Weiterlaufen.")
            ist_namen = {z.get("geraet") or "" for z in teile_csv["telekom"]}
            fehlt = sorted(set(soll_namen_snapshot) - ist_namen)
            extra = sorted(set(ist_namen) - set(soll_namen_snapshot))
            luecken = luecken_text(teile_json, "telekom")
            for name in fehlt:
                if norm(name) in norm(luecken):
                    luecke(1, "Telekom", f"Fehlt in den Zeilen, benannt: {name}")
                else:
                    rot(1, "Telekom", f"Fehlt in den Zeilen, in keiner "
                        f"Lückenliste benannt: {name}.")
            if extra:
                rot(1, "Telekom", f"Zeilen ohne Soll-Eintrag: {extra[:5]}")
            if not fehlt and not extra:
                ok(1, "Telekom", f"Soll = Ist: {len(soll_namen_snapshot)} "
                   "Modelle, alle mit Zeilen.")
            ok(1, "Telekom", f"Zählbasis: {len(ist_namen)} von "
               f"{soll_anzahl_snapshot} aus der Shop-Liste, Stand {HEUTE}.")
    except SchutzAntwort as exc:
        rot(1, "Telekom", f"Abruf blockiert (Bot-Schutz): {exc} - "
            "Soll nicht prüfbar, Lauf gestoppt (kein Umgehen).")
    except Exception as exc:  # noqa: BLE001 - Abruffehler ist ein Befund
        rot(1, "Telekom", f"Kategorieseite nicht lesbar "
            f"({type(exc).__name__}: {exc}) - Soll nicht prüfbar.")
    # --- congstar: Sitemap (Geräte) ---
    try:
        hole_cg = loch(http_cfg, quellen, "congstar")
        status, text = hole_cg(SITEMAP_CONGSTAR)
        if not 200 <= status < 300:
            rot(1, "congstar", f"Sitemap nicht lesbar (HTTP {status}) - "
                "Soll nicht prüfbar.")
        else:
            adressen = _sitemap_urls(text)
            soll_urls = [u for u in adressen
                         if GERAET_URL_RE.match(u)
                         and not any(a in u for a in AUSSCHLUSS)]
            aussortiert = [u for u in adressen
                           if GERAET_URL_RE.match(u)
                           and any(a in u for a in AUSSCHLUSS)]
            ist_urls = {z.get("quelle_url") or "" for z in teile_csv["congstar"]}
            fehlt = sorted(set(soll_urls) - ist_urls)
            extra = sorted(set(ist_urls) - set(soll_urls))
            live["congstar"] = {"soll_urls": set(soll_urls),
                                "anzahl": len(soll_urls)}
            # Fehlende Modelle und aussortierte Adressen sind in
            # congstar.json benannt (modelle_ohne_zeilen mit Grund,
            # sitemap_aussortiert mit Grund) - das gilt als benannte
            # Lücke, kein stiller Sprung.
            cg_json = teile_json.get("congstar") or {}
            ohne_zeilen = {
                str(e.get("url") or ""): str(e.get("grund") or "")
                for e in cg_json.get("modelle_ohne_zeilen") or []}
            for url in fehlt:
                if url in ohne_zeilen:
                    luecke(1, "congstar", f"Fehlt in den Zeilen, benannt: "
                           f"{url} ({ohne_zeilen[url]})")
                else:
                    rot(1, "congstar", f"Fehlt in den Zeilen, in keiner "
                        f"Lückenliste benannt: {url}.")
            if extra:
                rot(1, "congstar", f"Zeilen ohne Sitemap-Eintrag: {extra[:5]}")
            if not fehlt and not extra:
                ok(1, "congstar", f"Soll = Ist: {len(soll_urls)} Modelle "
                   "aus der Sitemap, alle mit Zeilen.")
            aussortiert_benannt = {
                str(e.get("url") or ""): str(e.get("grund") or "")
                for e in cg_json.get("sitemap_aussortiert") or []}
            unbenannt = [u for u in aussortiert
                         if u not in aussortiert_benannt]
            if unbenannt:
                rot(1, "congstar", f"{len(unbenannt)} Sitemap-Adressen "
                    "aussortiert (Uhren, AirPods, iPads, Tablets, Buds, "
                    "Anio, Xplora), in keiner Lückenliste benannt: "
                    f"{unbenannt[:5]} - Filter mit Grund in congstar.json "
                    "aufnehmen.")
            elif aussortiert:
                ok(1, "congstar", f"{len(aussortiert)} Sitemap-Adressen "
                   "aussortiert (Uhren, AirPods, iPads, Tablets, Buds, "
                   "Anio, Xplora), alle mit Grund in congstar.json benannt.")
            ok(1, "congstar", f"Zählbasis: {len(ist_urls)} von "
               f"{len(soll_urls)} aus der Sitemap (devices.xml), "
               f"Stand {HEUTE}.")
    except SchutzAntwort as exc:
        rot(1, "congstar", f"Abruf blockiert (Bot-Schutz): {exc} - "
            "Soll nicht prüfbar, Lauf gestoppt (kein Umgehen).")
    except Exception as exc:  # noqa: BLE001 - Abruffehler ist ein Befund
        rot(1, "congstar", f"Sitemap nicht lesbar ({type(exc).__name__}: {exc}) "
            "- Soll nicht prüfbar.")
    # --- Tarifwelt: Katalogname je Slug gegen die Tabelle ---
    # MODELL_SLUGS ist ein Dict {Modell-Slug: (Hersteller, Katalogname,
    # Pfadsegment, Seiten-Slug[, api_name])}. Ein Modell zählt als
    # vorhanden, wenn IRGENDEINE seiner Namensformen in der Tabelle
    # steht: "Hersteller Katalogname" (Katalogname ohne doppelten
    # Hersteller), der api_name (Name der Schnittstelle, z. B. "15"
    # für Xiaomi 15) mit und ohne Hersteller. Die Tabelle mischt die
    # Formen je Modell - ein strenger Vergleich meldete fälschlich
    # fehlende Modelle.
    def _tarifwelt_namen(eintrag) -> set[str]:
        hersteller = (eintrag[0] or "").strip()
        katalog = (eintrag[1] or "").strip()
        api_name = eintrag[4].strip() if len(eintrag) > 4 and eintrag[4] else ""
        basis = katalog if katalog.lower().startswith(hersteller.lower()) \
            else f"{hersteller} {katalog}".strip()
        namen = {basis, katalog}
        if api_name:
            namen.add(api_name)
            namen.add(f"{hersteller} {api_name}".strip())
        return {n for n in namen if n}
    soll_je_slug = {slug: _tarifwelt_namen(e)
                    for slug, e in MODELL_SLUGS.items()}
    ist_namen = {z.get("geraet") or "" for z in teile_csv["tarifwelt"]}
    alle_kandidaten = set().union(*soll_je_slug.values()) if soll_je_slug else set()
    fehlt = sorted(slug for slug, namen in soll_je_slug.items()
                   if not (namen & ist_namen))
    extra = sorted(ist_namen - alle_kandidaten)
    live["tarifwelt"] = {"soll_namen": alle_kandidaten,
                         # Slugs der Shop-Adressen ("15"), nicht die
                         # Listenschluessel ("xiaomi-15").
                         "soll_slugs": {e[3] for e in MODELL_SLUGS.values()},
                         "anzahl": len(soll_je_slug)}
    luecken = luecken_text(teile_json, "tarifwelt")
    # Modelle ohne Zeilen sind in tarifwelt.json je Modell benannt
    # (je_modell: zeilen 0 mit luecken_gruende) - das gilt als benannte
    # Lücke, kein stiller Sprung.
    tw_json = teile_json.get("tarifwelt") or {}
    je_modell = tw_json.get("je_modell") or {}
    for slug in fehlt:
        eintrag = je_modell.get(slug) or {}
        gruende = eintrag.get("luecken_gruende") or []
        if eintrag.get("zeilen") == 0 and gruende:
            luecke(1, "Tarifwelt", f"Ohne Zeilen, benannt: {slug} "
                   f"({sorted(soll_je_slug[slug])[0]} - "
                   f"{', '.join(str(g) for g in gruende)})")
        else:
            rot(1, "Tarifwelt", f"Modell der Liste ohne Zeilen, in den "
                f"Lücken nicht namentlich genannt: {slug} "
                f"({sorted(soll_je_slug[slug])[0]})")
    if extra:
        rot(1, "Tarifwelt", f"Zeilen ohne Listeneintrag: {extra[:5]}")
    if not fehlt and not extra:
        ok(1, "Tarifwelt", f"Soll = Ist: {len(soll_je_slug)} Modelle, "
           "alle mit Zeilen.")
    ok(1, "Tarifwelt", f"Zählbasis: {len(ist_namen)} von "
       f"{len(soll_je_slug)} aus der handgepflegten Modellliste, "
       f"Stand {HEUTE} - die Liste selbst ist ungeprüft (Regel 2).")
    return live


def _o2_modell_slug(slug: str) -> str:
    """o2-Modell-Slug vereinheitlichen, damit Sitemap und Katalog
    vergleichbar sind: "-erneuert", Speicher ("-128gb"), "-5g" und
    Einzelbuchstaben-Anhang ("-b") streichen. Die Sitemap nennt
    "samsung-galaxy-a17-5g", die Katalog-Adresse
    "samsung-galaxy-a17-128gb-5g-schwarz" - beides ist dasselbe Modell."""
    # Wiederholen, bis nichts mehr wegfällt: "apple-iphone-16-erneuert-b"
    # trägt den Anhang "-erneuert-b" - erst "-b", dann "-erneuert".
    s = slug or ""
    while True:
        neu = re.sub(r"-erneuert$", "", s)
        neu = re.sub(r"-\d+(?:gb|tb)", "", neu)
        neu = re.sub(r"-5g$", "", neu)
        neu = re.sub(r"-[a-z]$", "", neu)
        if neu == s:
            return neu
        s = neu


def _tarifwelt_fehlende_einordnen(
    fehlende: list[tuple[str, str]],
    ausgeschlossen: set[tuple[str, str]],
    sitemap_modelle: set[tuple[str, str]],
    uebersichten: dict[tuple[str, str], tuple[int, dict | None]],
) -> dict[str, list[tuple[str, str, str]]]:
    """Sitemap-Modelle ohne Listeneintrag einordnen (Regel 2, Tarifwelt).

    fehlende: (Pfad, Slug) aus der Sitemap ohne MODELL_SLUGS-Eintrag.
    ausgeschlossen: (Pfad, Slug) der Ausschlussliste
    (tarifwelt_modelle.AUSGESCHLOSSEN, Entscheidung 11.12.2026:
    lieferbar, bewusst noch nicht aufgenommen).
    sitemap_modelle: alle Smartphone-Modelle der Sitemap (für die
    Veraltet-Prüfung der Ausschlussliste).
    uebersichten: (HTTP-Status, lies_uebersicht-Ergebnis) je fehlendem
    Modell, frisch abgerufen.

    Rückgabe: fünf Listen (Pfad, Slug, Hinweis):
    - lieferbar_fehlt: lieferbar (oder Übersicht nicht lesbar), weder
      Liste noch Ausschluss -> ROT, Preise würden still fehlen.
    - nicht_lieferbar: belegt nicht lieferbar (jede Speicherstufe
      available:false) -> benannte Lücke.
    - ausgeschlossen_lieferbar: ausgeschlossen und weiter lieferbar
      -> benannte Lücke mit Grund, kein ROT.
    - ausgeschlossen_nicht_lieferbar: ausgeschlossen und belegt
      nicht lieferbar -> benannte Lücke mit Grund und Zustand, kein
      ROT. Die Lieferbarkeit ist Bestand und wechselt täglich
      (Redmi Note 14 Pro Plus: 14.12.2026 alle Farben
      available:false, 15.12.2026 Frost Blue wieder true); die
      Ausschluss-Entscheidung gilt für das Modell, nicht nur für
      den Bestand eines Tages - sonst meldet das Tor bei jedem
      Wechsel ROT und die Liste kippt täglich hin und her.
    - ausgeschlossen_veraendert: ausgeschlossen, aber Übersicht
      nicht lesbar oder aus der Sitemap verschwunden -> ROT, die
      Entscheidungsgrundlage ist nicht mehr prüfbar.
    """
    ergebnis: dict[str, list[tuple[str, str, str]]] = {
        "lieferbar_fehlt": [],
        "nicht_lieferbar": [],
        "ausgeschlossen_lieferbar": [],
        "ausgeschlossen_nicht_lieferbar": [],
        "ausgeschlossen_veraendert": [],
    }
    for pfad, slug in fehlende:
        status, uebersicht = uebersichten.get((pfad, slug), (0, None))
        lieferbar = bool(uebersicht and uebersicht.get("je_speicher"))
        belegt_nicht = bool(
            uebersicht
            and uebersicht.get("nicht_lieferbar")
            and set(uebersicht["nicht_lieferbar"])
            == set(uebersicht.get("belegt_nicht_lieferbar") or []))
        if (pfad, slug) in ausgeschlossen:
            if lieferbar:
                ergebnis["ausgeschlossen_lieferbar"].append((pfad, slug, ""))
            elif belegt_nicht:
                ergebnis["ausgeschlossen_nicht_lieferbar"].append(
                    (pfad, slug, "belegt nicht lieferbar"))
            else:
                ergebnis["ausgeschlossen_veraendert"].append(
                    (pfad, slug, f"Übersicht nicht lesbar, HTTP {status}"))
        elif lieferbar:
            ergebnis["lieferbar_fehlt"].append((pfad, slug, ""))
        elif belegt_nicht:
            ergebnis["nicht_lieferbar"].append((pfad, slug, ""))
        else:
            ergebnis["lieferbar_fehlt"].append(
                (pfad, slug, f"Übersicht nicht lesbar, HTTP {status}"))
    for pfad, slug in sorted(ausgeschlossen - sitemap_modelle):
        ergebnis["ausgeschlossen_veraendert"].append(
            (pfad, slug, "steht nicht mehr in der Sitemap"))
    return ergebnis


def regel2_zweite_liste(daten: dict, http_cfg: dict, quellen: dict,
                        live: dict, ohne_abruf: bool) -> None:
    """Zweite, unabhängige Liste je Anbieter gegen das Soll."""
    if ohne_abruf:
        rot(2, "alle", "Ohne Abruf nicht prüfbar.")
        return
    # --- Telekom: Anzahl der Kategorieseite gegen den Snapshot ---
    tk = live.get("telekom") or {}
    if tk.get("anzahl_live") is not None and tk.get("anzahl") is not None:
        if tk["anzahl_live"] == tk["anzahl"]:
            ok(2, "Telekom", f"Zweite Liste stimmt: Kategorieseite nennt "
               f"{tk['anzahl_live']} Modelle, die Shop-Liste "
               f"{tk['anzahl']}.")
        else:
            rot(2, "Telekom", f"Widerspruch: Kategorieseite nennt "
                f"{tk['anzahl_live']} Modelle, die Shop-Liste "
                f"{tk['anzahl']}.")
    # --- Vodafone: Sitemap aus robots.txt gegen die Geräteliste ---
    try:
        hole_vf = loch(http_cfg, quellen, "Vodafone")
        status, text = hole_vf(ROBOTS_VODAFONE)
        sitemap_adressen = re.findall(r"(?im)^Sitemap:\s*(\S+)", text or "")
        handys = set()
        for adresse in sitemap_adressen:
            try:
                st2, tx2 = hole_vf(adresse)
            except Exception:  # noqa: BLE001 - eine Sitemap darf fehlen
                continue
            if not 200 <= st2 < 300:
                continue
            urls = _sitemap_urls(tx2)
            if "<sitemapindex" in (tx2 or ""):
                # Index: Kinder folgen (zuerst die mit Handy/Produkt im
                # Namen, dann die übrigen - höchstens 5).
                kinder = [k for k in urls
                          if "handy" in k.lower() or "product" in k.lower()
                          or "google" in k.lower()]
                kinder += [k for k in urls if k not in kinder]
                for kind in kinder[:5]:
                    try:
                        st3, tx3 = hole_vf(kind)
                    except Exception:  # noqa: BLE001
                        continue
                    if 200 <= st3 < 300:
                        for u in _sitemap_urls(tx3):
                            if "/privat/handys/" in u:
                                handys.add(u)
            else:
                for u in urls:
                    if "/privat/handys/" in u:
                        handys.add(u)
            if handys:
                break
        vf = live.get("vodafone") or {}
        if not handys:
            rot(2, "Vodafone", "Keine zweite Liste gefunden: robots.txt "
                "nennt keine Sitemap mit Handys-Adressen - eine "
                "unabhängige zweite Liste muss erst belegt werden.")
        elif vf.get("anzahl") is not None and len(handys) > vf["anzahl"]:
            rot(2, "Vodafone", f"Widerspruch: Sitemap nennt "
                f"{len(handys)} Handys-Seiten, die Geräteliste nur "
                f"{vf['anzahl']} Geräte - die Liste versteckt Modelle.")
        else:
            ok(2, "Vodafone", f"Zweite Liste stützt das Soll: Sitemap "
               f"nennt {len(handys)} Handys-Seiten, Geräteliste "
               f"{vf.get('anzahl')} Geräte (Sitemap ist keine 1:1-Liste, "
               f"nur Landing-Seiten).")
    except SchutzAntwort as exc:
        rot(2, "Vodafone", f"Abruf blockiert (Bot-Schutz): {exc}.")
    except Exception as exc:  # noqa: BLE001 - Abruffehler ist ein Befund
        rot(2, "Vodafone", f"Zweite Liste nicht lesbar "
            f"({type(exc).__name__}: {exc}).")
    # --- o2: E-Shop-Sitemap (Modellseiten) gegen den Katalog ---
    # Die Sitemap nennt Modellseiten (z. B. apple-iphone-14-details),
    # der Katalog Varianten-Seiten (mit Speicher, Farbe, Parametern).
    # Verglichen werden die Modell-Slugs: Sitemap-Slug gegen den
    # Modell-Teil der Katalog-Adresse (vor dem Speicher-Marker).
    try:
        hole_o2 = loch(http_cfg, quellen, "o2")
        status, text = hole_o2(SITEMAP_O2_ESHOP)
        if not 200 <= status < 300:
            rot(2, "o2", f"E-Shop-Sitemap nicht lesbar (HTTP {status}).")
        else:
            urls = _sitemap_urls(text)
            sitemap_slugs = set()
            for u in urls:
                if "/e-shop/" not in u or not u.rstrip("/").endswith("-details"):
                    continue
                slug = u.rstrip("/").rsplit("/", 1)[-1][:-len("-details")]
                if any(x in slug for x in ("ipad", "airpods", "watch", "buds",
                                           "tablet", "galaxy-tab", "macbook",
                                           "quest", "rayban")):
                    continue
                sitemap_slugs.add(_o2_modell_slug(slug))
            katalog_text = (live.get("o2") or {}).get("katalog_text") or ""
            katalog_slugs = set()
            if katalog_text:
                try:
                    eintraege = json.loads(katalog_text).get("hardware") or []
                except ValueError:
                    eintraege = []
                for eintrag in eintraege:
                    adressen = []
                    def _sammle(obj):
                        if isinstance(obj, dict):
                            for k, v in obj.items():
                                if k == "uri" and isinstance(v, str) \
                                        and "-details" in v:
                                    adressen.append(v)
                                else:
                                    _sammle(v)
                        elif isinstance(obj, list):
                            for v in obj:
                                _sammle(v)
                    _sammle(eintrag)
                    for adresse in adressen:
                        segment = urlparse(adresse).path.rstrip("/").rsplit("/", 1)[-1]
                        if segment.endswith("-details"):
                            segment = segment[:-len("-details")]
                        treffer = re.search(r"-\d+(?:gb|tb)", segment)
                        if treffer:
                            segment = segment[:treffer.start()]
                        if segment:
                            katalog_slugs.add(_o2_modell_slug(segment))
            if not katalog_slugs:
                rot(2, "o2", "Katalog-Adressen nicht lesbar - zweite "
                    "Liste nicht prüfbar.")
            else:
                nur_sitemap = sorted(sitemap_slugs - katalog_slugs)
                nur_katalog = sorted(katalog_slugs - sitemap_slugs)
                if nur_sitemap:
                    rot(2, "o2", f"Widerspruch: E-Shop-Sitemap nennt "
                        f"Handy-Modelle, die der Katalog nicht hat: "
                        f"{nur_sitemap[:8]} ({len(nur_sitemap)}).")
                elif nur_katalog:
                    ok(2, "o2", f"Zweite Liste stützt das Soll: Sitemap "
                       f"nennt {len(sitemap_slugs)} Handy-Modelle, Katalog "
                       f"{len(katalog_slugs)} - {len(nur_katalog)} "
                       f"Katalog-Modelle stehen nicht in der Sitemap (die "
                       f"Sitemap ist keine vollständige Liste).")
                else:
                    ok(2, "o2", f"Zweite Liste stimmt: Sitemap und Katalog "
                       f"nennen je {len(katalog_slugs)} Handy-Modelle.")
    except SchutzAntwort as exc:
        rot(2, "o2", f"Abruf blockiert (Bot-Schutz): {exc}.")
    except Exception as exc:  # noqa: BLE001 - Abruffehler ist ein Befund
        rot(2, "o2", f"Zweite Liste nicht lesbar ({type(exc).__name__}: {exc}).")
    # --- congstar: Übersicht /geraete/ gegen die Sitemap ---
    # Ein Gerät nur in der Sitemap ist kein Widerspruch, wenn es
    # belegt aus dem Verkauf ist (nicht in der Übersicht und
    # Produktseite ohne Angebot, _congstar_verkaufswegfall) -
    # congstar lässt solche Geräte in der Sitemap stehen. Alles
    # andere bleibt ROT: nur Übersicht (Leser liest die Sitemap,
    # das Modell fehlte still) oder Sitemap-Gerät mit Angebot,
    # das der Leser hätte lesen müssen.
    try:
        hole_cg = loch(http_cfg, quellen, "congstar")
        status, text = hole_cg(UEBERSICHT_CONGSTAR)
        if not 200 <= status < 300:
            rot(2, "congstar", f"Übersicht nicht lesbar (HTTP {status}).")
        else:
            uebersicht = _congstar_uebersicht_urls(text)
            cg = live.setdefault("congstar", {})
            cg["uebersicht_urls"] = uebersicht
            soll = cg.get("soll_urls") or set()
            if not uebersicht:
                rot(2, "congstar", "Übersicht nennt keine Geräte-Adressen "
                    "- zweite Liste nicht prüfbar.")
            elif uebersicht == soll:
                ok(2, "congstar", f"Zweite Liste stimmt: Übersicht und "
                   f"Sitemap nennen je {len(soll)} Geräte.")
            else:
                nur_uebersicht = sorted(uebersicht - soll)
                nur_sitemap = sorted(soll - uebersicht)
                weggefallen = {
                    u: _congstar_verkaufswegfall(
                        u, http_cfg, quellen, live, daten)
                    for u in nur_sitemap}
                unerklaert = [u for u in nur_sitemap
                             if not weggefallen[u]]
                if not nur_uebersicht and not unerklaert:
                    for u in nur_sitemap:
                        luecke(2, "congstar",
                               f"Sitemap nennt {u}, Übersicht nicht: "
                               f"aus dem Verkauf genommen, belegt "
                               f"({weggefallen[u]}).")
                    ok(2, "congstar", f"Zweite Liste stimmt bis auf "
                       f"{len(nur_sitemap)} belegt weggefallene "
                       f"Geräte: Übersicht {len(uebersicht)}, "
                       f"Sitemap {len(soll)}.")
                else:
                    rot(2, "congstar", f"Widerspruch: Übersicht nennt "
                        f"{len(uebersicht)} Geräte, Sitemap {len(soll)}. "
                        f"Nur Übersicht: {nur_uebersicht[:5]}; "
                        f"nur Sitemap ohne Verkaufswegfall-Beleg: "
                        f"{unerklaert[:5]}.")
    except SchutzAntwort as exc:
        rot(2, "congstar", f"Abruf blockiert (Bot-Schutz): {exc}.")
    except Exception as exc:  # noqa: BLE001 - Abruffehler ist ein Befund
        rot(2, "congstar", f"Zweite Liste nicht lesbar "
            f"({type(exc).__name__}: {exc}).")
    # --- Tarifwelt: Sitemap als zweite Liste gegen die Modellliste ---
    # Die Sitemap (tarife.mediamarkt.de/sitemap.xml, in robots.txt
    # genannt) ist der unabhängige Zähler für die handgepflegte
    # Modellliste - nur Zähler, nie Preisquelle. Aktions-Seiten
    # (-aktion/-trade-in/-online-bonus) und Uhren/Kinderuhren sind
    # keine Smartphone-Modelle und werden benannt aussortiert. Ein
    # lieferbares Smartphone-Modell der Sitemap ohne Listeneintrag
    # heisst ROT: es würde still fehlen - ausser es steht auf der
    # Ausschlussliste (AUSGESCHLOSSEN, Entscheidung 11.12.2026), dann
    # ist es eine benannte Lücke mit Namen und Grund. Ein
    # Listenmodell ohne Sitemap-Seite ist eine benannte Lücke, wenn es
    # ohne Zeilen mit Grund steht (Regel 1), sonst liefert die
    # Schnittstelle es trotzdem.
    try:
        hole_tw = loch(http_cfg, quellen, "MediaMarkt")
        liste = {(e[2], e[3]) for e in MODELL_SLUGS.values()}
        sitemap_modelle: set[tuple[str, str]] = set()
        aktionen = 0
        uhren = 0
        seiten_gesamt = 0
        mm_ok = False
        for name, adresse in (
                ("MediaMarkt", "https://tarife.mediamarkt.de/sitemap.xml"),
                ("Saturn", "https://tarife.saturn.de/sitemap.xml")):
            try:
                status, text = hole_mit_wiederholung(hole_tw, adresse,
                                       user_agent=KENNUNG_TARIFWELT,
                                       einmalig=True)
            except Exception as exc:  # noqa: BLE001 - Abruffehler ist ein Befund
                if name == "MediaMarkt":
                    rot(2, "Tarifwelt", f"Sitemap nicht lesbar "
                        f"({type(exc).__name__}: {exc}) - zweite Liste "
                        "nicht prüfbar.")
                else:
                    luecke(2, "Tarifwelt", f"Saturn-Sitemap nicht lesbar "
                           f"({type(exc).__name__}) - gezählt wird die "
                           "MediaMarkt-Sitemap; Saturn teilt dieselbe "
                           "Tarifwelt-Quelle.")
                continue
            if not 200 <= status < 300:
                if name == "MediaMarkt":
                    rot(2, "Tarifwelt", f"Sitemap nicht lesbar "
                        f"(HTTP {status}) - zweite Liste nicht prüfbar.")
                else:
                    luecke(2, "Tarifwelt", f"Saturn-Sitemap nicht lesbar "
                           f"(HTTP {status}) - gezählt wird die "
                           "MediaMarkt-Sitemap; Saturn teilt dieselbe "
                           "Tarifwelt-Quelle.")
                continue
            if name == "MediaMarkt":
                mm_ok = True
            for url in _sitemap_urls(text):
                treffer = re.search(
                    r"/smartphones/([a-z0-9\-]+)/([a-z0-9\-]+)/?$", url)
                if not treffer:
                    continue
                seiten_gesamt += 1
                pfad, slug = treffer.group(1), treffer.group(2)
                if slug.endswith(("-aktion", "-trade-in", "-online-bonus")):
                    aktionen += 1
                elif pfad in ("imoo", "xplora") or "watch" in slug:
                    uhren += 1
                else:
                    sitemap_modelle.add((pfad, slug))
        if mm_ok:
            fehlt = sorted(sitemap_modelle - liste)
            extra = sorted(liste - sitemap_modelle)
            # Sitemap-Modell ohne Listeneintrag: Übersicht frisch
            # abrufen und einordnen (_tarifwelt_fehlende_einordnen).
            # Lieferbar und weder Liste noch Ausschluss heisst ROT
            # (Preise würden still fehlen); belegt nicht lieferbar
            # (jede Stufe available:false) ist eine benannte Lücke -
            # so bleibt die handgepflegte Liste schlank, und sobald
            # ein Modell lieferbar wird, schlägt das Tor laut an.
            # Ausgeschlossene Modelle (AUSGESCHLOSSEN, Entscheidung
            # 11.12.2026) sind eine benannte Lücke mit Namen und
            # Grund, kein ROT - lieferbar wie belegt nicht
            # lieferbar, der Bestand wechselt täglich. ROT nur,
            # wenn die Übersicht nicht lesbar ist oder das Modell
            # aus der Sitemap verschwindet.
            from telco_radar.collect.geraete.tarifwelt_uebersicht import (
                lies_uebersicht)
            ausgeschlossen = {(e[2], e[3]) for e in AUSGESCHLOSSEN.values()}
            namen_ausgeschlossen = {}
            for eintrag in AUSGESCHLOSSEN.values():
                hersteller = (eintrag[0] or "").strip()
                katalog = (eintrag[1] or "").strip()
                namen_ausgeschlossen[(eintrag[2], eintrag[3])] = (
                    katalog
                    if katalog.lower().startswith(hersteller.lower())
                    else f"{hersteller} {katalog}".strip())
            uebersichten = {}
            for pfad, slug in fehlt:
                status, text = hole_mit_wiederholung(
                    hole_tw, "https://tarife-api2.mediamarkt.de/v1/"
                    f"productdetail/{slug}",
                    user_agent=KENNUNG_TARIFWELT, einmalig=True)
                uebersichten[(pfad, slug)] = (
                    status,
                    lies_uebersicht(text) if 200 <= status < 300 else None)
            einordnung = _tarifwelt_fehlende_einordnen(
                fehlt, ausgeschlossen, sitemap_modelle, uebersichten)
            lieferbar_fehlt = [
                f"{pfad}/{slug}" + (f" ({hinweis})" if hinweis else "")
                for pfad, slug, hinweis in einordnung["lieferbar_fehlt"]]
            nicht_lieferbar = [
                f"{pfad}/{slug}"
                for pfad, slug, _ in einordnung["nicht_lieferbar"]]
            ausgeschlossen_lieferbar = [
                f"{namen_ausgeschlossen.get((pfad, slug), slug)} "
                f"({pfad}/{slug})"
                for pfad, slug, _ in
                einordnung["ausgeschlossen_lieferbar"]]
            ausgeschlossen_nicht_lieferbar = [
                f"{namen_ausgeschlossen.get((pfad, slug), slug)} "
                f"({pfad}/{slug})"
                for pfad, slug, _ in
                einordnung["ausgeschlossen_nicht_lieferbar"]]
            ausgeschlossen_veraendert = [
                f"{namen_ausgeschlossen.get((pfad, slug), slug)} "
                f"({pfad}/{slug}): {hinweis}"
                for pfad, slug, hinweis in
                einordnung["ausgeschlossen_veraendert"]]
            if lieferbar_fehlt:
                rot(2, "Tarifwelt", f"Widerspruch: Sitemap nennt "
                    f"{len(lieferbar_fehlt)} lieferbare Smartphone-"
                    "Modelle ohne Eintrag in der Modellliste "
                    f"({len(liste)} Einträge, {seiten_gesamt} "
                    f"Sitemap-Seiten, davon {aktionen} Aktionen und "
                    f"{uhren} Uhren benannt aussortiert): "
                    f"{lieferbar_fehlt} - ihre Preise würden still "
                    "fehlen; in die Liste aufnehmen.")
            if ausgeschlossen_veraendert:
                rot(2, "Tarifwelt", "Ausschlussliste veraltet: "
                    f"{len(ausgeschlossen_veraendert)} ausgeschlossene "
                    "Modelle haben ihre Grundlage geändert "
                    f"({AUSSCHLUSS_GRUND}): "
                    f"{ausgeschlossen_veraendert} - Entscheidung prüfen "
                    "(aufnehmen oder Ausschluss anpassen).")
            if not lieferbar_fehlt and not ausgeschlossen_veraendert:
                ok(2, "Tarifwelt", f"Zweite Liste stimmt: Sitemap nennt "
                   f"{len(sitemap_modelle)} Smartphone-Modelle, "
                   f"{len(sitemap_modelle) - len(nicht_lieferbar) - len(ausgeschlossen_lieferbar) - len(ausgeschlossen_nicht_lieferbar)} "
                   f"in der Modellliste ({len(liste)} Einträge), "
                   f"{len(ausgeschlossen_lieferbar)} ausgeschlossen "
                   f"lieferbar, {len(ausgeschlossen_nicht_lieferbar)} "
                   f"ausgeschlossen belegt nicht lieferbar "
                   f"und {len(nicht_lieferbar)} belegt nicht "
                   f"lieferbar (je benannte Lücke); {seiten_gesamt} "
                   f"Sitemap-Seiten, davon {aktionen} Aktionen und "
                   f"{uhren} Uhren benannt aussortiert.")
            if ausgeschlossen_lieferbar:
                luecke(2, "Tarifwelt", f"{len(ausgeschlossen_lieferbar)} "
                       "Sitemap-Modelle ohne Listeneintrag, "
                       f"{AUSSCHLUSS_GRUND} - ihre Preise fehlen "
                       f"benannt: {ausgeschlossen_lieferbar}.")
            if ausgeschlossen_nicht_lieferbar:
                luecke(2, "Tarifwelt",
                       f"{len(ausgeschlossen_nicht_lieferbar)} "
                       "Sitemap-Modelle ohne Listeneintrag, "
                       f"{AUSSCHLUSS_GRUND}, heute frisch belegt "
                       "nicht lieferbar (jede Speicherstufe "
                       "available:false) - benannte Lücke, täglich "
                       f"geprüft: {ausgeschlossen_nicht_lieferbar}.")
            if nicht_lieferbar:
                luecke(2, "Tarifwelt", f"{len(nicht_lieferbar)} "
                       "Sitemap-Modelle ohne Listeneintrag, frisch "
                       "belegt nicht lieferbar (jede Speicherstufe "
                       f"available:false): {nicht_lieferbar}.")
            je_modell = (daten["teile_json"].get("tarifwelt") or {}) \
                .get("je_modell") or {}
            slug_zu_schluessel = {e[3]: k for k, e in MODELL_SLUGS.items()}
            for pfad, slug in extra:
                schluessel = slug_zu_schluessel.get(slug, slug)
                eintrag = je_modell.get(schluessel) or {}
                if eintrag.get("zeilen") == 0 and eintrag.get("luecken_gruende"):
                    luecke(2, "Tarifwelt", f"Listenmodell {pfad}/{slug} "
                           "steht nicht in der Sitemap und hat keine "
                           f"Zeilen (benannt: "
                           f"{', '.join(str(g) for g in eintrag['luecken_gruende'])}).")
                elif eintrag.get("zeilen"):
                    ok(2, "Tarifwelt", f"Listenmodell {pfad}/{slug} "
                       "steht nicht in der Sitemap, die Schnittstelle "
                       f"liefert es trotzdem ({eintrag['zeilen']} Zeilen).")
                else:
                    rot(2, "Tarifwelt", f"Listenmodell {pfad}/{slug} "
                        "steht nicht in der Sitemap und hat keine "
                        "Zeilen ohne benannten Grund.")
    except SchutzAntwort as exc:
        rot(2, "Tarifwelt", f"Abruf blockiert (Bot-Schutz): {exc}.")
    except Exception as exc:  # noqa: BLE001 - Abruffehler ist ein Befund
        rot(2, "Tarifwelt", f"Zweite Liste nicht lesbar "
            f"({type(exc).__name__}: {exc}).")


# ----------------------------------------------------------------------
# Regeln 3 + 6: Summen-Tor und Stichproben (Neuabruf, 3 je Anbieter)
# ----------------------------------------------------------------------

def _phasen_text(phasen) -> str:
    """Rohsatz-Phasen (Liste von Preisphase oder Text) in die
    Tabellenform 'Monat 1-24: 14.99; Monat 25-offen: 19.99'."""
    if not phasen:
        return ""
    if isinstance(phasen, str):
        return phasen
    teile = []
    for phase in phasen:
        von = getattr(phase, "von", None)
        bis = getattr(phase, "bis", None)
        betrag = getattr(phase, "betrag", None)
        if isinstance(phase, dict):
            von, bis, betrag = (phase.get("von"), phase.get("bis"),
                                phase.get("betrag"))
        if von is None or betrag is None:
            continue
        teile.append(f"Monat {von}-{bis if bis else 'offen'}: "
                     f"{float(betrag):.2f}")
    return "; ".join(teile)


def _vergleiche(zeile: dict, satz: dict, anbieter: str,
                kontext: str) -> bool:
    """Tabellenzeile gegen einen neu gelesenen Rohsatz. Abweichung
    heisst ROT. Gibt True zurück, wenn alles stimmt."""
    alles_ok = True
    for tabelle_feld, satz_feld in (
            ("tarif_monatlich", "tarif_monatlich"),
            ("tarif_listenpreis", "tarif_listenpreis"),
            ("geraet_zuzahlung", "geraet_zuzahlung"),
            ("geraet_monatsrate", "geraet_monatsrate"),
            ("anschlusspreis", "anschlusspreis")):
        alt = zahl(zeile.get(tabelle_feld))
        neu = satz.get(satz_feld)
        neu = float(neu) if isinstance(neu, (int, float)) else zahl(neu)
        if alt is None and neu is None:
            continue
        if not nah(alt, neu):
            rot(6, anbieter, f"{kontext}: {zeile.get('geraet')} / "
                f"{zeile.get('tarif_name')} - {tabelle_feld} in der "
                f"Tabelle {alt}, im Neuabruf {neu}.")
            alles_ok = False
    alt_laufzeit = zahl(zeile.get("laufzeit_monate"))
    neu_laufzeit = satz.get("laufzeit_monate")
    if alt_laufzeit is not None and neu_laufzeit is not None \
            and int(alt_laufzeit) != int(neu_laufzeit):
        rot(6, anbieter, f"{kontext}: {zeile.get('geraet')} / "
            f"{zeile.get('tarif_name')} - Laufzeit in der Tabelle "
            f"{alt_laufzeit}, im Neuabruf {neu_laufzeit}.")
        alles_ok = False
    alt_phasen = (zeile.get("tarif_phasen") or "").strip()
    neu_phasen = _phasen_text(satz.get("tarif_phasen"))
    if alt_phasen and neu_phasen and alt_phasen != neu_phasen:
        rot(6, anbieter, f"{kontext}: {zeile.get('geraet')} / "
            f"{zeile.get('tarif_name')} - Tarifphasen in der Tabelle "
            f"{alt_phasen!r}, im Neuabruf {neu_phasen!r}.")
        alles_ok = False
    return alles_ok


def _satz_passt(zeile: dict, satz: dict) -> bool:
    """Gehört der neu gelesene Satz zu dieser Tabellenzeile? Der
    Rohsatz-Titel trägt Speicher und Farbe mit (z. B. 'Apple iPhone 16
    128 GB schwarz'), die Tabelle nur den Modellnamen - deshalb
    Präfix-Vergleich, kein Gleichheits-Vergleich."""
    name = norm(satz.get("strukturierter_name") or satz.get("titel") or "")
    geraet = norm(zeile.get("geraet"))
    if name != geraet and not name.startswith(geraet + " "):
        return False
    if zahl(satz.get("speicher_gb")) is not None \
            and zahl(zeile.get("speicher_gb")) is not None \
            and int(zahl(satz.get("speicher_gb"))) != int(zahl(zeile.get("speicher_gb"))):
        return False
    # Farbe: der Rohsatz nennt "Horizon Black" / "Sternenweiß", die
    # Tabelle den Slug "horizon-black" / "sternenweiss" - beide
    # Seiten mit derselben Faltung vergleichen, die den Slug
    # erzeugt (Umlaute/ß), sonst trifft keine Umlaut-Farbe je zu.
    farbe_satz = normalisiere(satz.get("farbe") or "")
    farbe_zeile = normalisiere(zeile.get("farbe") or "")
    if farbe_satz and farbe_zeile and farbe_satz != farbe_zeile:
        return False
    if (satz.get("tarif_name") or "").strip() \
            and norm(satz.get("tarif_name")) != norm(zeile.get("tarif_name")):
        return False
    if zahl(satz.get("laufzeit_monate")) is not None \
            and zahl(zeile.get("laufzeit_monate")) is not None \
            and int(zahl(satz.get("laufzeit_monate"))) \
            != int(zahl(zeile.get("laufzeit_monate"))):
        return False
    return True


def _o2_katalog_eintrag(eintraege: list, zeile: dict) -> dict | None:
    """Katalogeintrag derselben Variante (Modell + Speicher + Farbe).
    Der Eintrag trägt den Geräte-Gesamtbetrag totalPrice."""
    speicher = str(int(zahl(zeile.get("speicher_gb")) or 0))
    farbe = (zeile.get("farbe") or "").strip().lower().replace(" ", "-")
    for eintrag in eintraege or []:
        if not isinstance(eintrag, dict):
            continue
        if norm(modellname(eintrag) or "") != norm(zeile.get("geraet")):
            continue
        angebot = str(eintrag.get("offerName") or "").lower()
        if f"{speicher}gb" not in angebot:
            continue
        if farbe and farbe not in angebot:
            continue
        return eintrag
    return None


def _schreibe_gegenpruefung() -> None:
    """Gegenprüfung aus den Stichproben dieses Laufs schreiben
    (Regel 6). Jede Stichprobe steht mit Ergebnis in der Datei;
    MediaMarkt und Saturn teilen die Tarifwelt-Quelle, dieselben
    Stichproben gelten für beide Verkaufsnamen. Was mit diesem
    Verfahren nicht prüfbar ist, steht als offen in der Datei -
    nicht als bestätigt."""
    proben = [b for b in BEFUNDE if b["regel"] in (3, 6)
              and b["anbieter"] != "alle"]
    deutsch = f"{HEUTE[8:10]}.{HEUTE[5:7]}.{HEUTE[0:4]}"
    zeilen = [
        f"# Gegenprüfung: Stichproben im Neuabruf ({deutsch})",
        "",
        "Verfahren: Das Tor hat je Anbieter 3 Zeilen der Tabelle "
        "frisch beim Shop neu abgerufen (dieselben Daten, die die "
        "Seite an den Browser schickt und die auch die Leser lesen) "
        "und jeden Baustein plus die Shop-Summe verglichen. "
        "„Bestätigt\" heißt: Die Zahl steht so in den Shop-Daten. "
        "Eine Abweichung ist ein ROT-Befund und stoppt den Lauf.",
        "",
        "Ehrliche Grenzen: Der Vodafone-Tarifschritt und die "
        "Tarifwelt-Preise sind auf der sichtbaren Seite nicht als "
        "Text prüfbar (sie kommen aus der Schnittstelle) - geprüft "
        "sind dort die Shop-Daten, nicht der sichtbare Text. "
        "MediaMarkt und Saturn teilen eine Quelle (die "
        "Tarifwelt-Schnittstelle); dieselben Stichproben gelten für "
        "beide Verkaufsnamen.",
        "",
    ]
    abgedeckt = []
    for anbieter in ("Vodafone", "o2", "Telekom", "congstar", "Tarifwelt"):
        eigene = [b for b in proben if b["anbieter"] == anbieter]
        titel = ("MediaMarkt / Saturn (Tarifwelt)" if anbieter == "Tarifwelt"
                 else anbieter)
        zeilen.append(f"## {titel}")
        zeilen.append("")
        if eigene:
            abgedeckt.append(anbieter)
            for b in eigene:
                zeilen.append(f"- [{b['art']}] {b['text']}")
        else:
            zeilen.append("- keine Stichprobe in diesem Lauf")
        zeilen.append("")
    (AUSGABE / "gegenpruefung.md").write_text(
        "\n".join(zeilen), encoding="utf-8")
    fehlende = [n for n in ("Vodafone", "o2", "Telekom", "congstar",
                            "Tarifwelt") if n not in abgedeckt]
    for anbieter in fehlende:
        rot(6, anbieter, "Gegenprüfung: keine Stichprobe in diesem Lauf.")
    if not fehlende:
        ok(6, "alle", "Gegenprüfung aus den Stichproben dieses Laufs "
           "geschrieben (gegenpruefung.md, von heute, alle Anbieter "
           "abgedeckt; MediaMarkt/Saturn teilen die Tarifwelt-Quelle).")


def regel3_stichproben(daten: dict, http_cfg: dict, quellen: dict,
                       live: dict, ohne_abruf: bool) -> None:
    teile_csv = daten["teile_csv"]
    teile_json = daten["teile_json"]
    if ohne_abruf:
        rot(3, "alle", "Ohne Abruf nicht prüfbar.")
        rot(6, "alle", "Ohne Abruf nicht prüfbar.")
        return
    # --- Gegenprüfung (Regel 6, Teil 2) ---
    # Die Gegenprüfung ist das Ergebnis der Stichproben DIESES Laufs
    # (unten, je Anbieter 3 Zeilen im Neuabruf) und wird am Ende von
    # regel3_stichproben als gegenpruefung.md geschrieben. Eine
    # handgeschriebene Datei kann im unbeaufsichtigten Tages-Lauf nie
    # „von heute" sein - das Tor verlangte früher genau das und war
    # damit strukturell immer ROT, plus widersprüchlich (ROT
    # „veraltet" und OK „ist von heute" im selben Bericht).
    # --- Vodafone: Detail + Tarif-Sammelabruf, Shop-Summen ---
    try:
        for zeile in stichprobe(teile_csv["vodafone"]):
            kontext = f"Vodafone {zeile.get('geraet')} / {zeile.get('tarif_name')}"
            saetze, grund = _vodafone_saetze_neuabruf(
                http_cfg, quellen, live, zeile)
            if saetze is None:
                rot(3, "Vodafone", f"{kontext}: {grund}.")
                continue
            treffer = [s for s in saetze if _satz_passt(zeile, s)]
            if not treffer:
                rot(3, "Vodafone", f"{kontext}: Zeile im Neuabruf nicht "
                    "bestätigt - kein Satz mit diesem Tarif und dieser "
                    "Laufzeit (oder die Monats-Probe totalMonthlyRatePrice "
                    "ist nicht aufgegangen).")
                continue
            satz = treffer[0]
            if _vergleiche(zeile, satz, "Vodafone", kontext):
                ok(3, "Vodafone", f"{kontext}: Preise stimmen mit dem "
                   "Neuabruf überein (Monats-Probe totalMonthlyRatePrice "
                   "aufgegangen).")
            # Geräte-Gesamtbetrag des Shops gegen die Tabelle.
            komposition = satz.get("_komposition") or {}
            total = vodafone._pfad(komposition, "priceByComponent", "hardware",
                                   "priceByType", "total", "onetime",
                                   "withoutDiscounts", "gross")
            laufzeit = zahl(zeile.get("laufzeit_monate"))
            if total is not None and laufzeit:
                geraet_total = (zahl(zeile.get("geraet_zuzahlung")) or 0) \
                    + laufzeit * (zahl(zeile.get("geraet_monatsrate")) or 0)
                if not nah(float(total), geraet_total):
                    rot(3, "Vodafone", f"{kontext}: Geräte-Gesamtbetrag "
                        f"des Shops {total} €, Tabelle "
                        f"{geraet_total:.2f} € (Anzahlung + {laufzeit:.0f} x "
                        f"Rate).")
                else:
                    ok(3, "Vodafone", f"{kontext}: Geräte-Gesamtbetrag "
                       f"des Shops {total} € stimmt mit der Tabelle überein.")
            else:
                befund(3, "Vodafone", "OK", f"{kontext}: Geräte-Gesamtbetrag "
                       "in dieser Antwort nicht genannt - nur die "
                       "Monats-Probe prüfbar.")
    except SchutzAntwort as exc:
        rot(3, "Vodafone", f"Abruf blockiert (Bot-Schutz): {exc}.")
    except Exception as exc:  # noqa: BLE001 - Abruffehler ist ein Befund
        rot(3, "Vodafone", f"Stichprobe gescheitert "
            f"({type(exc).__name__}: {exc}).")
    # --- o2: Geräteseite zuerst (Katalog kennt nur den Standardtarif) ---
    # Der Katalog nennt je Gerät nur den Standardtarif - eine Zeile mit
    # einem anderen Tarif lässt sich dort nicht bestätigen. Deshalb
    # prüft das Tor o2-Zeilen an ihrer eigenen Geräteseite
    # (lies_konfiguration + _gemessen + bestaetigt) und nimmt den
    # Geräte-Gesamtbetrag totalPrice aus dem Katalogeintrag derselben
    # Variante.
    try:
        hole_o2 = loch(http_cfg, quellen, "o2")
        katalog_text = (live.get("o2") or {}).get("katalog_text")
        katalog_eintraege = []
        if katalog_text:
            try:
                katalog_eintraege = json.loads(katalog_text).get("hardware") or []
            except ValueError:
                katalog_eintraege = []
        for zeile in stichprobe(teile_csv["o2"]):
            kontext = f"o2 {zeile.get('geraet')} / {zeile.get('tarif_name')}"
            # (a) Geräteseite: Komponenten gegen die live Seite.
            # Young-Zeilen tragen als quelle_url die Beleg-Adresse
            # ohne tarif-Parameter (der Young-Slug existiert auf der
            # Privatkunden-Seite nicht) - sie zeigt das
            # Standardangebot. Gemessen wird wie in
            # o2_nachmessen.py: Zielgruppe studenten plus
            # tarif=<tarif_id> der Zeile.
            mess_url = zeile.get("quelle_url") or ""
            if (zeile.get("kundengruppe") or "").strip().lower() == "young" \
                    and "tarif=" not in mess_url.split("?", 1)[-1].replace(
                        "ohne-tarif=", ""):
                mess_url = mess_url.replace(
                    "zielgruppe=privatkunden", "zielgruppe=studenten")
                trenner = "&" if "?" in mess_url else "?"
                mess_url += f"{trenner}tarif={zeile.get('tarif_id') or ''}"
            try:
                status, text = hole_o2(mess_url)
            except Exception as exc:  # noqa: BLE001 - Abruffehler ist ein Befund
                rot(6, "o2", f"{kontext}: Geräteseite nicht lesbar "
                    f"({type(exc).__name__}).")
                continue
            if not 200 <= status < 300:
                rot(6, "o2", f"{kontext}: Geräteseite HTTP {status}.")
                continue
            try:
                pv = o2.lies_konfiguration(text)
                gemessen = o2._gemessen(pv)
            except GeraeteAbrufFehler as exc:
                rot(6, "o2", f"{kontext}: Geräteseite nicht lesbar ({exc}).")
                continue
            if gemessen is None:
                rot(6, "o2", f"{kontext}: Seite nennt kein gemessenes Angebot.")
                continue
            kandidat = SimpleNamespace(
                tarif_id=str(zeile.get("tarif_id") or ""),
                laufzeit_monate=int(zahl(zeile.get("laufzeit_monate")) or 0) or None,
                geraet_monatsrate=zahl(zeile.get("geraet_monatsrate")),
                geraet_zuzahlung=zahl(zeile.get("geraet_zuzahlung")),
                tarif_monatlich=zahl(zeile.get("tarif_monatlich")),
            )
            if not _o2nm.bestaetigt(kandidat, gemessen):
                rot(6, "o2", f"{kontext}: Seite nennt ein anderes Angebot "
                    f"als die Tabelle (gemessen: {gemessen}).")
                continue
            ok(6, "o2", f"{kontext}: Seite bestätigt die Zeile (Tarif, "
               "Laufzeit, Rate, Anzahlung).")
            # Monats-Probe monthlyCharges (Shop-Summe).
            monatssumme = None
            for option in (pv.get("tariff") or {}).get("tariffOptions") or []:
                if isinstance(option, dict) and option.get("monthlyCharges") is not None:
                    if option.get("selected"):
                        monatssumme = float(option["monthlyCharges"])
                        break
                    if monatssumme is None:
                        monatssumme = float(option["monthlyCharges"])
            if monatssumme is not None:
                erwartet = (gemessen.get("rate") or 0) + (gemessen.get("tarif_rate") or 0)
                if not nah(monatssumme, erwartet):
                    rot(3, "o2", f"{kontext}: Monats-Probe monthlyCharges "
                        f"{monatssumme} € gegen Gerät {gemessen.get('rate')} € "
                        f"+ Tarif {gemessen.get('tarif_rate')} € = "
                        f"{erwartet:.2f} € - geht nicht auf.")
                else:
                    ok(3, "o2", f"{kontext}: Monats-Probe monthlyCharges "
                       f"{monatssumme} € stimmt.")
            # (b) Katalog: Geräte-Gesamtbetrag totalPrice derselben Variante.
            eintrag = _o2_katalog_eintrag(katalog_eintraege, zeile)
            if eintrag is None:
                befund(3, "o2", "OK", f"{kontext}: Katalogeintrag für die "
                       "Variante nicht gefunden - totalPrice hier nicht "
                       "prüfbar (die Geräteseite hat die Zeile bestätigt).")
                continue
            preis = eintrag.get("price") or {}
            total = preis.get("totalPrice")
            einmalig = preis.get("oneTimePrice")
            monatlich = preis.get("monthlyPrice")
            if total is None or einmalig is None or monatlich is None:
                befund(3, "o2", "OK", f"{kontext}: Katalogeintrag ohne "
                       "totalPrice/oneTimePrice/monthlyPrice.")
                continue
            treffer_n = re.search(r"(\d+)x", str(eintrag.get("offerName") or ""))
            n = int(treffer_n.group(1)) if treffer_n else None
            if n is None and monatlich:
                n = round((float(total) - float(einmalig)) / float(monatlich))
            # Nur vergleichbar, wenn der Katalogeintrag dasselbe
            # Angebot nennt wie die Zeile (Monatspreis Gerät+Tarif
            # und Laufzeit gleich). Sonst ist sein totalPrice die
            # Summe eines anderen Angebots (Standardtarif) - kein
            # Widerspruch zur Tabelle (Galaxy A17 Young, 11.12.2026:
            # Katalog 1 + 36 x 28,49 gegen totalPrice 1.134,64).
            monats_preis_zeile = (zahl(zeile.get("geraet_monatsrate")) or 0) \
                + (zahl(zeile.get("tarif_monatlich")) or 0)
            vergleichbar = bool(n) \
                and n == int(zahl(zeile.get("laufzeit_monate")) or 0) \
                and nah(float(monatlich), monats_preis_zeile)
            if n and not vergleichbar:
                befund(3, "o2", "OK", f"{kontext}: Katalogeintrag nennt "
                       "ein anderes Angebot (Monatspreis/Laufzeit "
                       "weichen von der Zeile ab) - totalPrice hier "
                       "nicht vergleichbar (die Geräteseite hat die "
                       "Zeile bestätigt).")
            elif n and not nah(float(einmalig) + n * float(monatlich), float(total)):
                rot(3, "o2", f"{kontext}: Geräte-totalPrice-Probe geht "
                    f"nicht auf - {einmalig} + {n} x {monatlich} = "
                    f"{float(einmalig) + n * float(monatlich):.2f} €, "
                    f"Katalog nennt {total} €.")
            elif n:
                ok(3, "o2", f"{kontext}: Geräte-totalPrice-Probe "
                   f"aufgegangen ({einmalig} + {n} x {monatlich} = "
                   f"{total} €).")
                # Gegen die Zeile nur, wenn der Eintrag denselben
                # Monatspreis nennt wie die Zeile (Gerät + Tarif):
                # Der Katalogeintrag gehört zum Standardtarif, die
                # Zeile kann einen anderen Tarif haben - dann ist sein
                # totalPrice eine andere Summe (nicht falsch, nur anders).
                monats_preis_zeile = (zahl(zeile.get("geraet_monatsrate")) or 0) \
                    + (zahl(zeile.get("tarif_monatlich")) or 0)
                if n == int(zahl(zeile.get("laufzeit_monate")) or 0) \
                        and nah(float(monatlich), monats_preis_zeile):
                    tabelle_total = (zahl(zeile.get("geraet_zuzahlung")) or 0) \
                        + n * monats_preis_zeile
                    if not nah(float(total), tabelle_total):
                        rot(3, "o2", f"{kontext}: Geräte-Gesamtbetrag des "
                            f"Shops {total} €, Tabelle "
                            f"{tabelle_total:.2f} €.")
    except SchutzAntwort as exc:
        rot(3, "o2", f"Abruf blockiert (Bot-Schutz): {exc}.")
    except Exception as exc:  # noqa: BLE001 - Abruffehler ist ein Befund
        rot(3, "o2", f"Stichprobe gescheitert "
            f"({type(exc).__name__}: {exc}).")
    # --- congstar: Geräteseite + paymentVariants[].total ---
    try:
        hole_cg = loch(http_cfg, quellen, "congstar")
        for zeile in stichprobe(teile_csv["congstar"]):
            kontext = f"congstar {zeile.get('geraet')} / {zeile.get('tarif_name')}"
            try:
                status, text = hole_cg(zeile.get("quelle_url") or "")
            except Exception as exc:  # noqa: BLE001 - Abruffehler ist ein Befund
                rot(3, "congstar", f"{kontext}: Geräteseite nicht lesbar "
                    f"({type(exc).__name__}).")
                continue
            if not 200 <= status < 300:
                rot(3, "congstar", f"{kontext}: Geräteseite HTTP {status}.")
                continue
            saetze = congstar.lies_buendel(text, zeile.get("quelle_url") or "")
            treffer = [s for s in saetze if _satz_passt(zeile, s)]
            if not treffer:
                rot(3, "congstar", f"{kontext}: Zeile im Neuabruf nicht "
                    "bestätigt - kein Satz (oder die total-Probe ist nicht "
                    "aufgegangen).")
                continue
            # Zahlweise genau vergleichen: lies_buendel liefert nur
            # Raten-Sätze; der Einmalpreis mit Tarif steht als Feld
            # einmalzahlung_mit_tarif an jedem Satz. Eine
            # Einmalzahlungs-Zeile (Zuzahlung 649 €, keine Rate) gegen
            # den Raten-Satz (1 € + 27 € Rate) zu vergleichen war ein
            # Fehler im Tor, kein Datenfehler - beide Varianten
            # summieren sich auf denselben Geräte-Gesamtbetrag.
            einmal = (zeile.get("zahlweise") or "").startswith("Einmalzahlung")
            if einmal:
                satz = dict(treffer[0])
                satz["geraet_zuzahlung"] = satz.get("einmalzahlung_mit_tarif")
                satz["geraet_monatsrate"] = None
                satz["laufzeit_monate"] = None
            else:
                satz = treffer[0]
            if _vergleiche(zeile, satz, "congstar", kontext):
                ok(3, "congstar", f"{kontext}: Preise stimmen mit dem "
                   "Neuabruf überein.")
            # Shop-Summe paymentVariants[].total gegen die Tabelle.
            # WICHTIG: Die Zahlweisen sind TARIFABHÄNGIG - sie stehen in
            # prefetchedPlansWithDevicesPrices (je Plan x Variante), nicht
            # in den Geräte-Varianten (dort steht nur der Basispreis).
            # Das Tor nutzt dieselbe Funktion wie der Leser
            # (_produktseiten_plaene).
            try:
                nutzlast = congstar._nutzlast(text)
                plaene = congstar._produktseiten_plaene(nutzlast)
            except Exception as exc:  # noqa: BLE001 - Parsefehler ist ein Befund
                rot(3, "congstar", f"{kontext}: Nutzlast nicht lesbar "
                    f"({type(exc).__name__}).")
                continue
            if not plaene:
                rot(3, "congstar", f"{kontext}: Keine Pläne in der Nutzlast.")
                continue
            laufzeit = zahl(zeile.get("laufzeit_monate"))
            # Gesuchte Zahlweise: Raten = INSTALLMENT_PLAN mit der
            # Laufzeit der Zeile; Einmalzahlung = ONE_TIME_PURCHASE
            # ohne Vertragsdauer (contractDuration 0, wie der Leser
            # _einmalpreis_mit_tarif sie liest). Eine Raten-Zeile ohne
            # Laufzeit ist ein benannter Befund, kein Absturz.
            if not einmal and laufzeit is None:
                rot(3, "congstar", f"{kontext}: Raten-Zeile ohne "
                    "Laufzeit in der Tabelle - Shop-Summe nicht prüfbar.")
                continue
            gesucht_typ = "ONE_TIME_PURCHASE" if einmal else "INSTALLMENT_PLAN"
            gesucht_dauer = 0 if einmal else laufzeit
            gefunden = False
            for plan in plaene:
                if gefunden:
                    break
                if norm(plan.get("title") or "") != norm(zeile.get("tarif_name")):
                    continue
                for gruppe in plan.get("devices") or []:
                    if gefunden:
                        break
                    for v in gruppe.get("variants") or []:
                        speicher = congstar._speicher_gb((v.get("memory") or {}))
                        farbe = str(((v.get("color") or {}).get("name") or "")).strip()
                        if speicher != zahl(zeile.get("speicher_gb")) \
                                or normalisiere(farbe) \
                                != normalisiere(zeile.get("farbe") or ""):
                            continue
                        for zahlweise in (v.get("prices") or {}).get("paymentVariants") or []:
                            if zahlweise.get("type") != gesucht_typ:
                                continue
                            dauer = zahlweise.get("contractDuration")
                            try:
                                dauer_ok = float(dauer) == float(gesucht_dauer)
                            except (TypeError, ValueError):
                                dauer_ok = False
                            if not dauer_ok:
                                continue
                            if zahlweise.get("subtype") not in (None, "", "UNSPECIFIED"):
                                continue
                            gefunden = True
                            einmalig = (zahlweise.get("oneTime") or {}).get("discounted")
                            rate = (zahlweise.get("recurring") or {}).get("discounted")
                            total = zahlweise.get("total")
                            if einmal:
                                # Einmalzahlung: total muss die
                                # Zuzahlung der Zeile sein.
                                if einmalig is None or total is None:
                                    rot(3, "congstar", f"{kontext}: "
                                        "Einmalzahlungs-Zahlweise ohne "
                                        "Beträge in der Nutzlast.")
                                elif not nah(float(einmalig), float(total)):
                                    rot(3, "congstar", f"{kontext}: Shop-Summe "
                                        f"geht nicht auf - Einmalzahlung "
                                        f"{einmalig} €, Shop nennt total "
                                        f"{total} €.")
                                elif not nah(float(total),
                                             zahl(zeile.get("geraet_zuzahlung"))):
                                    rot(3, "congstar", f"{kontext}: "
                                        f"Geräte-Gesamtbetrag des Shops "
                                        f"{total} €, Tabelle "
                                        f"{zeile.get('geraet_zuzahlung')} €.")
                                else:
                                    ok(3, "congstar", f"{kontext}: "
                                       f"Geräte-Gesamtbetrag des Shops "
                                       f"{total} € stimmt mit der Tabelle "
                                       "überein (Einmalzahlung).")
                                break
                            if einmalig is None or rate is None or total is None:
                                continue
                            shop_summe = einmalig + laufzeit * rate
                            tabelle_summe = (zahl(zeile.get("geraet_zuzahlung")) or 0) \
                                + laufzeit * (zahl(zeile.get("geraet_monatsrate")) or 0)
                            if not nah(shop_summe, float(total)):
                                rot(3, "congstar", f"{kontext}: Shop-Summe geht nicht "
                                    f"auf - {einmalig} + {laufzeit:.0f} x {rate} = "
                                    f"{shop_summe:.2f} €, Shop nennt total {total} €.")
                            elif not nah(float(total), tabelle_summe):
                                rot(3, "congstar", f"{kontext}: Geräte-Gesamtbetrag "
                                    f"des Shops {total} €, Tabelle "
                                    f"{tabelle_summe:.2f} €.")
                            else:
                                ok(3, "congstar", f"{kontext}: Geräte-Gesamtbetrag "
                                   f"des Shops {total} € stimmt mit der Tabelle überein.")
                            break
            if not gefunden:
                if einmal:
                    rot(3, "congstar", f"{kontext}: Keine "
                        "Einmalzahlungs-Zahlweise für diesen Tarif in "
                        "der Nutzlast.")
                else:
                    rot(3, "congstar", f"{kontext}: Keine Raten-Zahlweise mit "
                        f"{laufzeit:.0f} Monaten für diesen Tarif in der Nutzlast.")
        # Shop-Summe als Feld: geraet_gesamtbetrag
        # (paymentVariants[].total) steht seit dem Vollbau in der
        # Tabelle - je Stichproben-Zeile muss es da sein und zu
        # Anzahlung + N x Rate passen (Einmalzahlung: N = 0).
        ohne_feld = []
        feld_falsch = []
        for zeile in stichprobe(teile_csv["congstar"]):
            total = zahl(zeile.get("geraet_gesamtbetrag"))
            laufzeit = zahl(zeile.get("laufzeit_monate"))
            if total is None:
                ohne_feld.append(zeile.get("sku_id") or "?")
                continue
            erwartet = ((zahl(zeile.get("geraet_zuzahlung")) or 0)
                        + (laufzeit or 0)
                        * (zahl(zeile.get("geraet_monatsrate")) or 0))
            if not nah(total, erwartet):
                feld_falsch.append(
                    f"{zeile.get('sku_id')}: Feld {total} €, Zeile "
                    f"{erwartet:.2f} €")
        if ohne_feld:
            rot(3, "congstar", "Shop-Summe fehlt als Feld "
                f"(geraet_gesamtbetrag): {ohne_feld[:3]}")
        elif feld_falsch:
            rot(3, "congstar", "Shop-Summe passt nicht zur Zeile: "
                f"{feld_falsch[:3]}")
        else:
            ok(3, "congstar", "Shop-Summe paymentVariants[].total steht "
               "als Feld (geraet_gesamtbetrag) in der Tabelle und passt "
               "zu Anzahlung + N x Rate.")
    except SchutzAntwort as exc:
        rot(3, "congstar", f"Abruf blockiert (Bot-Schutz): {exc}.")
    except Exception as exc:  # noqa: BLE001 - Abruffehler ist ein Befund
        rot(3, "congstar", f"Stichprobe gescheitert "
            f"({type(exc).__name__}: {exc}).")
    # --- Tarifwelt: Detailabruf, Shop-Summen totalAmount ---
    try:
        hole_mm = loch(http_cfg, quellen, "MediaMarkt")
        for zeile in stichprobe(teile_csv["tarifwelt"]):
            kontext = (f"Tarifwelt {zeile.get('geraet')} / "
                       f"{zeile.get('tarif_name')}")
            api_url = _tarifwelt_detail_url(zeile)
            try:
                status, text = hole_mit_wiederholung(hole_mm, api_url, user_agent=KENNUNG_TARIFWELT,
                                       einmalig=True)
            except Exception as exc:  # noqa: BLE001 - Abruffehler ist ein Befund
                rot(3, "Tarifwelt", f"{kontext}: Detailabruf gescheitert "
                    f"({type(exc).__name__}).")
                continue
            if status in (403, 406, 429):
                rot(3, "Tarifwelt", f"{kontext}: Detailabruf blockiert "
                    f"(HTTP {status}) - harter Abbruch, kein Umgehen.")
                continue
            if not 200 <= status < 300:
                rot(3, "Tarifwelt", f"{kontext}: Detailabruf HTTP {status}.")
                continue
            try:
                detail = json.loads(text)
            except ValueError:
                rot(3, "Tarifwelt", f"{kontext}: Detailantwort kein JSON.")
                continue
            kosten = detail.get("costs") or {}
            einmal = (kosten.get("oneTimeCosts") or {}).get("totalAmount")
            monatlich = (kosten.get("monthlyCosts") or {}).get("totalAmount")
            if einmal is None or monatlich is None:
                rot(3, "Tarifwelt", f"{kontext}: Shop nennt keine "
                    "totalAmount-Summen in den Kosten.")
                continue
            unsere = float(einmal) + 24 * float(monatlich)
            tabelle_summe = zahl(zeile.get("gesamtkosten_eur"))
            if tabelle_summe is None:
                rot(3, "Tarifwelt", f"{kontext}: Zeile ohne Summe, Shop "
                    f"nennt {unsere:.2f} €.")
            elif not nah(unsere, tabelle_summe):
                rot(3, "Tarifwelt", f"{kontext}: Shop-Summe "
                    f"{einmal} € + 24 x {monatlich} € = {unsere:.2f} €, "
                    f"Tabelle {tabelle_summe} €.")
            else:
                ok(3, "Tarifwelt", f"{kontext}: Shop-Summe "
                   f"{einmal} € + 24 x {monatlich} € = {unsere:.2f} € "
                   f"stimmt mit der Tabelle überein.")
            # Einzelposten gegen die Zeile.
            posten_einmal = (kosten.get("oneTimeCosts") or {}).get("items") or []
            posten_monat = (kosten.get("monthlyCosts") or {}).get("items") or []
            for posten in posten_einmal:
                beschreibung = str(posten.get("description") or posten.get("name") or "")
                betrag = posten.get("amount") or posten.get("price")
                if "Anschluss" in beschreibung and betrag is not None:
                    if not nah(float(betrag), zahl(zeile.get("anschlusspreis"))):
                        rot(6, "Tarifwelt", f"{kontext}: Anschlusspreis "
                            f"Shop {betrag} €, Tabelle "
                            f"{zeile.get('anschlusspreis')} €.")
                if "Versand" in beschreibung and betrag is not None:
                    if not nah(float(betrag), 5.95):
                        rot(6, "Tarifwelt", f"{kontext}: Versand Shop "
                            f"{betrag} €, Festwert 5,95 €.")
            for posten in posten_monat:
                betrag = posten.get("amount") or posten.get("price")
                if betrag is not None and not nah(
                        float(betrag), zahl(zeile.get("tarif_monatlich"))):
                    rot(6, "Tarifwelt", f"{kontext}: Monatspreis Shop "
                        f"{betrag} €, Tabelle "
                        f"{zeile.get('tarif_monatlich')} €.")
        # Shop-Summen als Felder: shop_einmal_summe / shop_monat_summe
        # (oneTimeCosts/monthlyCosts.totalAmount) stehen seit dem
        # Vollbau in der Tabelle - je Stichproben-Zeile muss einmal +
        # 24 x monatlich die Gesamtkosten ergeben.
        ohne_feld = []
        feld_falsch = []
        for zeile in stichprobe(teile_csv["tarifwelt"]):
            einmal = zahl(zeile.get("shop_einmal_summe"))
            monatlich = zahl(zeile.get("shop_monat_summe"))
            summe = zahl(zeile.get("gesamtkosten_eur"))
            if einmal is None or monatlich is None:
                ohne_feld.append(zeile.get("sku_id") or "?")
                continue
            if summe is not None and not nah(einmal + 24 * monatlich, summe):
                feld_falsch.append(
                    f"{zeile.get('sku_id')}: Feld {einmal} € + 24 x "
                    f"{monatlich} € = {einmal + 24 * monatlich:.2f} €, "
                    f"Tabelle {summe} €")
        if ohne_feld:
            rot(3, "Tarifwelt", "Shop-Summen fehlen als Feld "
                f"(shop_einmal_summe/shop_monat_summe): {ohne_feld[:3]}")
        elif feld_falsch:
            rot(3, "Tarifwelt", "Shop-Summen passen nicht zur Zeile: "
                f"{feld_falsch[:3]}")
        else:
            ok(3, "Tarifwelt", "Shop-Summen oneTimeCosts/monthlyCosts."
               "totalAmount stehen als Felder in der Tabelle und ergeben "
               "die Gesamtkosten.")
    except SchutzAntwort as exc:
        rot(3, "Tarifwelt", f"Abruf blockiert (Bot-Schutz): {exc}.")
    except Exception as exc:  # noqa: BLE001 - Abruffehler ist ein Befund
        rot(3, "Tarifwelt", f"Stichprobe gescheitert "
            f"({type(exc).__name__}: {exc}).")
    # --- Telekom: Die rohe Produktseite liefert keine Preisdaten
    # (productList.data leer) - die Summen-Probe braucht den Browser.
    # Darum prüft das Tor hier die Summen-Probe des Leser-Laufs
    # (telekom.json): Jede Raten-Zeile mit Summe muss ihre Probe gegen
    # die Shop-Summen bestanden haben (totalPrices: einmalige Zahlung
    # und monatliche Bündelsumme je Ratenstufe). Einmalzahlungs-Zeilen
    # haben keine Raten-Probe - sie zählen hier nicht mit.
    tk_json = teile_json.get("telekom") or {}
    probe = tk_json.get("summen_probe_zeilen")
    raten_mit_summe = sum(
        1 for z in teile_csv["telekom"]
        if (z.get("gesamtkosten_eur") or "").strip()
        and (z.get("zahlweise") or "").startswith("Raten"))
    if not isinstance(probe, int):
        rot(3, "Telekom", "Summen-Probe nicht zählbar: telekom.json "
            "nennt keine summen_probe_zeilen.")
    elif probe != raten_mit_summe:
        rot(3, "Telekom", f"Summen-Probe unvollständig: {probe} von "
            f"{raten_mit_summe} Raten-Zeilen mit Summe haben die Probe "
            "gegen die Shop-Summen bestanden - die übrigen Raten-Zeilen "
            "sind nicht gegen eine Shop-Summe geprüft.")
    elif probe == 0:
        rot(3, "Telekom", "Keine Raten-Zeile hat die Summen-Probe "
            "bestanden.")
    else:
        ok(3, "Telekom", f"Summen-Probe: {probe} von {probe} "
           "Raten-Zeilen mit Summe gegen die Shop-Summen (totalPrices) "
           "geprüft - alle bestanden.")
    probe_einmal = tk_json.get("summen_probe_einmal_zeilen")
    einmal_mit_summe = sum(
        1 for z in teile_csv["telekom"]
        if (z.get("gesamtkosten_eur") or "").strip()
        and (z.get("zahlweise") or "").startswith("Einmalzahlung"))
    if not isinstance(probe_einmal, int):
        rot(3, "Telekom", "Summen-Probe Einmalzahlung nicht zählbar: "
            "telekom.json nennt keine summen_probe_einmal_zeilen.")
    elif probe_einmal != einmal_mit_summe:
        rot(3, "Telekom", f"Summen-Probe Einmalzahlung unvollständig: "
            f"{probe_einmal} von {einmal_mit_summe} "
            "Einmalzahlungs-Zeilen mit Summe haben die Probe gegen "
            "die einmalige Shop-Summe bestanden.")
    else:
        ok(3, "Telekom", f"Summen-Probe Einmalzahlung: {probe_einmal} "
           f"von {probe_einmal} Zeilen mit Summe gegen die einmalige "
           "Shop-Summe (totalPrices) geprüft - alle bestanden.")
    # Gegenprüfung aus den Stichproben dieses Laufs (Regel 6).
    _schreibe_gegenpruefung()


# ----------------------------------------------------------------------
# Regel 7: Vergleich mit der Tabelle von gestern
# ----------------------------------------------------------------------

def _tabelle_gestern() -> list[dict] | None:
    """Die letzte veröffentlichte Tabelle aus git.

    „Gestern" ist die Tabelle, die vor diesem Lauf veröffentlicht
    war - im Tages-Lauf die eingecheckte tabelle-alle.csv (HEAD),
    während die neue Tabelle uncommittet in der Arbeitskopie liegt.
    HEAD~1 war falsch: Nach dem Squash-Merge von Entwurf #12 hatte
    der vorherige Commit gar keine Tabelle, und an normalen Tagen
    liegt zwischen zwei Daten-Commits der Nachrichten-Job - HEAD~1
    wäre dann zufällig richtig oder falsch. Darum: die jüngste
    eingecheckte Tabelle, die sich von der Arbeitskopie
    unterscheidet."""
    import io
    try:
        heute_bytes = (AUSGABE / "tabelle-alle.csv").read_bytes()
        log = subprocess.run(
            ["git", "log", "--format=%H", "-20", "--",
             "outputs/poc-daten/tabelle-alle.csv"],
            cwd=str(ROOT), capture_output=True, text=True, timeout=30,
            check=True,
        )
        for commit in log.stdout.split():
            ausgabe = subprocess.run(
                ["git", "show",
                 f"{commit}:outputs/poc-daten/tabelle-alle.csv"],
                cwd=str(ROOT), capture_output=True, timeout=30,
                check=False,
            )
            if ausgabe.returncode != 0 or not ausgabe.stdout:
                continue
            if ausgabe.stdout == heute_bytes:
                continue
            return list(csv.DictReader(
                io.StringIO(ausgabe.stdout.decode("utf-8"))))
    except (subprocess.CalledProcessError, subprocess.TimeoutExpired,
            FileNotFoundError, OSError):
        return None
    return None


def _modell_noch_im_soll(zeile: dict, live: dict) -> bool:
    """Steht das Modell dieser Zeile noch in der heutigen Soll-Liste?"""
    schluessel = anbieter_schluessel(zeile.get("anbieter") or "")
    if schluessel == "vodafone":
        soll = (live.get("vodafone") or {}).get("soll_namen") or set()
        return norm(zeile.get("geraet")) in {norm(n) for n in soll}
    if schluessel == "o2":
        soll = (live.get("o2") or {}).get("soll_namen") or set()
        return norm(zeile.get("geraet")) in soll
    if schluessel == "telekom":
        soll = (live.get("telekom") or {}).get("soll_namen") or set()
        return (zeile.get("geraet") or "") in soll
    if schluessel == "congstar":
        soll = (live.get("congstar") or {}).get("soll_urls") or set()
        return (zeile.get("quelle_url") or "") in soll
    if schluessel == "tarifwelt":
        soll = (live.get("tarifwelt") or {}).get("soll_slugs") or set()
        pfad = urlparse(zeile.get("quelle_url") or "").path.rstrip("/")
        return pfad.rsplit("/", 1)[-1] in soll if pfad else False
    return False


def _preise_gleich(a: dict, b: dict) -> bool:
    for feld in ("tarif_monatlich", "geraet_zuzahlung",
                 "geraet_monatsrate", "anschlusspreis",
                 "gesamtkosten_eur"):
        wa, wb = zahl(a.get(feld)), zahl(b.get(feld))
        if wa is None and wb is None:
            continue
        if not nah(wa, wb):
            return False
    return True


def _in_lueckenliste(zeile: dict, daten: dict) -> str | None:
    """Steht das Verschwinden dieser Zeile mit Grund in der
    Lückenliste des Lesers (z. B. nicht vorrätig, Ratenstufe fehlt,
    Abruf gescheitert)? Das ist ein benannter Grund, aber KEINE
    Sortiment-Behauptung."""
    schluessel = anbieter_schluessel(zeile.get("anbieter") or "")
    luecken = (daten["teile_json"].get(schluessel) or {}).get("luecken") or {}
    geraet = zeile.get("geraet") or ""
    tarif = zeile.get("tarif_name") or ""
    # Tarif-Kurzform wie in den Lückentexten ("Telekom X M: ...").
    kurz = tarif.replace("MagentaMobil ", "").strip()
    for text in luecken:
        t = str(text)
        if geraet not in t:
            continue
        if tarif in t or (kurz and f" {kurz}:" in t) \
                or "nicht vorrätig" in t or "Ratenstufe" in t \
                or "Young" in t and (zeile.get("kundengruppe") or "").lower() == "young":
            return t
    return None


def _vodafone_tarifnamen(http_cfg: dict, quellen: dict, live: dict,
                         geraet: str) -> set[str] | None:
    """Tarifnamen, die die Vodafone-Tarifantwort für ein Gerät heute
    nennt (None = nicht lesbar)."""
    soll_ids = (live.get("vodafone") or {}).get("soll_ids") or {}
    vid = _vodafone_vid(live, geraet)
    if not vid:
        # Irgendein Gerät der Liste: die Tarifliste ist geräteübergreifend.
        vid = next(iter(soll_ids.values()), None)
    if not vid:
        return None
    hole_vf = loch(http_cfg, quellen, "Vodafone", timeout=90)
    kopfzeilen = dict((quellen.get("Vodafone") or {}).get("kopfzeilen") or {})
    status, text = hole_vf(
        "https://api.vodafone.de/glados/v2/hardware/v2/virtualItem/"
        f"{vid}?businessTransaction=newContract"
        "&salesChannel=Online.Consumer", kopfzeilen=kopfzeilen)
    if not 200 <= status < 300:
        return None
    knoten = (json.loads(text).get("data") or {})
    hw_ids = [str(a.get("hardwareId") or "") for a in knoten.get("atomics") or []]
    hw_ids = [h for h in hw_ids if h]
    if not hw_ids:
        return None
    status2, text2 = hole_vf(
        "https://api.vodafone.de/glados/v2/tariff/v2/hardware"
        f"?hardwareId={','.join(sorted(hw_ids))}&"
        "businessTransaction=newContract&salesChannel=Online.Consumer",
        kopfzeilen=kopfzeilen)
    if not 200 <= status2 < 300:
        return None
    angebote = vodafone._buendel_aus_tarifantwort(text2)
    namen = set()
    for paare in angebote.values():
        for name, _komposition in paare:
            namen.add(name)
    return namen


def _vodafone_varianten(http_cfg: dict, quellen: dict, live: dict,
                        geraet: str) -> set[tuple[str, str]] | None:
    """(Speicher, Farbe normalisiert) je Variante, die die
    Vodafone-Detailantwort heute nennt (None = nicht lesbar)."""
    vid = _vodafone_vid(live, geraet)
    if not vid:
        return None
    hole_vf = loch(http_cfg, quellen, "Vodafone", timeout=90)
    kopfzeilen = dict((quellen.get("Vodafone") or {}).get("kopfzeilen") or {})
    status, text = hole_vf(
        "https://api.vodafone.de/glados/v2/hardware/v2/virtualItem/"
        f"{vid}?businessTransaction=newContract"
        "&salesChannel=Online.Consumer", kopfzeilen=kopfzeilen)
    if not 200 <= status < 300:
        return None
    knoten = (json.loads(text).get("data") or {})
    varianten = set()
    for atom in knoten.get("atomics") or []:
        if not isinstance(atom, dict):
            continue
        kapazitaet = str(((atom.get("capacity") or {})
                          .get("displayLabel")) or "")
        treffer = re.search(r"(\d+)", kapazitaet)
        speicher = treffer.group(1) if treffer else ""
        if "TB" in kapazitaet.upper() and speicher:
            speicher = str(int(speicher) * 1024)
        farbe = str(((atom.get("color") or {}).get("displayLabel")) or "")
        varianten.add((speicher, normalisiere(farbe)))
    return varianten or None


def _sprung_bestaetigt(zeile: dict, feld: str, daten: dict,
                       http_cfg: dict, quellen: dict, live: dict,
                       cache: dict) -> tuple[bool, str]:
    """Neuen Wert einer Sprung-Zeile im Neuabruf bestätigen.
    Gibt (bestätigt, Belegtext) zurück."""
    schluessel = anbieter_schluessel(zeile.get("anbieter") or "")
    neu = zahl(zeile.get(feld))
    url = zeile.get("quelle_url") or ""
    try:
        if schluessel == "telekom":
            # Rohabruf der Produktseite (totalPrices). Antwortet der
            # Shop mit der Prüfseite (202, wie aus GitHub), zählt für
            # Raten-Zeilen die Summen-Probe des Leser-Laufs: Jede
            # Raten-Zeile mit Summe hat sie gegen die Shop-Summen
            # bestanden (Regel 3 zählt das nach).
            if url not in cache:
                hole_tk = loch(http_cfg, quellen, "Telekom")
                cache[url] = hole_tk(url)
            status, text = cache[url]
            if 200 <= status < 300 and "__INITIAL_STATE__" in (text or ""):
                import telekom_lauf as _tkl
                lauf = _tkl.Lauf("tor-sprung")
                buendel = _tkl._telekom_seite(
                    text, url, zeile.get("tarif_id") or "",
                    (zeile.get("tarif_name") or "").replace(
                        "MagentaMobil ", ""),
                    lauf, zeile.get("geraet") or "", zeile.get("sku_id") or "")
                for b in buendel:
                    if (b.laufzeit_monate or None) != (
                            int(zahl(zeile.get("laufzeit_monate")))
                            if zahl(zeile.get("laufzeit_monate")) else None):
                        continue
                    wert = getattr(b, feld, None)
                    if wert is not None and nah(float(wert), neu):
                        return True, (f"Produktseite nennt heute {wert} € "
                                      f"({url}, {HEUTE})")
                return False, f"Produktseite nennt den neuen Wert nicht ({url})"
            zahlweise = zeile.get("zahlweise") or ""
            if zahlweise.startswith(("Raten", "Einmalzahlung")):
                einmal = zahlweise.startswith("Einmalzahlung")
                probe = (daten["teile_json"].get("telekom") or {}).get(
                    "summen_probe_einmal_zeilen" if einmal
                    else "summen_probe_zeilen")
                zeilen_mit_summe = sum(
                    1 for z in daten["teile_csv"]["telekom"]
                    if (z.get("gesamtkosten_eur") or "").strip()
                    and (z.get("zahlweise") or "").startswith(
                        "Einmalzahlung" if einmal else "Raten"))
                if isinstance(probe, int) and probe == zeilen_mit_summe \
                        and probe > 0:
                    return True, ("Summen-Probe des Leser-Laufs gegen "
                                  "die Shop-Summen (totalPrices) für alle "
                                  f"{probe} "
                                  f"{'Einmalzahlungs' if einmal else 'Raten'}"
                                  "-Zeilen bestanden; Rohabruf antwortet "
                                  "mit Prüfseite")
            return False, (f"Produktseite roh nicht lesbar "
                           f"(HTTP {status}) und keine Summen-Probe "
                           "für diese Zeile")
        if schluessel == "o2":
            mess_url = url
            if (zeile.get("kundengruppe") or "").strip().lower() == "young" \
                    and "tarif=" not in mess_url.split("?", 1)[-1].replace(
                        "ohne-tarif=", ""):
                mess_url = mess_url.replace(
                    "zielgruppe=privatkunden", "zielgruppe=studenten")
                mess_url += f"&tarif={zeile.get('tarif_id') or ''}"
            if mess_url not in cache:
                hole_o2 = loch(http_cfg, quellen, "o2")
                cache[mess_url] = hole_o2(mess_url)
            status, text = cache[mess_url]
            if not 200 <= status < 300:
                return False, f"Geräteseite HTTP {status} ({mess_url})"
            gemessen = o2._gemessen(o2.lies_konfiguration(text))
            if not gemessen:
                return False, f"Seite nennt kein gemessenes Angebot ({mess_url})"
            feld_map = {"anschlusspreis": "anschluss",
                        "tarif_monatlich": "tarif_rate",
                        "geraet_monatsrate": "rate",
                        "geraet_zuzahlung": "anzahlung"}
            wert = gemessen.get(feld_map.get(feld, ""))
            if wert is not None and nah(float(wert), neu):
                return True, (f"Geräteseite berechnet heute {wert} € "
                              f"({mess_url}, {HEUTE})")
            return False, (f"Geräteseite berechnet {wert} € statt "
                           f"{neu} € ({mess_url})")
        if schluessel == "congstar":
            if url not in cache:
                hole_cg = loch(http_cfg, quellen, "congstar")
                cache[url] = hole_cg(url)
            status, text = cache[url]
            if not 200 <= status < 300:
                return False, f"Geräteseite HTTP {status} ({url})"
            saetze = congstar.lies_buendel(text, url)
            for satz in saetze:
                if not _satz_passt(zeile, satz):
                    continue
                if (zeile.get("zahlweise") or "").startswith("Einmalzahlung"):
                    wert = satz.get("einmalzahlung_mit_tarif") \
                        if feld == "geraet_zuzahlung" else satz.get(feld)
                else:
                    wert = satz.get(feld)
                if wert is not None and nah(float(wert), neu):
                    return True, (f"Geräteseite nennt heute {wert} € "
                                  f"({url}, {HEUTE})")
            return False, f"Geräteseite nennt den neuen Wert nicht ({url})"
        if schluessel == "tarifwelt":
            # Neuabruf derselben Konfiguration über die Tarifwelt-
            # Schnittstelle (Modell-Slug, Speicher, ogi/ofi/tfi/hwi
            # aus der Beleg-Adresse der Zeile) und Auswertung mit
            # demselben Leser wie im Lauf - eine echte Anzahlungs-
            # Änderung (Pixel 11 Pro XL 199 -> 99 €, Beweis-Lauf
            # 11.12.2026) wird so bestätigt statt blockiert.
            api_url = _tarifwelt_detail_url(zeile)
            if api_url not in cache:
                hole_mm = loch(http_cfg, quellen, "MediaMarkt")
                cache[api_url] = hole_mit_wiederholung(
                    hole_mm, api_url, user_agent=KENNUNG_TARIFWELT, einmalig=True)
            status, text = cache[api_url]
            if status in (403, 406, 429):
                return False, (f"Detailabruf blockiert (HTTP {status}) - "
                               "harter Abbruch, kein Umgehen")
            if not 200 <= status < 300:
                return False, f"Detailabruf HTTP {status} ({api_url})"
            satz = tarifwelt.lies_produktdetail(text, api_url)
            if not satz:
                return False, (f"Detailantwort nennt kein lesbares "
                               f"Produktdetail ({api_url})")
            # Dieselbe Konfiguration? Tarif-ID aus der Beleg-Adresse
            # und Speicher der gelieferten Variante müssen zur Zeile
            # passen, sonst bestätigt die Antwort eine andere Zeile.
            tfi = (parse_qs(urlparse(url).query).get("tfi") or [""])[0]
            if tfi and satz.get("tarif_id") != tfi:
                return False, (f"Detailantwort nennt einen anderen Tarif "
                               f"({satz.get('tarif_id')} statt {tfi})")
            variante_speicher = satz.get("variante_speicher")
            zeilen_speicher = zahl(zeile.get("speicher_gb"))
            if variante_speicher is not None \
                    and zeilen_speicher is not None \
                    and int(variante_speicher) != int(zeilen_speicher):
                return False, (f"Detailantwort nennt {variante_speicher} "
                               f"GB statt {int(zeilen_speicher)} GB")
            feld_map = {"tarif_monatlich": "grundgebuehr",
                        "geraet_zuzahlung": "geraet_zuzahlung",
                        "geraet_monatsrate": "geraet_monatsrate",
                        "anschlusspreis": "anschlusspreis"}
            wert = satz.get(feld_map.get(feld, ""))
            if wert is not None and nah(float(wert), neu):
                return True, (f"Tarifwelt-Detail nennt heute {wert} € "
                              f"({api_url}, {HEUTE})")
            return False, (f"Tarifwelt-Detail nennt {wert} € statt "
                           f"{neu} € ({api_url})")
        if schluessel == "vodafone":
            # Satz-Einzelbeleg wie in Regel 3: dieselbe Konfiguration
            # (Gerät, Speicher/Farbe, Tarif, Kundengruppe, Ratenzahl)
            # über Detail- und Tarifantwort frisch abrufen und den
            # neuen Wert gegen den Satz prüfen. Bis Lauf #18
            # (17.12.2026) fehlte dieser Zweig - ein echter Sprung
            # (Pixel 11, Geräterate 18,50 -> 23,50 € u. a.) blieb
            # darum ROT, obwohl der Shop den neuen Wert nennt.
            saetze, grund = _vodafone_saetze_neuabruf(
                http_cfg, quellen, live, zeile, cache)
            if saetze is None:
                return False, grund
            treffer = [s for s in saetze if _satz_passt(zeile, s)]
            if not treffer:
                return False, ("Neuabruf nennt diese Konfiguration "
                               f"nicht ({zeile.get('geraet')} / "
                               f"{zeile.get('tarif_name')}, "
                               f"{zeile.get('speicher_gb')} GB, "
                               f"{zeile.get('farbe')}, "
                               f"{zeile.get('laufzeit_monate')} Raten)")
            for satz in treffer:
                wert = satz.get(feld)
                if wert is not None and nah(float(wert), neu):
                    return True, (f"Tarifantwort nennt heute {wert} € "
                                  f"({zeile.get('geraet')} / "
                                  f"{zeile.get('tarif_name')}, "
                                  f"Neuabruf {HEUTE})")
            werte = sorted({str(s.get(feld)) for s in treffer})
            return False, (f"Tarifantwort nennt {', '.join(werte)} € "
                           f"statt {neu} €")
        return False, f"Keine Sprung-Bestätigung für {schluessel} im Tor"
    except SchutzAntwort as exc:
        return False, f"Abruf blockiert (Bot-Schutz): {exc}"
    except Exception as exc:  # noqa: BLE001 - Abruffehler ist ein Befund
        return False, f"Neuabruf gescheitert ({type(exc).__name__}: {exc})"


# --- Leser-Ausgänge je Kombination (Lauf #12, 15.12.2026) ---
#
# Drei Befunde, eine Ursache: Der Wegfall sass unterhalb der
# Modellebene (Variante, Tarifoption, Zahlweise), der Leser führte
# aber nur Modell-Ausgänge oder Freitext. Telekom: Shop-Vorgabe
# 512 -> 256 GB, kein Inventar. congstar: 512-GB-Variante weg,
# Modell bleibt - die Modell-Wegfall-Regel griff nicht. o2: eine
# angebotene Kombination still verworfen, kein Ausgang.
#
# Darum führen die Leser jetzt strukturierte Ausgänge je
# Kombination (`ausgaenge` in der Teile-JSON, Schema wie congstars
# `modelle_ohne_zeilen.ausgang`, nur feiner) plus ein
# Varianten-Inventar (`varianten_je_modell`) und ihre Geräteliste
# (`modelle_liste`). Regel 7 wertet das allgemein aus:
# `kein_angebot`/`nicht_in_liste` = belegter Wegfall, benannte
# Lücke. `blockiert`/`keine_zeilen`/`fehler` = kein Wegfall
# belegt, die Zeile bleibt mit altem Datum stehen. Ebenso, wenn
# der Neuabruf die Kombination wieder mit Preisen zeigt; ein blockierter Neuabruf vetoet den Lauf-Beleg nicht
# (wie beim congstar-Verkaufswegfall, Lauf #10).

_AUSGANG_WEGFALL = ("kein_angebot", "nicht_in_liste")
_AUSGANG_ROT = ("blockiert", "keine_zeilen", "fehler")


def _norm_vergleich(wert) -> str:
    return normalisiere(str(wert or "").replace("₂", "2"))


def _ausgang_passt(eintrag: dict, zeile: dict) -> int | None:
    """Spezifität, wenn der Ausgangseintrag zur Zeile gehört:
    Jedes geführte Feld muss stimmen, geführte Felder zählen.
    None, wenn er nicht gehört."""
    spezifitaet = 0
    if eintrag.get("geraet"):
        if _norm_vergleich(eintrag["geraet"]) != \
                _norm_vergleich(zeile.get("geraet")):
            return None
        spezifitaet += 1
    elif eintrag.get("url"):
        if str(eintrag["url"]) != str(zeile.get("quelle_url") or ""):
            return None
        spezifitaet += 1
    else:
        return None
    if eintrag.get("tarif_name"):
        if _norm_vergleich(eintrag["tarif_name"]) != \
                _norm_vergleich(zeile.get("tarif_name")):
            return None
        spezifitaet += 1
    if eintrag.get("kundengruppe"):
        gruppe = str(eintrag["kundengruppe"]).strip().lower()
        zeilen_gruppe = str(
            zeile.get("kundengruppe") or "Standard").strip().lower()
        if gruppe != zeilen_gruppe:
            return None
        spezifitaet += 1
    if eintrag.get("speicher_gb") not in (None, ""):
        try:
            if int(eintrag["speicher_gb"]) != int(
                    float(zeile.get("speicher_gb") or 0)):
                return None
        except (TypeError, ValueError):
            return None
        spezifitaet += 1
    if eintrag.get("farbe"):
        if _norm_vergleich(eintrag["farbe"]) != \
                _norm_vergleich(zeile.get("farbe")):
            return None
        spezifitaet += 1
    if eintrag.get("zahlweise"):
        if _norm_vergleich(eintrag["zahlweise"]) != \
                _norm_vergleich(zeile.get("zahlweise")):
            return None
        spezifitaet += 1
    if eintrag.get("laufzeit_monate") not in (None, ""):
        if str(eintrag["laufzeit_monate"]) != str(
                zeile.get("laufzeit_monate") or ""):
            return None
        spezifitaet += 1
    return spezifitaet


def _kombination_ausgang(zeile: dict, eintrag: dict,
                         alt_speicher: int,
                         alt_farbe: str) -> dict | None:
    """Wegfall auf Kombinationsebene (Variante x Tarif x
    Ratenlaufzeit) aus dem Inventar: Die Variante bleibt, aber
    diese Laufzeit nennt die Produktantwort nicht mehr (Lauf
    #23: congstar iPhone 15 refurbished nur 24 statt 24/36
    Monate) -> `kein_angebot`. Nennt das Inventar die
    Kombination noch, gibt es keinen Ausgang - das bleibt ROT.
    Ohne Kombinationsliste belegt das Inventar hier nichts."""
    kombinationen = [k for k in eintrag.get("kombinationen") or []
                     if isinstance(k, dict)]
    if not kombinationen:
        return None

    def passt(k: dict) -> bool:
        try:
            speicher = int(float(k.get("speicher_gb") or 0))
        except (TypeError, ValueError):
            return False
        farbe = _norm_vergleich(k.get("farbe"))
        return (speicher == alt_speicher
                and (not alt_farbe or not farbe or farbe == alt_farbe)
                and _norm_vergleich(k.get("tarif_name"))
                == _norm_vergleich(zeile.get("tarif_name")))

    passende = [k for k in kombinationen if passt(k)]
    laufzeit = str(zeile.get("laufzeit_monate") or "").strip()
    if not laufzeit:
        # Einmalzahlung: Sie hängt an Variante x Tarif, nicht an
        # einer Ratenlaufzeit. Steht die Kombination noch im
        # Inventar, belegt es ihren Wegfall nicht.
        if passende:
            return None
        return {"ausgang": "kein_angebot",
                "grund": f"Kombination {alt_speicher} GB "
                         f"{zeile.get('farbe')} / "
                         f"{zeile.get('tarif_name')} steht nicht "
                         f"mehr in der Produktantwort"}
    if any(str(k.get("laufzeit_monate") or "") == laufzeit
           for k in passende):
        return None
    angeboten = sorted({str(k.get("laufzeit_monate"))
                        for k in passende
                        if k.get("laufzeit_monate") not in (None, "")})
    return {"ausgang": "kein_angebot",
            "grund": f"Kombination {alt_speicher} GB "
                     f"{zeile.get('farbe')} / "
                     f"{zeile.get('tarif_name')} mit {laufzeit} "
                     f"Monaten steht nicht mehr in der "
                     f"Produktantwort (angeboten: "
                     f"{', '.join(angeboten) or 'keine'} Monate)"}


def _inventar_ausgang(zeile: dict, bericht: dict) -> dict | None:
    """Wegfall aus dem Varianten-Inventar des Lesers: Die alte
    Speicherstufe steht in der frisch gelesenen Produktantwort
    gar nicht mehr oder nur deaktiviert -> `kein_angebot`.
    Dasselbe für die Farbe und für das Paar (Speicher, Farbe):
    Eine Farbe kann an einer Speicherstufe wegfallen, während sie
    an einer anderen bleibt (Lauf #21: o2 iPhone 17 Pro Max
    Tiefblau nur noch bei 512 GB, congstar Galaxy S26 256 GB white
    ganz weg) - nur die Speicherstufe zu prüfen, liesse das ohne
    Ausgang. Bleibt die Variante, fällt aber eine Ratenlaufzeit
    weg (Lauf #23: congstar iPhone 15 nur 24 statt 24/36 Monate),
    belegt die Kombinationsliste des Inventars den Wegfall. Steht die Stufe noch angeboten da, ist aber nicht die
    Shop-Vorgabe und hat keine eigene Adresse, ist das eine
    benannte Leser-Lücke (`nicht_gelesen`), kein Wegfall. Steht
    sie als Vorgabe da und die Zeile fehlt trotzdem, gibt es
    keinen Ausgang - das bleibt ROT. Ein unvollständiges Inventar
    (Folgeseite nicht lesbar) belegt nichts."""
    try:
        alt_speicher = int(float(zeile.get("speicher_gb") or 0))
    except (TypeError, ValueError):
        return None
    if not alt_speicher:
        return None
    for eintrag in bericht.get("varianten_je_modell") or []:
        if not isinstance(eintrag, dict):
            continue
        if eintrag.get("geraet") and _norm_vergleich(
                eintrag["geraet"]) != _norm_vergleich(zeile.get("geraet")):
            continue
        if eintrag.get("url") and not eintrag.get("geraet") and \
                str(eintrag["url"]) != str(zeile.get("quelle_url") or ""):
            continue
        if eintrag.get("tarif_name") and _norm_vergleich(
                eintrag["tarif_name"]) != _norm_vergleich(
                zeile.get("tarif_name")):
            continue
        if eintrag.get("kundengruppe") and str(
                eintrag["kundengruppe"]).strip().lower() != str(
                zeile.get("kundengruppe") or "Standard").strip().lower():
            continue
        if eintrag.get("unvollstaendig"):
            continue
        alt_farbe = _norm_vergleich(zeile.get("farbe"))
        paare = {
            (int(v["speicher_gb"]), _norm_vergleich(v.get("farbe")))
            for v in eintrag.get("varianten") or []
            if isinstance(v, dict)
            and str(v.get("speicher_gb") or "").strip().isdigit()
            and _norm_vergleich(v.get("farbe"))}
        if paare and alt_farbe:
            if (alt_speicher, alt_farbe) not in paare:
                angeboten_text = ", ".join(
                    f"{s} GB {f}" for s, f in sorted(paare))
                return {"ausgang": "kein_angebot",
                        "grund": f"Variante {alt_speicher} GB "
                                 f"{zeile.get('farbe')} steht nicht "
                                 f"mehr in der Produktantwort "
                                 f"(angeboten: {angeboten_text})"}
            return _kombination_ausgang(
                zeile, eintrag, alt_speicher, alt_farbe)
        farben_an = {_norm_vergleich(f) for f in
                     eintrag.get("farben_angeboten") or []}
        farben_aus = {_norm_vergleich(f) for f in
                      eintrag.get("farben_nicht_vorraetig") or []}
        if alt_farbe and alt_farbe in farben_aus:
            return {"ausgang": "kein_angebot",
                    "grund": f"Farbe {zeile.get('farbe')} in der "
                             f"Produktantwort nicht vorrätig "
                             f"(angeboten: {sorted(farben_an)})"}
        if alt_farbe and farben_an and alt_farbe not in farben_an:
            return {"ausgang": "kein_angebot",
                    "grund": f"Farbe {zeile.get('farbe')} steht "
                             f"nicht mehr in der Produktantwort "
                             f"(angeboten: {sorted(farben_an)})"}
        angeboten = [int(s) for s in eintrag.get("speicher_angeboten")
                     or [] if str(s).strip().isdigit()]
        nicht_vorraetig = [
            int(s) for s in eintrag.get("speicher_nicht_vorraetig")
            or [] if str(s).strip().isdigit()]
        if not angeboten and not nicht_vorraetig:
            continue
        if alt_speicher in nicht_vorraetig:
            return {"ausgang": "kein_angebot",
                    "grund": f"Variante {alt_speicher} GB in der "
                             f"Produktantwort nicht vorrätig "
                             f"(angeboten: {angeboten} GB)"}
        if alt_speicher not in angeboten:
            return {"ausgang": "kein_angebot",
                    "grund": f"Variante {alt_speicher} GB steht "
                             f"nicht mehr in der Produktantwort "
                             f"(angeboten: {angeboten} GB)"}
        ausgewaehlt = eintrag.get("speicher_ausgewaehlt")
        if ausgewaehlt not in (None, "") and \
                int(ausgewaehlt) != alt_speicher:
            return {"ausgang": "nicht_gelesen",
                    "grund": f"Variante {alt_speicher} GB angeboten, "
                             f"aber Shop-Vorgabe ist "
                             f"{ausgewaehlt} GB und die Variante hat "
                             f"keine eigene Seitenadresse"}
        return _kombination_ausgang(
            zeile, eintrag, alt_speicher, alt_farbe)
    return None


def _listen_ausgang(zeile: dict, bericht: dict) -> dict | None:
    """Gerät nicht in der Geräteliste, die der Leser dieses Laufs
    selbst gesehen hat. Nur bei vollständiger Liste (Länge =
    Soll des Laufs): Eine Teilliste belegt keinen Wegfall."""
    liste = bericht.get("modelle_liste") or []
    soll = bericht.get("modelle_soll")
    if not liste or not isinstance(soll, int) or len(liste) != soll:
        return None
    namen = set()
    for eintrag in liste:
        if isinstance(eintrag, dict):
            namen.add(_norm_vergleich(
                eintrag.get("name") or eintrag.get("modell") or ""))
        else:
            namen.add(_norm_vergleich(eintrag))
    if _norm_vergleich(zeile.get("geraet")) in namen:
        return None
    return {"ausgang": "nicht_in_liste",
            "grund": f"Gerät steht nicht in der Geräteliste des "
                     f"Laufs ({len(liste)} von {soll} Modellen)"}


def _leser_ausgang_fuer_zeile(zeile: dict, daten: dict) -> dict | None:
    """Der strukturierte Ausgang des Laufs zu einer verschwundenen
    Zeile, allgemein für jeden Anbieter: explizite `ausgaenge`,
    congstars `modelle_ohne_zeilen`, Varianten-Inventar und
    Geräteliste. Der spezifischste Eintrag gewinnt; widersprechen
    sich gleich spezifische Einträge, ist das ein Fehler (ROT),
    keine Lücke."""
    schluessel = anbieter_schluessel(zeile.get("anbieter") or "")
    bericht = ((daten or {}).get("teile_json") or {}).get(
        schluessel) or {}
    kandidaten: list[tuple[int, dict]] = []
    for eintrag in bericht.get("ausgaenge") or []:
        if not isinstance(eintrag, dict) or not eintrag.get("ausgang"):
            continue
        spezifitaet = _ausgang_passt(eintrag, zeile)
        if spezifitaet is not None:
            kandidaten.append((spezifitaet, eintrag))
    if schluessel == "congstar":
        ausgang = _congstar_leser_ausgang(
            zeile.get("quelle_url") or "", daten)
        if ausgang:
            kandidaten.append((1, {"ausgang": ausgang,
                                   "grund": "Modell ohne Zeilen"}))
    inventar = _inventar_ausgang(zeile, bericht)
    if inventar:
        kandidaten.append((3, inventar))
    liste = _listen_ausgang(zeile, bericht)
    if liste:
        kandidaten.append((1, liste))
    if not kandidaten:
        return None
    hoechste = max(s for s, _ in kandidaten)
    beste = [e for s, e in kandidaten if s == hoechste]
    ausgaenge = {str(e.get("ausgang")) for e in beste}
    if len(ausgaenge) > 1:
        return {"ausgang": "fehler",
                "grund": "widersprüchliche Leser-Ausgänge: "
                         + ", ".join(sorted(ausgaenge))}
    return beste[0]


def _congstar_variante_noch_da(zeile: dict, http_cfg: dict,
                               quellen: dict, live: dict) -> bool | None:
    """Neuabruf-Gegenprobe zum Wegfall: True, wenn die
    Produktseite die Kombination (Variante, Tarif und
    Ratenlaufzeit; bei Einmalzahlung die belegte Einmalzahlung
    zu Variante und Tarif) noch mit Bündeln liefert; False,
    wenn sie Bündel liefert, aber diese Kombination nicht mehr
    (oder gar kein Angebot); None, wenn nicht prüfbar
    (Blockade/unlesbar) - dann vetoet der Neuabruf den
    Lauf-Beleg nicht. Nur die Variante zu prüfen, würde einen
    Laufzeit-Wegfall (Lauf #23: nur noch 24 statt 24/36 Monate)
    fälschlich als Widerspruch melden."""
    url = zeile.get("quelle_url") or ""
    cache = live.setdefault("congstar", {}).setdefault(
        "varianten_geprueft", {})
    schluessel = (url, zeile.get("speicher_gb") or "",
                  _norm_vergleich(zeile.get("farbe")),
                  _norm_vergleich(zeile.get("tarif_name")),
                  str(zeile.get("laufzeit_monate") or ""),
                  _norm_vergleich(zeile.get("zahlweise")))
    if schluessel in cache:
        return cache[schluessel]
    ergebnis = None
    try:
        status, text = loch(http_cfg, quellen, "congstar")(url)
        if status == 404:
            ergebnis = False
        elif 200 <= status < 300:
            try:
                saetze = congstar.lies_buendel(text or "", url)
            except congstar.KeineBuendelantwort:
                ergebnis = False
            else:
                if saetze:
                    try:
                        alt = int(float(zeile.get("speicher_gb") or 0))
                    except (TypeError, ValueError):
                        alt = 0
                    alt_farbe = _norm_vergleich(zeile.get("farbe"))
                    laufzeit = str(
                        zeile.get("laufzeit_monate") or "").strip()

                    def kombination_da(s: dict) -> bool:
                        if int(s.get("speicher_gb") or 0) != alt:
                            return False
                        if alt_farbe and _norm_vergleich(
                                s.get("farbe")) not in ("", alt_farbe):
                            return False
                        if _norm_vergleich(s.get("tarif_name")) != \
                                _norm_vergleich(zeile.get("tarif_name")):
                            return False
                        if laufzeit:
                            return str(s.get("laufzeit_monate")
                                       or "") == laufzeit
                        return s.get(
                            "einmalzahlung_mit_tarif") is not None

                    ergebnis = any(kombination_da(s) for s in saetze)
    except Exception:  # noqa: BLE001 - Blockade ist kein Beleg
        ergebnis = None
    cache[schluessel] = ergebnis
    return ergebnis


def _o2_tarif_noch_da(zeile: dict, http_cfg: dict, quellen: dict,
                      live: dict) -> bool | None:
    """Neuabruf-Gegenprobe zu Tarif und Variante: True, wenn die
    Produktseite den Tarif noch aktiviert anbietet und die
    Variante (Speicher, Farbe) in ihren Optionslisten steht;
    False, wenn die Tarifoption deaktiviert ist, in der
    Optionsliste fehlt oder die Variante dort nicht mehr steht
    (Farbe nur noch an einer anderen Speicherstufe, Lauf #21);
    None, wenn nicht prüfbar."""
    url = zeile.get("quelle_url") or ""
    cache = live.setdefault("o2", {}).setdefault(
        "tarif_geprueft", {})
    schluessel = (url, zeile.get("tarif_name") or "",
                  zeile.get("speicher_gb") or "",
                  _norm_vergleich(zeile.get("farbe")))
    if schluessel in cache:
        return cache[schluessel]
    ergebnis = None
    try:
        status, text = loch(http_cfg, quellen, "o2")(url)
        if status == 404:
            ergebnis = False
        elif 200 <= status < 300:
            pv = o2.lies_konfiguration(text or "")
            optionen = [o for o in (pv.get("tariff") or {}).get(
                "tariffOptions") or [] if isinstance(o, dict)]
            if optionen:
                ziel = _norm_vergleich(re.sub(
                    r"\(\d+\s*Mon\.\)\s*$", "",
                    zeile.get("tarif_name") or ""))
                ergebnis = False
                for option in optionen:
                    name = _norm_vergleich(
                        o2._ohne_markup(option.get("displayValue") or ""))
                    if name == ziel:
                        ergebnis = option.get("disabled") is not True
                        break
                if ergebnis:
                    hw = pv.get("hardware") or {}
                    farben = {_norm_vergleich(o.get("displayValue"))
                              for o in hw.get("colorOptions") or []
                              if isinstance(o, dict)
                              and o.get("disabled") is not True}
                    stufen = set()
                    for o in hw.get("storageOptions") or []:
                        if not isinstance(o, dict) \
                                or o.get("disabled") is True:
                            continue
                        treffer = re.search(
                            r"(\d+)\s*GB",
                            str(o.get("displayValue") or ""))
                        if treffer:
                            stufen.add(int(treffer.group(1)))
                    alt_farbe = _norm_vergleich(zeile.get("farbe"))
                    try:
                        alt_speicher = int(float(
                            zeile.get("speicher_gb") or 0))
                    except (TypeError, ValueError):
                        alt_speicher = 0
                    if farben and alt_farbe and alt_farbe not in farben:
                        ergebnis = False
                    elif stufen and alt_speicher \
                            and alt_speicher not in stufen:
                        ergebnis = False
    except Exception:  # noqa: BLE001 - Blockade ist kein Beleg
        ergebnis = None
    cache[schluessel] = ergebnis
    return ergebnis


def regel7_gestern(daten: dict, live: dict, http_cfg: dict,
                   quellen: dict, ohne_abruf: bool) -> None:
    """Vergleich mit der letzten veröffentlichten Tabelle.

    Verschwundene Zeilen und Preissprünge über 25 % sind nur dann
    benannte Lücken, wenn der Shop das heute im Neuabruf belegt
    (Tarif/Variante weg, neuer Preis steht so im Shop) oder die
    Zeile mit Grund in der Lückenliste des Lesers steht
    (Umbenennung/Schlüsselkorrektur wird 1:1 gepaart). Alles andere
    bleibt mit altem Datum stehen (`weiterfuehren`). Leser-Lückentexte sind nie ein Sortiment-Beleg, und
    „Modell noch im Soll" allein ist kein Fehler mehr (ein Tarif
    kann weg sein, während das Modell bleibt - FamilyCard)."""
    WEITERGEFUEHRT.clear()
    EINGEBROCHEN.clear()
    gestern = _tabelle_gestern()
    if gestern is None:
        rot(7, "alle", "Keine Tabelle von gestern lesbar (keine "
            "eingecheckte tabelle-alle.csv, die sich von der "
            "Arbeitskopie unterscheidet) - Vergleich nicht möglich.")
        return
    heute_zeilen = daten["tabelle"]
    heute = {zeilen_schluessel(z): z for z in heute_zeilen}
    alt = {zeilen_schluessel(z): z for z in gestern}
    verschwunden = [alt[k] for k in alt if k not in heute]
    neu_zeilen = [heute[k] for k in heute if k not in alt]
    # 1) Umbenennung/Schlüsselkorrektur paaren: gleiche Preise und
    #    gleiche Kombination, nur Name/Speicher/Farbe/Tarif anders -
    #    nur bei eindeutigem Gegenstück auf beiden Seiten.
    def paar_schluessel(z: dict) -> tuple:
        return (z.get("anbieter") or "", z.get("zahlweise") or "",
                z.get("laufzeit_monate") or "",
                (z.get("kundengruppe") or "").strip().lower(),
                z.get("tarif_monatlich") or "",
                z.get("geraet_zuzahlung") or "",
                z.get("geraet_monatsrate") or "",
                z.get("anschlusspreis") or "",
                z.get("gesamtkosten_eur") or "")
    from collections import Counter, defaultdict
    neu_zaehler = Counter(paar_schluessel(z) for z in neu_zeilen)
    weg_zaehler = Counter(paar_schluessel(z) for z in verschwunden)
    neu_nach_schluessel: dict[tuple, dict] = {}
    for z in neu_zeilen:
        neu_nach_schluessel.setdefault(paar_schluessel(z), z)
    gepaart_weg: list[dict] = []
    gepaart_neu: set[int] = set()
    for z in verschwunden:
        schluessel = paar_schluessel(z)
        if weg_zaehler[schluessel] == 1 and neu_zaehler[schluessel] == 1:
            gegen = neu_nach_schluessel[schluessel]
            if (gegen.get("geraet"), gegen.get("speicher_gb"),
                    gegen.get("farbe"), gegen.get("tarif_name")) != (
                    z.get("geraet"), z.get("speicher_gb"),
                    z.get("farbe"), z.get("tarif_name")):
                gepaart_weg.append(z)
                gepaart_neu.add(id(gegen))
    if gepaart_weg:
        beispiele = [
            f"{z.get('anbieter')} {z.get('geraet')} "
            f"{z.get('speicher_gb')} GB {z.get('farbe')} / "
            f"{z.get('tarif_name')}" for z in gepaart_weg[:3]]
        luecke(7, "alle", f"{len(gepaart_weg)} Zeilen verschwunden und "
               "mit gleichen Preisen neu benannt (Umbenennung/"
               f"Schlüsselkorrektur, 1:1 gepaart): {beispiele}")
    rest = [z for z in verschwunden if z not in gepaart_weg]
    # 1b) Farbwechsel paaren: Der Leser liest je Tarifseite die
    #     vorgewaehlte Farbe; wechselt der Shop die Vorgabe, steht
    #     dieselbe Kombination in anderer Farbe neu da (Telekom
    #     Galaxy A57, 09.12.2026: awesome-gray <-> awesome-navy).
    #     Nur eindeutig und ohne Preissprung ueber 25 %.
    def farb_schluessel(z: dict) -> tuple:
        return (z.get("anbieter") or "", z.get("geraet") or "",
                z.get("speicher_gb") or "", z.get("tarif_name") or "",
                z.get("zahlweise") or "", z.get("laufzeit_monate") or "",
                (z.get("kundengruppe") or "").strip().lower())
    neu_rest = [z for z in neu_zeilen if id(z) not in gepaart_neu]
    neu_farb_zaehler = Counter(farb_schluessel(z) for z in neu_rest)
    weg_farb_zaehler = Counter(farb_schluessel(z) for z in rest)
    neu_nach_farb: dict[tuple, dict] = {}
    for z in neu_rest:
        neu_nach_farb.setdefault(farb_schluessel(z), z)
    farb_gepaart: list[dict] = []
    for z in rest:
        schluessel = farb_schluessel(z)
        if weg_farb_zaehler[schluessel] != 1 \
                or neu_farb_zaehler[schluessel] != 1:
            continue
        gegen = neu_nach_farb[schluessel]
        if (gegen.get("farbe") or "") == (z.get("farbe") or ""):
            continue
        sprung = False
        for feld in ("tarif_monatlich", "geraet_monatsrate",
                     "geraet_zuzahlung", "anschlusspreis"):
            alt_wert, neu_wert = zahl(z.get(feld)), zahl(gegen.get(feld))
            if alt_wert and neu_wert is not None and \
                    abs(neu_wert - alt_wert) / abs(alt_wert) > PREIS_SPRUNG:
                sprung = True
        if not sprung:
            farb_gepaart.append(z)
    if farb_gepaart:
        beispiele = [
            f"{z.get('anbieter')} {z.get('geraet')} {z.get('farbe')} / "
            f"{z.get('tarif_name')}" for z in farb_gepaart[:3]]
        luecke(7, "alle", f"{len(farb_gepaart)} Zeilen verschwunden, "
               "dieselbe Kombination steht in anderer Farbe neu da "
               f"(Farbwechsel der Shop-Vorgabe, 1:1 gepaart): {beispiele}")
        rest = [z for z in rest if z not in farb_gepaart]
    # 1c) Varianten-Identität paaren: Gestern stand die Zeile ohne
    #     Speicher/Farbe in der Tabelle (Leser konnte die Variante
    #     aus dem Angebotsnamen nicht lesen), heute steht dieselbe
    #     Kombination mit Speicher und Farbe da - gleiche Preise,
    #     gleicher Tarif, gleiche Laufzeit. Das ist eine Korrektur
    #     der Zeilen-Identität, kein verschwundenes Angebot
    #     (o2 Galaxy S25 (gebraucht), Beweis-Lauf 11.12.2026: 18
    #     Zeilen ohne Variante, heute 128 GB grau-erneuert; die
    #     Preis-Paarung 1) scheiterte an Tarifen mit gleichen
    #     Preisen, die Farb-Paarung 1b) am fehlenden Speicher).
    #     Nur eindeutig: genau eine leere Zeile je Kombination und
    #     genau ein gefülltes Gegenstück mit gleichen Preisen.
    #     Stand gestern zusätzlich schon die gefüllte Zeile da
    #     (Doppelzeile), ist das Verschwinden der leeren Zeile
    #     dieselbe Korrektur.
    def _variante_leer(z: dict) -> bool:
        return not (z.get("speicher_gb") or "").strip() \
            or not (z.get("farbe") or "").strip()

    def _kombi_schluessel(z: dict) -> tuple:
        return (z.get("anbieter") or "", z.get("geraet") or "",
                z.get("tarif_name") or "", z.get("zahlweise") or "",
                z.get("laufzeit_monate") or "",
                (z.get("kundengruppe") or "").strip().lower())

    def _preise_exakt_gleich(a: dict, b: dict) -> bool:
        for feld in ("tarif_monatlich", "geraet_zuzahlung",
                     "geraet_monatsrate", "anschlusspreis",
                     "gesamtkosten_eur"):
            wert_a, wert_b = zahl(a.get(feld)), zahl(b.get(feld))
            if wert_a is None or wert_b is None:
                if wert_a is not wert_b:
                    return False
                continue
            if not nah(wert_a, wert_b):
                return False
        return zahl(a.get("tarif_monatlich")) is not None \
            and zahl(a.get("geraet_zuzahlung")) is not None

    heute_gefuellt: dict[tuple, list[dict]] = defaultdict(list)
    for z in heute_zeilen:
        if not _variante_leer(z):
            heute_gefuellt[_kombi_schluessel(z)].append(z)
    leer_zaehler = Counter(
        _kombi_schluessel(z) for z in rest if _variante_leer(z))
    identitaet_gepaart: list[tuple[dict, dict]] = []
    for z in rest:
        if not _variante_leer(z):
            continue
        schluessel = _kombi_schluessel(z)
        if leer_zaehler[schluessel] != 1:
            continue
        kandidaten = [g for g in heute_gefuellt.get(schluessel) or []
                      if _preise_exakt_gleich(z, g)]
        if len(kandidaten) == 1:
            identitaet_gepaart.append((z, kandidaten[0]))
    if identitaet_gepaart:
        beispiele = [
            f"{z.get('anbieter')} {z.get('geraet')} / "
            f"{z.get('tarif_name')} ({z.get('laufzeit_monate')} Mon.) "
            f"heute {g.get('speicher_gb')} GB {g.get('farbe')}"
            for z, g in identitaet_gepaart[:3]]
        luecke(7, "alle", f"{len(identitaet_gepaart)} Zeilen "
               "verschwunden, dieselbe Kombination steht heute mit "
               "Speicher und Farbe da, gleiche Preise "
               f"(Varianten-Identität korrigiert, 1:1 gepaart): "
               f"{beispiele}")
        gepaart_ids = {id(z) for z, _ in identitaet_gepaart}
        gepaart_neu.update(id(g) for _, g in identitaet_gepaart)
        rest = [z for z in rest if id(z) not in gepaart_ids]
    # 2) Massenwegfall: So viele Angebote streicht kein Shop an einem Tag,
    #    auch wenn der Leser jeden einzelnen Wegfall für belegt hält.
    gestern_je = Counter(
        anbieter_schluessel(z.get("anbieter") or "") for z in gestern)
    fehlend_je: dict[str, list[dict]] = defaultdict(list)
    for z in rest:
        fehlend_je[anbieter_schluessel(z.get("anbieter") or "")].append(z)
    for anbieter, fehlend in sorted(fehlend_je.items()):
        anteil = len(fehlend) / gestern_je[anbieter]
        if len(fehlend) >= MASSENWEGFALL_AB_ZEILEN and anteil > MASSENWEGFALL:
            EINGEBROCHEN.append(anbieter)
            weiterfuehren(fehlend, f"{anbieter} verliert {anteil:.0%} seiner "
                          "Zeilen an einem Tag (Massenwegfall).")
            ids = {id(z) for z in fehlend}
            rest = [z for z in rest if id(z) not in ids]
    # 3) Rest gruppieren und je Gruppe einordnen.
    heute_tarife: dict[tuple, int] = Counter(
        (anbieter_schluessel(z.get("anbieter") or ""),
         z.get("tarif_name") or "") for z in heute_zeilen)
    gruppen: dict[tuple, list[dict]] = defaultdict(list)
    for z in rest:
        gruppen[(z.get("anbieter") or "", z.get("geraet") or "",
                 z.get("tarif_name") or "")].append(z)
    tarif_weg_geprueft: dict[tuple, bool | None] = {}
    varianten_geprueft: dict[str, set | None] = {}
    for (anbieter, geraet, tarif), zeilen in sorted(gruppen.items()):
        schluessel = anbieter_schluessel(anbieter)
        anzahl = len(zeilen)
        # a) Modell nicht mehr im Soll: aus dem Sortiment.
        if not _modell_noch_im_soll(zeilen[0], live):
            luecke(7, "alle", f"{anzahl} Zeilen verschwunden, Modell "
                   f"aus dem Sortiment: {anbieter} {geraet} / {tarif} "
                   "(steht nicht mehr in der Shop-Liste).")
            continue
        # a2) congstar: Modell steht noch in der Sitemap (Soll), ist
        #     aber belegt aus dem Verkauf (nicht in der Übersicht,
        #     Produktseite ohne Angebot - congstar lässt weggefallene
        #     Geräte in der Sitemap stehen, iPhone 17e 14.12.2026).
        #     Beleg ist der frisch gemessene Leser-Ausgang dieses
        #     Laufs („kein_angebot"), der Neuabruf bestaetigt nur -
        #     ein blockierter Neuabruf vetoet ihn nicht (Lauf #10).
        if schluessel == "congstar" and not ohne_abruf:
            wegfall = _congstar_verkaufswegfall(
                zeilen[0].get("quelle_url") or "",
                http_cfg, quellen, live, daten)
            if wegfall:
                luecke(7, "alle", f"{anzahl} Zeilen verschwunden: "
                       f"{anbieter} {geraet} / {tarif} - Gerät aus "
                       f"dem Verkauf genommen, belegt ({wegfall}); "
                       "die Sitemap nennt es noch.")
                continue
        # a3) Strukturierter Leser-Ausgang je Kombination,
        #     allgemein für jeden Anbieter (Lauf #12): Hat der
        #     Lauf selbst frisch gemessen, dass diese Kombination
        #     nicht mehr angeboten wird (kein_angebot /
        #     nicht_in_liste, auch aus Varianten-Inventar und
        #     Geräteliste), ist das eine benannte Lücke - außer
        #     der Neuabruf zeigt die Kombination wieder mit
        #     Preisen (Widerspruch, weiterführen). War der Abruf blockiert
        #     oder die angebotene Kombination wurde verworfen
        #     (blockiert/keine_zeilen/fehler), belegt das keinen
        #     Wegfall: weiterführen, mit genauem Grund.
        ausgaenge = [_leser_ausgang_fuer_zeile(z, daten)
                     for z in zeilen]
        if ausgaenge and all(ausgaenge):
            werte = [str(a.get("ausgang")) for a in ausgaenge]
            gruende = sorted({str(a.get("grund") or "")
                              for a in ausgaenge if a.get("grund")})
            if all(w in _AUSGANG_WEGFALL for w in werte):
                widerspruch = False
                if not ohne_abruf and schluessel == "congstar":
                    widerspruch = _congstar_variante_noch_da(
                        zeilen[0], http_cfg, quellen, live) is True
                elif not ohne_abruf and schluessel == "o2":
                    widerspruch = _o2_tarif_noch_da(
                        zeilen[0], http_cfg, quellen, live) is True
                if widerspruch:
                    weiterfuehren(zeilen,
                        f"der Neuabruf zeigt die Kombination "
                        f"noch mit Preisen: {anbieter} {geraet} / "
                        f"{tarif} - Leser-Ausgang widerspricht dem "
                        f"Shop ({gruende[0] if gruende else ''}).")
                else:
                    luecke(7, "alle", f"{anzahl} Zeilen verschwunden, "
                           f"belegter Wegfall: {anbieter} {geraet} "
                           f"/ {tarif} - Leser des Laufs hat frisch "
                           f"gemessen: "
                           f"{gruende[0] if gruende else werte[0]}.")
                continue
            if all(w == "nicht_gelesen" for w in werte):
                luecke(7, "alle", f"{anzahl} Zeilen verschwunden, "
                       f"benannte Leser-Lücke: {anbieter} {geraet} "
                       f"/ {tarif} - "
                       f"{gruende[0] if gruende else ''}.")
                continue
            if any(w in _AUSGANG_ROT for w in werte):
                weiterfuehren(zeilen,
                    f"kein Wegfall belegt: {anbieter} {geraet} / "
                    f"{tarif} - Leser-Ausgang "
                    f"{', '.join(sorted(set(werte)))}"
                    f" ({gruende[0] if gruende else ''}).")
                continue
        # b) Tarif komplett weg (0 Zeilen heute): Live-Beleg nötig.
        if heute_tarife.get((schluessel, tarif), 0) == 0:
            paar = (schluessel, tarif)
            if paar not in tarif_weg_geprueft:
                if schluessel == "vodafone" and not ohne_abruf:
                    try:
                        namen = _vodafone_tarifnamen(
                            http_cfg, quellen, live, geraet)
                    except Exception:  # noqa: BLE001
                        namen = None
                    tarif_weg_geprueft[paar] = (
                        None if namen is None else tarif not in namen)
                else:
                    tarif_weg_geprueft[paar] = None
            belegt = tarif_weg_geprueft[paar]
            if belegt:
                luecke(7, "alle", f"{anzahl} Zeilen verschwunden: "
                       f"{anbieter} {geraet} / {tarif} - Tarif mit "
                       "Gerät wird nicht mehr angeboten, im Neuabruf "
                       f"bestätigt (Tarifantwort nennt den Tarif "
                       f"nicht mehr, {HEUTE}).")
                continue
            if belegt is False:
                weiterfuehren(zeilen,
                    f"der Tarif steht noch im Shop: {anbieter} "
                    f"{geraet} / {tarif} - ohne Grund.")
                continue
            # Kein Live-Beleg möglich: Lückenliste prüfen, sonst weiterführen.
        # c) Mit Grund in der Lückenliste des Lesers benannt.
        gruende = {_in_lueckenliste(z, daten) for z in zeilen}
        gruende.discard(None)
        if gruende and all(_in_lueckenliste(z, daten) for z in zeilen):
            luecke(7, "alle", f"{anzahl} Zeilen verschwunden, in der "
                   f"Lückenliste benannt: {anbieter} {geraet} / "
                   f"{tarif} ({sorted(gruende)[0]}).")
            continue
        # c2) Vodafone: Variante (Speicher/Farbe) heute nicht mehr
        #     in der Detailantwort - im Neuabruf belegt.
        if schluessel == "vodafone" and not ohne_abruf:
            if geraet not in varianten_geprueft:
                try:
                    varianten_geprueft[geraet] = _vodafone_varianten(
                        http_cfg, quellen, live, geraet)
                except Exception:  # noqa: BLE001
                    varianten_geprueft[geraet] = None
            varianten = varianten_geprueft[geraet]
            if varianten and all(
                    ((z.get("speicher_gb") or ""),
                     normalisiere(z.get("farbe") or ""))
                    not in varianten for z in zeilen):
                luecke(7, "alle", f"{anzahl} Zeilen verschwunden: "
                       f"{anbieter} {geraet} / {tarif} - die Variante "
                       f"({zeilen[0].get('speicher_gb')} GB, "
                       f"{zeilen[0].get('farbe')}) steht nicht mehr in "
                       f"der Detailantwort, im Neuabruf bestätigt "
                       f"({HEUTE}).")
                continue
        # d) Sonst: ohne Grund verschwunden.
        weiterfuehren(zeilen, "Modell und Tarif stehen noch im Soll, "
                      f"Wegfall ohne Grund: {anbieter} {geraet} / {tarif}.")
    if not verschwunden:
        ok(7, "alle", f"Keine Zeile verschwunden (gestern {len(gestern)} "
           f"Zeilen, heute {len(heute_zeilen)}).")
    # 4) Preissprünge über 25 % (auch 0 -> über 0), je Gruppe ein
    #    Vertreter im Neuabruf bestätigt.
    sprung_gruppen: dict[tuple, list[dict]] = defaultdict(list)
    summe_bekommen = 0
    for schluessel in heute:
        if schluessel not in alt:
            continue
        neu_zeile, alt_zeile = heute[schluessel], alt[schluessel]
        if not (alt_zeile.get("gesamtkosten_eur") or "").strip() \
                and (neu_zeile.get("gesamtkosten_eur") or "").strip():
            summe_bekommen += 1
        for feld in ("tarif_monatlich", "geraet_monatsrate",
                     "geraet_zuzahlung", "anschlusspreis"):
            alt_wert = zahl(alt_zeile.get(feld))
            neu_wert = zahl(neu_zeile.get(feld))
            if alt_wert is None or neu_wert is None:
                continue
            sprung = (alt_wert == 0 and neu_wert > 0) or (
                alt_wert != 0
                and abs(neu_wert - alt_wert) / abs(alt_wert) > PREIS_SPRUNG)
            if sprung:
                sprung_gruppen[(
                    neu_zeile.get("anbieter") or "",
                    neu_zeile.get("geraet") or "", feld,
                    alt_wert, neu_wert)].append((alt_zeile, neu_zeile))
    cache: dict = {}
    for (anbieter, geraet, feld, alt_wert, neu_wert), paare in \
            sorted(sprung_gruppen.items(), key=lambda g: g[0]):
        alte_zeilen = [alt_zeile for alt_zeile, _ in paare]
        zeilen = [neu_zeile for _, neu_zeile in paare]
        if ohne_abruf:
            weiterfuehren(alte_zeilen, f"Preisänderung über 25 % ohne "
                f"Neuabruf nicht prüfbar: {anbieter} {geraet} {feld} "
                f"{alt_wert} -> {neu_wert} ({len(zeilen)} Zeilen).")
            continue
        bestaetigt, beleg = _sprung_bestaetigt(
            zeilen[0], feld, daten, http_cfg, quellen, live, cache)
        if bestaetigt:
            luecke(7, "alle", f"Shop-Preisänderung über 25 %, im "
                   f"Neuabruf bestätigt: {anbieter} {geraet} {feld} "
                   f"{alt_wert} -> {neu_wert} ({len(zeilen)} Zeilen; "
                   f"{beleg}).")
        else:
            weiterfuehren(alte_zeilen, f"Preisänderung über 25 % nicht bestätigt: "
                f"{anbieter} {geraet} {feld} {alt_wert} -> {neu_wert} "
                f"({len(zeilen)} Zeilen; {beleg}).")
    if not sprung_gruppen:
        ok(7, "alle", "Keine Preisänderung über 25 % bei gleichen Zeilen.")
    if summe_bekommen:
        befund(7, "alle", "OK", f"{summe_bekommen} Zeilen haben eine Summe "
               "bekommen - keine Preisänderung, nur die Rechnung.")
    neu_anzahl = len(neu_zeilen) - len(gepaart_neu)
    if neu_anzahl > 0:
        befund(7, "alle", "OK", f"{neu_anzahl} neue Zeilen gegenüber "
               "gestern (neue Modelle oder neu gelesene Kombinationen, "
               "Umbenennungen nicht mitgezählt).")


# ----------------------------------------------------------------------
# Bericht + Hauptprogramm
# ----------------------------------------------------------------------

def schreibe_bericht(urteil: str, daten: dict, je_anbieter: dict) -> None:
    rot_befunde = [b for b in BEFUNDE if b["art"] == "ROT"]
    luecken = [b for b in BEFUNDE if b["art"] == "LUECKE"]
    ok_befunde = [b for b in BEFUNDE if b["art"] == "OK"]
    basis = {}
    for b in BEFUNDE:
        if b["text"].startswith("Zählbasis:"):
            basis[b["anbieter"]] = b["text"][len("Zählbasis:"):].strip()
    zeilen = [
        "# Vollständigkeits-Tor - Bericht",
        "",
        f"Stand: {HEUTE}",
        f"Urteil: **{urteil}**",
        "",
        "Tabelle: "
        f"{len(daten['tabelle'])} Zeilen, "
        f"{sum(1 for z in daten['tabelle'] if (z.get('gesamtkosten_eur') or '').strip())} "
        "mit Gesamtkosten.",
        "",
        "## Zählbasis je Anbieter",
        "",
    ]
    for anbieter in ("Vodafone", "o2", "Telekom", "congstar", "Tarifwelt"):
        zeilen.append(f"- {anbieter}: {basis.get(anbieter, 'nicht geprüft')}")
    zeilen += ["", "## Benannte Lücken (Shop-belegter Grund)", ""]
    if luecken:
        for b in luecken:
            zeilen.append(f"- [{b['anbieter']}, Regel {b['regel']}] {b['text']}")
    else:
        zeilen.append("- keine")
    zeilen += ["", "## ROT - diese Anbieter behalten ihren letzten Stand", ""]
    if rot_befunde:
        for b in rot_befunde:
            zeilen.append(f"- [{b['anbieter']}, Regel {b['regel']}] {b['text']}")
    else:
        zeilen.append("- keine")
    zeilen += ["", "## Young-Testfall", ""]
    young = [b for b in BEFUNDE if "Young" in b["text"]]
    for b in young:
        zeilen.append(f"- [{b['anbieter']}, {b['art']}] {b['text']}")
    zeilen += ["", "## Geprüft und in Ordnung", ""]
    for b in ok_befunde:
        if b["text"].startswith("Zählbasis:"):
            continue
        zeilen.append(f"- [{b['anbieter']}, Regel {b['regel']}] {b['text']}")
    zeilen.append("")
    BERICHT.write_text("\n".join(zeilen), encoding="utf-8")

    ergebnis = {
        "datum": HEUTE,
        "urteil": urteil,
        "tabelle": {
            "zeilen_gesamt": len(daten["tabelle"]),
            "zeilen_mit_gesamtkosten": sum(
                1 for z in daten["tabelle"]
                if (z.get("gesamtkosten_eur") or "").strip()),
        },
        "zaehlbasis": basis,
        # Diese Anbieter behalten den zuletzt veröffentlichten Stand.
        # „alle" heisst: Der Befund lässt sich keinem Anbieter zuordnen.
        "gescheiterte_anbieter": sorted(
            {anbieter_schluessel(b["anbieter"]) for b in rot_befunde}),
        "weitergefuehrt": WEITERGEFUEHRT,
        "eingebrochen": EINGEBROCHEN,
        "befunde": BEFUNDE,
    }
    ERGEBNIS.write_text(json.dumps(ergebnis, ensure_ascii=False, indent=1)
                        + "\n", encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ohne-abruf", action="store_true",
                        help="nur Tabellen-Prüfungen, kein Abruf bei den Shops")
    args = parser.parse_args()
    daten = lade_tabelle()
    quellen = lade_quellen()
    http_cfg = lade_http_cfg()
    # Erst die schnellen Tabellen-Prüfungen, dann die Abrufe.
    regel4_tabelle(daten)
    regel5_belege(daten)
    je_anbieter = regel8_zaehlen(daten)
    live = regel1_soll(daten, http_cfg, quellen, args.ohne_abruf)
    regel2_zweite_liste(daten, http_cfg, quellen, live, args.ohne_abruf)
    regel3_stichproben(daten, http_cfg, quellen, live, args.ohne_abruf)
    regel7_gestern(daten, live, http_cfg, quellen, args.ohne_abruf)
    rot_anzahl = sum(1 for b in BEFUNDE if b["art"] == "ROT")
    if args.ohne_abruf:
        urteil = "UNVOLLSTÄNDIG GEPRÜFT"
    elif rot_anzahl:
        urteil = "ROT"
    else:
        urteil = "GRÜN"
    schreibe_bericht(urteil, daten, je_anbieter)
    print(f"Tor: {urteil} - {rot_anzahl} ROT-Befunde, "
          f"{sum(1 for b in BEFUNDE if b['art'] == 'LUECKE')} benannte Lücken, "
          f"{sum(1 for b in BEFUNDE if b['art'] == 'OK')} OK-Prüfungen.")
    print(f"Bericht: {BERICHT}")
    print(f"Ergebnis: {ERGEBNIS}")
    for b in BEFUNDE:
        if b["art"] == "ROT":
            print(f"  ROT [Regel {b['regel']}, {b['anbieter']}] {b['text']}")
    return 0 if urteil == "GRÜN" else 1


if __name__ == "__main__":
    raise SystemExit(main())
