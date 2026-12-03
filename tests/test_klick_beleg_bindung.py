"""Klick-Messung an die Adapterzeile binden (Vodafone, 22.11.2026).

Vodafone misst der Adapter; der Klick-Lauf liest dieselben Konfigurationen auf der
Seite und macht Bilder dazu, ersetzt aber keine Zeile (sein Satz nennt Anschlusspreis,
Listenpreis und Phasen nicht). Das Bild gehört zur Adapterzeile, wenn Gerät, Speicher,
Tarif, Ratenzahl UND die Preise (Zuzahlung, Rate, Tarifpreis) auf den Cent gleich sind;
weicht ein Preis ab oder fehlt er, wird nichts gebunden und die Abweichung ist benannt.
Feste Daten, ohne Netz und ohne Uhr (CLAUDE.md Regel 7).
"""

from __future__ import annotations

import copy

import pytest

from telco_radar.analyze import klick_zusammenfuehrung as kz
from telco_radar.analyze.klick_beleg_bindung import (
    ABWEICHEND,
    GEBUNDEN,
    binde_belege,
)
from telco_radar.analyze.tco_buendel import aus_rohsaetzen
from telco_radar.analyze.tco_store import TcoDB
from telco_radar.tarif_bezug import Tarifbestand

BELEG = "ab" * 32
ANDERER = "cd" * 32


def geraet(sku: str) -> tuple[str, int | None]:
    return "samsung-galaxy-s26-plus", 256


def adapter(farbe: str = "schwarz", **felder) -> dict:
    satz = {
        "sku_id": f"samsung-galaxy-s26-plus-256gb-{farbe}",
        "anbieter": "Vodafone",
        "zustand": "neu",
        "tarif_name": "Mobil XS",
        "tarif_slug": "vodafone-mobil-xs-mit-smartphone",
        "laufzeit_monate": 36,
        "geraet_zuzahlung": 1.0,
        "geraet_monatsrate": 33.5,
        "tarif_monatlich": 19.95,
        "tarif_listenpreis": 31.95,
        "anschlusspreis": 0.0,
        "tarif_phasen": [{"von_monat": 1, "bis_monat": 24, "betrag": 19.95}],
        "quelle_art": None,
    }
    return {**satz, **felder}


def klick(beleg_id: str = BELEG, **felder) -> dict:
    satz = {
        "sku_id": "samsung-galaxy-s26-plus-256gb-ohne-farbe",
        "anbieter": "Vodafone",
        "zustand": "neu",
        "device_id": "samsung-galaxy-s26-plus",
        "speicher_gb": 256,
        "tarif_name": "Mobil XS",
        "tarif_slug": "",
        "laufzeit_monate": 36,
        "geraet_zuzahlung": 1.0,
        "geraet_monatsrate": 33.5,
        "tarif_monatlich": 19.95,
        "tarif_phasen": [{"von_monat": 1, "bis_monat": 24, "betrag": 19.95}],
        "quelle_art": "klick",
        "beleg_id": beleg_id,
        "beleg_status": "offen",
        "abgerufen_am": "2026-11-22",
    }
    return {**satz, **felder}


def test_gleiche_preise_binden_die_klick_messung_an_jede_farbe():
    zeilen = [adapter("schwarz"), adapter("weiss")]
    neu, bindung = binde_belege(zeilen, [klick()], geraet)
    assert [z["beleg_id"] for z in neu] == [BELEG, BELEG]
    assert [z["beleg_status"] for z in neu] == [GEBUNDEN, GEBUNDEN]
    assert [z["quelle_art"] for z in neu] == [None, None]
    assert bindung.gebunden == 2 and bindung.abweichend == 0


def test_die_eingabe_bleibt_unveraendert():
    zeilen = [adapter()]
    vorher = copy.deepcopy(zeilen)
    binde_belege(zeilen, [klick()], geraet)
    assert zeilen == vorher


@pytest.mark.parametrize(
    ("feld", "klick_wert"),
    [
        ("tarif_monatlich", 21.45),
        ("geraet_monatsrate", 34.5),
        ("geraet_zuzahlung", 49.0),
    ],
)
def test_abweichender_preis_wird_nicht_gebunden_sondern_benannt(feld, klick_wert):
    """Gegenprobe: eine Zeile mit anderem Preis bekommt KEIN Bild; Status und
    ``beleg_id`` halten fest, dass gemessen wurde und abweicht."""
    neu, bindung = binde_belege([adapter()], [klick(**{feld: klick_wert})], geraet)
    (zeile,) = neu
    assert zeile["beleg_status"] == ABWEICHEND
    assert zeile["beleg_id"] == BELEG
    assert bindung.gebunden == 0 and bindung.abweichend == 1
    assert bindung.felder == {feld: 1}
    assert any(feld in beispiel for beispiel in bindung.beispiele)


def test_ein_cent_unterschied_ist_eine_abweichung_ein_halber_nicht():
    neu, _ = binde_belege([adapter(tarif_monatlich=19.96)], [klick()], geraet)
    assert neu[0]["beleg_status"] == ABWEICHEND
    neu, _ = binde_belege([adapter(tarif_monatlich=19.951)], [klick()], geraet)
    assert neu[0]["beleg_status"] == GEBUNDEN


def test_fehlt_ein_preis_auf_einer_seite_wird_nichts_gebunden():
    """Nicht lesbar ist nicht gleich: ohne Vergleich kein Bild, keine Behauptung."""
    neu, bindung = binde_belege([adapter(geraet_monatsrate=None)], [klick()], geraet)
    assert "beleg_id" not in neu[0] and "beleg_status" not in neu[0]
    assert bindung.unvergleichbar == 1 and bindung.gebunden == 0


def test_andere_ratenzahl_oder_anderer_tarif_ist_eine_andere_konfiguration():
    neu, bindung = binde_belege(
        [adapter(laufzeit_monate=24), adapter(tarif_name="Mobil S", tarif_slug="s")],
        [klick()],
        geraet,
    )
    assert all("beleg_id" not in z for z in neu)
    assert bindung.gebunden == bindung.abweichend == 0


def test_nur_neuware_wird_gebunden():
    neu, _ = binde_belege([adapter(zustand="erneuert")], [klick()], geraet)
    assert "beleg_id" not in neu[0]


def test_ein_klick_satz_ohne_beleg_id_bindet_nichts():
    neu, bindung = binde_belege([adapter()], [klick(beleg_id="")], geraet)
    assert "beleg_id" not in neu[0] and bindung.gebunden == 0


def test_zwei_verschiedene_messungen_fuer_eine_zeile_sind_mehrdeutig():
    """Name und Slug des Tarifs treffen zwei Klick-Sätze mit verschiedenen Bildern:
    welches stimmt, ist nicht beweisbar, also keines."""
    zweite = klick(ANDERER, tarif_name="Vodafone Mobil XS Mit Smartphone")
    neu, bindung = binde_belege([adapter()], [klick(), zweite], geraet)
    assert "beleg_id" not in neu[0]
    assert bindung.mehrdeutig == 1 and bindung.gebunden == 0


def test_mehrere_phasen_der_zeile_zeigt_das_bild_nicht_ganz():
    """Die Zeile rechnet einen Preissprung nach Monat 12 ein; die Klick-Messung nennt
    nur eine Phase: das Bild zeigt nicht den ganzen Preis, also keine Bindung."""
    phasen = [
        {"von_monat": 1, "bis_monat": 12, "betrag": 19.95},
        {"von_monat": 13, "bis_monat": 24, "betrag": 29.95},
    ]
    neu, bindung = binde_belege([adapter(tarif_phasen=phasen)], [klick()], geraet)
    assert "beleg_id" not in neu[0] and bindung.unvergleichbar == 1


def test_andere_anbieter_werden_nicht_beruehrt():
    fremd = adapter(anbieter="o2")
    neu, bindung = binde_belege([fremd], [klick()], geraet)
    assert neu == [fremd] and bindung.gebunden == 0


def test_die_zusammenfuehrung_bindet_nicht_ersetzte_adaptersaetze(monkeypatch):
    """Im Gerätelauf: der Klick-Satz ersetzt die Vodafone-Zeile nicht (er nennt keinen
    Anschlusspreis), die Zeile bleibt der Adaptersatz und trägt jetzt die Bindung; die
    Bilanz nennt die Zahlen."""
    eintrag = {
        "anbieter": "Vodafone",
        "verwendet": True,
        "warum_nicht": None,
        "ueberfaellig": [],
    }
    monkeypatch.setattr(
        kz, "_datei", lambda daten, katalog, heute, alle: (eintrag, daten["roh"], [])
    )
    ergebnis = kz.fuehre_zusammen(
        [adapter(), adapter(tarif_monatlich=24.95, tarif_slug="x", tarif_name="Y")],
        [{"roh": [klick()]}],
        None,
        "2026-11-22",
        geraet,
    )
    gebunden = [s for s in ergebnis.rohsaetze if s.get("beleg_status") == GEBUNDEN]
    assert len(gebunden) == 1 and gebunden[0]["beleg_id"] == BELEG
    assert gebunden[0]["quelle_art"] is None
    assert ergebnis.bilanz["beleg_bindung"]["gebunden"] == 1
    assert ergebnis.bilanz["beleg_bindung"]["abweichend"] == 0


def test_die_bindung_erreicht_den_bestand_und_bleibt_eine_adaptermessung(tmp_path):
    """Adaptersatz -> Bündel -> ``geraete_tco.json``: ``beleg_id`` und Status stehen am
    Satz, ``quelle_art`` bleibt leer (die Zeile ist keine Klick-Messung); am Folgetag
    ohne Bindung stehen sie nicht mehr da (eine Messung, kein Mischstand)."""
    bestand = Tarifbestand(
        [
            {
                "tarif_id": "vodafone:vodafone-mobil-xs",
                "anbieter": "Vodafone",
                "name": "Vodafone Mobil XS",
                "grundgebuehr": 29.95,
            }
        ]
    )
    neu, _ = binde_belege([adapter(tarif_slug="")], [klick()], geraet)
    db = TcoDB(tmp_path / "tco.json", tmp_path / "historie.jsonl")
    db.upsert_buendel(aus_rohsaetzen(neu, bestand, "2026-11-22").buendel, "2026-11-22")
    (satz,) = db.buendel()
    assert satz["beleg_id"] == BELEG and satz["beleg_status"] == GEBUNDEN
    assert not satz.get("quelle_art")
    ohne = aus_rohsaetzen([adapter(tarif_slug="")], bestand, "2026-11-23").buendel
    db.upsert_buendel(ohne, "2026-11-23")
    (satz,) = db.buendel()
    assert "beleg_id" not in satz and "beleg_status" not in satz


def test_klick_mit_zusaetzlicher_teurer_phase_wird_nicht_gebunden():
    """Prüferbefund PR #214: das Bild zeigt 24,95 € bis Monat 24 und danach 59,95 €, die
    Zeile kennt nur eine Phase: anderer Gesamtpreis, keine Bindung."""
    phasen = [
        {"von_monat": 1, "bis_monat": 24, "betrag": 19.95},
        {"von_monat": 25, "bis_monat": None, "betrag": 59.95},
    ]
    neu, bindung = binde_belege([adapter()], [klick(tarif_phasen=phasen)], geraet)
    assert "beleg_id" not in neu[0] and bindung.unvergleichbar == 1


def test_gleiche_phasenliste_bindet_eine_andere_nicht():
    anders = [{"von_monat": 1, "bis_monat": 12, "betrag": 19.95}]
    neu, _ = binde_belege([adapter()], [klick(tarif_phasen=anders)], geraet)
    assert "beleg_id" not in neu[0]


@pytest.mark.parametrize(
    ("feld", "klick_wert"), [("tarif_listenpreis", 41.95), ("anschlusspreis", 9.99)]
)
def test_nennen_beide_listenpreis_oder_anschlusspreis_muessen_sie_gleich_sein(
    feld, klick_wert
):
    neu, bindung = binde_belege([adapter()], [klick(**{feld: klick_wert})], geraet)
    assert neu[0]["beleg_status"] == ABWEICHEND and bindung.felder == {feld: 1}
    gleich = adapter(**{feld: klick_wert})
    neu, _ = binde_belege([gleich], [klick(**{feld: klick_wert})], geraet)
    assert neu[0]["beleg_status"] == GEBUNDEN
