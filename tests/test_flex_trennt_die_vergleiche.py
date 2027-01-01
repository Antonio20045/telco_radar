"""1&1 „36 + 12 Monate Flex“ ist eine eigene Kombination: wo der Bestand Bündel nach
Anbieter, Gerät und Ratenlaufzeit gruppiert, bleibt Flex neben Fix.

Jede Prüfung rechnet gegen den Stand ohne die Trennung rot: Flex (niedrigere Rate)
verletzte sonst „größerer Speicher kostet nicht weniger“ gegen den Fix-Preis des
kleineren Speichers, widerspräche der Einmalzahlung seines Fix-Geschwisters und wäre im
Soll/Ist (das Flex außerhalb führt) eine Zeile ohne Soll.
"""

from __future__ import annotations

import telco_radar.analyze.geraete_widerspruch as widerspruch
from telco_radar.analyze.geraete_pruefstatus import Kontext
from telco_radar.analyze.geraete_regel5 import speicherstufen
from telco_radar.tco_model import Buendel

SKU_KLEIN = "samsung-galaxy-s26-256gb-schwarz"
SKU_GROSS = "samsung-galaxy-s26-512gb-schwarz"
FLEX = {"nachraten_monate": 12, "nachrate": 18.0}


def _b(sku: str, rate: float, **flex) -> Buendel:
    return Buendel(
        sku_id=sku,
        anbieter="1&1",
        tarif_name="1&1 All-Net-Flat S",
        tarif_id="11:s",
        buendel_monatlich=round(rate + 10.99, 2),
        geraet_zuzahlung=0.0,
        laufzeit_monate=36,
        tarif_bindung_monate=24,
        anschlusspreis=39.9,
        zustand="neu",
        abgerufen_am="2026-11-23",
        **flex,
    )


def _regel5(buendel: list[Buendel]) -> dict:
    von = {
        SKU_KLEIN: ("samsung-galaxy-s26", 256),
        SKU_GROSS: ("samsung-galaxy-s26", 512),
    }
    k = Kontext(
        heute="2026-11-23",
        frisch=lambda *_: True,
        geraet_von=lambda sku: von[sku],
    )
    return speicherstufen([(b.id, b) for b in buendel], k, frozenset())


def test_regel_5_vergleicht_flex_nicht_mit_dem_fix_preis_des_kleineren_speichers():
    """Fix 256 GB: 36 × 34,99 + 39,90 = 1.299,54 €; Flex 512 GB mit 8,– € Rate: 36 ×
    18,99 + 12 × 8 + 39,90 = 819,54 €. Zwei Reihen, kein Widerspruch zwischen Flex und
    Fix (zwei Fix-Bündel mit diesem Preisbild sind einer: nächster Test)."""
    klein_fix = _b(SKU_KLEIN, 24.0)
    gross_flex = _b(SKU_GROSS, 8.0, nachraten_monate=12, nachrate=8.0)

    assert _regel5([klein_fix, gross_flex]) == {}


def test_regel_5_gegenprobe_zwei_fix_buendel_mit_umgekehrtem_preis_sind_verletzt():
    assert _regel5([_b(SKU_KLEIN, 24.0), _b(SKU_GROSS, 22.0)])


def test_einmalzahlungs_vergleich_gruppiert_flex_getrennt_von_fix():
    fix, flex = _b(SKU_KLEIN, 24.0), _b(SKU_KLEIN, 18.0, **FLEX)
    assert widerspruch._variante(fix) != widerspruch._variante(flex)
