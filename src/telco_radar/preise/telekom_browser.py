"""Liest die Preise der Telekom im Browser: jedes Gerät der Liste mit jedem Tarif.

Ohne Browser nennt die Geräteliste nur zehn Geräte. Die Produktseiten wertet
`telekom` aus. Zwischen zwei Abrufen liegen zehn Sekunden. Bleibt es bei einer
Prüfseite (202, 403, Captcha), lädt der Leser diese Seite kein zweites Mal.

Start: python -m telco_radar.preise.telekom_browser
Dauer: rund zweieinhalb Stunden.
"""

from __future__ import annotations

import json
import logging
import os
import re
import time
from types import SimpleNamespace
from typing import Any

from telco_radar.collect.geraete import telekom as shop
from telco_radar.collect.geraete.basis import GeraeteAbrufFehler
from telco_radar.collect.http import BROWSER_UA
from telco_radar.collect.schutz import ist_challenge, retry_after
from telco_radar.geraete_model import device_id
from telco_radar.tco_model import Buendel

from .lesen import Lauf, lege_ab, tabellenzeile
from .telekom import (
    TARIFE,
    Geraet,
    Seitenfehler,
    Tarif,
    UnvollstaendigeSeite,
    lies_seite,
)

log = logging.getLogger(__name__)

LISTE_URL = "https://www.telekom.de/shop/geraete/smartphones/ohne-vertrag"
LISTE_API = "https://www.telekom.de/shop/api/eshop/bff-de/productOfferings/listing"
LISTE_ABFRAGE = {
    "channel": "OneShop",
    "page": 0,
    "itemPerPage": 24,
    "filterCharacteristics": [],
    "categories": [
        {
            "id": "smartphones",
            "characteristics": [
                {"key": "eligibleMSISDN", "value": ""},
                {"key": "preferredBusinessInteraction", "value": "acquisition"},
            ],
        }
    ],
    "conditions": [],
    "magentaBenefitsEnabled": False,
    "nextMagentaFamily": {},
    "sendNonVisibleFilters": False,
    "filterSlug": "ohne-vertrag",
    "additionalDeviceRequest": False,
    "linkedTariffCategoryId": None,
    "isFunnelJourney": False,
    "buyBackApplied": True,
}
"""Dieselbe Abfrage, mit der die Seite ihre Liste nachlädt; nur `page` ändert sich."""
LISTE_SEITEN_HOECHSTENS = 5
LISTE_SKRIPT = """async ({url, kopfzeilen, abfrage}) => {
  const antwort = await fetch(url, {method: 'POST', headers: kopfzeilen,
    body: JSON.stringify(abfrage), credentials: 'include'});
  return {status: antwort.status, kopfzeilen: Object.fromEntries(antwort.headers),
    text: await antwort.text()};
}"""
SETZT_DER_BROWSER = re.compile(
    r":|cookie|host|connection|content-length|user-agent|referer|origin|"
    r"accept-encoding|te|sec-.*",
    re.IGNORECASE,
)

ABSTAND_SEKUNDEN = 10.0
NACHLADEN_MS = 5000
FRIST_MS = 60_000
IM_BROWSER_GEPRUEFT = 202
PRUEFUNG_RUNDEN = 4
"""So oft wartet der Leser `NACHLADEN_MS`, bis die Prüfung im Browser fertig ist."""
PRUEFSEITE = (202, 403, 406, 429)
SERVERFEHLER = (500, 502, 503)
PAUSEN = (10.0, 20.0)
"""Vor dem zweiten und dritten Versuch."""
LAENGSTE_PAUSE = 60.0
UNVOLLSTAENDIG_BIS = 5
"""Bleiben so viele Seiten trotz Wiederholung unvollständig, liegt es am Shop: Ab
dann ein Versuch je Seite, sonst reicht die Zeit des Laufs nicht."""


class Serverfehler(GeraeteAbrufFehler):
    """HTTP 500, 502 oder 503 ohne Prüfseite: vergeht oft nach einer Pause."""

    def __init__(self, status: int, pause: float | None) -> None:
        super().__init__(f"HTTP {status}", status=status)
        self.pause = pause or 0.0


def pruefe(status: int, kopfzeilen: dict, text: str) -> None:
    """Löst eine Ausnahme aus, wenn die Antwort keine brauchbare Seite ist."""
    antwort = SimpleNamespace(
        headers={k.lower(): v for k, v in kopfzeilen.items()},
        status_code=status,
        text=text,
    )
    if status in PRUEFSEITE or ist_challenge(antwort):
        raise GeraeteAbrufFehler(
            f"HTTP {status}, Prüfseite", status=status, schutz=True
        )
    if status in SERVERFEHLER:
        raise Serverfehler(status, retry_after(antwort))
    if not 200 <= status < 300:
        raise GeraeteAbrufFehler(f"HTTP {status}", status=status)


def mit_wiederholung(versuch: Any, versuche: int = 1 + len(PAUSEN)) -> Any:
    """Wiederholt nur Serverfehler und unvollständige Seiten, nie eine Prüfseite."""
    for pause in (*PAUSEN[: versuche - 1], None):
        try:
            return versuch()
        except (Serverfehler, UnvollstaendigeSeite) as exc:
            verlangt = getattr(exc, "pause", 0.0)
            if pause is None or verlangt > LAENGSTE_PAUSE:
                raise
            log.warning("Telekom: %s, neuer Versuch", exc)
            time.sleep(max(pause, verlangt))
        finally:
            time.sleep(ABSTAND_SEKUNDEN)
    raise AssertionError("unerreichbar")


def lade(seite: Any, url: str) -> str:
    """Der Text der Seite, wie der Shop ihn schickt.

    Nicht `seite.content()`: Der Browser schreibt die eingebetteten Daten verändert
    zurück, und sie lassen sich nicht mehr lesen. Der erste Abruf von einem neuen
    Rechner bringt oft nur eine Prüfung (202), die der Browser ausführt; danach lädt
    sich die Seite selbst neu. Es zählt deshalb die letzte Antwort."""
    antworten = []

    def merke(antwort: Any) -> None:
        if (
            antwort.request.is_navigation_request()
            and antwort.frame == seite.main_frame
        ):
            antworten.append(antwort)

    seite.on("response", merke)
    try:
        seite.goto(url, wait_until="domcontentloaded", timeout=FRIST_MS)
        for _ in range(PRUEFUNG_RUNDEN):
            seite.wait_for_timeout(NACHLADEN_MS)
            if antworten[-1].status != IM_BROWSER_GEPRUEFT:
                break
    finally:
        seite.remove_listener("response", merke)
    antwort = antworten[-1]
    try:
        text = antwort.body().decode("utf-8", errors="replace")
    except Exception as exc:
        raise UnvollstaendigeSeite(f"Antwort nicht lesbar: {exc}") from exc
    pruefe(antwort.status, antwort.headers, text)
    return text


def lies_geraeteliste(seite: Any, lauf: Lauf) -> list[Geraet]:
    """Alle Geräte der Liste. Ist sie unvollständig, gilt kein Gerät als weg."""
    kopfzeilen: dict[str, str] = {}

    def merke(anfrage: Any) -> None:
        if anfrage.url.startswith(LISTE_API):
            kopfzeilen.update(anfrage.headers)

    # Ohne die Kopfzeilen, die die Seite selbst mitschickt, antwortet die Liste mit 500.
    seite.on("request", merke)
    html = mit_wiederholung(lambda: lade(seite, LISTE_URL))
    eintraege: list[dict] = []
    gesamt = None
    for nummer in range(LISTE_SEITEN_HOECHSTENS):
        teil = mit_wiederholung(lambda n=nummer: _listenseite(seite, n, kopfzeilen))
        gesamt = teil.get("resultCount")
        eintraege += teil.get("data") or []
        if not teil.get("data") or len(eintraege) >= (gesamt or 0):
            break
    links = shop._produktlinks(html, LISTE_URL)
    geraete = {}
    for eintrag in eintraege:
        name = str(eintrag.get("name") or "").strip()
        if name and name not in geraete:
            marke = str(eintrag.get("brandSlug") or "").strip()
            url = _produktadresse(eintrag, links)
            geraete[name] = Geraet(name, device_id(marke, name), url)
    if gesamt is None or gesamt > len(geraete):
        grund = f"Geräteliste unvollständig: {len(geraete)} von {gesamt}"
        lauf.fehler.append(grund)
        lauf.ausgang("fehler", grund)
    return list(geraete.values())


def _listenseite(seite: Any, nummer: int, kopfzeilen: dict) -> dict:
    eigene = {k: v for k, v in kopfzeilen.items() if not SETZT_DER_BROWSER.fullmatch(k)}
    antwort = seite.evaluate(
        LISTE_SKRIPT,
        {
            "url": LISTE_API,
            "kopfzeilen": {"content-type": "application/json"} | eigene,
            "abfrage": LISTE_ABFRAGE | {"page": nummer},
        },
    )
    pruefe(antwort["status"], antwort["kopfzeilen"], antwort["text"])
    return json.loads(antwort["text"])


def _produktadresse(eintrag: dict, links: list[str]) -> str:
    """Die Adresse des Geräts ohne Variante, möglichst wie der Shop sie verlinkt."""
    marke, produkt = eintrag.get("brandSlug"), eintrag.get("productSlug")
    url = shop._passende_adresse(eintrag, links)
    if not url and marke and produkt:
        url = f"https://www.telekom.de/shop/geraet/{marke}/{produkt}/"
    url = url.split("?")[0].rstrip("/")
    return re.sub(r"/[^/]+-\d+-(gb|tb)$", "", url, flags=re.IGNORECASE) + "/"


class Leser:
    """Liest Produktseiten und merkt sich, wie viele unvollständig blieben."""

    def __init__(self, seite: Any, lauf: Lauf) -> None:
        self._seite = seite
        self._lauf = lauf
        self._unvollstaendig = 0

    def lies(self, geraet: Geraet, tarif: Tarif) -> list[Buendel]:
        """Alle Zahlweisen eines Geräts mit einem Tarif."""
        url = tarif.seite(geraet)
        versuche = 1 if self._unvollstaendig >= UNVOLLSTAENDIG_BIS else 1 + len(PAUSEN)
        try:
            return mit_wiederholung(
                lambda: lies_seite(
                    lade(self._seite, url), url, geraet, tarif, self._lauf
                ),
                versuche,
            )
        except Seitenfehler as exc:
            self._unvollstaendig += isinstance(exc, UnvollstaendigeSeite)
            self._nicht_gelesen("keine_zeilen", str(exc), geraet, tarif)
        except Exception as exc:  # noqa: BLE001 - eine Seite hält die anderen nicht auf
            gesperrt = isinstance(exc, GeraeteAbrufFehler) and exc.schutz
            grund = f"{type(exc).__name__}: {exc}"
            self._nicht_gelesen(
                "blockiert" if gesperrt else "fehler", grund, geraet, tarif
            )
        return []

    def _nicht_gelesen(
        self, art: str, grund: str, geraet: Geraet, tarif: Tarif
    ) -> None:
        self._lauf.fehler.append(f"{geraet.name}, {tarif.name}: {grund}")
        self._lauf.ausgang(
            art,
            grund,
            geraet=geraet.name,
            tarif_name=tarif.name,
            kundengruppe="young" if tarif.jung else "Standard",
        )


def oeffne_seite(playwright: Any) -> Any:
    """Ein Browserfenster, das keine Bilder und Schriften lädt."""
    proxy = os.environ.get("https_proxy")
    argumente = [
        "--no-sandbox",
        "--disable-dev-shm-usage",
        "--disable-gpu",
        "--disable-blink-features=AutomationControlled",
        "--disable-http2",
        *(["--ignore-certificate-errors"] if proxy else []),
    ]
    browser = playwright.chromium.launch(
        headless=True,
        args=argumente,
        proxy={"server": proxy} if proxy else None,
    )
    seite = browser.new_page(
        user_agent=BROWSER_UA,
        viewport={"width": 1366, "height": 900},
        locale="de-DE",
    )
    seite.route(
        "**/*",
        lambda anfrage: (
            anfrage.abort()
            if anfrage.request.resource_type in {"image", "media", "font"}
            else anfrage.continue_()
        ),
    )
    return seite


def main() -> int:
    """Liest alle Geräte und legt Tabelle und Bericht ab."""
    from playwright.sync_api import sync_playwright

    lauf = Lauf("Telekom")
    zeilen: list[dict] = []
    gelesen = 0
    with sync_playwright() as playwright:
        seite = oeffne_seite(playwright)
        geraete = lies_geraeteliste(seite, lauf)
        leser = Leser(seite, lauf)
        for geraet in geraete:
            buendel = [b for tarif in TARIFE for b in leser.lies(geraet, tarif)]
            zeilen += [tabellenzeile(b, geraet.name) for b in buendel]
            gelesen += bool(buendel)
            print(f"{geraet.name}: {len(buendel)} Zeilen", flush=True)
    for zeile in zeilen:
        lauf.luecke(zeile["luecke"])
    lege_ab("telekom", zeilen, lauf, soll=len(geraete), gelesen=gelesen)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
