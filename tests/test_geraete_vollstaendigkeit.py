"""Soll/Ist-Vollständigkeit je Anbieter, Stufe 1 (Abnahmekriterium 1, 21.11.2026).

Bis zu diesem Stand warf ``geraete_pipeline.main`` die Bilanz des Gerätelaufs weg, und
nichts zählte, was der Anbieter selbst anbietet. Hier: Ist-Zählung gegen einen Auszug
des echten Bestands vom 21.11.2026 (mit Gegenprobe), Lücken mit hergeleitetem Grund,
der Wächter rot/grün, die Lauf-Datei aus dem Nachtlauf und die Zeile auf der Seite.

Alle Daten setzen ihr Datum selbst (harte Regel 7); der Nachtlauf-Test übernimmt das
Datum, das ``main`` der Stufe übergibt, statt selbst auf die Uhr zu sehen.
"""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import test_geraete_buendel_kopf_zeitraum as basis
from bs4 import BeautifulSoup

from telco_radar import geraete_lauf
from telco_radar.report import geraete_vollstaendigkeit as seite

TAG = "2026-11-21"


def _vs(site: Path) -> BeautifulSoup:
    html = (site / "geraete.html").read_text(encoding="utf-8")
    return BeautifulSoup(html, "html.parser").select_one("#vollstaendigkeit")


def test_ohne_lauf_datei_steht_keine_vollstaendigkeit_auf_der_seite(tmp_path):
    """Seit 09.12.2026 (Antonios Auftrag: keine Lücken-Notizen) zeigt die Seite
    ohne Lauf-Datei keinen Ausfallvermerk mehr - die Sektion ist ganz weg."""
    site = basis._baue(tmp_path)
    assert _vs(site) is None


def test_eine_unlesbare_lauf_datei_ist_ein_ausfall(tmp_path):
    state = tmp_path / "data" / "state" / geraete_lauf.ORDNER
    state.mkdir(parents=True)
    (state / f"{TAG}.json").write_text("{kaputt", encoding="utf-8")
    umgebung = SimpleNamespace(globals={})

    ausfaelle = seite.installiere(umgebung, tmp_path / "data" / "state")
    assert [a.teil for a in ausfaelle] == [seite.TEIL]
    assert umgebung.globals["vollstaendigkeit"](TAG)["fehlt"] == seite.UNLESBAR
