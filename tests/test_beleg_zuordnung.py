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

from telco_radar.beleg_folgen import lies_folgen
from telco_radar.collect.geraete.klickbeleg import baue_beleg
from telco_radar.collect.geraete.klickbildfolge import (
    ANSICHT_LAENGE,
    Folgebild,
)
from telco_radar.collect.geraete.klickergebnis import kombination_als_daten
from telco_radar.collect.geraete.klicklauf import ERFASST, Kombiergebnis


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
