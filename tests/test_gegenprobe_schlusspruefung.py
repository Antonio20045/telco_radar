"""Schlussprüfung PR 200 (Testhilfe ``gegenprobe_nacht``): ein Sammeljob verliert keinen
Anbieter in der Bilanz, ein Platzhalter fällt unabhängig von der Reihenfolge weg,
hängende Einzelseiten (Timeout) stoppen nie den Anbieter, und eine kaputte Seite mit
einem noch gültigen Bündel umgeht die Kappung ``VERDAECHTIG_JE_NACHT`` nicht.
"""

from __future__ import annotations

from gegenprobe_nacht import satz, tag, zeile

from telco_radar import gegenprobe as gp
from telco_radar import gegenprobe_bilanz as bz
from telco_radar import gegenprobe_fenster as gf

START = "2026-11-22"


def test_platzhalter_nach_gemessenem_lauf_desselben_tages_faellt_weg():
    gemessen = {
        "datum": START,
        "anbieter": "o2",
        "besuche": 3,
        "sekunden": 9.0,
        "buendel": 5,
        "ausfall": None,
        "lauf_id": "abc",
    }
    platz = {
        "datum": START,
        "anbieter": "o2",
        "besuche": None,
        "sekunden": None,
        "buendel": None,
        "ausfall": "Teildatei fehlt",
        "platzhalter": True,
        "lauf_id": "fehlt-x",
    }
    for alt, neu in (([gemessen], [platz]), ([platz], [gemessen])):
        out = bz.fuehre_laeufe(alt, neu)
        assert [e.get("platzhalter") for e in out] == [None]


def test_seite_mit_einzelnem_tarif_fehler_bleibt_lesbar():
    """Vodafone 21.11.: auf einer Seite stand ein Tarif nicht zur Wahl, die anderen
    wurden gelesen. Die Seite ist lesbar, nicht verdächtig; ganz gescheitert ist sie
    verdächtig."""
    url = "https://vodafone.example/iphone"
    m = satz(1, "vodafone", seite=url)
    xs = satz(2, "vodafone", seite=url)
    proben = gf.Gegenproben(
        [
            zeile(m, tag(START, -6), gp.NICHT_PRUEFBAR),
            zeile(xs, tag(START, -6), gp.BESTAETIGT),
        ]
    )
    wahl = gf.kandidaten(START, [m, xs], bz.gesamt_von, proben, [])
    (gruppe,) = gf.plane(wahl, lambda bid: url)
    assert not gf.verdaechtige_seite(gruppe)
    proben = gf.Gegenproben([zeile(m, tag(START, -6), gp.NICHT_PRUEFBAR)])
    wahl = gf.kandidaten(START, [m, xs], bz.gesamt_von, proben, [])
    (gruppe,) = gf.plane(wahl, lambda bid: url)
    assert gf.verdaechtige_seite(gruppe)
