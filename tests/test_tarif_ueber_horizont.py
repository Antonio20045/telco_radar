"""Der Tarif zählt in jedem der H Monate (Antonio, 22.11.2026).

Die Gesamtkosten über H Monate sind, was der Kunde in H Monaten zahlt: bei 36 Raten
36 Monate Tarif plus 36 Raten plus Einmalkosten, für jeden Anbieter gleich. Nach der
Mindestlaufzeit gilt der Preis, den der Anbieter für danach nennt; ist er nicht
belegt, ist die Zahl eine benannte Lücke, nie geschätzt und nie der Aktionspreis
fortgeschrieben. Rot gegen den Stand vom 10.10.2026: dort zählte der Tarif nur seine
Bindung (24 Monate) und die Zahl stand ohne Folgepreis da. Handrechnungen ohne Netz,
ohne Uhr und ohne Bestand.
"""

from __future__ import annotations

import pytest

from telco_radar import rechenweise, versandkosten
from telco_radar.analyze.buendel_abdeckung import pruefe
from telco_radar.report import geraete_tco_karten as karten
from telco_radar.tarif_model import Buendelphase, Preisphase
from telco_radar.tco_model import Buendel, kosten_ueber, zeitraum

HEUTE = "2026-11-22"
BELEG = "Beleg der Anbieterseite (Testfall)"
LUECKE_AB_25 = "Tarifgrundpreis Monat 25–36"


@pytest.fixture(autouse=True)
def _echter_versand(monkeypatch):
    monkeypatch.setattr(versandkosten, "_TABELLE", None)


def _b(anbieter: str, **felder) -> Buendel:
    return Buendel(
        sku_id="xiaomi-redmi-note-17-pro-256gb-schwarz",
        anbieter=anbieter,
        tarif_name=felder.pop("tarif_name", "Tarif L"),
        quelle_url="https://example.invalid/beleg",
        abgerufen_am=HEUTE,
        zustand="neu",
        **felder,
    )


def _telekom(raten: int, phasen=()) -> Buendel:
    """Telekom wie `test_gesamtkosten_anbieter`: 59,95 €, 24 Monate Vertragslaufzeit,
    1 € Anzahlung, Rate 32 €, Bereitstellung 39,95 €, Lieferung kostenlos."""
    return _b(
        "Telekom",
        tarif_name="MagentaMobil L",
        tarif_monatlich=59.95,
        tarif_bindung_monate=24,
        tarif_phasen=list(phasen),
        geraet_zuzahlung=1.0,
        geraet_monatsrate=32.0,
        laufzeit_monate=raten,
        anschlusspreis=39.95,
    )


def _vodafone(raten: int, phasen) -> Buendel:
    """Vodafone Mobil M: Online-Aktion 33,45 € Monat 1–24, Rate 27 €, 1 € einmal,
    Versand 9,98 €, kein Anschlusspreis."""
    return _b(
        "Vodafone",
        tarif_name="Mobil M",
        tarif_monatlich=33.45,
        tarif_listenpreis=51.95,
        tarif_bindung_monate=24,
        tarif_phasen=list(phasen),
        geraet_zuzahlung=1.0,
        geraet_monatsrate=27.0,
        laufzeit_monate=raten,
        anschlusspreis=0.0,
    )


def _dauerhaft(betrag: float, bis: int) -> Buendelphase:
    return Buendelphase(1, bis, betrag, beleg=BELEG)


def test_36_raten_mit_belegtem_dauerpreis_zaehlen_36_tarifmonate():
    """1 + 36 × 59,95 + 36 × 32 + 39,95 = 3.351,15 €; der Tarif steht in allen 36
    Monaten, die Etikette nennt 36 Monate (vorher 24 Tarifmonate und 36 Raten)."""
    k = kosten_ueber(_telekom(36, [_dauerhaft(59.95, 36)]))
    assert k.luecken == []
    assert k.gesamt == round(1 + 36 * 59.95 + 36 * 32 + 39.95, 2) == 3351.15
    assert (k.monate, k.tarifmonate, k.ratenlaufzeit) == (36, 36, 36)
    assert k.posten["Tarif über 36 Monate"] == 2158.2
    assert k.monatlich == round(3351.15 / 36, 2)


def test_36_raten_ohne_beleg_fuer_monat_25_bis_36_sind_eine_luecke():
    """Der flache Preis 59,95 € gilt bis zur letzten Rate (Antonio, 08.12.2026):
    1 + 36 × 59,95 + 36 × 32,00 + 39,95 = 3.351,15 €. Nur eine Phase, die mit
    Monat 24 endet, nennt den Preis danach nicht: dann ist die Zahl die Lücke,
    nicht geschätzt, nicht fortgeschrieben (vorher 2.631,75 €)."""
    k = kosten_ueber(_telekom(36))
    assert (k.gesamt, k.luecken) == (3351.15, [])
    assert k.tarifmonate == 36
    mit_ende = kosten_ueber(_telekom(36, [_dauerhaft(59.95, 24)]))
    assert mit_ende.gesamt is None
    assert mit_ende.luecken == [LUECKE_AB_25]
    assert mit_ende.folgepreis_ab == 25
    assert mit_ende.tarifmonate == 36


def test_der_aktionspreis_wird_nie_ueber_die_aktion_hinaus_fortgeschrieben():
    """Vodafone: 33,45 € nur Monat 1–24; ohne Preis danach ist Monat 25–36 offen,
    auch wenn der Aktionspreis die kleinere Zahl wäre."""
    k = kosten_ueber(_vodafone(36, [Buendelphase(1, 24, 33.45, beleg=BELEG)]))
    assert (k.gesamt, k.luecken) == (None, [LUECKE_AB_25])
    assert "Tarif über 36 Monate" not in k.posten


def test_nach_dem_ende_der_aktion_gilt_der_belegte_listenpreis():
    """Online-Vorteil 24 Monate, danach der Listenpreis 51,95 € (offene Phase ab 25):
    1 + 24 × 33,45 + 12 × 51,95 + 36 × 27 + 0 + 9,98 = 2.409,18 €."""
    phasen = [
        Buendelphase(1, 24, 33.45, beleg=BELEG),
        Buendelphase(25, None, 51.95, beleg=BELEG),
    ]
    k = kosten_ueber(_vodafone(36, phasen))
    assert k.luecken == []
    assert k.gesamt == round(1 + 24 * 33.45 + 12 * 51.95 + 36 * 27 + 9.98, 2) == 2409.18
    assert [(s.anzahl, s.betrag) for s in k.rechnung if s.art == "tarif"] == [
        (24, 33.45),
        (12, 51.95),
    ]


def test_eine_offene_phase_braucht_einen_beleg_und_einen_anfang_nach_monat_1():
    """Offen ist nur „ab dem 25. Monat“; ein Preis ab Monat 1 ohne Ende nennt keinen
    Monat danach und ein Preis ohne Beleg ist nicht nachprüfbar."""
    assert Buendelphase(25, None, 29.99, beleg=BELEG).bis_monat is None
    with pytest.raises(ValueError):
        Buendelphase(1, None, 19.99, beleg=BELEG)
    with pytest.raises(ValueError):
        Buendelphase(25, None, 29.99, beleg="")


@pytest.mark.parametrize("raten", [12, 24])
def test_gegenprobe_bis_24_monate_aendert_sich_nichts(raten):
    """12 und 24 Raten rechnen über 24 Monate wie bisher: 1 + 24 × 59,95 +
    Raten + 39,95."""
    b = _telekom(raten)
    k = kosten_ueber(b)
    assert k.luecken == []
    assert (k.monate, k.tarifmonate) == (24, 24)
    assert k.gesamt == round(1 + 24 * 59.95 + raten * 32 + 39.95, 2)
    assert zeitraum(b) == 24


def test_ein_vertrag_zaehlt_wie_ein_getrennter_tarif_mit_gleichen_zahlen():
    """1&1 „36 Monate Fix“: 36 × 39,99 € (Tarif 11,99 € + Gerät 28 €). Derselbe Preis
    getrennt mit belegtem Tarif über 36 Monate ergibt dieselbe Summe, die Anbieter
    sind vergleichbar (vorher stand der getrennte Anbieter 12 × 11,99 € zu niedrig)."""
    vertrag = _b(
        "1&1",
        tarif_name="1&1 All-Net-Flat S",
        buendel_monatlich=39.99,
        geraet_zuzahlung=0.0,
        laufzeit_monate=36,
        anschlusspreis=39.9,
    )
    getrennt = _b(
        "1&1",
        tarif_name="1&1 All-Net-Flat S",
        tarif_monatlich=11.99,
        tarif_phasen=[_dauerhaft(11.99, 36)],
        geraet_zuzahlung=0.0,
        geraet_monatsrate=28.0,
        laufzeit_monate=36,
        anschlusspreis=39.9,
    )
    assert kosten_ueber(vertrag).gesamt == kosten_ueber(getrennt).gesamt
    assert kosten_ueber(vertrag).gesamt == round(36 * 39.99 + 39.9, 2)


def test_ein_zeitraum_unter_der_bindung_bleibt_eine_luecke():
    """12 Monate bei 24 Monaten Bindung: die geschuldeten Monate 13–24 fehlen."""
    k = kosten_ueber(_telekom(12), 12)
    assert k.gesamt is None
    assert k.luecken == ["Tarifgrundpreis Monat 13–24"]
    assert k.folgepreis_ab is None


def test_seite_nennt_36_monate_und_bei_luecke_den_grund():
    """Karte: Etikett „Kosten über 36 Monate“ mit Zahl - der flache Preis gilt bis
    zur letzten Rate (Antonio, 08.12.2026); nur eine Phase, die mit Monat 24
    endet, lässt die Karte ohne Zahl und mit dem Satz, der es benennt."""
    mit = karten._karte(
        _telekom(36, [_dauerhaft(59.95, 36)]),
        None,
        None,
        None,
        {},
        zustand="neu",
        heute=HEUTE,
    )
    assert mit["label"] == "Kosten über 36 Monate"
    assert mit["gesamt"] == 3351.15
    ohne = karten._karte(_telekom(36), None, None, None, {}, zustand="neu", heute=HEUTE)
    assert ohne["gesamt"] == 3351.15 and ohne["belastbar"]
    mit_ende = karten._karte(
        _telekom(36, [_dauerhaft(59.95, 24)]),
        None,
        None,
        None,
        {},
        zustand="neu",
        heute=HEUTE,
    )
    assert mit_ende["gesamt"] is None
    assert "nach Monat 24 nicht belegt" in mit_ende["leer_grund"]
    assert mit_ende["rechnung_luecken"] == ["Tarifpreis nach Monat 24 nicht belegt"]


def test_die_rechenweise_trennt_36_raten_von_den_alten_zeilen():
    """Die Zahl eines Getrennt-Bündels mit 36 Raten rechnet seit 22.11.2026 anders; ein
    Vergleich mit der eingefrorenen Zahl von gestern ist keiner (Rechenweise statt
    Preissprung). 24 Raten und der Ein-Vertrag-Fall (1&1) behalten ihre Stufe."""
    assert rechenweise.felder(_telekom(36)) == {"rechenweise": 2}
    assert rechenweise.felder(_telekom(24)) == {"rechenweise": 1}
    assert rechenweise.felder(_vodafone(36, [])) == {"rechenweise": 3}
    assert rechenweise.felder(_vodafone(24, [])) == {"rechenweise": 2}
    vertrag = _b(
        "1&1", buendel_monatlich=39.99, geraet_zuzahlung=0.0, laufzeit_monate=36
    )
    assert rechenweise.felder(vertrag) == {"rechenweise": 2}


def _historie(tag: str, gesamt: float, stufe: int | None) -> dict:
    zeile = {
        "id": "buendel--a--sku-1--mobil-m--36m",
        "datum": tag,
        "gesamt": gesamt,
        "zustand": "neu",
    }
    if stufe is not None:
        zeile["rechenweise"] = stufe
    return zeile


def _tco(tag: str) -> dict:
    return {
        "updated": tag,
        "buendel": [
            {
                "anbieter": "A",
                "sku_id": "apple-iphone-18-pro-256gb-polar",
                "tarif_name": "Mobil M",
                "laufzeit_monate": 36,
                "last_verified": tag,
                "zustand": "neu",
            }
        ],
    }


def _pflicht() -> dict:
    return {
        "anbieter": ["A"],
        "modelle": [],
        "luecken": {},
        "speicher_pflicht_anbieter": [],
    }


def _spruenge(historie: list, heute: str) -> list[str]:
    ergebnis = pruefe(_tco(heute), historie, _pflicht())
    return [b.art for b in ergebnis.befunde if b.art == "preissprung"]


def test_der_umstelltag_ist_kein_preissprung_nur_gleiche_rechenweise_zaehlt():
    """Vodafone Mobil M, 36 Raten: gestern 1.785,78 € (24 Tarifmonate, Stufe 2), heute
    2.409,18 € (36 Tarifmonate mit Listenpreis ab Monat 25, Stufe 3): +34,9 %, über der
    Grenze „Leitzahlen springen > 25 %“. Die Stufe trennt, es gibt keinen Fehlalarm.
    Gegenprobe: dieselben Zahlen in derselben Stufe sind ein Sprung."""
    gestern, heute = "2026-11-21", "2026-11-22"
    stufe_gestern = rechenweise.fuer_anbieter("Vodafone")
    stufe_heute = rechenweise.felder(_vodafone(36, []))[rechenweise.FELD]
    getrennt = [
        _historie(gestern, 1785.78, stufe_gestern),
        _historie(heute, 2409.18, stufe_heute),
    ]
    assert _spruenge(getrennt, heute) == []

    gleiche_stufe = [
        _historie(gestern, 1785.78, stufe_heute),
        _historie(heute, 2409.18, stufe_heute),
    ]
    assert _spruenge(gleiche_stufe, heute) == ["preissprung"]


def test_preisphase_ohne_ende_rechnet_nur_die_monate_des_zeitraums():
    """Eine offene Phase ab Monat 25 zählt bei 36 Monaten 12 Monate, bei 24 keinen."""
    phasen = [Preisphase(1, 24, 10.0), Preisphase(25, None, 20.0)]
    b = _b(
        "o2",
        tarif_monatlich=10.0,
        tarif_phasen=phasen,
        tarif_bindung_monate=24,
        geraet_zuzahlung=0.0,
        geraet_monatsrate=30.0,
        laufzeit_monate=36,
        anschlusspreis=0.0,
    )
    assert kosten_ueber(b, 36).posten["Tarif über 36 Monate"] == 480.0
    assert kosten_ueber(b, 24).posten["Tarif über 24 Monate"] == 240.0


def test_eine_luecke_innerhalb_der_mindestlaufzeit_ist_kein_fehlender_folgepreis():
    """Phase nur für Monat 1–12 bei 24 Monaten Bindung: Monat 13–36 fehlen, die Lücke
    beginnt vor dem Ende der Mindestlaufzeit und heißt nicht „nach Monat 24“."""
    b = _telekom(36, [Buendelphase(1, 12, 59.95, beleg=BELEG)])
    k = kosten_ueber(b)
    assert (k.gesamt, k.luecken) == (None, ["Tarifgrundpreis Monat 13–36"])
    assert k.folgepreis_ab is None
