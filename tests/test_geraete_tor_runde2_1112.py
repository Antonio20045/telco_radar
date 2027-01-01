"""Tor-Runde 2 (Beweis-Lauf 11.12.2026, 6 ROT-Befunde).

1. Telekom: `telekom.json` nannte keine `summen_probe_einmal_zeilen`,
   weil der Tages-Lauf den Browser-Leser nutzt und der den Zähler der
   Einmalzahlungs-Summen-Probe nie schrieb (nur telekom_lauf.py tat
   es). Der Browser-Leser schreibt ihn jetzt immer, auch als 0, und
   zählt ihn je Modell im Fortschritt (Standard + Young).
2.-5. o2 Galaxy S25 (gebraucht): Gestern standen 18 Zeilen ohne
   Speicher/Farbe in der Tabelle, heute steht dieselbe Kombination
   mit 128 GB grau-erneuert da (live belegt 11.12.2026, alle 9 Tarife
   angeboten). Regel 7 paart die leere Zeile mit dem gefüllten
   Gegenstück gleichen Tarifs und gleicher Preise als benannte
   Lücke (Varianten-Identität korrigiert) statt ROT - auch wenn zwei
   Tarife gleiche Preise haben und gestern zusätzlich schon die
   gefüllte Doppelzeile dastand.
6. Tarifwelt: Regel 7 bestätigt einen Preissprung jetzt per Neuabruf
   der Detail-Schnittstelle derselben Konfiguration (Pixel 11 Pro XL
   Anzahlung 199 -> 99 €) statt „Keine Sprung-Bestätigung".

Kein Netz: Abrufe sind Fixtures, die Tabelle von gestern kommt aus
dem Test.
"""

from __future__ import annotations

import importlib.util
import json
import pathlib

import pytest
from tor_hilfe import weitergefuehrt

WURZEL = pathlib.Path(__file__).resolve().parents[1]
TEILE = WURZEL / "outputs" / "poc-daten" / "teile"


def _lade(name: str, datei: str):
    spec = importlib.util.spec_from_file_location(name, TEILE / datei)
    modul = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modul)
    return modul


tor = _lade("tor_runde2_test", "tor.py")
telekom_browser = _lade("telekom_browser_runde2_test", "telekom_browser.py")


# ----------------------------------------------------------------------
# 1. Telekom-Zähler im Browser-Leser
# ----------------------------------------------------------------------

def test_telekom_json_nennt_einmal_zaehler_auch_als_null(tmp_path,
                                                         monkeypatch):
    monkeypatch.setattr(telekom_browser, "AUSGABE", tmp_path)
    lauf = telekom_browser.Lauf("test")
    telekom_browser.schreibe([], lauf, 0)
    bericht = json.loads((tmp_path / "telekom.json").read_text("utf-8"))
    assert bericht["summen_probe_einmal_zeilen"] == 0
    assert bericht["summen_probe_zeilen"] == 0


def test_telekom_json_nennt_einmal_zaehler_mit_wert(tmp_path, monkeypatch):
    monkeypatch.setattr(telekom_browser, "AUSGABE", tmp_path)
    lauf = telekom_browser.Lauf("test")
    telekom_browser.schreibe([], lauf, 0, summen_probe_zeilen=10,
                             summen_probe_einmal_zeilen=4)
    bericht = json.loads((tmp_path / "telekom.json").read_text("utf-8"))
    assert bericht["summen_probe_zeilen"] == 10
    assert bericht["summen_probe_einmal_zeilen"] == 4


def test_summen_probe_alle_zaehlt_standard_und_young():
    standard = {"A": {"summen_probe": 3, "summen_probe_einmal": 2},
                "B": {"summen_probe": 1}}  # alter Eintrag ohne Feld
    young = {"A": {"summen_probe": 2, "summen_probe_einmal": 1}}
    assert telekom_browser.summen_probe_alle((standard, young)) == 6
    assert telekom_browser.summen_probe_alle(
        (standard, young), "summen_probe_einmal") == 3


# ----------------------------------------------------------------------
# 6. Tarifwelt-Sprung-Bestätigung
# ----------------------------------------------------------------------

_PIXEL_URL = (
    "https://tarife.mediamarkt.de/smartphones/google/pixel-11-pro-xl/"
    "?speicher=256&tfi=tarif123&ogi=ogi1&ofi=ofi1&hwi=hw1_HW1-1")


def _pixel_zeile(zuzahlung: str = "99.0") -> dict:
    return {
        "anbieter": "Saturn/MediaMarkt · Vodafone-Netz",
        "geraet": "Google Pixel 11 Pro XL",
        "speicher_gb": "256",
        "farbe": "ohne-farbe",
        "tarif_name": "Allnet Flat 100GB",
        "zahlweise": "Raten 24 Monate",
        "laufzeit_monate": "24",
        "tarif_monatlich": "39.99",
        "geraet_zuzahlung": zuzahlung,
        "geraet_monatsrate": "0.0",
        "anschlusspreis": "39.99",
        "quelle_url": _PIXEL_URL,
    }


def _detail_json(zuzahlung: float = 99.0, tarif_id: str = "tarif123",
                 speicher: int = 256) -> str:
    return json.dumps({
        "tariff": {"_id": tarif_id, "name": "Allnet Flat 100GB",
                   "carrierName": "freenet - Vodafone",
                   "monthlyPrice": 39.99, "contractTerm": 24,
                   "dataVolume": 100},
        "costs": {
            "oneTimeCosts": {
                "totalAmount": zuzahlung + 39.99 + 5.95,
                "items": [
                    {"label": "Google Pixel 11 Pro XL 256 GB",
                     "amount": zuzahlung},
                    {"label": "Anschlusspreis Tarif", "amount": 39.99},
                    {"label": "Versandkosten", "amount": 5.95},
                ],
            },
            "monthlyCosts": {"totalAmount": 39.99,
                             "items": [{"label": "Tarif", "amount": 39.99}]},
        },
        "hardware": {
            "id": "hw1", "name": "Google Pixel 11 Pro XL",
            "variants": [{"ebootisId": "HW1-1", "storage": speicher,
                          "stock": 5, "price": 1099.0,
                          "color": {"name": "Obsidian"},
                          "monthlyPrice": 0}],
        },
    })


def _sprung(monkeypatch, status: int, text: str, zeile: dict | None = None):
    def fake_loch(http_cfg, quellen, name, timeout=None):
        def hole(url, user_agent=None, einmalig=False):
            return status, text
        return hole
    monkeypatch.setattr(tor, "loch", fake_loch)
    return tor._sprung_bestaetigt(
        zeile or _pixel_zeile(), "geraet_zuzahlung",
        {"teile_json": {}, "teile_csv": {}}, {}, {}, {}, {})


def test_tarifwelt_sprung_wird_im_neuabruf_bestaetigt(monkeypatch):
    bestaetigt, beleg = _sprung(monkeypatch, 200, _detail_json(99.0))
    assert bestaetigt
    assert "99" in beleg


def test_tarifwelt_sprung_ohne_neuen_wert_bleibt_rot(monkeypatch):
    bestaetigt, beleg = _sprung(monkeypatch, 200, _detail_json(129.0))
    assert not bestaetigt
    assert "129" in beleg


def test_tarifwelt_sprung_anderer_tarif_bestaetigt_nicht(monkeypatch):
    bestaetigt, beleg = _sprung(
        monkeypatch, 200, _detail_json(99.0, tarif_id="anderer"))
    assert not bestaetigt
    assert "anderen Tarif" in beleg


def test_tarifwelt_sprung_anderer_speicher_bestaetigt_nicht(monkeypatch):
    bestaetigt, beleg = _sprung(
        monkeypatch, 200, _detail_json(99.0, speicher=512))
    assert not bestaetigt
    assert "512" in beleg


def test_tarifwelt_sprung_blockiert_bleibt_rot(monkeypatch):
    bestaetigt, beleg = _sprung(monkeypatch, 403, "")
    assert not bestaetigt
    assert "blockiert" in beleg


# ----------------------------------------------------------------------
# 2.-5. o2 Varianten-Identität in Regel 7
# ----------------------------------------------------------------------

_TARIFE = [
    # Zwei Tarife mit gleichen Preisen (Paarung 1 scheitert daran),
    # einer davon mit gefüllter Doppelzeile gestern.
    ("O2 Mobile L Plus mit 150 GB+ (24 Mon.)", "19.99", "0"),
    ("O2 Mobile Unlimited M Plus mit 100 MBit/s (24 Mon.)", "19.99", "0"),
    ("O2 Mobile S mit 15 GB+ (24 Mon.)", "14.99", "39.99"),
    ("O2 Mobile on Demand M Plus mit 50 GB+ (24 Mon.)", "14.99", "39.99"),
]


def _s25_zeile(tarif: str, tarif_preis: str, anschluss: str,
               laufzeit: str, speicher: str = "", farbe: str = "",
               zuzahlung: str = "1.0") -> dict:
    rate = "24.0" if laufzeit == "24" else "16.0"
    monate = int(laufzeit)
    summe = (float(zuzahlung) + monate * float(rate)
             + 24 * float(tarif_preis) + float(anschluss) + 6.99)
    return {
        "anbieter": "o2",
        "geraet": "Samsung Galaxy S25 (gebraucht)",
        "speicher_gb": speicher,
        "farbe": farbe,
        "tarif_name": tarif,
        "zahlweise": f"Raten {laufzeit} Monate",
        "laufzeit_monate": laufzeit,
        "kundengruppe": "",
        "tarif_monatlich": tarif_preis,
        "geraet_zuzahlung": zuzahlung,
        "geraet_monatsrate": rate,
        "anschlusspreis": anschluss,
        "gesamtkosten_eur": f"{summe:.2f}",
        "quelle_url": "https://www.o2online.de/e-shop/samsung/"
                      "samsung-galaxy-s25-128gb-grau-erneuert-details",
        "abgerufen_am": tor.HEUTE,
    }


def _regel7(monkeypatch, gestern: list[dict], heute: list[dict]):
    tor.BEFUNDE.clear()
    monkeypatch.setattr(tor, "_tabelle_gestern", lambda: gestern)
    live = {"o2": {"soll_namen": {tor.norm("Samsung Galaxy S25 (gebraucht)")}}}
    tor.regel7_gestern({"tabelle": heute, "teile_json": {},
                        "teile_csv": {}}, live, {}, {}, ohne_abruf=True)
    return list(tor.BEFUNDE)


def test_leere_variante_wird_mit_gefuellter_gepaart(monkeypatch):
    gestern = [_s25_zeile(t, p, a, lz)
               for t, p, a in _TARIFE for lz in ("24", "36")]
    # Gestern stand zusätzlich die gefüllte Doppelzeile da.
    gestern.append(_s25_zeile(_TARIFE[3][0], _TARIFE[3][1], _TARIFE[3][2],
                              "36", "128", "grau-erneuert"))
    heute = [_s25_zeile(t, p, a, lz, "128", "grau-erneuert")
             for t, p, a in _TARIFE for lz in ("24", "36")]
    befunde = _regel7(monkeypatch, gestern, heute)
    assert not [b for b in befunde if b["art"] == "ROT"], befunde
    luecken = [b for b in befunde if b["art"] == "LUECKE"
               and "Varianten-Identität" in b["text"]]
    assert len(luecken) == 1
    assert luecken[0]["text"].startswith("8 Zeilen")


def test_leere_variante_ohne_gleichen_preis_wird_weitergefuehrt(monkeypatch):
    gestern = [_s25_zeile(_TARIFE[0][0], _TARIFE[0][1], _TARIFE[0][2], "36")]
    heute = [_s25_zeile(_TARIFE[0][0], _TARIFE[0][1], _TARIFE[0][2], "36",
                        "128", "grau-erneuert", zuzahlung="49.0")]
    befunde = _regel7(monkeypatch, gestern, heute)
    weitergefuehrt(befunde)


def test_leere_variante_mit_zwei_kandidaten_wird_weitergefuehrt(monkeypatch):
    gestern = [_s25_zeile(_TARIFE[0][0], _TARIFE[0][1], _TARIFE[0][2], "36")]
    heute = [
        _s25_zeile(_TARIFE[0][0], _TARIFE[0][1], _TARIFE[0][2], "36",
                   "128", "grau-erneuert"),
        _s25_zeile(_TARIFE[0][0], _TARIFE[0][1], _TARIFE[0][2], "36",
                   "256", "grau-erneuert"),
    ]
    befunde = _regel7(monkeypatch, gestern, heute)
    weitergefuehrt(befunde)


def test_gefuellte_zeile_verschwunden_wird_weitergefuehrt(monkeypatch):
    # Keine leere Variante gestern: Die Paarung greift nicht, ein
    # wirklich verschwundenes Angebot wird weitergeführt.
    gestern = [_s25_zeile(_TARIFE[0][0], _TARIFE[0][1], _TARIFE[0][2], "36",
                          "128", "grau-erneuert")]
    heute = [_s25_zeile(_TARIFE[2][0], _TARIFE[2][1], _TARIFE[2][2], "36",
                        "128", "grau-erneuert", zuzahlung="49.0")]
    befunde = _regel7(monkeypatch, gestern, heute)
    weitergefuehrt(befunde)


if __name__ == "__main__":
    raise SystemExit(pytest.main([__file__, "-q"]))
