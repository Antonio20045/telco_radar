"""PoC: iPhone 17 ueber 6 Anbieter aus den Daten der Seiten.

Ein Geraet, eine gemeinsame Tabelle, eine Gesamtkosten-Rechnung. Der Lauf
nutzt nur die vorhandenen Leser (Vodafone, o2, congstar, MediaMarkt/Saturn
Tarifwelt) und einen neuen, kleinen Telekom-Leser fuer die Produktseite je
Tarif. Die Gesamtkosten rechnet die vorhandene Funktion
`tco_kosten.kosten_ueber()`; Aktionen stehen daneben und werden nie in die
Summe eingerechnet. Was fehlt, steht als benannte Luecke in der Tabelle,
nie als 0.

Abrufe: ehrliche Kennung, robots.txt und Besuchszeit ueber die
Abrufschleuse des Repos, kein Umgehen von Bot-Schutz (403/Captcha heisst
abbrechen und melden). Der Lauf schreibt nur nach outputs/poc-daten/,
nie nach data/ oder site/.

Start im Repo-Wurzelverzeichnis:
    NO_PROXY=localhost,127.0.0.1 venv/bin/python outputs/poc-daten/poc_iphone17.py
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

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

import yaml  # noqa: E402

from telco_radar.collect.geraete.basis import GeraeteAbrufFehler  # noqa: E402
from telco_radar.geraete_abruf import hole_fabrik, hole_fuer_anbieter  # noqa: E402
from telco_radar.geraete_model import device_id, sku_id  # noqa: E402
from telco_radar.tarif_bezug import Tarifbestand  # noqa: E402
from telco_radar.report.geraete_tco_band import tarifleiter  # noqa: E402
from telco_radar.tarif_model import buendelphasen_aus  # noqa: E402
from telco_radar.tco_kosten import kosten_ueber  # noqa: E402
from telco_radar.tco_model import (  # noqa: E402
    AKTION_CASHBACK,
    AKTION_GERAETERABATT,
    Aktion,
    Buendel,
    aktionen_aus,
)
from telco_radar.collect.geraete import congstar, o2, telekom, vodafone  # noqa: E402
from telco_radar.collect.geraete import tarifwelt_lauf  # noqa: E402

# Nur auf dem Testrechner: Der Ausgangs-Proxy legt sein eigenes Zertifikat
# dazwischen. Die Umgebungsvariable nennt ein zusaetzliches Pruefbuendel
# (echte CAs plus Proxy-CA); ohne sie laeuft der Lauf mit dem
# certifi-Buendel des Repos. Es wird nichts abgeschaltet.
if os.environ.get("POC_CA_BUNDLE"):
    from telco_radar.collect import http as http_mod

    _BUENDEL = os.environ["POC_CA_BUNDLE"]
    http_mod._ca_bundle = lambda: _BUENDEL  # noqa: SLF001 - nur PoC-Lauf

logging.basicConfig(level=logging.WARNING, format="%(levelname)s %(message)s")
log = logging.getLogger("poc")

HEUTE = datetime.now(timezone.utc).strftime("%Y-%m-%d")
GERAET = "Apple iPhone 17"
GERAET_ID = device_id("Apple", "iPhone 17")
AUSGABE = ROOT / "outputs" / "poc-daten"
AUSGABE.mkdir(parents=True, exist_ok=True)

TELEKOM_TARIFE = {
    "XS": "MF_17779",
    "S": "MF_17785",
    "M": "MF_17791",
    "L": "MF_17797",
    "XL": "MF_17803",
}
TELEKOM_URL = "https://www.telekom.de/shop/geraet/apple/apple-iphone-17/?tariffId={}"

SPALTEN = [
    "anbieter", "geraet", "speicher_gb", "farbe", "sku_id", "tarif_name",
    "tarif_id", "kundengruppe", "zahlweise", "laufzeit_monate",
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
    """Zaehlt Abrufe und Luecken je Anbieter."""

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
    """Eine Zeile eines Lesers wird ein Buendel fuer die Rechnung."""
    try:
        return Buendel(
            sku_id=sku_id(
                GERAET_ID, zeile.get("speicher_gb"), zeile.get("farbe") or None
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
        teile.append(f"{a.art} ({betrag}, eingerechnet: nein): {a.bedingung}")
    return " | ".join(teile)


def zeile_fuer_tabelle(buendel: Buendel, lauf: Lauf) -> dict:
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
    return {
        "anbieter": buendel.anbieter,
        "geraet": GERAET,
        "speicher_gb": _speicher_aus_sku(buendel.sku_id),
        "farbe": _farbe_aus_sku(buendel.sku_id),
        "sku_id": buendel.sku_id,
        "tarif_name": buendel.tarif_name,
        "tarif_id": buendel.tarif_id,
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


def vodafone_lauf(http_cfg: dict, quellen: dict, lauf: Lauf) -> list[Buendel]:
    quelle = quellen["Vodafone"]
    kopfzeilen = dict(quelle.get("kopfzeilen") or {})
    hole = gebremstes_loch(http_cfg, quelle, lauf)
    # Nur PoC, nur dieser eine Abruf: Die Vodafone-Liste ist langsam und ist
    # zweimal an der 20-s-Wartezeit aus config/settings.yaml gescheitert.
    # Deshalb hier 90 s und einmal wiederholen; alle anderen Abrufe (auch die
    # Vodafone-Details) laufen weiter mit der normalen Wartezeit.
    liste_hole = gebremstes_loch({**http_cfg, "timeout_seconds": 90}, quelle, lauf)
    liste_url = (
        "https://api.vodafone.de/glados/v2/hardware/v2"
        "?businessTransaction=newContract&salesChannel=Online.Consumer"
    )
    try:
        status, text = liste_hole(liste_url, kopfzeilen=kopfzeilen)
    except Exception:  # noqa: BLE001 - PoC: langsame Liste einmal wiederholen
        status, text = liste_hole(liste_url, kopfzeilen=kopfzeilen)
    if not 200 <= status < 300:
        raise GeraeteAbrufFehler(f"Vodafone-Liste: HTTP {status}", status=status)
    adressen = vodafone.ernte(text, liste_url)
    daten = json.loads(text)
    geraete = (daten.get("data") or {}).get("devices") or []
    ids = {
        str(g.get("virtualItemId") or ""): str(g.get("modelName") or "")
        for g in geraete
        if isinstance(g, dict)
    }
    gewuenscht = [
        a for a in adressen if ids.get(a.split("/virtualItem/")[1].split("?")[0]) == GERAET
    ]
    if not gewuenscht:
        lauf.luecke("iPhone 17 nicht in der Vodafone-Liste")
        return []
    roh: list[dict] = []
    for url in gewuenscht:
        status, text = hole(url, kopfzeilen=kopfzeilen)
        if not 200 <= status < 300:
            lauf.luecke(f"Detailabruf HTTP {status}")
            continue
        roh.extend(vodafone.lies_buendel(text, url))
    gesetzt = vodafone.loese_tarifnamen(hole, kopfzeilen, roh)
    log.warning("Vodafone: %d Saetze mit Tarifnamen versehen", gesetzt)
    out = []
    for zeile in roh:
        if not str(zeile.get("tarif_name") or "").strip():
            lauf.luecke("Vorschau ohne Tarifname (Tarifschnittstelle ohne Treffer)")
            continue
        buendel = buendel_aus_zeile("Vodafone", zeile)
        if buendel is not None:
            out.append(buendel)
    return out


def o2_lauf(http_cfg: dict, quellen: dict, lauf: Lauf) -> list[Buendel]:
    quelle = quellen["o2"]
    kopfzeilen = {"Accept": "application/vnd.commerce.message+json"}
    hole = gebremstes_loch(http_cfg, quelle, lauf)

    def hole_text(url: str) -> str:
        status, text = hole(url, kopfzeilen=kopfzeilen)
        if not 200 <= status < 300:
            raise GeraeteAbrufFehler(f"o2: HTTP {status}", status=status)
        return text

    katalog_url = (
        "https://www.o2online.de/e-shop/rest/catalog/o2shop/privatkunden"
        "/ratenzahlung/default/__not-specified__/__not-specified__"
        "/__not-specified__"
    )
    roh = o2.lies_buendel(hole_text(katalog_url), katalog_url)
    basis = [r for r in roh if r.get("strukturierter_name") == GERAET]
    if not basis:
        lauf.luecke("iPhone 17 nicht im o2-Katalog")
        return []
    tief = o2.vertiefe_buendel(hole_text, basis, weiter=lambda: True)
    alle = o2.fuehre_zusammen(basis, tief)
    out = []
    for zeile in alle:
        buendel = buendel_aus_zeile("o2", zeile)
        if buendel is not None:
            out.append(buendel)
    return out


def congstar_lauf(http_cfg: dict, quellen: dict, lauf: Lauf) -> list[Buendel]:
    quelle = quellen["congstar"]
    hole = gebremstes_loch(http_cfg, quelle, lauf)
    url = "https://www.congstar.de/geraete/apple/apple-iphone-17/"
    status, text = hole(url)
    if not 200 <= status < 300:
        raise GeraeteAbrufFehler(f"congstar: HTTP {status}", status=status)
    roh = congstar.lies_buendel(text, url)
    out = []
    for zeile in roh:
        buendel = buendel_aus_zeile("congstar", zeile)
        if buendel is not None:
            out.append(buendel)
    return out


def tarifwelt_durchlauf(http_cfg: dict, quellen: dict, lauf: Lauf) -> list[Buendel]:
    quelle = quellen["MediaMarkt/Saturn Tarifwelt"]
    hole = gebremstes_loch(http_cfg, quelle, lauf)
    bestand = Tarifbestand.aus_datei(ROOT / "data" / "state" / "tarife.jsonl")
    leiter = tuple(
        (s.key, s.gb) for s in tarifleiter(bestand.je_id_aktuell) if s.gb is not None
    )
    ergebnis = tarifwelt_lauf.lies_modell(
        "apple-iphone-17", leiter, hole, HEUTE, warte=time.sleep
    )
    for zeile, grund in ergebnis.luecken:
        lauf.luecke(f"{zeile}: {grund}")
    return list(ergebnis.buendel)


def _preis(text: str | None) -> float | None:
    if text is None:
        return None
    sauber = str(text).replace("\u00a0", "").replace("€", "").replace(".", "").replace(",", ".")
    try:
        return round(float(sauber), 2)
    except ValueError:
        return None


def telekom_lauf(http_cfg: dict, quellen: dict, lauf: Lauf) -> list[Buendel]:
    quelle = quellen["Telekom"]
    hole = gebremstes_loch(http_cfg, quelle, lauf)
    out: list[Buendel] = []
    for name, tarif_id in TELEKOM_TARIFE.items():
        url = TELEKOM_URL.format(tarif_id)
        try:
            status, text = hole(url)
            if not 200 <= status < 300:
                lauf.luecke(f"Telekom {name}: HTTP {status}")
                continue
            out.extend(_telekom_seite(text, url, tarif_id, name, lauf))
        except GeraeteAbrufFehler as exc:
            lauf.luecke(f"Telekom {name}: {exc}")
        except Exception as exc:  # noqa: BLE001 - PoC: Grund nennen, weiter
            lauf.luecke(f"Telekom {name}: {type(exc).__name__}: {exc}")
    return out


def _telekom_seite(
    html: str, url: str, tarif_id: str, kurz: str, lauf: Lauf
) -> list[Buendel]:
    """Die Produktseite je Tarif aus `window.__INITIAL_STATE__` lesen."""
    staat = telekom.zustand(html)
    pdd = (staat.get("productDetailed") or {}).get("productDetailsData") or {}
    gewaehlt = ((pdd.get("contextBar") or {}).get("selectedTariff") or {})
    if str(gewaehlt.get("id") or "") != tarif_id:
        raise GeraeteAbrufFehler(
            f"Telekom {kurz}: Seite nennt Tarif {gewaehlt.get('id')!r} statt {tarif_id}"
        )
    tarif_name = str(gewaehlt.get("name") or "").strip()
    if not tarif_name:
        raise GeraeteAbrufFehler(f"Telekom {kurz}: Seite nennt keinen Tarifnamen")
    monatlich = anschluss = None
    for preis in pdd.get("totalPrices") or []:
        if not isinstance(preis, dict):
            continue
        if preis.get("id") == f"{tarif_id}-MRC-Price":
            monatlich = preis.get("actualValue")
        elif preis.get("id") == f"{tarif_id}-OTC-Price":
            anschluss = preis.get("actualValue")
    if monatlich is None:
        raise GeraeteAbrufFehler(f"Telekom {kurz}: kein Monatspreis im Zustand")
    merkmale = {
        str(m.get("name") or ""): str(m.get("label") or "")
        for m in (staat.get("productDetailed") or {}).get("selectedAttributes") or []
    }
    speicher_text = merkmale.get("storage") or ""
    speicher = int(re.sub(r"\D", "", speicher_text)) if re.search(r"\d", speicher_text) else None
    farbe = merkmale.get("colour") or ""
    aktionen: list[Aktion] = []
    gespart = (staat.get("productDetailed") or {}).get("totalSavings") or {}
    for eintrag in gespart.get("discounts") or []:
        if str(eintrag.get("name") or "") == "tariffBasedDeviceDiscount":
            aktionen.append(
                Aktion(
                    art=AKTION_GERAETERABATT,
                    bedingung="Tarifrabatt auf den Gerätepreis, steckt schon "
                    "im gemessenen Gerätepreis",
                    quelle_url=url,
                    betrag=float(eintrag.get("discount") or 0) or None,
                    eingerechnet=True,
                )
            )
    beschreibung = re.sub(
        r"<[^>]+>", " ", str((pdd.get("tarif") or {}).get("description") or "")
    )
    treffer = re.search(r"(\d+)\s*€\s*Cashback", beschreibung)
    if treffer:
        aktionen.append(
            Aktion(
                art=AKTION_CASHBACK,
                bedingung="Cashback bei Abschluss als Neukunde, nur als Text "
                "auf der Seite genannt",
                quelle_url=url,
                betrag=float(treffer.group(1)),
                eingerechnet=False,
            )
        )
    konfig = (staat.get("productDetailed") or {}).get("installmentConfiguratorItems") or {}
    out: list[Buendel] = []
    for schluessel in ("0", "12", "24", "36"):
        eintraege = konfig.get(schluessel) or []
        if not eintraege:
            lauf.luecke(f"Telekom {kurz}: Ratenstufe {schluessel} fehlt")
            continue
        eintrag = eintraege[0]
        anzahlung = eintrag.get("upfrontPrice")
        rate = eintrag.get("recurringPrice")
        gesamt_preis = _preis(str(eintrag.get("basePrice") or ""))
        if schluessel == "0":
            anzahlung, rate, laufzeit = gesamt_preis, None, None
        else:
            laufzeit = int(schluessel)
            if (
                anzahlung is None
                or rate is None
                or gesamt_preis is None
                or abs(float(anzahlung) + laufzeit * float(rate) - gesamt_preis) > 0.01
            ):
                lauf.luecke(
                    f"Telekom {kurz}: Ratenprobe {schluessel} Monate geht nicht auf"
                )
                continue
        try:
            out.append(
                Buendel(
                    sku_id=sku_id(GERAET_ID, speicher, farbe or None),
                    anbieter="Telekom",
                    tarif_name=tarif_name,
                    tarif_id=tarif_id,
                    tarif_monatlich=float(monatlich),
                    geraet_zuzahlung=float(anzahlung) if anzahlung is not None else None,
                    geraet_monatsrate=float(rate) if rate is not None else None,
                    laufzeit_monate=laufzeit,
                    anschlusspreis=float(anschluss) if anschluss is not None else None,
                    aktionen=list(aktionen),
                    quelle_url=url,
                    abgerufen_am=HEUTE,
                    herleitung="telekom_produktseite",
                )
            )
        except (ValueError, TypeError) as exc:
            lauf.luecke(f"Telekom {kurz}: Zeile verworfen ({exc})")
    return out


LAEUFE = [
    ("Vodafone", vodafone_lauf),
    ("o2", o2_lauf),
    ("congstar", congstar_lauf),
    ("MediaMarkt/Saturn Tarifwelt", tarifwelt_durchlauf),
    ("Telekom", telekom_lauf),
]


def main() -> int:
    http_cfg = lade_http_cfg()
    quellen = lade_quellen()
    alle_zeilen: list[dict] = []
    bericht: dict[str, dict] = {}
    for name, funktion in LAEUFE:
        lauf = Lauf(name)
        try:
            buendel = funktion(http_cfg, quellen, lauf)
        except GeraeteAbrufFehler as exc:
            lauf.fehler.append(str(exc))
            buendel = []
        except Exception as exc:  # noqa: BLE001 - PoC: Grund nennen, weiter
            lauf.fehler.append(f"{type(exc).__name__}: {exc}")
            buendel = []
        zeilen = [zeile_fuer_tabelle(b, lauf) for b in buendel]
        alle_zeilen.extend(zeilen)
        mit_summe = sum(1 for z in zeilen if z["gesamtkosten_eur"] is not None)
        bericht[name] = {
            "status": "fehler" if lauf.fehler else "ok",
            "abrufe": lauf.abrufe,
            "zeilen": len(zeilen),
            "zeilen_mit_gesamtkosten": mit_summe,
            "zeilen_mit_luecke": len(zeilen) - mit_summe,
            "luecken": lauf.luecken,
            "fehler": lauf.fehler,
        }
        print(
            f"{name}: {len(zeilen)} Zeilen, {mit_summe} mit Gesamtkosten, "
            f"{lauf.abrufe} Abrufe"
        )
    with open(AUSGABE / "tabelle-iphone17.csv", "w", newline="", encoding="utf-8") as f:
        schreiber = csv.DictWriter(f, fieldnames=SPALTEN)
        schreiber.writeheader()
        schreiber.writerows(alle_zeilen)
    with open(AUSGABE / "zusammenfassung.json", "w", encoding="utf-8") as f:
        json.dump(
            {"geraet": GERAET, "abgerufen_am": HEUTE, "anbieter": bericht},
            f,
            ensure_ascii=False,
            indent=2,
        )
    print(f"geschrieben: {AUSGABE / 'tabelle-iphone17.csv'} ({len(alle_zeilen)} Zeilen)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
