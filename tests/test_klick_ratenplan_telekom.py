"""Telekom: Tarifpreis bis zur letzten Rate, wenn der Tarif keine Rabattphase hat.

Die Klick-Karte Telekom liest ``discounts`` des ``monthlyTariffFee`` als Nachweis
``ratenplan`` (JSON), aus ``/v2/details`` und aus ``/v2/tariffs``. Leer heißt: keine
Rabattphase, der Tarifpreis läuft ohne Ende (``recurringChargeOccurrence`` −1) und gilt
über alle Raten (Antonio, 22.11.2026: nach der Mindestlaufzeit gilt der Preis, den der
Anbieter nennt; ohne Beleg eine Lücke). Fixtures: ``telekom_details_iphone17pro_512gb_
20261007.json`` und ``telekom_tarife_iphone17pro_20261007.json`` (Klick-Erkundung vom
07.10.2026, MagentaMobil M); Herkunft in ``_herkunft.json``.
"""

from __future__ import annotations

import copy
import json
from pathlib import Path

import pytest

from telco_radar.collect.geraete.klickantwort import lies_antwort
from telco_radar.collect.geraete.klickkarte import lade_klickkarte
from telco_radar.collect.geraete.klickratenplan import NACHWEIS, ratenplan_phasen
from telco_radar.tarif_model import Preisphase, buendelphasen_aus
from telco_radar.tco_kosten import kosten_ueber
from telco_radar.tco_model import Buendel

WURZEL = Path(__file__).resolve().parents[1]
FIX = WURZEL / "tests" / "fixtures" / "geraete"
RABATT = [{"name": "Aktion", "value": 5.0, "duration": 12}]


def _json(name: str):
    return json.loads((FIX / name).read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def quellen():
    return lade_klickkarte(
        WURZEL / "config" / "klickkarten" / "telekom.yaml"
    ).lesequellen


@pytest.fixture(scope="module")
def details():
    return _json("telekom_details_iphone17pro_512gb_20261007.json")


@pytest.fixture(scope="module")
def tarife():
    return _json("telekom_tarife_iphone17pro_20261007.json")


def test_karte_liest_die_leeren_rabatte_beider_antworten(quellen, details, tarife):
    """/v2/details (Quelle 0) und /v2/tariffs (Quelle 1) tragen denselben Nachweis."""
    aus_details = lies_antwort(details, quellen[0], None, {"plan": "RTK-36-1"})
    aus_tarifen = lies_antwort(tarife, quellen[1], None, {})
    assert aus_details.nachweise == {NACHWEIS: "[]"}
    assert aus_tarifen.nachweise == {NACHWEIS: "[]"}
    (phase,) = aus_tarifen.werte.tarifphasen
    assert (phase.von_monat, phase.bis_monat, phase.betrag) == (1, None, 49.95)


def test_gegenprobe_mit_rabatt_ist_der_nachweis_nicht_leer(quellen, details):
    """Derselbe Auszug, im Test mit einem Rabatt auf dem Tarifpreis: kein leerer
    Nachweis, also keine Phase."""
    mit_rabatt = copy.deepcopy(details)
    for preis in mit_rabatt["tariff"]["prices"]:
        if preis["name"] == "monthlyTariffFee":
            preis["discounts"] = RABATT
    lesung = lies_antwort(mit_rabatt, quellen[0], None, {"plan": "RTK-36-1"})
    assert json.loads(lesung.nachweise[NACHWEIS]) == RABATT
    assert ratenplan_phasen("Telekom", {"nachweise": lesung.nachweise}, 36, 49.95) == []


def test_ohne_rabattphase_gilt_der_preis_bis_zur_letzten_rate():
    (phase,) = ratenplan_phasen("Telekom", {"nachweise": {NACHWEIS: "[]"}}, 36, 59.95)
    assert (phase["von_monat"], phase["bis_monat"], phase["betrag"]) == (1, 36, 59.95)
    assert "monthlyTariffFee 59,95 €" in phase["beleg"]
    assert "recurringChargeOccurrence -1" in phase["beleg"]
    (kurz,) = ratenplan_phasen("Telekom", {"nachweise": {NACHWEIS: "[]"}}, 12, 59.95)
    assert (kurz["von_monat"], kurz["bis_monat"]) == (1, 24), (
        "12 Raten: 24 Vergleichsmonate"
    )
    assert (
        ratenplan_phasen("Telekom", {"nachweise": {NACHWEIS: "[]"}}, None, 59.95) == []
    )
    assert (
        ratenplan_phasen("Vodafone", {"nachweise": {NACHWEIS: "[]"}}, 36, 59.95) == []
    )


def test_die_phase_traegt_die_36er_zahl_und_ohne_sie_gibt_es_eine_luecke():
    """Telekom MagentaMobil L, 36 Raten à 5,50 €: mit der belegten Phase 1 + 36 × 59,95
    + 198 + 39,95 = 2.397,15 €; ohne Phase dieselbe Zahl (flacher Preis bis zur
    letzten Rate, Antonio, 08.12.2026). Nur eine Phase, die mit Monat 24 endet,
    lässt die Zahl eine benannte Lücke sein."""
    phase = ratenplan_phasen("Telekom", {"nachweise": {NACHWEIS: "[]"}}, 36, 59.95)
    felder = dict(
        sku_id="xiaomi-redmi-note-17-pro-256gb-ohne-farbe",
        anbieter="Telekom",
        tarif_name="MagentaMobil L",
        tarif_monatlich=59.95,
        tarif_bindung_monate=24,
        geraet_zuzahlung=1.0,
        geraet_monatsrate=5.5,
        laufzeit_monate=36,
        anschlusspreis=39.95,
    )
    mit = kosten_ueber(Buendel(tarif_phasen=buendelphasen_aus(phase), **felder))
    ohne = kosten_ueber(Buendel(**felder))
    assert (mit.gesamt, mit.luecken) == (round(1 + 36 * 59.95 + 198 + 39.95, 2), [])
    assert mit.gesamt == 2397.15
    assert (ohne.gesamt, ohne.luecken) == (2397.15, [])
    mit_ende = kosten_ueber(
        Buendel(tarif_phasen=[Preisphase(1, 24, 59.95)], **felder)
    )
    assert (mit_ende.gesamt, mit_ende.folgepreis_ab) == (None, 25)


@pytest.mark.parametrize("quelle", [0, 1])
def test_gegenprobe_ein_preis_mit_ende_ist_kein_nachweis(
    quellen, details, tarife, quelle
):
    """Läuft der monthlyTariffFee nicht ohne Ende (`recurringChargeOccurrence` ≠ −1),
    trägt die Karte keinen Nachweis, auch wenn `discounts` leer ist."""
    antwort = copy.deepcopy(details if quelle == 0 else tarife)
    gewaehlt = (
        [antwort["tariff"]]
        if quelle == 0
        else [t for t in antwort["tariffs"] if t.get("isSelected")]
    )
    for tarif in gewaehlt:
        for preis in tarif["prices"]:
            if preis["name"] == "monthlyTariffFee":
                preis["recurringChargeOccurrence"] = 12
    lesung = lies_antwort(antwort, quellen[quelle], None, {"plan": "RTK-36-1"})
    assert lesung.nachweise == {}
