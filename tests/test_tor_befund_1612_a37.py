"""Tor-Befund Lauf #15 (16.12.2026, rot: 1 ROT, 71 Lücken, 56 OK).

Regel 7: 4 Zeilen Telekom Samsung Galaxy A37 5G / MagentaMobil
M Young verschwunden, Leser-Ausgang `keine_zeilen`, Grund „Seite
nennt Tarif '' statt MF_17737". In der veröffentlichten Tabelle
vom 12.12. standen für das Gerät 34 Telekom-Zeilen (128 GB
awesome-lavender, Standard XS/S/M/L/XL und Young S/M/L/XL, je
Einmalzahlung + Raten 12/24/36, XL ohne 36), davon 4 M Young.

Live-Probe 16.12. morgens mit dem eigenen Abrufweg (Browser-
Leser): Liste 55 von 55, A37 in der Liste, alle 9 Tarifseiten
HTTP 200, M Young nennt MF_17737 und liefert alle 4 Zahlweisen.
Der Shop bietet die Kombination also an; im Lauf antwortete die
Seite einmal mit HTTP 200 und leerem `selectedTariff` - eine
unvollständige Antwort. Dieselbe Signatur stand schon am 12.12.
bei zwei anderen Kombinationen in den Lücken (moto g37 M Young,
Galaxy Z Flip8 XS). Der Leser legte sie nach einem Versuch als
`keine_zeilen` ab, statt sie wie einen reinen Serverfehler
(Lauf #13) begrenzt zu wiederholen.

Reparatur allgemein: `UnvollstaendigeSeite` (leere Tarif-ID oder
fehlender Tarifname) wird begrenzt mit Pause wiederholt, gleiche
Adresse und Kennung. Bleibt die Antwort tariflos, bleibt es
`keine_zeilen` und damit ROT - kein Wegfall-Beleg, Tor nicht
abgeschwächt. Blockade und eine Seite, die einen anderen Tarif
nennt, werden nie wiederholt. Kein Netz in den Tests.
"""

from __future__ import annotations

import importlib.util
import json
import pathlib
import sys

import pytest

WURZEL = pathlib.Path(__file__).resolve().parents[1]
TEILE = WURZEL / "outputs" / "poc-daten" / "teile"
sys.path.insert(0, str(WURZEL / "src"))
sys.path.insert(0, str(TEILE))

from telco_radar.collect.geraete.basis import GeraeteAbrufFehler  # noqa: E402


def _lade(name: str, datei: str):
    spec = importlib.util.spec_from_file_location(name, TEILE / datei)
    modul = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modul)
    return modul


import telekom_lauf  # noqa: E402 - dasselbe Modul, das der Browser-Leser nutzt
telekom_browser = _lade("telekom_browser_1612", "telekom_browser.py")

URL = ("https://www.telekom.de/shop/geraet/samsung/"
       "samsung-galaxy-a37-5g/?tariffId=MF_17737"
       "&tariffCategoryId=page-1679")


def _seite_html(tarif_id, tarif_name="MagentaMobil M Young"):
    staat = {"productDetailed": {"productDetailsData": {
        "contextBar": {"selectedTariff": {
            "id": tarif_id, "name": tarif_name}}}}}
    return ("<html><script>window.__INITIAL_STATE__ = "
            + json.dumps(staat) + ";</script></html>")


# ----------------------------------------------------------------------
# Einordnung: tariflos ist unvollständig, fremder Tarif ist es nicht
# ----------------------------------------------------------------------

def test_leere_tarif_id_ist_seite_ohne_tarif():
    lauf = telekom_lauf.Lauf("Test")
    with pytest.raises(telekom_lauf.UnvollstaendigeSeite,
                       match="Seite nennt Tarif '' statt MF_17737"):
        telekom_lauf._telekom_seite(
            _seite_html(""), URL, "MF_17737", "M Young", lauf,
            "Samsung Galaxy A37 5G", "samsung-galaxy-a37-5g")
    # Kein Ausgang, keine Variante aus der unvollständigen Antwort:
    # die Wiederholung darf nichts doppelt führen.
    assert lauf.ausgaenge == []
    assert lauf.varianten == []


def test_fehlender_tarifname_ist_seite_ohne_tarif():
    lauf = telekom_lauf.Lauf("Test")
    with pytest.raises(telekom_lauf.UnvollstaendigeSeite,
                       match="keinen Tarifnamen"):
        telekom_lauf._telekom_seite(
            _seite_html("MF_17737", ""), URL, "MF_17737", "M Young",
            lauf, "Samsung Galaxy A37 5G", "samsung-galaxy-a37-5g")


def test_anderer_tarif_ist_keine_unvollstaendige_antwort():
    lauf = telekom_lauf.Lauf("Test")
    with pytest.raises(GeraeteAbrufFehler,
                       match="Seite nennt Tarif 'MF_17791'") as fehler:
        telekom_lauf._telekom_seite(
            _seite_html("MF_17791", "MagentaMobil M"), URL,
            "MF_17737", "M Young", lauf,
            "Samsung Galaxy A37 5G", "samsung-galaxy-a37-5g")
    assert not isinstance(fehler.value, telekom_lauf.UnvollstaendigeSeite)


# ----------------------------------------------------------------------
# Browser-Leser: Wiederholung nur bei tarifloser Antwort
# ----------------------------------------------------------------------

class _Antwort:
    def __init__(self, status, text=""):
        self.status = status
        self._text = text
        self.headers = {}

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

    def content(self):
        return ""


def _lesen(seite, pausen):
    lauf = telekom_lauf.Lauf("Test")
    return telekom_browser.tarifseite_lesen(
        seite, URL, "MF_17737", "M Young", lauf,
        "Samsung Galaxy A37 5G", "samsung-galaxy-a37-5g",
        warte=pausen.append)


def test_tariflos_voruebergehend_wird_wiederholt(monkeypatch):
    ergebnisse = [telekom_lauf.UnvollstaendigeSeite(
                      "Seite nennt Tarif '' statt MF_17737"),
                  ["buendel"]]

    def seite_lesen(*args):
        ergebnis = ergebnisse.pop(0)
        if isinstance(ergebnis, Exception):
            raise ergebnis
        return ergebnis

    monkeypatch.setattr(telekom_browser, "_telekom_seite", seite_lesen)
    seite = _Seite([_Antwort(200, "leer"), _Antwort(200, "da")])
    pausen = []
    buendel, text = _lesen(seite, pausen)
    assert buendel == ["buendel"]
    assert text == "da"
    assert seite.adressen == [URL, URL]
    # Abstand je Abruf plus Wiederhol-Pause, nie ohne Pause.
    assert pausen == [telekom_browser.ABSTAND_SEKUNDEN,
                      telekom_browser.WIEDERHOL_PAUSEN[0],
                      telekom_browser.ABSTAND_SEKUNDEN]


def test_tariflos_dauerhaft_bleibt_keine_zeilen(monkeypatch):
    def seite_lesen(*args):
        raise telekom_lauf.UnvollstaendigeSeite(
            "Telekom Samsung Galaxy A37 5G M Young: "
            "Seite nennt Tarif '' statt MF_17737")

    monkeypatch.setattr(telekom_browser, "_telekom_seite", seite_lesen)
    seite = _Seite([_Antwort(200, "leer")] * 3)
    pausen = []
    with pytest.raises(telekom_lauf.UnvollstaendigeSeite,
                       match="Seite nennt Tarif ''"):
        _lesen(seite, pausen)
    assert len(seite.adressen) == telekom_browser.ABRUF_VERSUCHE == 3


@pytest.mark.parametrize("status", [202, 403, 406, 429])
def test_blockade_wird_nie_wiederholt(status):
    seite = _Seite([_Antwort(status, "schutz"), _Antwort(200, "da")])
    pausen = []
    with pytest.raises(telekom_lauf.TarifseitenFehler) as fehler:
        _lesen(seite, pausen)
    assert fehler.value.ausgang == "blockiert"
    assert len(seite.adressen) == 1


def test_anderer_tarif_wird_nie_wiederholt(monkeypatch):
    def seite_lesen(*args):
        raise GeraeteAbrufFehler(
            "Seite nennt Tarif 'MF_17791' statt MF_17737")

    monkeypatch.setattr(telekom_browser, "_telekom_seite", seite_lesen)
    seite = _Seite([_Antwort(200, "fremd"), _Antwort(200, "da")])
    pausen = []
    with pytest.raises(telekom_lauf.TarifseitenFehler) as fehler:
        _lesen(seite, pausen)
    assert fehler.value.ausgang == "keine_zeilen"
    assert len(seite.adressen) == 1


def test_serverfehler_bleibt_fehler_mit_versuchszahl():
    seite = _Seite([_Antwort(503, "Wartungsarbeiten")] * 3)
    pausen = []
    with pytest.raises(telekom_lauf.TarifseitenFehler) as fehler:
        _lesen(seite, pausen)
    assert fehler.value.ausgang == "fehler"
    assert "HTTP 503 nach 3 Versuch(en)" in fehler.value.grund
    assert len(seite.adressen) == 3
