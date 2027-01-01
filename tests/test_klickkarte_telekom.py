"""Klick-Karte Telekom gegen echte Daten der Klick-Erkundung vom 07.10.2026.

Ohne Browser: die Karte lädt, liest aus der mitgeschnittenen Antwort ``/v2/details``
(iPhone 17 Pro 512 GB, MagentaMobil M) je Laufzeit Rate, Anzahlung und Tarif, und
ihre Selektoren und Textmuster treffen das Inventar der Seite. Beide Fixtures sind
echte Daten (Herkunft in ``tests/fixtures/geraete/_herkunft.json``). ``RATEN_BEI_199``
nennt je Laufzeit die Rate des Plans mit 199 € Anzahlung (upfrontPrice RTK-…-<n>-1);
die Summen der Antwort (``totalPrices``) sind die Gegenprobe.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest


WURZEL = Path(__file__).resolve().parents[1]
FIXTURES = WURZEL / "tests" / "fixtures" / "geraete"
DETAILS = FIXTURES / "telekom_details_iphone17pro_512gb_20261007.json"


@pytest.fixture(scope="module")
def details():
    return json.loads(DETAILS.read_text(encoding="utf-8"))


def test_drei_anzahlungsstufen_je_laufzeit_ohne_platzhalter_mehrdeutig(details):
    """Gegenprobe: ohne die Anzahlung der Seite trifft die Laufzeit drei Pläne."""
    plaene = [
        p["installmentId"]
        for p in details["variants"][0]["prices"]
        if p["name"] == "upfrontPrice" and p["numberOfInstallment"] == "36"
    ]
    assert len(plaene) == 3
