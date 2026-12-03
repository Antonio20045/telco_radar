"""Bildfolge 1&1: Die feste Preisleiste verdeckt den Kasten der Raten nicht.

Probe 24.11.2026 (Fenster 1280 x 900, iPhone 17 Pro): Der Kasten „Wie möchten Sie Ihr
Smartphone bezahlen?“ liegt so tief auf der Seite, dass die Seite ihn nicht weiter nach
oben rollen kann; die Preisleiste (rund 145 px hoch, fest am unteren Fensterrand)
verdeckte den unteren Teil mit Fix- und Flex-Rate. Die Laufzeit-Regel stellt das Fenster
darum höher (`hoehe`, wie die Tarif-Regel). Die Seite hier ist ein Nachbau mit denselben
Maßen (Kasten 473 px, Leiste 143 px, Seitenende kurz hinter dem Kasten).
"""

from __future__ import annotations

import io
from dataclasses import replace
from pathlib import Path

import pytest
import yaml
from PIL import Image

from telco_radar.collect.geraete.klickbildfolge import schnappe
from telco_radar.collect.geraete.klickkarte import klickkarte_aus_daten

WURZEL = Path(__file__).parent.parent
KARTEN = ("1und1", "1und1-flex")
FENSTER = {"width": 1280, "height": 900}
LEISTE = (255, 0, 0)
SEITE = """<body style="margin:0;background:#fff">
<div style="height:500px"></div>
<div class="contract-toggle" style="height:473px;width:419px;margin-left:431px;
background:#cde">Kasten der Raten</div>
<div style="height:40px"></div>
<section style="position:fixed;left:0;right:0;bottom:0;height:143px;
background:rgb(255,0,0)">Preisleiste</section></body>"""


@pytest.fixture(scope="module", params=KARTEN)
def regel(request):
    roh = yaml.safe_load(
        (WURZEL / "config" / "klickkarten" / f"{request.param}.yaml").read_text()
    )
    karte = klickkarte_aus_daten(roh, f"{request.param}.yaml")
    return karte.bildfolge_regeln["laufzeit"]


def _leiste_im_bild(chromium, hoehe) -> int:
    seite = chromium.new_page(viewport=dict(FENSTER))
    try:
        seite.set_content(SEITE)
        bild = schnappe(seite, ".contract-toggle", "laufzeit", 5000, None, None, hoehe)
    finally:
        seite.close()
    assert not isinstance(bild, str), bild
    with Image.open(io.BytesIO(bild.png)) as png:
        rgb = png.convert("RGB")
        farben = dict((f, n) for n, f in rgb.getcolors(rgb.width * rgb.height))
        return farben.get(LEISTE, 0)


def test_die_laufzeit_regel_hat_eine_hoehe_ueber_dem_fenster_ohne_leiste(regel):
    assert regel.hoehe is not None and regel.hoehe >= 1000


def test_mit_der_hoehe_der_karte_ragt_die_preisleiste_nicht_ins_bild(chromium, regel):
    assert _leiste_im_bild(chromium, regel.hoehe) == 0


def test_ohne_die_hoehe_verdeckt_die_preisleiste_den_kasten(chromium, regel):
    """Gegenprobe: im Fenster von 900 px liegt die Leiste über dem Kasten."""
    assert _leiste_im_bild(chromium, replace(regel, hoehe=None).hoehe) > 10_000
