"""Abnahme 24.11.2026 (d): „zuletzt“ in der Legende nur bei einer Reihe, die vor dem
jüngsten Messtag endet. Telekom, o2 und Saturn trugen es mit Messpunkt vom selben Tag.
Feste Daten, nie das heutige Datum."""

from __future__ import annotations

import re

import test_geraete_zahlenfehler as zf

from telco_radar.report import geraete_zeitreihe
from telco_radar.report.geraete_zeitreihe_legende import legende_html

JUENGST = "2026-11-24"
SERIEN = {
    "Telekom": [("2026-11-18", 2100.0), (JUENGST, 2181.0)],
    "o2": [("2026-11-18", 1900.0), ("2026-11-20", 1950.0)],
}


def _eintraege(html: str) -> dict[str, str]:
    """Name -> Wortlaut seiner Zahl („zuletzt 1.950 €“ oder „2.181 €“)."""
    return dict(
        re.findall(
            r"</i>([^<]+?) <span class='gr-zr-leg-wert'[^>]*>([^<]+)</span>", html
        )
    )


def test_reihe_bis_zum_juengsten_tag_nennt_den_preis_ohne_zuletzt():
    assert _eintraege(legende_html(SERIEN, lauftage=()))["Telekom"] == "2.181 €"


def test_gegenprobe_reihe_die_davor_endet_traegt_zuletzt():
    assert _eintraege(legende_html(SERIEN, lauftage=()))["o2"] == "zuletzt 1.950 €"


def test_ein_lauftag_nach_allen_reihen_macht_jede_zu_einer_die_davor_endet():
    """Der jüngste Tag kommt aus Reihen und Lauftagen, wie die X-Achse."""
    e = _eintraege(legende_html(SERIEN, lauftage=("2026-11-25",)))
    assert e == {"Telekom": "zuletzt 2.181 €", "o2": "zuletzt 1.950 €"}


def test_ohne_lauftage_bleibt_es_wie_bisher():
    e = _eintraege(legende_html(SERIEN))
    assert e == {"Telekom": "zuletzt 2.181 €", "o2": "zuletzt 1.950 €"}


def test_leere_legende_bricht_nicht():
    assert legende_html({}, lauftage=()) == ""


def test_im_paar_traegt_nur_die_reihe_vor_dem_juengsten_tag_zuletzt(tmp_path):
    neu = "buendel--congstar--sku-neu--tarif-x--24"
    alt = "buendel--vodafone--sku-neu--tarif-x--24"
    state, tco = zf._state(
        tmp_path,
        [
            zf._buendel(neu, "sku-neu", 40.0),
            zf._buendel(alt, "sku-neu", 40.0, anbieter="Vodafone"),
        ],
        [
            zf._zeile(neu, "2026-10-01", 40.0),
            zf._zeile(alt, "2026-10-01", 40.0),
            zf._zeile(neu, zf.HEUTE, 40.0),
        ],
        [zf._karte("sku-neu", gesamt=1440.0)],
    )
    a = geraete_zeitreihe.aufbereiten(state, tco, heute=zf.HEUTE)
    legende = zf._paar(a)["legende_html"]
    e = _eintraege(legende)
    assert e["congstar"] == "1.440 €", legende
    assert e["Vodafone"].startswith("zuletzt "), legende
