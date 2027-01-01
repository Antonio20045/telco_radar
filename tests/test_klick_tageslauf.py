"""Klick-Tageslauf je Anbieter (``collect.geraete.klicktageslauf``), ohne Browser.

Die Seiten sind die echten aus ``config/klick_tageslauf.yaml``, die o2-Seiten die bis
21.11.2026 dort gelaufenen (``O2_TAGESLAUF``, o2 misst seitdem nur der Adapter); der
Crawler ist
gefälscht und liefert je Seite einen vorbereiteten Klicklauf, die Uhr ist eine Zahl,
die nur der Crawler weiterstellt. Erfasste Werte stammen aus der echten
o2-Lesung (``tests/klickergebnisse.py``). Geprüft: Rotation (nie gelesen zuerst, dann
die älteste), Zeitbudget gegen die Restzeit des Jobs, Abbruch nach Bot-Schutz und der
Weg der Ergebnisdatei bis zu den Rohsätzen.
"""

from __future__ import annotations

import re

import pytest
from bestand_pfad import kachel_wurzel, lese_wurzel
from klickergebnisse import WURZEL

from telco_radar.collect.geraete.klickkarte import lade_klickkarte
from telco_radar.collect.geraete.klickziele import (
    TAGESDATEI,
    ErkundungszielFehler,
    lade_ziele,
)


@pytest.fixture(scope="module")
def ziele():
    alle = lade_ziele(kachel_wurzel(), TAGESDATEI, hoechste=None)
    return {z.schluessel: z for z in alle}


@pytest.fixture(scope="module")
def karte():
    return lade_klickkarte(WURZEL / "config" / "klickkarten" / "o2.yaml")


def test_tagesdatei_hat_alle_anbieter_mit_karte_und_keine_seitengrenze(ziele):
    assert list(ziele) == [
        "vodafone",
        "vodafone-2",
        "vodafone-3",
        "1und1",
        "1und1-2",
        "telekom",
        "telekom-2",
        "telekom-3",
        "telekom-4",
        "telekom-5",
        "telekom-6",
        "telekom-7",
        "telekom-8",
        "telekom-9",
        "telekom-10",
        "telekom-11",
        "telekom-12",
        "telekom-13",
        "telekom-14",
    ]
    for ziel in ziele.values():
        karte = WURZEL / "config" / "klickkarten" / f"{ziel.kartenschluessel}.yaml"
        assert karte.is_file()
    assert not [z for z in ziele.values() if z.name in ("o2", "congstar")]
    telekom = _seiten_von(ziele, "Telekom")
    assert len(telekom) == len(set(telekom)) == 238
    vodafone = _seiten_von(ziele, "Vodafone")
    assert len(vodafone) == len(set(vodafone)) == 42
    with pytest.raises(ErkundungszielFehler, match="höchstens 2"):
        lade_ziele(lese_wurzel(), TAGESDATEI)


def _seiten_von(ziele, name):
    return [s.adresse for z in ziele.values() if z.name == name for s in z.seiten]


def test_telekom_und_vodafone_verteilt_auf_jobs_mit_einer_karte(ziele):
    """Antonio 11.10.2026: alle Geräte jeden Tag; jeder Job hat eigene Seiten, alle
    eine Karte. Vodafone 5–9 min je Seite: höchstens 15. Telekom 200–250 s je Seite
    samt Minute Abstand (Tageslauf 11.10.2026, 41 Seiten), dazu im ersten Job rund
    20 min Übersichten: höchstens 30 Seiten in 10 270 s."""
    for name, karte, jobs, hoechstens in (
        ("Telekom", "telekom", 14, 30),
        ("Vodafone", "vodafone", 3, 15),
    ):
        teile = [z for z in ziele.values() if z.name == name]
        assert len(teile) == jobs
        assert {z.kartenschluessel for z in teile} == {karte}
        assert max(len(z.seiten) for z in teile) <= hoechstens
    assert [
        z.schluessel for z in ziele.values() if z.uebersichten and z.name == "Telekom"
    ] == ["telekom"]


TARIFE = {"MF_17779", "MF_17785", "MF_17791", "MF_17797", "MF_17803"}


def test_telekom_jedes_geraet_je_tarif_eine_seite(ziele):
    """Preisprüfung 11.10.2026: iPhone Air nur in M mit 12 und 24 Raten, weil die
    Telekom-Seite nur den Tarif ihrer Adresse zeigt und nur das 17 Pro alle fünf
    Tarifseiten hatte. Jetzt je Gerät und Tarif genau eine Seite, seit 20.11.2026 aus
    den Kacheln der fünf Übersichten (51 Geräte im Katalog, 40 in allen fünf)."""
    paare = [
        (s.geraet, re.search(r"tariffId=(MF_\d+)", s.adresse)[1])
        for z in ziele.values()
        if z.name == "Telekom"
        for s in z.seiten
    ]
    assert len(paare) == len(set(paare))
    je_geraet: dict[str, set[str]] = {}
    for geraet, tarif in paare:
        je_geraet.setdefault(geraet, set()).add(tarif)
    for geraet in ("apple-iphone-air", "apple-iphone-17-pro", "samsung-galaxy-s26"):
        assert je_geraet[geraet] == TARIFE
    assert len(je_geraet) == 51
    assert sum(len(t) == 5 for t in je_geraet.values()) == 40
