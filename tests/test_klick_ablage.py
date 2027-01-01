"""Ablage der Klick-Ergebnisse unter ``data/state/klick`` (``analyze.klick_ablage``).

Alles in ``tmp_path``; die Ergebnisdateien tragen echte Lesungen
(``tests/klickergebnisse.py``). Abgelegt wird jede Datei. Den Lesestand der Rotation
führt jede Datei fort, auch eine leere; eine an der Zeitgrenze abgeschnittene Seite
zählt nicht als gelesen. Varianten führt der Lesestand nicht: Vorrang steht im Bestand.
"""

from __future__ import annotations


from telco_radar.collect.geraete.klickergebnis import (
    STAND_DATEI,
    lies_stand,
)


def test_versuchsstand_fehlt_in_alter_standdatei_ohne_fehler(tmp_path):
    """Ein Stand vor dieser Änderung hat keinen Schlüssel ``versucht``."""
    datei = tmp_path / STAND_DATEI
    datei.write_text('{"format": 1, "seiten": {"o2": {"a": "2026-09-01"}}}')

    assert lies_stand(datei)["versucht"] == {}
