"""Tor-Befunde Lauf #21 (18.12.2026, 17 ROT, alle Regel 7).

Zwei Geräte, ein Muster: Der Wegfall sass auf Varianten-Ebene
(Farbe x Speicher), nicht auf Modell- oder Speicherebene.

1. congstar Samsung Galaxy S26 (24 Zeilen): 256 GB white ist weg,
   angeboten wird nur noch 512 GB cobalt violet (live 18.12.2026,
   Produktseite HTTP 200, 16 Bündel, alle 512 GB cobalt violet).
2. o2 Apple iPhone 17 Pro Max (36 Zeilen): Tiefblau steht nur noch
   bei 512 GB in den Farb-Optionen; die Startseite 256 GB Cosmic
   Orange nennt als Farbe nur Cosmic Orange, die Seite
   256 GB Tiefblau ist HTTP 404 (live 18.12.2026). Der Leser folgte
   Farben nur von der Startseite und las Tiefblau gar nicht mehr -
   auch nicht bei 512 GB, wo der Shop sie anbietet.

Reparatur allgemein: Der o2-Leser erkundet den ganzen
Schalter-Graphen (Farbe kann an der Speicherstufe hängen) und führt
ein Varianten-Inventar aus den Optionslisten des Shops. Das Tor
prüft im Inventar das Paar (Speicher, Farbe), nicht nur die
Speicherstufe; ein unvollständiges Inventar belegt nichts, und eine
noch angebotene Variante ohne Zeile bleibt ROT. Kein Netz in den
Tests: Abrufe sind Attrappen.
"""

from __future__ import annotations

import importlib.util
import pathlib
import sys

from tor_hilfe import weitergefuehrt

WURZEL = pathlib.Path(__file__).resolve().parents[1]
TEILE = WURZEL / "outputs" / "poc-daten" / "teile"
sys.path.insert(0, str(WURZEL / "src"))
sys.path.insert(0, str(TEILE))

from telco_radar.collect.geraete import o2  # noqa: E402
from telco_radar.collect.geraete.o2_folgeseiten import (  # noqa: E402
    varianten_antworten,
)


def _lade(name: str, datei: str):
    spec = importlib.util.spec_from_file_location(name, TEILE / datei)
    modul = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modul)
    return modul


tor = _lade("tor_lauf21_test", "tor.py")


def _zeile(anbieter, geraet, speicher, farbe, tarif, laufzeit="24",
           zahlweise=None, url="https://example.invalid/x",
           preis="10.0"):
    return {
        "anbieter": anbieter, "geraet": geraet,
        "speicher_gb": str(speicher), "farbe": farbe,
        "tarif_name": tarif,
        "zahlweise": zahlweise or f"Raten {laufzeit} Monate",
        "laufzeit_monate": str(laufzeit),
        "kundengruppe": "Standard",
        "tarif_monatlich": preis, "geraet_zuzahlung": "1.0",
        "geraet_monatsrate": "20.0", "anschlusspreis": "39.99",
        "gesamtkosten_eur": "900.0", "quelle_url": url,
        "abgerufen_am": tor.HEUTE,
    }


def _regel7(monkeypatch, gestern, heute, teile_json, antworten=None):
    tor.BEFUNDE.clear()
    monkeypatch.setattr(tor, "_tabelle_gestern", lambda: gestern)
    monkeypatch.setattr(tor, "_modell_noch_im_soll",
                        lambda zeile, live: True)
    antworten = antworten or {}

    def hole(url, **kwargs):
        return antworten[url]

    monkeypatch.setattr(
        tor, "loch",
        lambda http_cfg, quellen, name, timeout=None: hole)
    tor.regel7_gestern(
        {"tabelle": heute, "teile_json": teile_json, "teile_csv": {}},
        {}, {}, {}, ohne_abruf=False)
    return list(tor.BEFUNDE)


def _rot(befunde):
    return [b for b in befunde if b["art"] == "ROT"]


def _luecken(befunde, textteil):
    return [b for b in befunde if b["art"] == "LUECKE"
            and textteil in b["text"]]


# ----------------------------------------------------------------------
# o2-Leser: Farbe haengt an der Speicherstufe
# ----------------------------------------------------------------------

def _opt(name, uri, selected=False):
    return {"displayValue": name, "selected": selected,
            "selectCall": {"link": {"uri": uri}}}


def _seite(farben, stufen, gewaehlte_farbe, gewaehlte_stufe):
    return {"hardware": {
        "colorOptions": [
            _opt(f, f"{f}/{gewaehlte_stufe}", f == gewaehlte_farbe)
            for f in farben],
        "storageOptions": [
            _opt(f"{s} GB", f"{gewaehlte_farbe}/{s}",
                 s == gewaehlte_stufe) for s in stufen],
        "paymentOptions": [
            _opt("36 Monate", "36", True), _opt("24 Monate", "24")],
    }}


def test_o2_farbe_nur_an_anderer_stufe_wird_gelesen():
    """Start 256 Cosmic Orange (Farb-Optionen nur Cosmic Orange),
    Tiefblau erst auf der 512-GB-Seite: Tiefblau 512 muss gelesen
    werden, Tiefblau 256 darf nicht erfunden werden."""
    seiten = {
        "Cosmic Orange/256": _seite(
            ["Cosmic Orange"], [256, 512], "Cosmic Orange", 256),
        "Cosmic Orange/512": _seite(
            ["Cosmic Orange", "Tiefblau"], [256, 512],
            "Cosmic Orange", 512),
        "Tiefblau/512": _seite(
            ["Cosmic Orange", "Tiefblau"], [512], "Tiefblau", 512),
    }
    abrufe = []

    def folge(seite, art):
        out = []
        for o in seite["hardware"][art]:
            if o.get("selected"):
                continue
            uri = o["selectCall"]["link"]["uri"]
            if uri in seiten:
                abrufe.append(uri)
                out.append((seiten[uri], uri))
        return out

    z = {}
    antworten = varianten_antworten(
        seiten["Cosmic Orange/256"], "Cosmic Orange/256", folge, z)
    adressen = [u for _, u in antworten]
    assert "Tiefblau/512" in adressen
    assert "Tiefblau/256" not in adressen
    # Kein Doppelabruf derselben Seite ueber mehrere Schalter.
    assert len(abrufe) == len(set(abrufe)), abrufe
    assert z["farbseiten"] == 1


def test_o2_varianten_inventar_aus_optionslisten():
    antworten = [
        (_seite(["Cosmic Orange"], [256, 512], "Cosmic Orange", 256),
         "u1"),
        (_seite(["Cosmic Orange", "Tiefblau"], [256, 512],
                "Cosmic Orange", 512), "u2"),
        (_seite(["Cosmic Orange", "Tiefblau"], [512], "Tiefblau", 512),
         "u3"),
    ]
    inventar = o2._varianten_inventar(
        antworten, {"strukturierter_name": "Apple iPhone 17 Pro Max"},
        "u1", unvollstaendig=False)
    paare = {(v["speicher_gb"], v["farbe"])
             for v in inventar["varianten"]}
    assert paare == {(256, "Cosmic Orange"), (512, "Cosmic Orange"),
                     (512, "Tiefblau")}
    assert inventar["speicher_angeboten"] == [256, 512]
    assert inventar["unvollstaendig"] is False


# ----------------------------------------------------------------------
# Tor: Paar (Speicher, Farbe) im Inventar
# ----------------------------------------------------------------------

def test_congstar_variantenwegfall_paar_ist_luecke(monkeypatch):
    gestern = [
        _zeile("congstar", "Samsung Galaxy S26", 256, "white",
               "Allnet Flat XS", laufzeit="24"),
        _zeile("congstar", "Samsung Galaxy S26", 256, "white",
               "Allnet Flat XS", laufzeit="36"),
        _zeile("congstar", "Samsung Galaxy S26", 256, "white",
               "Allnet Flat XS", laufzeit="",
               zahlweise="Einmalzahlung mit Tarif"),
    ]
    heute = [_zeile("congstar", "Samsung Galaxy S26", 512,
                    "cobalt-violet", "Allnet Flat XS", preis="12.0")]
    teile = {"congstar": {"varianten_je_modell": [{
        "geraet": "Samsung Galaxy S26",
        "varianten": [{"speicher_gb": 512, "farbe": "cobalt violet"}],
        "speicher_angeboten": [512]}]}}
    befunde = _regel7(
        monkeypatch, gestern, heute, teile,
        antworten={"https://example.invalid/x": (404, "")})
    assert not _rot(befunde), befunde
    assert _luecken(befunde, "256 GB white steht nicht mehr")


def test_o2_farbe_nur_noch_an_anderer_stufe_ist_luecke(monkeypatch):
    heute = [
        _zeile("o2", "Apple iPhone 17 Pro Max", 256, "cosmic-orange",
               "O2 Mobile S mit 15 GB+ (24 Mon.)", preis="12.0"),
        _zeile("o2", "Apple iPhone 17 Pro Max", 512, "tiefblau",
               "O2 Mobile S mit 15 GB+ (24 Mon.)", preis="14.0"),
    ]
    gestern = [_zeile("o2", "Apple iPhone 17 Pro Max", 256, "tiefblau",
                      "O2 Mobile S mit 15 GB+ (24 Mon.)"), *heute]
    teile = {"o2": {"varianten_je_modell": [{
        "geraet": "Apple iPhone 17 Pro Max",
        "varianten": [
            {"speicher_gb": 256, "farbe": "Cosmic Orange"},
            {"speicher_gb": 512, "farbe": "Cosmic Orange"},
            {"speicher_gb": 512, "farbe": "Tiefblau"}],
        "speicher_angeboten": [256, 512],
        "unvollstaendig": False}]}}
    befunde = _regel7(
        monkeypatch, gestern, heute, teile,
        antworten={"https://example.invalid/x": (404, "")})
    assert not _rot(befunde), befunde
    assert _luecken(befunde, "256 GB tiefblau steht nicht mehr")


def test_variante_noch_angeboten_ohne_zeile_wird_weitergefuehrt(monkeypatch):
    # Negativfall: Das Paar steht noch im Inventar, die Zeile fehlt -
    # Leserlücke, keine benannte Lücke.
    gestern = [_zeile("o2", "Apple iPhone 17 Pro Max", 512, "tiefblau",
                      "O2 Mobile S mit 15 GB+ (24 Mon.)")]
    heute = [_zeile("o2", "Apple iPhone 17 Pro Max", 256,
                    "cosmic-orange",
                    "O2 Mobile S mit 15 GB+ (24 Mon.)", preis="12.0")]
    teile = {"o2": {"varianten_je_modell": [{
        "geraet": "Apple iPhone 17 Pro Max",
        "varianten": [
            {"speicher_gb": 256, "farbe": "Cosmic Orange"},
            {"speicher_gb": 512, "farbe": "Tiefblau"}],
        "speicher_angeboten": [256, 512],
        "unvollstaendig": False}]}}
    befunde = _regel7(monkeypatch, gestern, heute, teile)
    weitergefuehrt(befunde)


def test_unvollstaendiges_inventar_belegt_nichts(monkeypatch):
    # Negativfall: Folgeseite nicht lesbar - das Inventar darf den
    # Wegfall nicht belegen.
    heute = [_zeile("o2", "Apple iPhone 17 Pro Max", 256,
                    "cosmic-orange",
                    "O2 Mobile S mit 15 GB+ (24 Mon.)", preis="12.0")]
    gestern = [_zeile("o2", "Apple iPhone 17 Pro Max", 256, "tiefblau",
                      "O2 Mobile S mit 15 GB+ (24 Mon.)"), *heute]
    teile = {"o2": {"varianten_je_modell": [{
        "geraet": "Apple iPhone 17 Pro Max",
        "varianten": [{"speicher_gb": 256, "farbe": "Cosmic Orange"}],
        "speicher_angeboten": [256],
        "unvollstaendig": True}]}}
    befunde = _regel7(monkeypatch, gestern, heute, teile)
    weitergefuehrt(befunde)


def test_verworfene_kombination_weitergefuehrt_mit_grund_auch_einmalzahlung(
        monkeypatch):
    # congstar: verworfener Satz führt Ausgang für Raten UND
    # Einmalzahlung - weitergeführt mit Grund statt „ohne Grund".
    gestern = [
        _zeile("congstar", "Samsung Galaxy S26", 256, "white",
               "Allnet Flat XS", laufzeit="24"),
        _zeile("congstar", "Samsung Galaxy S26", 256, "white",
               "Allnet Flat XS", laufzeit="",
               zahlweise="Einmalzahlung mit Tarif"),
    ]
    ausgaenge = [{
        "geraet": "Samsung Galaxy S26", "tarif_name": "Allnet Flat XS",
        "kundengruppe": "Standard", "speicher_gb": 256,
        "farbe": "white", "zahlweise": zahlweise,
        "laufzeit_monate": laufzeit, "ausgang": "keine_zeilen",
        "grund": "Bündelsatz der Produktantwort wurde verworfen",
    } for zahlweise, laufzeit in (
        ("Raten 24 Monate", 24), ("Einmalzahlung mit Tarif", ""))]
    teile = {"congstar": {"ausgaenge": ausgaenge}}
    befunde = _regel7(monkeypatch, gestern, [], teile)
    assert "keine_zeilen" in weitergefuehrt(befunde), befunde
    assert "ohne Grund" not in weitergefuehrt(befunde), befunde
