"""Liest die Preise von o2: je Gerät alle Farben, Speicher, Tarife und Ratenlaufzeiten.

Der Katalog nennt die Geräte mit je einem Angebot, die Seiten der Geräte den Rest
(`collect.geraete.o2.vertiefe_buendel`). Für manche Tarife stehen Anschlusspreis oder
Tarifpreis ab Monat 25 nur auf der Seite genau dieses Angebots. Die Messung steht in
`MESSUNGEN` und gilt auch an den folgenden Tagen; nach einer Woche wird sie erneuert.

Start: python -m telco_radar.preise.o2
"""

from __future__ import annotations

import json
import logging
import re
from collections.abc import Callable
from dataclasses import replace
from datetime import date, timedelta

from telco_radar.collect.geraete import o2
from telco_radar.collect.geraete.basis import GeraeteAbrufFehler
from telco_radar.collect.geraete.o2_referenz import angebotene, modellname
from telco_radar.collect.geraete.ratenlaufzeit import (
    o2_phasen,
    phasen_aus_preiszeilen,
)
from telco_radar.geraete_o2_anschluss import bestaetigt
from telco_radar.tarif_model import buendelphasen_aus
from telco_radar.tco_kosten import kosten_ueber
from telco_radar.tco_model import Buendel

from .lesen import (
    HEUTE,
    TEILE,
    Lauf,
    buendel_aus_zeile,
    gebremstes_loch,
    lade_http_cfg,
    lade_quellen,
    lege_ab,
    tabellenzeile,
)

log = logging.getLogger(__name__)

KATALOG_URL = (
    "https://www.o2online.de/e-shop/rest/catalog/o2shop/privatkunden"
    "/ratenzahlung/default/__not-specified__/__not-specified__"
    "/__not-specified__"
)
KOPFZEILEN = {"Accept": "application/vnd.commerce.message+json"}
MESSUNGEN = TEILE / "o2_nachmessung.jsonl"
"""Je gemessener Seite eine Zeile; die neueste je Adresse gilt."""
NACHMESSBAR = ("Anschlusspreis", "Tarifgrundpreis Monat 25")
"""Lücken, die die Seite des Angebots füllen kann."""
ERNEUERN_NACH_TAGEN = 7
ERNEUERN_HOECHSTENS = 400
"""Je Lauf, die ältesten zuerst: rund 15 Minuten. Am 02.01.2027 waren fast alle
Messungen zwei bis vier Wochen alt, auf einmal dauerte es Stunden."""
MIT_ZUBEHOER = re.compile(r"\bmit\b", re.IGNORECASE)


class Shop:
    """Der Abrufweg zu o2. Nach einer Abwehr fragt er nicht weiter."""

    def __init__(self, hole: Callable) -> None:
        self._hole = hole
        self.offen = True

    def lies(self, url: str) -> str:
        """Der Text der Seite oder `GeraeteAbrufFehler`."""
        if not self.offen:
            raise GeraeteAbrufFehler(f"o2: nach der Abwehr nicht gelesen: {url}")
        antwort = self._hole(url, kopfzeilen=KOPFZEILEN)
        status, text = antwort
        if getattr(antwort, "schutz", False) or status == 403:
            self.offen = False
            raise GeraeteAbrufFehler(
                f"o2: Abwehr, HTTP {status} bei {url}", status=status, schutz=True
            )
        if not 200 <= status < 300:
            raise GeraeteAbrufFehler(f"o2: HTTP {status} bei {url}", status=status)
        return text


def geraete_im_katalog(katalog: str) -> set[str]:
    """Die Namen aller Geräte; ein Gerät mit Zubehör ist kein eigenes."""
    namen = set()
    for eintrag in json.loads(katalog).get("hardware") or []:
        name = geraetename(modellname(eintrag))
        angebot = str(eintrag.get("offerName") or "")
        if name and not MIT_ZUBEHOER.search(name) and not MIT_ZUBEHOER.search(angebot):
            namen.add(name)
    return namen


def geraetename(text: object) -> str:
    """Der Katalog trennt Wörter teils mit geschützten Leerzeichen."""
    return " ".join(str(text or "").split())


def lies_angebote(shop: Shop, katalog: str, lauf: Lauf) -> list[dict]:
    """Die Angebote des Katalogs und der Geräteseiten, jedes einmal."""
    aus_katalog = o2.lies_buendel(katalog, KATALOG_URL)
    zaehler: dict = {}
    try:
        tief = o2.vertiefe_buendel(
            shop.lies, aus_katalog, weiter=lambda: shop.offen, zaehler=zaehler
        )
    except Exception as exc:  # noqa: BLE001 - die Angebote des Katalogs bleiben
        grund = f"Geräteseiten: {type(exc).__name__}: {exc}"
        lauf.fehler.append(grund)
        lauf.ausgang("fehler", grund)
        tief = []
    lauf.ausgaenge += zaehler.get("ausgaenge") or []
    lauf.ausgaenge += zaehler.get("young_ausgaenge") or []
    return o2.fuehre_zusammen(aus_katalog, tief)


def als_buendel(angebote: list[dict], lauf: Lauf) -> list[tuple[str, Buendel]]:
    """Gerät und Bündel je Angebot; was keines ergibt, steht als Ausgang da."""
    paare = []
    for satz in angebote:
        geraet = geraetename(satz.get("strukturierter_name"))
        if not geraet:
            continue
        buendel = buendel_aus_zeile("o2", satz, geraet)
        if buendel is None:
            lauf.ausgang(
                "keine_zeilen",
                "Angebot verworfen",
                geraet=geraet,
                tarif_name=satz.get("tarif_name"),
                kundengruppe=satz.get("kundengruppe") or "Standard",
                speicher_gb=satz.get("speicher_gb"),
                farbe=satz.get("farbe"),
                laufzeit_monate=satz.get("laufzeit_monate"),
            )
            continue
        paare.append((geraet, buendel))
    return paare


def miss_nach(shop: Shop, buendel: list[Buendel], lauf: Lauf) -> list[Buendel]:
    """Füllt die Lücken, die nur die Seite des Angebots füllen kann."""
    messungen = lade_messungen()
    offen = {
        angebotsseite(b): b
        for b in buendel
        if any(luecke.startswith(NACHMESSBAR) for luecke in kosten_ueber(b).luecken)
    }
    gemessen = {u for u, m in messungen.items() if m["status"] == "gemessen"}
    nicht_erneuert = 0
    with MESSUNGEN.open("a", encoding="utf-8") as datei:
        for url in [*sorted(offen.keys() - gemessen), *veraltete(offen, messungen)]:
            if not shop.offen:
                break
            neu = messung(shop, url, offen[url])
            if url in gemessen and neu["status"] != "gemessen":
                # Der alte Wert bleibt; am nächsten Tag sind erst andere dran.
                neu = {**messungen[url], "versucht_am": HEUTE}
                nicht_erneuert += 1
            messungen[url] = {**neu, "url": url}
            datei.write(json.dumps(messungen[url], ensure_ascii=False) + "\n")
            datei.flush()
    if nicht_erneuert:
        lauf.fehler.append(f"{nicht_erneuert} alte Messungen nicht erneuert")
    if not shop.offen:
        lauf.fehler.append("o2 wehrt ab, der Rest ist nicht gelesen")
    return [mit_messung(b, messungen.get(angebotsseite(b))) for b in buendel]


def veraltete(offen: dict[str, Buendel], messungen: dict[str, dict]) -> list[str]:
    """Die Adressen, deren Messung heute erneuert wird, die älteste zuerst."""
    grenze = date.fromisoformat(HEUTE) - timedelta(days=ERNEUERN_NACH_TAGEN)
    stand = {
        url: messungen[url].get("versucht_am") or messungen[url]["gemessen_am"]
        for url in offen
        if messungen.get(url, {}).get("status") == "gemessen"
    }
    stand = {url: tag for url, tag in stand.items() if tag < grenze.isoformat()}
    return sorted(stand, key=lambda url: (stand[url], url))[:ERNEUERN_HOECHSTENS]


def lade_messungen() -> dict[str, dict]:
    """Die neueste Messung je Adresse."""
    if not MESSUNGEN.exists():
        return {}
    with MESSUNGEN.open(encoding="utf-8") as datei:
        eintraege = [json.loads(zeile) for zeile in datei if zeile.strip()]
    # Bis 02.01.2027 stand die gemessene Adresse von Young-Angeboten in `mess_url`.
    return {e.get("mess_url") or e["url"]: e for e in eintraege}


def angebotsseite(buendel: Buendel) -> str:
    """Die Seite, die genau dieses Angebot zeigt.

    Die Young-Angebote eines Geräts teilen sich eine Adresse, unter der der Shop
    sein normales Angebot zeigt; Gruppe und Tarif machen sie eindeutig."""
    url = buendel.quelle_url
    if (buendel.kundengruppe or "").lower() != "young" or re.search(r"[?&]tarif=", url):
        return url
    url = url.replace("zielgruppe=privatkunden", "zielgruppe=studenten")
    return f"{url}&tarif={buendel.tarif_id}"


def messung(shop: Shop, url: str, buendel: Buendel) -> dict:
    """Anschlusspreis und Preisphasen von der Seite, wenn sie dieses Angebot zeigt."""
    try:
        seite = o2.lies_konfiguration(shop.lies(url))
        gemessen = o2._gemessen(seite)
    except Exception as exc:  # noqa: BLE001 - die Lücke bleibt benannt
        return {"status": "fehler", "grund": f"{type(exc).__name__}: {exc}"}
    if gemessen is None or not bestaetigt(buendel, gemessen):
        return {"status": "widerspricht", "grund": "Seite zeigt ein anderes Angebot"}
    gewaehlt = next((o for o in angebotene(seite, {}) if o.get("selected")), None)
    tarif = gemessen["tarif_rate"]
    phasen = o2_phasen(
        seite,
        o2._link(gewaehlt) if gewaehlt else "",
        gemessen,
        tarif,
        {},
        gemessen=True,
    ) or phasen_aus_preiszeilen(seite, gemessen["laufzeit"], tarif)
    return {
        "status": "gemessen",
        "anschluss": gemessen["anschluss"],
        "tarif_slug": gemessen["slug"],
        "phasen": phasen,
        "gemessen_am": HEUTE,
    }


def mit_messung(buendel: Buendel, eintrag: dict | None) -> Buendel:
    """Das Bündel mit den gemessenen Werten; eine Messung gilt nur für ihren Tarif."""
    if not eintrag or eintrag["status"] != "gemessen":
        return buendel
    if (slug := eintrag.get("tarif_slug")) and slug != buendel.tarif_id:
        return buendel
    phasen = buendelphasen_aus(eintrag.get("phasen"))
    return replace(
        buendel,
        anschlusspreis=eintrag["anschluss"],
        tarif_phasen=phasen or buendel.tarif_phasen,
    )


def main() -> int:
    """Liest alle Geräte und legt Tabelle und Bericht ab."""
    lauf = Lauf("o2")
    shop = Shop(gebremstes_loch(lade_http_cfg(), lade_quellen()["o2"], lauf))
    geraete: set[str] = set()
    paare: list[tuple[str, Buendel]] = []
    try:
        katalog = shop.lies(KATALOG_URL)
        geraete = geraete_im_katalog(katalog)
        paare = als_buendel(lies_angebote(shop, katalog, lauf), lauf)
    except Exception as exc:  # noqa: BLE001 - ohne Katalog gibt es keine Zeile von heute
        lauf.fehler.append(f"Katalog: {type(exc).__name__}: {exc}")
    gelesen = {geraet for geraet, _ in paare}
    for geraet in sorted(geraete - gelesen):
        lauf.ausgang("keine_zeilen", "im Katalog, ohne lesbares Angebot", geraet=geraet)
    buendel = miss_nach(shop, [b for _, b in paare], lauf)
    zeilen = [
        tabellenzeile(b, geraet) for (geraet, _), b in zip(paare, buendel, strict=True)
    ]
    for zeile in zeilen:
        lauf.luecke(zeile["luecke"])
    lege_ab("o2", zeilen, lauf, soll=len(geraete), gelesen=len(gelesen))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
