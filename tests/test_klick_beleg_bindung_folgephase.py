"""Die Bindung trägt die Folgephase der Adapterzeile (Vodafone, 22.11.2026).

Befund geraete.yml 22.11.: 0 gebunden, 963 unvergleichbar. Die Adapterzeile hat seit
PR #215 eine offene Folgephase ab Monat 25 (Listenpreis), die Klick-Messung nennt nur
die Monate, die die Vodafone-Seite zeigt (1 bis 24). Gebunden wird, wenn für jeden
Monat, den die Messung belegt, derselbe Preis in der Zeile steht; die Monate, die nur
die Zeile kennt, verhindern die Bindung nicht, stehen aber als ``beleg_ohne_preis_ab``
am Satz und als Satz an der Zuordnungszeile. Feste Daten, ohne Netz und ohne Uhr
(CLAUDE.md Regel 7).
"""

from __future__ import annotations

import pytest
import test_belege_je_zeile_index as index
import test_klick_beleg_bindung as basis
from test_klick_beleg_bindung import adapter, geraet, klick

from telco_radar.analyze.klick_beleg_bindung import ABWEICHEND, GEBUNDEN, binde_belege
from telco_radar.analyze.tco_buendel import aus_rohsaetzen
from telco_radar.analyze.tco_store import TcoDB
from telco_radar.report import geraete_zeilenbelege as zeilen
from telco_radar.report import geraete_zeilenindex as indexbau
from telco_radar.tarif_bezug import Tarifbestand

BELEG = basis.BELEG


def phase(von: int, bis: int | None, betrag: float) -> dict:
    return {"von_monat": von, "bis_monat": bis, "betrag": betrag}


FOLGE = [phase(1, 24, 19.95), phase(25, None, 31.95)]
"""Die Zeile seit PR #215: Aktionspreis bis Monat 24, danach der Listenpreis."""


def test_folgephase_nur_in_der_zeile_verhindert_die_bindung_nicht():
    neu, bindung = binde_belege([adapter(tarif_phasen=FOLGE)], [klick()], geraet)
    (zeile,) = neu
    assert zeile["beleg_status"] == GEBUNDEN and zeile["beleg_id"] == BELEG
    assert zeile["beleg_ohne_preis_ab"] == 25
    assert bindung.gebunden == 1 and bindung.unvergleichbar == 0


def test_ohne_folgephase_gibt_es_keinen_vermerk():
    neu, _ = binde_belege([adapter()], [klick()], geraet)
    assert neu[0]["beleg_status"] == GEBUNDEN
    assert "beleg_ohne_preis_ab" not in neu[0]


def test_die_eingabezeile_bleibt_unveraendert():
    zeile = adapter(tarif_phasen=FOLGE)
    binde_belege([zeile], [klick()], geraet)
    assert "beleg_ohne_preis_ab" not in zeile and "beleg_id" not in zeile


def test_abweichender_preis_in_den_belegten_monaten_trennt_trotz_folgephase():
    """Gegenprobe: das Bild zeigt 21,95 € bis Monat 24, die Zeile 19,95 €."""
    neu, bindung = binde_belege(
        [adapter(tarif_phasen=FOLGE)],
        [klick(tarif_phasen=[phase(1, 24, 21.95)])],
        geraet,
    )
    assert "beleg_id" not in neu[0] and "beleg_ohne_preis_ab" not in neu[0]
    assert bindung.gebunden == 0 and bindung.unvergleichbar == 1


def test_klick_phase_die_die_zeile_nicht_hat_bleibt_unvergleichbar():
    """Prüferbefund PR #214: das Bild zeigt ab Monat 25 59,95 €, die Zeile kennt keine
    Phase ab 25."""
    neu, bindung = binde_belege(
        [adapter()],
        [klick(tarif_phasen=[phase(1, 24, 19.95), phase(25, None, 59.95)])],
        geraet,
    )
    assert "beleg_id" not in neu[0] and bindung.unvergleichbar == 1


def test_klick_phase_ab_25_mit_anderem_preis_als_die_folgephase_bindet_nicht():
    neu, bindung = binde_belege(
        [adapter(tarif_phasen=FOLGE)],
        [klick(tarif_phasen=[phase(1, 24, 19.95), phase(25, None, 59.95)])],
        geraet,
    )
    assert "beleg_id" not in neu[0] and bindung.unvergleichbar == 1


def test_gleiche_folgephase_im_bild_und_in_der_zeile_bindet_ohne_vermerk():
    neu, _ = binde_belege(
        [adapter(tarif_phasen=FOLGE)], [klick(tarif_phasen=FOLGE)], geraet
    )
    assert neu[0]["beleg_status"] == GEBUNDEN
    assert "beleg_ohne_preis_ab" not in neu[0]


def test_nur_die_offene_folgephase_darf_im_bild_fehlen():
    """Eine endliche Phase, die das Bild nicht zeigt (Monate 13 bis 24), ist keine
    Folgephase: unvergleichbar, auch wenn danach noch eine offene Phase kommt."""
    zeile = adapter(tarif_phasen=[phase(1, 24, 19.95), phase(25, None, 31.95)])
    neu, bindung = binde_belege(
        [zeile], [klick(tarif_phasen=[phase(1, 12, 19.95)])], geraet
    )
    assert "beleg_id" not in neu[0] and bindung.unvergleichbar == 1


def test_zeile_ohne_phasen_oder_bild_ohne_phasen_bleibt_unvergleichbar():
    neu, _ = binde_belege([adapter(tarif_phasen=[])], [klick()], geraet)
    assert "beleg_id" not in neu[0]
    neu, _ = binde_belege(
        [adapter(tarif_phasen=FOLGE)], [klick(tarif_phasen=[])], geraet
    )
    assert "beleg_id" not in neu[0]


@pytest.mark.parametrize(
    ("feld", "wert"), [("geraet_monatsrate", 34.5), ("tarif_monatlich", 21.45)]
)
def test_andere_preisfelder_gelten_unveraendert_mit_folgephase(feld, wert):
    neu, bindung = binde_belege(
        [adapter(tarif_phasen=FOLGE)], [klick(**{feld: wert})], geraet
    )
    assert neu[0]["beleg_status"] == ABWEICHEND and bindung.felder == {feld: 1}


def test_der_vermerk_erreicht_den_bestand_und_faellt_am_folgetag_weg(tmp_path):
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
    zeile = adapter(tarif_slug="", tarif_phasen=FOLGE)
    neu, _ = binde_belege([zeile], [klick()], geraet)
    db = TcoDB(tmp_path / "tco.json", tmp_path / "historie.jsonl")
    db.upsert_buendel(aus_rohsaetzen(neu, bestand, "2026-11-22").buendel, "2026-11-22")
    (satz,) = db.buendel()
    assert satz["beleg_status"] == GEBUNDEN and satz["beleg_ohne_preis_ab"] == 25
    ohne = aus_rohsaetzen([zeile], bestand, "2026-11-23").buendel
    db.upsert_buendel(ohne, "2026-11-23")
    (satz,) = db.buendel()
    assert "beleg_ohne_preis_ab" not in satz and "beleg_id" not in satz


def test_die_zuordnungszeile_nennt_den_fehlenden_preis():
    katalog = index.lade_katalog(index.lese_wurzel())
    mit = {**index.vodafone(index.SKU, 5, GEBUNDEN), "beleg_ohne_preis_ab": 25}
    ohne = index.vodafone(index.FARBE, 5, GEBUNDEN)
    bilder = {(index.MODELL, "vodafone"): [index.bild("vodafone", 5)]}
    idx, _ = indexbau.baue_index([mit, ohne], bilder, katalog)
    fuer = zeilen.zeilenbeleg_fuer(idx)
    assert (
        "Preis ab Monat 25 nicht im Bild (Vodafone-Daten)"
        in fuer(index.karte(mit))["hinweis"]
    )
    farbe = fuer(index.karte(ohne))["hinweis"]
    assert "Monat" not in farbe and "Farbe nicht erfasst" in farbe
