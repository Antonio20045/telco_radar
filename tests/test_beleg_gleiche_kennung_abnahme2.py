"""Abnahme 24.11.2026 (b): gleiche Kennung heißt ein Screenshot, nicht zwei.

Der Vodafone-Punkt 24.11. (S26 256, XS, 24 Raten) trug dieselbe Bildfolge zweimal,
einmal als „früherer Lauf des Tages“: der Lauf 45365796335 hatte die Messung des Laufs
45313610566 ohne neue Aufnahme übernommen (gleiche ``beleg_id``, gleicher Zeitpunkt).
Die Zeile ist die echte Historienzeile des Tages (``tests/fixtures/geraete``).
"""

from __future__ import annotations

import json
from pathlib import Path

from telco_radar import beleg_bezug as bb
from telco_radar.report.geraete_verlauf_belege import VerlaufBelege, beleg_html

ECHT = Path(__file__).parent / "fixtures/geraete/historie_vodafone_s26_xs_24_2411.json"
FRUEH = "früherer Lauf des Tages"
MODELL = "samsung-galaxy-s26-256"


def _zeile() -> dict:
    return json.loads(ECHT.read_text(encoding="utf-8").splitlines()[0])


def _anderes_bild(zeile: dict) -> dict:
    """Der frühere Lauf hat ein anderes Bild aufgenommen (andere Kennung und Zeit)."""
    (alt,) = zeile["tages_belege"]
    zeile["tages_belege"] = [
        {**alt, "beleg_id": "f" * 64, "abgerufen_um": "2026-11-23T20:00:00Z"}
    ]
    return zeile


def test_die_echte_zeile_traegt_dasselbe_bild_zweimal():
    zeile = _zeile()
    (alt,) = zeile["tages_belege"]
    assert alt["beleg_id"] == zeile["beleg_id"] and alt["lauf_id"] != zeile["lauf_id"]


def test_gleiche_kennung_ist_ein_bezug():
    bezuege = bb.tages_bezuege(_zeile())
    assert [b["beleg_id"] for b in bezuege] == [_zeile()["beleg_id"]]
    assert bezuege[0]["lauf_id"] == _zeile()["lauf_id"]


def test_gegenprobe_andere_kennung_bleiben_zwei_bezuege():
    bezuege = bb.tages_bezuege(_anderes_bild(_zeile()))
    assert len(bezuege) == 2 and bezuege[-1]["beleg_id"] == _zeile()["beleg_id"]


def _punkt(zeile: dict) -> str:
    messung = {"satz": {**zeile, "id": zeile["id"], "datum": zeile["datum"]}}
    return beleg_html(MODELL, "Vodafone", messung, None, VerlaufBelege())


def test_der_verlaufspunkt_zeigt_ihn_einmal_und_ohne_fruehen_lauf():
    html = _punkt(_zeile())
    assert html.count("<li class='gr-zr-rscreen'>") == 1 and FRUEH not in html


def test_gegenprobe_anderes_bild_steht_als_frueherer_lauf_da():
    html = _punkt(_anderes_bild(_zeile()))
    assert html.count("<li class='gr-zr-rscreen'>") == 2 and html.count(FRUEH) == 1


def test_zusammenfuehren_haengt_dasselbe_bild_nicht_als_frueheren_lauf_an():
    alt = {k: v for k, v in _zeile().items() if k != "tages_belege"}
    neu = {**alt, "lauf_id": "45365796335-1"}
    alt["lauf_id"] = "45313610566-1"
    assert "tages_belege" not in bb.fuehre_zusammen(alt, neu)


def test_gegenprobe_zusammenfuehren_behaelt_ein_anderes_bild():
    alt = {k: v for k, v in _zeile().items() if k != "tages_belege"}
    neu = {**alt, "beleg_id": "f" * 64, "lauf_id": "45365796335-2"}
    (frueher,) = bb.fuehre_zusammen(alt, neu)["tages_belege"]
    assert frueher["beleg_id"] == alt["beleg_id"]
