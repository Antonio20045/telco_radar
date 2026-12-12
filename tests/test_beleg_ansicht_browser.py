"""Belege öffnen auf der Seite (24.11.2026, Live-Abnahme).

Befund: Das Vorschaubild eines Belegs stand inline, ein Klick darauf öffnete aber die
rohe GitHub-Release-Adresse - dort kommt `content-disposition: attachment`, also lud
der Browser eine .webp-Datei herunter statt das Bild zu zeigen. Jetzt öffnet jeder
Beleg (Zeilenbeleg, Bildfolge, Gegenprobe-Bild, Verlaufspunkt, „Davor“) eine Bildansicht
auf der Seite: das Bild per `<img src>` (das zeigt auch Bilder mit attachment-Kopf), der
Ausschnitt wie in der Vorschau, Schließen mit Esc und Tipp, „Original herunterladen“ als
Nebenweg. Zweiter Befund: Bei 500 px war die Navigation rechts abgeschnitten.

Echtes Chromium mit dem echten `app.js` und `style.css`; die Release-Adresse liefert der
Test selbst (Route), und zwar - wie GitHub - mit `content-disposition: attachment`.
Alles gegen den alten Stand rot: dort gibt es keine Ansicht, der Klick navigiert.
"""

from __future__ import annotations

import contextlib
import functools
import http.server
import io
import re
import threading
from pathlib import Path

import pytest
from PIL import Image
from test_beleg_bogen import (
    BAND,
    BREITE,
    HOEHE,
    KOPF,
    PALETTE,
    REIHE,
    sheet_png,
    streifen_nr,
)
from test_beleg_bogen import site as bogen_site
from test_verlauf_belege import MODELL as VERLAUF_MODELL
from test_verlauf_belege import panel as verlauf_panel

from telco_radar.report.html import schreibe_statische_dateien

FIXTURES = (bogen_site, verlauf_panel)

BELEG_XFAIL = pytest.mark.xfail(
    strict=True,
    reason=(
        "Belegbilder: Die Preis-Tabelle trägt keine beleg_id und der "
        "Tageslauf erzeugt keine Screenshots; der Zeilenbeleg-Index "
        "hängt noch am alten geraete_tco.json der Klick-Methode, "
        "Adapter-Karten haben beleg_id=None. Wieder aktivieren, wenn "
        "die Tabelle beleg_id und Bilder liefert."
    ),
)

"""Die Fixtures der beiden Quell-Module (gebaute Seite, Verlaufs-Panel) laden mit."""
ZEILEN = len(REIHE)
ANHANG = {"content-disposition": "attachment; filename=beleg.webp"}
FORMATE = (1440, 390)
JS_OFFEN = (
    "() => { const d = document.querySelector('.gr-lb'); "
    "return !!d && getComputedStyle(d).display !== 'none'; }"
)
JS_ZU = "() => getComputedStyle(document.querySelector('.gr-lb')).display === 'none'"
JS_GELADEN = (
    "() => { const i = document.querySelector('.gr-lb img'); "
    "return !!i && i.naturalWidth > 0; }"
)
KLICKFLAECHE = 40
"""Kleinste Kantenlänge (px) einer Schaltfläche der Ansicht bei 390 px."""


@contextlib.contextmanager
def _server(wurzel: Path):
    handler = functools.partial(
        http.server.SimpleHTTPRequestHandler, directory=str(wurzel)
    )
    httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    try:
        yield f"http://127.0.0.1:{httpd.server_address[1]}"
    finally:
        httpd.shutdown()


def _bild(farbe, groesse=(BREITE, HOEHE)) -> bytes:
    ziel = io.BytesIO()
    Image.new("RGB", groesse, farbe).save(ziel, "PNG")
    return ziel.getvalue()


class Sitzung:
    """Eine Seite im echten Chromium: GitHub-Adressen liefert der Test als Anhang."""

    def __init__(self, chromium, basis: str, breite: int, hoehe: int = 900):
        self.ctx = chromium.new_context(viewport={"width": breite, "height": hoehe})
        self.breite = breite
        self.meldungen: list[str] = []
        self.neue_seiten: list[str] = []
        self.heruntergeladen: list[str] = []
        self.ctx.on("page", lambda p: self.neue_seiten.append(p.url))
        self.ctx.route("https://github.com/**", self._liefere)
        self.seite = self.ctx.new_page()
        self.seite.on("console", lambda m: self.meldungen.append(m.text))
        self.seite.on("pageerror", lambda e: self.meldungen.append(str(e)))
        self.seite.on("download", lambda d: self.heruntergeladen.append(d.url))
        self.basis = basis
        self.neue_seiten.clear()
        self.png = sheet_png()

    def _liefere(self, route):
        route.fulfill(
            body=self.png, content_type="application/octet-stream", headers=ANHANG
        )

    def oeffne(self, pfad: str):
        self.seite.goto(f"{self.basis}/{pfad}")
        self.seite.evaluate(
            """() => {
              document.querySelectorAll('.gr-beleg-paare [hidden]')
                .forEach(e => e.removeAttribute('hidden'));
              document.querySelectorAll('.gr-beleg-paar details')
                .forEach(d => { d.open = true; });
            }"""
        )
        return self.seite

    def schliesse(self):
        self.ctx.close()


@pytest.fixture
def sicht(bogen_site, chromium):
    """Fabrik: Sitzung auf der gebauten Geräteseite bei der gewünschten Breite."""
    geoeffnet: list[Sitzung] = []
    with _server(bogen_site) as basis:

        def fabrik(breite: int, hoehe: int = 900) -> Sitzung:
            s = Sitzung(chromium, basis, breite, hoehe)
            geoeffnet.append(s)
            s.oeffne("geraete.html")
            s.seite.wait_for_function(
                "[...document.querySelectorAll('.gr-ausschnitt img')]"
                ".every(i => i.complete && i.naturalWidth > 0)"
            )
            return s

        yield fabrik
        for s in geoeffnet:
            s.schliesse()


def _ansicht(s: Sitzung) -> dict:
    """Sichtbarkeit der Ansicht, im Browser gemessen (nie am Attribut)."""
    return s.seite.evaluate(
        """() => {
          const d = document.querySelector('.gr-lb[role=dialog]');
          if (!d) return {da: false};
          const cs = getComputedStyle(d);
          const r = d.getBoundingClientRect();
          const bild = d.querySelector('img');
          return {da: true,
                  sichtbar: cs.display !== 'none' && r.width > 0 && r.height > 0,
                  w: r.width, h: r.height, modal: d.getAttribute('aria-modal'),
                  bildsrc: bild ? bild.getAttribute('src') : null,
                  bildfertig: !!bild && bild.complete && bild.naturalWidth > 0};
        }"""
    )


def _erste_zeile(s: Sitzung):
    return s.seite.locator(
        ".gr-beleg-paar[data-anbieter='Telekom'] .gr-beleg-zeile a.gr-ausschnitt-link"
    ).first


@BELEG_XFAIL
@pytest.mark.parametrize("breite", FORMATE)
def test_ein_klick_auf_den_beleg_zeigt_das_bild_statt_die_datei_zu_laden(sicht, breite):
    s = sicht(breite)
    link = _erste_zeile(s)
    href = link.get_attribute("href")
    adresse = s.seite.url
    link.click()
    s.seite.wait_for_function(JS_OFFEN)
    s.seite.wait_for_function(JS_GELADEN)
    a = _ansicht(s)
    assert a["sichtbar"] and a["modal"] == "true", a
    assert a["bildsrc"] == href, "das Bild kommt per <img src> von der Beleg-Adresse"
    assert a["bildfertig"], "das Bild lädt und erscheint (auch mit attachment-Kopf)"
    assert s.seite.url == adresse, "kein Wechsel auf die rohe Release-Adresse"
    s.seite.wait_for_timeout(200)
    assert s.neue_seiten == [] and s.heruntergeladen == [], (
        s.neue_seiten,
        s.heruntergeladen,
    )
    assert abs(a["w"] - breite) < 1 and a["h"] >= s.seite.viewport_size["height"] - 1
    assert s.meldungen == [], s.meldungen


@BELEG_XFAIL
@pytest.mark.parametrize("breite", FORMATE)
def test_die_ansicht_zeigt_den_ausschnitt_wie_die_vorschau(sicht, breite):
    """Jede der sechs Zeilen liegt im selben Bogen: die Ansicht zeigt nur ihren Streifen
    (Seitenverhältnis des Streifens, oben sein Band, darunter nur seine Farbe)."""
    s = sicht(breite)
    zeilen = s.seite.locator(".gr-beleg-paar[data-anbieter='Telekom'] .gr-beleg-zeile")
    assert zeilen.count() == ZEILEN
    for i in range(ZEILEN):
        zeile = zeilen.nth(i)
        teile = zeile.locator(".gr-beleg-zu").inner_text().split(" · ")
        nr = streifen_nr(teile[1], teile[2])
        zeile.locator("a.gr-ausschnitt-link").click()
        s.seite.wait_for_function(
            "() => document.querySelector('.gr-lb img') && "
            "document.querySelector('.gr-lb img').naturalWidth > 0"
        )
        rahmen = s.seite.locator(".gr-lb .gr-lb-rahmen--ausschnitt")
        kiste = rahmen.bounding_box()
        assert abs(kiste["width"] / kiste["height"] - BREITE / HOEHE) < 0.02
        assert kiste["width"] <= breite
        bild = Image.open(io.BytesIO(rahmen.screenshot())).convert("RGB")
        mass = bild.height / HOEHE
        oben = bild.getpixel((bild.width // 2, round(4 * mass)))
        assert sum(abs(x - y) for x, y in zip(oben, BAND, strict=True)) < 20
        for y in (KOPF + 8, HOEHE - 14):
            mitte = bild.getpixel((bild.width // 2, round(y * mass)))
            assert (
                sum(abs(x - y) for x, y in zip(mitte, PALETTE[nr], strict=True)) < 60
            ), (nr, y, mitte)
        s.seite.keyboard.press("Escape")
        s.seite.wait_for_function(JS_ZU)
    assert s.meldungen == []


@BELEG_XFAIL
def test_esc_tipp_und_kreuz_schliessen_und_der_fokus_kehrt_zurueck(sicht):
    s = sicht(390)
    link = _erste_zeile(s)

    def zu() -> bool:
        return not _ansicht(s)["sichtbar"]

    def auf():
        link.click()
        s.seite.wait_for_function(JS_OFFEN)

    auf()
    assert s.seite.evaluate(
        "document.documentElement.classList.contains('gr-lb-offen')"
    )
    s.seite.keyboard.press("Escape")
    s.seite.wait_for_timeout(100)
    assert zu(), "Esc schließt"
    assert not s.seite.evaluate(
        "document.documentElement.classList.contains('gr-lb-offen')"
    ), "die Seite dahinter scrollt wieder"
    assert s.seite.evaluate(
        "document.activeElement && "
        "document.activeElement.classList.contains('gr-ausschnitt-link')"
    ), "der Fokus liegt wieder auf dem Beleg"
    auf()
    s.seite.mouse.click(6, 890)
    s.seite.wait_for_timeout(100)
    assert zu(), "Tipp auf den Hintergrund schließt"
    auf()
    s.seite.locator(".gr-lb .gr-lb-zu").click()
    s.seite.wait_for_timeout(100)
    assert zu(), "das Kreuz schließt"
    auf()
    s.seite.locator(".gr-lb .gr-lb-bild").click()
    s.seite.wait_for_timeout(100)
    assert zu(), "Tipp auf das Bild schließt"


@BELEG_XFAIL
@pytest.mark.parametrize("breite", FORMATE)
def test_original_herunterladen_ist_der_nebenweg_und_bei_390_bedienbar(sicht, breite):
    s = sicht(breite)
    link = _erste_zeile(s)
    href = link.get_attribute("href")
    link.click()
    s.seite.wait_for_function(JS_OFFEN)
    dl = s.seite.locator(".gr-lb a.gr-lb-original")
    assert dl.inner_text().strip() == "Original herunterladen"
    assert dl.get_attribute("href") == href
    assert dl.get_attribute("download") is not None
    breite_seite = s.seite.evaluate("document.documentElement.scrollWidth")
    assert breite_seite <= breite, "kein Querscrollen"
    for auswahl in (
        ".gr-lb a.gr-lb-original",
        ".gr-lb .gr-lb-zu",
        ".gr-lb .gr-lb-umschalter",
    ):
        kiste = s.seite.locator(auswahl).bounding_box()
        assert kiste is not None, auswahl
        assert kiste["x"] >= 0 and kiste["x"] + kiste["width"] <= breite + 0.5, auswahl
        assert kiste["y"] >= 0 and kiste["y"] + kiste["height"] <= 900, auswahl
        assert min(kiste["width"], kiste["height"]) >= KLICKFLAECHE - 1, (
            auswahl,
            kiste,
        )
    with s.seite.expect_download() as geladen:
        dl.click()
    assert geladen.value.url == href, "der Nebenweg lädt die Datei"


@BELEG_XFAIL
def test_der_ganze_bogen_ist_zuschaltbar_und_wieder_der_ausschnitt(sicht):
    s = sicht(390)
    _erste_zeile(s).click()
    s.seite.wait_for_function(JS_GELADEN)
    knopf = s.seite.locator(".gr-lb .gr-lb-umschalter")
    assert knopf.inner_text().strip() == "Ganzer Bogen"
    knopf.click()
    ganz = s.seite.locator(".gr-lb .gr-lb-bild").bounding_box()
    assert abs(ganz["width"] / ganz["height"] - BREITE / (ZEILEN * HOEHE)) < 0.02, (
        "der ganze Bogen mit allen Streifen"
    )
    assert s.seite.locator(".gr-lb .gr-lb-rahmen--ausschnitt").count() == 0, (
        "kein Rahmen mehr"
    )
    assert knopf.inner_text().strip() == "Ausschnitt"
    knopf.click()
    kiste = s.seite.locator(".gr-lb .gr-lb-rahmen--ausschnitt").bounding_box()
    assert abs(kiste["width"] / kiste["height"] - BREITE / HOEHE) < 0.02
    assert s.meldungen == []


@BELEG_XFAIL
@pytest.mark.parametrize("breite", FORMATE)
def test_auch_ein_ganzes_bild_ohne_ausschnitt_oeffnet_die_ansicht(sicht, breite):
    """Das alte Einzelbild (o2) hat keinen Streifen: ganzes Bild, kein Umschalter."""
    s = sicht(breite)
    bild = s.seite.locator(
        ".gr-beleg-paar[data-anbieter='o2'] .gr-beleg-zeile img"
    ).first
    href = bild.get_attribute("src")
    bild.click()
    s.seite.wait_for_function(JS_OFFEN)
    a = _ansicht(s)
    assert a["bildsrc"] == href and a["sichtbar"], a
    assert not s.seite.locator(".gr-lb .gr-lb-umschalter").is_visible()
    assert s.seite.locator(".gr-lb a.gr-lb-original").get_attribute("href") == href
    assert s.neue_seiten == [] and s.heruntergeladen == []


@BELEG_XFAIL
def test_ein_bild_das_nicht_laedt_wird_ein_vermerk_mit_dem_nebenweg(sicht):
    s = sicht(390)
    s.ctx.unroute("https://github.com/**")
    s.ctx.route("https://github.com/**", lambda r: r.fulfill(status=404, body="nein"))
    _erste_zeile(s).click()
    s.seite.wait_for_function(
        "() => document.querySelector('.gr-lb .gr-lb-fehler') && "
        "getComputedStyle(document.querySelector('.gr-lb .gr-lb-fehler'))"
        ".display !== 'none'"
    )
    assert "nicht" in s.seite.locator(".gr-lb .gr-lb-fehler").inner_text().lower()
    assert s.seite.locator(".gr-lb a.gr-lb-original").is_visible()


def _panel_html(zr, tag: str) -> str:
    """Das Panel des Verlaufspunkts (Vodafone, Band xs, 24 Raten) am Tag ``tag``."""
    for p in zr["paare"]:
        if (p["modell"], p["band"], p["laufzeit"]) == (VERLAUF_MODELL, "xs", 24):
            muster = rf"<template data-anb='Vodafone' data-m='{tag}'>(.*?)</template>"
            treffer = re.search(muster, p["rechenweg_html"], re.S)
            assert treffer, tag
            return treffer.group(1)
    raise AssertionError("Paar fehlt")


def _verlauf_seite(wurzel: Path, html: str) -> Path:
    (wurzel / "verlauf.html").write_text(
        "<!doctype html><html><head><meta charset='utf-8'>"
        "<meta name='viewport' content='width=device-width,initial-scale=1'>"
        "<link rel='stylesheet' href='style.css'></head><body>"
        f"<main><div class='gr-zr-rechnungen'>{html}</div></main>"
        "<script src='app.js'></script></body></html>",
        encoding="utf-8",
    )
    schreibe_statische_dateien(wurzel)
    return wurzel


@pytest.mark.parametrize("breite", FORMATE)
def test_der_verlaufspunkt_und_sein_davor_oeffnen_ihr_bild(
    verlauf_panel, chromium, tmp_path, breite
):
    """Das Panel eines Verlaufspunkts: Beleg des Tages und „Davor“ öffnen ihre Ansicht
    mit der Adresse SEINES Tages (nie das Bild von heute)."""
    zr, _ = verlauf_panel
    html = _panel_html(zr, "2026-09-14")
    assert "Davor, 13.09.2026" in html
    wurzel = _verlauf_seite(tmp_path, html)
    with _server(wurzel) as basis:
        s = Sitzung(chromium, basis, breite)
        try:
            s.seite.goto(f"{basis}/verlauf.html")
            s.seite.wait_for_function(
                "[...document.querySelectorAll('.gr-zr-rscreens img')]"
                ".every(i => i.complete && i.naturalWidth > 0)"
            )
            links = s.seite.locator(".gr-zr-rscreens a[href*='releases/download']")
            adressen = [
                links.nth(i).get_attribute("href") for i in range(links.count())
            ]
            assert any("belege-2026-09-14/" in a for a in adressen), adressen
            assert any("belege-2026-09-13/" in a for a in adressen), adressen
            assert not any("belege-2026-09-16" in a for a in adressen), adressen
            for i, href in enumerate(adressen):
                links.nth(i).click()
                s.seite.wait_for_function(JS_OFFEN)
                a = _ansicht(s)
                assert a["bildsrc"] == href and a["sichtbar"], (i, a)
                assert (
                    s.seite.locator(".gr-lb a.gr-lb-original").get_attribute("href")
                    == href
                )
                s.seite.keyboard.press("Escape")
            assert s.seite.url.endswith("/verlauf.html")
            assert s.neue_seiten == [] and s.heruntergeladen == []
            assert s.meldungen == [], s.meldungen
        finally:
            s.schliesse()


@BELEG_XFAIL
def test_jeder_link_auf_ein_belegbild_der_seite_oeffnet_die_ansicht(sicht):
    """Vertrag Vorlage <-> app.js auf dem echten Render, ohne Filter auf ein <img>:
    von jeder Sorte Link (Klassen) auf eine Release-Adresse öffnet der erste die
    Ansicht, kein Link lädt die Datei herunter."""
    s = sicht(1440)
    sorten = s.seite.evaluate(
        """() => {
          const je = {};
          document.querySelectorAll("a[href*='releases/download']").forEach(a => {
            const k = a.className + '|' + (a.querySelector('img') ? 'bild' : 'text');
            (je[k] = je[k] || []).push(a);
          });
          window.__sorten = Object.values(je).map(l => l[0]);
          return Object.keys(je);
        }"""
    )
    assert sorten, "die Fixture zeigt Beleglinks"
    for nr in range(len(sorten)):
        s.seite.evaluate(f"() => window.__sorten[{nr}].click()")
        s.seite.wait_for_function(JS_OFFEN)
        s.seite.keyboard.press("Escape")
        s.seite.wait_for_function(JS_ZU)
    assert s.neue_seiten == [] and s.heruntergeladen == [], sorten


@pytest.mark.parametrize("breite", (500, 430, 390, 360))
@pytest.mark.parametrize("seitenname", ("index.html", "geraete.html"))
def test_die_navigation_ist_bei_schmaler_breite_nie_abgeschnitten(
    bogen_site, chromium, breite, seitenname
):
    """Bei 500 px stand der Eintrag „Promo“ halb außerhalb („Pr…“): jeder Eintrag steht
    ganz im Bild, die Leiste braucht kein Seitwärtswischen, nichts läuft über."""
    with _server(bogen_site) as basis:
        ctx = chromium.new_context(viewport={"width": breite, "height": 800})
        try:
            p = ctx.new_page()
            p.goto(f"{basis}/{seitenname}")
            p.wait_for_timeout(300)
            m = p.evaluate(
                """() => {
                  const n = document.querySelector('nav.navi');
                  const r = [...n.querySelectorAll('a')].map(a => {
                    const b = a.getBoundingClientRect();
                    return [a.textContent.trim(), b.left, b.right];
                  });
                  return {rand: n.scrollWidth - n.clientWidth, links: r,
                          seite: document.documentElement.scrollWidth};
                }"""
            )
        finally:
            ctx.close()
    namen = [n for n, _, _ in m["links"]]
    assert "Promo" in namen and len(namen) >= 5, namen
    for name, links, rechts in m["links"]:
        assert links >= -0.5 and rechts <= breite + 0.5, (breite, name, links, rechts)
    assert m["rand"] <= 1, (breite, "die Leiste läuft über", m["rand"])
    assert m["seite"] <= breite, (breite, m["seite"])


def _bildzeile_html(url: str) -> str:
    """Das Gegenprobe-Bild eines Belegs (`bildzeile` der echten Vorlage, ohne
    Ausschnitt: `a.gr-pb-bildlink`) und das ganze Bild eines Verlaufspunkts
    (`a.gr-zr-rs-bild`, Form wie `geraete_verlauf_belege`)."""
    import jinja2

    from telco_radar.report import html as seite

    vorlagen = Path(seite.__file__).parent / "templates"
    env = jinja2.Environment(loader=jinja2.FileSystemLoader(str(vorlagen)))
    makro = env.get_template("_geraete_preisbeleg.html.j2").module.bildzeile
    zeile = makro(
        {
            "konfig": {
                "url": url,
                "ausschnitt": None,
                "art": "Gegenprobe",
                "datum": "23.11.2026",
                "zeigt": None,
                "scheiben": None,
                "ordnet_zu": True,
            }
        },
        "Telekom",
    )
    return (
        f"<div class='gr-pb-screenshot'>{zeile}</div>"
        "<div class='gr-zr-rscreens'>"
        f"<a class='gr-zr-rs-bild' href='{url}2' target='_blank' rel='noopener'>"
        f"<img src='{url}2' alt='Verlauf' loading='lazy' width='240'></a></div>"
    )


@pytest.mark.parametrize("breite", FORMATE)
def test_auch_die_links_ganzer_bilder_oeffnen_die_ansicht(chromium, tmp_path, breite):
    url = "https://github.com/Antonio20045/telco_radar/releases/download/belege-2026-11-23/a.webp"
    html = _bildzeile_html(url)
    assert "gr-pb-bildlink" in html and "gr-zr-rs-bild" in html, html
    wurzel = _verlauf_seite(tmp_path, html)
    with _server(wurzel) as basis:
        s = Sitzung(chromium, basis, breite)
        s.png = _bild((30, 200, 30), (640, 400))
        try:
            s.seite.goto(f"{basis}/verlauf.html")
            s.seite.wait_for_function(
                "[...document.images].every(i => i.complete && i.naturalWidth > 0)"
            )
            for klasse, erwartet in (
                ("gr-pb-bildlink", url),
                ("gr-zr-rs-bild", url + "2"),
            ):
                s.seite.locator(f"a.{klasse}").click()
                s.seite.wait_for_function(JS_OFFEN)
                a = _ansicht(s)
                assert a["bildsrc"] == erwartet and a["sichtbar"], (klasse, a)
                assert not s.seite.locator(".gr-lb .gr-lb-umschalter").is_visible()
                s.seite.keyboard.press("Escape")
            assert s.neue_seiten == [] and s.heruntergeladen == []
            assert s.meldungen == [], s.meldungen
        finally:
            s.schliesse()


def test_der_messbild_link_ohne_bild_oeffnet_die_ansicht(chromium, tmp_path):
    """`a.gr-pb-zusatz` („Messbild vom ...“, `bildzeile` der echten Vorlage) ist ein
    reiner Textlink auf die Release-Adresse, ohne <img>: auch er öffnet die Ansicht."""
    import jinja2

    from telco_radar.report import html as seite

    url = "https://github.com/Antonio20045/telco_radar/releases/download/belege-2026-11-23/m.webp"
    vorlagen = Path(seite.__file__).parent / "templates"
    env = jinja2.Environment(loader=jinja2.FileSystemLoader(str(vorlagen)))
    makro = env.get_template("_geraete_preisbeleg.html.j2").module.bildzeile
    zeile = str(
        makro(
            {
                "konfig": None,
                "konfig_fehlt": "kein Bild",
                "zusatz": {"url": url, "datum": "23.11.2026"},
            },
            "Telekom",
        )
    )
    assert "gr-pb-zusatz" in zeile and url in zeile and "<img" not in zeile, zeile
    wurzel = _verlauf_seite(tmp_path, f"<div class='gr-pb-screenshot'>{zeile}</div>")
    with _server(wurzel) as basis:
        s = Sitzung(chromium, basis, 390)
        try:
            s.seite.goto(f"{basis}/verlauf.html")
            s.seite.locator("a.gr-pb-zusatz").click()
            s.seite.wait_for_function(JS_OFFEN)
            a = _ansicht(s)
            assert a["bildsrc"] == url and a["sichtbar"], a
            assert "Messbild" in s.seite.locator(".gr-lb .gr-lb-titel").inner_text()
            assert s.seite.url.endswith("/verlauf.html")
            s.seite.wait_for_timeout(200)
            assert s.neue_seiten == [] and s.heruntergeladen == []
            assert s.meldungen == [], s.meldungen
        finally:
            s.schliesse()


@pytest.mark.parametrize("breite", (620, 610, 605))
def test_die_navigation_bricht_nur_um_wenn_sie_nicht_passt(
    bogen_site, chromium, breite
):
    """Von 601 bis 620 px passt die Leiste einzeilig: kein Umbruch, kein Überlauf."""
    with _server(bogen_site) as basis:
        ctx = chromium.new_context(viewport={"width": breite, "height": 800})
        try:
            p = ctx.new_page()
            p.goto(f"{basis}/index.html")
            p.wait_for_timeout(300)
            m = p.evaluate(
                """() => {
                  const n = document.querySelector('nav.navi');
                  return {rand: n.scrollWidth - n.clientWidth,
                          oben: [...n.querySelectorAll('a')].map(
                            a => Math.round(a.getBoundingClientRect().top))};
                }"""
            )
        finally:
            ctx.close()
    assert m["rand"] <= 1, (breite, m)
    assert len(set(m["oben"])) == 1, (breite, "die Leiste ist umgebrochen", m["oben"])
