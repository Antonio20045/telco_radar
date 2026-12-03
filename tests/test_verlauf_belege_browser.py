"""Der Screenshot-Beleg im Panel des Preisverlaufs - im echten Chromium.

Sichtbarkeit wird im Browser gemessen (computed display, Boxhöhe), nicht am Attribut
(``src/telco_radar/report/CLAUDE.md``). Ein Klick auf den Punkt einer Messung mit
Belegbezug zeigt ihre Screenshots, bei Preisänderung auch die des Tages davor; auf
390 px läuft nichts über. Feste Daten, nie das heutige Datum.
"""

from __future__ import annotations

import contextlib
import functools
import http.server
import json
import socket
import threading
from datetime import date

import pytest
from test_geraete_zeitreihe_ansicht import HEUTE, baue
from test_verlauf_belege import K13A, K13B, K14, bezug, bogen, historie_aendern

from telco_radar import beleg_archiv
from telco_radar.beleg_manifest import MANIFEST_NAME, baue_manifest, schreibe
from telco_radar.beleg_regeln import tages_tag
from telco_radar.report.html import render_site


def baue_site(tmp_path):
    root, state = baue(tmp_path)
    historie_aendern(state, bezug)
    gh = {tages_tag(date(2026, 9, 14)): [bogen("2026-09-14", K14)]}
    schreibe(state / MANIFEST_NAME, baue_manifest(gh, date(2026, 9, 16)))
    archiv = baue_manifest(
        {tages_tag(date(2026, 9, 13)): [bogen("2026-09-13", K13A, K13B)]},
        date(2026, 9, 16),
        fenster=False,
    )
    beleg_archiv.schreibe_tag(
        state / beleg_archiv.ARCHIV_NAME, "2026-09-13", archiv["belege"]
    )
    reports = root / "data" / "reports"
    reports.mkdir(parents=True, exist_ok=True)
    (reports / f"{HEUTE}.json").write_text(
        json.dumps({"date": HEUTE, "language": "de", "briefing_md": "## A\n\n- x\n"}),
        encoding="utf-8",
    )
    (reports / f"{HEUTE}.md").write_text("# B\n", encoding="utf-8")
    site = root / "site"
    render_site(site, reports)
    return site


@contextlib.contextmanager
def server(site):
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    handler = functools.partial(
        http.server.SimpleHTTPRequestHandler, directory=str(site)
    )
    httpd = http.server.ThreadingHTTPServer(("127.0.0.1", port), handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    try:
        yield f"http://127.0.0.1:{port}"
    finally:
        httpd.shutdown()


@pytest.fixture(scope="module")
def seite_im_browser(tmp_path_factory, chromium):
    site = baue_site(tmp_path_factory.mktemp("belegverlauf"))
    with server(site) as basis:
        yield chromium, basis


MESSEN = """() => {
  const p = document.getElementById('gr-zr-panel');
  const b = p.querySelector('.gr-zr-rscreens');
  if (!b) return null;
  const sicht = e => { const r = e.getBoundingClientRect(),
    cs = getComputedStyle(e);
    return cs.display !== 'none' && r.height > 0 && r.width > 0; };
  return {
    sichtbar: sicht(b),
    bilder: [...b.querySelectorAll('.gr-ausschnitt')].filter(sicht).length,
    links: [...b.querySelectorAll('a')].map(a => a.getAttribute('href')),
    titel: [...b.querySelectorAll('.gr-zr-rs-titel')].map(e => e.textContent),
    ueberlauf: document.documentElement.scrollWidth > window.innerWidth,
    text: b.textContent.replace(/\\s+/g, ' ')
  };
}"""


@pytest.mark.parametrize("breite,hoehe,touch", [(1440, 900, False), (390, 844, True)])
def test_klick_auf_den_punkt_zeigt_seine_screenshots_sichtbar(
    seite_im_browser, breite, hoehe, touch
):
    browser, basis = seite_im_browser
    kontext = browser.new_context(
        viewport={"width": breite, "height": hoehe}, has_touch=touch
    )
    try:
        seite = kontext.new_page()
        seite.goto(f"{basis}/geraete.html", wait_until="load")
        seite.wait_for_timeout(250)
        punkt = seite.locator(
            "circle.gr-zr-hit[data-anb='Vodafone'][data-m='2026-09-14']"
        )
        punkt.first.dispatch_event("click")
        seite.wait_for_timeout(300)
        mess = seite.evaluate(MESSEN)
        assert mess is not None, "Panel ohne Screenshot-Block"
        assert mess["sichtbar"] is True and mess["ueberlauf"] is False
        assert mess["bilder"] >= 1
        assert all("github.com/Antonio20045" in h for h in mess["links"]), mess
        assert "Screenshot vom 14.09.2026" in mess["text"]
        assert mess["titel"][-1].startswith("Davor, 13.09.2026"), mess["titel"]
    finally:
        kontext.close()
