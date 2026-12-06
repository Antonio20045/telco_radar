"""KI der Gerätemethode (Befund 1, 06.12.2026): eigene Kette, Zeitbudget, Denkspur.

Vorher: 401 auf Konto 2 wurde viermal mit 90 s Pause wiederholt, die Ausweichkette
endete bei OVH ohne Schlüssel, und das Zeitbudget galt erst nach Schritt 1. Die Uhr
ist hier eine Attrappe: Wartezeiten vergehen nur auf ihr.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from telco_radar.analyze import geraete_ki, llm
from telco_radar.analyze.geraete_ki import KI_PAUSE, KI_TOKENS, Ki, ZeitUm

SETTINGS = {
    "frei_anbieter": {
        "nvidia": {"base_url": "https://n.test/v1", "key_env": "K1"},
        "google": {"base_url": "https://g.test/v1", "key_env": "K3"},
    },
    "frei_endpunkte": [
        {"anbieter": "nvidia", "modell": "kimi"},
        {"anbieter": "google", "modell": "flash"},
        {"anbieter": "google", "modell": "gemma"},
    ],
}
KETTE = [
    {"modell": "nvidia:kimi"},
    {"modell": "google:flash"},
    {"modell": "google:gemma", "max_tokens": 8192},
]


class Uhr:
    def __init__(self) -> None:
        self.jetzt = 1000.0
        self.pausen: list[float] = []

    def monotonic(self) -> float:
        return self.jetzt

    def sleep(self, sekunden: float) -> None:
        """Der Takt (60/rpm, hier 0,1 s) zählt nicht als Wartepause."""
        if sekunden >= 1:
            self.pausen.append(sekunden)
        self.jetzt += max(0.0, sekunden)


@pytest.fixture
def uhr(monkeypatch) -> Uhr:
    u = Uhr()
    monkeypatch.setattr(geraete_ki, "time", u)
    return u


def _ki(tmp_path: Path, uhr: Uhr, rest: float = 3600.0) -> Ki:
    return Ki(KETTE, SETTINGS, tmp_path / "cache.json", 600, uhr.jetzt + rest)


def _antworten(monkeypatch, uhr: Uhr, plan: dict, dauer: float = 0.0) -> list:
    """``plan`` je Modell: Liste von Antworten oder Ausnahmen, der Reihe nach."""
    aufrufe: list[tuple[str, int]] = []

    def complete(_system, _user, modell, max_tokens, *_rest, **_mehr):
        aufrufe.append((modell, max_tokens))
        uhr.jetzt += dauer
        schritt = plan[modell].pop(0) if len(plan[modell]) > 1 else plan[modell][0]
        if isinstance(schritt, Exception):
            raise schritt
        return schritt

    monkeypatch.setattr(llm, "complete", complete)
    return aufrufe


def test_401_beim_startmodell_fragt_gemini_und_nie_wieder_kimi(
    tmp_path, uhr, monkeypatch
):
    aufrufe = _antworten(
        monkeypatch,
        uhr,
        {
            "nvidia:kimi": [llm.LLMModelUnavailable("HTTP 401")],
            "google:flash": ['{"a": 1}'],
            "google:gemma": ["{}"],
        },
    )
    ki = _ki(tmp_path, uhr)
    assert ki.frage("Frage eins", "x") == {"a": 1}
    assert ki.frage("Frage zwei", "x") == {"a": 1}
    assert [m for m, _ in aufrufe] == ["nvidia:kimi", "google:flash", "google:flash"]
    assert set(ki.unbrauchbar) == {"nvidia:kimi"}
    assert ki.stand()["antworten"] == {"google:flash": 2}
    assert uhr.pausen == []


def test_alle_unbrauchbar_geht_sofort_weiter_ohne_pause(tmp_path, uhr, monkeypatch):
    fehler = llm.LLMModelUnavailable("HTTP 401")
    _antworten(monkeypatch, uhr, {m["modell"]: [fehler] for m in KETTE})
    with pytest.raises(llm.LLMModelUnavailable):
        _ki(tmp_path, uhr).frage("Frage", "x")
    assert uhr.pausen == []


def test_alle_besetzt_eine_pause_dann_zweiter_durchgang(tmp_path, uhr, monkeypatch):
    besetzt = RuntimeError("retryable status 429")
    aufrufe = _antworten(
        monkeypatch,
        uhr,
        {
            "nvidia:kimi": [besetzt, '{"ok": true}'],
            "google:flash": [besetzt],
            "google:gemma": [besetzt],
        },
    )
    assert _ki(tmp_path, uhr).frage("Frage", "x") == {"ok": True}
    assert uhr.pausen == [KI_PAUSE]
    assert len(aufrufe) == 4


def test_nach_zwei_durchgaengen_ist_schluss(tmp_path, uhr, monkeypatch):
    besetzt = RuntimeError("retryable status 503")
    aufrufe = _antworten(monkeypatch, uhr, {m["modell"]: [besetzt] for m in KETTE})
    with pytest.raises(RuntimeError):
        _ki(tmp_path, uhr).frage("Frage", "x")
    assert len(aufrufe) == 2 * len(KETTE)
    assert uhr.pausen == [KI_PAUSE]


def test_nur_denkspur_fragt_dasselbe_modell_mit_doppeltem_budget(
    tmp_path, uhr, monkeypatch
):
    aufrufe = _antworten(
        monkeypatch,
        uhr,
        {
            "nvidia:kimi": [llm.LLMNurDenkspur("nur Denkspur"), '{"x": 2}'],
            "google:flash": ["{}"],
            "google:gemma": ["{}"],
        },
    )
    assert _ki(tmp_path, uhr).frage("Frage", "x") == {"x": 2}
    assert aufrufe == [("nvidia:kimi", KI_TOKENS), ("nvidia:kimi", 2 * KI_TOKENS)]
    assert KI_TOKENS >= 16000


def test_gemma_bekommt_hoechstens_seine_grenze(tmp_path, uhr, monkeypatch):
    weg = llm.LLMModelUnavailable("HTTP 401")
    aufrufe = _antworten(
        monkeypatch,
        uhr,
        {"nvidia:kimi": [weg], "google:flash": [weg], "google:gemma": ["[]"]},
    )
    assert _ki(tmp_path, uhr).frage("Frage", "x") == []
    assert aufrufe[-1] == ("google:gemma", 8192)


def test_zeit_um_vor_der_frage_fragt_nicht(tmp_path, uhr, monkeypatch):
    aufrufe = _antworten(monkeypatch, uhr, {m["modell"]: ["{}"] for m in KETTE})
    with pytest.raises(ZeitUm):
        _ki(tmp_path, uhr, rest=0).frage("Frage", "x")
    assert aufrufe == []


def test_zeit_um_mitten_in_der_kette_statt_weiterer_glieder(tmp_path, uhr, monkeypatch):
    besetzt = RuntimeError("retryable status 429")
    aufrufe = _antworten(
        monkeypatch, uhr, {m["modell"]: [besetzt] for m in KETTE}, dauer=90
    )
    with pytest.raises(ZeitUm):
        _ki(tmp_path, uhr, rest=100).frage("Frage", "x")
    assert [m for m, _ in aufrufe] == ["nvidia:kimi", "google:flash"]
    assert uhr.pausen == []


def test_unbekanntes_glied_faellt_beim_start_auf(tmp_path, uhr):
    with pytest.raises(ValueError, match="nicht in frei_endpunkte"):
        Ki([{"modell": "ovh:fehlt"}], SETTINGS, tmp_path / "c.json", 5, 1.0)
