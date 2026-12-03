"""Prüferbefunde zu PR 213: Weiterleitung, Messzeit, Fehler im Teil-Lauf, belegte Lücke.

Ohne Netz und ohne Uhr; ``http.TRANSPORT`` ist ein Mock.
"""

from __future__ import annotations

import json
import shutil
from datetime import UTC, datetime

import httpx
import pytest
import yaml
from bestand_pfad import WURZEL, ZUSTAND, lese_wurzel

from telco_radar import (
    geraete_lauf,
    geraete_pipeline,
    geraete_referenzen,
    geraete_tarifwelt,
)
from telco_radar import geraete_nachtlauf as nl
from telco_radar.analyze.buendel_abdeckung import lade_pflicht, pruefe
from telco_radar.analyze.tco_store import TcoDB
from telco_radar.collect import http
from telco_radar.collect.geraete import laufuhr, sammle_anbieter
from telco_radar.collect.geraete.robots import RobotsWaechter
from telco_radar.gegenprobe import messzeit as gp_messzeit
from telco_radar.geraete_abruf import hole_fabrik
from telco_radar.geraete_config import lade_farben, lade_katalog, lade_quellen
from telco_radar.geraete_nachholen import offene_pflichtanbieter
from telco_radar.tco_model import Buendel

HEUTE = "2026-11-22"
MORGENS = "2026-11-22T02:40"
JETZT = datetime(2026, 11, 22, 1, 54, tzinfo=UTC)
KATALOG = "/e-shop/rest/catalog/o2shop/privatkunden/ratenzahlung/default/"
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
VF = {
    "name": "Vodafone",
    "typ": "netzbetreiber",
    "methode": "vodafone_api",
    "basis_url": "https://www.vodafone.de",
    "rate_limit_sekunden": 0,
    "einstiege": [{"url": "https://www.vodafone.de/k", "label": "x", "kind": "static"}],
}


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


@pytest.fixture
def wurzel(tmp_path, monkeypatch):
    monkeypatch.delenv("TELCO_KLICK_ERGEBNISSE", raising=False)
    monkeypatch.setattr(geraete_tarifwelt, "stufe", lambda *a, **k: {"status": "aus"})
    monkeypatch.setattr(geraete_referenzen, "sammle_simonly", lambda *a, **k: ([], {}))
    root = tmp_path / "repo"
    (root / "config").mkdir(parents=True)
    for n in ("geraete_katalog.yaml", "farben.yaml", "geraete_abdeckung.yaml"):
        shutil.copy(WURZEL / "config" / n, root / "config" / n)
    (root / "config" / "geraete_quellen.yaml").write_text(
        yaml.safe_dump({"anbieter": [O2, VF]}), encoding="utf-8"
    )
    z = root / "data" / "state"
    z.mkdir(parents=True)
    shutil.copy(ZUSTAND / "tarife.jsonl", z / "tarife.jsonl")
    tco = TcoDB(z / "geraete_tco.json")
    tco.upsert_buendel(
        [_b(a) for a in ("Telekom", "Vodafone", "1&1", "congstar")], HEUTE
    )
    tco.save(HEUTE, MORGENS)
    return root


def test_messzeit_der_uebrigen_anbieter_bleibt_der_morgen(wurzel):
    jetzt = datetime(2026, 11, 22, 9, 47, tzinfo=UTC)
    geraete_pipeline.run_geraete_stage(
        wurzel,
        {},
        HEUTE,
        jetzt=jetzt,
        hole=lambda u, *a, **k: (404, ""),
        nur=("o2",),
    )
    daten = json.loads((wurzel / "data/state/geraete_tco.json").read_text("utf-8"))
    assert daten["gemessen_um"] == MORGENS
    assert "o2" not in (daten.get("nachgemessen_um") or {}), "o2 lieferte nichts"


def test_voller_lauf_loescht_die_nachmessung(wurzel):
    tco = TcoDB(wurzel / "data/state/geraete_tco.json")
    tco.messzeit["nachgemessen_um"] = "2026-11-22T09:47"
    tco.save(HEUTE, "2026-11-22T10:00")
    daten = json.loads((wurzel / "data/state/geraete_tco.json").read_text("utf-8"))
    assert daten["gemessen_um"] == "2026-11-22T10:00"
    assert "nachgemessen_um" not in daten


def test_fehler_im_teil_lauf_loescht_nicht_die_zaehlung_des_morgens(
    tmp_path, monkeypatch
):
    z = tmp_path / "data" / "state"
    z.mkdir(parents=True)
    morgens = {
        "bilanz": {"anbieter": [{"anbieter": "Telekom", "listungen": 5}]},
        "vollstaendigkeit": {
            "datum": HEUTE,
            "gezaehlt_um": "t",
            "fehler": None,
            "anbieter": [
                {"name": "Telekom", "marke": "morgens"},
                {"name": "o2", "marke": "leer"},
            ],
        },
    }
    geraete_lauf.schreibe(z, HEUTE, morgens)

    def boese(*a, **k):
        raise RuntimeError("Zaehlung kaputt")

    monkeypatch.setattr(nl.geraete_soll, "zaehle_alle", boese)
    monkeypatch.setattr(nl, "lade_katalog", lambda r: type("K", (), {"geraete": []})())
    monkeypatch.setattr(nl, "lade_quellen", lambda r: None)
    teil = {"nur": ["o2"], "anbieter": [{"anbieter": "o2"}]}
    geraete_pipeline.abgesichert(
        lambda: nl.schliesse_ab(
            tmp_path,
            HEUTE,
            teil,
            lambda u: (404, ""),
            lambda: 1e6,
            10.0,
            lambda: datetime(2026, 11, 22, 9, 50, tzinfo=UTC),
            ("o2",),
        ),
        lambda exc: nl.schreibe_fehler(tmp_path, HEUTE, teil, exc, ("o2",)),
    )
    danach = geraete_lauf.lies(z, HEUTE)
    assert {a["name"] for a in danach["vollstaendigkeit"]["anbieter"]} == {
        "Telekom",
        "o2",
    }
    assert "Zaehlung kaputt" in danach["bilanz"]["nachgeholt"][-1]["fehler"]


def test_belegt_unerreichbarer_pflichtanbieter_loest_kein_nachholen_aus(tmp_path):
    cfg = yaml.safe_load(
        (WURZEL / "config" / "geraete_abdeckung.yaml").read_text("utf-8")
    )
    cfg["belegte_luecken"] = [
        {
            "anbieter": "o2",
            "grund": "Anbieter nicht erreichbar: dauerhaft in Wartung (gemessen)",
            "geprueft": "2026-11-21",
            "bis": "2026-11-28",
        }
    ]
    (tmp_path / "config").mkdir()
    pfad = tmp_path / "config" / "geraete_abdeckung.yaml"
    pfad.write_text(yaml.safe_dump(cfg, allow_unicode=True), "utf-8")
    bestand = [
        {
            "id": f"{a}-1",
            "anbieter": a,
            "sku_id": "apple-iphone-17-256gb-schwarz",
            "last_verified": HEUTE,
            "zustand": "neu",
        }
        for a in ("Telekom", "Vodafone", "1&1", "congstar")
    ]
    waechter = pruefe({"updated": HEUTE, "buendel": bestand}, [], lade_pflicht(pfad))
    assert not [b for b in waechter.befunde if b.art == "anbieter_leer"]
    assert offene_pflichtanbieter(bestand, HEUTE, tmp_path) == []


def test_o2_zeile_vom_morgen_bekommt_nicht_die_zeit_eines_leeren_nachholens(wurzel):
    """o2 lieferte morgens 02:40 EINE Zeile (Teilausfall); der Nachhollauf liest nichts
    (404) und darf nachgemessen_um[o2] nicht setzen: die Zeile ist von 02:40."""
    z = wurzel / "data" / "state"
    tco = TcoDB(z / "geraete_tco.json")
    tco.upsert_buendel([_b("o2")], HEUTE)
    tco.save(HEUTE, MORGENS)
    jetzt = datetime(2026, 11, 22, 9, 47, tzinfo=UTC)
    geraete_pipeline.run_geraete_stage(
        wurzel, {}, HEUTE, jetzt=jetzt, hole=lambda u, *a, **k: (404, ""), nur=("o2",)
    )
    daten = json.loads((z / "geraete_tco.json").read_text("utf-8"))
    zeile = [b for b in daten["buendel"] if b["anbieter"] == "o2"][0]
    assert zeile["abgerufen_am"] == HEUTE
    angezeigt = gp_messzeit(
        daten.get("gemessen_um"),
        {"abgerufen_am": HEUTE, "anbieter": "o2"},
        daten.get("nachgemessen_um"),
    )
    assert angezeigt.startswith("2026-11-22T02:40"), (
        f"Zeile ist von 02:40, Seite zeigt {angezeigt}"
    )
