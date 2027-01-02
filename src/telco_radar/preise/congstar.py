"""Liest die Preise von congstar: je Gerät und Tarif die Raten und die Einmalzahlung.

Die Geräte stehen in der Sitemap und der Übersicht, die Preise in der Seite des Geräts
(`collect.geraete.congstar.lies_buendel`). Aktionen stehen dabei und senken keinen
Preis. Was fehlt, ist eine benannte Lücke, nie eine 0.

Start: python -m telco_radar.preise.congstar
"""

from __future__ import annotations

import logging
import re
import xml.etree.ElementTree as ET
from collections import defaultdict
from collections.abc import Callable, Iterable
from urllib.parse import urljoin

from telco_radar.collect.geraete.basis import GeraeteAbrufFehler
from telco_radar.collect.geraete.congstar import KeineBuendelantwort, lies_buendel
from telco_radar.tco_model import Buendel

from .lesen import (
    SPALTEN,
    Lauf,
    buendel_aus_zeile,
    gebremstes_loch,
    lade_http_cfg,
    lade_quellen,
    lege_ab,
    tabellenzeile,
)

log = logging.getLogger(__name__)

SITEMAP_URL = "https://www.congstar.de/sitemap/devices.xml"
UEBERSICHT_URL = "https://www.congstar.de/geraete/"
GERAET_URL = re.compile(r"https://www\.congstar\.de/geraete/[^/]+/[^/]+/")
KEIN_HANDY = (
    "-watch-",
    "/airpods-",
    "-ipad-",
    "-galaxy-tab-",
    "-buds",
    "/anio/",
    "/xplora/",
)
"""Uhren, Kopfhörer, Tablets und Kinderuhren, erkannt an der Adresse."""
SPEICHER = re.compile(r"\s+\d+\s*(?:GB|TB)\b", re.IGNORECASE)
ABWEHR = {403, 406, 429, 503}

EIGENE_SPALTEN = ["geraet_gesamtbetrag", "einmalzahlung_mit_tarif"]
"""Die zwei Summen, die congstar selbst nennt."""
ANGEBOT = ("geraet", "speicher_gb", "farbe", "tarif_name", "tarif_id", "kundengruppe")
JE_ANGEBOT_GLEICH = (
    *EIGENE_SPALTEN,
    "anschlusspreis",
    "tarif_monatlich",
    "tarif_bindung_monate",
    "tarif_listenpreis",
    "quelle_url",
)
"""Darin müssen alle Ratenlaufzeiten eines Angebots übereinstimmen."""


def finde_geraete(hole: Callable, lauf: Lauf) -> list[str]:
    """Die Adressen aller Handys, die Sitemap oder Übersicht nennen.

    Fehlt eine der Listen, gilt kein Gerät als weg: Es könnte auf ihr stehen."""
    gefunden: set[str] = set()
    for url, lies_adressen in (
        (SITEMAP_URL, _aus_sitemap),
        (UEBERSICHT_URL, _aus_uebersicht),
    ):
        try:
            status, text = hole(url)
            if status != 200:
                raise GeraeteAbrufFehler(f"HTTP {status}", status=status)
            handys = _nur_handys(lies_adressen(text))
            if not handys:
                raise GeraeteAbrufFehler("nennt keine Handys")
        except Exception as exc:  # noqa: BLE001 - eine Liste genügt zum Lesen
            grund = f"Geräteliste {url}: {exc}"
            lauf.fehler.append(grund)
            lauf.ausgang("fehler", grund)
        else:
            gefunden |= handys
    return sorted(gefunden)


def _aus_sitemap(text: str) -> list[str]:
    return [
        (el.text or "").strip()
        for el in ET.fromstring(text).iter()
        if el.tag.endswith("loc")
    ]


def _aus_uebersicht(text: str) -> list[str]:
    """Die Links der Übersicht, ohne die Variante dahinter."""
    links = re.findall(r'href="([^"?#]+)', text)
    return [urljoin(UEBERSICHT_URL, link) for link in links]


def _nur_handys(adressen: Iterable[str]) -> set[str]:
    return {
        a
        for a in adressen
        if GERAET_URL.fullmatch(a) and not any(teil in a for teil in KEIN_HANDY)
    }


def lies_geraet(hole: Callable, url: str, lauf: Lauf) -> list[dict]:
    """Alle Zeilen eines Geräts. Ohne Zeilen steht der Grund in `lauf`."""
    try:
        antwort = hole(url)
        status, text = antwort
        if status != 200:
            _ohne_zeilen(lauf, url, _ausgang(antwort), f"HTTP {status}")
            return []
        saetze = lies_buendel(text, url)
    except KeineBuendelantwort as exc:
        _ohne_zeilen(lauf, url, "kein_angebot", str(exc))
        return []
    except GeraeteAbrufFehler as exc:
        _ohne_zeilen(lauf, url, "blockiert" if exc.schutz else "fehler", str(exc))
        return []
    except Exception as exc:  # noqa: BLE001 - ein Gerät hält die anderen nicht auf
        _ohne_zeilen(lauf, url, "fehler", f"{type(exc).__name__}: {exc}")
        return []
    if not saetze:
        _ohne_zeilen(lauf, url, "keine_zeilen", "keine Angebote gelesen")
    zeilen = []
    for satz in saetze:
        geraet = geraetename(str(satz.get("titel") or ""), url)
        buendel = buendel_aus_zeile("congstar", satz, geraet)
        if buendel is None:
            lauf.ausgang(
                "keine_zeilen",
                "Angebot verworfen",
                geraet=geraet,
                tarif_name=satz.get("tarif_name"),
                speicher_gb=satz.get("speicher_gb"),
                farbe=satz.get("farbe"),
            )
            continue
        zeilen.append(ratenzeile(buendel, geraet, satz))
    return zeilen + einmalzahlungen(zeilen, lauf)


def _ausgang(antwort: tuple) -> str:
    if antwort[0] == 404:
        return "kein_angebot"
    abgewehrt = getattr(antwort, "schutz", False) or antwort[0] in ABWEHR
    return "blockiert" if abgewehrt else "fehler"


def _ohne_zeilen(lauf: Lauf, url: str, ausgang: str, grund: str) -> None:
    lauf.fehler.append(f"{url}: {grund}")
    lauf.ausgang(ausgang, grund, url=url)


def geraetename(titel: str, url: str) -> str:
    """„Apple iPhone 17 256 GB weiß“ wird „Apple iPhone 17“."""
    name = SPEICHER.split(titel)[0].strip() if SPEICHER.search(titel) else ""
    return name or url.rstrip("/").rsplit("/", 1)[-1].replace("-", " ").title()


def ratenzeile(buendel: Buendel, geraet: str, satz: dict) -> dict:
    """Die Tabellenzeile; ohne Summe, wenn sie der Summe des Shops widerspricht."""
    zeile = tabellenzeile(buendel, geraet, **{s: satz.get(s) for s in EIGENE_SPALTEN})
    grund = _widerspruch(buendel, satz.get("geraet_gesamtbetrag"))
    if grund:
        zeile |= {
            "luecke": "; ".join(filter(None, (zeile["luecke"], grund))),
            "gesamtkosten_eur": None,
            "zeitraum_monate": None,
            "monatlich_schnitt_eur": None,
        }
    return zeile


def _widerspruch(buendel: Buendel, gesamt_shop: float | None) -> str:
    """Einmalzahlung + Monate x Rate muss die Summe des Shops ergeben."""
    if gesamt_shop is None:
        return "Shop-Summe geraet_gesamtbetrag fehlt"
    anzahlung, rate = buendel.geraet_zuzahlung, buendel.geraet_monatsrate
    monate = buendel.laufzeit_monate
    if anzahlung is None or rate is None or not monate:
        return ""
    unsere = round(anzahlung + monate * rate, 2)
    if abs(unsere - gesamt_shop) <= 0.01:
        return ""
    return f"Shop-Summe stimmt nicht: {gesamt_shop:.2f} statt {unsere:.2f}"


def einmalzahlungen(raten: list[dict], lauf: Lauf) -> list[dict]:
    """Je Angebot eine Zeile, in der das Gerät auf einmal bezahlt wird.

    Den Preis nennt der Shop an jeder Ratenlaufzeit; Tarif und Anschluss sind
    dieselben. Aktionen hängen an den Raten und gelten hier nicht. Die Summe rechnet
    `neu_berechnen`."""
    angebote: dict[tuple, list[dict]] = defaultdict(list)
    for zeile in raten:
        angebote[tuple(zeile[feld] for feld in ANGEBOT)].append(zeile)
    zeilen = []
    for angebot, laufzeiten in angebote.items():
        vorlage = min(
            laufzeiten, key=lambda z: (z["laufzeit_monate"] != 24, z["laufzeit_monate"])
        )
        if grund := _nicht_eindeutig(laufzeiten):
            lauf.luecke(grund)
            lauf.ausgang(
                "keine_zeilen",
                grund,
                zahlweise="Einmalzahlung mit Tarif",
                **dict(zip(ANGEBOT, angebot, strict=True)),
            )
            continue
        zeilen.append(
            vorlage
            | {
                "zahlweise": "Einmalzahlung mit Tarif",
                "laufzeit_monate": None,
                "geraet_zuzahlung": vorlage["einmalzahlung_mit_tarif"],
                "geraet_monatsrate": None,
                "gesamtkosten_eur": None,
                "zeitraum_monate": None,
                "monatlich_schnitt_eur": None,
                "luecke": "",
                "aktionen": "",
            }
        )
    return zeilen


def _nicht_eindeutig(laufzeiten: list[dict]) -> str:
    erste = laufzeiten[0]
    monate = [z["laufzeit_monate"] for z in laufzeiten]
    if len(set(monate)) != len(monate):
        return f"Einmalzahlung nicht eindeutig: Laufzeiten {monate}"
    for feld in JE_ANGEBOT_GLEICH:
        if any(z[feld] != erste[feld] for z in laufzeiten):
            return f"Einmalzahlung nicht eindeutig: {feld} weicht ab"
    einmal, gesamt = erste["einmalzahlung_mit_tarif"], erste["geraet_gesamtbetrag"]
    if einmal is None or einmal != gesamt:
        return f"Einmalzahlung nicht belegt: {einmal} gegen {gesamt}"
    return ""


def main() -> int:
    """Liest alle Handys und legt Tabelle und Bericht ab."""
    lauf = Lauf("congstar")
    hole = gebremstes_loch(lade_http_cfg(), lade_quellen()["congstar"], lauf)
    adressen = finde_geraete(hole, lauf)
    je_geraet = [lies_geraet(hole, url, lauf) for url in adressen]
    zeilen = [zeile for eines in je_geraet for zeile in eines]
    for zeile in zeilen:
        lauf.luecke(zeile["luecke"])
    lege_ab(
        "congstar",
        zeilen,
        lauf,
        soll=len(adressen),
        gelesen=sum(1 for eines in je_geraet if eines),
        spalten=[*SPALTEN, *EIGENE_SPALTEN],
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
