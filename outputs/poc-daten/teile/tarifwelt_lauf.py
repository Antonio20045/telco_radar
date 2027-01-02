"""Voll-Lauf MediaMarkt/Saturn Tarifwelt: alle Modelle aus
`tarifwelt_modelle.MODELL_SLUGS`, eine gemeinsame Tabelle.

Verallgemeinerung von `outputs/poc-daten/poc_iphone17.py` (nur der
Tarifwelt-Teil): je Modell erst der Kern je Netz und Band
(`lies_modell(..., nur_kern=True)`), dann der Rest ueber `lies_offene`.
Saturn hat keine eigene Schnittstelle - gleiche MediaMarkt-Tarifwelt, nur
zweiter Verkaufsname. Das Netz steht je Zeile in der Antwort
(o2 / freenet-Telekom / freenet-Vodafone) und landet in der Spalte `netz`.

Die Gesamtkosten rechnet die vorhandene Funktion
`tco_kosten.kosten_ueber()`; Aktionen stehen daneben und werden nie in die
Summe eingerechnet. Was fehlt, steht als benannte Luecke in der Tabelle,
nie als 0. Tarife, die der Leser aussortiert (Aktion, Senioren, Cashback,
Doppelkarte, Preiswechsel), werden je Modell als benannte Luecke
gezaehlt, nicht als Zeilen - sie stehen nie in der Tabelle. Young-Tarife
werden seit 08.12.2026 als Zeilen gelesen (Kundengruppe "Young"). Ein
Preiswechsel (`pricingIntervals`) wird nur als Ja/Nein gemerkt, nie als
Preis umgerechnet.

Abrufe: ehrliche Kennung, robots.txt und Besuchszeit ueber die
Abrufschleuse des Repos, kein Umgehen von Bot-Schutz (403/Captcha heisst
abbrechen und melden). Der Lauf schreibt nur nach outputs/poc-daten/teile/,
nie nach data/ oder site/.

Start im Repo-Wurzelverzeichnis:
    NO_PROXY=localhost,127.0.0.1 no_proxy=localhost,127.0.0.1 \\
      POC_CA_BUNDLE=/run/hatch/egress-tls/ca-bundle.pem \\
      ~/workspace/telco-radar/venv/bin/python outputs/poc-daten/teile/tarifwelt_lauf.py
Hinweis: Das alte Buendel `~/workspace/telco-radar/ca-bundle.pem` ist
veraltet (Proxy-CA gewechselt, Abrufe schlagen mit TLS-Fehler fehl);
das aktuelle Laufzeit-Buendel steht in `SSL_CERT_FILE`.
"""

from __future__ import annotations

import csv
import json
import logging
import os
import re
import sys
import time
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[3]  # teile/ liegt eine Ebene tiefer als der PoC
sys.path.insert(0, str(ROOT / "src"))

import yaml  # noqa: E402

from telco_radar.collect.geraete.basis import GeraeteAbrufFehler  # noqa: E402
from telco_radar.geraete_abruf import hole_fabrik, hole_fuer_anbieter  # noqa: E402
from telco_radar.tarif_bezug import Tarifbestand  # noqa: E402
from telco_radar.report.geraete_tco_band import tarifleiter  # noqa: E402
from telco_radar.tco_kosten import kosten_ueber  # noqa: E402
from telco_radar.tco_model import Buendel  # noqa: E402
from telco_radar.collect.geraete import tarifwelt, tarifwelt_lauf  # noqa: E402
from telco_radar.collect.geraete.tarifwelt_lauf import Lauf as LeserLauf  # noqa: E402
from telco_radar.collect.geraete.tarifwelt_merkmale import (  # noqa: E402
    unvergleichbar_grund,
)
from telco_radar.collect.geraete.tarifwelt_modelle import MODELL_SLUGS  # noqa: E402

# Nur auf dem Testrechner: Der Ausgangs-Proxy legt sein eigenes Zertifikat
# dazwischen. Die Umgebungsvariable nennt ein zusaetzliches Pruefbuendel
# (echte CAs plus Proxy-CA); ohne sie laeuft der Lauf mit dem
# certifi-Buendel des Repos. Es wird nichts abgeschaltet.
if os.environ.get("POC_CA_BUNDLE"):
    from telco_radar.collect import http as http_mod

    _BUENDEL = os.environ["POC_CA_BUNDLE"]
    http_mod._ca_bundle = lambda: _BUENDEL  # noqa: SLF001 - nur PoC-Lauf

logging.basicConfig(level=logging.WARNING, format="%(levelname)s %(message)s")
log = logging.getLogger("tarifwelt-lauf")

HEUTE = datetime.now(timezone.utc).strftime("%Y-%m-%d")
AUSGABE = ROOT / "outputs" / "poc-daten" / "teile"
AUSGABE.mkdir(parents=True, exist_ok=True)
ANBIETER = "MediaMarkt/Saturn Tarifwelt"

SPALTEN = [
    "anbieter", "geraet", "speicher_gb", "farbe", "sku_id", "tarif_name",
    "tarif_id", "netz", "kundengruppe", "zahlweise", "laufzeit_monate",
    "tarif_bindung_monate", "tarif_monatlich", "tarif_listenpreis",
    "tarif_phasen", "geraet_zuzahlung", "geraet_monatsrate", "anschlusspreis",
    "shop_einmal_summe", "shop_monat_summe",
    "gesamtkosten_eur", "zeitraum_monate", "monatlich_schnitt_eur", "luecke",
    "aktionen", "quelle_url", "abgerufen_am",
]

# Anbieterzeile des Lesers ("Saturn/MediaMarkt · o2-Netz") -> Netz der Antwort.
NETZ_AUS_ANBIETER = {
    "Saturn/MediaMarkt · o2-Netz": "o2",
    "Saturn/MediaMarkt · Telekom-Netz": "freenet-Telekom",
    "Saturn/MediaMarkt · Vodafone-Netz": "freenet-Vodafone",
}


def geraet_name(hersteller: str, name: str) -> str:
    """Voller Modellname fuer die Tabelle, ohne doppelten Hersteller
    ("HONOR HONOR 600" waere falsch, "Apple iPhone 17" richtig)."""
    if name.lower().startswith(hersteller.lower()):
        return name
    return f"{hersteller} {name}"


def lade_quellen() -> dict:
    with open(ROOT / "config" / "geraete_quellen.yaml", encoding="utf-8") as f:
        return {a["name"]: a for a in yaml.safe_load(f)["anbieter"]}


def lade_http_cfg() -> dict:
    with open(ROOT / "config" / "settings.yaml", encoding="utf-8") as f:
        return yaml.safe_load(f).get("http", {})


def uhr() -> datetime:
    return datetime.now(timezone.utc)


class Lauf:
    """Zaehlt Abrufe und Luecken je Modell."""

    def __init__(self, name: str):
        self.name = name
        self.abrufe = 0
        self.luecken: dict[str, int] = {}
        self.fehler: list[str] = []

    def luecke(self, grund: str) -> None:
        self.luecken[grund] = self.luecken.get(grund, 0) + 1


def gebremstes_loch(http_cfg: dict, quelle: dict, lauf: Lauf):
    """Abrufweg mit robots.txt, Besuchszeit und Abstand, Abrufe gezaehlt."""
    roh = hole_fabrik(http_cfg)

    def zaehlend(url: str, **kwargs):
        lauf.abrufe += 1
        return roh(url, **kwargs)

    anbieter = SimpleNamespace(
        user_agent=(quelle.get("user_agent") or "").strip(),
        rate_limit_sekunden=float(quelle.get("rate_limit_sekunden") or 0.0),
    )
    return hole_fuer_anbieter(zaehlend, anbieter, uhr)


def phasen_text(buendel: Buendel) -> str:
    teile = []
    for p in buendel.tarif_phasen or []:
        ende = p.bis_monat if p.bis_monat is not None else "offen"
        teile.append(f"Monat {p.von_monat}-{ende}: {p.betrag:.2f}")
    return "; ".join(teile)


def aktionen_text(buendel: Buendel) -> str:
    teile = []
    for a in buendel.aktionen or []:
        betrag = f"{a.betrag:.2f} EUR" if a.betrag is not None else "ohne Betrag"
        teile.append(f"{a.art} ({betrag}, eingerechnet: nein): {a.bedingung}")
    return " | ".join(teile)


def zeile_fuer_tabelle(buendel: Buendel, geraet: str, lauf: Lauf) -> dict:
    kosten = kosten_ueber(buendel)
    if buendel.geraet_monatsrate is None and buendel.laufzeit_monate is None:
        zahlweise = "Einmalzahlung mit Tarif"
    elif buendel.geraet_monatsrate is not None:
        zahlweise = f"Raten {buendel.laufzeit_monate} Monate"
    else:
        zahlweise = "unbekannt"
    luecke = "; ".join(kosten.luecken)
    if luecke:
        lauf.luecke(luecke)
    netz = NETZ_AUS_ANBIETER.get(buendel.anbieter)
    if netz is None:
        lauf.luecke("Netz der Zeile nicht bestimmbar")
        netz = "unbekannt"
    return {
        "anbieter": buendel.anbieter,
        "geraet": geraet,
        "speicher_gb": _speicher_aus_sku(buendel.sku_id),
        "farbe": _farbe_aus_sku(buendel.sku_id),
        "sku_id": buendel.sku_id,
        "tarif_name": buendel.tarif_name,
        "tarif_id": buendel.tarif_id,
        "netz": netz,
        "kundengruppe": buendel.kundengruppe or "Standard",
        "zahlweise": zahlweise,
        "laufzeit_monate": buendel.laufzeit_monate,
        "tarif_bindung_monate": buendel.tarif_bindung_monate,
        "tarif_monatlich": buendel.tarif_monatlich,
        "tarif_listenpreis": buendel.tarif_listenpreis,
        "tarif_phasen": phasen_text(buendel),
        "geraet_zuzahlung": buendel.geraet_zuzahlung,
        "geraet_monatsrate": buendel.geraet_monatsrate,
        "anschlusspreis": buendel.anschlusspreis,
        "shop_einmal_summe": getattr(buendel, "shop_einmal_summe", None),
        "shop_monat_summe": getattr(buendel, "shop_monat_summe", None),
        "gesamtkosten_eur": kosten.gesamt,
        "zeitraum_monate": kosten.monate,
        "monatlich_schnitt_eur": kosten.monatlich,
        "luecke": luecke,
        "aktionen": aktionen_text(buendel),
        "quelle_url": buendel.quelle_url,
        "abgerufen_am": HEUTE,
    }


def _speicher_aus_sku(sku: str) -> str:
    for teil in (sku or "").split("-"):
        if teil.endswith("gb"):
            return teil[:-2]
    return ""


def _farbe_aus_sku(sku: str) -> str:
    teile = (sku or "").split("-")
    for i, teil in enumerate(teile):
        if teil.endswith("gb"):
            return "-".join(teile[i + 1:])
    return ""


# --- Aussortierte Tarife als benannte Luecke zaehlen ---------------------
# Der Leser sortiert unvergleichbare Tarife in `vergleichbare_tarife` aus,
# ohne sie zu zaehlen. Dieser Lauf haengt sich dort ein (nur dieses Skript,
# keine Aenderung am Leser) und zaehlt je Modell, was wegfaellt und warum -
# je Speicher und Tarif einmal, so wie es sonst eine Zeile geworden waere.
_AKTUELL: dict[str, Lauf | None] = {"lauf": None}
_ORIG_VERGLEICHBAR = tarifwelt_lauf.vergleichbare_tarife


def _vergleichbar_mit_zaehlung(liste: list[dict], leiter_gb) -> list[dict]:
    behalten = _ORIG_VERGLEICHBAR(liste, leiter_gb)
    lauf = _AKTUELL["lauf"]
    if lauf is None:
        return behalten
    behalten_ids = {s["tarif_id"] for s in behalten}
    gesehen: set[str] = set()
    for satz in liste:
        tarif_id = satz["tarif_id"]
        if tarif_id in behalten_ids or tarif_id in gesehen:
            continue
        gesehen.add(tarif_id)
        grund = unvergleichbar_grund(satz)
        if grund is None and tarifwelt.anbieter_zeile(satz.get("netz")) is None:
            grund = "unbekanntes Netz"
        elif grund is None:
            grund = "kein Band"
        if grund.startswith("Cashback"):
            grund = "Cashback"
        lauf.luecke(f"aussortiert: {grund}")
    return behalten


tarifwelt_lauf.vergleichbare_tarife = _vergleichbar_mit_zaehlung  # noqa: SLF001

SITEMAP_MM = "https://tarife.mediamarkt.de/sitemap.xml"
SITEMAP_SATURN = "https://tarife.saturn.de/sitemap.xml"
_SMARTPHONE_RE = re.compile(
    r"^https://tarife\.(?:mediamarkt|saturn)\.de/smartphones/([^/]+)/([^/]+)/$"
)


def _sitemap_adressen(hole, url: str) -> tuple[set[tuple[str, str]] | None, str]:
    """(Hersteller, Slug)-Paare einer Tarifwelt-Sitemap, oder (None, Grund)
    wenn sie sich nicht oeffnen laesst - offen melden, nicht raten."""
    try:
        status, text = hole(url)
    except Exception as exc:  # noqa: BLE001 - Befund statt Abbruch
        return None, f"nicht zu öffnen: {type(exc).__name__}: {exc}"
    if not 200 <= status < 300:
        return None, f"nicht zu öffnen: HTTP {status}"
    try:
        wurzel = ET.fromstring(text)
    except ET.ParseError as exc:
        return None, f"nicht zu öffnen: Sitemap kein XML ({exc})"
    gefunden: set[tuple[str, str]] = set()
    for el in wurzel.iter():
        if not el.tag.endswith("loc") or not (el.text or "").strip():
            continue
        treffer = _SMARTPHONE_RE.match((el.text or "").strip())
        if treffer:
            gefunden.add((treffer.group(1), treffer.group(2)))
    return gefunden, ""


def _sitemap_abgleich(hole) -> dict:
    """Die Modellliste (42 Slugs, handgepflegt) gegen die Tarifwelt-Sitemap
    als zweite, unabhaengige Liste. "-aktion"-Seiten sind Aktionen und
    stehen nie in der Liste; Uhren sind keine Smartphones. Was uebrig
    bleibt, sind Smartphone-Modelle, die die Sitemap nennt und die Liste
    nicht - benannt, nicht still uebergangen."""
    liste = {(e[2], e[3]) for e in MODELL_SLUGS.values()}
    mm, mm_fehler = _sitemap_adressen(hole, SITEMAP_MM)
    saturn, saturn_fehler = _sitemap_adressen(hole, SITEMAP_SATURN)
    ergebnis: dict = {
        "liste": sorted(liste),
        "media_markt": (
            {
                "sitemap_seiten": len(mm),
                "in_liste_nicht_in_sitemap": sorted(liste - mm),
                "in_sitemap_nicht_in_liste": sorted(mm - liste),
            }
            if mm is not None
            else {"fehler": mm_fehler}
        ),
        "saturn": (
            {
                "sitemap_seiten": len(saturn),
                "in_liste_nicht_in_sitemap": sorted(liste - saturn),
                "in_sitemap_nicht_in_liste": sorted(saturn - liste),
            }
            if saturn is not None
            else {"fehler": saturn_fehler}
        ),
    }
    return ergebnis


def main() -> int:
    http_cfg = lade_http_cfg()
    quellen = lade_quellen()
    quelle = quellen[ANBIETER]
    gesamt = Lauf(ANBIETER)
    hole = gebremstes_loch(http_cfg, quelle, gesamt)
    bestand = Tarifbestand.aus_datei(ROOT / "data" / "state" / "tarife.jsonl")
    leiter = tuple(
        (s.key, s.gb) for s in tarifleiter(bestand.je_id_aktuell) if s.gb is not None
    )
    modelle = sorted(MODELL_SLUGS)
    alle_zeilen: list[dict] = []
    luecken: dict[str, int] = {}
    fehler: list[str] = []
    je_modell: dict[str, dict] = {}
    modelle_gelesen = 0
    abgebrochen = False

    def merke(lauf: Lauf) -> None:
        for grund, anzahl in lauf.luecken.items():
            luecken[grund] = luecken.get(grund, 0) + anzahl

    for modell_id in modelle:
        hersteller, name = MODELL_SLUGS[modell_id][:2]
        geraet = geraet_name(hersteller, name)
        lauf = Lauf(modell_id)
        leser = LeserLauf()
        _AKTUELL["lauf"] = lauf
        try:
            ergebnis = tarifwelt_lauf.lies_modell(
                modell_id, leiter, hole, HEUTE, warte=time.sleep,
                lauf=leser, nur_kern=True,
            )
            ergebnis = tarifwelt_lauf.lies_offene(
                ergebnis, hole, HEUTE, warte=time.sleep
            )
        except Exception as exc:  # noqa: BLE001 - Grund nennen, naechstes Modell
            lauf.fehler.append(f"{type(exc).__name__}: {exc}")
            leser.luecken.append((modell_id, f"nicht gelesen: {exc}"))
            ergebnis = leser
            # Abwehr, robots.txt oder Wartung (ohne HTTP-Status) gelten fuer
            # den ganzen Shop, eine 404 oder 503 nur fuer diese Seite.
            abgebrochen = isinstance(exc, GeraeteAbrufFehler) and (
                exc.schutz or exc.status is None)
        _AKTUELL["lauf"] = None
        for _, grund in ergebnis.luecken:
            lauf.luecke(grund)
        zeilen = [zeile_fuer_tabelle(b, geraet, lauf) for b in ergebnis.buendel]
        alle_zeilen.extend(zeilen)
        je_modell[modell_id] = {
            "name": geraet,
            "zeilen": len(zeilen),
            "zeilen_mit_gesamtkosten": sum(
                1 for z in zeilen if z["gesamtkosten_eur"] is not None
            ),
            # Gruende je Modell - damit jedes Modell ohne Zeilen namentlich
            # mit Grund im Bericht steht, nicht nur als Zaehlung.
            "luecken_gruende": sorted({g for _, g in ergebnis.luecken}),
            "fehler": list(lauf.fehler),
        }
        merke(lauf)
        fehler.extend(f"{modell_id}: {f}" for f in lauf.fehler)
        if not lauf.fehler:
            modelle_gelesen += 1
        mit_summe = sum(1 for z in zeilen if z["gesamtkosten_eur"] is not None)
        print(
            f"{modell_id}: {len(zeilen)} Zeilen, {mit_summe} mit Gesamtkosten, "
            f"{ergebnis.abrufe} Abrufe",
            flush=True,
        )
        if abgebrochen:
            print(f"ABBRUCH nach {modell_id}: {lauf.fehler[-1]}",
                  flush=True)
            break

    mit_summe = sum(1 for z in alle_zeilen if z["gesamtkosten_eur"] is not None)
    sitemap = _sitemap_abgleich(hole) if not abgebrochen else {"fehler": "Lauf abgebrochen"}
    with open(AUSGABE / "tarifwelt.csv", "w", newline="", encoding="utf-8") as f:
        schreiber = csv.DictWriter(f, fieldnames=SPALTEN)
        schreiber.writeheader()
        schreiber.writerows(alle_zeilen)
    bericht = {
        "anbieter": ANBIETER,
        "modelle_soll": len(modelle),
        "modelle_gelesen": modelle_gelesen,
        "modelle_mit_zeilen": sum(
            1 for m in je_modell.values() if m["zeilen"] > 0
        ),
        "zeilen": len(alle_zeilen),
        "zeilen_mit_gesamtkosten": mit_summe,
        "luecken": luecken,
        "fehler": fehler,
        # Jedes Listen-Modell mit Zeilenzahl und - ohne Zeilen - Grund.
        "je_modell": je_modell,
        # Der Slug aus der Shop-Adresse (quelle_url) ist der Pfad-Slug der
        # Liste, nicht der Listenschluessel: "15" ist xiaomi-15, "17"
        # xiaomi-17, "17-ultra" xiaomi-17-ultra, "17t" xiaomi-17t,
        # "17t-pro" xiaomi-17t-pro. Das Tor verglich Slugs mit Schluesseln.
        "slug_abgleich": {
            e[3]: schluessel for schluessel, e in MODELL_SLUGS.items()
        },
        "sitemap_abgleich": sitemap,
    }
    with open(AUSGABE / "tarifwelt.json", "w", encoding="utf-8") as f:
        json.dump(bericht, f, ensure_ascii=False, indent=2)
    print(
        f"{ANBIETER}: {modelle_gelesen} von {len(modelle)} Modellen gelesen, "
        f"{len(alle_zeilen)} Zeilen, {mit_summe} mit Gesamtkosten, "
        f"{gesamt.abrufe} Abrufe",
        flush=True,
    )
    print(f"geschrieben: {AUSGABE / 'tarifwelt.csv'}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
