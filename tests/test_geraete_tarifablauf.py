"""Abnahme Fix 3a (Befund 1, 06.12.2026): getrennter Tarifablauf im echten Chromium.

Zwei Seiten wie bei Vodafone und otelo: Auf der Geräteseite stehen Speicher und
Zahlweise, „Weiter zur Tarifauswahl“ führt auf eine eigene Tarifseite. Vorher brach
Frage A am Seitenwechsel ab („verlässt die Geräteseite“), die Tarif-Achse fehlte,
und ein Speicherklick nach der Zahlweise setzte diese zurück (Pixel 10a: 20 von 40
„Wahl nicht übernommen“). Die KI ist ein fester Stellvertreter, der nur liest,
was auf der Seite steht; geprüft wird, dass jede Kombination mit genau ihrer Wahl
auf der Tarifseite ankommt.
"""

from __future__ import annotations

import functools
import re
import threading
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer

import pytest

from telco_radar.collect import eine_methode
from telco_radar.collect.eine_methode import Browser
from telco_radar.collect.eine_methode_achsen import achsen
from telco_radar.collect.eine_methode_geraet import geraet

GERAET = """<!doctype html>
<html><head><meta charset="utf-8"></head><body><h1>Testphone 7</h1>
<div id="speicher"><button aria-pressed="true" onclick="w(this, true)">128 GB</button>
<button aria-pressed="false" onclick="w(this, true)">256 GB</button></div>
<div id="zahlweise"><button aria-pressed="true" onclick="w(this)">Einmalkauf</button>
<button aria-pressed="false" onclick="w(this)">24 Raten</button></div>
<button onclick="weiter()">Weiter zur Tarifauswahl</button>
<script>
function w(knopf, speicher) {
  for (const b of knopf.parentElement.children)
    b.setAttribute("aria-pressed", b === knopf ? "true" : "false");
  if (speicher)  // wie bei Vodafone: ein Speicherklick setzt die Zahlweise zurück
    document.querySelectorAll("#zahlweise button").forEach(
      (b, i) => b.setAttribute("aria-pressed", i === 0 ? "true" : "false"));
}
const wahl = (id) =>
  document.querySelector("#" + id + " [aria-pressed=true]").innerText;
function weiter() {
  location.href = "/tarif.html?s=" + encodeURIComponent(wahl("speicher"))
    + "&z=" + encodeURIComponent(wahl("zahlweise"));
}
</script></body></html>"""

TARIF = """<!doctype html>
<html><head><meta charset="utf-8"></head><body><h1>Tarif wählen</h1>
<div id="tarif"><button aria-pressed="false" onclick="t(this)">Tarif S</button>
<button aria-pressed="false" onclick="t(this)">Tarif M</button></div>
<p id="kasten"></p>
<script>
const q = new URLSearchParams(location.search);
function t(knopf) {
  for (const b of knopf.parentElement.children)
    b.setAttribute("aria-pressed", b === knopf ? "true" : "false");
  zeige();
}
function zeige() {
  const k = document.querySelector("#tarif [aria-pressed=true]");
  const name = k ? k.innerText : "ohne Tarif";
  const monat = name === "Tarif M" ? "39,99" : "29,99";
  const heute = q.get("z") === "Einmalkauf"
    ? (q.get("s") === "256 GB" ? "899,00" : "799,00") : "1,00";
  document.getElementById("kasten").innerText = "Ihre Wahl: " + q.get("s")
    + " · " + q.get("z") + " · " + name + " · heute " + heute + " € · monatlich "
    + monat + " €";
}
zeige();
</script></body></html>"""


class StellvertreterKi:
    """Antwortet nur aus dem, was in der Frage steht: Elementtexte und Seitentext."""

    def __init__(self) -> None:
        self.fragen: list[str] = []

    def frage(self, aufgabe: str, inhalt: str) -> object:
        self.fragen.append(aufgabe[:30])
        if "erst_klicken" in aufgabe:
            texte = dict(re.findall(r"^(\d+): (.*?)(?: \[markiert\])?$", inhalt, re.M))
            nr = {t: int(n) for n, t in texte.items()}
            return {
                "speicher": [nr[t] for t in nr if t.endswith(" GB")],
                "zahlweise": [nr[t] for t in ("Einmalkauf", "24 Raten") if t in nr],
                "einmalkauf": nr.get("Einmalkauf"),
                "tarif": [nr[t] for t in nr if t.startswith("Tarif ")],
                "erst_klicken": nr.get("Weiter zur Tarifauswahl"),
            }
        kaesten = re.findall(r"Ihre Wahl:[^\n]*?monatlich \d+,\d+ €", inhalt)
        werte = [
            {"kasten": k, "heute_eur": float(re.search(r"heute (\d+),(\d+)", k)[1])}
            for k in kaesten
        ]
        if "Kostenkästen" in aufgabe:
            return werte
        return werte[0] if werte else {}


@pytest.fixture
def shop(tmp_path):
    ordner = tmp_path / "shop"
    ordner.mkdir()
    (ordner / "geraet.html").write_text(GERAET, encoding="utf-8")
    (ordner / "tarif.html").write_text(TARIF, encoding="utf-8")
    dateien = functools.partial(SimpleHTTPRequestHandler, directory=str(ordner))
    server = ThreadingHTTPServer(("127.0.0.1", 0), dateien)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        yield f"http://127.0.0.1:{server.server_address[1]}"
    finally:
        server.shutdown()


@pytest.fixture
def browser(chromium, monkeypatch):
    monkeypatch.setattr(eine_methode, "PAUSE_S", 0.0)
    b = Browser(None, "", False, chromium=chromium)

    def ruhe() -> None:
        b.seite.wait_for_load_state("load")

    monkeypatch.setattr(b, "ruhe", ruhe)
    try:
        yield b
    finally:
        b.seite.close()


def test_frage_a_folgt_der_tarifseite_als_zweite_stufe(shop, browser):
    assert browser.oeffne(f"{shop}/geraet.html")
    gefunden = achsen(browser, StellvertreterKi())
    assert sorted(gefunden) == ["speicher", "tarif", "zahlweise"]
    assert {o["stufe"] for o in gefunden["tarif"]} == {1}
    assert {o["stufe"] for o in gefunden["speicher"] + gefunden["zahlweise"]} == {0}
    assert gefunden["tarif"][0]["weg"][0]["text"] == "Weiter zur Tarifauswahl"
    assert [o["einmal"] for o in gefunden["zahlweise"]] == [True, False]


def test_jede_kombination_kommt_mit_genau_ihrer_wahl_an(shop, browser, tmp_path):
    ergebnis: dict = {"url": f"{shop}/geraet.html", "soll": 0, "kombinationen": []}
    gesichert: list[int] = []
    ki = StellvertreterKi()
    geraet(
        browser,
        ki,
        ergebnis,
        tmp_path,
        99,
        1,
        float("inf"),
        lambda: gesichert.append(len(ergebnis["kombinationen"])),
    )
    kombis = ergebnis["kombinationen"]
    assert ergebnis["soll"] == len(kombis) == 2 * 2 * 2
    for k in kombis:
        assert k["geklickt"], k
        kasten = k["werte"]["kasten"]
        assert all(t in kasten for t in k["gewaehlt"]), (k["gewaehlt"], kasten)
        assert k["belegt"], k
    raten = [k for k in kombis if "24 Raten" in k["gewaehlt"]]
    assert {k["werte"]["heute_eur"] for k in raten} == {1.0}
    assert gesichert[: len(kombis) + 1] == list(range(len(kombis) + 1))
