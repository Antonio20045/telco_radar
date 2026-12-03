"""Tests, die den Zustand VOR den Sperren der Produktseite nachstellen.

Mobil M und L (ausgeblendet seit 21.11.2026) und XS/S mit 36 Raten (nicht verkauft,
`vodafone_angebot`) fallen aus jedem Lauf. Tests, die eine Preisphase, eine Rechnung
oder einen Schlüssel an genau diesen Angeboten messen (Stand 07.10.2026, als sie
verkauft wurden), heben die Sperren hier auf; die Sperren selbst prüft
`test_vodafone_36_raten_young_2311`.
"""

from __future__ import annotations

from telco_radar.collect.geraete import vodafone_raten, vodafone_sicht


def ohne_sperren(monkeypatch) -> None:
    monkeypatch.setattr(vodafone_raten, "KEINE_36_RATEN_GROESSEN", ())
    monkeypatch.setattr(vodafone_sicht, "ZULETZT_AUSGEBLENDET", frozenset())
