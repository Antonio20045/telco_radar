"""1&1 „36 + 12 Monate Flex“ in der Rechnung (Antonio, 23.11.2026).

Beispiel Galaxy S26 256 GB, 1&1 All-Net-Flat S, im Konfigurator gelesen am 23.11.2026:
„36 Monate Fix 24,– €/Mon.“ neben „36 + 12 Monate Flex 18,– €/Mon.“ (12 weitere Raten).
Der Gerätepreis ist derselbe: 36 × 24,– = 48 × 18,– = 864,– € (Klick-Lauf 23.11.2026:
``data/state/klick/1und1-2.json``, Nachweis ``geraetegesamtpreis`` 864.0). Tarifpreis
10,99 € ist die Fix-Messung desselben Tags (Bündel 34,99 € − Rate 24,– €); für Flex hat
der Lauf ihn noch nicht gelesen (die iPhone-17-Fixtures vom 20.11. zeigen bei Flex 2,– €
mehr), darum rechnen die Tests einmal mit demselben und einmal mit höherem Tarifpreis.
Alle Beträge unten sind von Hand nachgerechnet.
"""

from __future__ import annotations

import pytest

from telco_radar.tco_kosten import SCHRITT_DANACH, monatsschritte
from telco_radar.tco_model import (
    POSTEN_NACHRATEN,
    Buendel,
    buendel_id,
    kosten_ueber,
    laufzeit_segment,
)

SKU = "samsung-galaxy-s26-256gb"
ANSCHLUSS = 39.9
TARIF = 10.99
FIX_RATE, FLEX_RATE = 24.0, 18.0


def _buendel(rate: float, tarif: float = TARIF, **flex) -> Buendel:
    return Buendel(
        sku_id=SKU,
        anbieter="1&1",
        tarif_name="1&1 All-Net-Flat S",
        buendel_monatlich=round(rate + tarif, 2),
        geraet_zuzahlung=0.0,
        laufzeit_monate=36,
        tarif_bindung_monate=24,
        anschlusspreis=ANSCHLUSS,
        **flex,
    )


def _flex(tarif: float = TARIF) -> Buendel:
    return _buendel(FLEX_RATE, tarif, nachraten_monate=12, nachrate=FLEX_RATE)


def test_flex_hat_einen_eigenen_buendelschluessel():
    fix, flex = _buendel(FIX_RATE), _flex()
    assert fix.id.endswith("--36m")
    assert flex.id.endswith("--36m-flex12")
    assert fix.id != flex.id
    assert buendel_id(SKU, "1&1", "1&1 All-Net-Flat S", 36, 12) == flex.id
    assert laufzeit_segment(36) == "36m"
    assert laufzeit_segment(36, 12) == "36m-flex12"
    assert laufzeit_segment(24, 12) == "24m-flex12"
    assert laufzeit_segment(None, 12) == "ohne-laufzeit"
    assert flex.ratenmodell == "36 + 12 Monate Flex"
    assert fix.ratenmodell == ""


def test_beispielrechnung_s26_posten_von_hand():
    """Von Hand: Bündel 18,00 + 10,99 = 28,99 €; 36 × 28,99 = 1.043,64 €. Dazu Anschluss
    39,90 € und 12 weitere Raten zu 18,00 € = 216,00 €. Gerät vollständig bezahlt und
    Tarif 36 Monate: 1.043,64 + 39,90 + 216,00 = 1.299,54 €; davon in 36 Monaten bezahlt
    1.083,54 €, danach noch geschuldet 216,00 €."""
    k = kosten_ueber(_flex())

    assert k.luecken == []
    assert (k.monate, k.ratenlaufzeit, k.tarifmonate) == (36, 36, 36)
    assert k.posten == {
        "Bündelpreis (Tarif und Gerät zusammen) über 36 Monate": 1043.64,
        "Gerätezuzahlung": 0.0,
        f"{POSTEN_NACHRATEN} über 12 Monate": 216.0,
        "Anschlusspreis": 39.9,
    }
    assert k.gesamt == 1299.54
    assert (k.im_zeitraum, k.danach_geschuldet) == (1083.54, 216.0)
    assert (k.nachraten, k.nachrate) == (12, 18.0)
    assert k.monatlich == round(1299.54 / 36, 2)


def test_jede_rate_zaehlt_genau_einmal_flex_gleich_fix_bei_gleichem_tarif():
    """36 × (24 + 10,99) + 39,90 = 1.299,54 € für Fix; Flex zahlt dasselbe Gerät (864 €)
    in 48 Raten: dieselbe Summe, nichts doppelt, nichts fehlt."""
    fix, flex = kosten_ueber(_buendel(FIX_RATE)), kosten_ueber(_flex())

    assert fix.gesamt == round(36 * 34.99 + ANSCHLUSS, 2) == 1299.54
    assert flex.gesamt == fix.gesamt
    assert 36 * FIX_RATE == 48 * FLEX_RATE == 864.0
    assert fix.danach_geschuldet is None and fix.im_zeitraum is None
    assert (fix.nachraten, fix.nachrate) == (None, None)


def test_hoeherer_tarifpreis_bei_flex_kostet_36_mal_die_differenz_mehr():
    """Tarif 11,99 € statt 10,99 € (Cyber-Deal „29,99 €“ = 18,– + 11,99): 36 × 1,00 €
    mehr als Fix, Flex ist dann nicht billiger, nur anders verteilt. Von Hand:
    36 × 29,99 + 216,00 + 39,90 = 1.079,64 + 216,00 + 39,90 = 1.335,54 €."""
    fix, flex = kosten_ueber(_buendel(FIX_RATE)), kosten_ueber(_flex(11.99))

    assert round(flex.gesamt - fix.gesamt, 2) == 36.0
    assert flex.gesamt == 1335.54


def test_gegenprobe_ohne_die_nachraten_wirkt_flex_216_euro_billiger():
    """Gegenprobe: dasselbe Bündel ohne die zwölf weiteren Raten - so rechnete der
    Bestand, bevor Flex als Kombination bekannt war - läge um genau die Nachraten
    unter dem Fix-Bündel und gewänne jeden Vergleich zu Unrecht."""
    ohne = kosten_ueber(_buendel(FLEX_RATE))
    fix = kosten_ueber(_buendel(FIX_RATE))

    assert round(fix.gesamt - ohne.gesamt, 2) == 216.0 == 12 * FLEX_RATE
    assert ohne.gesamt == kosten_ueber(_flex()).im_zeitraum


def test_rechenschritte_ergeben_die_summe_und_danach_steht_getrennt():
    k = kosten_ueber(_flex())
    arten = [s.art for s in k.rechnung]

    assert arten == ["vertrag", SCHRITT_DANACH, "anschluss"]
    assert round(sum(s.summe for s in k.rechnung), 2) == k.gesamt
    danach = next(s for s in k.rechnung if s.art == SCHRITT_DANACH)
    assert (danach.anzahl, danach.betrag, danach.summe) == (12, 18.0, 216.0)
    assert monatsschritte(k.rechnung) == k.rechnung


def test_flex_24_plus_12_aus_den_fixtures_vom_20_11_2026():
    """Fixture „24 + 12“ (iPhone 17 256 GB, All-Net-Flat S): Rate 30,– €, Tarif 12,99 €,
    Gesamtpreis Hardware 1.080,– € = 36 × 30,– €. Zeitraum 24 Monate (Bindung 24): 24 ×
    42,99 = 1.031,76 € im Zeitraum, 12 × 30,– = 360,– € danach, Anschluss 39,90 €."""
    b = Buendel(
        sku_id="apple-iphone-17-256gb-lavendel",
        anbieter="1&1",
        tarif_name="1&1 All-Net-Flat S",
        buendel_monatlich=42.99,
        geraet_zuzahlung=0.0,
        laufzeit_monate=24,
        nachraten_monate=12,
        nachrate=30.0,
        tarif_bindung_monate=24,
        anschlusspreis=ANSCHLUSS,
    )

    k = kosten_ueber(b)

    assert (k.monate, k.nachraten) == (24, 12)
    assert k.im_zeitraum == 1071.66
    assert k.danach_geschuldet == 360.0
    assert k.gesamt == 1431.66


def test_fehlt_ein_posten_gibt_es_keine_zahl_auch_nicht_fuer_die_nachraten():
    ohne_anschluss = Buendel(
        sku_id=SKU,
        anbieter="1&1",
        tarif_name="1&1 All-Net-Flat S",
        buendel_monatlich=28.99,
        geraet_zuzahlung=0.0,
        laufzeit_monate=36,
        nachraten_monate=12,
        nachrate=18.0,
    )

    k = kosten_ueber(ohne_anschluss)

    assert k.gesamt is None and k.im_zeitraum is None
    assert k.luecken == ["Anschlusspreis"]
    assert k.danach_geschuldet == 216.0


@pytest.mark.parametrize(
    "felder",
    [
        pytest.param({"nachraten_monate": 12}, id="anzahl-ohne-rate"),
        pytest.param({"nachrate": 18.0}, id="rate-ohne-anzahl"),
        pytest.param({"nachraten_monate": 0, "nachrate": 18.0}, id="null-raten"),
        pytest.param({"nachraten_monate": 1.5, "nachrate": 18.0}, id="halbe-rate"),
        pytest.param({"nachraten_monate": True, "nachrate": 18.0}, id="wahrheitswert"),
        pytest.param({"nachraten_monate": 12, "nachrate": -1.0}, id="negative-rate"),
    ],
)
def test_gegenprobe_nachraten_nur_vollstaendig_und_sinnvoll(felder):
    with pytest.raises(ValueError):
        _buendel(FIX_RATE, **felder)


def test_gegenprobe_nachraten_brauchen_geraet_und_laufzeit():
    with pytest.raises(ValueError, match="Gerät"):
        Buendel(
            sku_id="",
            anbieter="1&1",
            tarif_name="1&1 All-Net-Flat S",
            tarif_monatlich=10.99,
            nachraten_monate=12,
            nachrate=18.0,
        )
    with pytest.raises(ValueError, match="Ratenlaufzeit"):
        Buendel(
            sku_id=SKU,
            anbieter="1&1",
            tarif_name="1&1 All-Net-Flat S",
            buendel_monatlich=28.99,
            nachraten_monate=12,
            nachrate=18.0,
        )


def test_getrennte_preisform_mit_nachraten_zaehlt_sie_ebenfalls_einmal():
    """Die Regel hängt nicht an 1&1: Tarif 20,– € (Bindung 36), 36 Raten zu 18,– €, dazu
    12 Nachraten. Von Hand: 36 × 20 + 36 × 18 + 12 × 18 + 39,90 = 720 + 648 + 216 +
    39,90 = 1.623,90 €."""
    b = Buendel(
        sku_id=SKU,
        anbieter="1&1",
        tarif_name="1&1 All-Net-Flat S",
        tarif_monatlich=20.0,
        tarif_bindung_monate=36,
        geraet_zuzahlung=0.0,
        geraet_monatsrate=18.0,
        laufzeit_monate=36,
        nachraten_monate=12,
        nachrate=18.0,
        anschlusspreis=ANSCHLUSS,
    )

    k = kosten_ueber(b)

    assert k.luecken == []
    assert (k.gesamt, k.im_zeitraum, k.danach_geschuldet) == (1623.9, 1407.9, 216.0)
    assert round(sum(s.summe for s in k.rechnung), 2) == k.gesamt


def _mit_tarif(b: Buendel) -> Buendel:
    b.tarif_id, b.tarif_id_guete = "11:s", "hoch"
    b.quelle_url = "https://mobile.1und1.de/samsung-galaxy-s26"
    b.zustand = "neu"
    return b


def test_bestand_fuehrt_fix_und_flex_als_zwei_eintraege_mit_den_nachraten(tmp_path):
    from telco_radar.analyze.geraete_pruefstatus import buendel_aus_satz
    from telco_radar.analyze.tco_store import TcoDB

    db = TcoDB(tmp_path / "geraete_tco.json")
    neu, gesehen = db.upsert_buendel(
        [_mit_tarif(_buendel(FIX_RATE)), _mit_tarif(_flex())], "2026-11-23"
    )

    assert neu == 2 and len(gesehen) == 2
    fix, flex = sorted(db.buendel(), key=lambda e: e["id"])
    assert "nachraten_monate" not in fix and "nachrate" not in fix
    assert (flex["nachraten_monate"], flex["nachrate"]) == (12, 18.0)
    assert kosten_ueber(buendel_aus_satz(flex)).gesamt == 1299.54
    assert kosten_ueber(buendel_aus_satz(fix)).gesamt == 1299.54


def test_historienzeile_traegt_nachraten_und_die_vollstaendige_leitzahl():
    from telco_radar.analyze.tco_store import TcoDB

    zeile = TcoDB._historie_zeile(_mit_tarif(_flex()), "2026-11-23")
    fix = TcoDB._historie_zeile(_mit_tarif(_buendel(FIX_RATE)), "2026-11-23")

    assert zeile["id"].endswith("--36m-flex12")
    assert (zeile["nachraten_monate"], zeile["nachrate"]) == (12, 18.0)
    assert zeile["gesamt"] == 1299.54
    assert "nachraten_monate" not in fix and "nachrate" not in fix


def test_aus_rohsaetzen_reicht_die_nachraten_durch():
    """Der Durchgriff wie bei ``buendel_monatlich``: ohne die zwei Felder in
    ``aus_rohsaetzen`` käme ein Flex-Satz still als „Fix“ durch die Stufe und zählte um
    die Nachraten zu billig."""
    from telco_radar.analyze.tco_buendel import aus_rohsaetzen
    from telco_radar.tarif_bezug import Tarifbestand

    bestand = Tarifbestand(
        [
            {
                "tarif_id": "11:1-1-all-net-flat-s",
                "anbieter": "1&1",
                "name": "1&1 All-Net-Flat S",
                "grundgebuehr": 14.99,
            }
        ]
    )
    satz = {
        "anbieter": "1&1",
        "tarif_name": "1&1 All-Net-Flat S",
        "sku_id": SKU,
        "buendel_monatlich": 28.99,
        "geraet_zuzahlung": 0.0,
        "laufzeit_monate": 36,
        "tarif_bindung_monate": 24,
        "anschlusspreis": ANSCHLUSS,
        "nachraten_monate": 12,
        "nachrate": 18.0,
        "quelle_url": "https://mobile.1und1.de/samsung-galaxy-s26",
    }

    bilanz = aus_rohsaetzen([satz], bestand, "2026-11-23")

    (b,) = bilanz.buendel
    assert (b.nachraten_monate, b.nachrate) == (12, 18.0)
    assert b.id.endswith("--36m-flex12")
    assert kosten_ueber(b).gesamt == 1299.54
