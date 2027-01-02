"""Ruft alle Quellen gleichzeitig ab und macht aus ihren Funden Meldungen."""

from __future__ import annotations

import logging
import re
import threading
import time
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from contextlib import AbstractContextManager
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Protocol
from urllib.parse import urlsplit

from ..config import Config, Source
from ..models import Item
from .feed import lies_feed
from .fund import Fund
from .presseseite import lies_presseseite
from .register import STILLGELEGT, Quellenregister
from .schnittstelle import lies_schnittstelle
from .zuordnung import ordne_zu

log = logging.getLogger(__name__)

FEED_VERSUCHE = 3
_PAUSE_VOR_NEUEM_VERSUCH = 1.5
_BROWSER_GLEICHZEITIG = threading.BoundedSemaphore(4)
_SPERRE = re.compile(r"SchutzAntwort: Schutzantwort (\d{3})")
"""So beginnt der Fehlertext einer gesperrten Quelle, auch im Quellenregister."""


class Antwort(Protocol):
    """Was ein Server liefert."""

    content: bytes
    text: str


@dataclass(frozen=True)
class Zugang:
    """Was von außen kommt: eine Antwort, eine Seite aus dem Browser, die Frist.

    ``frist`` umschließt alle Abrufe einer Quelle, damit keine den Lauf aufhält.
    """

    hole: Callable[[Source], Antwort]
    zeige: Callable[[str], str]
    frist: Callable[[], AbstractContextManager[None]]


@dataclass(frozen=True)
class Auftrag:
    """Eine Quelle und wem ihre Meldungen zugeschrieben werden."""

    quelle: Source
    region: str
    betreiber: str | None
    herkunft: str


def sammle(
    cfg: Config, zugang: Zugang, register: Quellenregister, jetzt: datetime
) -> tuple[list[Item], list[dict[str, Any]]]:
    """Alle Meldungen und je Quelle, was aus ihr wurde; keine hält die anderen auf."""
    http = cfg.settings.get("http", {})
    meldungen: list[Item] = []
    ergebnisse = []

    def bearbeite(auftrag: Auftrag) -> tuple[list[Item], dict[str, Any]]:
        if still := register.stillgelegt(auftrag.quelle.url):
            datum = still.letzter_lauf or jetzt.date().isoformat()
            return [], _ergebnis(auftrag, STILLGELEGT, still.quarantaene_grund, datum)
        beginn = time.monotonic()
        try:
            gelesen, fehler = lies_quelle(auftrag, zugang, http, jetzt), ""
        except Exception as exc:  # noqa: BLE001 - steht als Ausfall im Protokoll
            gelesen, fehler = [], f"{type(exc).__name__}: {str(exc)[:140]}"
        status = "fail" if fehler else "ok" if gelesen else "empty"
        ergebnis = _ergebnis(auftrag, status, fehler, jetzt.date().isoformat())
        ergebnis |= {
            "count": len(gelesen),
            "seconds": round(time.monotonic() - beginn, 2),
        }
        log.info("%(status)s %(url)s: %(count)d %(error)s (%(seconds)ss)", ergebnis)
        return gelesen, ergebnis

    with ThreadPoolExecutor(int(cfg.settings.get("collect_max_workers") or 4)) as pool:
        for gelesen, ergebnis in pool.map(bearbeite, _auftraege(cfg)):
            meldungen += gelesen
            ergebnisse.append(ergebnis)
    ordne_zu(meldungen, cfg.operators)
    return meldungen, ergebnisse


def lies_quelle(
    auftrag: Auftrag, zugang: Zugang, http: dict[str, Any], jetzt: datetime
) -> list[Item]:
    """Die Meldungen einer Quelle; scheitert der Abruf, fliegt die Ausnahme."""
    quelle = auftrag.quelle
    with zugang.frist():
        funde = _lies(auftrag, zugang, http, jetzt)
    nicht = quelle.exclude_url_pattern
    host = urlsplit(quelle.url).netloc.removeprefix("www.")
    return [
        Item(
            title=fund.titel,
            url=fund.link,
            source_name=quelle.name or host,
            region=auftrag.region,
            operator=auftrag.betreiber,
            published=fund.datum,
            summary=fund.anreisser,
            origin=auftrag.herkunft,
            source_url=quelle.url,
            image_url=fund.bild,
            volltext=fund.volltext,
        )
        for fund in funde
        if not (nicht and re.search(nicht, fund.link))
    ]


def _lies(
    auftrag: Auftrag, zugang: Zugang, http: dict[str, Any], jetzt: datetime
) -> list[Fund]:
    quelle = auftrag.quelle
    if quelle.kind in ("rss", "trade_press"):
        hoechstens = int(http.get("max_entries_per_feed") or 60)
        return _lies_feed(quelle, zugang, jetzt, hoechstens)
    if quelle.kind == "json_api":
        roh = zugang.hole(quelle).content
        return lies_schnittstelle(roh, quelle.url, quelle.link_template)
    if quelle.kind == "newsroom_js":
        with _BROWSER_GLEICHZEITIG:
            seite = zugang.zeige(quelle.url)
    else:
        seite = zugang.hole(quelle).text
    hoechstens = int(http.get("max_links_per_newsroom") or 30)
    return lies_presseseite(seite, quelle, auftrag.betreiber, jetzt, hoechstens)


def _lies_feed(
    quelle: Source, zugang: Zugang, jetzt: datetime, hoechstens: int
) -> list[Fund]:
    """Manche Server schicken statt des Feeds ab und zu eine Webseite."""
    for versuch in range(1, FEED_VERSUCHE):
        try:
            return lies_feed(zugang.hole(quelle).content, jetzt, hoechstens)
        except ValueError as exc:
            log.info("%s ist kein Feed (%s), neuer Versuch", quelle.url, exc)
            time.sleep(_PAUSE_VOR_NEUEM_VERSUCH * versuch)
    return lies_feed(zugang.hole(quelle).content, jetzt, hoechstens)


def _auftraege(cfg: Config) -> list[Auftrag]:
    return [
        *(
            Auftrag(quelle, b.region_key, b.name, "operator")
            for b in cfg.operators
            for quelle in b.crawled_sources
        ),
        *(
            Auftrag(quelle, quelle.region or "global", None, "industry_news")
            for quelle in cfg.news_sources
        ),
        *(
            Auftrag(quelle, quelle.theme, quelle.name, "tech_watch")
            for quelle in cfg.tech_sources
            if quelle.crawlable
        ),
    ]


def _ergebnis(auftrag: Auftrag, status: str, fehler: str, datum: str) -> dict[str, Any]:
    """Der Eintrag im Bericht; eine Sperre trägt Status und Tag."""
    quelle = auftrag.quelle
    ergebnis = {
        "name": auftrag.betreiber or quelle.name,
        "operator": auftrag.betreiber,
        "region": auftrag.region,
        "url": quelle.url,
        "kind": quelle.kind,
        "label": quelle.label or quelle.kind,
        "origin": auftrag.herkunft,
        "status": status,
        "count": 0,
        "seconds": 0.0,
        "error": fehler,
    }
    if sperre := _SPERRE.search(fehler):
        ergebnis |= {
            "schutz": True,
            "schutz_status": int(sperre[1]),
            "schutz_datum": datum,
        }
    return ergebnis
