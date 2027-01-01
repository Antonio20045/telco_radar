"""Ruhiges Tempo im Klick-Tageslauf: fester Abstand zwischen zwei Seiten.

``seitenabstand_sekunden`` aus ``config/klick_tageslauf.yaml`` (Telekom 60 s) wartet
der Tageslauf zwischen zwei besuchten Seiten ab, nie vor der ersten und nie für eine
Seite, die er nicht mehr besucht. Uhr und Schlaf sind Attrappen; kein Browser, kein
Netz. Jede Seite trägt in der Ergebnisdatei ``http_status`` und ``sperre``.
"""

from __future__ import annotations

import pytest
from bestand_pfad import kachel_wurzel

from telco_radar.collect.geraete.klickziele import TAGESDATEI, lade_ziele

MINUTE = 60.0


@pytest.fixture(scope="module")
def telekom():
    alle = lade_ziele(kachel_wurzel(), TAGESDATEI, hoechste=None)
    return {z.schluessel: z for z in alle}["telekom"]


def test_telekom_hat_eine_minute_seitenabstand(telekom):
    assert telekom.seitenabstand_sekunden == MINUTE
