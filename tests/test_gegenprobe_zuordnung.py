"""Ein Bild belegt nur dann eine Zeile, wenn es den Preis eindeutig ihr zuordnet.

Befund 22.11.2026 (Bilder der Gegenprobe vom 21.11. angesehen): ein congstar-Bild zeigt
Speicher, Raten, Tarif und Preis, aber nicht den Gerätenamen (260 von 372 congstar-
Bildern, 58 von 68 Telekom-Bildern mit Preis ohne Gerät, 36 o2-Bilder ohne Gerät); ein
o2-Bild ohne Ratenkachel passt zu 24 und zu 36 Monaten. Die Seite schrieb „Gegenprobe
vom …“ und, klein, „nicht im Bild: Gerät“. Jetzt steht an so einem Bild „kein Beleg
dieser Zeile“, vor dem Grund; ein Bild mit allem steht ohne diesen Satz.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from jinja2 import Environment, FileSystemLoader

from telco_radar import gegenprobe as gp
from telco_radar.report import geraete_belegbild as bb

GANZ = ["Gerät", "Speicher", "Tarif", "Raten", "Preis"]
URL = "https://github.com/Antonio20045/telco_radar/releases/download/gegenprobe-2026-11-22-o2/a.webp"
VORLAGEN = Path(bb.__file__).parent / "templates"


def _probe(zeigt, ohne, status=gp.BESTAETIGT) -> gp.Ergebnis:
    return gp.Ergebnis(
        datum="2026-11-22",
        buendel_id="buendel--congstar--apple-iphone-17-256gb-weiss--allnet-flat-m--24m",
        anbieter="congstar",
        status=status,
        anlass=gp.ANLASS_FENSTER,
        grund=None if status in gp.GEPRUEFT else "Auswahl nicht gefunden: 24 Monate",
        bild=URL,
        bild_zeigt=zeigt,
        bild_ohne=ohne,
    )


def _html(e: gp.Ergebnis) -> str:
    konfig, grund = bb.konfig(e)
    umgebung = Environment(loader=FileSystemLoader(VORLAGEN), autoescape=True)
    vorlage = umgebung.from_string(
        '{% from "_geraete_preisbeleg.html.j2" import bildzeile %}'
        "{{ bildzeile(b, 'x') }}"
    )
    return vorlage.render(b={"konfig": konfig, "konfig_fehlt": grund, "zusatz": None})


def test_bild_mit_allem_ordnet_den_preis_der_zeile_zu():
    konfig, _ = bb.konfig(_probe(GANZ, []))
    assert konfig["ordnet_zu"] is True
    assert "kein Beleg" not in _html(_probe(GANZ, []))


@pytest.mark.parametrize(
    ("zeigt", "ohne", "fehlt"),
    [
        (["Speicher", "Tarif", "Raten", "Preis"], ["Gerät"], "Gerät"),
        (["Gerät", "Tarif", "Preis"], ["Speicher", "Raten"], "Speicher, Raten"),
        (["Preis"], ["Gerät", "Speicher", "Tarif"], "Gerät, Speicher, Tarif"),
    ],
)
def test_bild_ohne_gewaehlte_merkmale_ist_kein_beleg_der_zeile(zeigt, ohne, fehlt):
    e = _probe(zeigt, ohne)
    assert bb.konfig(e)[0]["ordnet_zu"] is False
    html = _html(e)
    assert "kein Beleg dieser Zeile" in html
    assert f"nicht im Bild: {fehlt}" in html


def test_bild_ohne_jedes_merkmal_ist_kein_beleg_der_zeile():
    """Telekom 21.11.: 18 „bestätigte“ Bilder mit leerer Liste (``[]``)."""
    e = _probe([], [])
    assert bb.konfig(e)[0]["ordnet_zu"] is False
    assert "kein Beleg dieser Zeile" in _html(e)


def test_fehlversuch_mit_seite_ohne_auswahl_ist_kein_beleg():
    """o2 21.11.: 1.454 „Auswahl nicht gefunden“-Zeilen hatten ein Bild der Seite."""
    e = _probe(None, None, gp.NICHT_PRUEFBAR)
    assert bb.konfig(e)[0]["ordnet_zu"] is False
    assert "kein Beleg dieser Zeile" in _html(e)
