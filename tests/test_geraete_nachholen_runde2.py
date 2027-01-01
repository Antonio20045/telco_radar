"""Prüferbefunde zu PR 213, zweite Runde: Wache für jeden Abruf, Cookie-Regeln,
Messzeit je Anbieter nach dem Nachhollauf. Ohne Netz und ohne Uhr."""

from __future__ import annotations

import warnings
from datetime import UTC, datetime

import httpx
import pytest

from telco_radar import gegenprobe as gp
from telco_radar.collect import http
from telco_radar.collect.geraete import laufuhr
from telco_radar.geraete_abruf import hole_fabrik, hole_fuer_anbieter

JETZT = datetime(2026, 11, 22, 9, 47, tzinfo=UTC)
HEUTE = "2026-11-22"
MORGENS = "2026-11-22T02:40"


def test_nachsammeln_folgt_keiner_weiterleitung_auf_die_wartungsseite(monkeypatch):
    pfade = []

    def handler(req):
        pfade.append(req.url.path)
        if req.url.path == "/robots.txt":
            return httpx.Response(200, text="User-agent: *\nDisallow: /meta/\n")
        if req.url.path.startswith("/e-shop/"):
            return httpx.Response(307, headers={"location": "/meta/downtime/x/"})
        return httpx.Response(200, text="<html>Wartung</html>")

    monkeypatch.setattr(http, "TRANSPORT", httpx.MockTransport(handler))
    monkeypatch.setattr(http, "_BACKOFF_WAITS", (0.0, 0.0))
    anbieter = type("A", (), {"user_agent": "", "rate_limit_sekunden": 0.0})()
    lies = hole_fuer_anbieter(hole_fabrik({}), anbieter, laufuhr(JETZT))
    with pytest.raises(Exception, match="Wartung"):
        lies("https://www.o2online.de/e-shop/rest/x")
    assert not any(p.startswith("/meta/") for p in pfade), pfade


def test_direkter_abruf_ohne_wache_prueft_die_wartung(monkeypatch):
    """Zum Beispiel die 1&1-SIM-only-Seite: `hole` ohne eigene Wache."""
    pfade = []

    def handler(req):
        pfade.append(req.url.path)
        if req.url.path.startswith("/meta/"):
            return httpx.Response(200, text="Wartung")
        return httpx.Response(307, headers={"location": "/meta/downtime/x/"})

    monkeypatch.setattr(http, "TRANSPORT", httpx.MockTransport(handler))
    monkeypatch.setattr(http, "_BACKOFF_WAITS", (0.0, 0.0))
    with pytest.raises(Exception, match="Wartung"):
        hole_fabrik({})("https://mobile.1und1.de/seite")
    assert not any(p.startswith("/meta/") for p in pfade), pfade


def _lauf(monkeypatch, handler, url, **kw):
    monkeypatch.setattr(http, "TRANSPORT", httpx.MockTransport(handler))
    monkeypatch.setattr(http, "_BACKOFF_WAITS", (0.0, 0.0))
    with warnings.catch_warnings():
        warnings.simplefilter("error", DeprecationWarning)
        return hole_fabrik({})(url, vor_weiterleitung=lambda z: None, **kw)


def test_cookie_geht_nicht_an_fremden_host(monkeypatch):
    gesehen = {}

    def h(req):
        gesehen[req.url.host] = req.headers.get("cookie", "")
        if req.url.host == "a.example":
            return httpx.Response(
                302,
                headers={
                    "location": "https://b.example/x",
                    "set-cookie": "sid=GEHEIM; Path=/",
                },
            )
        return httpx.Response(200, text="ok")

    _lauf(monkeypatch, h, "https://a.example/s")
    assert gesehen["b.example"] == "", gesehen


def test_pfadgebundenes_cookie_geht_nicht_auf_anderen_pfad(monkeypatch):
    gesehen = {}

    def h(req):
        gesehen[req.url.path] = req.headers.get("cookie", "")
        if req.url.path == "/s":
            return httpx.Response(
                303, headers={"location": "andere/seite", "set-cookie": "p=1; Path=/s"}
            )
        return httpx.Response(200, text="ok")

    st, _ = _lauf(monkeypatch, h, "https://a.example/s")
    assert st == 200 and gesehen["/andere/seite"] == "", gesehen


def test_relative_location_und_303_werden_zu_get(monkeypatch):
    seen = []

    def h(req):
        seen.append((req.method, str(req.url)))
        if req.url.path == "/a/b":
            return httpx.Response(
                303, headers={"location": "../c?x=1", "set-cookie": "k=1; Path=/"}
            )
        return httpx.Response(200, text="ok")

    st, _ = _lauf(monkeypatch, h, "https://a.example/a/b")
    assert st == 200 and seen[-1] == ("GET", "https://a.example/c?x=1"), seen


def test_cookie_kommt_auf_dem_zweiten_sprung_an(monkeypatch):
    def h(req):
        if req.url.path == "/1":
            return httpx.Response(
                302, headers={"location": "/2", "set-cookie": "s=1; Path=/"}
            )
        if req.url.path == "/2":
            return httpx.Response(302, headers={"location": "/3"})
        return httpx.Response(200, text=req.headers.get("cookie", "KEIN"))

    st, text = _lauf(monkeypatch, h, "https://a.example/1")
    assert text == "s=1", text


def test_messzeit_ohne_nachmessung_bleibt_wie_sie_war():
    satz = {"abgerufen_am": HEUTE, "anbieter": "o2"}
    assert gp.messzeit(MORGENS, satz) == MORGENS
    assert gp.messzeit(MORGENS, satz, {"o2": "2026-11-21T09:47"}) == MORGENS
    assert gp.messzeit(MORGENS, {**satz, "abgerufen_am": "2026-11-21"}) is None
