"""Voll-Lauf o2: alle Geraete aus den Daten der Seiten.

Verallgemeinerung von `outputs/poc-daten/poc_iphone17.py` (dort nur das
iPhone 17) auf alle o2-Geraete. Katalog aus der einen Antwort von
/e-shop/rest/catalog/o2shop/privatkunden/ratenzahlung/default/
__not-specified__/__not-specified__/__not-specified__ (Accept:
application/vnd.commerce.message+json). Je Katalogbuendel vertieft
`o2.vertiefe_buendel` alle Speicher x Laufzeiten x Tarife;
`o2.fuehre_zusammen` legt Katalog und Vertiefung zusammen. Die
Gesamtkosten rechnet die vorhandene Funktion `tco_kosten.kosten_ueber()`;
Aktionen stehen daneben und werden nie in die Summe eingerechnet. Was
fehlt, steht als benannte Luecke in der Tabelle, nie als 0.

Anschlusspreis und Tarifpreis Monat 25-36 kommen nur, wo sie belegt sind:
der Anschlusspreis aus der Preiszusammenfassung der Antwort bzw. der
Fussnote der Tarifoption (`o2_anschluss`), der spaetere Tarifpreis aus den
Tarifphasen (`o2_phasen`: Ratenplan-Hinweis bzw. Zeile "ab dem 25. Monat").
Wo das nicht belegt ist, bleibt die benannte Luecke.

Abrufe: ehrliche Kennung, robots.txt und Besuchszeit ueber die
Abrufschleuse des Repos, kein Umgehen von Bot-Schutz (403/Captcha heisst
abbrechen und melden). Der Lauf schreibt nur nach
outputs/poc-daten/teile/, nie nach data/ oder site/.

Start im Repo-Wurzelverzeichnis:
    NO_PROXY=localhost,127.0.0.1 no_proxy=localhost,127.0.0.1 POC_CA_BUNDLE=/run/hatch/egress-tls/ca-bundle.pem ~/workspace/telco-radar/venv/bin/python outputs/poc-daten/teile/o2_lauf.py
"""

from __future__ import annotations

import csv
import json
import logging
import os
import re
import sys
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "src"))

import yaml  # noqa: E402

from telco_radar.collect.geraete.basis import GeraeteAbrufFehler, _gleich  # noqa: E402
from telco_radar.collect.http import SchutzAntwort  # noqa: E402
from telco_radar.geraete_abruf import hole_fabrik, hole_fuer_anbieter  # noqa: E402
from telco_radar.geraete_model import device_id, sku_id  # noqa: E402
from telco_radar.geraete_o2_anschluss import bestaetigt  # noqa: E402
from telco_radar.tarif_model import buendelphasen_aus  # noqa: E402
from telco_radar.tco_kosten import kosten_ueber  # noqa: E402
from telco_radar.tco_model import Buendel, aktionen_aus  # noqa: E402
from telco_radar.collect.geraete import o2  # noqa: E402
from telco_radar.collect.geraete.o2_referenz import modellname  # noqa: E402

# Nur auf dem Testrechner: Der Ausgangs-Proxy legt sein eigenes Zertifikat
# dazwischen. Die Umgebungsvariable nennt ein zusaetzliches Pruefbuendel
# (echte CAs plus Proxy-CA); ohne sie laeuft der Lauf mit dem
# certifi-Buendel des Repos. Es wird nichts abgeschaltet.
# Hinweis 08.12.2026: Das alte Buendel ~/workspace/telco-radar/ca-bundle.pem
# ist veraltet (Proxy-CA gewechselt, Abrufe damit schlagen mit TLS-Fehler
# fehl); zu nehmen ist das aktuelle Laufzeit-Buendel
# /run/hatch/egress-tls/ca-bundle.pem (steht in SSL_CERT_FILE).
if os.environ.get("POC_CA_BUNDLE"):
    from telco_radar.collect import http as http_mod

    _BUENDEL = os.environ["POC_CA_BUNDLE"]
    http_mod._ca_bundle = lambda: _BUENDEL  # noqa: SLF001 - nur PoC-Lauf

logging.basicConfig(level=logging.WARNING, format="%(levelname)s %(message)s")
log = logging.getLogger("o2_lauf")

HEUTE = datetime.now(timezone.utc).strftime("%Y-%m-%d")
AUSGABE = ROOT / "outputs" / "poc-daten" / "teile"
AUSGABE.mkdir(parents=True, exist_ok=True)

# Das Soll kommt aus dem Katalog selbst (Zahl der Modelle im frischen
# Abruf), nie aus einer festen Zahl - die alte Konstante 63 ist veraltet
# (Katalog 08.12.2026: 71 Modelle).

KATALOG_URL = (
    "https://www.o2online.de/e-shop/rest/catalog/o2shop/privatkunden"
    "/ratenzahlung/default/__not-specified__/__not-specified__"
    "/__not-specified__"
)
HWONLY_URL = KATALOG_URL + "?hwOnly=true"
SITEMAP_URL = "https://www.o2online.de/e-shop/sitemap.xml"
LISTEN_URLS = [
    "https://www.o2online.de/e-shop/",
    "https://www.o2online.de/e-shop/handys-ohne-vertrag",
]

# Die drei Tor-Zeilen (Regel 3, 08.12.2026): Geraet, Tarif, Speicher, Farbe;
# Ratenlaufzeit 36 - sie standen im Katalog-Neuabruf nicht bestaetigt.
# Geprueft wird jede an ihrer eigenen Seite (lies_konfiguration +
# _gemessen + bestaetigt), die Monats-Probe monthlyCharges und der
# Geraete-Gesamtbetrag aus dem Nur-Geraete-Katalog (hwOnly: dort ist
# totalPrice der reine Geraetepreis, im Buendel-Katalog dagegen die Summe
# aus Geraet + Tarif des Standardtarifs).
TOR_ZEILEN = [
    ("Apple iPhone 14", "O2 Mobile L Plus mit 150 GB+ (24 Mon.)", "128", "mitternacht"),
    ("Google Pixel 11 Pro", "O2 Mobile Unlimited L mit 300 MBit/s (24 Mon.)", "256", "canyon"),
    ("Xiaomi Redmi Note 17 Pro Max 5G", "O2 Mobile on Demand M mit 50 GB+ (24 Mon.)", "256", "cloud-5g"),
]

_KEIN_HANDY = ("ipad", "airpods", "watch", "buds", "tablet", "galaxy-tab",
                "macbook", "quest", "rayban", "xplora")

SPALTEN = [
    "anbieter", "geraet", "speicher_gb", "farbe", "sku_id", "tarif_name",
    "tarif_id", "netz", "kundengruppe", "zahlweise", "laufzeit_monate",
    "tarif_bindung_monate", "tarif_monatlich", "tarif_listenpreis",
    "tarif_phasen", "geraet_zuzahlung", "geraet_monatsrate", "anschlusspreis",
    "gesamtkosten_eur", "zeitraum_monate", "monatlich_schnitt_eur", "luecke",
    "aktionen", "quelle_url", "abgerufen_am",
]

_BUENDEL_RE = re.compile(r"\bmit\b", re.IGNORECASE)


def lade_quellen() -> dict:
    with open(ROOT / "config" / "geraete_quellen.yaml", encoding="utf-8") as f:
        return {a["name"]: a for a in yaml.safe_load(f)["anbieter"]}


def lade_http_cfg() -> dict:
    with open(ROOT / "config" / "settings.yaml", encoding="utf-8") as f:
        return yaml.safe_load(f).get("http", {})


def uhr() -> datetime:
    return datetime.now(timezone.utc)


def name_sauber(name: str) -> str:
    """Modellname mit einfachen Leerzeichen (der Katalog nutzt teils
    geschuetzte Leerzeichen)."""
    return " ".join(str(name or "").split())


class Lauf:
    """Zaehlt Abrufe und Luecken."""

    def __init__(self):
        self.abrufe = 0
        self.luecken: dict[str, int] = {}
        self.fehler: list[str] = []
        self.schutz_gesehen = False
        self.schutz_url = ""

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


def buendel_aus_zeile(zeile: dict, geraet: str) -> Buendel | None:
    """Eine Zeile des Lesers wird ein Buendel fuer die Rechnung."""
    try:
        geraet_id = device_id(geraet.split()[0], geraet)
        return Buendel(
            sku_id=sku_id(
                geraet_id, zeile.get("speicher_gb"), zeile.get("farbe") or None
            ),
            anbieter="o2",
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
        log.warning("Zeile verworfen (o2, %s): %s", geraet, exc)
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
    for grund in kosten.luecken:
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
    return ""


def ist_zubehoer(eintrag: dict) -> bool:
    """Geraet PLUS Zubehoer (derselbe Filter wie `o2.lies_buendel`):
    kein Geraet, sondern ein Buendel mit Zugabe - wird verworfen."""
    modell = modellname(eintrag) or ""
    angebot = str(eintrag.get("offerName") or "")
    return bool(_BUENDEL_RE.search(modell) or _BUENDEL_RE.search(angebot))


def hole_seite(hole, url: str) -> str:
    """Seitenabruf ohne die Katalog-Kopfzeile (Sitemap, Listen, Details).
    Eine Schutzantwort bricht die Pruefung ab, kein stilles Weiter."""
    try:
        antwort = hole(url)
    except SchutzAntwort as exc:
        raise GeraeteAbrufFehler(f"o2: Schutzantwort bei {url} ({exc})") from exc
    status, text = antwort
    if getattr(antwort, "schutz", False):
        raise GeraeteAbrufFehler(f"o2: Schutzantwort HTTP {status} bei {url}")
    if not 200 <= status < 300:
        raise GeraeteAbrufFehler(f"o2: HTTP {status} bei {url}", status=status)
    return text


def _norm_modell(name: str) -> str:
    """Modellname auf Vergleichsform: klein, ohne Speicher, ohne
    "erneuert"/"gebraucht"/"(B)", "Enterprise Edition" als "EE".

    Klammern werden aufgeloest, ihr Inhalt bleibt: "(4a)" gehoert zum
    Modellnamen ("Nothing Phone (4a)"), nur "(gebraucht)"/"(B)" sind
    Qualifizierer. "5G" und "+" werden angeglichen ("S25 FE 5G" ==
    "s25-fe", "S26+" == "s26-plus")."""
    n = str(name or "").lower().replace("-", " ")
    n = re.sub(r"\(gen\.?\s*(\d+)\)", r" \1", n)
    n = n.replace("(", " ").replace(")", " ")
    n = re.sub(r"\b(erneuert|gebraucht|b)\b", "", n)
    n = re.sub(r"\b\d+\s*gb\b", "", n)
    n = re.sub(r"\b5g\b", "", n)
    n = n.replace("+", " plus ")
    n = n.replace("enterprise edition", "ee")
    return " ".join(n.split())


def _sitemap_klassifizieren(urls: list, katalog_normen: set) -> tuple:
    """Die -details-Seiten der Sitemap gegen die Katalogmodelle.

    Liefert (handy_modelle, nur_sitemap, nur_katalog). `nur_sitemap` traegt
    je Slug den Grund: kein Handy (Tablet/Uhr/Kopfhoerer/Laptop/VR/Brille/
    Kindersmartwatch), Handy-mit-Zubehoer-Bundle oder Handy-Modell, das der
    Katalog nicht hat."""
    handy: set = set()
    nur_sitemap: list = []
    for u in urls:
        slug = u.rstrip("/").rsplit("/", 1)[-1][:-len("-details")]
        name = slug.replace("-", " ")
        if " mit " in f" {name} ":
            nur_sitemap.append({"slug": slug, "grund": "Handy mit Zubehoer-Bundle"})
            continue
        if any(k in slug for k in _KEIN_HANDY):
            nur_sitemap.append({
                "slug": slug,
                "grund": "kein Handy (Tablet/Uhr/Kopfhoerer/Laptop/VR/Brille/Kindersmartwatch)",
            })
            continue
        norm = _norm_modell(slug)
        handy.add(norm)
        if norm not in katalog_normen:
            nur_sitemap.append({
                "slug": slug,
                "grund": "Handy-Modell, das der Katalog nicht hat",
            })
    return len(handy), nur_sitemap, sorted(katalog_normen - handy)


def _json_ld_bloecke(text: str) -> list:
    out = []
    for m in re.finditer(
        r'<script[^>]*type="application/ld\+json"[^>]*>(.*?)</script>',
        text or "", re.S,
    ):
        try:
            out.append(json.loads(m.group(1)))
        except ValueError:
            continue
    return out


def _finde_tor_zeile(zeilen: list, geraet: str, tarif: str, speicher: str, farbe: str):
    """Die Tor-Zeile in der frischen Tabelle (Ratenlaufzeit 36)."""
    for z in zeilen:
        if (
            z.get("geraet") == geraet
            and z.get("tarif_name") == tarif
            and z.get("laufzeit_monate") == 36
            and str(z.get("speicher_gb")) == speicher
            and z.get("farbe") == farbe
        ):
            return z
    return None


def _hwonly_eintrag(eintraege: list, geraet: str, speicher: str, farbe: str):
    """Katalogeintrag derselben Variante im Nur-Geraete-Katalog (hwOnly):
    dort ist totalPrice der reine Geraetepreis."""
    for eintrag in eintraege or []:
        if not isinstance(eintrag, dict):
            continue
        if _norm_modell(modellname(eintrag) or "") != _norm_modell(geraet):
            continue
        angebot = str(eintrag.get("offerName") or "").lower()
        if f"{speicher}gb" not in angebot:
            continue
        if farbe and farbe.replace(" ", "-") not in angebot:
            continue
        return eintrag
    return None


def zweite_quellen_pruefung(hole, hole_text, zeilen: list, katalog_namen: set) -> dict:
    """Zweite Quellen gegen die frische Tabelle (08.12.2026).

    Sitemap gegen Katalog, JSON-LD (Product.offers auf Detailseiten,
    ItemList auf Listen-Seiten) und die drei Tor-Zeilen an ihren eigenen
    Seiten. Jede Teilpruefung nennt ihren Befund; ein Abruffehler macht
    die Teilpruefung zu "nicht_lesbar", nie zu einer behaupteten Zahl.
    Eine Schutzantwort bricht die Pruefung ab (Bot-Schutz nie umgehen).
    """
    ergebnis: dict = {"gemessen_am": HEUTE}
    # --- Sitemap gegen Katalog ---
    try:
        text = hole_seite(hole, SITEMAP_URL)
        urls = re.findall(r"<loc>([^<]+)</loc>", text or "")
        details = [u for u in urls if u.rstrip("/").endswith("-details")]
        katalog_normen = {_norm_modell(n) for n in katalog_namen}
        handy, nur_sitemap, nur_katalog = _sitemap_klassifizieren(details, katalog_normen)
        ergebnis["sitemap"] = {
            "status": "gelesen",
            "url": SITEMAP_URL,
            "adressen_gesamt": len(urls),
            "details_seiten": len(details),
            "handy_modelle": handy,
            "katalog_modelle": len(katalog_normen),
            "nur_sitemap": nur_sitemap,
            "nur_katalog": nur_katalog,
        }
    except GeraeteAbrufFehler as exc:
        ergebnis["sitemap"] = {"status": "nicht_lesbar", "grund": str(exc)}
    # --- Nur-Geraete-Katalog (hwOnly) einmal fuer die Tor-Zeilen ---
    hw_eintraege: list = []
    try:
        hw_eintraege = json.loads(hole_text(HWONLY_URL)).get("hardware") or []
    except (GeraeteAbrufFehler, SchutzAntwort, ValueError) as exc:
        ergebnis["hwonly_katalog"] = {"status": "nicht_lesbar", "grund": str(exc)}
    # --- JSON-LD auf Listen-Seiten ---
    listen = []
    for url in LISTEN_URLS:
        try:
            text = hole_seite(hole, url)
        except GeraeteAbrufFehler as exc:
            listen.append({"url": url, "status": "nicht_lesbar", "grund": str(exc)})
            continue
        bloecke = _json_ld_bloecke(text)
        itemlist = [b for b in bloecke if isinstance(b, dict) and b.get("@type") == "ItemList"]
        elemente = sum(len(b.get("itemListElement") or []) for b in itemlist)
        listen.append({
            "url": url,
            "status": "gelesen",
            "ld_json_bloecke": len(bloecke),
            "itemlist_bloecke": len(itemlist),
            "itemlist_elemente": elemente,
            "hinweis": (
                "kein JSON-LD auf der Seite - keine zweite Quelle hier"
                if not bloecke else
                f"ItemList mit {elemente} Elementen (nur Geraetepreise, keine Tarif-/Raten-Matrix)"
                if itemlist else
                "JSON-LD ohne ItemList"
            ),
        })
    ergebnis["json_ld_listen"] = listen
    # --- Die drei Tor-Zeilen: eigene Seite + JSON-LD + hwOnly-Geratetotal ---
    tor_zeilen = []
    for geraet, tarif, speicher, farbe in TOR_ZEILEN:
        eintrag: dict = {"geraet": geraet, "tarif_name": tarif}
        zeile = _finde_tor_zeile(zeilen, geraet, tarif, speicher, farbe)
        if zeile is None:
            eintrag["status"] = "zeile_nicht_in_tabelle"
            tor_zeilen.append(eintrag)
            continue
        eintrag["zeile"] = {
            "speicher_gb": zeile.get("speicher_gb"),
            "farbe": zeile.get("farbe"),
            "geraet_zuzahlung": zeile.get("geraet_zuzahlung"),
            "geraet_monatsrate": zeile.get("geraet_monatsrate"),
            "tarif_monatlich": zeile.get("tarif_monatlich"),
            "anschlusspreis": zeile.get("anschlusspreis"),
            "gesamtkosten_eur": zeile.get("gesamtkosten_eur"),
        }
        try:
            text = hole_seite(hole, zeile.get("quelle_url") or "")
        except GeraeteAbrufFehler as exc:
            eintrag["status"] = "seite_nicht_lesbar"
            eintrag["grund"] = str(exc)
            tor_zeilen.append(eintrag)
            continue
        # JSON-LD der Detailseite: nur die Anzahlung, kein Buendelpreis.
        ld_preis = None
        for block in _json_ld_bloecke(text):
            offers = (block or {}).get("offers") or {}
            if isinstance(offers, dict) and offers.get("price") is not None:
                ld_preis = offers.get("price")
        eintrag["json_ld_preis"] = ld_preis
        try:
            pv = o2.lies_konfiguration(text)
            gemessen = o2._gemessen(pv)
        except GeraeteAbrufFehler as exc:
            eintrag["status"] = "seite_ohne_konfiguration"
            eintrag["grund"] = str(exc)
            tor_zeilen.append(eintrag)
            continue
        if gemessen is None:
            eintrag["status"] = "seite_nennt_kein_angebot"
            tor_zeilen.append(eintrag)
            continue
        kandidat = SimpleNamespace(
            tarif_id=str(zeile.get("tarif_id") or ""),
            laufzeit_monate=int(zeile.get("laufzeit_monate") or 0) or None,
            geraet_monatsrate=zeile.get("geraet_monatsrate"),
            geraet_zuzahlung=zeile.get("geraet_zuzahlung"),
            tarif_monatlich=zeile.get("tarif_monatlich"),
        )
        eintrag["seite_bestaetigt"] = bestaetigt(kandidat, gemessen)
        eintrag["gemessen"] = {
            "rate": gemessen.get("rate"),
            "tarif_rate": gemessen.get("tarif_rate"),
            "anzahlung": gemessen.get("anzahlung"),
            "anschluss": gemessen.get("anschluss"),
            "summe": gemessen.get("summe"),
        }
        # Monats-Probe: Geraterate + Tarifrate == monthlyCharges.
        summe = None
        for option in (pv.get("tariff") or {}).get("tariffOptions") or []:
            if isinstance(option, dict) and option.get("selected"):
                summe = option.get("monthlyCharges")
                break
        eintrag["monats_probe"] = {
            "monthlyCharges": summe,
            "rate_plus_tarif": round(
                (gemessen.get("rate") or 0) + (gemessen.get("tarif_rate") or 0), 2
            ),
            "geht_auf": bool(
                summe is not None
                and _gleich(summe, (gemessen.get("rate") or 0) + (gemessen.get("tarif_rate") or 0))
            ),
        }
        # Geraete-Gesamtbetrag aus dem hwOnly-Katalog (reiner Geraetepreis).
        hw = _hwonly_eintrag(hw_eintraege, geraet, speicher, farbe)
        if hw is None:
            eintrag["geraete_total"] = {"status": "kein_hwonly_eintrag"}
        else:
            preis = hw.get("price") or {}
            total = preis.get("totalPrice")
            einmalig = preis.get("oneTimePrice")
            monatlich = preis.get("monthlyPrice")
            treffer = re.search(r"(\d+)x", str(hw.get("offerName") or ""))
            n = int(treffer.group(1)) if treffer else None
            probe_ok = bool(
                n is not None and total is not None
                and einmalig is not None and monatlich is not None
                and _gleich(float(einmalig) + n * float(monatlich), float(total))
            )
            tabelle_total = round(
                (zeile.get("geraet_zuzahlung") or 0)
                + 36 * (zeile.get("geraet_monatsrate") or 0), 2
            )
            eintrag["geraete_total"] = {
                "shop_hwonly_totalPrice": total,
                "shop_probe_einmalig_plus_n_x_rate": probe_ok,
                "tabelle_anzahlung_plus_36_x_rate": tabelle_total,
                "stimmt": bool(
                    total is not None and _gleich(float(total), tabelle_total)
                ),
            }
        eintrag["status"] = (
            "bestaetigt"
            if eintrag.get("seite_bestaetigt")
            and eintrag["monats_probe"]["geht_auf"]
            and eintrag.get("geraete_total", {}).get("stimmt")
            else "widerspruch"
        )
        tor_zeilen.append(eintrag)
    ergebnis["tor_zeilen"] = tor_zeilen
    return ergebnis


def main() -> int:
    http_cfg = lade_http_cfg()
    quellen = lade_quellen()
    lauf = Lauf()
    hole = gebremstes_loch(http_cfg, quellen["o2"], lauf)

    def hole_text(url: str) -> str:
        """Textabruf mit der Katalog-Kopfzeile. Eine Schutzantwort
        (403/Captcha) bricht den Lauf ab: `weiter()` sieht das Merkmal
        und die Vertiefung hoert nach der laufenden Zeile auf."""
        antwort = hole(url, kopfzeilen={"Accept": "application/vnd.commerce.message+json"})
        status, text = antwort
        if getattr(antwort, "schutz", False):
            lauf.schutz_gesehen = True
            lauf.schutz_url = url
            raise GeraeteAbrufFehler(f"o2: Schutzantwort HTTP {status} bei {url}")
        if not 200 <= status < 300:
            raise GeraeteAbrufFehler(f"o2: HTTP {status} bei {url}", status=status)
        if lauf.abrufe % 100 == 0:
            print(f"o2: {lauf.abrufe} Abrufe ...", flush=True)
        return text

    try:
        katalog_text = hole_text(KATALOG_URL)
    except GeraeteAbrufFehler as exc:
        lauf.fehler.append(str(exc))
        _schreibe([], lauf, 0, 0)
        print(f"o2: Katalog nicht lesbar - {exc}")
        return 0
    try:
        daten = json.loads(katalog_text)
    except (json.JSONDecodeError, ValueError) as exc:
        lauf.fehler.append(f"o2-Katalog unlesbar: {exc}")
        _schreibe([], lauf, 0, 0)
        print(f"o2: Katalog unlesbar - {exc}")
        return 0
    eintraege = daten.get("hardware") or []
    print(f"o2: Katalog gelesen, {len(eintraege)} Eintraege", flush=True)

    modelle_im_katalog: set[str] = set()
    preissprung: set[str] = set()
    for h in eintraege:
        if not isinstance(h, dict) or ist_zubehoer(h):
            continue
        modell = name_sauber(modellname(h))
        if not modell:
            continue
        modelle_im_katalog.add(modell)
        preis = h.get("price") or {}
        if preis.get("nextMonthlyPrices"):
            preissprung.add(modell)
    # Soll aus dem Katalog selbst, nie aus einer festen Zahl.
    soll = len(modelle_im_katalog)
    print(
        f"o2: {soll} Geraete im Katalog (Soll)",
        flush=True,
    )

    try:
        basis = o2.lies_buendel(katalog_text, KATALOG_URL)
    except GeraeteAbrufFehler as exc:
        lauf.fehler.append(str(exc))
        _schreibe([], lauf, 0, len(modelle_im_katalog))
        print(f"o2: Katalog enthaelt keine Buendel - {exc}")
        return 0
    print(f"o2: {len(basis)} Buendelsaetze, Vertiefung startet ...", flush=True)

    zaehler: dict = {}
    try:
        tief = o2.vertiefe_buendel(
            hole_text, basis, weiter=lambda: not lauf.schutz_gesehen, zaehler=zaehler
        )
    except GeraeteAbrufFehler as exc:
        lauf.fehler.append(str(exc))
        tief = []
    except Exception as exc:  # noqa: BLE001 - Grund nennen, weiter mit Katalog
        lauf.fehler.append(f"{type(exc).__name__}: {exc}")
        tief = []
    if lauf.schutz_gesehen:
        lauf.fehler.append(
            f"Schutzantwort bei {lauf.schutz_url} - Abrufe abgebrochen, "
            "es steht nur, was bis dahin gelesen war"
        )
    print(
        f"o2: Vertiefung fertig, {lauf.abrufe} Abrufe, "
        f"Zaehler: {{k: v for k, v in zaehler.items() "
        f"if not k.endswith('ausgaenge') "
        f"and k != 'varianten_je_modell'}}",
        flush=True,
    )
    alle = o2.fuehre_zusammen(basis, tief)

    alle_zeilen: list[dict] = []
    modelle_gelesen: set[str] = set()
    modelle_mit_basis: set[str] = set()
    for zeile in alle:
        geraet = name_sauber(zeile.get("strukturierter_name") or "")
        if not geraet:
            continue
        modelle_mit_basis.add(geraet)
        buendel = buendel_aus_zeile(zeile, geraet)
        if buendel is None:
            # Kein stilles Verwerfen: Die Kombination steht als
            # Ausgang im Bericht (keine_zeilen = Leserlücke).
            zaehler.setdefault("ausgaenge", []).append({
                "geraet": geraet,
                "tarif_name": str(zeile.get("tarif_name") or ""),
                "kundengruppe": zeile.get("kundengruppe") or "Standard",
                "speicher_gb": zeile.get("speicher_gb"),
                "farbe": str(zeile.get("farbe") or ""),
                "zahlweise": f"Raten {zeile.get('laufzeit_monate')} "
                             "Monate",
                "laufzeit_monate": zeile.get("laufzeit_monate"),
                "ausgang": "keine_zeilen",
                "grund": "Bündelsatz verworfen (Bündel ungültig)",
                "url": str(zeile.get("url") or ""),
            })
            continue
        modelle_gelesen.add(geraet)
        alle_zeilen.append(zeile_fuer_tabelle(buendel, geraet, lauf))

    for modell in sorted(modelle_mit_basis - modelle_gelesen):
        lauf.fehler.append(f"{modell}: Zeilen verworfen (Buendel ungueltig)")

    # Katalogmodelle ohne eine einzige Zeile: Der Katalog fuehrt sie, aber
    # kein bestellbares Buendel ist lesbar - benannte Luecke
    # "nicht lieferbar". Belegter Mechanismus bei den Betroffenen (Stand
    # 08.12.2026): Der Tarifpreis steigt ab Monat 25
    # (`nextMonthlyPrices`), deshalb geht die Ratenprobe des Lesers nicht
    # auf und der Eintrag faellt schon im Katalog raus.
    ohne_zeile = sorted(modelle_im_katalog - modelle_gelesen)
    ohne_zeile_info = [
        {
            "modell": modell,
            "preissprung_ab_monat_25": modell in preissprung,
            # Im Katalog geführt, aber kein lesbares Bündel: Das
            # belegt keinen Wegfall, also keine_zeilen, nicht
            # kein_angebot.
            "ausgang": "keine_zeilen",
            "grund": "im Katalog geführt, aber kein bestellbares "
                     "Bündel lesbar",
        }
        for modell in ohne_zeile
    ]
    for info in ohne_zeile_info:
        zaehler.setdefault("ausgaenge", []).append({
            "geraet": info["modell"],
            "ausgang": info["ausgang"],
            "grund": info["grund"],
        })
    for modell in ohne_zeile:
        lauf.luecke("nicht lieferbar")
    if ohne_zeile:
        mit_sprung = [m for m in ohne_zeile if m in preissprung]
        print(
            f"o2: ohne Zeile: {', '.join(ohne_zeile)} "
            f"(davon mit Preissprung ab Monat 25: {len(mit_sprung)})",
            flush=True,
        )

    mit_summe = sum(1 for z in alle_zeilen if z["gesamtkosten_eur"] is not None)
    # Zweite Quellen (Sitemap, JSON-LD, drei Tor-Zeilen) - nur wenn der
    # Lauf nicht schon an einer Schutzantwort abgebrochen ist.
    pruefungen = None
    if not lauf.schutz_gesehen:
        try:
            pruefungen = zweite_quellen_pruefung(
                hole, hole_text, alle_zeilen, modelle_im_katalog
            )
        except (GeraeteAbrufFehler, SchutzAntwort) as exc:
            lauf.fehler.append(f"zweite Quellen nicht geprueft: {exc}")
            pruefungen = {"status": "abgebrochen", "grund": str(exc)}
    _schreibe(
        alle_zeilen, lauf, len(modelle_gelesen), mit_summe,
        soll=soll, zaehler=zaehler, ohne_zeile=ohne_zeile_info,
        pruefungen=pruefungen,
        modelle_liste=sorted(modelle_im_katalog),
    )
    print(
        f"o2: {len(modelle_gelesen)} von {soll} Modellen gelesen, "
        f"{len(alle_zeilen)} Zeilen, {mit_summe} mit Gesamtkosten, "
        f"{lauf.abrufe} Abrufe"
    )
    print(f"geschrieben: {AUSGABE / 'o2.csv'} ({len(alle_zeilen)} Zeilen)")
    return 0


def _schreibe(
    zeilen: list[dict],
    lauf: Lauf,
    gelesen: int,
    mit_summe: int,
    soll: int = 0,
    zaehler: dict | None = None,
    ohne_zeile: list | None = None,
    pruefungen: dict | None = None,
    modelle_liste: list | None = None,
) -> None:
    with open(AUSGABE / "o2.csv", "w", newline="", encoding="utf-8") as f:
        schreiber = csv.DictWriter(f, fieldnames=SPALTEN)
        schreiber.writeheader()
        schreiber.writerows(zeilen)
    # Young-Zähler aus der Vertiefung (o2.vertiefe_buendel / o2_young):
    # Wie viele Geräte trugen einen Young-Link, wie viele Young-Zeilen,
    # ob die Zeitreserve reichte - ohne sie ist nicht belegbar, ob o2
    # kein Young mit Gerät anbietet oder der Lauf ausfiel.
    young = {
        k[len("young_"):]: v
        for k, v in (zaehler or {}).items()
        if k.startswith("young_") and k != "young_ausgaenge"
    }
    # Strukturierte Ausgänge je Kombination (Standard + Young) und
    # die Vertiefungszähler: Bis Lauf #12 standen die Zähler nur auf
    # stdout und eine verworfene Einzelzeile war nicht zuzuordnen.
    ausgaenge = list((zaehler or {}).get("ausgaenge") or []) + list(
        (zaehler or {}).get("young_ausgaenge") or [])
    vertiefung = {
        k: v for k, v in (zaehler or {}).items()
        if not k.startswith("young_")
        and k not in ("ausgaenge", "varianten_je_modell")
    }
    bericht = {
        "anbieter": "o2",
        "modelle_soll": soll,
        "modelle_gelesen": gelesen,
        "zaehlbasis": (
            f"{gelesen} von {soll} aus dem Katalog, Stand {HEUTE}"
            if soll else ""
        ),
        "zeilen": len(zeilen),
        "zeilen_mit_gesamtkosten": mit_summe,
        "luecken": dict(lauf.luecken),
        "fehler": list(lauf.fehler),
        "modelle_ohne_zeile": ohne_zeile or [],
        "modelle_liste": modelle_liste or [],
        "ausgaenge": ausgaenge,
        "varianten_je_modell": list(
            (zaehler or {}).get("varianten_je_modell") or []),
        "vertiefung": vertiefung,
        "young": young,
    }
    if pruefungen is not None:
        bericht["pruefungen"] = pruefungen
    with open(AUSGABE / "o2.json", "w", encoding="utf-8") as f:
        json.dump(bericht, f, ensure_ascii=False, indent=2)


if __name__ == "__main__":
    raise SystemExit(main())
