"""Tor-Befund Lauf #23 (18.12.2026, Abbruch vor dem Tor).

Der Schritt „congstar Einmalzahlung dazu" brach ab: iPhone 15,
nur 24 statt 24/36 Monate. Live 18.12.2026 belegt: congstar
führt das Apple iPhone 15 128 GB schwarz REFURBISHED Premium in
allen 8 Tarifen (Allnet Flat XS/S/M/L je mit Flex) nur mit
24 Monaten Raten, Einmalzahlung je Tarif belegt (445-589 EUR,
gleich dem Geräte-Gesamtbetrag). Echter Sortimentsstand, kein
Lesefehler - aber das Skript verlangte starr beide Laufzeiten.

Reparatur allgemein: Eine fehlende Ratenlaufzeit ist ein
Sortimentsbefund fürs Tor, kein Programmabbruch. Die
Einmalzahlungs-Zeile entsteht aus der genannten Schwesterzeile;
nicht eindeutige Kombinationen führen einen Ausgang
`keine_zeilen` mit Grund. Das Tor belegt einen
Laufzeit-Wegfall aus der Kombinationsliste des Inventars und
prüft den Neuabruf kombinationsgenau (Variante, Tarif,
Laufzeit), statt nur die Variante zu sehen. Kein Netz in den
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


def _lade(name: str, datei: str):
    spec = importlib.util.spec_from_file_location(name, TEILE / datei)
    modul = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modul)
    return modul


tor = _lade("tor_lauf23_test", "tor.py")
einmal = _lade("congstar_einmalzahlung_test",
               "congstar_einmalzahlung.py")

URL = "https://www.congstar.de/geraete/apple/" \
      "apple-iphone-15-refurbished-premium/"


def _satz(laufzeit="24", einmal="445.0", gesamt="445.0",
          tarif="Allnet Flat L", anschluss="15.0"):
    return {
        "geraet": "Apple iPhone 15", "speicher_gb": "128",
        "farbe": "schwarz", "tarif_name": tarif,
        "tarif_id": "allnet-flat-l", "netz": "",
        "kundengruppe": "Standard",
        "zahlweise": f"Raten {laufzeit} Monate",
        "laufzeit_monate": laufzeit,
        "einmalzahlung_mit_tarif": einmal,
        "geraet_gesamtbetrag": gesamt,
        "anschlusspreis": anschluss,
        "tarif_monatlich": "30.0", "tarif_bindung_monate": "24",
        "tarif_listenpreis": "30.0",
        "quelle_url": URL, "abgerufen_am": "2026-12-18",
        "geraet_zuzahlung": "49.0", "geraet_monatsrate": "16.5",
        "gesamtkosten_eur": "1200.0", "zeitraum_monate": laufzeit,
        "monatlich_schnitt_eur": "50.0", "luecke": "",
        "aktionen": "Bonus",
    }


# ----------------------------------------------------------------------
# Einmalzahlung: fehlende Laufzeit ist kein Abbruch
# ----------------------------------------------------------------------

def test_nur_24_monate_erzeugt_einmalzeile():
    neu, ausgaenge = einmal.einmalzeilen([_satz("24")])
    assert ausgaenge == []
    assert len(neu) == 1
    assert neu[0]["zahlweise"] == "Einmalzahlung mit Tarif"
    assert neu[0]["geraet_zuzahlung"] == "445.0"
    assert neu[0]["laufzeit_monate"] == ""


def test_nur_36_monate_erzeugt_einmalzeile():
    neu, ausgaenge = einmal.einmalzeilen([_satz("36")])
    assert ausgaenge == []
    assert len(neu) == 1
    assert neu[0]["geraet_zuzahlung"] == "445.0"


def test_24_und_36_erzeugt_eine_einmalzeile():
    neu, ausgaenge = einmal.einmalzeilen([_satz("24"), _satz("36")])
    assert ausgaenge == []
    assert len(neu) == 1


def test_doppelte_laufzeit_ausgang_statt_abbruch():
    neu, ausgaenge = einmal.einmalzeilen([_satz("24"), _satz("24")])
    assert neu == []
    assert len(ausgaenge) == 1
    assert ausgaenge[0]["ausgang"] == "keine_zeilen"
    assert ausgaenge[0]["zahlweise"] == "Einmalzahlung mit Tarif"


def test_einmalzahlung_nicht_belegt_ausgang_statt_abbruch():
    neu, ausgaenge = einmal.einmalzeilen(
        [_satz("24", einmal="", gesamt="445.0")])
    assert neu == []
    assert ausgaenge[0]["ausgang"] == "keine_zeilen"
    assert "nicht belegt" in ausgaenge[0]["grund"]


def test_widerspruechliche_schwestern_ausgang_statt_abbruch():
    neu, ausgaenge = einmal.einmalzeilen(
        [_satz("24"), _satz("36", anschluss="35.0")])
    assert neu == []
    assert ausgaenge[0]["ausgang"] == "keine_zeilen"
    assert "anschlusspreis" in ausgaenge[0]["grund"]


# ----------------------------------------------------------------------
# Tor Regel 7: Laufzeit-Wegfall aus dem Inventar
# ----------------------------------------------------------------------

def _zeile(laufzeit="24", zahlweise=None, preis="30.0"):
    return {
        "anbieter": "congstar", "geraet": "Apple iPhone 15",
        "speicher_gb": "128", "farbe": "schwarz",
        "tarif_name": "Allnet Flat L",
        "zahlweise": zahlweise or f"Raten {laufzeit} Monate",
        "laufzeit_monate": str(laufzeit),
        "kundengruppe": "Standard",
        "tarif_monatlich": preis, "geraet_zuzahlung": "49.0",
        "geraet_monatsrate": "16.5", "anschlusspreis": "15.0",
        "gesamtkosten_eur": "1200.0", "quelle_url": URL,
        "abgerufen_am": tor.HEUTE,
    }


def _inventar(laufzeiten):
    return {"congstar": {"varianten_je_modell": [{
        "geraet": "Apple iPhone 15", "url": URL,
        "varianten": [{"speicher_gb": 128, "farbe": "schwarz"}],
        "speicher_angeboten": [128],
        "kombinationen": [
            {"speicher_gb": 128, "farbe": "schwarz",
             "tarif_name": "Allnet Flat L",
             "laufzeit_monate": laufzeit}
            for laufzeit in laufzeiten]}]}}


def _regel7(monkeypatch, gestern, heute, teile_json, saetze):
    tor.BEFUNDE.clear()
    monkeypatch.setattr(tor, "_tabelle_gestern", lambda: gestern)
    monkeypatch.setattr(tor, "_modell_noch_im_soll",
                        lambda zeile, live: True)
    monkeypatch.setattr(
        tor, "loch",
        lambda http_cfg, quellen, name, timeout=None:
        lambda url, **kwargs: (200, "seite"))
    monkeypatch.setattr(
        tor.congstar, "lies_buendel",
        lambda text, url: saetze)
    tor.regel7_gestern(
        {"tabelle": heute, "teile_json": teile_json, "teile_csv": {}},
        {}, {}, {}, ohne_abruf=False)
    return list(tor.BEFUNDE)


def _satz_roh(laufzeit):
    return {"speicher_gb": 128, "farbe": "schwarz",
            "tarif_name": "Allnet Flat L",
            "laufzeit_monate": laufzeit,
            "einmalzahlung_mit_tarif": 445.0}


def test_laufzeit_wegfall_ist_benannte_luecke(monkeypatch):
    gestern = [_zeile("24"), _zeile("36")]
    heute = [_zeile("24")]
    befunde = _regel7(monkeypatch, gestern, heute,
                      _inventar([24]), [_satz_roh(24)])
    assert not [b for b in befunde if b["art"] == "ROT"], befunde
    assert any(b["art"] == "LUECKE" and "36 Monaten" in b["text"]
               for b in befunde), befunde


def test_laufzeit_im_neuabruf_widerspricht_wird_weitergefuehrt(monkeypatch):
    # Negativfall: Inventar sagt 36 weg, Neuabruf zeigt 36 noch
    # mit Preisen - Widerspruch wird weitergeführt.
    gestern = [_zeile("24"), _zeile("36")]
    heute = [_zeile("24")]
    befunde = _regel7(monkeypatch, gestern, heute,
                      _inventar([24]),
                      [_satz_roh(24), _satz_roh(36)])
    weitergefuehrt(befunde)


def test_kombination_noch_im_inventar_wird_weitergefuehrt(monkeypatch):
    # Negativfall: 36 steht noch im Inventar, Zeile fehlt -
    # Leserlücke, keine benannte Lücke.
    gestern = [_zeile("24"), _zeile("36")]
    heute = [_zeile("24")]
    befunde = _regel7(monkeypatch, gestern, heute,
                      _inventar([24, 36]),
                      [_satz_roh(24), _satz_roh(36)])
    weitergefuehrt(befunde)


def test_einmalzahlung_ausgang_weitergefuehrt_mit_grund(monkeypatch):
    # Nicht eindeutige Einmalzahlung: Ausgang keine_zeilen -
    # weitergeführt mit Grund statt Abbruch vor dem Tor.
    gestern = [_zeile("24"),
               _zeile("", zahlweise="Einmalzahlung mit Tarif")]
    heute = [_zeile("24")]
    teile = {"congstar": {"ausgaenge": [{
        "geraet": "Apple iPhone 15",
        "tarif_name": "Allnet Flat L",
        "kundengruppe": "Standard", "speicher_gb": "128",
        "farbe": "schwarz",
        "zahlweise": "Einmalzahlung mit Tarif",
        "laufzeit_monate": "", "ausgang": "keine_zeilen",
        "grund": "Einmalzahlung '' gegen Gesamtbetrag '445.0' "
                 "nicht belegt", "url": URL}]}}
    befunde = _regel7(monkeypatch, gestern, heute, teile,
                      [_satz_roh(24)])
    assert "nicht belegt" in weitergefuehrt(befunde), befunde
