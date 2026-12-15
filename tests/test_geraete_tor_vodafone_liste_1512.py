"""Tor-Befunde Lauf #11 (15.12.2026, 3 ROT): Vodafone-Liste.

Zwei Befunde betrafen Vodafone: „Zeilen ohne Listeneintrag –
iPhone 17 Pro Max" und „Soll-Zahl veraltet – Liste 46, Shop 45".

Ursache, live belegt 15.12.2026: Der Lauf dauert rund 3 Stunden,
Vodafone liest als erster Anbieter, das Tor prüft zuletzt gegen
eine frische Geräteliste. Die Leserliste trug 46 Geräte mit
iPhone 17 Pro Max (Zeilen gelesen), die frische Liste nur noch
45 ohne das Gerät (Consumer 45, Young 44, beide ohne iPhone 17
Pro Max; die Hubpage zeigt nur noch die allgemeine iPhone-Seite).
Die Liste hat sich während des Laufs geändert - kein Leserfehler,
aber das Tor konnte es nicht einordnen und meldete ROT.

Reparatur allgemein: Der Leser speichert seine Geräteliste
(Name, virtualItemId, Hubpage) in vodafone.json. Zeilen ohne
frischen Listeneintrag zählen nur mit Beleg über die ID aus der
Leserliste: Liefern Detail und Tarife im Neuabruf weiter
Angebote, ist es ein Listen-Widerspruch des Shops (benannte
Lücke, Zeilen bleiben). Ohne Snapshot, ohne Angebot (aus dem
Verkauf genommen, Zeilen veraltet) oder nicht prüfbar bleibt es
ROT. Die Soll-Zahl wird gegen die Leserliste geprüft, die
Änderung zur frischen Liste steht je Gerät benannt. Kein Netz:
Abrufe sind Attrappen in der Form der Schnittstelle.
"""

from __future__ import annotations

import importlib.util
import json
import pathlib

WURZEL = pathlib.Path(__file__).resolve().parents[1]
TEILE = WURZEL / "outputs" / "poc-daten" / "teile"


def _lade(name: str, datei: str):
    spec = importlib.util.spec_from_file_location(name, TEILE / datei)
    modul = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modul)
    return modul


tor = _lade("tor_vodafone_liste_test", "tor.py")
vodafone_lauf = _lade("vodafone_lauf_liste_test", "vodafone_lauf.py")

MAX = {"name": "iPhone 17 Pro Max", "virtualItemId": "230",
       "hubpage": "https://www.vodafone.de/privat/handys/"
                  "iphone-17-pro-max.html"}
IPHONE17 = {"name": "iPhone 17", "virtualItemId": "224",
            "hubpage": "https://www.vodafone.de/privat/handys/"
                       "iphone-17.html"}


def _liste_text(eintraege: list[dict]) -> str:
    return json.dumps({"data": {
        "numberOfDevices": len(eintraege),
        "devices": [{
            "modelName": e["name"],
            "virtualItemId": e["virtualItemId"],
            "hubpage": {"href": e["hubpage"].removeprefix(
                "https://www.vodafone.de")},
        } for e in eintraege],
    }})


def _detail_text(name: str = "iPhone 17 Pro Max") -> str:
    return json.dumps({"data": {
        "modelName": name,
        "atomics": [{"hardwareId": "111"}, {"hardwareId": "112"}],
    }})


def _tarif_text() -> str:
    return json.dumps({"data": [{
        "hardware": {"hardwareId": "111"},
        "tariffs": [{
            "tariffName": "GigaMobil M",
            "virtualItemId": "9",
            "atomics": [{"prices": {"composition": [{}]}}],
        }],
    }]})


def _hole(detail=(200, None), tarif=(200, None)):
    """Abruf-Attrappe: Detail- und Tarifantwort aus der Vorgabe."""
    def hole(url, **kwargs):
        if "/virtualItem/" in url:
            status, text = detail
            return status, _detail_text() if text is None else text
        if "/tariff/" in url:
            status, text = tarif
            return status, _tarif_text() if text is None else text
        raise KeyError(url)
    return hole


# ----------------------------------------------------------------------
# Leser-Snapshot und Listenform
# ----------------------------------------------------------------------

def test_leser_snapshot_traegt_name_id_hubpage():
    text = _liste_text([IPHONE17, MAX, MAX])  # doppelte ID zählt einmal
    snapshot = vodafone_lauf.geraeteliste_snapshot(text)
    assert snapshot == [IPHONE17, MAX]
    # Das Tor liest die frische Liste in derselben Form.
    assert tor._vodafone_liste_eintraege(text) == snapshot


def test_snapshot_ohne_id_wird_nicht_geraten():
    text = json.dumps({"data": {"devices": [
        {"modelName": "Ohne ID"}, {"virtualItemId": "1"}]}})
    snapshot = vodafone_lauf.geraeteliste_snapshot(text)
    assert [e["virtualItemId"] for e in snapshot] == ["1"]


# ----------------------------------------------------------------------
# Angebots-Beleg über die ID aus der Leserliste
# ----------------------------------------------------------------------

def test_beleg_verkauft_weiter():
    art, beleg = tor._vodafone_angebot_beleg(MAX, _hole(), {})
    assert art == "verkauft_weiter"
    assert "GigaMobil M" in beleg


def test_beleg_kein_angebot_bei_404():
    art, _ = tor._vodafone_angebot_beleg(
        MAX, _hole(detail=(404, "")), {})
    assert art == "kein_angebot"


def test_beleg_kein_angebot_ohne_tarife():
    art, _ = tor._vodafone_angebot_beleg(
        MAX, _hole(tarif=(200, json.dumps({"data": []}))), {})
    assert art == "kein_angebot"


def test_beleg_nicht_pruefbar_bei_blockade():
    # Negativfall: 403 belegt nichts - weder Verkauf noch Wegfall.
    art, _ = tor._vodafone_angebot_beleg(
        MAX, _hole(detail=(403, "blocked")), {})
    assert art == "nicht_pruefbar"


def test_beleg_nicht_pruefbar_bei_falschem_modell():
    # Negativfall: Detailantwort nennt ein anderes Gerät.
    art, _ = tor._vodafone_angebot_beleg(
        MAX, _hole(detail=(200, _detail_text("iPhone 17"))), {})
    assert art == "nicht_pruefbar"


# ----------------------------------------------------------------------
# Regel 1: Leserliste 46, frische Liste 45 (Lauf #11 in klein)
# ----------------------------------------------------------------------

def _regel1_vodafone(monkeypatch, detail=(200, None),
                     tarif=(200, None), snapshot=(IPHONE17, MAX),
                     soll=2):
    frisch = _liste_text([IPHONE17])
    antworten_hole = _hole(detail=detail, tarif=tarif)

    def hole(url, **kwargs):
        if url == tor.LISTE_VODAFONE:
            return 200, frisch
        return antworten_hole(url, **kwargs)

    monkeypatch.setattr(
        tor, "loch",
        lambda http_cfg, quellen, name, timeout=None: hole)
    tor.BEFUNDE.clear()
    daten = {
        "teile_csv": {
            "vodafone": [{"geraet": "iPhone 17"},
                         {"geraet": "iPhone 17 Pro Max"}],
            "o2": [], "telekom": [], "congstar": [], "tarifwelt": [],
        },
        "teile_json": {"vodafone": {
            "modelle_soll": soll,
            "geraeteliste": {"stand": "2026-12-15",
                             "modelle": list(snapshot)},
        }},
    }
    tor.regel1_soll(daten, {}, {}, ohne_abruf=False)
    return [b for b in tor.BEFUNDE
            if b["regel"] == 1 and b["anbieter"] == "Vodafone"]


def test_regel1_listen_widerspruch_ist_benannte_luecke(monkeypatch):
    befunde = _regel1_vodafone(monkeypatch)
    assert not [b for b in befunde if b["art"] == "ROT"], befunde
    luecken = [b for b in befunde if b["art"] == "LUECKE"]
    assert any("iPhone 17 Pro Max" in b["text"]
               and "Listen-Widerspruch" in b["text"]
               for b in luecken), befunde
    # Die geänderte Soll-Zahl steht benannt, nicht als ROT.
    assert any("Geräteliste seit dem Leser geändert" in b["text"]
               for b in luecken), befunde


def test_regel1_aus_verkauf_genommen_bleibt_rot(monkeypatch):
    # Negativfall: kein Angebot mehr - Zeilen veraltet, ROT.
    befunde = _regel1_vodafone(monkeypatch, detail=(404, ""))
    rot = [b for b in befunde if b["art"] == "ROT"]
    assert any("iPhone 17 Pro Max" in b["text"]
               and "aus dem Verkauf genommen" in b["text"]
               for b in rot), befunde


def test_regel1_ohne_snapshot_bleibt_rot(monkeypatch):
    # Negativfall: alter Bericht ohne Leserliste - kein Beleg.
    befunde = _regel1_vodafone(monkeypatch, snapshot=(), soll=2)
    rot = [b for b in befunde if b["art"] == "ROT"]
    assert any("Zeilen ohne Listeneintrag" in b["text"]
               for b in rot), befunde


def test_regel1_soll_widerspricht_leserliste_bleibt_rot(monkeypatch):
    # Negativfall: Soll-Zahl passt nicht zur eigenen Leserliste.
    befunde = _regel1_vodafone(monkeypatch, soll=3)
    rot = [b for b in befunde if b["art"] == "ROT"]
    assert any("Soll-Zahl widerspricht der Leserliste" in b["text"]
               for b in rot), befunde
