"""Git-Historie der Klick-Läufe: eine Gesamtfrist, Hinweise auf der Seite (24.11.).

Prüfer #243: die Git-Aufrufe hatten je 60 s statt einer gemeinsamen Restzeit, und
ein Git-Fehler stand nur auf stderr. Jetzt teilen sich alle Aufrufe ``GESAMT_FRIST_S``;
läuft sie ab, entfällt nur die Ergänzung, und der Hinweis steht im Manifest und als
Ausfall „Belegbilder“ auf der Seite. Feste Tage, ein vorgetäuschtes Git, kein Netz.
"""

from __future__ import annotations

from datetime import date
from pathlib import Path

from telco_radar.beleg_manifest import (
    MANIFEST_NAME,
    baue_manifest,
    lies_manifest,
    schreibe,
)

HEUTE = date(2026, 11, 24)


def test_ohne_hinweis_kein_ausfall_und_kein_schluessel(tmp_path):
    schreibe(tmp_path / MANIFEST_NAME, baue_manifest({}, HEUTE))
    assert lies_manifest(tmp_path / MANIFEST_NAME).hinweise == ()
    assert "hinweise" not in Path(tmp_path / MANIFEST_NAME).read_text(encoding="utf-8")
