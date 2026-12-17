"""Tor: Vodafone-Preissprung-Bestätigung (Lauf #18, 17.12.2026).

Lauf #18 endete ROT mit 3 Befunden, alle Regel 7: Vodafone Google
Pixel 11, Geräterate sprang über 25 % (18,50 -> 23,50 €,
27,75 -> 35,25 €, 55,50 -> 70,50 €) ohne Einzelbeleg im Tor.
`_sprung_bestaetigt()` hatte Zweige für Telekom, o2, congstar und
Tarifwelt, aber keinen für Vodafone - ein echter Shop-Sprung blieb
darum ROT. Live belegt am 17.12.2026: Die Tarifantwort nennt für
das Pixel 11 (256 GB) heute 23,50 € (36 Raten), 35,25 € (24) und
70,50 € (12), in beiden Kanälen (Consumer und Young).

Jetzt bestätigt der Vodafone-Zweig wie Regel 3: dieselbe
Konfiguration (Gerät, Speicher/Farbe, Tarif, Kundengruppe,
Ratenzahl) über Detail- und Tarifantwort frisch abrufen, mit
denselben Lesern wie der Lauf, Geräte-ID aus frischer Liste oder
Leserliste. Bestätigt nur der exakt neue Wert; anderer Wert,
falsches Modell, fehlende Konfiguration oder Blockade (403)
bleiben ROT.

Kein Netz: Abrufe sind Fixtures in der Form der echten Antworten
(Kompositionsform wie tests/fixtures/geraete/
vodafone_virtualitem.json).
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


tor = _lade("tor_vodafone_sprung_test", "tor.py")


def _zeile(rate: str = "23.5", laufzeit: str = "36",
           tarif: str = "Mobil XS", gruppe: str = "Standard",
           speicher: str = "256", farbe: str = "frost") -> dict:
    return {
        "anbieter": "Vodafone",
        "geraet": "Google Pixel 11",
        "speicher_gb": speicher,
        "farbe": farbe,
        "tarif_name": tarif,
        "kundengruppe": gruppe,
        "zahlweise": f"Raten {laufzeit} Monate",
        "laufzeit_monate": laufzeit,
        "tarif_monatlich": "21.45",
        "geraet_zuzahlung": "1.0",
        "geraet_monatsrate": rate,
        "anschlusspreis": "0.0",
        "quelle_url": "https://www.vodafone.de/privat/handys/"
                      "google-pixel-11.html",
    }


def _komposition(rate: float, laufzeit: int = 36,
                 tarif_monat: float = 31.95) -> dict:
    return {
        "financingType": "rate",
        "financingDuration": laufzeit,
        "offerCoreHash": "HASH1",
        "totalMonthlyRatePrice": {
            "withoutDiscounts": [{
                "recurrenceUnit": "month", "recurrenceStart": 1,
                "recurrenceEnd": 24, "gross": tarif_monat + rate,
            }],
        },
        "priceByComponent": {
            "tariff": {"priceByType": {"rate": {
                "onetime": {"withoutDiscounts": {"gross": 0.0}},
                "month": {"withoutDiscounts": {
                    "recurrenceUnit": "month", "recurrenceStart": 1,
                    "recurrenceEnd": 24, "gross": tarif_monat}},
            }}},
            "hardware": {"priceByType": {
                "rate": {
                    "onetime": {"withoutDiscounts": {"gross": 1.0}},
                    "month": {"withoutDiscounts": {
                        "recurrenceUnit": "month", "recurrenceStart": 1,
                        "recurrenceEnd": laufzeit, "gross": rate}},
                },
                "total": {"onetime": {"withoutDiscounts": {
                    "gross": 1.0 + laufzeit * rate}}},
            }},
        },
    }


def _detail(modell: str = "Google Pixel 11") -> str:
    return json.dumps({"data": {
        "modelName": modell,
        "hubpage": {"href": "/privat/handys/google-pixel-11.html"},
        "atomics": [{
            "hardwareId": "58060",
            "capacity": {"displayLabel": "256 GB"},
            "color": {"displayLabel": "Frost"},
        }],
    }})


def _tarife(rate: float = 23.5, laufzeit: int = 36,
            tarif: str = "Mobil XS") -> str:
    return json.dumps({"data": [{
        "hardware": {"hardwareId": "58060"},
        "tariffs": [{
            "tariffName": tarif,
            "virtualItemId": "123",
            "atomics": [{"prices": {"composition": [
                _komposition(rate, laufzeit)]}}],
        }],
    }]})


def _sprung(monkeypatch, zeile: dict | None = None,
            detail: tuple[int, str] | None = None,
            tarife: tuple[int, str] | None = None,
            live: dict | None = None, cache: dict | None = None):
    aufrufe = []

    def fake_loch(http_cfg, quellen, name, timeout=None):
        def hole(url, kopfzeilen=None):
            aufrufe.append(url)
            if "/virtualItem/" in url:
                return detail or (200, _detail())
            return tarife or (200, _tarife())
        return hole

    monkeypatch.setattr(tor, "loch", fake_loch)
    if live is None:
        live = {"vodafone": {"soll_ids": {"google pixel 11": "287"},
                             "snapshot_ids": {}}}
    bestaetigt, beleg = tor._sprung_bestaetigt(
        zeile or _zeile(), "geraet_monatsrate",
        {"teile_json": {}, "teile_csv": {}}, {}, {}, live,
        cache if cache is not None else {})
    return bestaetigt, beleg, aufrufe


def test_vodafone_sprung_wird_im_neuabruf_bestaetigt(monkeypatch):
    bestaetigt, beleg, _ = _sprung(monkeypatch)
    assert bestaetigt
    assert "23.5" in beleg


def test_vodafone_sprung_young_liest_young_kanal(monkeypatch):
    bestaetigt, beleg, aufrufe = _sprung(
        monkeypatch,
        zeile=_zeile(tarif="GigaMobil Young XS", gruppe="Young"),
        tarife=(200, _tarife(tarif="GigaMobil Young XS")))
    assert bestaetigt
    assert aufrufe and all("Online.Young" in u for u in aufrufe)


def test_vodafone_sprung_id_aus_leserliste(monkeypatch):
    # Gerät fehlt in der frischen Liste (Listen-Widerspruch): Die ID
    # kommt aus dem Snapshot des Lesers, nie hochgezählt.
    live = {"vodafone": {"soll_ids": {},
                         "snapshot_ids": {"google pixel 11": "287"}}}
    bestaetigt, beleg, aufrufe = _sprung(monkeypatch, live=live)
    assert bestaetigt
    assert any("/virtualItem/287?" in u for u in aufrufe)


def test_vodafone_sprung_anderer_wert_bleibt_rot(monkeypatch):
    bestaetigt, beleg, _ = _sprung(
        monkeypatch, tarife=(200, _tarife(rate=18.5)))
    assert not bestaetigt
    assert "18.5" in beleg


def test_vodafone_sprung_anderer_tarif_bestaetigt_nicht(monkeypatch):
    bestaetigt, beleg, _ = _sprung(
        monkeypatch, tarife=(200, _tarife(tarif="Mobil S")))
    assert not bestaetigt
    assert "nennt diese Konfiguration nicht" in beleg


def test_vodafone_sprung_andere_laufzeit_bestaetigt_nicht(monkeypatch):
    bestaetigt, beleg, _ = _sprung(
        monkeypatch, tarife=(200, _tarife(rate=35.25, laufzeit=24)))
    assert not bestaetigt
    assert "nennt diese Konfiguration nicht" in beleg


def test_vodafone_sprung_falsches_modell_bleibt_rot(monkeypatch):
    bestaetigt, beleg, _ = _sprung(
        monkeypatch, detail=(200, _detail(modell="Google Pixel 11 Pro")))
    assert not bestaetigt
    assert "Pixel 11 Pro" in beleg


def test_vodafone_sprung_blockiert_bleibt_rot(monkeypatch):
    bestaetigt, beleg, _ = _sprung(monkeypatch, detail=(403, ""))
    assert not bestaetigt
    assert "blockiert" in beleg


def test_vodafone_sprung_ohne_listeneintrag_bleibt_rot(monkeypatch):
    live = {"vodafone": {"soll_ids": {}, "snapshot_ids": {}}}
    bestaetigt, beleg, aufrufe = _sprung(monkeypatch, live=live)
    assert not bestaetigt
    assert "nicht in der Geräteliste" in beleg
    assert aufrufe == []


def test_vodafone_sprung_cache_ruft_je_geraet_einmal_ab(monkeypatch):
    cache: dict = {}
    bestaetigt1, _, aufrufe1 = _sprung(monkeypatch, cache=cache)
    bestaetigt2, _, aufrufe2 = _sprung(monkeypatch, cache=cache)
    assert bestaetigt1 and bestaetigt2
    assert len(aufrufe1) == 2
    assert aufrufe2 == []
