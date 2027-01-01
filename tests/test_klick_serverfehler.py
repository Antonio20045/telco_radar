"""Serverfehler im Klick-Tageslauf: wiederholen statt den Anbieter anzuhalten.

Nachtlauf 21.11.2026 (Klick-Lauf 44840854026, Eintrag ``1und1``): die erste
Tarifdetail-Seite antwortete einmal mit HTTP 502; danach hieß jede weitere Seite
„nicht_besucht, nach Störung keine weitere Anfrage“ (7 Übersichten, 21 Produktseiten).
Ein 5xx ist kein Bot-Schutz (CLAUDE.md Regel 10). Erwartet: dieselbe Seite höchstens
zweimal neu nach wachsender Pause, danach die nächste Seite; 403 beendet den Anbieter
wie bisher sofort, ebenso drei Seiten in Folge mit Serverfehler. Crawler und
Übersichtsleser sind gefälscht und laufen wie im Betrieb durch die Wiederholung
(``klickwiederholung.Wiederholung``, in ``klicktageslauf.leser_im_browser`` gesetzt);
ihre Ergebnisse tragen die Störungsart, die ``klickwache.form`` aus dem Status der
Hauptseite bildet (wie ``klickcrawler``). Einordnung und Verdrahtung prüft ein echter
Browser gegen einen lokalen Server mit 502.
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from telco_radar.collect.geraete.klicklauf import (
    STOERUNG_SEITE,
)
from telco_radar.collect.geraete.klickwache import form

SERVERFEHLER = "serverfehler"
"""Der Wert von ``klicklauf.STOERUNG_SERVER`` (wörtlich, damit der Test gegen den
alten Stand fachlich rot ist, nicht am Import scheitert)."""


@pytest.mark.parametrize(
    ("status", "art"),
    [
        (500, SERVERFEHLER),
        (502, SERVERFEHLER),
        (503, SERVERFEHLER),
        (599, SERVERFEHLER),
        (404, STOERUNG_SEITE),
        (403, None),
        (429, None),
        (202, None),
    ],
)
def test_art_der_stoerung_nach_dem_status_der_hauptseite(status, art):
    assert form(SimpleNamespace(haupt_status=status)) == art
