"""Prüferbefunde zu PR 213, zweite Runde: Wache für jeden Abruf, Cookie-Regeln,
Messzeit je Anbieter nach dem Nachhollauf. Ohne Netz und ohne Uhr."""

from __future__ import annotations

import json
import shutil
import warnings
from datetime import UTC, datetime
from types import SimpleNamespace

import httpx
import pytest
import yaml
from bestand_pfad import WURZEL, ZUSTAND

from telco_radar import gegenprobe as gp
from telco_radar import geraete_pipeline, geraete_referenzen, geraete_tarifwelt
from telco_radar.analyze.tco_store import TcoDB
from telco_radar.collect import http
from telco_radar.collect.geraete import laufuhr
from telco_radar.geraete_abruf import hole_fabrik, hole_fuer_anbieter
from telco_radar.tco_model import Buendel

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


O2 = {
    "name": "o2",
    "typ": "netzbetreiber",
    "methode": "o2_katalog",
    "basis_url": "https://www.o2online.de",
    "rate_limit_sekunden": 0,
    "einstiege": [
        {"url": "https://www.o2online.de/k", "label": "x", "kind": "buendel"}
    ],
}


def _b(anbieter):
    return Buendel(
        sku_id="apple-iphone-17-256gb-schwarz",
        anbieter=anbieter,
        tarif_name="Tarif M",
        tarif_id=f"{anbieter}:tarif-m",
        tarif_monatlich=30.0,
        geraet_zuzahlung=1.0,
        geraet_monatsrate=20.0,
        laufzeit_monate=24,
        quelle_url="https://example.test/x",
        abgerufen_am=HEUTE,
    )


def test_o2_zeile_nach_nachhollauf_zeigt_die_nachmessung_die_uebrigen_den_morgen(
    tmp_path, monkeypatch
):
    monkeypatch.delenv("TELCO_KLICK_ERGEBNISSE", raising=False)
    monkeypatch.setattr(geraete_tarifwelt, "stufe", lambda *a, **k: {"status": "aus"})
    monkeypatch.setattr(geraete_referenzen, "sammle_simonly", lambda *a, **k: ([], {}))
    root = tmp_path / "repo"
    (root / "config").mkdir(parents=True)
    for n in ("geraete_katalog.yaml", "farben.yaml", "geraete_abdeckung.yaml"):
        shutil.copy(WURZEL / "config" / n, root / "config" / n)
    (root / "config" / "geraete_quellen.yaml").write_text(
        yaml.safe_dump({"anbieter": [O2]}), encoding="utf-8"
    )
    z = root / "data" / "state"
    z.mkdir(parents=True)
    shutil.copy(ZUSTAND / "tarife.jsonl", z / "tarife.jsonl")
    tco = TcoDB(z / "geraete_tco.json")
    tco.upsert_buendel([_b(a) for a in ("Telekom", "o2")], HEUTE)
    tco.save(HEUTE, MORGENS)
    liefert_o2 = SimpleNamespace(buendel=[_b("o2")], verworfen=0, ohne_tarif=0)
    zug = SimpleNamespace(
        rohsaetze=[{"anbieter": "o2"}],
        erfassung={},
        bilanz=None,
        buendel=lambda *a: liefert_o2,
    )
    monkeypatch.setattr(geraete_pipeline, "zusammenfuehren", lambda *a, **k: zug)
    geraete_pipeline.run_geraete_stage(
        root, {}, HEUTE, jetzt=JETZT, hole=lambda u, *a, **k: (404, ""), nur=("o2",)
    )
    daten = json.loads((z / "geraete_tco.json").read_text("utf-8"))
    o2 = {"abgerufen_am": HEUTE, "anbieter": "o2"}
    telekom = {"abgerufen_am": HEUTE, "anbieter": "Telekom"}
    nach = daten.get("nachgemessen_um")
    zeit = gp.messzeit(daten["gemessen_um"], o2, nach)
    assert datetime.fromisoformat(zeit).hour == 9
    assert gp.messzeit(daten["gemessen_um"], telekom, nach) == MORGENS


def test_messzeit_ohne_nachmessung_bleibt_wie_sie_war():
    satz = {"abgerufen_am": HEUTE, "anbieter": "o2"}
    assert gp.messzeit(MORGENS, satz) == MORGENS
    assert gp.messzeit(MORGENS, satz, {"o2": "2026-11-21T09:47"}) == MORGENS
    assert gp.messzeit(MORGENS, {**satz, "abgerufen_am": "2026-11-21"}) is None
