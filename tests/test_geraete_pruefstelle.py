"""Die Prüfstelle im Gerätelauf: jeder Bündelsatz bekommt sein Feld ``pruefung``.

Datenkonzept Geräteradar, Schritt 7. ``vermerke`` prüft den ganzen Bestand vor
``TcoDB.save``; gemessen am Bestand vom 2026-10-03 (Kopie, der Schnappschuss bleibt
unberührt) mit eigenem Orakel für die Regeln 10 und 16 aus den Rohsätzen und der
Frische-Definition der Seite. Scheitert die Prüfung, auch an einer Regel mit
unerwartetem Fehler, steht ``unbekannt`` mit dem Fehler in jedem Satz und in den
Kennzahlen. Der Vermerk je Satz ist kurz: der gespeicherte Bestand wächst um weniger als
``ZUWACHS_HOECHSTENS`` Bytes. Fester Bezugstag, nie das heutige Datum.
"""

from __future__ import annotations


from telco_radar.analyze.geraete_pruefstatus import (
    UNBEKANNT,
    Vermerk,
    lies_vermerk,
)


def test_vermerk_hin_und_zurueck():
    for vermerk in (
        Vermerk("gueltig"),
        Vermerk("quarantaene", (3, 5)),
        Vermerk("veraltet", (16,)),
        Vermerk(UNBEKANNT, fehler="RuntimeError: kaputt"),
    ):
        assert lies_vermerk(vermerk.als_text()) == vermerk
    assert lies_vermerk(None) == Vermerk(None), "nie geprüft"
    assert lies_vermerk("gueltig drei").status == UNBEKANNT, "unlesbar ist unbekannt"
    assert lies_vermerk({"status": "gueltig"}).status == UNBEKANNT
