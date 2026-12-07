"""Fixes aus Befund 1 (06.12.2026) ohne Browser: Einmalkauf, zuordnen, Edeka smart,
Übernahme nur auf der letzten Stufe, Sichern bei Zeitende und SIGTERM, Geräteliste.
"""

from __future__ import annotations

import argparse
import json
import signal
from pathlib import Path

import pytest
import yaml

from scripts import geraete_methode as skript
from telco_radar import geraete_methode as gm
from telco_radar.analyze.geraete_ki import ZeitUm
from telco_radar.collect import eine_methode_schritte as schritte
from telco_radar.collect.eine_methode_achsen import (
    Einmalkauf,
    reihenfolge,
    seitenwechsel,
)
from telco_radar.collect.eine_methode_geraet import als_liste, zuordnen

REPO = Path(__file__).resolve().parents[1]


def _o(text: str, achse: str, stufe: int = 0, einmal: bool = False) -> dict:
    return {"text": text, "achse": achse, "stufe": stufe, "einmal": einmal, "weg": []}


S128, S256 = _o("128 GB", "speicher"), _o("256 GB", "speicher")
TS, TM = _o("Tarif S", "tarif"), _o("Tarif M", "tarif")
EK, RATE = _o("Einmalkauf", "zahlweise", einmal=True), _o("24 Raten", "zahlweise")


class AntwortKi:
    def __init__(self, *antworten: object) -> None:
        self.antworten = list(antworten)
        self.fragen: list[str] = []

    def frage(self, aufgabe: str, inhalt: str) -> object:
        self.fragen.append(aufgabe)
        return self.antworten.pop(0) if self.antworten else None


def test_einmalkauf_wie_vodafone_wird_je_speicher_einmal_gelesen():
    e = Einmalkauf()
    e.merke((S128, TS, EK), "Einmalpreis 549,90 €")
    assert not e.ueberspringen((S128, TM, EK))
    e.merke((S128, TM, EK), "Einmalpreis 549,90 €")
    assert e.ueberspringen((S128, TS, EK))
    assert not e.ueberspringen((S128, TS, RATE))
    assert not e.ueberspringen((S256, TS, EK))
    e.merke((S256, TS, EK), "Einmalpreis 649,90 €")
    assert e.ueberspringen((S256, TM, EK))


def test_einmalkauf_wie_congstar_haengt_am_tarif_und_wird_nie_abgekuerzt():
    e = Einmalkauf()
    e.merke((S128, TS, EK), "Einmalzahlung 463 €")
    e.merke((S128, TM, EK), "Einmalzahlung 427 €")
    assert not e.gleich()
    assert not e.ueberspringen((S128, _o("Tarif L", "tarif"), EK))


def test_leerer_einmalkauf_kasten_zaehlt_nicht_als_probe():
    e = Einmalkauf()
    e.merke((S128, TS, EK), "")
    e.merke((S128, TM, EK), "")
    assert not e.gleich()


def test_reihenfolge_stufe_dann_speicher_tarif_zahlweise():
    tarif_seite = _o("Tarif M", "tarif", stufe=1)
    kombi = (tarif_seite, RATE, S256)
    assert [o["text"] for o in reihenfolge(kombi)] == ["256 GB", "24 Raten", "Tarif M"]
    assert [o["text"] for o in reihenfolge((RATE, TS, S128))] == [
        "128 GB",
        "Tarif S",
        "24 Raten",
    ]


@pytest.mark.parametrize(
    ("nachher", "erwartet"),
    [
        ("https://www.shop.test/handy/pixel?x=1", None),
        ("https://www.shop.test/tarife/pixel", "weiter"),
        ("https://bestellung.shop.test/tarife", "weiter"),
        ("https://www.shop.test/warenkorb", "ende"),
        ("https://www.shop.test/checkout/schritt-1", "ende"),
        ("https://www.fremd.test/tarife", "ende"),
    ],
)
def test_seitenwechsel(nachher, erwartet):
    assert seitenwechsel("https://www.shop.test/handy/pixel", nachher) == erwartet


class SeiteMit:
    def __init__(self, elemente: list[dict]) -> None:
        self._elemente = elemente

    def elemente(self, *_a: object, **_k: object) -> list[dict]:
        return self._elemente


def test_uebernahme_nur_auf_der_letzten_stufe():
    tarif = _o("Tarif M", "tarif", stufe=1)
    seite = SeiteMit(
        [
            {"text": "128 GB", "markiert": False},
            {"text": "Tarif M", "markiert": True},
        ]
    )
    assert schritte.uebernommen(seite, (S128, tarif))
    assert not schritte.uebernommen(seite, (S128, _o("Tarif M", "tarif")))


def test_zuordnen_nimmt_ein_einzelnes_objekt_fuer_einen_kasten():
    offen = [
        {
            "werte": {"kasten": "Einmalpreis 549,90 €"},
            "gewaehlt": ["128 GB"],
            "belegt": False,
        }
    ]
    zuordnen(AntwortKi({"heute_eur": 549.9}), offen)
    assert offen[0]["belegt"]
    assert offen[0]["werte"]["heute_eur"] == 549.9


def test_als_liste():
    assert als_liste([{"a": 1}], 1) == [{"a": 1}]
    assert als_liste({"a": 1}, 1) == [{"a": 1}]
    assert als_liste({"a": 1}, 2) == []
    assert als_liste({"1": {"b": 2}, "0": {"a": 1}}, 2) == [{"a": 1}, {"b": 2}]
    assert als_liste(None, 1) == []


class LeererShop:
    def __init__(self) -> None:
        self.besucht: list[str] = []

    def oeffne(self, adresse: str) -> bool:
        self.besucht.append(adresse)
        return True

    def elemente(self, *_a: object, **_k: object) -> list[dict]:
        return []


def test_viele_links_ohne_geraet_fuehren_einmal_zur_hauptseite(monkeypatch):
    """Edeka smart: 21 Links (≥ KAUM_LINKS) auf collections/all, keins ein Gerät."""
    start = "https://bestellung.edeka.test/collections/all"
    links = {
        f"/pages/p{i}": (f"https://bestellung.edeka.test/pages/p{i}", "x")
        for i in range(schritte.KAUM_LINKS + 1)
    }
    geraet = {"/handy": ("https://www.edeka.test/handy", "Handy X")}
    b = LeererShop()

    def _links(shop: LeererShop, _start: str) -> dict:
        return geraet if len(shop.besucht) > 1 else links

    monkeypatch.setattr(schritte, "_links", _links)
    ki = AntwortKi([], ["/handy"], {"klicke": None})
    assert schritte.entdecke(b, ki, start) == ["https://www.edeka.test/handy"]
    assert b.besucht[:2] == [start, "https://www.edeka.test/"]


def test_luecke_steht_bei_null_geraeten_auf_der_seite(tmp_path):
    ziel = tmp_path / "2026-12-06"
    ziel.mkdir()
    lauf = {
        "anbieter": "Edeka smart",
        "datum": "2026-12-06",
        "geraete_gefunden": 0,
        "luecke": "nur ein Bündel",
        "geraete": [],
    }
    (ziel / "edeka-smart.json").write_text(json.dumps(lauf), encoding="utf-8")
    (a,) = gm.aufbereiten(tmp_path)["anbieter"]
    assert (a["gefunden"], a["luecke"]) == (0, "nur ein Bündel")


def _args(tmp_path: Path, liste: Path | None = None) -> argparse.Namespace:
    return argparse.Namespace(
        sichtbar=False,
        liste=str(liste) if liste else None,
        teil="0/1",
        geraete=99,
        kombis=99,
    )


def test_geraeteliste_aus_dem_erkennungsschritt(tmp_path):
    datei = tmp_path / "liste.json"
    eintrag = {"name": "o2", "start": "https://o2.test/", "luecke": "Grund"}
    datei.write_text(json.dumps({"anbieter": "o2", "geraete": ["a", "b"]}))
    assert skript.geraeteliste(None, None, eintrag, _args(tmp_path, datei)) == (
        ["a", "b"],
        "",
    )
    datei.write_text(json.dumps({"anbieter": "o2", "geraete": []}))
    assert skript.geraeteliste(None, None, eintrag, _args(tmp_path, datei)) == (
        [],
        "Grund",
    )
    datei.write_text(json.dumps({"anbieter": "Blau", "geraete": ["a"]}))
    with pytest.raises(ValueError):
        skript.geraeteliste(None, None, eintrag, _args(tmp_path, datei))
    datei.write_text(json.dumps({"anbieter": "o2", "fehler": "401"}))
    with pytest.raises(RuntimeError, match="Erkennung"):
        skript.geraeteliste(None, None, eintrag, _args(tmp_path, datei))


class StandKi:
    modell, ende = "nvidia:kimi", float("inf")

    def stand(self) -> dict:
        return {"antworten": {"nvidia:kimi": 3}}


class StummerBrowser:
    def __init__(self, *_a: object, **_k: object) -> None:
        self.seite = self
        self.browser = self

    def screenshot(self, **_k: object) -> None:
        return None

    def close(self) -> None:
        return None


@pytest.mark.parametrize("halt", [ZeitUm("Zeit um"), skript.Abbruch("Signal 15")])
def test_halt_mitten_im_geraet_sichert_die_gelesenen_kombinationen(
    tmp_path, monkeypatch, halt
):
    def geraet(_b, _ki, ergebnis, *_rest, **_kw):
        sichern = _rest[-1]
        if ergebnis["url"] == "u2":
            raise halt
        ergebnis["kombinationen"].append({"belegt": True, "gewaehlt": ["x"]})
        sichern()

    monkeypatch.setattr(skript, "Browser", StummerBrowser)
    monkeypatch.setattr(skript, "geraeteliste", lambda *_a: (["u1", "u2", "u3"], ""))
    monkeypatch.setattr(skript, "geraet", geraet)
    gesichert: list[dict] = []
    eintrag = {"name": "o2", "start": "https://o2.test/"}
    aufruf = (None, StandKi(), eintrag, _args(tmp_path), tmp_path)

    def sichern(lauf: dict) -> None:
        gesichert.append(json.loads(json.dumps(lauf)))

    if isinstance(halt, skript.Abbruch):
        with pytest.raises(skript.Abbruch):
            skript.ein_anbieter(*aufruf, sichern)
    else:
        skript.ein_anbieter(*aufruf, sichern)
    letzter = gesichert[-1]
    assert [g["url"] for g in letzter["geraete"]] == ["u1", "u2"]
    assert letzter["geraete"][0]["kombinationen"] == [
        {"belegt": True, "gewaehlt": ["x"]}
    ]
    assert letzter["abbruch"] == str(halt)
    assert letzter["ki"] == {"antworten": {"nvidia:kimi": 3}}


def test_sigterm_wird_zur_ausnahme(monkeypatch):
    with pytest.raises(skript.Abbruch):
        skript._abbrechen(signal.SIGTERM, None)


def test_kette_der_konfiguration_ist_startmodell_ersatzschluessel_dann_gemini():
    konfig = yaml.safe_load((REPO / "config/geraete_methode.yaml").read_text())
    namen = [g["modell"] for g in skript.kette(konfig, None)]
    assert namen == [
        "nvidia:moonshotai/kimi-k3.1-pro",
        "nvidia3:moonshotai/kimi-k3.1-pro",
        "nvidia4:moonshotai/kimi-k3.1-pro",
        "nvidia2:moonshotai/kimi-k3.1-pro",
        "google:gemini-3.5-flash-lite",
        "google:gemma-4-31b-it",
    ]
    mistral = "nvidia2:mistralai/mistral-large-4-1t-a52b"
    assert [g["modell"] for g in skript.kette(konfig, mistral)][0] == mistral
    settings = yaml.safe_load((REPO / "config/settings.yaml").read_text())
    endpunkte = {f"{e['anbieter']}:{e['modell']}" for e in settings["frei_endpunkte"]}
    assert set(namen) | {mistral} <= endpunkte
