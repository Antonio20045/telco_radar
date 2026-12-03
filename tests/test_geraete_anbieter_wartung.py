"""o2-Wartung ist ein benannter Zustand, keine Lesefehler-Meldung (Nacht 22.11.2026).

Befund: o2 beantwortete den Katalog mit 307 auf `/meta/downtime/release-we/`. Der
Sammler folgte der Weiterleitung blind und meldete „Buendelkatalog unlesbar: Expecting
value“; der Soll-Abruf stoppte an derselben Adresse mit „per robots.txt gesperrt“.
Beide Wege haben dieselbe Ursache, und die Seite nannte keine.

Ohne Netz und ohne Uhr: `http.TRANSPORT` ist ein Mock, Anfragen werden gezaehlt.
"""

from __future__ import annotations

from datetime import UTC, datetime

import httpx
import pytest
from bestand_pfad import lese_wurzel

from telco_radar.collect import http
from telco_radar.collect.geraete import laufuhr, sammle_anbieter
from telco_radar.collect.geraete.basis import GeraeteAbrufFehler
from telco_radar.collect.geraete.robots import RobotsWaechter
from telco_radar.geraete_abruf import hole_fabrik, hole_fuer_anbieter
from telco_radar.geraete_config import lade_farben, lade_katalog, lade_quellen

_WURZEL = lese_wurzel()
_JETZT = datetime(2026, 11, 22, 1, 54, tzinfo=UTC)
_ROBOTS = "User-agent: *\nDisallow: /meta/\n"
_KATALOG = "/e-shop/rest/catalog/o2shop/privatkunden/ratenzahlung/default/"
_WARTUNG = "/meta/downtime/release-we/"
_SEITE = "<html><body>Wir sind gleich wieder fuer Sie da.</body></html>"


@pytest.fixture
def netz(monkeypatch):
    """Mock-Transport mit `antwort(anfrage)`; gibt die Anfragepfade zurueck."""
    pfade: list[str] = []

    def setze(antwort):
        def handler(anfrage: httpx.Request) -> httpx.Response:
            pfade.append(anfrage.url.path)
            if anfrage.url.path == "/robots.txt":
                return httpx.Response(200, text=_ROBOTS)
            return antwort(anfrage)

        monkeypatch.setattr(http, "TRANSPORT", httpx.MockTransport(handler))
        monkeypatch.setattr(http, "_BACKOFF_WAITS", (0.0, 0.0))
        return pfade

    return setze


def _o2():
    anbieter = lade_quellen(_WURZEL).nach_name("o2")
    anbieter.rate_limit_sekunden = 0
    anbieter.einstiege = [e for e in anbieter.einstiege if e.kind == "buendel"][:1]
    return anbieter


def _sammle(anbieter):
    hole = hole_fabrik({})
    return sammle_anbieter(
        anbieter,
        lade_katalog(_WURZEL),
        lade_farben(_WURZEL),
        hole,
        "2026-11-22",
        RobotsWaechter(hole=hole),
        _JETZT,
        uhr=laufuhr(_JETZT),
    )


def _wartung(anfrage: httpx.Request) -> httpx.Response:
    if anfrage.url.path.startswith(_KATALOG):
        return httpx.Response(307, headers={"location": _WARTUNG})
    return httpx.Response(200, text=_SEITE)


def test_weiterleitung_auf_die_wartungsseite_ist_der_zustand_wartung(netz):
    netz(_wartung)
    bilanz = _sammle(_o2())
    assert bilanz.status == "wartung"
    assert "Wartung" in bilanz.grund and _WARTUNG in bilanz.grund
    assert "unlesbar" not in bilanz.grund and "robots" not in bilanz.grund
    assert bilanz.buendel == [] and not bilanz.vollstaendig


def test_die_wartungsseite_wird_nicht_abgerufen(netz):
    pfade = netz(_wartung)
    _sammle(_o2())
    assert _WARTUNG not in pfade
    assert not any(p.startswith("/meta/") for p in pfade if p != "/robots.txt")


def test_wartung_bricht_den_anbieter_ab_statt_jede_adresse_neu_zu_versuchen(netz):
    pfade = netz(_wartung)
    anbieter = _o2()
    anbieter.einstiege = [
        e
        for e in lade_quellen(_WURZEL).nach_name("o2").einstiege
        if e.kind == "buendel"
    ] * 2
    _sammle(anbieter)
    assert sum(p.startswith(_KATALOG) for p in pfade) == 1


def test_soll_abruf_meldet_wartung_statt_robots(netz):
    netz(_wartung)
    hole = hole_fuer_anbieter(
        hole_fabrik({}),
        type("A", (), {"user_agent": "", "rate_limit_sekunden": 0.0})(),
        laufuhr(_JETZT),
    )
    with pytest.raises(GeraeteAbrufFehler) as exc:
        hole("https://www.o2online.de" + _KATALOG + "x", einmalig=True)
    assert "robots" not in str(exc.value) and "Wartung" in str(exc.value)
    assert type(exc.value).__name__ == "AnbieterWartung"


def test_gegenprobe_weiterleitung_im_shop_bleibt_erlaubt(netz):
    pfade = netz(
        lambda a: (
            httpx.Response(307, headers={"location": _KATALOG + "neu"})
            if a.url.path.endswith("alt")
            else httpx.Response(200, text="{}")
        )
    )
    hole = hole_fuer_anbieter(
        hole_fabrik({}),
        type("A", (), {"user_agent": "", "rate_limit_sekunden": 0.0})(),
        laufuhr(_JETZT),
    )
    status, _ = hole("https://www.o2online.de" + _KATALOG + "alt", einmalig=True)
    assert status == 200 and pfade[-1] == _KATALOG + "neu"


def test_gegenprobe_sammler_folgt_einer_weiterleitung_im_shop(netz):
    pfade = netz(
        lambda a: (
            httpx.Response(307, headers={"location": _KATALOG + "neu"})
            if not a.url.path.endswith("neu")
            else httpx.Response(200, text="{}")
        )
    )
    bilanz = _sammle(_o2())
    assert any(p.endswith("neu") for p in pfade)
    assert bilanz.status != "wartung" and "Wartung" not in bilanz.grund
