"""Einwilligungsabfrage vor jedem Klick: Erkundung, Folgeseite und Klick-Crawler.

Muster aus der Erkundung vom 07.10.2026 (Zweig ``klick-erkundung``, Commit a9b45f5a,
``erkundung/1und1/2026-10-07/``): seit das Tor Skripte von Hosts mit robots.txt 403
lädt, legt 1&1 eine Einwilligungswand über die Seite (``bedienelemente-1.json``
Elemente 205–208: ``#consent-wall``, Knopf „Ablehnen“ mit ``aria-label`` „Cookies
ablehnen“). Der zugängliche Name ist das ``aria-label``; die Ablehnung fand ihn nicht
(``klicks-1.json``: „kein Ablehnen-Knopf sichtbar“), jeder Klick dahinter lief in die
Frist, auch der Weiter-Klick der Folgeseiten 3 und 4 (``index.json``). Die Seiten hier
sind BEISPIELE, von Hand geschrieben, kein echter Anbieter; ein lokaler Server liefert
sie. Gegenprobe: eine Wand ohne Ablehnen-Knopf wird nie bestätigt und nie umgangen.
"""

from __future__ import annotations


import pytest
from klickbeispiel import KARTE, laufe, nach_auswahl, preis, seite

from telco_radar.collect.geraete.klickkarte import klickkarte_aus_daten

pytestmark = pytest.mark.browser

ABLEHNEN = '<button id="optout" aria-label="Cookies ablehnen">Ablehnen</button>'
WAND = """<div id="consent-wall" style="position:fixed;inset:0;z-index:9;
  background:rgba(0,0,0,.5)"><p>Cookie-Einstellungen</p>ABLEHNEN
  <button id="optin" aria-label="Cookies bestätigen">Bestätigen</button></div>
<script>
for (const k of document.querySelectorAll("#consent-wall button")) {
  k.addEventListener("click", () => document.getElementById("consent-wall").remove());
}
</script>"""
KONFIG = """
<div id="konfig">
  <label class="kachel"><input type="radio" name="hw.storage" value="128" hidden
    checked>128 GB</label>
  <label class="kachel"><input type="radio" name="hw.storage" value="256"
    hidden>256 GB</label>
</div>
<section id="preis"></section>
WAND"""
KONFIG_SKRIPT = """
const auswahl = {speicher: "128", tarif: "S", laufzeit: "36"};
for (const i of document.querySelectorAll("#konfig input")) {
  i.addEventListener("change", () => { auswahl.speicher = i.value; lade(auswahl); });
}
lade(auswahl);"""
KNOEPFE = {
    "speicher": {
        "selektor": "#konfig label.kachel",
        "wert_in": "input",
        "wert": "value",
        "gewaehlt": {"passt": ":has(input:checked)"},
    },
    "tarif": {"fest": "S"},
    "laufzeit": {"fest": 36},
}


def _wand(ablehnen: bool) -> str:
    return WAND.replace("ABLEHNEN", ABLEHNEN if ablehnen else "")


def _preise(frage: dict) -> dict:
    return {
        "auswahl": {"speicher": frage["speicher"], "tarif": "S", "laufzeit": 36},
        "preis": preis(frage["speicher"], "S", 36),
    }


def _karte():
    daten = {**KARTE, "knoepfe": KNOEPFE}
    return klickkarte_aus_daten(daten, "B")


def test_klick_crawler_lehnt_die_einwilligung_ab_und_klickt_dann(chromium):
    html_seite = seite(KONFIG.replace("WAND", _wand(True)), KONFIG_SKRIPT)

    lauf, _ = laufe(chromium, html_seite, _preise, _karte())

    ergebnisse = nach_auswahl(lauf)
    assert lauf.status == "gelesen", lauf.grund
    assert {k: e.status for k, e in ergebnisse.items()} == {
        ("128", "S", 36): "erfasst",
        ("256", "S", 36): "erfasst",
    }
    assert ergebnisse[("256", "S", 36)].werte.rate == 35.0


def test_klick_crawler_umgeht_eine_wand_ohne_ablehnen_nicht(chromium):
    html_seite = seite(KONFIG.replace("WAND", _wand(False)), KONFIG_SKRIPT)

    lauf, server = laufe(chromium, html_seite, _preise, _karte(), frist_ms=1000)

    ergebnisse = nach_auswahl(lauf)
    assert ergebnisse[("128", "S", 36)].status == "erfasst"
    zweite = ergebnisse[("256", "S", 36)]
    assert zweite.status == "nicht_erfasst"
    assert zweite.grund.startswith("Knopf für speicher nicht klickbar")
    assert all("speicher=256" not in a for a in server.mit("/api/preis"))
