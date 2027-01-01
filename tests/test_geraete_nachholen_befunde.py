"""Prüferbefunde zu PR 213: Weiterleitung, Messzeit, Fehler im Teil-Lauf, belegte Lücke.

Ohne Netz und ohne Uhr; ``http.TRANSPORT`` ist ein Mock.
"""

from __future__ import annotations

from datetime import UTC, datetime

import httpx
from bestand_pfad import lese_wurzel

from telco_radar.collect import http
from telco_radar.collect.geraete import laufuhr, sammle_anbieter
from telco_radar.collect.geraete.robots import RobotsWaechter
from telco_radar.geraete_abruf import hole_fabrik
from telco_radar.geraete_config import lade_farben, lade_katalog, lade_quellen

HEUTE = "2026-11-22"
JETZT = datetime(2026, 11, 22, 1, 54, tzinfo=UTC)
KATALOG = "/e-shop/rest/catalog/o2shop/privatkunden/ratenzahlung/default/"


def _netz(monkeypatch, handler):
    pfade: list[str] = []

    def mit_protokoll(req: httpx.Request) -> httpx.Response:
        pfade.append(req.url.path)
        return handler(req)

    monkeypatch.setattr(http, "TRANSPORT", httpx.MockTransport(mit_protokoll))
    monkeypatch.setattr(http, "_BACKOFF_WAITS", (0.0, 0.0))
    return pfade


def _o2_sammeln():
    w = lese_wurzel()
    anbieter = lade_quellen(w).nach_name("o2")
    anbieter.rate_limit_sekunden = 0
    anbieter.einstiege = [e for e in anbieter.einstiege if e.kind == "buendel"][:1]
    hole = hole_fabrik({})
    return sammle_anbieter(
        anbieter,
        lade_katalog(w),
        lade_farben(w),
        hole,
        HEUTE,
        RobotsWaechter(hole=hole),
        JETZT,
        uhr=laufuhr(JETZT),
    )


def test_cookie_einer_weiterleitung_kommt_beim_naechsten_sprung_an(monkeypatch):
    def handler(req):
        if req.url.path == "/start":
            return httpx.Response(
                302, headers={"location": "/ziel", "set-cookie": "sid=1; Path=/"}
            )
        if req.url.path == "/ziel":
            if "sid=1" in req.headers.get("cookie", ""):
                return httpx.Response(200, text="OK-MIT-COOKIE")
            return httpx.Response(302, headers={"location": "/start"})
        return httpx.Response(404)

    _netz(monkeypatch, handler)
    hole = hole_fabrik({})
    antwort = hole("https://shop.example/start", vor_weiterleitung=lambda ziel: None)
    assert antwort == (200, "OK-MIT-COOKIE")


def test_umleitungsziel_unter_gesperrtem_pfad_wird_nicht_abgerufen(monkeypatch):
    def handler(req):
        if req.url.path == "/robots.txt":
            return httpx.Response(200, text="User-agent: *\nDisallow: /meta/\n")
        if req.url.path.startswith(KATALOG):
            return httpx.Response(
                307, headers={"location": "/meta/maintenance/geplant/"}
            )
        return httpx.Response(200, text="<html>Wartung</html>")

    pfade = _netz(monkeypatch, handler)
    _o2_sammeln()
    assert not any(p.startswith("/meta/") for p in pfade), pfade


def test_host_weit_in_wartung_ist_status_wartung_und_wirft_nicht(monkeypatch):
    def handler(req):
        if req.url.path.startswith("/meta/"):
            return httpx.Response(200, text="<html>Wartung</html>")
        return httpx.Response(307, headers={"location": "/meta/downtime/release-we/"})

    pfade = _netz(monkeypatch, handler)
    bilanz = _o2_sammeln()
    assert bilanz.status == "wartung", (bilanz.status, bilanz.grund)
    assert not any(p.startswith("/meta/") for p in pfade)
