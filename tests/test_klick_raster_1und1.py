"""1&1-Geräteraster je Tarif im Klick-Crawler: Lesart, Einstiege und Tarifname.

Fixtures ``einsundeins_tarifraster_*_2026-09-29.html.gz`` sind die sieben Raster vom
29.09.2026, gekürzt auf den Ausschnitt mit allen 43 Kacheln (Herkunft in
``tests/fixtures/geraete/_herkunft.json``).
"""

from __future__ import annotations


from bestand_pfad import lese_wurzel
from test_klick_anschluss_1und1 import DETAILS

from telco_radar.collect.geraete.klickziele import TAGESDATEI, lade_ziele
from telco_radar.geraete_config import lade_quellen

RASTER = (
    "https://mobile.1und1.de/smartphones-all-net-flat-s",
    "https://mobile.1und1.de/smartphones-all-net-flat-m",
    "https://mobile.1und1.de/smartphones-all-net-flat-l",
    "https://mobile.1und1.de/smartphones-unlimited-s",
    "https://mobile.1und1.de/smartphones-unlimited-m",
    "https://mobile.1und1.de/smartphones-unlimited-l",
    "https://mobile.1und1.de/smartphones-unlimited-xl",
)


def test_tagesdatei_und_quellen_nennen_details_und_geraeteuebersicht():
    """Seit 20.11.2026 liest jede Produktseite alle Tarife selbst (Tarifauswahl); die
    Raster lesen sich nicht mehr und stehen weder in der Tagesdatei noch in den
    Quellen, dafür die Geräteübersicht (Seitenquelle). Der Gerätelauf hat für 1&1
    keinen Einstieg mehr."""
    wurzel = lese_wurzel()
    ziele = lade_ziele(wurzel, TAGESDATEI, hoechste=None)
    (einsundeins,) = [z for z in ziele if z.schluessel == "1und1"]
    anbieter = lade_quellen(wurzel).nach_name("1&1")
    klick = [e.url for e in anbieter.klick_einstiege if e.kind == "klick"]

    uebersicht = ("https://mobile.1und1.de/smartphones",)
    assert einsundeins.uebersichten == uebersicht + DETAILS
    assert tuple(klick) == DETAILS + uebersicht
    assert not set(RASTER) & {*einsundeins.uebersichten, *klick}
    assert [e.kind for e in anbieter.einstiege] == []
