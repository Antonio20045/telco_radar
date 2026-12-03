"""„Nicht im Angebot“ bei Vodafone nur belegt und nur für Kaufbares (24.11.2026).

Prüfer #243: (1) Der Lauf setzte ``ANGEBOT_VOLLSTAENDIG`` auch, wenn die Produktseite
nicht gelesen war (Sichtbarkeit der Tarife unbekannt): nicht gelesen ist nicht „nicht im
Angebot“. (2) Mobil XS und S mit 36 Raten gab es nie (``vodafone_36_raten``); die 157
Zeilen je Tarif vom 24.11. standen trotzdem als „nicht im Angebot seit 24.11.“ da.
Die Sätze unter ``fixtures/belegquote_2411/vodafone_saetze.json`` sind echte Zeilen aus
``data/state/geraete_tco.json`` vom 24.11.2026, unverändert.
"""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

from telco_radar import angebot_ende
from telco_radar.collect.geraete.vodafone_sicht import Lesung, vermerke
from telco_radar.report import geraete_zeitreihe_uebertrag as uebertrag
from telco_radar.vodafone_angebot import nie_kaufbar

SAETZE = json.loads(
    (
        Path(__file__).parent / "fixtures" / "belegquote_2411" / "vodafone_saetze.json"
    ).read_text("utf-8")
)
TAG = "2026-11-24"


def _satz(tarif: str, raten: int, flag: str | None) -> dict:
    return next(
        s
        for s in SAETZE
        if s["tarif_name"] == tarif
        and s["laufzeit_monate"] == raten
        and s.get("nicht_mehr_im_angebot_am") == flag
    )


def test_mobil_xs_und_s_mit_36_raten_sind_nie_kaufbar_der_rest_schon():
    assert nie_kaufbar(_satz("Mobil XS", 36, TAG))
    assert nie_kaufbar(_satz("Mobil S", 36, TAG))
    assert not nie_kaufbar(_satz("Mobil M", 36, "2026-11-22"))
    assert not nie_kaufbar(_satz("Mobil XS", 24, None))
    assert not nie_kaufbar({**_satz("Mobil XS", 36, TAG), "anbieter": "o2"})


def test_nie_kaufbares_steht_im_verlauf_nicht_als_nicht_im_angebot():
    """Gegenprobe: ein echtes „nicht im Angebot“ (Mobil M, 22.11.) bleibt stehen."""
    for tarif, raten, flag, erwartet in (
        ("Mobil XS", 36, TAG, {}),
        ("Mobil S", 36, TAG, {}),
        ("Mobil M", 36, "2026-11-22", {"Vodafone": "2026-11-22"}),
    ):
        satz = _satz(tarif, raten, flag)
        messung = {"nicht_mehr_im_angebot": True, "stand": satz}
        letzte = satz["abgerufen_am"]
        serien = {"Vodafone": [(letzte, 1000.0)]}
        mess = {"Vodafone": {letzte: messung}}
        assert uebertrag.nicht_im_angebot_seit(mess, serien) == erwartet, tarif


def _antworten() -> SimpleNamespace:
    return SimpleNamespace(vollstaendig={"1": ["a"]}, junge={}, young_gelesen={"1"})


def _lesung(ausgeblendet, young) -> Lesung:
    return Lesung(ausgeblendet, young, frozenset(), True)


def test_ohne_gelesene_seite_gilt_das_geraet_nie_als_vollstaendig_gelesen():
    saetze = [{"tarif_name": "Mobil M"}]
    for ausgeblendet, young in (
        (None, frozenset()),
        (frozenset(), None),
        (None, None),
    ):
        roh = vermerke(saetze, _antworten(), "1", _lesung(ausgeblendet, young))
        assert not any(r.get(angebot_ende.ANGEBOT_VOLLSTAENDIG) for r in roh)
    gelesen = vermerke(saetze, _antworten(), "1", _lesung(frozenset(), frozenset()))
    assert all(r.get(angebot_ende.ANGEBOT_VOLLSTAENDIG) is True for r in gelesen)
