"""Vollstaendigkeits-Tor fuer den Telco-Radar-Geraetebau.

Ein Skript, ein Urteil (GRUEN/ROT), eine Liste benannter Luecken.
Laeuft nach jedem Bau. Bei ROT wird keine Tabelle freigegeben - der
Lauf scheitert laut, statt still etwas Unvollstaendiges zu
veroeffentlichen.

Die 8 Regeln (jeweils ein Befund, ROT heisst: Lauf scheitert):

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
7. Vergleich mit der Tabelle von gestern: verschwundene Modelle
   und Zeilen und Preisaenderungen ueber 25 % stehen mit Grund in
   der Liste (aus dem Sortiment vs. Fehler). Eine verschwundene
   Zeile ohne Grund heisst ROT.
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
from telco_radar.collect.geraete import congstar, o2, telekom, vodafone  # noqa: E402
from telco_radar.collect.geraete.basis import GeraeteAbrufFehler  # noqa: E402
from telco_radar.collect.http import SchutzAntwort  # noqa: E402
from telco_radar.collect.geraete.o2_referenz import modellname  # noqa: E402
from telco_radar.collect.geraete.tarifwelt_modelle import MODELL_SLUGS  # noqa: E402
from telco_radar.geraete_abruf import hole_fabrik, hole_fuer_anbieter  # noqa: E402
from telco_radar.tco_kosten import kosten_ueber  # noqa: E402

import neu_berechnen as _nb  # noqa: E402  (_buendel/_phasen wiederverwenden)
import o2_nachmessen as _o2nm  # noqa: E402  (bestaetigt, konfiguration)

TOLERANZ = 0.01          # Cent-Toleranz bei Summenvergleichen
PREIS_SPRUNG = 0.25      # Preisänderung über 25 % braucht einen Grund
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
def anbieter_schluessel(wert: str) -> str:
    wert = (wert or "").strip()
    if wert.startswith("Saturn/MediaMarkt"):
        return "tarifwelt"
    return {"Vodafone": "vodafone", "o2": "o2", "Telekom": "telekom",
            "congstar": "congstar"}.get(wert, wert.lower())


BEFUNDE: list[dict] = []


def befund(regel: int, anbieter: str, art: str, text: str) -> None:
    """Ein Befund. art: ROT (Lauf scheitert), OK (geprüft, in Ordnung),
    LUECKE (benannte Lücke mit Shop-belegtem Grund, kein Fehler)."""
    BEFUNDE.append({"regel": regel, "anbieter": anbieter, "art": art,
                    "text": text})


def rot(regel: int, anbieter: str, text: str) -> None:
    befund(regel, anbieter, "ROT", text)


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


def zeilen_schluessel(zeile: dict) -> tuple:
    return (
        zeile.get("anbieter") or "",
        zeile.get("geraet") or "",
        zeile.get("speicher_gb") or "",
        zeile.get("farbe") or "",
        zeile.get("tarif_name") or "",
        zeile.get("zahlweise") or "",
        zeile.get("laufzeit_monate") or "",
        (zeile.get("kundengruppe") or "").strip().lower(),
    )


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
            ohne_summe_ohne_luecke.append(zeile.get("sku_id") or "?")
        if summe and luecke_text:
            mit_summe_mit_luecke.append(zeile.get("sku_id") or "?")
        for feld in ("tarif_monatlich", "geraet_monatsrate",
                     "geraet_zuzahlung", "anschlusspreis", "tarif_listenpreis"):
            wert = zahl(zeile.get(feld))
            if wert is not None and wert < 0:
                negativ.append(f"{zeile.get('sku_id')}: {feld}={wert}")
        if summe:
            fehlt = [f for f in ("tarif_monatlich", "geraet_zuzahlung",
                                 "anschlusspreis")
                     if zahl(zeile.get(f)) is None]
            if (zeile.get("zahlweise") or "") not in (
                    "Einmalzahlung", "Einmalzahlung mit Tarif") and \
                    zahl(zeile.get("geraet_monatsrate")) is None:
                fehlt.append("geraet_monatsrate")
            if fehlt:
                unvollstaendig.append(
                    f"{zeile.get('sku_id')}: fehlt {', '.join(fehlt)}")
    if ohne_summe_ohne_luecke:
        rot(4, "alle", f"{len(ohne_summe_ohne_luecke)} Zeilen ohne Summe "
            f"und ohne benannte Lücke, z. B. {ohne_summe_ohne_luecke[:3]}")
    else:
        ok(4, "alle", "Jede Zeile ohne Summe hat eine benannte Lücke.")
    if mit_summe_mit_luecke:
        rot(4, "alle", f"{len(mit_summe_mit_luecke)} Zeilen mit Summe "
            f"tragen trotzdem eine Lücke, z. B. {mit_summe_mit_luecke[:3]}")
    if negativ:
        rot(4, "alle", f"Negative Preise in der Tabelle: {negativ[:5]}")
    if unvollstaendig:
        rot(4, "alle", f"{len(unvollstaendig)} Zeilen mit Summe haben "
            f"fehlende Bausteine, z. B. {unvollstaendig[:3]}")
    # b) Doppelte Zeilenschlüssel (gleiche Kombination zweimal).
    gesehen: dict = {}
    doppelt = []
    for zeile in tabelle:
        schluessel = zeilen_schluessel(zeile)
        if schluessel in gesehen:
            doppelt.append(str(schluessel))
        gesehen[schluessel] = True
    if doppelt:
        rot(4, "alle", f"Doppelte Zeilen: {len(doppelt)}, "
            f"z. B. {doppelt[:2]}")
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
            ohne_quelle.append(zeile.get("sku_id") or "?")
            continue
        host = urlparse(url).netloc.lower()
        erlaubt = ("vodafone.de", "o2online.de", "telekom.de",
                   "congstar.de", "mediamarkt.de", "saturn.de",
                   "tarife-api2.mediamarkt.de", "tarife.mediamarkt.de")
        if not any(h in host for h in erlaubt):
            fremd.append(f"{zeile.get('sku_id')}: {url[:80]}")
        if not datum_text:
            ohne_datum.append(zeile.get("sku_id") or "?")
            continue
        try:
            tag = date.fromisoformat(datum_text[:10])
        except ValueError:
            ohne_datum.append(zeile.get("sku_id") or "?")
            continue
        if tag > heute:
            alt.append(f"{zeile.get('sku_id')}: Datum in der Zukunft")
        elif (heute - tag).days > MAX_BELEG_ALTER_TAGE:
            alt.append(f"{zeile.get('sku_id')}: Beleg vom {datum_text}")
    if ohne_quelle:
        rot(5, "alle", f"{len(ohne_quelle)} Zeilen ohne Quelle, "
            f"z. B. {ohne_quelle[:3]}")
    if ohne_datum:
        rot(5, "alle", f"{len(ohne_datum)} Zeilen ohne Abrufdatum, "
            f"z. B. {ohne_datum[:3]}")
    if alt:
        rot(5, "alle", f"Belege mit falschem oder zu altem Datum: "
            f"{len(alt)}, z. B. {alt[:3]}")
    if fremd:
        rot(5, "alle", f"Quellen ausserhalb der Shops: {fremd[:3]}")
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
            falsch.append(f"{zeile.get('sku_id')}: Rechenfehler {exc}")
            continue
        alt_summe = (zeile.get("gesamtkosten_eur") or "").strip()
        neu_summe = "" if kosten.gesamt is None else str(kosten.gesamt)
        if bool(alt_summe) != bool(neu_summe):
            falsch.append(f"{zeile.get('sku_id')}: Summe "
                          f"{alt_summe or 'keine'} -> {neu_summe or 'keine'}")
        elif alt_summe and not nah(float(alt_summe), float(neu_summe)):
            falsch.append(f"{zeile.get('sku_id')}: Summe "
                          f"{alt_summe} -> {neu_summe}")
        elif alt_summe and (zeile.get("zeitraum_monate") or "").strip() \
                and str(kosten.monate) != (zeile.get("zeitraum_monate") or "").strip():
            falsch.append(f"{zeile.get('sku_id')}: Zeitraum "
                          f"{zeile.get('zeitraum_monate')} -> {kosten.monate}")
        neu_luecke = "; ".join(kosten.luecken)
        if neu_luecke != (zeile.get("luecke") or "").strip():
            falsch.append(f"{zeile.get('sku_id')}: Lücke "
                          f"{(zeile.get('luecke') or '')!r} -> {neu_luecke!r}")
    if falsch:
        rot(8, "alle", f"{len(falsch)} Zeilen rechnen anders als die "
            f"Tabelle, z. B. {falsch[:5]}")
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
            geraete = (json.loads(text).get("data") or {}).get("devices") or []
            soll_namen = {norm(g.get("modelName")): str(g.get("modelName") or "")
                          for g in geraete if isinstance(g, dict)}
            soll_ids = {norm(g.get("modelName")): str(g.get("virtualItemId") or "")
                        for g in geraete if isinstance(g, dict)}
            ist_namen = {norm(z.get("geraet")) for z in teile_csv["vodafone"]}
            fehlt = sorted(set(soll_namen) - ist_namen)
            extra = sorted(set(ist_namen) - set(soll_namen))
            live["vodafone"] = {"soll_namen": set(soll_namen.values()),
                                "soll_ids": soll_ids,
                                "anzahl": len(soll_namen)}
            luecken = luecken_text(teile_json, "vodafone")
            for name in fehlt:
                klar = soll_namen[name]
                if norm(klar) in norm(luecken):
                    luecke(1, "Vodafone", f"Fehlt in den Zeilen, benannt: {klar}")
                else:
                    rot(1, "Vodafone", f"Fehlt in den Zeilen, in keiner "
                        f"Lückenliste benannt: {klar} (Grund nur in "
                        f"gegenpruefung.md reicht nicht).")
            if extra:
                rot(1, "Vodafone", f"Zeilen ohne Listeneintrag: {extra[:5]}")
            if not fehlt and not extra:
                ok(1, "Vodafone", f"Soll = Ist: {len(soll_namen)} Modelle "
                   "aus der Geräteliste, alle mit Zeilen.")
            soll_konstante = (teile_json.get("vodafone") or {}).get("modelle_soll")
            if soll_konstante != len(soll_namen):
                rot(1, "Vodafone", f"Soll-Konstante veraltet: "
                    f"vodafone.json sagt {soll_konstante}, der Shop nennt "
                    f"{len(soll_namen)} - das Soll muss aus der Liste "
                    f"kommen, nicht aus einer festen Zahl.")
            ok(1, "Vodafone", f"Zählbasis: {len(soll_namen)} von "
               f"{len(soll_namen)} aus der Geräteliste "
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
       f"{len(soll_je_slug)} aus der handgepflegten Modellliste "
       f"(42 Slugs), Stand {HEUTE} - die Liste selbst ist ungeprüft "
       f"(Regel 2).")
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
    try:
        hole_cg = loch(http_cfg, quellen, "congstar")
        status, text = hole_cg(UEBERSICHT_CONGSTAR)
        if not 200 <= status < 300:
            rot(2, "congstar", f"Übersicht nicht lesbar (HTTP {status}).")
        else:
            gefunden = set(re.findall(
                r"https://www\.congstar\.de/geraete/[^\"' ]+/?", text or ""))
            # Nur echte Geräte-Adressen (Buchstaben/Ziffern/Bindestrich):
            # die Seite enthält auch Markdown-Reste wie
            # ".../geraete/tablet/)**/" - die sind keine Adressen.
            gueltig = re.compile(
                r"^https://www\.congstar\.de/geraete/[a-z0-9\-]+/[a-z0-9\-]+/$")
            uebersicht = set()
            for u in gefunden:
                u = u if u.endswith("/") else u + "/"
                if gueltig.match(u) and not any(a in u for a in AUSSCHLUSS):
                    uebersicht.add(u)
            cg = live.get("congstar") or {}
            soll = cg.get("soll_urls") or set()
            if not uebersicht:
                rot(2, "congstar", "Übersicht nennt keine Geräte-Adressen "
                    "(Seite lädt per JavaScript) - zweite Liste nicht "
                    "prüfbar.")
            elif uebersicht != soll:
                nur_uebersicht = sorted(uebersicht - soll)[:5]
                nur_sitemap = sorted(soll - uebersicht)[:5]
                rot(2, "congstar", f"Widerspruch: Übersicht nennt "
                    f"{len(uebersicht)} Geräte, Sitemap {len(soll)}. "
                    f"Nur Übersicht: {nur_uebersicht}; nur Sitemap: "
                    f"{nur_sitemap}.")
            else:
                ok(2, "congstar", f"Zweite Liste stimmt: Übersicht und "
                   f"Sitemap nennen je {len(soll)} Geräte.")
    except SchutzAntwort as exc:
        rot(2, "congstar", f"Abruf blockiert (Bot-Schutz): {exc}.")
    except Exception as exc:  # noqa: BLE001 - Abruffehler ist ein Befund
        rot(2, "congstar", f"Zweite Liste nicht lesbar "
            f"({type(exc).__name__}: {exc}).")
    # --- Tarifwelt: keine zweite Liste belegt ---
    rot(2, "Tarifwelt", "Keine zweite Liste: die Modellliste ist "
        "handgepflegt (42 Slugs) und gegen nichts geprüft. Die Zahl "
        "'87 Sitemap-Seiten' steht in keiner Datei - sie ist kein "
        "Beleg. Eine Sitemap-Prüfung der Modellliste muss erst gebaut "
        "werden.")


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
    # Farbe: der Rohsatz nennt "Horizon Black" / "silver shadow",
    # die Tabelle den Slug "horizon-black" / "silver-shadow".
    farbe_satz = norm(satz.get("farbe") or "").replace("-", " ")
    farbe_zeile = norm(zeile.get("farbe") or "").replace("-", " ")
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


def regel3_stichproben(daten: dict, http_cfg: dict, quellen: dict,
                       live: dict, ohne_abruf: bool) -> None:
    teile_csv = daten["teile_csv"]
    teile_json = daten["teile_json"]
    if ohne_abruf:
        rot(3, "alle", "Ohne Abruf nicht prüfbar.")
        rot(6, "alle", "Ohne Abruf nicht prüfbar.")
        return
    # --- Gegenprüfung (Regel 6, Teil 2): aktuell und vollständig? ---
    gegen = AUSGABE / "gegenpruefung.md"
    if not gegen.exists():
        rot(6, "alle", "Keine Gegenprüfung (gegenpruefung.md) - "
            "Stichproben gegen die sichtbare Seite fehlen.")
    else:
        text = gegen.read_text(encoding="utf-8", errors="replace")
        deutsch = f"{HEUTE[8:10]}.{HEUTE[5:7]}.{HEUTE[0:4]}"
        if HEUTE not in text and deutsch not in text:
            rot(6, "alle", "Gegenprüfung ist nicht von heute - veraltet.")
        fehlende = [n for n in ("Vodafone", "o2", "Telekom", "congstar",
                                "MediaMarkt", "Saturn")
                    if n not in text]
        if fehlende:
            rot(6, "alle", f"Gegenprüfung deckt nicht alle Anbieter ab: "
                f"fehlt {fehlende}.")
        else:
            ok(6, "alle", "Gegenprüfung liegt vor, ist von heute und "
               "deckt alle Anbieter ab.")
    # --- Vodafone: Detail + Tarif-Sammelabruf, Shop-Summen ---
    try:
        vf = live.get("vodafone") or {}
        soll_ids = vf.get("soll_ids") or {}
        hole_vf = loch(http_cfg, quellen, "Vodafone", timeout=90)
        kopfzeilen = dict((quellen.get("Vodafone") or {}).get("kopfzeilen") or {})
        for zeile in stichprobe(teile_csv["vodafone"]):
            vid = soll_ids.get(norm(zeile.get("geraet")))
            kontext = f"Vodafone {zeile.get('geraet')} / {zeile.get('tarif_name')}"
            if not vid:
                rot(3, "Vodafone", f"{kontext}: Gerät nicht in der "
                    "Geräteliste - kein Neuabruf möglich.")
                continue
            kanal_detail = ("Online.Young"
                            if (zeile.get("kundengruppe") or "").strip().lower() == "young"
                            else "Online.Consumer")
            try:
                status, text = hole_vf(
                    "https://api.vodafone.de/glados/v2/hardware/v2/virtualItem/"
                    f"{vid}?businessTransaction=newContract"
                    f"&salesChannel={kanal_detail}",
                    kopfzeilen=kopfzeilen)
            except Exception as exc:  # noqa: BLE001 - Abruffehler ist ein Befund
                rot(3, "Vodafone", f"{kontext}: Detailabruf gescheitert "
                    f"({type(exc).__name__}).")
                continue
            if not 200 <= status < 300:
                rot(3, "Vodafone", f"{kontext}: Detailabruf HTTP {status}.")
                continue
            knoten = (json.loads(text).get("data") or {})
            hubpage = str(vodafone._pfad(knoten, "hubpage", "href") or "").strip()
            if hubpage.startswith("/"):
                hubpage = "https://www.vodafone.de" + hubpage
            hw_map = {}
            for atom in knoten.get("atomics") or []:
                hwid = str(atom.get("hardwareId") or "").strip()
                if not hwid:
                    continue
                speicher = vodafone._speicher_gb(str(
                    vodafone._pfad(atom, "capacity", "displayLabel") or ""))
                farbe = str(vodafone._pfad(atom, "color", "displayLabel") or "").strip()
                hw_map[hwid] = (farbe, speicher)
            kanal = ("Online.Young" if (zeile.get("kundengruppe") or "").strip().lower() == "young"
                     else "Online.Consumer")
            try:
                status2, text2 = hole_vf(
                    "https://api.vodafone.de/glados/v2/tariff/v2/hardware"
                    f"?hardwareId={','.join(sorted(hw_map))}&"
                    f"businessTransaction=newContract&salesChannel={kanal}",
                    kopfzeilen=kopfzeilen)
            except Exception as exc:  # noqa: BLE001 - Abruffehler ist ein Befund
                rot(3, "Vodafone", f"{kontext}: Tarifabruf gescheitert "
                    f"({type(exc).__name__}).")
                continue
            if not 200 <= status2 < 300:
                rot(3, "Vodafone", f"{kontext}: Tarifabruf HTTP {status2}.")
                continue
            angebote = vodafone._buendel_aus_tarifantwort(text2)
            saetze = []
            for hwid, paare in angebote.items():
                farbe, speicher = hw_map.get(hwid, ("", None))
                for name, komposition in paare:
                    satz = vodafone._buendelsatz_aus_komposition(
                        zeile.get("geraet") or "", hubpage or zeile.get("quelle_url") or "",
                        hwid, farbe, speicher, komposition)
                    if satz is None:
                        continue
                    satz["tarif_name"] = name
                    satz["_komposition"] = komposition
                    saetze.append(satz)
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
            try:
                status, text = hole_o2(zeile.get("quelle_url") or "")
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
            if n and not nah(float(einmalig) + n * float(monatlich), float(total)):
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
            if _vergleiche(zeile, treffer[0], "congstar", kontext):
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
            gefunden = False
            for plan in plaene:
                if norm(plan.get("title") or "") != norm(zeile.get("tarif_name")):
                    continue
                for gruppe in plan.get("devices") or []:
                    for v in gruppe.get("variants") or []:
                        speicher = congstar._speicher_gb((v.get("memory") or {}))
                        farbe = str(((v.get("color") or {}).get("name") or "")).strip()
                        if speicher != zahl(zeile.get("speicher_gb")) \
                                or norm(farbe).replace("-", " ") \
                                != norm(zeile.get("farbe")).replace("-", " "):
                            continue
                        for zahlweise in (v.get("prices") or {}).get("paymentVariants") or []:
                            if zahlweise.get("type") != "INSTALLMENT_PLAN":
                                continue
                            if zahlweise.get("contractDuration") != laufzeit:
                                continue
                            if zahlweise.get("subtype") not in (None, "UNSPECIFIED"):
                                continue
                            gefunden = True
                            einmalig = (zahlweise.get("oneTime") or {}).get("discounted")
                            rate = (zahlweise.get("recurring") or {}).get("discounted")
                            total = zahlweise.get("total")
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
                        break
                    if gefunden:
                        break
                if gefunden:
                    break
            if not gefunden:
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
            url = zeile.get("quelle_url") or ""
            teile = urlparse(url)
            slug = teile.path.rstrip("/").rsplit("/", 1)[-1]
            fragen = parse_qs(teile.query)
            def _eins(name: str) -> str:
                werte = fragen.get(name) or []
                return werte[0] if werte else ""
            speicher = _eins("speicher") or str(int(zahl(zeile.get("speicher_gb")) or 0))
            api_url = (DETAIL_TARIFWELT.format(slug=slug)
                       + f"?storage={speicher}"
                       + f"&ogi={_eins('ogi')}&ofi={_eins('ofi')}"
                       + f"&tfi={_eins('tfi')}&hwi={_eins('hwi')}")
            try:
                status, text = hole_mm(api_url, user_agent=KENNUNG_TARIFWELT,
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


# ----------------------------------------------------------------------
# Regel 7: Vergleich mit der Tabelle von gestern
# ----------------------------------------------------------------------

def _tabelle_gestern() -> list[dict] | None:
    """Tabelle des vorherigen Commits (HEAD~1) aus git."""
    try:
        ausgabe = subprocess.run(
            ["git", "show", "HEAD~1:outputs/poc-daten/tabelle-alle.csv"],
            cwd=str(ROOT), capture_output=True, text=True, timeout=30,
            check=True,
        )
    except (subprocess.CalledProcessError, subprocess.TimeoutExpired,
            FileNotFoundError):
        return None
    import io
    return list(csv.DictReader(io.StringIO(ausgabe.stdout)))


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


def regel7_gestern(daten: dict, live: dict) -> None:
    gestern = _tabelle_gestern()
    if gestern is None:
        rot(7, "alle", "Keine Tabelle von gestern lesbar (git HEAD~1) - "
            "Vergleich nicht möglich.")
        return
    heute_zeilen = daten["tabelle"]
    heute = {zeilen_schluessel(z): z for z in heute_zeilen}
    alt = {zeilen_schluessel(z): z for z in gestern}
    verschwunden = [alt[k] for k in alt if k not in heute]
    neu = [heute[k] for k in heute if k not in alt]
    # Verschwundene Zeilen: noch im Soll = Fehler, sonst aus dem Sortiment.
    # Ausnahme: Die Variante ist in der aktuellen Lückenliste als nicht
    # vorrätig benannt (Telekom: Speicher/Farbe mit OUT_OF_STOCK) - dann
    # ist das Verschwinden belegt, kein stiller Sprung.
    def _variante_nicht_vorraetig(zeile: dict) -> str | None:
        schluessel = anbieter_schluessel(zeile.get("anbieter") or "")
        if schluessel != "telekom":
            return None
        luecken = (daten["teile_json"].get("telekom") or {}).get("luecken") or {}
        geraet = zeile.get("geraet") or ""
        texte = [str(t) for t in luecken
                 if "nicht vorrätig" in str(t) and geraet in str(t)]
        if not texte:
            return None
        gesamt = " | ".join(texte)
        speicher = (zeile.get("speicher_gb") or "").strip()
        farbe = (zeile.get("farbe") or "").strip().lower()
        if speicher and f"{speicher} GB" not in gesamt:
            return None
        if farbe and farbe not in gesamt.lower():
            return None
        return gesamt

    ohne_grund = []
    aus_sortiment = []
    nicht_vorraetig: list[str] = []
    for zeile in verschwunden:
        grund = _variante_nicht_vorraetig(zeile)
        if grund:
            nicht_vorraetig.append(
                f"{zeile.get('anbieter')} {zeile.get('geraet')} "
                f"{zeile.get('speicher_gb')} GB "
                f"{zeile.get('farbe')} / {zeile.get('tarif_name')}")
        elif _modell_noch_im_soll(zeile, live):
            ohne_grund.append(
                f"{zeile.get('anbieter')} {zeile.get('geraet')} / "
                f"{zeile.get('tarif_name')} ({zeile.get('laufzeit_monate')} M)")
        else:
            aus_sortiment.append(
                f"{zeile.get('anbieter')} {zeile.get('geraet')}")
    if ohne_grund:
        rot(7, "alle", f"{len(ohne_grund)} Zeilen verschwunden, obwohl "
            f"das Modell noch im Soll steht - ohne Grund: "
            f"{ohne_grund[:5]}")
    if aus_sortiment:
        luecke(7, "alle", f"{len(aus_sortiment)} Zeilen verschwunden, "
               f"Modell aus dem Sortiment: {aus_sortiment[:5]}")
    if nicht_vorraetig:
        luecke(7, "alle", f"{len(nicht_vorraetig)} Zeilen verschwunden, "
               "Variante vom Shop als nicht vorrätig benannt "
               "(OUT_OF_STOCK, Lückenliste): "
               f"{nicht_vorraetig[:3]}")
    if not verschwunden:
        ok(7, "alle", f"Keine Zeile verschwunden (gestern {len(gestern)} "
           f"Zeilen, heute {len(heute_zeilen)}).")
    # Preisänderungen über 25 % bei gleichen Zeilen.
    spruenge = []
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
            alt_wert, neu_wert = zahl(alt_zeile.get(feld)), zahl(neu_zeile.get(feld))
            if alt_wert is None or neu_wert is None or alt_wert == 0:
                continue
            if abs(neu_wert - alt_wert) / abs(alt_wert) > PREIS_SPRUNG:
                spruenge.append(
                    f"{neu_zeile.get('anbieter')} {neu_zeile.get('geraet')} / "
                    f"{neu_zeile.get('tarif_name')}: {feld} "
                    f"{alt_wert} -> {neu_wert}")
    if spruenge:
        rot(7, "alle", f"{len(spruenge)} Preisänderungen über 25 % - "
            f"im Neuabruf bestätigen: {spruenge[:5]}")
    else:
        ok(7, "alle", "Keine Preisänderung über 25 % bei gleichen Zeilen.")
    if summe_bekommen:
        befund(7, "alle", "OK", f"{summe_bekommen} Zeilen haben eine Summe "
               "bekommen (Regeländerung flacher Tarifpreis, 08.12.2026) - "
               "keine Preisänderung, nur die Rechnung.")
    if neu:
        befund(7, "alle", "OK", f"{len(neu)} neue Zeilen gegenüber gestern "
               "(neue Modelle oder neu gelesene Kombinationen).")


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
    zeilen += ["", "## ROT - Lauf scheitert, keine Tabelle freigegeben", ""]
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
    regel7_gestern(daten, live)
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
