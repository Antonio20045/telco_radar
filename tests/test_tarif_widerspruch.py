"""Blatt und Anbieter nennen für einen Monat verschiedene Preise, und kürzere Bindung.

Antonio, 22.11.2026: nach der Mindestlaufzeit gilt der Preis, den der Anbieter nennt;
nennen Tarifblatt und Anbieter verschiedene, ist das ein benannter Widerspruch (Lücke
mit Grund), nie still der eine von beiden. Rot gegen den Stand vorher: dort gewann die
Tabelle des Blatts still und verwarf die Phase des Anbieters.
"""

from __future__ import annotations

import pytest

from telco_radar import versandkosten
from telco_radar.report import geraete_tco_karten as karten
from telco_radar.tarif_model import Buendelphase
from telco_radar.tco_kosten import kosten_ueber
from telco_radar.tco_model import Buendel

HEUTE = "2026-11-22"
BELEG = "Beleg der Anbieterseite (Testfall)"


@pytest.fixture(autouse=True)
def _echter_versand(monkeypatch):
    monkeypatch.setattr(versandkosten, "_TABELLE", None)


def _blatt(ab_25: float) -> dict:
    return {
        "laufzeit_monate": 24,
        "preisphasen": [
            {"von_monat": 1, "bis_monat": 24, "betrag": 15.0},
            {"von_monat": 25, "bis_monat": None, "betrag": ab_25},
        ],
    }


def _congstar(raten: int = 36, bindung: int | None = None, phasen=()) -> Buendel:
    return Buendel(
        sku_id="apple-iphone-17-256gb-weiss",
        anbieter="congstar",
        tarif_name="Allnet Flat XS",
        tarif_monatlich=15.0,
        tarif_bindung_monate=bindung,
        tarif_phasen=list(phasen),
        geraet_zuzahlung=19.0,
        geraet_monatsrate=28.5,
        laufzeit_monate=raten,
        anschlusspreis=0.0,
        quelle_url="https://example.invalid/beleg",
        abgerufen_am=HEUTE,
        zustand="neu",
    )


def _karte(b: Buendel) -> dict:
    return karten._karte(b, None, None, None, {}, zustand="neu", heute=HEUTE)


def test_widerspruch_zwischen_blatt_und_phase_des_anbieters_ist_eine_benannte_luecke():
    """Blatt „ab Monat 25: 20 €“, Anbieter „Monat 1 bis 36: 15 €“: Monat 25–36 sind
    widersprüchlich. Keine Zahl, der Grund nennt den Widerspruch und nicht „nicht
    belegt“; die Monate 1–24 (beide 15 €) bleiben unstrittig."""
    b = _congstar(phasen=[Buendelphase(1, 36, 15.0, beleg=BELEG)])
    karten.tarif_anreichern(b, _blatt(20.0))
    k = kosten_ueber(b)
    assert k.gesamt is None
    assert k.preiswiderspruch == list(range(25, 37))
    assert k.folgepreis_ab is None
    karte = _karte(b)
    assert "verschiedene Preise" in karte["leer_grund"]
    assert karte["luecke_kurz"] == "Tarifpreis Monat 25–36 widersprüchlich"
    assert karte["rechnung_luecken"] == ["Tarifpreis Monat 25–36 widersprüchlich"]


def test_gegenprobe_gleicher_preis_bei_blatt_und_anbieter_ist_kein_widerspruch():
    """Nennen beide 15 € ab Monat 25, rechnet die Zahl:
    19 + 540 + 1.026 + 4,99 (Versand) = 1.589,99 €."""
    b = _congstar(phasen=[Buendelphase(1, 36, 15.0, beleg=BELEG)])
    karten.tarif_anreichern(b, _blatt(15.0))
    k = kosten_ueber(b)
    assert (k.gesamt, k.preiswiderspruch) == (
        round(19 + 36 * 15 + 36 * 28.5 + 4.99, 2),
        [],
    )


def test_gegenprobe_ohne_phase_des_anbieters_gilt_die_tabelle_des_blatts():
    """Ohne eigene Phase widerspricht nichts: 24 × 15 + 12 × 20 (Tabelle)."""
    b = _congstar()
    karten.tarif_anreichern(b, _blatt(20.0))
    k = kosten_ueber(b)
    assert k.preiswiderspruch == []
    assert k.posten["Tarif über 36 Monate"] == 24 * 15.0 + 12 * 20.0


def test_widerspruch_nur_hinter_dem_zeitraum_der_zahl_stoert_nicht():
    """Bei 24 Raten (H = 24) liegt der Widerspruch ab Monat 25 außerhalb der Zahl."""
    b = _congstar(raten=24, phasen=[Buendelphase(1, 36, 15.0, beleg=BELEG)])
    karten.tarif_anreichern(b, _blatt(20.0))
    k = kosten_ueber(b)
    assert (k.preiswiderspruch, k.luecken) == ([], [])
    assert k.gesamt == round(19 + 24 * 15 + 24 * 28.5 + 4.99, 2)


@pytest.mark.parametrize(("bindung", "raten"), [(12, 24), (6, 12)])
def test_kuerzere_bindung_zaehlt_den_tarif_ueber_h_monate_nur_mit_beleg(bindung, raten):
    """Verhaltensänderung 22.11.2026: bei Bindung 12 und 24 Raten (H = 24) zählt der
    Tarif 24 Monate, bei Bindung 6 und 12 Raten (H = 12) zwölf. Der flache Preis
    gilt bis zur letzten Rate (Antonio, 08.12.2026): 19 + 24 × 15 + 24 × 28,50 +
    4,99 = 1.067,99 € bei 24 Raten. Nur eine Phase, die mit der Bindung endet,
    lässt den Rest die Lücke sein."""
    h = max(raten, bindung)
    flach = kosten_ueber(_congstar(raten=raten, bindung=bindung))
    assert flach.gesamt == round(19 + h * 15 + raten * 28.5 + 4.99, 2)
    assert flach.luecken == []
    mit_ende = kosten_ueber(
        _congstar(
            raten=raten,
            bindung=bindung,
            phasen=[Buendelphase(1, bindung, 15.0, beleg=BELEG)],
        )
    )
    assert mit_ende.gesamt is None
    assert mit_ende.folgepreis_ab == bindung + 1
    mit = kosten_ueber(
        _congstar(
            raten=raten,
            bindung=bindung,
            phasen=[Buendelphase(1, h, 15.0, beleg=BELEG)],
        )
    )
    assert mit.gesamt == round(19 + h * 15 + raten * 28.5 + 4.99, 2)
