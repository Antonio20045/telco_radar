"""Telekom-Übersicht über alle Seiten, ohne Warten auf ``load`` (Pitch 4, Schnitt 3).

``klickuebersicht.lies_uebersicht`` folgt dem gelesenen Folgelink der Übersicht
(``<link rel="next">``, sonst „Weitere Geräte anzeigen“), aufgelöst gegen die
Seitenadresse, nur auf demselben Host, nur mit robots.txt-Erlaubnis und höchstens
``HOECHSTE_SEITEN`` Seiten; zusammengesetzt wird keine Adresse. ``vollstaendig`` ist
wahr nur, wenn die letzte gelesene Seite keinen Folgelink trägt. Gelesen wird, sobald
``window.__INITIAL_STATE__`` steht, auch wenn ein langsames Skript ``load`` aufhält.
Seite 1 ist die gespeicherte echte Übersicht
``tests/fixtures/geraete/telekom_kategorie_buendel_magentamobil_s.html.gz``
(MagentaMobil S, 08.09.2026) mit ihrem eigenen Folgelink, ausgeliefert auf 127.0.0.1;
fremde Hosts sperrt robots.txt, es geht nichts ins Netz. Gelesen wird mit der Lesart
des serverseitigen Zustands (``ZUSTAND``); die Telekom liest seit Oktober 2026 die
Datenantwort und blättert in der Seite (``test_klick_uebersicht_liste``).
"""

from __future__ import annotations


from bestand_pfad import kachel_wurzel

from telco_radar.collect.geraete.klickziele import TAGESDATEI, lade_ziele

TARIFE = ("MF_17791", "MF_17779", "MF_17785", "MF_17797", "MF_17803")


def test_tagesdatei_nennt_alle_fuenf_tarife_und_die_vier_young_tarife_wortlich():
    ziele = lade_ziele(kachel_wurzel(), TAGESDATEI, hoechste=None)
    telekom = next(z for z in ziele if z.schluessel == "telekom")
    basis = "https://www.telekom.de/shop/geraete/smartphones?tariffId="
    young = ("MF_17743", "MF_17737", "MF_17731", "MF_17749")
    erwartet = [basis + t for t in TARIFE]
    erwartet += [f"{basis}{t}&tariffCategoryId=page-1679" for t in young]
    assert telekom.uebersichten == tuple(erwartet)
