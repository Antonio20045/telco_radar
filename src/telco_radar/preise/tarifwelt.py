"""Voll-Lauf MediaMarkt/Saturn Tarifwelt: alle Modelle aus
`tarifwelt_modelle.MODELL_SLUGS`, eine gemeinsame Tabelle.

Je Modell erst der Kern je Netz und Band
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

Start: python -m telco_radar.preise.tarifwelt
"""

from __future__ import annotations

import csv
import json
import logging
import re
import time
import xml.etree.ElementTree as ET

from telco_radar.collect.geraete import tarifwelt, tarifwelt_lauf  # noqa: E402
from telco_radar.collect.geraete.basis import GeraeteAbrufFehler  # noqa: E402
from telco_radar.collect.geraete.tarifwelt_lauf import Lauf as LeserLauf  # noqa: E402
from telco_radar.collect.geraete.tarifwelt_merkmale import (  # noqa: E402
    unvergleichbar_grund,
)
from telco_radar.collect.geraete.tarifwelt_modelle import MODELL_SLUGS  # noqa: E402
from telco_radar.report.geraete_tco_band import tarifleiter  # noqa: E402
from telco_radar.tarif_bezug import Tarifbestand  # noqa: E402
from telco_radar.tco_model import Buendel  # noqa: E402

from .lesen import (
    HEUTE,
    ROOT,
    SPALTEN,
    TEILE,
    Lauf,
    gebremstes_loch,
    lade_http_cfg,
    lade_quellen,
    tabellenzeile,
)

logging.basicConfig(level=logging.WARNING, format="%(levelname)s %(message)s")
log = logging.getLogger("tarifwelt-lauf")

ANBIETER = "MediaMarkt/Saturn Tarifwelt"

# Mit diesen Gruenden fehlt ein Angebot im Shop; jeder andere heisst, dass
# wir es heute nicht lesen konnten.
SHOP_SAGT_NEIN = ("nicht lieferbar", "waehlbar", "keine Tarife", "nicht vergleichbar")

SPALTEN_TARIFWELT = [*SPALTEN, "shop_einmal_summe", "shop_monat_summe"]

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


def zeile_fuer_tabelle(buendel: Buendel, geraet: str, lauf: Lauf) -> dict:
    """Die Tabellenzeile mit dem Netz und den zwei Summen des Shops."""
    netz = NETZ_AUS_ANBIETER.get(buendel.anbieter)
    if netz is None:
        lauf.luecke("Netz der Zeile nicht bestimmbar")
        netz = "unbekannt"
    zeile = tabellenzeile(
        buendel,
        geraet,
        netz=netz,
        shop_einmal_summe=getattr(buendel, "shop_einmal_summe", None),
        shop_monat_summe=getattr(buendel, "shop_monat_summe", None),
    )
    lauf.luecke(zeile["luecke"])
    return zeile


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
    ausgaenge: list[dict] = []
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
        if any(
            all(nein not in grund for nein in SHOP_SAGT_NEIN)
            for _, grund in ergebnis.luecken
        ):
            ausgaenge.append({"geraet": geraet, "ausgang": "fehler"})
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
    with open(TEILE / "tarifwelt.csv", "w", newline="", encoding="utf-8") as f:
        schreiber = csv.DictWriter(f, fieldnames=SPALTEN_TARIFWELT)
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
        "ausgaenge": ausgaenge,
        # Jedes Listen-Modell mit Zeilenzahl und - ohne Zeilen - Grund.
        "je_modell": je_modell,
        # Der Slug aus der Shop-Adresse (quelle_url) ist der Pfad-Slug der
        # Liste, nicht der Listenschluessel: "15" ist xiaomi-15, "17"
        # xiaomi-17, "17-ultra" xiaomi-17-ultra, "17t" xiaomi-17t,
        # "17t-pro" xiaomi-17t-pro.
        "slug_abgleich": {
            e[3]: schluessel for schluessel, e in MODELL_SLUGS.items()
        },
        "sitemap_abgleich": sitemap,
    }
    with open(TEILE / "tarifwelt.json", "w", encoding="utf-8") as f:
        json.dump(bericht, f, ensure_ascii=False, indent=2)
    print(
        f"{ANBIETER}: {modelle_gelesen} von {len(modelle)} Modellen gelesen, "
        f"{len(alle_zeilen)} Zeilen, {mit_summe} mit Gesamtkosten, "
        f"{gesamt.abrufe} Abrufe",
        flush=True,
    )
    print(f"geschrieben: {TEILE / 'tarifwelt.csv'}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
