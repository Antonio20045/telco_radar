"""Voll-Lauf Vodafone: alle Geraete aus den Daten der Seite.

Verallgemeinerung von outputs/poc-daten/poc_iphone17.py (dort: nur das
iPhone 17) auf alle Geraete der Vodafone-Liste. Eine Zeile je Kombination,
die Gesamtkosten rechnet die vorhandene Funktion
`tco_kosten.kosten_ueber()`; Aktionen stehen daneben und werden nie in die
Summe eingerechnet. Was fehlt, steht als benannte Luecke in der Tabelle,
nie als 0. FamilyCard („sub": das Geraet steckt im Tarifpreis, es gibt
keine Geraeterate) ist eine Luecke, kein geschaetzter Preis.

Abrufe: ehrliche Kennung, robots.txt und Besuchszeit ueber die
Abrufschleuse des Repos, kein Umgehen von Bot-Schutz (403/Captcha heisst
abbrechen und melden). Die Geraeteliste ist langsam: 90 s Wartezeit,
einmal wiederholen. Der Lauf schreibt nur nach outputs/poc-daten/teile/,
nie nach data/ oder site/.

Start im Repo-Wurzelverzeichnis:
    NO_PROXY=localhost,127.0.0.1 POC_CA_BUNDLE=/run/hatch/egress-tls/ca-bundle.pem ~/workspace/telco-radar/venv/bin/python outputs/poc-daten/teile/vodafone_lauf.py
(Das Laufzeit-Bündel, nicht ~/workspace/telco-radar/ca-bundle.pem - die Datei
ist veraltet, die Proxy-CA hat gewechselt.)
"""

from __future__ import annotations

import csv
import json
import logging
import os
import re
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[3]  # teile/ liegt eine Ebene tiefer als der PoC
sys.path.insert(0, str(ROOT / "src"))

import yaml  # noqa: E402

from telco_radar.collect.geraete.basis import GeraeteAbrufFehler  # noqa: E402
from telco_radar.geraete_abruf import hole_fabrik, hole_fuer_anbieter  # noqa: E402
from telco_radar.geraete_model import device_id, sku_id  # noqa: E402
from telco_radar.tarif_model import buendelphasen_aus  # noqa: E402
from telco_radar.tco_kosten import kosten_ueber  # noqa: E402
from telco_radar.tco_model import Buendel, aktionen_aus  # noqa: E402
from telco_radar.collect.geraete import vodafone  # noqa: E402

# Nur auf dem Testrechner: Der Ausgangs-Proxy legt sein eigenes Zertifikat
# dazwischen. Die Umgebungsvariable nennt ein zusaetzliches Pruefbuendel
# (echte CAs plus Proxy-CA); ohne sie laeuft der Lauf mit dem
# certifi-Buendel des Repos. Es wird nichts abgeschaltet.
if os.environ.get("POC_CA_BUNDLE"):
    from telco_radar.collect import http as http_mod

    _BUENDEL = os.environ["POC_CA_BUNDLE"]
    http_mod._ca_bundle = lambda: _BUENDEL  # noqa: SLF001 - nur PoC-Lauf

logging.basicConfig(level=logging.WARNING, format="%(levelname)s %(message)s")
log = logging.getLogger("vodafone_lauf")

HEUTE = datetime.now(timezone.utc).strftime("%Y-%m-%d")
AUSGABE = ROOT / "outputs" / "poc-daten" / "teile"
AUSGABE.mkdir(parents=True, exist_ok=True)

# Das Soll kommt aus der Geräteliste selbst, nie aus einer festen Zahl (die
# alte Konstante 39 ist veraltet, Stand 08.12.2026: 48 Geräte). Die Liste
# nennt zusätzlich ihre eigene Anzahl (`data.numberOfDevices`) - beides steht
# im Bericht, damit ein Widerspruch auffällt.
LISTE_URL = (
    "https://api.vodafone.de/glados/v2/hardware/v2"
    "?businessTransaction=newContract&salesChannel=Online.Consumer"
)

# Zweite, unabhängige Liste: die Sitemap, die Vodafones robots.txt nennt.
# Sie führt die Geräteseiten (`/privat/handys/...`) - kein 1:1-Abbild der
# Geräteliste (Uhren/Tablets stehen woanders), aber ein unabhängiger Beleg
# dafür, dass die Liste kein Modell versteckt.
SITEMAP_URL = "https://www.vodafone.de/feed/google_sitemap.xml"

SPALTEN = [
    "anbieter", "geraet", "speicher_gb", "farbe", "sku_id", "tarif_name",
    "tarif_id", "netz", "kundengruppe", "zahlweise", "laufzeit_monate",
    "tarif_bindung_monate", "tarif_monatlich", "tarif_listenpreis",
    "tarif_phasen", "geraet_zuzahlung", "geraet_monatsrate", "anschlusspreis",
    "gesamtkosten_eur", "zeitraum_monate", "monatlich_schnitt_eur", "luecke",
    "aktionen", "quelle_url", "abgerufen_am",
]


def lade_quellen() -> dict:
    with open(ROOT / "config" / "geraete_quellen.yaml", encoding="utf-8") as f:
        return {a["name"]: a for a in yaml.safe_load(f)["anbieter"]}


def lade_http_cfg() -> dict:
    with open(ROOT / "config" / "settings.yaml", encoding="utf-8") as f:
        return yaml.safe_load(f).get("http", {})


def uhr() -> datetime:
    return datetime.now(timezone.utc)


class Lauf:
    """Zaehlt Abrufe und Luecken."""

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


def buendel_aus_zeile(anbieter: str, zeile: dict) -> Buendel | None:
    """Eine Zeile des Lesers wird ein Buendel fuer die Rechnung."""
    geraet = str(zeile.get("strukturierter_name") or "").strip()
    if not geraet:
        log.warning("Zeile ohne Geraetename verworfen (%s)", anbieter)
        return None
    # Der Modellname traegt den Hersteller vorn ("Apple iPhone 17");
    # device_id legt ihn nicht doppelt an.
    hersteller = geraet.split()[0]
    geraet_id = device_id(hersteller, geraet)
    try:
        return Buendel(
            sku_id=sku_id(
                geraet_id, zeile.get("speicher_gb"), zeile.get("farbe") or None
            ),
            anbieter=anbieter,
            tarif_name=str(zeile.get("tarif_name") or "").strip(),
            tarif_id=str(zeile.get("tarif_slug") or zeile.get("tarif_id") or ""),
            tarif_monatlich=zeile.get("tarif_monatlich"),
            tarif_listenpreis=zeile.get("tarif_listenpreis"),
            tarif_bindung_monate=zeile.get("tarif_bindung_monate"),
            geraet_zuzahlung=zeile.get("geraet_zuzahlung"),
            geraet_monatsrate=zeile.get("geraet_monatsrate"),
            laufzeit_monate=zeile.get("laufzeit_monate"),
            nachraten_monate=zeile.get("nachraten_monate"),
            nachrate=zeile.get("nachrate"),
            anschlusspreis=zeile.get("anschlusspreis"),
            aktionen=aktionen_aus(zeile.get("aktionen")),
            quelle_url=str(zeile.get("url") or ""),
            abgerufen_am=HEUTE,
            herleitung=str(zeile.get("quelle") or ""),
            tarif_phasen=buendelphasen_aus(zeile.get("tarif_phasen")),
            kundengruppe=zeile.get("kundengruppe"),
        )
    except (ValueError, TypeError) as exc:
        log.warning("Zeile verworfen (%s): %s", anbieter, exc)
        return None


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
        drin = "ja" if a.eingerechnet else "nein"
        teile.append(f"{a.art} ({betrag}, eingerechnet: {drin}): {a.bedingung}")
    return " | ".join(teile)


def zeile_fuer_tabelle(buendel: Buendel, geraet: str, lauf: Lauf) -> dict:
    kosten = kosten_ueber(buendel)
    if buendel.geraet_monatsrate is None and buendel.laufzeit_monate is None:
        zahlweise = "Einmalzahlung mit Tarif"
    elif buendel.geraet_monatsrate is not None:
        zahlweise = f"Raten {buendel.laufzeit_monate} Monate"
    elif buendel.laufzeit_monate is not None:
        # FamilyCard-„sub": das Geraet steckt im Tarifpreis, es gibt keine
        # Geraeterate - keine Schaetzung, sondern eine benannte Luecke.
        zahlweise = "Geraet im Tarifpreis"
    else:
        zahlweise = "unbekannt"
    luecken = list(kosten.luecken)
    if (
        buendel.geraet_monatsrate is None
        and buendel.laufzeit_monate is not None
    ):
        luecken.append(
            "Geraet im Tarifpreis enthalten, keine Geraeterate (FamilyCard/sub)"
        )
    luecke = "; ".join(luecken)
    for grund in luecken:
        lauf.luecke(grund)
    return {
        "anbieter": buendel.anbieter,
        "geraet": geraet,
        "speicher_gb": _speicher_aus_sku(buendel.sku_id),
        "farbe": _farbe_aus_sku(buendel.sku_id),
        "sku_id": buendel.sku_id,
        "tarif_name": buendel.tarif_name,
        "tarif_id": buendel.tarif_id,
        "netz": "",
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
    # Geraete ohne Speicher (Watch, GigaCube): die Farbe steht hinter
    # "ohne-speicher" (apple-watch-se-3-ohne-speicher-polarstern).
    if "ohne" in teile and "speicher" in teile:
        i = teile.index("speicher")
        return "-".join(teile[i + 1:])
    return ""


def geraeteliste_snapshot(text: str) -> list[dict]:
    """Die Geräteliste dieses Laufs als Beleg für das Tor: Name,
    virtualItemId und Hubpage je Gerät, in Listenreihenfolge, eine
    Zeile je ID (wie vodafone.ernte die Detailadressen bildet).

    Der Lauf dauert rund 3 Stunden, Vodafone liest als erster
    Anbieter, das Tor prüft am Ende gegen eine frische Liste.
    Ändert der Shop die Liste dazwischen (Lauf #11, 15.12.2026:
    Leserliste 46 mit iPhone 17 Pro Max, frische Liste 45 ohne),
    braucht das Tor die Liste des Lesers samt ID, um Detail und
    Tarife des Geräts erneut zu prüfen - ohne ID wäre der Beleg
    nur über hochgezählte IDs zu holen, und das ist verboten."""
    try:
        daten = json.loads(text or "")
    except ValueError:
        return []
    geraete = (daten.get("data") or {}).get("devices") or []
    snapshot: list[dict] = []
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
        snapshot.append({
            "name": str(geraet.get("modelName") or "").strip(),
            "virtualItemId": vid,
            "hubpage": hubpage,
        })
    return snapshot


def vodafone_lauf(
    http_cfg: dict, quellen: dict, lauf: Lauf, stand: dict
) -> list[tuple[Buendel, str]]:
    """Alle Geraete der Liste: Detail, Buendel, Tarifnamen, Rechnung."""
    quelle = quellen["Vodafone"]
    kopfzeilen = dict(quelle.get("kopfzeilen") or {})
    hole = gebremstes_loch(http_cfg, quelle, lauf)
    # Die Vodafone-Liste ist langsam und ist zweimal an der 20-s-Wartezeit
    # aus config/settings.yaml gescheitert. Deshalb hier 90 s und einmal
    # wiederholen; alle anderen Abrufe (auch die Vodafone-Details) laufen
    # weiter mit der normalen Wartezeit.
    liste_hole = gebremstes_loch({**http_cfg, "timeout_seconds": 90}, quelle, lauf)
    try:
        status, text = liste_hole(LISTE_URL, kopfzeilen=kopfzeilen)
    except Exception:  # noqa: BLE001 - langsame Liste einmal wiederholen
        status, text = liste_hole(LISTE_URL, kopfzeilen=kopfzeilen)
    if status == 403:
        # Einmal pausieren und langsam neu versuchen; bleibt es bei 403,
        # abbrechen - kein Trick, kein Raten.
        log.warning("Vodafone-Liste: HTTP 403, einmal pausieren und neu versuchen")
        time.sleep(60)
        try:
            status, text = liste_hole(LISTE_URL, kopfzeilen=kopfzeilen)
        except Exception:  # noqa: BLE001 - zweiter Versuch der langsamen Liste
            status, text = liste_hole(LISTE_URL, kopfzeilen=kopfzeilen)
    if not 200 <= status < 300:
        raise GeraeteAbrufFehler(f"Vodafone-Liste: HTTP {status}", status=status)
    adressen = vodafone.ernte(text, LISTE_URL)
    daten = json.loads(text)
    stand["geraeteliste"] = geraeteliste_snapshot(text)
    namen = {e["virtualItemId"]: e["name"] for e in stand["geraeteliste"]}
    stand["modelle_in_liste"] = len(adressen)
    # Die Anzahl, die der Shop selbst nennt - muss mit der Liste übereinstimmen.
    stand["anzahl_laut_shop"] = (daten.get("data") or {}).get("numberOfDevices")
    proben: dict = {"verworfen": [], "total_ok": 0, "total_fehlt": 0}
    stand["proben"] = proben
    out: list[tuple[Buendel, str]] = []
    for url in adressen:
        vid = url.split("/virtualItem/")[1].split("?")[0]
        modell = namen.get(vid, "")
        try:
            status, text = hole(url, kopfzeilen=kopfzeilen)
        except Exception as exc:  # noqa: BLE001 - ein Geraet darf den Lauf nicht stoppen
            lauf.luecke(f"{modell or vid}: Detailabruf gescheitert ({type(exc).__name__})")
            continue
        if not 200 <= status < 300:
            lauf.luecke(f"{modell or vid}: Detailabruf HTTP {status}")
            continue
        stand["modelle_gelesen"] += 1
        try:
            knoten = json.loads(text).get("data") or {}
            hubpage = str(vodafone._pfad(knoten, "hubpage", "href") or "").strip()
            if hubpage.startswith("/"):
                hubpage = "https://www.vodafone.de" + hubpage
            stand["hubpages"][modell or vid] = hubpage
        except ValueError:
            pass
        roh = vodafone.lies_buendel(text, url)
        if not roh:
            lauf.luecke(f"{modell or vid}: keine Buendel in Detailantwort")
            continue
        try:
            gesetzt = vodafone.loese_tarifnamen(hole, kopfzeilen, roh, proben)
        except Exception as exc:  # noqa: BLE001 - Vorschau bleibt, Lauf geht weiter
            lauf.luecke(f"{modell or vid}: Tarifnamen nicht geloest ({type(exc).__name__})")
            gesetzt = 0
        log.warning(
            "Vodafone %s: %d Saetze mit Tarifnamen versehen",
            modell or vid,
            gesetzt,
        )
        for zeile in roh:
            if not str(zeile.get("tarif_name") or "").strip():
                lauf.luecke("Vorschau ohne Tarifname (Tarifschnittstelle ohne Treffer)")
                continue
            buendel = buendel_aus_zeile("Vodafone", zeile)
            if buendel is not None:
                geraet = str(zeile.get("strukturierter_name") or modell or "").strip()
                out.append((buendel, geraet))
    return out


def zweite_liste(http_cfg: dict, quellen: dict, stand: dict, lauf: Lauf) -> dict:
    """Die Sitemap aus Vodafones robots.txt gegen die Geräteliste.

    Die Sitemap führt Geräteseiten (`/privat/handys/...`); die Geräteliste
    führt Modelle mit ihren Hubpages. Geprüft wird: Jede Hubpage der Liste,
    die unter `/privat/handys/` liegt, steht in der Sitemap - und jede
    Handys-Seite der Sitemap hat ein Modell in der Liste (Landing-Seiten
    wie `neue-iphones` ausgenommen, sie sind keine Geräte). Uhren, Tablets
    und GigaCube stehen nicht unter `/privat/handys/` und gehören nicht in
    diesen Abgleich. Scheitert der Abruf, ist die zweite Liste offen, nicht
    behauptet.
    """
    ergebnis: dict = {"quelle": SITEMAP_URL, "stand": HEUTE}
    try:
        hole = gebremstes_loch(http_cfg, quellen["Vodafone"], lauf)
        status, text = hole(SITEMAP_URL)
    except Exception as exc:  # noqa: BLE001 - zweite Liste ist offen, kein Abbruch
        ergebnis["status"] = "nicht lesbar"
        ergebnis["grund"] = f"{type(exc).__name__}: {exc}"
        return ergebnis
    if not 200 <= status < 300:
        ergebnis["status"] = "nicht lesbar"
        ergebnis["grund"] = f"HTTP {status}"
        return ergebnis
    adressen = re.findall(r"<loc>([^<]+)</loc>", text or "")
    handys = sorted({u.strip() for u in adressen if "/privat/handys/" in u})
    hubpages = dict(stand.get("hubpages") or {})
    handys_menge = set(handys)
    fehlt = sorted(
        modell
        for modell, seite in hubpages.items()
        if "/privat/handys/" in (seite or "") and seite not in handys_menge
    )
    hub_menge = {seite for seite in hubpages.values() if seite}
    landing = {"https://www.vodafone.de/privat/handys/neue-iphones.html",
               "https://www.vodafone.de/privat/handys/iphone-duo.html"}
    extra = sorted(u for u in handys if u not in hub_menge and u not in landing)
    ergebnis.update(
        {
            "status": "gelesen",
            "handys_seiten": len(handys),
            "modelle_mit_handys_seite": sum(
                1 for seite in hubpages.values() if "/privat/handys/" in (seite or "")
            ),
            "modelle_fehlen_in_sitemap": fehlt,
            "sitemap_seiten_ohne_listeneintrag": extra,
            "stuetzung": (
                "Die Sitemap stützt das Soll: jede Handys-Seite der Liste "
                "steht in der Sitemap, keine Handys-Seite fehlt."
                if not fehlt and not extra
                else "Abweichung - siehe modelle_fehlen_in_sitemap und "
                "sitemap_seiten_ohne_listeneintrag."
            ),
        }
    )
    return ergebnis


def _schluessel(zeile: dict) -> tuple:
    """Der Schlüssel einer Zeile für den Vergleich mit dem Vortag. Alles als
    Text: die neue Tabelle trägt Zahlen (laufzeit_monate 24), die alte CSV
    liest sie als Text ("24") - ohne Angleichung wäre jede Zeile neu."""
    return tuple(
        str(zeile.get(feld, "") or "")
        for feld in (
            "geraet",
            "speicher_gb",
            "farbe",
            "tarif_name",
            "kundengruppe",
            "zahlweise",
            "laufzeit_monate",
        )
    )


def veraenderungen_gegen_vortag(neu: list[dict]) -> dict:
    """Was sich gegen die CSV von gestern verändert hat: verschwundene und neue
    Zeilen, gleiche Zeilen mit anderer Summe. Der Shop kann eine Variante
    streichen (Pixel 10a 256 GB am 08.12.2026) - das steht hier benannt, statt
    dass die Zeilenzahl still sinkt. Keine alte CSV: keine Aussage."""
    alt_pfad = AUSGABE / "vodafone.csv"
    if not alt_pfad.exists():
        return {"status": "keine alte CSV"}
    with open(alt_pfad, encoding="utf-8") as f:
        alt = list(csv.DictReader(f))
    alt_schluessel = {_schluessel(z) for z in alt}
    neu_schluessel = {_schluessel(z) for z in neu}
    # Die alte CSV liest Summen als Text, die neue Tabelle trägt Zahlen.
    alt_summe = {_schluessel(z): str(z.get("gesamtkosten_eur")) for z in alt}
    neu_summe = {_schluessel(z): str(z.get("gesamtkosten_eur")) for z in neu}
    return {
        "status": "verglichen",
        "zeilen_gestern": len(alt),
        "verschwunden": sorted(
            " / ".join(str(t) for t in k if str(t)) for k in alt_schluessel - neu_schluessel
        ),
        "neu": sorted(
            " / ".join(str(t) for t in k if str(t)) for k in neu_schluessel - alt_schluessel
        ),
        "gleiche_zeile_andere_summe": sorted(
            " / ".join(str(t) for t in k if str(t))
            for k in alt_schluessel & neu_schluessel
            if alt_summe.get(k) != neu_summe.get(k)
        ),
    }


def main() -> int:
    http_cfg = lade_http_cfg()
    quellen = lade_quellen()
    lauf = Lauf("Vodafone")
    stand = {
        "modelle_in_liste": 0,
        "modelle_gelesen": 0,
        "anzahl_laut_shop": None,
        "hubpages": {},
        "geraeteliste": [],
        "proben": {"verworfen": [], "total_ok": 0, "total_fehlt": 0},
    }
    try:
        paare = vodafone_lauf(http_cfg, quellen, lauf, stand)
    except GeraeteAbrufFehler as exc:
        lauf.fehler.append(str(exc))
        paare = []
    except Exception as exc:  # noqa: BLE001 - Grund nennen, trotzdem schreiben
        lauf.fehler.append(f"{type(exc).__name__}: {exc}")
        paare = []
    zeilen = [zeile_fuer_tabelle(b, g, lauf) for b, g in paare]
    mit_summe = sum(1 for z in zeilen if z["gesamtkosten_eur"] is not None)
    veraenderungen = veraenderungen_gegen_vortag(zeilen)
    with open(AUSGABE / "vodafone.csv", "w", newline="", encoding="utf-8") as f:
        schreiber = csv.DictWriter(f, fieldnames=SPALTEN)
        schreiber.writeheader()
        schreiber.writerows(zeilen)
    # Verworfene Sätze (Tor Regel 4: kein Sprung ohne Grund) - gruppiert nach
    # Grund, mit je bis zu drei Beispiel-Modellen.
    proben = stand.get("proben") or {}
    verworfen: dict[str, dict] = {}
    for eintrag in proben.get("verworfen") or []:
        grund = str(eintrag.get("grund") or "unbekannt")
        gruppe = verworfen.setdefault(grund, {"anzahl": 0, "modelle": []})
        gruppe["anzahl"] += 1
        modell = str(eintrag.get("modell") or "")
        if modell and modell not in gruppe["modelle"] and len(gruppe["modelle"]) < 3:
            gruppe["modelle"].append(modell)
    for grund, gruppe in verworfen.items():
        for _ in range(gruppe["anzahl"]):
            lauf.luecke(f"Verworfen: {grund}")
    zweite = zweite_liste(http_cfg, quellen, stand, lauf)
    soll = stand["modelle_in_liste"]
    watch = [z for z in zeilen if z["geraet"] == "Apple Watch SE 3"]
    young = sum(
        1 for z in zeilen if (z["kundengruppe"] or "").strip().lower() == "young"
    )
    bericht = {
        "anbieter": "Vodafone",
        "modelle_soll": soll,
        "anzahl_laut_shop": stand.get("anzahl_laut_shop"),
        "geraeteliste": {
            "stand": HEUTE,
            "anzahl_laut_shop": stand.get("anzahl_laut_shop"),
            "modelle": stand.get("geraeteliste") or [],
        },
        "zaehlbasis": (
            f"{stand['modelle_gelesen']} von {soll} aus der Geräteliste "
            f"(api.vodafone.de), Stand {HEUTE}"
        ),
        "modelle_gelesen": stand["modelle_gelesen"],
        "zeilen": len(zeilen),
        "zeilen_mit_gesamtkosten": mit_summe,
        "young_zeilen": young,
        "veraenderungen_gegen_vortag": veraenderungen,
        "luecken": lauf.luecken,
        "verworfen": verworfen,
        "shop_summen_proben": {
            "monatssumme_totalMonthlyRatePrice": (
                "Je Satz geprüft (Tarif + Geräterate == totalMonthlyRatePrice, "
                "in _buendelsatz_aus_komposition); geht sie nicht auf, gibt "
                "es keinen Satz."
            ),
            "geraete_gesamtbetrag_total_geprueft": proben.get("total_ok", 0),
            "geraete_gesamtbetrag_total_nicht_genannt": proben.get("total_fehlt", 0),
            "geraete_gesamtbetrag_total_fehlgeschlagen": sum(
                gruppe["anzahl"]
                for grund, gruppe in verworfen.items()
                if "Gesamtbetrag" in grund
            ),
        },
        "zweite_liste": zweite,
        "watch_se_3": {
            "status": "behoben",
            "grund": (
                "Smart Tech M: Tarif 5,99 €/Monat, Rabatt −14,99 €/Monat "
                "(3 Monate) - die rabattierte Tarifphase stand in den Daten "
                "als −9,00 €, ein negativer Preis. Jetzt: Preis 0,00 € in "
                "Monat 1-3, der Rest (9,00 €/Monat) mindert die Geräterate "
                "(Entlastung, getrennt geführt), der Rabatt steht als eigene "
                "Aktion daneben (eingerechnet: ja). Die Rate wird 21 von 24 "
                "Monaten gezahlt; alle Preise sind die vom Shop genannten, "
                "kein Preis ist negativ. Summe je Zeile 424,67 € "
                "(99,90 € + 21 × 14,99 € + 9,98 € Versand), die Monatssummen "
                "des Shops gehen auf (0,00 € Monat 1-3, 14,99 € Monat 4-24). "
                "Die Tarifoption kostet laut Produktseite 5,99 €/Monat "
                "(www.vodafone.de/privat/smartwatches/apple-watch-se-3.html, "
                "08.12.2026), die Watch wird über 24 Monate finanziert."
            ),
            "zeilen": len(watch),
            "gesamtkosten_je_zeile": sorted(
                {str(z["gesamtkosten_eur"]) for z in watch}
            ),
        },
        "http_400": {
            "status": "nicht reproduzierbar",
            "grund": (
                "Fairphone 6 / FamilyCard L, Xiaomi 17T / Mobil XL und "
                "Fairphone 6 / GigaMobil Young M: Der Detailabruf soll mit "
                "HTTP 400 gescheitert sein. Am 08.12.2026 antwortet der "
                "Detailabruf für alle drei Geräte in beiden Kanälen "
                "(Online.Consumer, Online.Young) mit HTTP 200, der "
                "Tarifabruf ebenfalls; die Sätze lassen sich bauen und "
                "stimmen mit der Tabelle überein (Nachprüfung vor dem Lauf, "
                "siehe Bericht an den Koordinator). Der 400 war "
                "vorübergehend oder lag am Abrufzeitpunkt - kein belegter "
                "Dauerfehler, keine benannte Lücke nötig."
            ),
        },
        "tarifschritt": {
            "status": "offen - braucht einen Browser",
            "grund": (
                "Die Geräteseite zeigt keine Tarifpreise ('Noch keinen Tarif "
                "ausgewählt'), sie kommen erst im Schritt 'Zur Tarifauswahl'. "
                "Die Seite ruft dafür dieselbe Tarifschnittstelle auf wie "
                "der Sammel-Abruf (glados/v2/tariff/v2/hardware, Beleg: "
                "vodafone_sicht, Skriptbündel device-details.bundle.js) - "
                "der Sammel-Abruf liefert alle Tarifpreise, die der "
                "Tarifschritt zeigen kann, gefiltert nach dem, was die Seite "
                "ausblendet (Mobil M/L, Young 140/141, XS/S ohne 36 Raten). "
                "Die Stichprobe 'Tarifpreise im Tarifschritt gegen die "
                "Tabelle' braucht einen echten Browser (Klick auf 'Zur "
                "Tarifauswahl') und ist mit einem reinen Abruf nicht zu "
                "machen - offen, bis ein Browser-Agent sie durchführt."
            ),
        },
        "fehler": lauf.fehler,
    }
    with open(AUSGABE / "vodafone.json", "w", encoding="utf-8") as f:
        json.dump(bericht, f, ensure_ascii=False, indent=2)
    print(
        f"Vodafone: {stand['modelle_gelesen']} von {soll} Modellen gelesen "
        f"({stand['modelle_in_liste']} in der Liste), {len(zeilen)} Zeilen, "
        f"{mit_summe} mit Gesamtkosten, {lauf.abrufe} Abrufe"
    )
    if lauf.fehler:
        print("Fehler: " + "; ".join(lauf.fehler))
    print(f"geschrieben: {AUSGABE / 'vodafone.csv'} ({len(zeilen)} Zeilen)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
