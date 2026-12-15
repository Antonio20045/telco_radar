"""Tor-Befunde Lauf #13 (15.12.2026, rot: 2 ROT, 72 Lücken, 56 OK).

1. Telekom Samsung Galaxy Z Fold8 / MagentaMobil L Young: 4 Zeilen
   verschwunden, Abruf HTTP 503. Der Browser-Leser wiederholte einen
   vorübergehenden Serverfehler nicht und führte jeden 503 als
   Blockade. Reparatur: reiner Serverfehler (500/502/503 ohne
   Challenge) wird begrenzt mit Pause und derselben ehrlichen
   Kennung wiederholt - Produktseite, Kategorieseite, Listen-Abruf.
   Schutzantworten (202/403/406/429, 503 mit Challenge) werden nie
   wiederholt; bleibt es beim 503, bleibt es ROT mit Grund, nie ein
   Wegfall-Beleg. Dieselbe Regel in der Tarifwelt (einmalig-Abrufe)
   und bei den Tor-Neuabrufen.
2. o2 iPhone 16 Pro (gebraucht): 1 Zeile verschwunden ohne Grund.
   Ursache: Der Leser vertiefte nur die gewählte Farbe; die andere
   angebotene Farbe stand nur als Katalogzeile in der Tabelle und
   verschwand beim Wechsel der Vorgabe-Farbe. Reparatur in
   `o2_folgeseiten.varianten_antworten` (alle Farben), Tests in
   `test_geraete_o2_speicher_farbe_2411.py`. Hier der Negativfall:
   eine verschwundene Zeile ohne Ausgang oder mit Fehler-Ausgang
   bleibt ROT.
"""

from __future__ import annotations

import importlib.util
import pathlib
import sys

import pytest

WURZEL = pathlib.Path(__file__).resolve().parents[1]
TEILE = WURZEL / "outputs" / "poc-daten" / "teile"
sys.path.insert(0, str(WURZEL / "src"))
sys.path.insert(0, str(TEILE))

from telco_radar.collect.geraete import tarifwelt_lauf  # noqa: E402
from telco_radar.collect.geraete.basis import GeraeteAbrufFehler  # noqa: E402


def _lade(name: str, datei: str):
    spec = importlib.util.spec_from_file_location(name, TEILE / datei)
    modul = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modul)
    return modul


telekom_browser = _lade("telekom_browser_lauf13", "telekom_browser.py")
tor = _lade("tor_lauf13", "tor.py")


# ----------------------------------------------------------------------
# Telekom: Wiederholung nur bei reinem Serverfehler
# ----------------------------------------------------------------------

class _Antwort:
    def __init__(self, status, text="", headers=None):
        self.status = status
        self._text = text
        self.headers = headers or {}

    def body(self):
        return self._text.encode()


class _Seite:
    def __init__(self, antworten):
        self.antworten = list(antworten)
        self.adressen = []

    def goto(self, url, wait_until=None, timeout=None):
        self.adressen.append(url)
        return self.antworten.pop(0)

    def wait_for_timeout(self, ms):
        pass


def test_telekom_503_voruebergehend_wird_wiederholt():
    seite = _Seite([_Antwort(503, "Wartungsarbeiten"), _Antwort(200, "da")])
    pausen = []
    antwort, versuche, schutz = telekom_browser.seite_laden(
        seite, "https://example.invalid/x", warte=pausen.append)
    assert antwort.status == 200
    assert versuche == 2
    assert schutz is False
    assert pausen == [telekom_browser.WIEDERHOL_PAUSEN[0]]
    assert len(set(seite.adressen)) == 1


def test_telekom_503_dauerhaft_bleibt_fehler_mit_versuchszahl():
    seite = _Seite([_Antwort(503, "weg")] * 3)
    antwort, versuche, schutz = telekom_browser.seite_laden(
        seite, "https://example.invalid/x", warte=lambda s: None)
    assert antwort.status == 503
    assert versuche == telekom_browser.ABRUF_VERSUCHE == 3
    assert schutz is False


@pytest.mark.parametrize("antwort", [
    _Antwort(503, "<title>Just a moment...</title>"),
    _Antwort(503, "x", {"cf-mitigated": "challenge"}),
    _Antwort(403, "verboten"),
    _Antwort(406, "verboten"),
    _Antwort(429, "zu viel", {"retry-after": "5"}),
    _Antwort(202, "Prüfseite"),
], ids=["503-challenge", "503-kopf", "403", "406", "429", "202"])
def test_telekom_schutzantwort_wird_nie_wiederholt(antwort):
    seite = _Seite([antwort, _Antwort(200, "da")])
    geladen, versuche, schutz = telekom_browser.seite_laden(
        seite, "https://example.invalid/x", warte=lambda s: None)
    assert geladen.status == antwort.status
    assert versuche == 1
    assert len(seite.adressen) == 1
    if antwort.status == 503:
        assert schutz is True


def test_telekom_retry_after_wird_beachtet_und_begrenzt():
    seite = _Seite([
        _Antwort(503, "weg", {"retry-after": "30"}), _Antwort(200, "da")])
    pausen = []
    antwort, versuche, _ = telekom_browser.seite_laden(
        seite, "https://example.invalid/x", warte=pausen.append)
    assert (antwort.status, versuche) == (200, 2)
    assert pausen == [30.0]
    seite = _Seite([
        _Antwort(503, "weg", {"retry-after": "3600"}), _Antwort(200, "da")])
    antwort, versuche, _ = telekom_browser.seite_laden(
        seite, "https://example.invalid/x", warte=lambda s: None)
    assert (antwort.status, versuche) == (503, 1)


def test_telekom_listen_abruf_wiederholt_serverfehler(monkeypatch):
    antworten = [{"fehler": 503, "text": "Wartung"},
                 {"resultCount": 1, "data": [{}]}]
    monkeypatch.setattr(
        telekom_browser, "_listing_seite",
        lambda seite, nr, kopf=None: antworten.pop(0))
    antwort, versuche = telekom_browser._listing_mit_wiederholung(
        None, 0, warte=lambda s: None)
    assert antwort["resultCount"] == 1
    assert versuche == 2
    antworten = [{"fehler": 503, "text": "Just a moment..."},
                 {"resultCount": 1, "data": [{}]}]
    monkeypatch.setattr(
        telekom_browser, "_listing_seite",
        lambda seite, nr, kopf=None: antworten.pop(0))
    antwort, versuche = telekom_browser._listing_mit_wiederholung(
        None, 0, warte=lambda s: None)
    assert antwort["fehler"] == 503
    assert versuche == 1


# ----------------------------------------------------------------------
# Tarifwelt und Tor-Neuabruf: dieselbe Regel
# ----------------------------------------------------------------------

class _Abruf(tuple):
    def __new__(cls, status, text, schutz=False):
        self = super().__new__(cls, (status, text))
        self.schutz = schutz
        return self


def test_tarifwelt_503_voruebergehend_wird_wiederholt():
    antworten = [_Abruf(503, "weg"), _Abruf(200, "{}")]
    lauf = tarifwelt_lauf.Lauf()
    text = tarifwelt_lauf._abruf(
        lambda url, **kw: antworten.pop(0), "https://example.invalid",
        lauf, warte=lambda s: None)
    assert text == "{}"
    assert lauf.abrufe == 2


def test_tarifwelt_503_dauerhaft_bleibt_fehler():
    lauf = tarifwelt_lauf.Lauf()
    with pytest.raises(GeraeteAbrufFehler) as fehler:
        tarifwelt_lauf._abruf(
            lambda url, **kw: _Abruf(503, "weg"),
            "https://example.invalid", lauf, warte=lambda s: None)
    assert fehler.value.status == 503
    assert fehler.value.schutz is False
    assert "nach 3 Versuch" in str(fehler.value)
    assert lauf.abrufe == 3


def test_tarifwelt_schutzantwort_bricht_ohne_wiederholung_ab():
    aufrufe = []

    def hole(url, **kw):
        aufrufe.append(url)
        return _Abruf(503, "challenge", schutz=True)

    with pytest.raises(GeraeteAbrufFehler) as fehler:
        tarifwelt_lauf._abruf(hole, "https://example.invalid",
                              tarifwelt_lauf.Lauf(), warte=lambda s: None)
    assert fehler.value.schutz is True
    assert len(aufrufe) == 1


def test_tor_neuabruf_wiederholt_nur_reinen_serverfehler():
    antworten = [_Abruf(503, "weg"), _Abruf(200, "da")]
    status, _ = tor.hole_mit_wiederholung(
        lambda url, **kw: antworten.pop(0), "https://example.invalid",
        warte=lambda s: None)
    assert status == 200
    antworten = [_Abruf(503, "challenge", schutz=True), _Abruf(200, "da")]
    status, _ = tor.hole_mit_wiederholung(
        lambda url, **kw: antworten.pop(0), "https://example.invalid",
        warte=lambda s: None)
    assert status == 503
    assert len(antworten) == 1


# ----------------------------------------------------------------------
# Tor Regel 7: Negativfälle bleiben ROT
# ----------------------------------------------------------------------

def _zeile(anbieter, geraet, tarif, farbe="schwarz", laufzeit="36",
           kundengruppe="Standard", preis="14.99", rate="24.0"):
    return {
        "anbieter": anbieter, "geraet": geraet, "speicher_gb": "128",
        "farbe": farbe, "tarif_name": tarif,
        "zahlweise": f"Raten {laufzeit} Monate",
        "laufzeit_monate": laufzeit, "kundengruppe": kundengruppe,
        "tarif_monatlich": preis, "geraet_zuzahlung": "1.0",
        "geraet_monatsrate": rate, "anschlusspreis": "39.99",
        "gesamtkosten_eur": "1451.62",
        "quelle_url": "https://example.invalid/x",
    }


def _regel7(monkeypatch, gestern, heute, teile_json):
    tor.BEFUNDE.clear()
    monkeypatch.setattr(tor, "_tabelle_gestern", lambda: gestern)
    monkeypatch.setattr(tor, "_modell_noch_im_soll",
                        lambda zeile, live: True)
    monkeypatch.setattr(
        tor, "loch",
        lambda http_cfg, quellen, name, timeout=None: (
            lambda url, **kw: (200, "seite")))
    tor.regel7_gestern(
        {"tabelle": heute, "teile_json": teile_json, "teile_csv": {}},
        {}, {}, {}, ohne_abruf=False)
    return list(tor.BEFUNDE)


def test_telekom_dauerhaft_503_bleibt_rot(monkeypatch):
    gestern = [_zeile("Telekom", "Samsung Galaxy Z Fold8",
                      "MagentaMobil L Young", kundengruppe="young")]
    teile = {"telekom": {"ausgaenge": [{
        "geraet": "Samsung Galaxy Z Fold8",
        "tarif_name": "MagentaMobil L Young", "kundengruppe": "young",
        "ausgang": "fehler", "grund": "HTTP 503 nach 3 Versuch(en)"}]}}
    befunde = _regel7(monkeypatch, gestern, [], teile)
    rot = [b for b in befunde if b["art"] == "ROT"]
    assert rot and "503" in rot[0]["text"], befunde


def test_o2_verschwundene_zeile_ohne_ausgang_bleibt_rot(monkeypatch):
    gestern = [_zeile("o2", "Apple iPhone 16 Pro (gebraucht)",
                      "O2 Mobile on Demand M Plus mit 50 GB+ (24 Mon.)",
                      farbe="titan schwarz erneuert b")]
    heute = [_zeile("o2", "Apple iPhone 16 Pro (gebraucht)",
                    "O2 Mobile S", farbe="titan wuestensand erneuert b",
                    preis="19.99", rate="30.0")]
    befunde = _regel7(monkeypatch, gestern, heute, {"o2": {}})
    assert [b for b in befunde if b["art"] == "ROT"], befunde


def test_o2_verworfene_kombination_mit_fehler_ausgang_bleibt_rot(monkeypatch):
    gestern = [_zeile("o2", "Apple iPhone 16 Pro (gebraucht)",
                      "O2 Mobile on Demand M Plus mit 50 GB+ (24 Mon.)",
                      farbe="titan schwarz erneuert b")]
    heute = [_zeile("o2", "Apple iPhone 16 Pro (gebraucht)",
                    "O2 Mobile S", farbe="titan wuestensand erneuert b",
                    preis="19.99", rate="30.0")]
    teile = {"o2": {"ausgaenge": [{
        "geraet": "Apple iPhone 16 Pro (gebraucht)",
        "tarif_name": "O2 Mobile on Demand M Plus mit 50 GB+ (24 Mon.)",
        "kundengruppe": "Standard", "speicher_gb": 128,
        "farbe": "titan schwarz erneuert b",
        "zahlweise": "Raten 36 Monate", "laufzeit_monate": 36,
        "ausgang": "fehler", "grund": "Farbseite nicht lesbar"}]}}
    befunde = _regel7(monkeypatch, gestern, heute, teile)
    rot = [b for b in befunde if b["art"] == "ROT"]
    assert rot and "fehler" in rot[0]["text"], befunde
