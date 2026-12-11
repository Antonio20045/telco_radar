"""`kosten_ueber`: was ein Bündel über H Monate kostet (Datenkonzept Geräte 5.3).

H ist der größere Wert aus Ratenlaufzeit N und Tarifbindung (ohne Bindung 24 Monate).
Der Tarif zählt in jedem der H Monate (Antonio, 22.11.2026): bei 36 Raten 36 Monate
Tarif. Ein flacher Tarifpreis ohne Ende gilt bis zur letzten Rate (Antonio,
08.12.2026: der Vertrag läuft nach der Bindung zum selben Preis weiter, solange die
Finanzierung läuft); nur ein Preis mit einem Ende (Phase bis Monat 24, ohne dass der
Shop einen Folgepreis nennt) ist die Lücke „Tarifgrundpreis Monat 25–36“. Am
Schnappschuss gegen eine Handrechnung aus den Rohfeldern geprüft (`_von_hand`); die
einzige Rechnung (`docs/geraete/gesamtkosten.md`). Die Tests importieren
`kosten_ueber` in der Testfunktion, damit ein fehlender Bau ein roter Test ist.
"""

from __future__ import annotations

import dataclasses
import functools
import json

import pytest
from bestand_pfad import ZUSTAND

from telco_radar.report.geraete_tco_karten import phasen_fuer_buendel
from telco_radar.tarif_model import Preisphase
from telco_radar.tco_model import (
    AKTION_GERAETERABATT,
    AKTION_TRADE_IN,
    POSTEN_ANSCHLUSS,
    POSTEN_BUENDEL,
    POSTEN_LAUFZEIT,
    POSTEN_RATE,
    POSTEN_TARIF,
    POSTEN_ZUZAHLUNG,
    Aktion,
    Buendel,
    Rabatt,
    aktionen_aus,
)

TARIF_24 = "Tarif über 24 Monate"
TARIF_36 = "Tarif über 36 Monate"
RATEN_36 = "Geräteraten über 36 Monate"
AB_25 = f"{POSTEN_TARIF} Monat 25–36"


def _o2(**kw) -> Buendel:
    """o2 iPhone 17 Pro 256 GB im L-Tarif: 36 Raten, Tarif 24 Monate gebunden."""
    felder = dict(
        sku_id="apple-iphone-17-pro-256gb-silber",
        anbieter="o2",
        tarif_name="O2 Mobile L Plus mit 150 GB+ (24 Mon.)",
        tarif_id="o2:o2-mobile-l",
        tarif_monatlich=19.99,
        tarif_bindung_monate=24,
        geraet_zuzahlung=1.00,
        geraet_monatsrate=36.50,
        laufzeit_monate=36,
        anschlusspreis=0.00,
    )
    felder.update(kw)
    return Buendel(**felder)


def _blatt(betrag: float) -> list[Preisphase]:
    """Ein Tarifblatt, dessen Phasentabelle den Preis ab Monat 25 ausdrücklich nennt:
    belegt auch ab Monat 25. Eine einzige Phase „ab Monat 1, ohne Ende“ ist der
    flache Preis und nennt ihn genauso
    (`test_eine_phase_ohne_ende_ist_der_flache_preis`)."""
    return [Preisphase(1, 24, betrag), Preisphase(25, None, betrag)]


def _einsundeins(**kw) -> Buendel:
    """1&1 iPhone 15 im All-Net-Flat L: ein Vertrag, ein Monatsbetrag über 36 Monate."""
    felder = dict(
        sku_id="apple-iphone-15-128gb-blau",
        anbieter="1&1",
        tarif_name="1&1 All-Net-Flat L",
        buendel_monatlich=42.99,
        geraet_zuzahlung=0.00,
        laufzeit_monate=36,
        anschlusspreis=39.90,
    )
    felder.update(kw)
    return Buendel(**felder)


def test_36_raten_bei_24_monaten_bindung_zaehlen_36_tarifmonate():
    """1 + 36 × 19,99 + 36 × 36,50 + 0 = 1 + 719,64 + 1.314,00 = 2.034,64 €: der Tarif
    zählt in allen 36 Monaten, weil der flache Preis ohne Ende bis zur letzten Rate
    gilt (Antonio, 08.12.2026). Über 24 Monate gerechnet bleibt es bei 1 + 479,76 +
    1.314,00 = 1.794,76 € (alle 36 Raten bleiben geschuldet); der Unterschied sind
    12 × 19,99."""
    from telco_radar.tco_model import kosten_ueber

    b = _o2(tarif_phasen=_blatt(19.99))
    k = kosten_ueber(b, 36)
    assert k.posten == {
        TARIF_36: 719.64,
        POSTEN_ZUZAHLUNG: 1.00,
        RATEN_36: 1314.00,
        POSTEN_ANSCHLUSS: 0.00,
    }
    assert k.gesamt == 2034.64
    assert round(k.gesamt - 1794.76, 2) == round(12 * 19.99, 2)
    assert (k.monate, k.ratenlaufzeit, k.tarifmonate, k.luecken) == (36, 36, 36, [])
    assert k.folgepreis_ab is None
    assert k.monatlich == round(2034.64 / 36, 2)

    ausstieg = kosten_ueber(b, 24)
    assert ausstieg.gesamt == 1794.76
    assert ausstieg.posten[TARIF_24] == 479.76
    assert ausstieg.posten[RATEN_36] == 1314.00, "alle 36 Raten bleiben geschuldet"

    ohne_phasen = kosten_ueber(_o2(), 36)
    assert (ohne_phasen.gesamt, ohne_phasen.luecken) == (2034.64, [])
    assert ohne_phasen.folgepreis_ab is None


@pytest.mark.parametrize(
    ("bindung", "gesamt_24", "luecken_24"),
    [
        (24, 1794.76, []),
        (None, 1794.76, []),
        (0, 1794.76, []),
        (36, None, [AB_25]),
    ],
)
def test_der_flache_tarifpreis_zaehlt_bis_zur_letzten_rate(
    bindung, gesamt_24, luecken_24
):
    """Der flache Preis ohne Ende gilt bis zur letzten Rate (Antonio, 08.12.2026):
    über 36 Monate 1 + 36 × 19,99 + 36 × 36,50 + 0 = 2.034,64 €, bei jeder Bindung.
    Nur ein Preis mit einem Ende (Phase bis Monat 24, ohne Folgepreis) ist danach
    weiter die Lücke „Tarifgrundpreis Monat 25–36“. Über 24 Monate fehlen bei 36
    Monaten Bindung die geschuldeten Monate 25 bis 36."""
    from telco_radar.tco_model import kosten_ueber

    b = _o2(tarif_bindung_monate=bindung)
    k = kosten_ueber(b, 36)
    assert (k.gesamt, k.luecken, k.folgepreis_ab) == (2034.64, [], None)

    als_phase = _o2(
        tarif_bindung_monate=bindung, tarif_phasen=[Preisphase(1, 24, 19.99)]
    )
    k_phase = kosten_ueber(als_phase, 36)
    assert k_phase.luecken == [AB_25]
    assert k_phase.gesamt is None
    ohne_ende = _o2(
        tarif_bindung_monate=bindung, tarif_phasen=[Preisphase(1, None, 19.99)]
    )
    k_ohne_ende = kosten_ueber(ohne_ende, 36)
    assert (k_ohne_ende.gesamt, k_ohne_ende.luecken) == (2034.64, [])

    belegt = _o2(tarif_bindung_monate=bindung, tarif_phasen=_blatt(19.99))
    assert kosten_ueber(belegt, 36).gesamt == 2034.64

    vierundzwanzig = kosten_ueber(b, 24)
    assert vierundzwanzig.luecken == luecken_24
    assert vierundzwanzig.gesamt == gesamt_24


def test_jeder_tarifmonat_zaehlt_zum_preis_seiner_phase():
    """„6 Monate 9,99 €, dann 23,95 €, ab Monat 25 31,95 €“ bei 36 Raten:
    0,99 + 6 × 9,99 + 18 × 23,95 + 12 × 31,95 + 36 × 42,50 = 0,99 + 59,94 + 431,10 +
    383,40 + 1.530,00 = 2.405,43 €; der Preis ab Monat 25 zählt (der Tarif läuft
    weiter). Gegenprobe: durchgehend 23,95 € wären 0,99 + 36 × 23,95 + 1.530,00 =
    2.393,19 € und liegen darunter."""
    from telco_radar.tco_model import kosten_ueber

    felder = dict(tarif_monatlich=23.95, geraet_zuzahlung=0.99, geraet_monatsrate=42.50)
    b = _o2(**felder)
    b.tarif_phasen = [
        Preisphase(1, 6, 9.99),
        Preisphase(7, 24, 23.95),
        Preisphase(25, None, 31.95),
    ]
    k = kosten_ueber(b, 36)
    assert k.posten[TARIF_36] == 874.44
    assert k.gesamt == 2405.43
    assert TARIF_24 not in k.posten

    durchgehend = kosten_ueber(_o2(tarif_phasen=_blatt(23.95), **felder), 36)
    assert durchgehend.gesamt == round(0.99 + 36 * 23.95 + 36 * 42.50, 2) == 2393.19
    assert durchgehend.gesamt < k.gesamt

    bis_24 = kosten_ueber(b, 24)
    assert bis_24.gesamt == round(0.99 + 59.94 + 431.10 + 1530.00, 2) == 2022.03


def test_ohne_preis_ab_monat_25_ist_die_36er_zahl_eine_benannte_luecke():
    """Der Preis ab Monat 25 wird gebraucht: eine Phase nur bis Monat 24 nennt ihn
    nicht, die Zahl über 36 Monate ist die Lücke „Tarifgrundpreis Monat 25–36“, nie
    der Preis von Monat 24 fortgeschrieben (Antonio, 22.11.2026). Über 24 Monate zählt
    dieselbe Phase: 1 + 24 × 23,95 + 36 × 36,50 = 1 + 574,80 + 1.314,00 = 1.889,80 €.
    Mit Folgephase „ab Monat 25: 29,95 €“: 1 + (24 × 23,95 + 12 × 29,95) + 1.314,00 =
    1 + 574,80 + 359,40 + 1.314,00 = 2.249,20 €."""
    from telco_radar.tco_model import kosten_ueber

    b = _o2(tarif_monatlich=23.95)
    b.tarif_phasen = [Preisphase(1, 24, 23.95)]
    k = kosten_ueber(b, 36)
    assert (k.gesamt, k.monatlich, k.luecken) == (None, None, [AB_25])
    assert k.folgepreis_ab == 25

    vierundzwanzig = kosten_ueber(b, 24)
    assert vierundzwanzig.luecken == []
    assert vierundzwanzig.gesamt == 1889.80
    assert vierundzwanzig.posten[TARIF_24] == 574.80

    mit_folgepreis = _o2(tarif_monatlich=23.95)
    mit_folgepreis.tarif_phasen = [
        Preisphase(1, 24, 23.95),
        Preisphase(25, None, 29.95),
    ]
    z = kosten_ueber(mit_folgepreis, 36)
    assert z.luecken == []
    assert z.gesamt == 2249.20
    assert z.posten[TARIF_36] == 934.20


def test_eine_phasenluecke_unter_24_monaten_ist_eine_luecke():
    """Der letzte Preis wird nie fortgeschrieben (die alte `tco_24` tat es über
    `phasensumme`). Im Schnappschuss kommt keine solche Phasenlücke vor."""
    from telco_radar.tco_model import kosten_ueber

    b = _o2(laufzeit_monate=24, tarif_phasen=[Preisphase(1, 12, 19.99)])
    k = kosten_ueber(b, 24)
    assert (k.gesamt, k.luecken) == (None, [f"{POSTEN_TARIF} Monat 13–24"])


def test_ein_monat_mit_zwei_preisen_ist_eine_luecke():
    """Überlappende Phasen nennen zwei Preise für Monat 13 bis 24; keiner gilt."""
    from telco_radar.tco_model import kosten_ueber

    b = _o2(tarif_monatlich=20.00)
    b.tarif_phasen = [Preisphase(1, 24, 20.00), Preisphase(13, None, 25.00)]
    k = kosten_ueber(b, 36)
    assert k.gesamt is None
    assert k.luecken == [f"{POSTEN_TARIF} Monat 13–24"]

    b.tarif_phasen = [Preisphase(1, 12, 20.00), Preisphase(13, None, 25.00)]
    assert kosten_ueber(b, 36).gesamt == round(1 + 12 * 20 + 24 * 25 + 36 * 36.50, 2)


@pytest.mark.parametrize(
    ("bindung", "luecken", "gesamt"),
    [
        (24, [f"{POSTEN_TARIF} Monat 13–24"], None),
        (None, [f"{POSTEN_TARIF} Monat 13–24"], None),
        (0, [f"{POSTEN_TARIF} Monat 13–24"], None),
    ],
)
def test_ein_zeitraum_unter_der_bindung_laesst_keine_tarifmonate_weg(
    bindung, luecken, gesamt
):
    """Vodafone, 12 Raten, 24 Monate gebunden: über 12 Monate fehlen die geschuldeten
    Tarifmonate 13 bis 24. Pflicht über 24 Monate: 1 + 24 × 41,95 + 12 × 79,50 + 0 =
    1.961,80 €. Ohne Mindestlaufzeit gilt dieselbe Vergleichsbasis von 24 Monaten
    (docs/geraete/gesamtkosten.md; bis 20.11.2026: 12 Monate, 1.458,40 €)."""
    from telco_radar.tco_model import kosten_ueber

    b = _o2(
        laufzeit_monate=12,
        tarif_monatlich=41.95,
        geraet_monatsrate=79.50,
        tarif_bindung_monate=bindung,
    )
    k = kosten_ueber(b, 12)
    assert (k.gesamt, k.luecken) == (gesamt, luecken)
    assert kosten_ueber(b, 24).gesamt == 1961.80


def test_ein_vertrag_ueber_36_monate_zaehlt_alle_36_betraege():
    """1&1 „36 Monate Fix“ (seit 20.11.2026, die Ablöse „24 + 12“ ist entfallen):
    36 × 42,99 + 0,00 einmalig + 39,90 = 1.587,54 €."""
    from telco_radar.tco_model import kosten_ueber, zeitraum

    b = _einsundeins()
    assert zeitraum(b) == 36
    k = kosten_ueber(b)
    assert k.posten == {
        f"{POSTEN_BUENDEL} über 36 Monate": 1547.64,
        POSTEN_ZUZAHLUNG: 0.00,
        POSTEN_ANSCHLUSS: 39.90,
    }
    assert (k.gesamt, k.monate, k.ratenlaufzeit) == (1587.54, 36, 36)


@pytest.mark.parametrize("monate", [24, 48])
def test_ein_vertrag_ueber_einen_anderen_zeitraum_ist_eine_luecke(monate):
    """Vor Monat 36 fehlen die übrigen Beträge, nach Monat 36 der Preis."""
    from telco_radar.tco_model import kosten_ueber

    erwartet = {
        24: f"{POSTEN_BUENDEL} Monat 25–36",
        48: f"{POSTEN_BUENDEL} Monat 37–48",
    }[monate]
    k = kosten_ueber(_einsundeins(), monate)
    assert (k.gesamt, k.monate) == (None, monate) and erwartet in k.luecken
    assert kosten_ueber(_einsundeins(), 36).gesamt == 1587.54


@pytest.mark.parametrize(
    ("felder", "erwartet"),
    [
        ({}, 36),
        ({"laufzeit_monate": 12}, 24),
        ({"laufzeit_monate": 24}, 24),
        ({"laufzeit_monate": 24, "tarif_bindung_monate": None}, 24),
        ({"laufzeit_monate": 24, "tarif_bindung_monate": 0}, 24),
        ({"laufzeit_monate": 36, "tarif_bindung_monate": 0}, 36),
        ({"laufzeit_monate": 12, "tarif_bindung_monate": 36}, 36),
    ],
)
def test_der_standardzeitraum_ist_der_groessere_wert(felder, erwartet):
    from telco_radar.tco_model import kosten_ueber, zeitraum

    b = _o2(tarif_phasen=_blatt(19.99), **felder)
    assert zeitraum(b) == erwartet
    k = kosten_ueber(b)
    assert k.monate == erwartet
    assert k.gesamt == kosten_ueber(b, erwartet).gesamt is not None


def test_ohne_ratenlaufzeit_gibt_es_keinen_zeitraum_und_keine_zahl():
    from telco_radar.tco_kosten import POSTEN_ZEITRAUM
    from telco_radar.tco_model import kosten_ueber, zeitraum

    b = _o2(laufzeit_monate=None)
    assert zeitraum(b) is None
    assert kosten_ueber(b).luecken == [POSTEN_ZEITRAUM, POSTEN_LAUFZEIT]
    vertrag = _o2(
        laufzeit_monate=None,
        buendel_monatlich=44.99,
        tarif_monatlich=None,
        geraet_monatsrate=None,
    )
    assert kosten_ueber(vertrag).luecken == [POSTEN_ZEITRAUM, POSTEN_LAUFZEIT]
    k = kosten_ueber(b, 24)
    assert (k.gesamt, k.ratenlaufzeit, k.luecken) == (None, None, [POSTEN_LAUFZEIT])
    assert TARIF_24 in k.posten


@pytest.mark.parametrize(
    ("feld", "luecke"),
    [
        ("tarif_monatlich", POSTEN_TARIF),
        ("geraet_zuzahlung", POSTEN_ZUZAHLUNG),
        ("geraet_monatsrate", POSTEN_RATE),
        ("anschlusspreis", POSTEN_ANSCHLUSS),
    ],
)
def test_ein_fehlender_posten_ist_eine_luecke_und_nie_null(feld, luecke):
    from telco_radar.tco_model import kosten_ueber

    voll = kosten_ueber(_o2(), 24)
    assert voll.luecken == [] and voll.gesamt is not None
    k = kosten_ueber(_o2(**{feld: None}), 24)
    assert (k.gesamt, k.monatlich) == (None, None)
    assert k.luecken == [luecke]
    assert len(k.posten) == len(voll.posten) - 1


def test_boni_und_aktionen_gehen_nie_ein():
    """Ein Wechselbonus (6 × 10 €) und ein Trade-in (144 €) ändern nichts; ein
    eingerechneter Gerätrabatt steckt schon in der gemessenen Rate:
    1 + 36 × 19,99 + 36 × 36,50 + 0 = 1 + 719,64 + 1.314,00 = 2.034,64 €."""
    from telco_radar.tco_model import kosten_ueber

    quelle = "https://www.o2online.de/handys/apple-iphone-17-pro/"
    b = _o2(
        tarif_phasen=_blatt(19.99),
        rabatte=[Rabatt(name="Wechselbonus", betrag_monatlich=10.0, bis_monat=6)],
        aktionen=[
            Aktion(
                art=AKTION_TRADE_IN,
                bedingung="nur mit Eintausch eines Altgeräts",
                quelle_url=quelle,
                betrag=144.0,
            ),
            Aktion(
                art=AKTION_GERAETERABATT,
                bedingung="mit O2 Mobile L",
                quelle_url=quelle,
                betrag=100.0,
                eingerechnet=True,
            ),
        ],
    )
    assert b.rabatte[0].wert(36) == 60.0
    mit = kosten_ueber(b, 36)
    ohne = kosten_ueber(_o2(tarif_phasen=_blatt(19.99)), 36)
    assert (mit.gesamt, mit.posten, mit.luecken) == (ohne.gesamt, ohne.posten, [])
    assert mit.gesamt == 2034.64


def test_ohne_geraet_zaehlen_tarif_und_anschluss():
    """SIM-only: 24 × 29,99 + 39,99 = 759,75 €, auch ohne Mindestlaufzeit (24
    Vergleichsmonate)."""
    from telco_radar.tco_model import kosten_ueber, zeitraum

    felder = dict(
        anbieter="o2",
        tarif_name="O2 Mobile L",
        tarif_monatlich=29.99,
        anschlusspreis=39.99,
    )
    b = Buendel(**felder)
    k = kosten_ueber(b)
    assert (k.gesamt, k.monate, k.ratenlaufzeit) == (759.75, 24, None)
    assert k.gesamt == round(24 * 29.99 + 39.99, 2)

    flex = Buendel(tarif_bindung_monate=0, **felder)
    assert zeitraum(flex) == 24
    assert kosten_ueber(flex).gesamt == kosten_ueber(flex, 24).gesamt == 759.75


@pytest.mark.parametrize("monate", [0, -12, True, 24.5, "36"])
def test_ein_zeitraum_ohne_ganze_positive_monatszahl_ist_ein_aufruffehler(monate):
    from telco_radar.tco_model import kosten_ueber

    with pytest.raises(ValueError, match="Zeitraum"):
        kosten_ueber(_o2(), monate)


@functools.cache
def _bestand() -> tuple[Buendel, ...]:
    """Jedes Bündel aus `state/geraete_tco.json`, mit Tarifbindung und Preisphasen aus
    `state/tarife.jsonl` und derselben Anreicherung wie die Seite."""
    tarife = {}
    for zeile in (ZUSTAND / "tarife.jsonl").read_text(encoding="utf-8").splitlines():
        satz = json.loads(zeile)
        tarife[satz.get("tarif_id") or ""] = satz
    stand = json.loads((ZUSTAND / "geraete_tco.json").read_text(encoding="utf-8"))
    fertig = []
    for satz in stand["buendel"]:
        tarif = tarife.get(satz.get("tarif_id") or "") or {}
        b = Buendel(
            sku_id=satz["sku_id"],
            anbieter=satz["anbieter"],
            tarif_name=satz["tarif_name"],
            tarif_id=satz.get("tarif_id") or "",
            tarif_monatlich=satz.get("tarif_monatlich"),
            tarif_bindung_monate=tarif.get("laufzeit_monate"),
            buendel_monatlich=satz.get("buendel_monatlich"),
            geraet_zuzahlung=satz.get("geraet_zuzahlung"),
            geraet_monatsrate=satz.get("geraet_monatsrate"),
            laufzeit_monate=satz.get("laufzeit_monate"),
            anschlusspreis=satz.get("anschlusspreis"),
            aktionen=aktionen_aus(satz.get("aktionen")),
        )
        b.tarif_phasen = phasen_fuer_buendel(tarif, b.tarif_monatlich)
        fertig.append(b)
    return tuple(fertig)


def _gebunden_bis_24(b: Buendel) -> bool:
    return b.tarif_bindung_monate is None or b.tarif_bindung_monate <= 24


def _von_hand(b: Buendel) -> float:
    """Anzahlung + Tarif Monat 1-24 (Preis der Phase je Monat) + alle Raten + Anschluss,
    ohne `kosten_ueber`, `phasensumme` oder `tarifschritte`."""
    tarif = (
        sum(_phasenpreis(b, m) for m in range(1, 25))
        if b.tarif_phasen
        else 24 * b.tarif_monatlich
    )
    raten = b.geraet_monatsrate * b.laufzeit_monate
    return round(b.geraet_zuzahlung + tarif + raten + b.anschlusspreis, 2)


def _phasenpreis(b: Buendel, monat: int) -> float:
    """Der Preis eines Monats aus der einen Phase, die ihn nennt, ohne `phasensumme`."""
    treffer = [
        p.betrag
        for p in b.tarif_phasen
        if p.von_monat <= monat and (p.bis_monat is None or monat <= p.bis_monat)
    ]
    assert len(treffer) == 1, (b.id, monat)
    return treffer[0]


@pytest.mark.parametrize(("raten", "anzahl", "phasen"), [(24, 2268, 408), (12, 863, 0)])
def test_am_bestand_rechnet_es_bis_24_raten_wie_von_hand(raten, anzahl, phasen):
    """Datenkonzept 5.3: die 12er- und die 24er-Ansicht ändern keine Zahl. Preisphasen
    tragen im Schnappschuss nur congstar und Telekom."""
    from telco_radar.tco_model import kosten_ueber

    auswahl = [
        b for b in _bestand() if b.laufzeit_monate == raten and _gebunden_bis_24(b)
    ]
    mit_phasen = 0
    for b in auswahl:
        for k in (kosten_ueber(b, 24), kosten_ueber(b)):
            assert (k.gesamt, k.luecken) == (_von_hand(b), []), b.id
            assert (k.monate, k.ratenlaufzeit) == (24, raten), b.id
        mit_phasen += bool(b.tarif_phasen)
    assert (len(auswahl), mit_phasen) == (anzahl, phasen)


def _von_hand_36(b: Buendel, folgepreis: float) -> float:
    """Anzahlung + Tarif Monat 1-36 + alle 36 Raten + Anschluss: Monat 1 bis 24 zum
    gemessenen Preis (Phase, sonst Grundpreis), Monat 25 bis 36 zu `folgepreis`."""
    bis_24 = (
        sum(_phasenpreis(b, m) for m in range(1, 25))
        if b.tarif_phasen
        else 24 * b.tarif_monatlich
    )
    raten = b.geraet_monatsrate * b.laufzeit_monate
    return round(
        b.geraet_zuzahlung + bis_24 + 12 * folgepreis + raten + b.anschlusspreis, 2
    )


def test_am_bestand_zaehlt_der_flache_preis_ueber_36_monate():
    """Jedes 36-Raten-Bündel mit höchstens 24 Monaten Bindung: der Schnappschuss nennt
    den Tarifpreis nur als Grundpreis (keine Phasen oder eine Phase „ab Monat 1, ohne
    Ende“). Der flache Preis gilt bis zur letzten Rate (Antonio, 08.12.2026): die Zahl
    über 36 Monate ist Anzahlung + 36 × Tarif + 36 × Rate + Anschluss, von Hand
    nachgerechnet. Gegenprobe: dasselbe Bündel mit einer Folgephase „ab Monat 25“ zum
    Preis seines Grundpreises rechnet dieselbe Zahl; über 24 Monate rechnet es
    unverändert."""
    from telco_radar.tco_model import kosten_ueber

    auswahl = [
        b
        for b in _bestand()
        if b.buendel_monatlich is None
        and b.laufzeit_monate == 36
        and _gebunden_bis_24(b)
    ]
    grundpreis = 0
    for b in auswahl:
        preis = b.tarif_phasen[0].betrag if b.tarif_phasen else b.tarif_monatlich
        k = kosten_ueber(b, 36)
        assert (k.monate, k.ratenlaufzeit, k.tarifmonate) == (36, 36, 36), b.id
        assert (k.gesamt, k.luecken) == (_von_hand_36(b, preis), []), b.id
        assert k.monatlich == round(k.gesamt / 36, 2), b.id
        assert k.folgepreis_ab is None, b.id
        assert kosten_ueber(b).luecken == k.luecken, b.id
        assert k.posten[RATEN_36] == round(36 * b.geraet_monatsrate, 2), b.id
        assert k.posten[TARIF_36] == round(36 * preis, 2), b.id
        grundpreis += _nur_grundpreis(b)

        mit_folge = dataclasses.replace(
            b, tarif_phasen=[Preisphase(1, 24, preis), Preisphase(25, None, preis)]
        )
        belegt = kosten_ueber(mit_folge, 36)
        assert (belegt.gesamt, belegt.luecken) == (
            _von_hand_36(mit_folge, preis),
            [],
        ), b.id
        assert belegt.posten[TARIF_36] == round(36 * preis, 2), b.id
        assert belegt.folgepreis_ab is None, b.id
        assert kosten_ueber(mit_folge, 24).gesamt == _von_hand(mit_folge), b.id
    assert (len(auswahl), grundpreis) == (2354, 468)
    assert {b.anbieter for b in auswahl} == {"congstar", "Telekom", "Vodafone", "o2"}


def _nur_grundpreis(b: Buendel) -> bool:
    """Eine einzige Phase ab Monat 1 ohne Ende: der Grundpreis eines Blatts ohne
    Phasentabelle, nicht ein Preis, den das Blatt für Monat 25 nennt."""
    return [(p.von_monat, p.bis_monat) for p in b.tarif_phasen] == [(1, None)]


def test_eine_phase_ohne_ende_ist_der_flache_preis():
    """Prüfrunde DK23: dieselbe Auskunft ergibt bei jedem Anbieter dieselbe Zahl. Ein
    Blatt mit dem Grundpreis als einzige Phase „ab Monat 1, ohne Ende“ und eines ohne
    Phasen rechnen über 36 Monate gleich: der flache Preis gilt bis zur letzten Rate
    (Antonio, 08.12.2026), die Zahl ist 1 + 36 × 19,99 + 36 × 36,50 + 0 =
    2.034,64 €. Eine Tabelle mit Monat 25 nennt ihn genauso."""
    from telco_radar.tco_model import kosten_ueber

    ohne_ende = kosten_ueber(_o2(tarif_phasen=[Preisphase(1, None, 19.99)]), 36)
    ohne_phasen = kosten_ueber(_o2(), 36)
    assert (ohne_ende.gesamt, ohne_ende.luecken) == (2034.64, [])
    assert (ohne_ende.posten, ohne_ende.luecken, ohne_ende.folgepreis_ab) == (
        ohne_phasen.posten,
        ohne_phasen.luecken,
        ohne_phasen.folgepreis_ab,
    )
    assert kosten_ueber(_o2(tarif_phasen=_blatt(19.99)), 36).gesamt == 2034.64
    assert kosten_ueber(_o2(tarif_phasen=[Preisphase(1, None, 19.99)]), 24).gesamt == (
        1794.76
    )


def test_am_bestand_rechnet_ein_vertrag_ueber_seine_laufzeit():
    """1&1 (Schnappschuss vor dem 20.11.2026): Laufzeit × Bündelbetrag + Einmalzahlung
    + Anschluss; ohne gemessene Einmalzahlung eine Lücke."""
    from telco_radar.tco_model import kosten_ueber

    vertraege = [b for b in _bestand() if b.buendel_monatlich is not None]
    vollstaendig = 0
    for b in vertraege:
        k = kosten_ueber(b)
        assert (k.monate, k.ratenlaufzeit) == (b.laufzeit_monate, b.laufzeit_monate)
        if b.geraet_zuzahlung is None:
            assert (k.gesamt, k.luecken) == (None, [POSTEN_ZUZAHLUNG]), b.id
            continue
        soll = round(
            b.laufzeit_monate * b.buendel_monatlich
            + b.geraet_zuzahlung
            + b.anschlusspreis,
            2,
        )
        assert (k.gesamt, k.luecken) == (soll, []), b.id
        vollstaendig += 1
    assert (len(vertraege), vollstaendig) == (456, 75)
