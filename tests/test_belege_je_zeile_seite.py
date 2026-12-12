"""Die gebaute Seite: zu jeder Preiszeile ihr eigenes Bild, ehrlich gezählt.

``render_site`` mit festem Bestand: drei Telekom-Zeilen mit je eigenem Bild (eine
vierte hat keins), Vodafone als Adapterzeile mit gebundener Klick-Messung neben einer
mit benannter Abweichung, congstar mit einem Bild ohne jede Zeile im Bestand. Die Zahl
„mit eigenem Screenshot“ zählt Zeilen; keine Aussage „keine Klick-Messungen“, wo es
Messungen gibt. Feste Daten, nie das heutige Datum (CLAUDE.md Regel 7).
"""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest
import test_beleg_position as pos
import test_geraete_buendel_kopf_zeitraum as kopf_zeitraum
from bs4 import BeautifulSoup

from telco_radar.analyze import beleg_position as grund
from telco_radar.analyze.klick_beleg_bindung import ABWEICHEND, GEBUNDEN
from telco_radar.beleg_manifest import MANIFEST_NAME, baue_manifest, schreibe
from telco_radar.beleg_regeln import KENNUNG_LAENGE, dateiname
from telco_radar.report import geraete_zeilenbelege as zeilen
from telco_radar.report.html import render_site

HEUTE = pos.HEUTE
TAG = pos.TAG
MODELL = pos.MODELL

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


def beleg(n: int) -> str:
    return f"{n:016x}" + "0" * 48


def kennung(n: int) -> str:
    return beleg(n)[:KENNUNG_LAENGE]


def bildname(anbieter_id: str, n: int) -> str:
    name = dateiname(MODELL, anbieter_id, TAG).removesuffix(".webp")
    return f"{name}__preis__{kennung(n)}.webp"


@pytest.fixture(scope="module")
def site(tmp_path_factory) -> Path:
    site = kopf_zeitraum._baue(tmp_path_factory.mktemp("belege_je_zeile"))
    wurzel = site.parent
    state = wurzel / "data" / "state"
    telekom = [
        pos._satz("Telekom", "MagentaMobil S", "tk:klein", lz, rate, beleg(n))
        for n, lz, rate in ((1, 12, 30.0), (2, 24, 14.0), (3, 36, 10.0), (4, 18, 20.0))
    ]
    alt = json.loads((state / "geraete_tco.json").read_text(encoding="utf-8"))
    uebrige = [b for b in alt["buendel"] if b["anbieter"] in ("Vodafone", "congstar")]
    vodafone = [b for b in uebrige if b["anbieter"] == "Vodafone"]
    assert len(vodafone) == 1, "Gegenprobe: die Fixture hat eine Vodafone-Zeile"
    erste = {
        **vodafone[0],
        "sku_id": "apple-iphone-17-pro-256gb-orange",
        "beleg_id": beleg(5),
        "beleg_status": GEBUNDEN,
    }
    zweite = {
        **vodafone[0],
        "id": vodafone[0]["id"] + "-36",
        "laufzeit_monate": 36,
        "geraet_monatsrate": 18.0,
        "beleg_id": beleg(6),
        "beleg_status": ABWEICHEND,
    }
    rest = [b for b in uebrige if b["anbieter"] != "Vodafone"]
    (state / "geraete_tco.json").write_text(
        json.dumps(
            {
                "updated": HEUTE,
                "buendel": [*telekom, erste, zweite, *rest],
                "sim_only": [],
            }
        ),
        encoding="utf-8",
    )
    anhaenge = {
        f"belege-{HEUTE}": [
            *(bildname("telekom", n) for n in (1, 2, 3)),
            bildname("vodafone", 5),
            bildname("congstar", 7),
        ]
    }
    schreibe(state / MANIFEST_NAME, baue_manifest(anhaenge, TAG))
    render_site(site, wurzel / "data" / "reports")
    return site


@pytest.fixture(scope="module")
def seite(site) -> BeautifulSoup:
    return BeautifulSoup(
        (site / "geraete.html").read_text(encoding="utf-8"), "html.parser"
    )


@pytest.fixture(scope="module")
def lager(site) -> BeautifulSoup:
    return BeautifulSoup(
        (site / "data" / "geraete-buendel.html").read_text(encoding="utf-8"),
        "html.parser",
    )


def bilder_von(li) -> list[str]:
    return [
        z.select_one("img[data-src]")["data-src"] for z in li.select(".gr-beleg-zeile")
    ]


@BELEG_XFAIL
def test_jede_telekom_zeile_mit_ihrer_messung_zeigt_ihr_eigenes_bild(seite):
    li = pos._paare(seite)["Telekom"]
    urls = bilder_von(li)
    assert len(urls) == 3, "drei Zeilen mit Bild, die vierte hat keins"
    for n in (1, 2, 3):
        gefunden = [u for u in urls if u.endswith(bildname("telekom", n))]
        assert len(gefunden) == 1, n
    assert li.select(".gr-beleg-grund") == []


@BELEG_XFAIL
def test_jede_bildzeile_nennt_ihren_tarif_und_ihre_raten(seite):
    li = pos._paare(seite)["Telekom"]
    raten = {
        pos._text(z.select_one(".gr-beleg-zu")).split(" · ")[2]
        for z in li.select(".gr-beleg-zeile")
    }
    assert raten == {"12 Raten", "24 Raten", "36 Raten"}


@BELEG_XFAIL
def test_vodafone_adapterzeile_zeigt_das_bild_der_gebundenen_klick_messung(seite):
    """Vorher: „Für dieses Paar liegen keine Klick-Messungen vor“ (falsch, 437 Messungen
    am 22.11.). Jetzt zeigt die gebundene Zeile ihr Bild; die Zeile mit abweichendem
    Preis bleibt ohne Bild."""
    li = pos._paare(seite)["Vodafone"]
    urls = bilder_von(li)
    assert len(urls) == 1 and urls[0].endswith(bildname("vodafone", 5))
    assert "Klick-Messungen vor" not in li.get_text(" ", strip=True)


@BELEG_XFAIL
def test_die_zahl_zaehlt_zeilen_je_anbieter_nur_mit_vollstaendigem_bild(seite, lager):
    """Ein Klick-Streifen zeigt nur den Preisbereich: die Zeile hat ihr Bild (sichtbar),
    zählt aber als Teilbeleg, nicht als „mit vollständigem Screenshot“ (Antonio,
    23.11.2026: der Beleg muss die ausgewählte Kombination zeigen)."""
    n = pos._anzahl(lager)
    satz = seite.select_one("#gr-zeilenquote").get_text(strip=True)
    vollstaendig, _, teil = satz.partition("Teilbeleg")
    zahlen = {
        name: (int(mit), int(gesamt))
        for name, mit, gesamt in re.findall(r"(\w+) (\d+) von (\d+)", vollstaendig)
        if name in {"Telekom", "Vodafone", "congstar"}
    }
    assert zahlen["Telekom"] == (0, n["Telekom"])
    assert zahlen["Vodafone"] == (0, n["Vodafone"])
    assert zahlen["congstar"] == (0, n["congstar"])
    assert f"zusammen 0 von {sum(n.values())}." in vollstaendig
    teile = dict(re.findall(r"(\w+) (\d+)(?: ·|;)", teil))
    assert teile == {"Telekom": "3", "Vodafone": "1"}, teil
    assert n["Telekom"] > 3, "Gegenprobe: die Zeile ohne Bild zählt im Nenner"


def test_ein_bild_ohne_zeile_im_bestand_sagt_es_ohne_keine_klick_messungen(seite):
    """congstar hat ein Bild mit Kennung, der Bestand keine Messung dazu: die Seite
    behauptet nicht, es gäbe keine Klick-Messungen."""
    li = pos._paare(seite)["congstar"]
    (text,) = [g.get_text(strip=True) for g in li.select(".gr-beleg-grund")]
    assert text == zeilen.grund_satz(grund.GRUND_KEINE_ZEILE, HEUTE)
    assert "keine Klick-Messungen" not in seite.get_text(" ", strip=True)


@BELEG_XFAIL
def test_die_zuordnungszeile_nennt_die_farbe_des_bilds_nur_wo_sie_fehlt(seite):
    li = pos._paare(seite)["Vodafone"]
    zu = pos._text(li.select_one(".gr-beleg-zu"))
    assert "Bild: Farbe nicht erfasst, gleicher Preis" in zu
    telekom = pos._paare(seite)["Telekom"]
    assert "Farbe nicht erfasst" not in pos._text(telekom)
