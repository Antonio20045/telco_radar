"""Gegenprobe-Bild zeigt Gerät, Speicher, Tarif, Raten und den GANZEN Preisbereich.

Befund 22.11.2026: o2 lud 1143 Bilder hoch, die Seite zählte „0 mit Bild“, congstar
83 von 396. Gründe (Live-Messung der Seitenmaße, o2 iPhone 14, congstar iPhone Air):

- o2: Der Preisbereich steckt in einer 2859 px hohen Spalte; nur deren drei
  Beschriftungen kamen ins Bild, die Beträge rechts nicht (Bild bei 1180 px
  abgeschnitten). Die Speicherkachel trägt ein durchsichtiges ``input`` über sich:
  ``elementFromPoint`` traf es, das Merkmal galt als „verdeckt“. Die Ratenkachel liegt
  1600 px unter der Überschrift und fiel aus dem 1900-px-Rechteck.
- congstar: Überschrift (y 158) bis Preiskasten (y 1895) sind 2072 px; das fernste
  Merkmal, das Gerät, fiel heraus (260 von 372 Bildern ohne Gerät).

Die Seiten hier sind nach den gemessenen Rechtecken gebaut (keine echten Anbieterseiten:
deren Stile laden offline nicht), die Bildlogik läuft im echten Chromium.
"""

from __future__ import annotations


ALLE = ["Gerät", "Speicher", "Tarif", "Raten", "Preis"]


def test_die_zeile_nennt_die_montage():
    from telco_radar import gegenprobe as gp
    from telco_radar.report import geraete_belegbild as belegbild

    e = gp.Ergebnis(
        datum="2026-11-22",
        buendel_id="buendel--o2--apple-iphone-14-128gb-schwarz--x--24m",
        anbieter="o2",
        status=gp.BESTAETIGT,
        anlass=gp.ANLASS_AENDERUNG,
        bild="https://x/y.webp",
        bild_zeigt=ALLE,
        bild_ohne=[],
        bild_scheiben=5,
    )
    assert belegbild.konfig(e)[0]["scheiben"] == 5
    ohne = gp.Ergebnis(**{**e.__dict__, "bild_scheiben": None})
    assert belegbild.konfig(ohne)[0]["scheiben"] is None


def _bildzeile(scheiben: int | None) -> str:
    from jinja2 import Environment, FileSystemLoader, select_autoescape

    from telco_radar.report import html

    env = Environment(
        loader=FileSystemLoader(html._TEMPLATES), autoescape=select_autoescape()
    )
    macro = env.get_template("_geraete_preisbeleg.html.j2").module.bildzeile
    konfig = {
        "url": "https://x/y.webp",
        "ausschnitt": None,
        "datum": "22.11.2026",
        "art": "Gegenprobe",
        "zeigt": "Gerät, Preis",
        "ohne": "",
        "nur_preis": False,
        "ordnet_zu": True,
        "scheiben": scheiben,
    }
    return str(macro({"konfig": konfig}, "alt"))


def test_die_bildzeile_nennt_die_montage_nur_bei_einer_montage():
    assert "aus 5 Ausschnitten zusammengesetzt" in _bildzeile(5)
    assert "zusammengesetzt" not in _bildzeile(None)
