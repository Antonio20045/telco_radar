"""Notbremse in der Δ-Zelle der eigenen Zeile: „Referenz“ nur, wenn die Karte zählt.

Eine Vodafone-Zeile, die nicht zählt (nur für eine Kundengruppe oder mit
abgelaufener Aktion), stellt keine Referenz (``geraete_laufzeit``: die
Referenz nimmt nur eigene Karten, die zählen). Ihre Δ-Zelle nennt dann den
Zustand der Notbremse, nicht „Referenz“. „Referenz“ an einer zählenden
eigenen Zeile ist ehrlich richtig und braucht keine SIM-only-Rechnung: die
Referenz ist das günstigste eigene Bündel selbst (``_referenz_aus_buendel``);
die SIM-only-Näherung ergänzt nur Modelle ganz ohne eigenes Bündel.

Gerendert aus dem Bestand vom 2026-10-03; darin werden die Vodafone-Bündel
zweier Modelle zu Young-Sätzen (``kundengruppe`` - eine Spalte der
Preis-Tabelle, die die Hauptansicht seit 12.12.2026 liest) bzw. zum Satz
mit abgelaufener Aktion (``gueltig_bis`` in der Aktions-Spalte der
Tabelle, „gültig bis: …“; die echte Tabelle des Tageslaufs nennt das
Datum bisher nicht, die Fixture trägt es ein). Die frühere
Schätzungs-Variante (``herleitung``) ist mit der alten Klick-Methode tot
und durch den Young-Fall ersetzt. Orakel ist diese Änderung selbst, die
übrigen Vodafone-Zeilen bleiben „Referenz“ (Gegenprobe). Gelesen werden
die Zeilen MIT Zahl. Zeilen ohne Zahl sind im Bestand die mit veraltetem
Preis („Preis veraltet“), eine benannte Lücke. Seit 08.12.2026 (Antonio:
flacher Preis zählt bis zur letzten Rate) gibt es die 36er-Lücke
(„Tarifpreis nach Monat 24 nicht belegt“) nicht mehr - die 36-Raten-Zeilen
haben jetzt eine Zahl und stehen in den gelesenen Zeilen.
"""

from __future__ import annotations

import json

import pytest
from bestand_pfad import abbild
from bs4 import BeautifulSoup

from telco_radar.config import load_config
from telco_radar.report.html import render_site

ABGELAUFEN = {
    "art": "anschluss_erlassen",
    "bedingung": "Online-Aktion",
    "quelle_url": "https://example.de/vodafone/aktion",
    "eingerechnet": True,
    "betrag": 39.99,
    "gueltig_bis": "2026-09-01",
}
LUECKE_NACH_24 = "Tarifpreis nach Monat 24 nicht belegt"
GESPERRT = {
    "apple-iphone-16-128": ("nur unter 28", {"kundengruppe": "young"}),
    "apple-iphone-17-256": ("Aktion abgelaufen", {"aktionen": [ABGELAUFEN]}),
}
"""Modell → (erwartete Δ-Zelle, Felder an seinen Vodafone-Bündeln).

Beide Felder überleben die Übersetzung in die Preis-Tabelle
(``kundengruppe`` als eigene Spalte, ``gueltig_bis`` in der
Aktions-Spalte - eine Aktion ohne ``betrag`` kann deren Form nicht
tragen und fiele weg)."""


@pytest.fixture(scope="module")
def delta_zellen(tmp_path_factory) -> dict[str, list[str]]:
    """Δ-Zellen der Vodafone-Zeilen je Modell des Bündel-Fragments."""
    wurzel = tmp_path_factory.mktemp("notbremse-referenz")
    berichte = abbild(wurzel)
    datei = wurzel / "data" / "state" / "geraete_tco.json"
    tco = json.loads(datei.read_text(encoding="utf-8"))
    for b in tco["buendel"]:
        for modell, (_, felder) in GESPERRT.items():
            if b["anbieter"] == "Vodafone" and b["sku_id"].startswith(f"{modell}gb-"):
                b.update(felder)
    datei.write_text(json.dumps(tco), encoding="utf-8")
    render_site(wurzel / "site", berichte, load_config(wurzel))
    fragment = wurzel / "site" / "data" / "geraete-buendel.html"
    lager = BeautifulSoup(fragment.read_text(encoding="utf-8"), "html.parser")
    zeilen = {
        modell["data-modell"]: modell.select('details.gr-bnd[data-anbieter="Vodafone"]')
        for modell in lager.select(".gr-bnd-lager[data-modell]")
    }
    ohne_zahl = {
        z.select_one(".gr-bnd-tco").get_text(" ", strip=True)
        for liste in zeilen.values()
        for z in liste
        if not z.get("data-gesamt")
    }
    assert ohne_zahl <= {"Preis veraltet"}, ohne_zahl
    assert "Preis veraltet" in ohne_zahl, "keine Zeile ohne Zahl - der Fall prüft nichts"
    return {
        modell: [
            z.select_one(".gr-bnd-delta").get_text(" ", strip=True)
            for z in liste
            if z.get("data-gesamt")
        ]
        for modell, liste in zeilen.items()
    }


@pytest.mark.parametrize("modell", sorted(GESPERRT))
def test_eigene_zeile_die_nicht_zaehlt_ist_keine_referenz(delta_zellen, modell):
    kurz = GESPERRT[modell][0]
    zellen = delta_zellen[modell]
    assert zellen, f"Fall fehlt: keine Vodafone-Zeile bei {modell}"
    assert set(zellen) == {kurz}, (
        f"{modell}: Δ-Zelle der eigenen Zeile {sorted(set(zellen))}, erwartet „{kurz}“"
    )


def test_gegenprobe_eigene_zeile_die_zaehlt_bleibt_referenz(delta_zellen):
    uebrige = [
        zelle
        for modell, zellen in delta_zellen.items()
        if modell not in GESPERRT
        for zelle in zellen
    ]
    assert uebrige, "Gegenprobe: Vodafone-Zeilen anderer Modelle fehlen"
    assert set(uebrige) == {"Referenz"}, sorted(set(uebrige))
