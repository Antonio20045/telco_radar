"""Ausgelistete Telekom-Geräte: wann eine Seite ohne Kanarienwert ``leer`` heißt.

Ohne Browser und Netz: ``Bedienung.pruefe_kanarie`` läuft mit einer Seite, die nur eine
Adresse hat, auf der echten Karte aus ``config/klickkarten``. Der Kanarienwert fehlt auf
jeder Seite (der Leser nennt ein anderes Modell, wie die Markenübersicht der Telekom
vom 02.11.2026). ``leer`` gilt nur bei Umleitung, genauem Telekom-Host und dem Pfad
``/shop/geraete/smartphones/<marke>``; die Query zählt nicht. Die zwei Prüferfälle
(Fehlerseite mit Pfad im Query, fremder Host) und ihre Gegenproben stehen hier.
"""

from __future__ import annotations


from telco_radar.collect.geraete.klickbedienung import (
    ist_ausgelistet,
)
from telco_radar.collect.geraete.klickkarte import Kanarie

TELEKOM = "https://www.telekom.de"
ANGEFORDERT = (
    f"{TELEKOM}/shop/geraet/motorola/edge-60-neo/schwarz-256-gb?tariffId=MF_17791"
)
UEBERSICHT = f"{TELEKOM}/shop/geraete/smartphones/motorola"


def test_ist_ausgelistet_ohne_regel_ist_falsch():
    kanarie = Kanarie(selektor="#k", enthaelt="x")
    assert not ist_ausgelistet(kanarie, ANGEFORDERT, UEBERSICHT)
