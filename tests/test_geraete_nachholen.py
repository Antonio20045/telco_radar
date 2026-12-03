"""Nachholen am selben Tag: ``nachholen`` im Bestand und der Anbieterfilter ``--nur``.

Befund 22.11.2026: o2 maß in der Nacht 0 Zeilen (Wartung); die Ersatztermine maßen nicht
nach, weil der Wächter nur ``updated`` verglich und ``TcoDB.save`` es bei jedem Lauf
setzt. Ohne Netz und ohne Uhr: ``hole`` ist ein Ersatz, der Tag ein fester Text.
"""

from __future__ import annotations

import json
import shutil
import sys
from datetime import datetime
from pathlib import Path

import pytest
import yaml
from bestand_pfad import WURZEL, ZUSTAND

from telco_radar import geraete_nachholen as nachholen
from telco_radar import geraete_pipeline, geraete_referenzen, geraete_tarifwelt
from telco_radar.analyze.tco_store import TcoDB
from telco_radar.geraete_config import lade_quellen
from telco_radar.tco_model import Buendel

HEUTE = "2026-11-22"
PFLICHT = ["Telekom", "Vodafone", "o2", "1&1", "congstar"]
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
VODAFONE = {
    "name": "Vodafone",
    "typ": "netzbetreiber",
    "methode": "vodafone_api",
    "basis_url": "https://www.vodafone.de",
    "rate_limit_sekunden": 0,
    "einstiege": [{"url": "https://www.vodafone.de/k", "label": "x", "kind": "static"}],
}


def _satz(anbieter: str, tag: str = HEUTE, zustand: str = "neu") -> dict:
    return {
        "id": f"{anbieter}-{tag}-{zustand}",
        "anbieter": anbieter,
        "sku_id": "apple-iphone-17-256gb-schwarz",
        "last_verified": tag,
        "zustand": zustand,
    }


def _bestand(*anbieter: str, tag: str = HEUTE) -> list[dict]:
    return [_satz(a, tag) for a in anbieter]


def _konfig(tmp_path):
    shutil.copytree(WURZEL / "config", tmp_path / "config")
    return tmp_path


def test_fehlt_o2_heute_steht_o2_in_nachholen(tmp_path):
    bestand = _bestand("Telekom", "Vodafone", "1&1", "congstar") + [
        _satz("o2", "2026-11-21")
    ]
    assert nachholen.offene_pflichtanbieter(bestand, HEUTE, _konfig(tmp_path)) == ["o2"]


def test_gegenprobe_vollstaendiger_tag_laesst_nachholen_leer(tmp_path):
    assert (
        nachholen.offene_pflichtanbieter(_bestand(*PFLICHT), HEUTE, _konfig(tmp_path))
        == []
    )


def test_ein_gebrauchtes_buendel_zaehlt_nicht_als_frisch(tmp_path):
    bestand = _bestand("Telekom", "Vodafone", "1&1", "congstar")
    bestand.append(_satz("o2", HEUTE, zustand="erneuert"))
    assert nachholen.offene_pflichtanbieter(bestand, HEUTE, _konfig(tmp_path)) == ["o2"]


def test_haendlerzeilen_sind_kein_nachhol_ziel(tmp_path):
    bestand = _bestand(*PFLICHT)
    offen = nachholen.offene_pflichtanbieter(bestand, HEUTE, _konfig(tmp_path))
    assert not [a for a in offen if "Saturn" in a]


def test_unlesbare_konfiguration_ist_nicht_bestimmbar_statt_leer(tmp_path):
    assert nachholen.offene_pflichtanbieter([], HEUTE, tmp_path) is None


def test_bestand_schreibt_und_liest_nachholen(tmp_path):
    tco = TcoDB(tmp_path / "geraete_tco.json")
    tco.upsert_buendel([_buendel("o2")], HEUTE)
    tco.nachholen = ["o2"]
    tco.save(HEUTE)
    assert json.loads((tmp_path / "geraete_tco.json").read_text("utf-8"))[
        "nachholen"
    ] == ["o2"]
    assert TcoDB(tmp_path / "geraete_tco.json").nachholen == ["o2"]


def test_leere_liste_wird_geschrieben_nicht_weggelassen(tmp_path):
    tco = TcoDB(tmp_path / "geraete_tco.json")
    tco.upsert_buendel([_buendel("o2")], HEUTE)
    tco.nachholen = []
    tco.save(HEUTE)
    assert (
        json.loads((tmp_path / "geraete_tco.json").read_text("utf-8"))["nachholen"]
        == []
    )


def test_nicht_bestimmt_fehlt_im_bestand(tmp_path):
    tco = TcoDB(tmp_path / "geraete_tco.json")
    tco.upsert_buendel([_buendel("o2")], HEUTE)
    tco.save(HEUTE)
    assert "nachholen" not in json.loads(
        (tmp_path / "geraete_tco.json").read_text("utf-8")
    )


def test_teil_quellen_behaelt_nur_die_genannten():
    quellen = lade_quellen(WURZEL)
    teil = nachholen.teil_quellen(quellen, ("o2",), WURZEL)
    assert [a.name for a in teil.anbieter] == ["o2"]


def test_ohne_nur_bleibt_alles_wie_es_war():
    quellen = lade_quellen(WURZEL)
    assert nachholen.teil_quellen(quellen, (), WURZEL) is quellen


@pytest.mark.parametrize("name", ["Haendler", "MediaMarkt", "o3"])
def test_ein_haendler_oder_unbekannter_name_ist_ein_fehler(name):
    with pytest.raises(ValueError, match="--nur"):
        nachholen.teil_quellen(lade_quellen(WURZEL), (name,), WURZEL)


def test_nur_aus_text():
    assert nachholen.nur_aus_text("o2, congstar,o2") == ("o2", "congstar")
    assert nachholen.nur_aus_text("") == ()


class _Zug:
    def __init__(self, saetze, erfassung):
        self.rohsaetze, self.erfassung, self.bilanz = saetze, erfassung, None


def test_klick_nur_die_nachgeholten_anbieter():
    zug = _Zug(
        [{"anbieter": "o2", "n": 1}, {"anbieter": "Telekom", "n": 2}],
        {"o2": "o2 nicht erfasst: neu", "Telekom": "Telekom nicht erfasst: neu"},
    )
    alt = {
        "o2": "o2 nicht erfasst: alt",
        "Telekom": "Telekom nicht erfasst: morgens",
        "Telekom|apple-iphone-17": "Bei Telekom nicht im Angebot",
    }
    zug, erfassung = nachholen.klick_fuer(zug, alt, ("o2",))
    assert [s["n"] for s in zug.rohsaetze] == [1]
    assert erfassung == {
        "o2": "o2 nicht erfasst: neu",
        "Telekom": "Telekom nicht erfasst: morgens",
        "Telekom|apple-iphone-17": "Bei Telekom nicht im Angebot",
    }


def test_gegenprobe_klick_ohne_nur_unveraendert():
    zug = _Zug([{"anbieter": "Telekom"}], {"Telekom": "x"})
    ergebnis, erfassung = nachholen.klick_fuer(zug, {"Telekom": "alt"}, ())
    assert ergebnis.rohsaetze == [{"anbieter": "Telekom"}] and erfassung == {
        "Telekom": "x"
    }


def _lauf(zeilen: dict[str, str], bilanz_zeilen: dict[str, int]) -> dict:
    return {
        "bilanz": {
            "tarifwelt": {"status": "ok"},
            "anbieter": [
                {"anbieter": n, "listungen": z} for n, z in bilanz_zeilen.items()
            ],
        },
        "vollstaendigkeit": {
            "datum": HEUTE,
            "gezaehlt_um": "t",
            "fehler": None,
            "anbieter": [{"name": n, "marke": m} for n, m in zeilen.items()],
        },
    }


def test_lauf_datei_ersetzt_nur_die_zeilen_der_nachgeholten():
    alt = _lauf({"Telekom": "morgens", "o2": "leer"}, {"Telekom": 5, "o2": 0})
    neu = _lauf({"Telekom": "falsch", "o2": "voll"}, {"Telekom": 0, "o2": 40})
    ergebnis = nachholen.vereine(alt, neu, ("o2",), "09:50")
    zeilen = {z["name"]: z["marke"] for z in ergebnis["vollstaendigkeit"]["anbieter"]}
    assert zeilen == {"Telekom": "morgens", "o2": "voll"}
    je = {b["anbieter"]: b["listungen"] for b in ergebnis["bilanz"]["anbieter"]}
    assert je == {"Telekom": 5, "o2": 40}
    assert ergebnis["bilanz"]["tarifwelt"] == {"status": "ok"}
    assert ergebnis["bilanz"]["nachgeholt"][0]["anbieter"] == ["o2"]
    assert ergebnis["vollstaendigkeit"]["nachgeholt"]["anbieter"] == ["o2"]


def test_lauf_datei_einer_gescheiterten_zaehlung_ist_nicht_brauchbar():
    assert nachholen.lauf_brauchbar(_lauf({"o2": "x"}, {"o2": 1}))
    kaputt = _lauf({}, {})
    kaputt["vollstaendigkeit"] = {"fehler": "Zählung gescheitert", "anbieter": []}
    assert not nachholen.lauf_brauchbar(kaputt)
    assert not nachholen.lauf_brauchbar(None)


def _buendel(anbieter: str) -> Buendel:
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


def _wurzel(tmp_path: Path, anbieter_je_buendel: tuple[str, ...]) -> Path:
    root = tmp_path / "repo"
    (root / "config").mkdir(parents=True)
    for name in ("geraete_katalog.yaml", "farben.yaml", "geraete_abdeckung.yaml"):
        shutil.copy(WURZEL / "config" / name, root / "config" / name)
    (root / "config" / "geraete_quellen.yaml").write_text(
        yaml.safe_dump({"anbieter": [O2, VODAFONE]}), encoding="utf-8"
    )
    zustand = root / "data" / "state"
    zustand.mkdir(parents=True)
    shutil.copy(ZUSTAND / "tarife.jsonl", zustand / "tarife.jsonl")
    tco = TcoDB(zustand / "geraete_tco.json")
    tco.upsert_buendel([_buendel(a) for a in anbieter_je_buendel], HEUTE)
    tco.save(HEUTE)
    return root


@pytest.fixture
def spuren(monkeypatch):
    """Ersetzt Tarifwelt und SIM-only und schreibt mit, wer gerufen wurde."""
    monkeypatch.delenv("TELCO_KLICK_ERGEBNISSE", raising=False)
    gerufen: list[str] = []
    monkeypatch.setattr(
        geraete_tarifwelt,
        "stufe",
        lambda *a, **k: gerufen.append("tarifwelt") or {"status": "aus"},
    )
    monkeypatch.setattr(
        geraete_referenzen,
        "sammle_simonly",
        lambda *a, **k: gerufen.append("simonly") or ([], {}),
    )
    return gerufen


def _lauf_der_stufe(root: Path, **mehr):
    urls: list[str] = []

    def hole(url, *a, **k):
        urls.append(url)
        return (404, "")

    bilanz = geraete_pipeline.run_geraete_stage(root, {}, HEUTE, hole=hole, **mehr)
    return bilanz, urls


def _tco(root: Path) -> dict:
    return json.loads((root / "data/state/geraete_tco.json").read_text("utf-8"))


def test_teil_lauf_misst_nur_o2_und_laesst_die_uebrigen_stehen(tmp_path, spuren):
    root = _wurzel(tmp_path, ("Telekom", "Vodafone", "1&1", "congstar"))
    historie = root / "data/state/geraete_tco_historie" / f"{HEUTE}.jsonl"
    vorher = historie.read_text("utf-8")
    bilanz, urls = _lauf_der_stufe(root, nur=("o2",))
    assert spuren == [], (
        "Händler und SIM-only werden am selben Tag nicht zweimal gemessen"
    )
    assert urls and all("o2online.de" in u for u in urls), urls
    assert [a["anbieter"] for a in bilanz["anbieter"]] == ["o2"]
    assert bilanz["nur"] == ["o2"]
    daten = _tco(root)
    assert {b["anbieter"] for b in daten["buendel"]} == {
        "Telekom",
        "Vodafone",
        "1&1",
        "congstar",
    }
    assert {b["last_verified"] for b in daten["buendel"]} == {HEUTE}
    assert daten["nachholen"] == ["o2"]
    assert historie.read_text("utf-8") == vorher, "Historie des Tages verlor Zeilen"


def test_teil_lauf_mit_unbekanntem_namen_bricht_benannt_ab(tmp_path, spuren):
    root = _wurzel(tmp_path, tuple(PFLICHT))
    with pytest.raises(ValueError, match="--nur"):
        _lauf_der_stufe(root, nur=("Haendler",))


class _FesteUhr(datetime):
    """Feste Uhr (Regel 7): ``now()`` ist 06:00 UTC am Tag HEUTE."""

    @classmethod
    def now(cls, tz=None):
        return cls.fromisoformat(f"{HEUTE}T06:00:00+00:00")


def test_nachtlauf_nur_ersetzt_die_o2_zeile_der_lauf_datei(
    tmp_path, monkeypatch, spuren
):
    from telco_radar import geraete_abruf

    root = _wurzel(tmp_path, tuple(PFLICHT))
    shutil.copytree(WURZEL / "config", root / "config", dirs_exist_ok=True)
    gesehen: list[tuple] = []

    def stufe(root_, http, heute, **kw):
        gesehen.append(tuple(kw.get("nur", ())))
        return {
            "status": "ok",
            "tarifwelt": {"status": "ok", "ungelesen": []},
            "anbieter": [{"anbieter": a} for a in (kw.get("nur") or PFLICHT)],
        }

    abgerufen: list[str] = []

    def hole(url, *a, **k):
        abgerufen.append(url)
        return (404, "")

    monkeypatch.setattr(geraete_pipeline, "run_geraete_stage", stufe)
    monkeypatch.setattr(geraete_abruf, "hole_fabrik", lambda http: hole)
    monkeypatch.setattr(geraete_pipeline, "datetime", _FesteUhr)
    argv = ["geraete_pipeline", "--root", str(root)]
    monkeypatch.setattr(sys, "argv", argv)
    geraete_pipeline.main()
    datei = root / "data/state/geraete_lauf" / f"{HEUTE}.json"
    morgens = json.loads(datei.read_text("utf-8"))
    zeilen = {z["name"]: z for z in morgens["vollstaendigkeit"]["anbieter"]}
    assert gesehen == [()]

    abgerufen.clear()
    monkeypatch.setattr(sys, "argv", [*argv, "--nur", "o2"])
    geraete_pipeline.main()
    assert gesehen[-1] == ("o2",)
    nachts = json.loads(datei.read_text("utf-8"))
    neu = {z["name"]: z for z in nachts["vollstaendigkeit"]["anbieter"]}
    for name in ("Telekom", "Vodafone", "1&1", "congstar"):
        assert neu[name] == zeilen[name], name
    assert nachts["vollstaendigkeit"]["nachgeholt"]["anbieter"] == ["o2"]
    assert nachts["bilanz"]["nachgeholt"][0]["anbieter"] == ["o2"]
    soll_urls = [u for u in abgerufen if "robots.txt" not in u]
    assert soll_urls and all("o2online.de" in u for u in soll_urls), soll_urls


def test_soll_zaehlt_mit_nur_nur_die_genannten_zeilen():
    from datetime import UTC, datetime

    from telco_radar import geraete_soll
    from telco_radar.collect.geraete import laufuhr

    abgerufen: list[str] = []

    def hole(url, *a, **k):
        abgerufen.append(url)
        return (404, "")

    soll = geraete_soll.zaehle_alle(
        lade_quellen(WURZEL),
        hole,
        laufuhr(datetime(2026, 11, 22, 9, tzinfo=UTC)),
        None,
        lambda: 1e6,
        10.0,
        ("o2",),
    )
    assert set(soll) == {"o2"}
    assert all("o2online.de" in u for u in abgerufen)
