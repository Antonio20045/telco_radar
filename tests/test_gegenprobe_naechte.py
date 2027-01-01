"""Gegenprobe über mehrere Nächte (dritte Prüfung zu PR 200, Testhilfe
``gegenprobe_nacht``): Dauerfehler dürfen prüfbare Bündel nie aus dem 7-Tage-Fenster
drängen, gleich ob neu, im ersten Lauf oder früher einmal gut. Vorher schaltete eine
Fehlerserie Seiten ohne gute Prüfung ab (``NUR_BEKANNT``) und nach einer zweiten den
Anbieter. Seitdem: verdächtig ist nur, wessen letzter Versuch scheiterte, davon
höchstens ``VERDAECHTIG_JE_NACHT`` je Nacht; nie versuchte Seiten laufen immer.
"""

from __future__ import annotations

from gegenprobe_nacht import satz, tag

from telco_radar import gegenprobe_bilanz as bz
from telco_radar import gegenprobe_fenster as gf

START = "2026-11-22"


def test_ohne_first_seen_gilt_buendel_nicht_jede_nacht_als_neu():
    s = satz(1)
    del s["first_seen"]
    faellig = []
    for i in range(10):
        d = tag(START, i)
        s["abgerufen_am"] = d
        wahl = gf.kandidaten(d, [s], bz.gesamt_von, gf.Gegenproben([]), [])
        faellig.append(wahl[0].faellig)
    assert all(faellig)
    assert gf.ohne_erste_anzeige(s)
