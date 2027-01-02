"""Voll-Lauf congstar: alle Geraete aus den Daten der Seiten.

Geraeteliste aus der Sitemap
https://www.congstar.de/sitemap.xml - nur Adressen, die auf
/geraete/<hersteller>/<modell>/ zeigen. Je Geraeteseite liest
`congstar.lies_buendel` die Tarifmatrix (Allnet Flat XS/S/M/L, je mit
Flex; kein XL-Tarif). Die Gesamtkosten rechnet die vorhandene Funktion
`tco_kosten.kosten_ueber()`; Aktionen stehen daneben und werden nie in
die Summe eingerechnet. Was fehlt, steht als benannte Luecke in der
Tabelle, nie als 0.

Einmalzahlung mit Tarif steht als Feld `einmalzahlung_mit_tarif` an jeder
Zeile (der tarifabhaengige Einmalpreis aus derselben Preisliste), geht
aber NICHT in die Rechnung ein - kein Zeitraum ohne Raten, Entscheidung
Antonio, offen. Sie steht als benannte Luecke im Bericht.

Abrufe: ehrliche Kennung, robots.txt und Besuchszeit ueber die
Abrufschleuse des Repos, kein Umgehen von Bot-Schutz (403/Captcha heisst
abbrechen und melden). Der Lauf schreibt nur nach
outputs/poc-daten/teile/, nie nach data/ oder site/.

Start: python -m telco_radar.preise.congstar
"""

from __future__ import annotations

import csv
import json
import logging
import re
import xml.etree.ElementTree as ET

from telco_radar.collect.geraete import congstar  # noqa: E402
from telco_radar.collect.geraete.basis import GeraeteAbrufFehler  # noqa: E402
from telco_radar.tco_model import Buendel  # noqa: E402

from .lesen import (
    SPALTEN,
    TEILE,
    Lauf,
    buendel_aus_zeile,
    gebremstes_loch,
    lade_http_cfg,
    lade_quellen,
    tabellenzeile,
)

logging.basicConfig(level=logging.WARNING, format="%(levelname)s %(message)s")
log = logging.getLogger("congstar_lauf")


SITEMAP_URL = "https://www.congstar.de/sitemap.xml"
# Zaehlbasis aus dem Gegencheck 07.12.2026.
MODELLE_SOLL = 33

SPALTEN_CONGSTAR = [*SPALTEN, "geraet_gesamtbetrag", "einmalzahlung_mit_tarif"]

GERAET_URL_RE = re.compile(r"^https://www\.congstar\.de/geraete/[^/]+/[^/]+/$")
# Kein Telefon, nur Zubehoer oder andere Geraeteklassen - wie in
# config/geraete_quellen.yaml (congstar, einstiege, ohne_pfadmuster),
# an die heutige Sitemapform angepasst: "-ipad-" statt "/apple-ipad-"
# (es gibt auch "apple-85-ipad-mini-..."), "-buds" fuer die Galaxy Buds.
AUSSCHLUSS = ("-watch-", "/airpods-", "-ipad-", "-galaxy-tab-", "-buds", "/anio/", "/xplora/")
# Grund je Ausschlussmuster - jede aussortierte Sitemap-Adresse steht mit
# diesem Grund in congstar.json, kein stilles Aussortieren (Tor Regel 4).
AUSSCHLUSS_GRUND = {
    "-watch-": "Smartwatch, kein Smartphone",
    "/airpods-": "Kopfhörer, kein Smartphone",
    "-ipad-": "Tablet, kein Smartphone",
    "-galaxy-tab-": "Tablet, kein Smartphone",
    "-buds": "Kopfhörer, kein Smartphone",
    "/anio/": "Kinderuhr, kein Smartphone",
    "/xplora/": "Kinderuhr, kein Smartphone",
}
SPEICHER_RE = re.compile(r"\s+\d+\s*(?:GB|TB)\b", re.IGNORECASE)


def _locs(xml_text: str) -> list[str]:
    try:
        wurzel = ET.fromstring(xml_text)
    except ET.ParseError:
        return []
    return [
        (el.text or "").strip()
        for el in wurzel.iter()
        if el.tag.endswith("loc") and (el.text or "").strip()
    ]


GERAETE_SITEMAP_URL = "https://www.congstar.de/sitemap/devices.xml"


def finde_geraete(hole) -> tuple[list[str], list[dict]]:
    """Alle Geraete-Seiten aus der Sitemap (Index wird verfolgt) plus die
    aussortierten Adressen mit Grund - kein stilles Aussortieren.

    Faellt der Sitemap-Index aus, wird die in config/geraete_quellen.yaml
    hinterlegte Geraete-Sitemap direkt gelesen - dieselbe Quelle, nur
    ohne den Umweg ueber den Index.
    """
    try:
        return _geraete_aus_index(hole)
    except Exception as exc:  # noqa: BLE001 - Rueckfall, Grund bleibt stehen
        log.warning("Sitemap-Index unbrauchbar (%s) - Rueckfall auf devices.xml", exc)
        try:
            status, text = hole(GERAETE_SITEMAP_URL)
        except Exception as exc2:  # noqa: BLE001 - beide Gruende in den Bericht
            raise GeraeteAbrufFehler(
                f"congstar-Sitemap: Index ({exc}) und devices.xml ({exc2})"
            ) from exc2
        if not 200 <= status < 300:
            raise GeraeteAbrufFehler(
                f"congstar-Sitemap: Index ({exc}) und devices.xml HTTP {status}"
            )
        return _gefiltert(_locs(text))


def _geraete_aus_index(hole) -> tuple[list[str], list[dict]]:
    status, text = hole(SITEMAP_URL)
    if not 200 <= status < 300:
        raise GeraeteAbrufFehler(f"congstar-Sitemap: HTTP {status}", status=status)
    adressen = _locs(text)
    gefunden: set[str] = set()
    unter_sitemaps = [a for a in adressen if a.endswith(".xml")]
    if unter_sitemaps:
        # Sitemap-Index: nur die Teilsitemaps auf derselben Seite lesen.
        for teil in sorted(unter_sitemaps)[:20]:
            if not teil.startswith("https://www.congstar.de/"):
                continue
            status, text = hole(teil)
            if not 200 <= status < 300:
                log.warning("Teilsitemap %s: HTTP %s - uebersprungen", teil, status)
                continue
            gefunden.update(a for a in _locs(text) if GERAET_URL_RE.match(a))
    else:
        gefunden.update(a for a in adressen if GERAET_URL_RE.match(a))
    return _gefiltert(gefunden)


def _gefiltert(adressen) -> tuple[list[str], list[dict]]:
    behalten: list[str] = []
    aussortiert: list[dict] = []
    for a in sorted(adressen):
        if not GERAET_URL_RE.match(a):
            continue
        grund = next(
            (AUSSCHLUSS_GRUND[m] for m in AUSSCHLUSS if m in a), None
        )
        if grund is None:
            behalten.append(a)
        else:
            aussortiert.append({"url": a, "grund": grund})
    return behalten, aussortiert


def modellname_aus_titel(titel: str, url: str) -> str:
    """Voller Modellname, z. B. "Apple iPhone 17 256 GB weiß" -> "Apple iPhone 17"."""
    treffer = SPEICHER_RE.search(titel or "")
    if treffer:
        name = titel[: treffer.start()].strip()
        if name:
            return name
    # Rueckfall: aus der Adresse, z. B. /geraete/apple/apple-iphone-17/.
    teile = [t for t in url.split("/") if t]
    if len(teile) >= 2:
        return teile[-1].replace("-", " ").title()
    return (titel or "").strip()


def zeile_fuer_tabelle(buendel: Buendel, geraet: str, quelle: dict) -> dict:
    """Die Tabellenzeile mit den zwei Summen, die congstar selbst nennt.

    Die Shop-Summe `paymentVariants[].total` muss Einmalzahlung + N x Rate
    sein. Sonst trägt die Zeile keine Summe, sondern die benannte Lücke:
    lieber eine Lücke als ein Preis, der dem Shop widerspricht."""
    gesamt_shop = quelle.get("geraet_gesamtbetrag")
    zeile = tabellenzeile(
        buendel,
        geraet,
        geraet_gesamtbetrag=gesamt_shop,
        einmalzahlung_mit_tarif=quelle.get("einmalzahlung_mit_tarif"),
    )
    grund = ""
    if gesamt_shop is None:
        grund = "Shop-Summe geraet_gesamtbetrag fehlt"
    elif (
        buendel.geraet_zuzahlung is not None
        and buendel.geraet_monatsrate is not None
        and buendel.laufzeit_monate
    ):
        erwartet = round(
            buendel.geraet_zuzahlung
            + buendel.laufzeit_monate * buendel.geraet_monatsrate,
            2,
        )
        if abs(erwartet - gesamt_shop) > 0.01:
            grund = (
                "Shop-Summe stimmt nicht: geraet_gesamtbetrag "
                f"{gesamt_shop:.2f} != {erwartet:.2f} "
                "(Einmalzahlung + N x Rate)"
            )
    if grund:
        zeile |= {
            "luecke": "; ".join(filter(None, (zeile["luecke"], grund))),
            "gesamtkosten_eur": None,
            "zeitraum_monate": None,
            "monatlich_schnitt_eur": None,
        }
    return zeile


UEBERSICHT_URL = "https://www.congstar.de/geraete/"

# Drei Zeilen, die das Tor im Neuabruf nicht bestaetigt hat (tor-bericht.md,
# 08.12.2026) - der Lauf prueft sie aus der frisch gebauten Tabelle neu.
TOR_ZEILEN = [
    ("Apple iPhone 16", "Allnet Flat L"),
    ("Samsung Galaxy S25", "Allnet Flat L"),
    ("Xiaomi Redmi Note 17 Pro Max 5G", "Allnet Flat XS Flex"),
]

_LD_RE = re.compile(
    r'<script type="application/ld\+json">(.*?)</script>', re.DOTALL
)


def _json_ld_befund(text: str, url: str, zeilen: list[dict]) -> dict:
    """JSON-LD `Product.offers` als zweite Quelle - nur ein Befund, keine
    zweite Rechnung. Der Preis folgt der ausgelieferten Standard-
    Konfiguration; ohne URL-Parameter (planId/installmentPlanId) ist er
    keiner Tabellenzeile zuordenbar."""
    preise: list[float] = []
    for roh in _LD_RE.findall(text or ""):
        try:
            daten = json.loads(roh)
        except (json.JSONDecodeError, ValueError):
            continue
        if not isinstance(daten, dict) or daten.get("@type") != "Product":
            continue
        preis = (daten.get("offers") or {}).get("price")
        try:
            preise.append(float(preis))
        except (TypeError, ValueError):
            continue
    bekannte = {
        float(z.get("geraet_gesamtbetrag"))
        for z in zeilen
        if z.get("geraet_gesamtbetrag") is not None
    } | {
        float(z.get("einmalzahlung_mit_tarif"))
        for z in zeilen
        if z.get("einmalzahlung_mit_tarif") is not None
    }
    if not preise:
        befund = (
            "Kein Product-Block im Roh-HTML (Lauf-Kennung TelcoRadar/1.0) - "
            "JSON-LD ist keine zweite Quelle"
        )
    elif any(p in bekannte for p in preise):
        befund = "Product-Preis stimmt mit einem Tabellenwert dieser Seite überein"
    else:
        befund = (
            "Product-Preis folgt der ausgelieferten Standard-Konfiguration "
            "und stimmt mit keinem Tabellenwert dieser Seite überein - nur "
            "mit URL-Parametern planId/installmentPlanId zuordenbar"
        )
    return {
        "seite": url,
        "product_preise": preise,
        "befund": befund,
    }


def _zweite_liste_befund(hole) -> dict:
    """Die Uebersicht /geraete/ als zweite, unabhaengige Liste: Wie viele
    Geraete-Adressen nennt ihr Roh-HTML? Die Seite laedt clientseitig -
    nennt sie keine, ist die Sitemap die massgebliche Liste, kein
    Widerspruch, sondern keine zweite Liste im Roh-HTML."""
    try:
        status, text = hole(UEBERSICHT_URL)
    except Exception as exc:  # noqa: BLE001 - Befund statt Abbruch
        return {
            "quelle": UEBERSICHT_URL,
            "geraete_adressen_im_roh_html": None,
            "befund": f"nicht lesbar: {type(exc).__name__}: {exc}",
        }
    if not 200 <= status < 300:
        return {
            "quelle": UEBERSICHT_URL,
            "geraete_adressen_im_roh_html": None,
            "befund": f"nicht lesbar: HTTP {status}",
        }
    links = {
        a
        for a in re.findall(
            r'href="(https://www\.congstar\.de/geraete/[^"]+)"', text or ""
        )
        if GERAET_URL_RE.match(a)
    }
    return {
        "quelle": UEBERSICHT_URL,
        "geraete_adressen_im_roh_html": len(links),
        "befund": (
            "Roh-HTML nennt keine Geräte-Adressen (Seite lädt clientseitig) - "
            "die Sitemap ist die maßgebliche Liste"
            if not links
            else "Roh-HTML nennt Geräte-Adressen"
        ),
    }


def varianten_inventar(roh: list[dict], url: str) -> dict:
    """Welche Varianten die Produktantwort dieses Laufs nennt:
    Speicher und Farbe je Bündel, plus die Kombinationen aus
    Tarif und Ratenlaufzeit. Damit ist ein Variantenwegfall
    (Lauf #12: Pixel 11 Pro XL 512 GB obsidian weg, 256 GB fog
    bleibt) ein Beleg des Laufs selbst, keine Tor-Vermutung."""
    varianten = sorted(
        {(z.get("speicher_gb"), str(z.get("farbe") or ""))
         for z in roh if z.get("speicher_gb") is not None},
        key=lambda v: (v[0], v[1]))
    kombinationen = sorted(
        {(z.get("speicher_gb"), str(z.get("farbe") or ""),
          str(z.get("tarif_name") or ""), z.get("laufzeit_monate"))
         for z in roh},
        key=lambda v: (str(v[0]), v[1], v[2], str(v[3])))
    return {
        "geraet": modellname_aus_titel(
            str(roh[0].get("titel") or ""), url) if roh else "",
        "url": url,
        "varianten": [
            {"speicher_gb": speicher, "farbe": farbe}
            for speicher, farbe in varianten],
        "speicher_angeboten": sorted({v[0] for v in varianten}),
        "kombinationen": [
            {"speicher_gb": speicher, "farbe": farbe,
             "tarif_name": tarif, "laufzeit_monate": laufzeit}
            for speicher, farbe, tarif, laufzeit in kombinationen],
    }


def main() -> int:
    http_cfg = lade_http_cfg()
    quellen = lade_quellen()
    lauf = Lauf("congstar")
    hole = gebremstes_loch(http_cfg, quellen["congstar"], lauf)

    aussortiert: list[dict] = []
    try:
        adressen, aussortiert = finde_geraete(hole)
    except Exception as exc:  # noqa: BLE001 - Fehler in den Bericht, Lauf schreibt trotzdem
        lauf.fehler.append(f"Geraeteliste: {type(exc).__name__}: {exc}")
        adressen = []
    # Das Soll kommt aus der Liste, nicht aus einer festen Zahl.
    modelle_soll = len(adressen)
    if modelle_soll != MODELLE_SOLL:
        lauf.fehler.append(
            f"Sitemap nennt {modelle_soll} Modelle, erwartet {MODELLE_SOLL}"
        )
    print(f"congstar: {len(adressen)} Geraete-Seiten in der Sitemap (Soll: {MODELLE_SOLL})")

    zweite_liste = _zweite_liste_befund(hole)

    alle_zeilen: list[dict] = []
    gelesen: set[str] = set()
    json_ld: dict | None = None
    # Ausgang je Modell ohne Zeilen, strukturiert statt nur als
    # Fehlertext: Das Tor unterscheidet damit „Seite ohne Angebot"
    # (kein_angebot: HTTP 404 oder echte congstar-Seite ohne
    # Buendelantwort) von „Abruf blockiert" (blockiert: Schutzantwort
    # 403/406/429/503 - belegt nichts), sonstigem Fehler (fehler:
    # z. B. Seite ohne Nutzlast) und Plaenen ohne Zeilen
    # (keine_zeilen: Angebot nicht widerlegt).
    ausgang_je_url: dict[str, str] = {}
    varianten_je_modell: list[dict] = []
    ausgaenge: list[dict] = []
    for url in adressen:
        try:
            antwort = hole(url)
            status, text = antwort
            if not 200 <= status < 300:
                lauf.fehler.append(f"{url}: HTTP {status}")
                if status == 404:
                    ausgang_je_url[url] = "kein_angebot"
                elif getattr(antwort, "schutz", False) or status in (
                        403, 406, 429, 503):
                    ausgang_je_url[url] = "blockiert"
                else:
                    ausgang_je_url[url] = "fehler"
                continue
            roh = congstar.lies_buendel(text, url)
        except congstar.KeineBuendelantwort as exc:
            lauf.fehler.append(f"{url}: {exc}")
            ausgang_je_url[url] = "kein_angebot"
            continue
        except GeraeteAbrufFehler as exc:
            lauf.fehler.append(f"{url}: {exc}")
            ausgang_je_url[url] = "blockiert" if exc.schutz else "fehler"
            continue
        except Exception as exc:  # noqa: BLE001 - Grund nennen, weiter
            lauf.fehler.append(f"{url}: {type(exc).__name__}: {exc}")
            ausgang_je_url[url] = "fehler"
            continue
        if not roh:
            lauf.fehler.append(f"{url}: keine Buendel gelesen")
            ausgang_je_url[url] = "keine_zeilen"
            continue
        gelesen.add(url)
        varianten_je_modell.append(varianten_inventar(roh, url))
        if json_ld is None:
            json_ld = _json_ld_befund(text, url, roh)
        for zeile in roh:
            geraet = modellname_aus_titel(str(zeile.get("titel") or ""), url)
            buendel = buendel_aus_zeile("congstar", zeile, geraet)
            if buendel is not None:
                alle_zeilen.append(zeile_fuer_tabelle(buendel, geraet, zeile))
                lauf.luecke(alle_zeilen[-1]["luecke"])
            else:
                # Auch die Einmalzahlung-Zeile derselben Kombination
                # entsteht aus diesem Satz; ohne eigenen Ausgang
                # stünde sie im Tor „ohne Grund" da, obwohl der
                # Grund (Verwerfen) gemessen ist (Lauf #21).
                for zahlweise, laufzeit in (
                        (f"Raten {zeile.get('laufzeit_monate')} "
                         "Monate", zeile.get("laufzeit_monate")),
                        ("Einmalzahlung mit Tarif", "")):
                    ausgaenge.append({
                        "geraet": geraet,
                        "tarif_name": str(zeile.get("tarif_name") or ""),
                        "kundengruppe": "Standard",
                        "speicher_gb": zeile.get("speicher_gb"),
                        "farbe": str(zeile.get("farbe") or ""),
                        "zahlweise": zahlweise,
                        "laufzeit_monate": laufzeit,
                        "ausgang": "keine_zeilen",
                        "grund": "Bündelsatz der Produktantwort wurde "
                                 "verworfen",
                        "url": url,
                    })

    # Die drei Tor-Zeilen aus der frisch gebauten Tabelle neu pruefen.
    tor_zeilen = []
    for geraet, tarif in TOR_ZEILEN:
        treffer = [
            z
            for z in alle_zeilen
            if z["geraet"] == geraet and z["tarif_name"] == tarif
        ]
        tor_zeilen.append(
            {
                "geraet": geraet,
                "tarif": tarif,
                "zeilen": len(treffer),
                "geraet_gesamtbetrag": sorted(
                    {z["geraet_gesamtbetrag"] for z in treffer}
                ),
                "bestaetigt": bool(treffer)
                and all(
                    z["geraet_gesamtbetrag"] is not None
                    and z["luecke"] == ""
                    for z in treffer
                ),
            }
        )

    mit_summe = sum(1 for z in alle_zeilen if z["gesamtkosten_eur"] is not None)
    luecken = dict(lauf.luecken)
    if gelesen:
        # Einmalzahlung mit Tarif liefert der Adapter fuer kein Geraet -
        # benannte Luecke, einmal je gelesenem Modell, kein erfundener Preis.
        luecken["Einmalzahlung mit Tarif nicht belegt"] = len(gelesen)
    # Jedes Sitemap-Modell ohne Zeilen steht namentlich mit Grund da -
    # kein stilles Fehlen (Tor Regel 1/4).
    modelle_ohne_zeilen = []
    for url in adressen:
        if url in gelesen:
            continue
        grund = next(
            (f for f in lauf.fehler if f.startswith(url)),
            "keine Zeilen, kein Fehler verzeichnet",
        )
        modelle_ohne_zeilen.append({
            "url": url,
            "grund": grund,
            "ausgang": ausgang_je_url.get(url, "fehler"),
        })
        ausgaenge.append({
            "url": url,
            "ausgang": ausgang_je_url.get(url, "fehler"),
            "grund": grund,
        })

    with open(TEILE / "congstar.csv", "w", newline="", encoding="utf-8") as f:
        schreiber = csv.DictWriter(f, fieldnames=SPALTEN_CONGSTAR)
        schreiber.writeheader()
        schreiber.writerows(alle_zeilen)
    bericht = {
        "anbieter": "congstar",
        "modelle_soll": modelle_soll,
        "modelle_gefunden": len(adressen),
        "modelle_gelesen": len(gelesen),
        "zeilen": len(alle_zeilen),
        "zeilen_mit_gesamtkosten": mit_summe,
        "luecken": luecken,
        "fehler": lauf.fehler,
        "modelle_ohne_zeilen": modelle_ohne_zeilen,
        "ausgaenge": ausgaenge,
        "varianten_je_modell": varianten_je_modell,
        "sitemap_aussortiert": aussortiert,
        "zweite_liste": zweite_liste,
        "json_ld": json_ld,
        "tor_zeilen_geprueft": tor_zeilen,
    }
    with open(TEILE / "congstar.json", "w", encoding="utf-8") as f:
        json.dump(bericht, f, ensure_ascii=False, indent=2)
    print(
        f"congstar: {len(gelesen)} von {modelle_soll} Modellen gelesen, "
        f"{len(alle_zeilen)} Zeilen, {mit_summe} mit Gesamtkosten, "
        f"{lauf.abrufe} Abrufe"
    )
    print(f"geschrieben: {TEILE / 'congstar.csv'} ({len(alle_zeilen)} Zeilen)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
