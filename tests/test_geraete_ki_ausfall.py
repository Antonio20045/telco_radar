"""KI-Ausfall ist keine „keine Wahl“ und kein „kein Preis“ (Nachtlauf 07.12.2026).

Vorher: Antwortete die KI bei Frage A nicht oder unbrauchbar, blieb ``achsen`` leer,
das Gerät bekam eine Kombination ohne Wahl, ``geklickt=True`` und hieß „1/1
geklickt, 0 belegt“ (expert, mobilcom-debitel, Norma Connect). Jetzt: eigene
Ausnahme ``KiAusfall``, das Gerät steht als ``fehler = ki_ausfall`` da, wird nicht
als geklickt gezählt, kommt ans Ende der Warteschlange und wird später wiederholt.
Dazu die Schlüssel: Kimi über vier NVIDIA-Schlüssel, ein unbrauchbarer eigener
Schlüssel geht an den nächsten Kimi-Schlüssel, nicht an Gemini.
"""

from __future__ import annotations

import argparse
import json
from dataclasses import dataclass
from pathlib import Path

import httpx
import pytest
import yaml

from scripts import geraete_methode as skript
from telco_radar.analyze import geraete_ki, llm, llm_frei, llm_warten
from telco_radar.analyze.geraete_ki import Ki
from telco_radar.collect import eine_methode_geraet as mg
from telco_radar.collect import eine_methode_text as em
from telco_radar.collect.eine_methode import KI_AUSFALL, KiAusfall, bericht
from telco_radar.config import load_config

REPO = Path(__file__).resolve().parents[1]
KIMI = "moonshotai/kimi-k3.1-pro"


class _Seite:
    url = "https://shop.test/geraet"

    def screenshot(self, **_k: object) -> None:
        return None


class _Browser:
    seite = _Seite()

    def oeffne(self, _url: str) -> bool:
        return True


def _o(text: str) -> dict:
    return {"text": text, "achse": "speicher", "stufe": 0, "einmal": False, "weg": []}


def _geraet(ergebnis: dict, tmp_path: Path) -> None:
    mg.geraet(_Browser(), None, ergebnis, tmp_path, 99, 1, float("inf"), lambda: None)


def test_ki_ausfall_bei_frage_a_ist_kein_geklicktes_geraet(tmp_path, monkeypatch):
    def achsen(_b, _ki):
        raise KiAusfall("keine Antwort: retryable status 429")

    geklickt: list = []
    monkeypatch.setattr(mg, "achsen", achsen)
    monkeypatch.setattr(mg, "klicke_kombi", lambda *_a: geklickt.append(1) or True)
    ergebnis: dict = {"url": "u", "soll": 0, "kombinationen": []}
    _geraet(ergebnis, tmp_path)
    assert ergebnis["fehler"] == KI_AUSFALL
    assert ergebnis["kombinationen"] == []
    assert ergebnis["soll"] == 0
    assert "achsen" not in ergebnis
    assert geklickt == []
    text = bericht([ergebnis], _StandKi(), 60)
    assert "| u | ki_ausfall | 0 | 0/0 | 0 | 1 |" in text
    assert "KI-Ausfall (nicht gezählt, nicht geklickt): 1 Geräte" in text


class _StandKi:
    modell = "nvidia:kimi"
    messung: list = []


def test_ki_ausfall_beim_lesen_zaehlt_die_kombination_nicht_und_wiederholt_nur_sie(
    tmp_path, monkeypatch
):
    monkeypatch.setattr(
        mg, "achsen", lambda _b, _ki: {"speicher": [_o("128"), _o("256")]}
    )
    monkeypatch.setattr(mg, "uebernommen", lambda _b, _k: True)
    monkeypatch.setattr(mg, "kasten_finden", lambda _b, _k: None)
    geklickt: list[list[str]] = []

    def klicke(_b, _ki, kombi):
        geklickt.append([o["text"] for o in kombi])
        return True

    antworten = iter([KiAusfall("503"), "ok", "ok"])

    def lies(_b, _ki):
        a = next(antworten)
        if isinstance(a, Exception):
            raise a
        return {
            "werte": {"kasten": "9 €", "heute_eur": 9},
            "nicht_belegt": [],
            "belegt": True,
        }

    monkeypatch.setattr(mg, "klicke_kombi", klicke)
    monkeypatch.setattr(mg, "lies", lies)
    ergebnis: dict = {"url": "u", "soll": 0, "kombinationen": []}
    _geraet(ergebnis, tmp_path)
    assert ergebnis["fehler"] == KI_AUSFALL
    assert ergebnis["ki_ausfall"] == 1
    assert [k["gewaehlt"] for k in ergebnis["kombinationen"]] == [["256"]]
    assert all(k["geklickt"] for k in ergebnis["kombinationen"])
    _geraet(ergebnis, tmp_path)
    assert geklickt == [["128"], ["256"], ["128"]]
    assert "fehler" not in ergebnis
    assert sorted(k["gewaehlt"][0] for k in ergebnis["kombinationen"]) == ["128", "256"]
    assert ergebnis["soll"] == 2


def _args(tmp_path: Path) -> argparse.Namespace:
    return argparse.Namespace(
        teil="0/1", geraete=99, kombis=99, sichtbar=False, liste=None, aus=str(tmp_path)
    )


class _ZeitKi:
    modell = "nvidia:kimi"

    def __init__(self) -> None:
        self.ende = float("inf")

    def stand(self) -> dict:
        return {}


def test_geraet_mit_ki_ausfall_kommt_ans_ende_und_wird_wiederholt(
    tmp_path, monkeypatch
):
    versuche: list[str] = []

    def geraet(_b, _ki, ergebnis, *_rest, **_kw):
        versuche.append(ergebnis["url"])
        ergebnis.pop("fehler", None)
        if ergebnis["url"] == "u1" and versuche.count("u1") == 1:
            ergebnis["fehler"] = KI_AUSFALL
        if ergebnis["url"] == "u3":
            ergebnis["fehler"] = KI_AUSFALL

    monkeypatch.setattr(skript, "geraet", geraet)
    monkeypatch.setattr(skript, "KI_RUHE_S", 0.0)
    lauf: dict = {"geraete": []}
    skript.geraete_reihe(
        None,
        _ZeitKi(),
        lauf,
        ["u1", "u2", "u3"],
        _args(tmp_path),
        tmp_path,
        lambda _l: None,
        {},
    )
    assert versuche == ["u1", "u2", "u3", "u1", "u3", "u3", "u3"]
    assert [g["url"] for g in lauf["geraete"]] == ["u1", "u2", "u3"]
    u1, _, u3 = lauf["geraete"]
    assert "fehler" not in u1
    assert u3["fehler"] == KI_AUSFALL
    assert u3["ki_runden"] == skript.KI_RUNDEN


SETTINGS = {
    "frei_anbieter": {
        "nvidia": {"base_url": "https://n.test/v1", "key_env": "K1"},
        "nvidia3": {"base_url": "https://n.test/v1", "key_env": "K3"},
        "nvidia4": {"base_url": "https://n.test/v1", "key_env": "K4"},
        "google": {"base_url": "https://g.test/v1", "key_env": "KG"},
    },
    "frei_endpunkte": [
        {"anbieter": "nvidia", "modell": "kimi"},
        {"anbieter": "nvidia3", "modell": "kimi", "stufen": ["geraete"]},
        {"anbieter": "nvidia4", "modell": "kimi", "stufen": ["geraete"]},
        {"anbieter": "google", "modell": "flash"},
    ],
}
KETTE = [
    {"modell": "nvidia:kimi"},
    {"modell": "nvidia3:kimi", "ersatz": True},
    {"modell": "nvidia4:kimi", "ersatz": True},
    {"modell": "google:flash"},
]


class Uhr:
    def __init__(self) -> None:
        self.jetzt = 1000.0

    def monotonic(self) -> float:
        return self.jetzt

    def sleep(self, sekunden: float) -> None:
        self.jetzt += max(0.0, sekunden)


@pytest.fixture
def uhr(monkeypatch) -> Uhr:
    u = Uhr()
    monkeypatch.setattr(geraete_ki, "time", u)
    return u


def _ki(tmp_path: Path, uhr: Uhr) -> Ki:
    return Ki(KETTE, SETTINGS, tmp_path / "cache.json", 600, uhr.jetzt + 3600)


def _antworten(monkeypatch, plan: dict) -> list[str]:
    aufrufe: list[str] = []

    def complete(_system, _user, modell, _max_tokens, *_rest, **_mehr):
        aufrufe.append(modell)
        schritt = plan[modell].pop(0) if len(plan[modell]) > 1 else plan[modell][0]
        if isinstance(schritt, Exception):
            raise schritt
        return schritt

    monkeypatch.setattr(llm, "complete", complete)
    return aufrufe


def test_ki_ohne_antwort_wirft_ki_ausfall(tmp_path, uhr, monkeypatch):
    besetzt = RuntimeError("retryable status 429")
    _antworten(monkeypatch, {m["modell"]: [besetzt] for m in KETTE})
    with pytest.raises(KiAusfall):
        _ki(tmp_path, uhr).frage("Frage", "x")


def test_antwort_ohne_json_ist_ausfall_und_wird_nicht_gespeichert(
    tmp_path, uhr, monkeypatch
):
    aufrufe = _antworten(monkeypatch, {"nvidia:kimi": ["Gern, hier:", '{"a": 1}']})
    ki = _ki(tmp_path, uhr)
    with pytest.raises(KiAusfall):
        ki.frage("Frage", "x")
    assert ki.frage("Frage", "x") == {"a": 1}
    assert aufrufe == ["nvidia:kimi", "nvidia:kimi"]
    assert ki.stand()["ohne_json"] == 1


def test_unbrauchbarer_eigener_schluessel_geht_zum_naechsten_kimi_nicht_zu_gemini(
    tmp_path, uhr, monkeypatch
):
    aufrufe = _antworten(
        monkeypatch,
        {
            "nvidia:kimi": [llm.LLMModelUnavailable("HTTP 404 not found for account")],
            "nvidia3:kimi": [llm.LLMModelUnavailable("Schluessel K3 fehlt")],
            "nvidia4:kimi": ['{"ok": 1}'],
            "google:flash": ['{"gemini": 1}'],
        },
    )
    ki = _ki(tmp_path, uhr)
    assert ki.frage("eins", "x") == {"ok": 1}
    assert ki.frage("zwei", "x") == {"ok": 1}
    assert aufrufe == ["nvidia:kimi", "nvidia3:kimi", "nvidia4:kimi", "nvidia4:kimi"]
    assert set(ki.unbrauchbar) == {"nvidia:kimi", "nvidia3:kimi"}


def test_besetzter_eigener_schluessel_fragt_keinen_fremden_schluessel(
    tmp_path, uhr, monkeypatch
):
    aufrufe = _antworten(
        monkeypatch,
        {
            "nvidia:kimi": [RuntimeError("retryable status 429")],
            "nvidia3:kimi": ['{"fremd": 1}'],
            "nvidia4:kimi": ['{"fremd": 1}'],
            "google:flash": ['{"gemini": 1}'],
        },
    )
    assert _ki(tmp_path, uhr).frage("eins", "x") == {"gemini": 1}
    assert aufrufe == ["nvidia:kimi", "google:flash"]


def test_kette_eines_jobs_hat_die_anderen_kimi_schluessel_als_ersatz():
    konfig = yaml.safe_load((REPO / "config/geraete_methode.yaml").read_text())
    kette = skript.kette(konfig, f"nvidia2:{KIMI}")
    assert [g["modell"] for g in kette] == [
        f"nvidia2:{KIMI}",
        f"nvidia3:{KIMI}",
        f"nvidia4:{KIMI}",
        f"nvidia:{KIMI}",
        "google:gemini-3.5-flash-lite",
        "google:gemma-4-31b-it",
    ]
    assert [bool(g.get("ersatz")) for g in kette] == [
        False,
        True,
        True,
        True,
        False,
        False,
    ]
    settings = load_config(REPO).settings
    llm_frei.registrieren(settings["frei_anbieter"], settings["frei_endpunkte"])
    try:
        assert all(llm_frei.endpunkt(g["modell"]) for g in kette)
        assert llm_frei.endpunkt(f"nvidia3:{KIMI}").key_env == "LLM_API_KEY_3"
        assert llm_frei.endpunkt(f"nvidia4:{KIMI}").key_env == "LLM_API_KEY_4"
        for kette_radar in llm_frei.ketten().values():
            assert not any(n.startswith(("nvidia3:", "nvidia4:")) for n in kette_radar)
            assert f"nvidia2:{KIMI}" not in kette_radar
    finally:
        llm_frei.registrieren({}, [])


def test_backoff_bei_429_waechst_nur_mit_grenze(monkeypatch):
    monkeypatch.delenv("LLM_BACKOFF_MAX", raising=False)
    ohne = [
        llm_warten.billig_warten(n, llm.CHEAP_BACKOFF_SECONDS) for n in range(1, 14)
    ]
    assert max(ohne) == 10
    monkeypatch.setenv("LLM_BACKOFF_MAX", "60")
    mit = [llm_warten.billig_warten(n, llm.CHEAP_BACKOFF_SECONDS) for n in range(1, 14)]
    assert mit[:8] == ohne[:8]
    assert mit[-1] == 60
    assert sum(mit) < 240


@dataclass
class _Naehte:
    transport: httpx.MockTransport
    llm_client: None = None


def test_mechanik_faellt_bei_nvidia2_ohne_mistral_auf_mistral_large(monkeypatch):
    monkeypatch.setenv("LLM_API_KEY_2", "nur-kimi")
    monkeypatch.setenv("MISTRAL_API_KEY", "m-key")
    modelle: list[tuple[str, str]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        modell = json.loads(request.content)["model"]
        modelle.append((request.url.host, modell))
        if request.url.host == "integrate.api.nvidia.com":
            return httpx.Response(
                404, text='{"detail":"Function not found for account"}'
            )
        inhalt = {"choices": [{"message": {"content": "ok"}}], "usage": {}}
        return httpx.Response(200, json=inhalt)

    llm.LlmSitzung(naehte=_Naehte(httpx.MockTransport(handler))).aktivieren()
    settings = load_config(REPO).settings
    llm_frei.registrieren(settings["frei_anbieter"], settings["frei_endpunkte"])
    try:
        kette = llm_frei.ketten()[llm_frei.MECHANIK]
        nvidia2 = "nvidia2:mistralai/mistral-large-4-1t-a52b"
        assert kette[kette.index(nvidia2) + 1] == "mistral:mistral-large-latest"
        llm.set_model_chain(kette)
        assert llm.complete("s", "u", nvidia2, 64) == "ok"
        assert modelle == [
            ("integrate.api.nvidia.com", "mistralai/mistral-large-4-1t-a52b"),
            ("api.mistral.ai", "mistral-large-latest"),
        ]
    finally:
        llm_frei.registrieren({}, [])
        llm.LlmSitzung().aktivieren()


def test_besuchszeit_aus_robots_txt():
    robots = "User-agent: *\nCrawl-delay: 10\nVisit-time: 0200-0800\nDisallow: /k\n"
    fenster = em.besuchszeit(robots)
    assert fenster == (120, 480)
    from datetime import UTC, datetime

    assert em.in_besuchszeit(fenster, datetime(2026, 12, 8, 2, 0, tzinfo=UTC))
    assert not em.in_besuchszeit(fenster, datetime(2026, 12, 7, 18, 0, tzinfo=UTC))
    assert not em.in_besuchszeit(fenster, datetime(2026, 12, 8, 8, 0, tzinfo=UTC))
    assert em.in_besuchszeit(None, datetime(2026, 12, 7, 18, 0, tzinfo=UTC))
    assert em.besuchszeit("User-agent: *\nDisallow:\n") is None
