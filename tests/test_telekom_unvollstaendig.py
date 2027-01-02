"""Eine Telekom-Seite, die ihre Raten verschweigt, ist kein Wegfall.

Am 01.01.2027 nannten 466 von 495 Tarifseiten nur die Vollzahlung; die
Tabelle fiel von 1.841 auf 580 Zeilen. Zu Recht ohne Raten ist eine Seite
nur, wenn Gerätepreis minus Tarifrabatt unter 60 € liegt. Die Seiten hier
sind Auszüge echter Antworten vom 01.01.2027.
"""

from __future__ import annotations

import csv
import json
import sys
import time
import types

import pytest
from preislauf import lade

from telco_radar.preise.abgleich import weiterfuehren


RATEN_IPHONE_17 = {
    # Stufe: (Anzahlung, Rate, Gesamtpreis, installmentId)
    "12": (99, 71.5, "957\u00a0€", "RTK-9590-12-3"),
    "24": (99, 35.5, "951\u00a0€", "RTK-9590-24-2"),
    "36": (99, 23.5, "945\u00a0€", "RTK-9590-36-1"),
}
RATEN_T_PHONE_3 = {"6": (1, 8, "49\u00a0€", "RTK-490-6-1")}


def _html(preis, rabatt, raten, tarif_id="MF_17791",
          tarif_name="MagentaMobil M", monatlich=49.95):
    euro = float(preis.split()[0].replace(".", "")) if preis else 0.0
    posten = {"0": [{"basePrice": preis, "upfrontPrice": 0,
                     "recurringPrice": 0, "installmentId": "oneTime"}]}
    summen = [
        {"id": "MF_O-1768162-99936805-Price", "priceType": "upfrontPrice",
         "actualValue": euro + 39.95, "groups": ["device"]},
        {"id": f"{tarif_id}-MRC-Price", "priceType": "recurringFee",
         "actualValue": monatlich, "discountedValue": monatlich,
         "groups": ["tariff"], "discounts": [],
         "recurringChargeOccurrence": -1},
        {"id": f"{tarif_id}-OTC-Price", "priceType": "activationFee",
         "actualValue": 39.95, "groups": ["tariff"]},
    ]
    for stufe, (anzahlung, rate, gesamt, plan) in raten.items():
        posten[stufe] = [{"basePrice": gesamt, "upfrontPrice": anzahlung,
                          "recurringPrice": rate, "installmentId": plan}]
        summen += [
            {"id": f"{plan}_upfront", "priceType": "upfrontPrice",
             "actualValue": anzahlung + 39.95, "groups": ["device"]},
            {"id": f"{plan}_recurring", "priceType": "recurringFee",
             "discountedValue": round(rate + monatlich, 2),
             "groups": ["device", "tariff"], "discounts": []},
        ]
    staat = {"productDetailed": {
        "installmentConfiguratorItems": posten,
        "selectedAttributes": [{"name": "storage", "label": "256 GB"},
                               {"name": "colour", "label": "Lavendel"}],
        "productDetailsData": {
            "contextBar": {"selectedTariff": {
                "id": tarif_id, "name": tarif_name}},
            # Ohne Tarifrabatt steht hier auf der echten Seite null
            # (T Phone 3, MagentaMobil S).
            "tariff": {"additionalVariantDetails": None if rabatt is None
                       else {"discount": rabatt,
                             "isEligibleForDiscount": True,
                             "name": "tariffBasedDeviceDiscount"}},
            "totalPrices": summen}}}
    return ("<html><script>window.__INITIAL_STATE__ = "
            + json.dumps(staat) + ";</script></html>")


VOLL = ("1.099\u00a0€", 100, RATEN_IPHONE_17)
OHNE_RATEN = ("1.099\u00a0€", 100, {})


@pytest.fixture
def leser(tmp_path, monkeypatch):
    """Der echte Telekom-Leser; er schreibt in einen Wegwerfordner und
    wartet nicht."""
    monkeypatch.setattr(time, "sleep", lambda sekunden: None)
    telekom = lade("telekom")
    monkeypatch.setitem(sys.modules, "telco_radar.preise.telekom", telekom)
    browser = lade("telekom_browser")
    monkeypatch.setattr(browser, "TEILE", tmp_path)
    monkeypatch.setattr(browser, "FORTSCHRITT", tmp_path / "stand.jsonl")
    monkeypatch.setattr(browser, "lade_fortschritt", lambda *_: {})
    return types.SimpleNamespace(
        lauf=telekom, browser=browser, ziel=tmp_path)


@pytest.mark.parametrize("preis, rabatt, raten, erwartet", [
    pytest.param(*OHNE_RATEN, "unvollständig", id="iPhone 17 ohne Raten"),
    pytest.param("149\u00a0€", None, {}, "unvollständig",
                 id="T Phone 3 mit S, kein Tarifrabatt"),
    pytest.param("160\u00a0€", 100, {}, "unvollständig", id="60 € Rest"),
    pytest.param("", None, {}, "unvollständig", id="gar kein Preis"),
    pytest.param("159\u00a0€", 100, {}, ["12", "24", "36"], id="59 € Rest"),
    pytest.param("149\u00a0€", 100, RATEN_T_PHONE_3, ["12", "24", "36"],
                 id="T Phone 3 mit M, nur 6 Monate"),
    pytest.param("309\u00a0€", 300, {}, ["12", "24", "36"],
                 id="moto g37 mit XL"),
    pytest.param("239\u00a0€", 300, {}, ["12", "24", "36"],
                 id="Rabatt höher als Gerätepreis"),
    pytest.param("1.099\u00a0€", 100,
                 {s: RATEN_IPHONE_17[s] for s in ("12", "24")}, ["36"],
                 id="nur eine Stufe fehlt"),
])
def test_ohne_raten_ist_eine_seite_nur_bei_kleinem_rest_vollstaendig(
        leser, preis, rabatt, raten, erwartet):
    lauf = leser.lauf.TelekomLauf("Test")
    try:
        leser.lauf._telekom_seite(
            _html(preis, rabatt, raten), "https://example.invalid/",
            "MF_17791", "M", lauf, "Gerät", "geraet")
        ergebnis = [a["laufzeit_monate"] for a in lauf.ausgaenge
                    if a["ausgang"] == "kein_angebot"]
    except leser.lauf.UnvollstaendigeSeite:
        ergebnis = "unvollständig"
    assert ergebnis == erwartet


# ----------------------------------------------------------------------
# Ganzer Lauf: nur der Browser und die Geräteliste sind nachgebaut
# ----------------------------------------------------------------------

def _antwort(status, **kopf):
    return types.SimpleNamespace(status=status, headers=kopf, body=lambda: b"")


FREMDER_TARIF = "die Seite nennt einen anderen Tarif als den gewählten"


class _Browser:
    """Steht für Playwright, Browser und Seite zugleich."""

    def __init__(self, antworten):
        self.antworten, self.adressen = antworten, []
        self.chromium = self

    def __enter__(self):
        return self

    def __exit__(self, *_):
        return False

    def launch(self, **_):
        return self

    def new_page(self, **_):
        return self

    def route(self, *_):
        pass

    on = wait_for_timeout = route

    def close(self):
        pass

    def content(self):
        return ""

    def goto(self, url, **_):
        self.adressen.append(url)
        tarif_id = url.split("tariffId=")[1].split("&")[0]
        nr = self.adressen.count(url) - 1
        inhalt = self.antworten[min(nr, len(self.antworten) - 1)]
        if isinstance(inhalt, types.SimpleNamespace):
            return inhalt
        if inhalt == FREMDER_TARIF:
            inhalt, tarif_id = VOLL, "MF_1"
        text = _html(*inhalt, tarif_id=tarif_id,
                     tarif_name=f"Tarif {tarif_id}")
        return types.SimpleNamespace(
            status=200, headers={}, body=text.encode)


def _lauf(leser, monkeypatch, modelle, antworten, gesamt=None):
    browser = _Browser(antworten)
    monkeypatch.setitem(sys.modules, "playwright.sync_api",
                        types.SimpleNamespace(sync_playwright=lambda: browser))
    monkeypatch.setattr(
        leser.browser, "kategorieliste_lesen",
        lambda *_: {"gesamt": gesamt or len(modelle), "daten": [
            {"name": m, "brandSlug": "apple",
             "productSlug": m.lower().replace(" ", "-")} for m in modelle]})
    monkeypatch.setattr(sys, "argv", ["telekom_browser.py", "--erneut"])
    assert leser.browser.main() == 0
    with open(leser.ziel / "telekom.csv", newline="", encoding="utf-8") as f:
        zeilen = list(csv.DictReader(f))
    bericht = json.loads(
        (leser.ziel / "telekom.json").read_text(encoding="utf-8"))
    return zeilen, bericht, browser.adressen


@pytest.mark.parametrize("zuerst", [
    pytest.param(OHNE_RATEN, id="Seite ohne Raten"),
    pytest.param(_antwort(503), id="Serverfehler"),
])
def test_ein_zweiter_versuch_liefert_alle_zeilen(leser, monkeypatch, zuerst):
    zeilen, bericht, _ = _lauf(
        leser, monkeypatch, ["Apple iPhone 17"], [zuerst, VOLL])
    je_tarif = {}
    for z in zeilen:
        je_tarif.setdefault(z["tarif_id"], []).append(z["laufzeit_monate"])
    assert len(je_tarif) == 5, je_tarif
    assert all(sorted(v) == ["", "12", "24", "36"]
               for v in je_tarif.values()), je_tarif
    assert bericht["ausgaenge"] == []


@pytest.mark.parametrize("abwehr", [
    _antwort(403), _antwort(503, **{"cf-mitigated": "challenge"})])
def test_wehrt_der_shop_ab_wird_keine_seite_ein_zweites_mal_geladen(
        leser, monkeypatch, abwehr):
    zeilen, bericht, adressen = _lauf(
        leser, monkeypatch, ["Apple iPhone 17"], [abwehr, VOLL])
    assert zeilen == []
    assert len(adressen) == len(set(adressen))
    assert {a["ausgang"] for a in bericht["ausgaenge"]} == {"blockiert"}


def test_der_preis_eines_anderen_tarifs_wird_nicht_uebernommen(
        leser, monkeypatch):
    zeilen, bericht, _ = _lauf(
        leser, monkeypatch, ["Apple iPhone 17"], [FREMDER_TARIF])
    assert zeilen == []
    # Auch kein Wegfall: über den gewählten Tarif sagt die Seite nichts.
    assert {a["ausgang"] for a in bericht["ausgaenge"]} == {"keine_zeilen"}


def test_dauerhaft_unvollstaendig_ist_kein_wegfall_und_zaehlt_nicht(
        leser, monkeypatch):
    zeilen, bericht, adressen = _lauf(
        leser, monkeypatch, ["Apple iPhone 17"], [OHNE_RATEN])
    assert zeilen == []
    assert len(bericht["ausgaenge"]) == 5, bericht["ausgaenge"]
    assert {a["ausgang"] for a in bericht["ausgaenge"]} == {"keine_zeilen"}
    assert max(adressen.count(a) for a in adressen) == 3
    # Nichts aus der unvollständigen Antwort bleibt am Lauf hängen.
    # Eine Lücke „Ratenstufe … fehlt" gälte dem Tor als benannter Grund.
    assert bericht["varianten_je_modell"] == []
    assert bericht["summen_probe_einmal_zeilen"] == 0
    assert not [k for k in bericht["luecken"] if "Ratenstufe" in k]


def test_nach_fuenf_unvollstaendigen_seiten_wird_nur_noch_einmal_geladen(
        leser, monkeypatch):
    _, bericht, adressen = _lauf(
        leser, monkeypatch, ["Apple iPhone 17", "Apple iPhone 17 Pro"],
        [OHNE_RATEN])
    versuche = [adressen.count(a) for a in dict.fromkeys(adressen)]
    assert versuche == [3] * 5 + [1] * 5
    assert {a["ausgang"] for a in bericht["ausgaenge"]} == {"keine_zeilen"}


@pytest.mark.parametrize("shop_nennt, bleibt", [
    pytest.param(2, 20, id="Liste unvollständig"),
    pytest.param(1, 0, id="Gerät nicht mehr im Shop"),
])
def test_fehlt_ein_geraet_in_der_liste_entscheidet_die_zahl_des_shops(
        leser, monkeypatch, shop_nennt, bleibt):
    beide = ["Apple iPhone 17", "Apple iPhone 17 Pro"]
    _lauf(leser, monkeypatch, beide, [VOLL])
    datei = leser.ziel / "telekom.csv"
    heute = leser.browser.HEUTE
    datei.write_text(datei.read_text(encoding="utf-8").replace(
        heute, "2026-12-31"), encoding="utf-8")
    with open(datei, newline="", encoding="utf-8") as f:
        gestern = list(csv.DictReader(f))
    zeilen, bericht, _ = _lauf(
        leser, monkeypatch, beide[:1], [VOLL], gesamt=shop_nennt)
    frisch = [z for z in zeilen if z["abgerufen_am"] == heute]
    alte, _ = weiterfuehren(gestern, frisch, bericht, "2027-01-01")
    assert [z["geraet"] for z in alte] == [beide[1]] * bleibt
