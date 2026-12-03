"""Zwei Werte des Namensschemas, die sich nie ändern dürfen.

Ein Ansichtsbogen nennt nur Breite und Höhe EINER Zelle und die Kennungen; die Zahl der
Spalten steht nicht im Namen, sie folgt aus Anzahl und Zellhöhe (``ansicht_spalten``).
Jede Änderung von ``ANSICHT_RASTER_HOEHE`` oder ``SPALTEN_MAX`` ließe die Namen aller
schon hochgeladenen Bögen (nichts wird gelöscht, ``beleg_regeln``) anders lesen: die
Streifen lägen an falschen Stellen, ein Streifen könnte das Bild einer anderen Position
zeigen. Fester Name statt Formel: der Test rechnet nichts nach.
"""

from __future__ import annotations

from datetime import date

from telco_radar.beleg_raster import ANSICHT_RASTER_HOEHE, SPALTEN_MAX, ansicht_spalten
from telco_radar.beleg_regeln import bogen_dateiname, zerlege_bogenname


def test_aenderung_liesse_alte_bogennamen_anders_lesen_raster_hoehe_und_spaltenmax():
    assert ANSICHT_RASTER_HOEHE == 16000
    assert SPALTEN_MAX == 4


def test_ein_alter_rasterbogenname_wird_wie_am_24_11_2026_gelesen():
    """Ein Name von heute, Zelle 800 x 1250, 20 Streifen: zwei Spalten, zehn Zeilen."""
    ids = [f"{n:06x}" for n in range(1, 21)]
    name = bogen_dateiname("g-1", "1-1", date(2026, 11, 23), 800, 1250, ids, "ansicht")
    gelesen = zerlege_bogenname(name)
    assert ansicht_spalten(20, 1250) == 2 == gelesen.spalten
    assert gelesen.ausschnitt(11) == {
        "x": 800,
        "y": 5 * 1250,
        "b": 800,
        "h": 1250,
        "bw": 1600,
        "bh": 12500,
    }
