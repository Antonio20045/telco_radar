"""Liest aus dem HTML einer Shopseite die Lieferzeit: ohne Netz, ohne Dateien."""

from __future__ import annotations

import json
import re
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from bs4 import BeautifulSoup

from .warenkorb import Produkt, Shopseite

SOFORT_BIS_TAGE = 3
"""Shops nennen auch „1-3 Werktage“ noch „sofort lieferbar“."""

MAX_PLAUSIBLE_TAGE = 90
MAX_ZEICHEN_ORIGINALTEXT = 160

_JSON_LD = re.compile(
    r"<script[^>]*application/ld\+json[^>]*>(.*?)</script>", re.S | re.I
)
_UNSICHTBAR = ("script", "style", "noscript", "svg", "iframe")
_SATZENDE = re.compile(r"[\n·|]")
_THEMA = re.compile(r"liefer|versand|zustell|ankunft|verf[üu]gbar|lager", re.I)
_NICHT_LIEFERBAR = re.compile(
    r"nicht\s+(lieferbar|verf[üu]gbar)|ausverkauft|vorbestell", re.I
)
_SPANNE = re.compile(
    r"(\d{1,3})\s*(?:-|–|bis)\s*(\d{1,3})\s*(Werktage|Tage|Woche)", re.I
)
_EINZELWERT = re.compile(r"(\d{1,3})\s*(Werktage|Tage|Woche)", re.I)
_SOFORT = re.compile(r"sofort (?:lieferbar|versandfertig)|auf Lager", re.I)


@dataclass(frozen=True)
class Messung:
    """Eine Messung, Feld für Feld wie in ``data/state/lieferzeit.json``.

    ``quarantaene`` nennt den Grund, aus dem die Website die Messung nicht zeigt.
    """

    produkt_ref: str
    produkt_name: str
    anbieter: str
    url: str
    zeitstempel: str
    verfuegbarkeit: str
    lieferzeit_roh: str
    tage_min: int | None
    tage_max: int | None
    methode: str
    belastbarkeit: str
    plz: str
    quarantaene: str


@dataclass(frozen=True)
class _Angabe:
    """Was eine Shopseite zur Lieferzeit sagt; ohne Werte sagt sie nichts."""

    originaltext: str = ""
    verfuegbarkeit: str = ""
    tage_min: int | None = None
    tage_max: int | None = None
    methode: str = ""
    belastbarkeit: str = "niedrig"


def lies(
    html: str, seite: Shopseite, produkt: Produkt, plz: str, jetzt: datetime
) -> Messung:
    """Macht aus einer Shopseite eine Messung; schema.org gilt vor dem Fließtext."""
    angabe = _aus_schema_org(html) or _aus_text(html) or _Angabe()
    return Messung(
        produkt_ref=produkt.ref,
        produkt_name=produkt.name,
        anbieter=seite.marke,
        url=seite.url,
        zeitstempel=jetzt.isoformat(timespec="seconds"),
        verfuegbarkeit=angabe.verfuegbarkeit,
        lieferzeit_roh=angabe.originaltext,
        tage_min=angabe.tage_min,
        tage_max=angabe.tage_max,
        methode=angabe.methode,
        belastbarkeit=angabe.belastbarkeit,
        plz=plz,
        quarantaene=_mangel(angabe),
    )


def _mangel(angabe: _Angabe) -> str:
    if not angabe.originaltext:
        return "keine Lieferzeitangabe gefunden"
    if "{" in angabe.originaltext or "}" in angabe.originaltext:
        return "Platzhalter statt Wert (Seite baut per JavaScript auf)"
    if angabe.tage_max is not None and angabe.tage_max > MAX_PLAUSIBLE_TAGE:
        return f"{angabe.tage_max} Tage - unplausibel"
    return ""


def _aus_text(html: str) -> _Angabe | None:
    seite = BeautifulSoup(html, "html.parser")
    for element in seite.find_all(_UNSICHTBAR):
        element.decompose()
    for satz in _SATZENDE.split(seite.get_text("\n", strip=True)):
        # Sonst gälten auch „24 Monate Laufzeit“ und „14 Tage Widerruf“ als Lieferzeit.
        if _THEMA.search(satz) and (angabe := _aus_satz(satz)):
            return angabe
    return None


def _aus_satz(satz: str) -> _Angabe | None:
    originaltext = " ".join(satz.split())[:MAX_ZEICHEN_ORIGINALTEXT]
    if _NICHT_LIEFERBAR.search(satz):
        return _Angabe(originaltext, "nein", methode="text")
    if spanne := _SPANNE.search(satz):
        von, bis, einheit = spanne.groups()
    elif einzelwert := _EINZELWERT.search(satz):
        bis, einheit = einzelwert.groups()
        von = bis
    elif _SOFORT.search(satz):
        von, bis, einheit = "0", "0", "Tage"
    else:
        return None
    faktor = 7 if einheit.lower() == "woche" else 1
    tage_min, tage_max = int(von) * faktor, int(bis) * faktor
    return _Angabe(originaltext, _lage(tage_max), tage_min, tage_max, "text")


def _aus_schema_org(html: str) -> _Angabe | None:
    for skript in _JSON_LD.findall(html):
        try:
            daten = json.loads(skript)
        except json.JSONDecodeError:
            continue
        for knoten in _knoten(daten):
            versand = knoten.get("shippingDetails") or knoten.get(
                "OfferShippingDetails"
            )
            zeit = versand.get("deliveryTime") if isinstance(versand, dict) else None
            if isinstance(zeit, dict) and (tage := _summe_tage(zeit)):
                text = f"schema.org deliveryTime {tage[0]}-{tage[1]} Tage"
                return _Angabe(text, _lage(tage[1]), *tage, "jsonld", "hoch")
    return None


def _knoten(daten: Any) -> Iterator[dict[str, Any]]:
    """Alle Objekte eines JSON-Baums."""
    stapel = [daten]
    while stapel:
        knoten = stapel.pop()
        if isinstance(knoten, dict):
            yield knoten
            stapel.extend(knoten.values())
        elif isinstance(knoten, list):
            stapel.extend(knoten)


def _summe_tage(zeit: dict[str, Any]) -> tuple[int, int] | None:
    """Bearbeitung und Versand zusammen, als (mindestens, höchstens)."""
    tage_min = tage_max = 0
    gefunden = False
    for feld in ("handlingTime", "transitTime"):
        wert = zeit.get(feld)
        if isinstance(wert, dict):
            try:
                tage_min += int(wert.get("minValue") or 0)
                tage_max += int(wert.get("maxValue") or 0)
            except (TypeError, ValueError):
                continue
            gefunden = True
    return (tage_min, tage_max or tage_min) if gefunden else None


def _lage(tage_max: int) -> str:
    return "sofort" if tage_max <= SOFORT_BIS_TAGE else "verzoegert"
