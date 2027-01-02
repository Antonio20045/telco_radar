"""Nach einer Sperre fragt niemand mit anderer Kennung noch einmal."""

from __future__ import annotations

import importlib.util
import logging
from pathlib import Path

import httpx
import pytest

from telco_radar.collect import http


def _rescue():
    pfad = Path(__file__).resolve().parents[1] / "scripts" / "rescue_sources.py"
    spec = importlib.util.spec_from_file_location("rescue_sources_test", pfad)
    modul = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modul)
    return modul


@pytest.fixture
def naht(monkeypatch):
    gesehen: list[httpx.Request] = []

    def setze(antwort: httpx.Response) -> list[httpx.Request]:
        def antworte(anfrage: httpx.Request) -> httpx.Response:
            gesehen.append(anfrage)
            return antwort

        monkeypatch.setattr(http, "TRANSPORT", httpx.MockTransport(antworte))
        monkeypatch.setattr(http, "_gate", http.HostGate(max_parallel=1_000_000))
        return gesehen

    return setze


@pytest.mark.parametrize("status", [403, 406, 429])
def test_rescue_wechselt_nach_sperre_weder_kennung_noch_header(naht, status, caplog):
    gesehen = naht(httpx.Response(status, text="gesperrt"))
    with caplog.at_level(logging.WARNING):
        assert _rescue()._get("https://beispiel.example/feed") is None
    assert len(gesehen) == 1
    assert gesehen[0].headers["user-agent"] == http.BOT_UA
    assert any("SchutzAntwort" in m for m in caplog.messages)


def test_rescue_holt_eine_freie_seite_mit_ehrlicher_kennung(naht):
    gesehen = naht(httpx.Response(200, text="<html></html>"))
    antwort = _rescue()._get("https://beispiel.example/")
    assert antwort is not None and antwort.status_code == 200
    assert [a.headers["user-agent"] for a in gesehen] == [http.BOT_UA]


def test_rescue_404_ist_keine_sperre_und_gibt_none(naht, caplog):
    naht(httpx.Response(404, text="weg"))
    with caplog.at_level(logging.WARNING):
        assert _rescue()._get("https://beispiel.example/x") is None
    assert not any("SchutzAntwort" in m for m in caplog.messages)


@pytest.mark.parametrize("status", [401, 451])
def test_cf_mitigated_unter_500_ist_schutzantwort_ohne_wiederholung(
    monkeypatch, status
):
    gesehen: list[httpx.Request] = []

    def antworte(anfrage: httpx.Request) -> httpx.Response:
        gesehen.append(anfrage)
        return httpx.Response(status, headers={"cf-mitigated": "challenge"})

    monkeypatch.setattr(http, "TRANSPORT", httpx.MockTransport(antworte))
    monkeypatch.setattr(http, "_gate", http.HostGate(max_parallel=1_000_000))
    with pytest.raises(http.SchutzAntwort):
        http.fetch("https://gesperrt.example/feed", {"user_agent": http.BOT_UA})
    assert len(gesehen) == 1
