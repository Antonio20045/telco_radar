"""Prüferbefunde zu PR #236 (bedingte Vorteile): Vodafone-Boni an der angezeigten
Zeile (``fuehre_zusammen``) und ein Ende ohne Jahr. Kein Netz, keine Uhr.

Der Telekom-Befund (Etikett „statt 30 GB“ steht nur auf smartphone-tarife, das der
Lauf nicht liest) ist in ``test_bedingte_vorteile.py`` gegen gespeichertes DOM der
Lauf-Quelle gedeckt: das Aktionsvolumen wird nicht gelesen, nichts geraten.
"""

from __future__ import annotations

from telco_radar.collect.geraete import klickaktion
from telco_radar.tco_model import Aktion

VODAFONE_URL = "https://www.vodafone.de/privat/handys/samsung-galaxy-s26.html"
VODAFONE_KARTE = (
    "Nur bis 30. November Mindestens 400 € für Dein altes Handy Verkauf Dein "
    "Smartphone. Und sicher Dir 240 € Tauschbonus + 160 € Zusatzbonus – "
    "zusätzlich zum Restwert. Das gilt nicht für Tarife mit Selbständigen-Vorteil. "
    "4 Mehr Infos zur Aktion"
)


def test_vodafone_ende_ohne_jahr_wird_nach_ablauf_nicht_ins_folgejahr_verlegt():
    """„Nur bis 30. November“, gelesen am 01.12.2026 (Seite noch nicht umgestellt):
    das Ende ist vorbei, nicht der 30.11.2027."""
    liste = klickaktion.aktionen_aus_text(VODAFONE_KARTE, VODAFONE_URL, "2026-12-01")
    assert liste
    assert {a["gueltig_bis"] for a in liste} != {"2027-11-30"}, (
        "ein abgelaufenes Ende ohne Jahr wird geraten ins Folgejahr verlegt: "
        "die Aktion gilt ein Jahr lang weiter"
    )


def test_ein_ende_ohne_jahr_gilt_im_lesejahr_und_ist_danach_abgelaufen():
    liste = klickaktion.aktionen_aus_text(VODAFONE_KARTE, VODAFONE_URL, "2026-12-01")
    assert {a["gueltig_bis"] for a in liste} == {"2026-11-30"}
    assert not Aktion(**liste[0]).gilt_am("2026-12-01")
    assert Aktion(**liste[0]).gilt_am("2026-11-30")
