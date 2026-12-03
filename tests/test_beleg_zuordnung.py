"""Die Kennung einer Ansicht und ihre Zuordnung zu Positionen (23.11.2026).

Gleiche Bilder einer Startseite liegen nur einmal im Ansichtsbogen; welche Position
welchen Streifen nutzt, steht im Klick-Ergebnis (``bildfolge[i].ansicht``). Weil das
Ergebnis im Repo nur den jüngsten Lauf trägt, sichert ``beleg_zuordnung`` die
Zuordnung je Tag. Feste Daten, ohne Netz und ohne Uhr.
"""

from __future__ import annotations

import json

import belegbau
from belegbau import ZEIT

from telco_radar.beleg_folgen import Folgeninfo, lies_folgen
from telco_radar.beleg_zuordnung import (
    ergaenze,
    lies_tage,
    schreibe_tage,
    zuordnung_je_tag,
)
from telco_radar.collect.geraete.klickbeleg import baue_beleg
from telco_radar.collect.geraete.klickbildfolge import (
    ANSICHT_LAENGE,
    Folgebild,
)
from telco_radar.collect.geraete.klickergebnis import kombination_als_daten
from telco_radar.collect.geraete.klicklauf import ERFASST, Kombiergebnis

K1, K2 = "a1" * 32, "b2" * 32
STREIFEN = {K1[:16]: {"geraet_speicher": "111111111111", "laufzeit": "222222222222"}}


def _ergebnis(datum: str, beleg_id: str, ansichten: dict[str, str]) -> dict:
    folge = [{"schritt": s, "text": "t", "ansicht": a} for s, a in ansichten.items()]
    beleg = {"beleg_id": beleg_id, "bildfolge": folge, "bildfolge_fehlt": []}
    return {"datum": datum, "seiten": [{"kombinationen": [{"beleg": beleg}]}]}


def test_zwei_positionen_mit_demselben_bild_haben_dieselbe_ansicht():
    """Die Kennung kommt aus dem Inhalt des Bilds: dasselbe Bild der Produktseite gibt
    bei jeder Position der Startseite dieselbe, ein anderes Bild eine andere."""
    folge = {"geraet_speicher": Folgebild("x", belegbau.png((10, 30, 30)))}
    anders = {"geraet_speicher": Folgebild("x", belegbau.png((90, 30, 30)))}
    erste = belegbau.paket(folge=folge).beleg
    zweite = belegbau.paket(folge=folge, screenshot_png=belegbau.png((1, 2, 3))).beleg
    dritte = belegbau.paket(folge=anders).beleg
    kennung = {b.schritt: b.ansicht for b in erste.bildfolge}
    assert len(kennung["geraet_speicher"]) == ANSICHT_LAENGE
    assert kennung["preis"] == "", "der Preisstreifen ist keine Ansicht"
    assert zweite.beleg_id != erste.beleg_id, "zwei Messungen"
    assert {b.schritt: b.ansicht for b in zweite.bildfolge} == kennung
    assert {b.schritt: b.ansicht for b in dritte.bildfolge} != kennung


def test_das_klick_ergebnis_traegt_die_ansicht_und_beleg_folgen_liest_sie():
    folge = {"geraet_speicher": Folgebild("x", belegbau.png((10, 30, 30)))}
    fertig, grund = baue_beleg(belegbau.quelle(folge=folge), belegbau.karte(), ZEIT)
    assert grund is None and fertig is not None
    daten = kombination_als_daten(
        Kombiergebnis(
            belegbau.quelle().variante,
            ERFASST,
            screenshot_png=belegbau.png(),
            beleg=fertig,
        )
    )
    eintraege = daten["beleg"]["bildfolge"]
    assert [e for e in eintraege if e["schritt"] == "preis"] == [
        {"schritt": "preis", "text": eintraege[-1]["text"]}
    ], "ohne Kennung beim Preisstreifen"
    gelesen = lies_folgen([{"seiten": [{"kombinationen": [daten]}]}])
    (info,) = gelesen.values()
    assert set(info.ansichten) == {"geraet_speicher"}
    assert info.ansichten["geraet_speicher"] == fertig.beleg.bildfolge[0].ansicht
    assert "png" not in json.dumps(daten).lower()


def test_die_zuordnung_wird_je_tag_gesichert_und_nie_ueberschrieben(tmp_path):
    """Ein zweiter Lauf am selben Tag ergänzt; was ein Lauf nicht mehr kennt, bleibt."""
    erster = zuordnung_je_tag([_ergebnis("2026-11-23", K1, STREIFEN[K1[:16]])])
    assert schreibe_tage(tmp_path, erster) == ["2026-11-23"]
    zweiter = zuordnung_je_tag([_ergebnis("2026-11-23", K2, {"tarif": "333333333333"})])
    assert schreibe_tage(tmp_path, zweiter) == ["2026-11-23"]
    assert schreibe_tage(tmp_path, zweiter) == [], "nichts Neues, keine Änderung"
    voll, fehler = lies_tage(tmp_path)
    assert fehler == [] and set(voll) == {K1[:16], K2[:16]}
    assert voll[K1[:16]] == STREIFEN[K1[:16]]


def test_eine_unlesbare_zuordnung_ist_ein_benannter_fehler_nicht_leer(tmp_path):
    schreibe_tage(tmp_path, zuordnung_je_tag([_ergebnis("2026-11-23", K1, {"a": "1"})]))
    (tmp_path / "2026-11-22.json").write_text("{kaputt", encoding="utf-8")
    voll, fehler = lies_tage(tmp_path)
    assert set(voll) == {K1[:16]}
    assert len(fehler) == 1 and fehler[0].startswith("2026-11-22.json")


def test_die_gesicherte_zuordnung_fuellt_nur_was_das_ergebnis_nicht_kennt():
    jetzt = {K1[:16]: Folgeninfo(texte={"tarif": "T"}, ansichten={"tarif": "9" * 12})}
    gesichert = {**STREIFEN, K2[:16]: {"tarif": "444444444444"}}
    voll = ergaenze(jetzt, gesichert)
    assert voll[K1[:16]].ansichten == {"tarif": "9" * 12}, "das Ergebnis geht vor"
    assert voll[K2[:16]].ansichten == {"tarif": "444444444444"}
    ohne = {K1[:16]: Folgeninfo(texte={"tarif": "T"})}
    gefuellt = ergaenze(ohne, STREIFEN)[K1[:16]]
    assert gefuellt.ansichten == STREIFEN[K1[:16]] and gefuellt.texte == {"tarif": "T"}
