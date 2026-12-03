"""Bausteine der Kundenwege, die mehrere Bündel auf einer Seite lesen.

Ein Weg (``gegenprobe_wege.Weg``) bekommt die Bündel eines Seitenbesuchs und gibt
nach jeder Wahl ein Bündel mit dem Text vorab zurück (``Schritte``); Adressen lädt er
nur über ``Oeffnen``, damit der Aufrufer robots.txt und den Abstand zum Host einhält.
"""

from __future__ import annotations

import time
from collections.abc import Callable, Iterator
from datetime import datetime
from typing import TYPE_CHECKING
from urllib.parse import urljoin, urlsplit

from ...gegenprobe import GRUND_ROBOTS
from . import gegenprobe_browser as browser
from .gegenprobe_browser import NichtPruefbar, Wartung, ist_wartung
from .robots import RobotsWaechter, host_von

if TYPE_CHECKING:
    from playwright.sync_api import Page

HOECHSTE_TARIFKACHELN = 8
WARTEN_MS = 8_000
"""So lange wartet ein Weg, bis die Seite eine Wahl sichtbar übernommen hat."""
TAKT_MS = 250

Oeffnen = Callable[["Page", str], None]
"""Lädt eine Adresse; der Aufrufer hält dabei robots.txt und den Abstand ein."""
Schritte = Iterator[tuple[dict, "str | NichtPruefbar"]]
"""Je gewähltes Bündel: der Text vorab (oft leer) oder warum es nicht wählbar war."""


def norm(text: str) -> str:
    """Nur Buchstaben und Ziffern, klein (Tarifnamen vergleichen)."""
    return "".join(z for z in text.lower() if z.isalnum())


def warte_bis(seite: Page, bedingung: Callable[[], bool]) -> bool:
    """Prüft ``bedingung`` alle ``TAKT_MS`` bis ``WARTEN_MS``; ob sie eintrat."""
    for _ in range(WARTEN_MS // TAKT_MS):
        if bedingung():
            return True
        seite.wait_for_timeout(TAKT_MS)
    return bedingung()


def nach_tarif(
    gruppe: list[dict], schluessel: Callable[[str], str]
) -> dict[str, list[dict]]:
    """Die Bündel einer Gruppe je Tarifname (``schluessel``); Farben desselben
    Speichers teilen eine Tarifauswahl und damit eine Lesung."""
    out: dict[str, list[dict]] = {}
    for b in gruppe:
        out.setdefault(schluessel(b.get("tarif_name") or ""), []).append(b)
    return out


def nicht_zur_wahl(offen: dict[str, list[dict]]) -> Schritte:
    """Die Bündel, deren Tarif der Besuch auf der Tarifauswahl nicht fand."""
    for liste in offen.values():
        for b in liste:
            grund = (
                f"Tarif {b.get('tarif_name')} steht auf der Tarifauswahl nicht zur Wahl"
            )
            yield b, NichtPruefbar(grund)


VORPRUEFUNG_S = 300.0
"""So selten fragt ``tor`` bei einem Wartungshost nach (ein Abruf je 5 Minuten und
Job, bei 21 s je o2-Besuch etwa jeder 14.; mit dem Abstand von 20 s bei vier Teilen
rund 7 % Zeit)."""


def vorpruefung(url: str, kennung: str) -> None:
    """Ein Abruf der Adresse OHNE Umleitung (ehrliche ``kennung``, robots.txt hat der
    Aufrufer geprüft): zeigt die Antwort per 30x auf einen Wartungspfad, wirft sie
    ``Wartung`` mit dem Ziel, das nie abgerufen wird."""
    from .. import http

    try:
        antwort = http.get(
            url, headers={"User-Agent": kennung}, timeout=20, follow_redirects=False
        )
    except http.HttpFehler as problem:
        raise NichtPruefbar(f"Vorabfrage gescheitert: {problem!r}") from problem
    ziel = urljoin(url, antwort.headers.get("location", ""))
    if 300 <= antwort.status_code < 400 and ist_wartung(ziel):
        fehler = Wartung(f"Shop in Wartung ({urlsplit(ziel).path})")
        fehler.seite = ziel
        raise fehler


def tor(
    kennung: str,
    mindestabstand_s: float,
    jetzt: Callable[[], datetime],
    teile: int = 1,
    teil: int = 1,
) -> Callable[[str], None]:
    """Was vor jedem Laden einer Adresse gilt (``Oeffnen``): robots.txt, abgerufen mit
    ehrlicher ``kennung``, erlaubt die Adresse zur Zeit ``jetzt()`` (sonst
    ``NichtPruefbar``), und seit dem letzten Laden beim selben Host liegt der
    Crawl-delay oder ``mindestabstand_s``, mal ``teile``: so viele Jobs desselben Hosts
    laufen gleichzeitig (``gegenprobe_umlauf``) und fragen zusammen nicht öfter an als
    einer. Teil ``teil`` wartet vor dem ersten Laden eines Hosts ``teil`` - 1 Abstände:
    gleichzeitig gestartete Teile laden nie dichter als der Einzel-Abstand."""
    from .. import http

    def hole(url: str) -> tuple[int, str]:
        antwort = http.get(
            url, headers={"User-Agent": kennung}, timeout=20, follow_redirects=True
        )
        return antwort.status_code, antwort.text

    robots = RobotsWaechter(hole)
    zuletzt: dict[str, float] = {}
    vorab: dict[str, float] = {}

    def vor_laden(url: str) -> None:
        darf, grund = robots.darf(url, jetzt())
        if not darf:
            raise NichtPruefbar(f"{GRUND_ROBOTS}: {grund}")
        host = host_von(url)
        einzeln = robots.abstand(url, mindestabstand_s)
        if host in zuletzt:
            warte = zuletzt[host] + einzeln * teile
        else:
            warte = time.monotonic() + einzeln * (teil - 1)
        time.sleep(max(0.0, warte - time.monotonic()))
        zuletzt[host] = time.monotonic()
        if host in browser.WARTUNGSHOSTS and (
            host not in vorab or zuletzt[host] - vorab[host] >= VORPRUEFUNG_S
        ):
            vorpruefung(url, kennung)
            vorab[host] = zuletzt[host]
            time.sleep(einzeln * teile)
            zuletzt[host] = time.monotonic()

    return vor_laden
