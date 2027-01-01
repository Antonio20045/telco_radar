"""Gelesene Seiten eines gestörten Klick-Laufs kommen in den Gerätelauf (Pitch 1,
Schnitt 3).

Eine Telekom-Ergebnisdatei mit Laufstatus „gestoert“: die erste Seite ist gelesen
(MagentaMobil M, 36 Raten, Anzahlung 199 €, Rate 30,80 €), die zweite endet mit HTTP
202 und trägt selbst eine erfasste Kombination (Anzahlung 458,15 €), die dritte wurde
nicht besucht. Verwendet werden nur die Rohsätze der gelesenen Seite. Gegenprobe:
eine Datei nur mit der gestörten Seite liefert nichts. Der Erfassungsgrund bleibt für
den Anbieter, erscheint aber nur bei Modellen ohne Karte dieses Anbieters.
"""

from __future__ import annotations


from telco_radar.analyze.klick_erfassung import ohne_karte


def test_grund_nur_ohne_karte_des_anbieters():
    gruende = {"Telekom": "Telekom nicht erfasst: …", "o2": "o2 nicht erfasst: …"}
    karten = [
        {"anbieter": "Telekom", "gesamt": 1500.0},
        {"anbieter": "o2", "gesamt": None, "leer_grund": "kein Bündel erhoben"},
    ]

    assert ohne_karte(gruende, karten) == {"o2": "o2 nicht erfasst: …"}
    assert ohne_karte(gruende, []) == gruende
