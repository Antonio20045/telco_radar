"""Jeder Preisabruf hält die Regeln des Shops ein und nennt sich ehrlich."""

from datetime import UTC, datetime
from types import SimpleNamespace

import pytest

from telco_radar.collect.geraete import GeraeteAbrufFehler
from telco_radar.geraete_abruf import hole_fuer_anbieter

SEITE = "https://shop.test/handys"
GESPERRT = "https://shop.test/intern/preise"


def _shop(robots: str, stunde: int = 3, kennung: str = ""):
    """Ein nachgebauter Shop: der Abruf des Radars und was wirklich hinausging."""
    abgerufen = {}

    def netz(url, user_agent=None):
        abgerufen[url] = user_agent
        return (200, robots if url.endswith("/robots.txt") else "Preise")

    hole = hole_fuer_anbieter(
        netz,
        SimpleNamespace(user_agent=kennung, rate_limit_sekunden=0),
        lambda: datetime(2026, 8, 11, stunde, tzinfo=UTC),
    )
    return hole, abgerufen


def test_eine_gesperrte_adresse_wird_nie_abgerufen():
    hole, abgerufen = _shop("User-agent: *\nDisallow: /intern\n")

    assert hole(SEITE) == (200, "Preise")
    with pytest.raises(GeraeteAbrufFehler, match=r"robots\.txt"):
        hole(GESPERRT)
    assert GESPERRT not in abgerufen


@pytest.mark.parametrize(("stunde", "offen"), [(3, True), (9, False)])
def test_abgerufen_wird_nur_in_der_besuchszeit_des_shops(stunde, offen):
    hole, abgerufen = _shop("User-agent: *\nVisit-time: 0200-0800\n", stunde)

    if offen:
        hole(SEITE)
    else:
        with pytest.raises(GeraeteAbrufFehler, match="Besuchszeit"):
            hole(SEITE)
    assert (SEITE in abgerufen) is offen


def test_jeder_abruf_traegt_die_kennung_die_fuer_den_shop_eingetragen_ist():
    hole, abgerufen = _shop("User-agent: *\n", kennung="TelcoRadar/1.0")

    hole(SEITE)

    assert abgerufen == {
        "https://shop.test/robots.txt": "TelcoRadar/1.0",
        SEITE: "TelcoRadar/1.0",
    }
