"""Lieferzeiten: gefälschte Shopseiten hinein, gelesene Seite heraus.

Nur ``_messe`` und ``_seite`` kennen den Code des Bereichs; der letzte Test baut die
ganze Website.
"""

from __future__ import annotations

import json
import shutil
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
import yaml
from bs4 import BeautifulSoup

from telco_radar import lieferzeit
from telco_radar.report import html

JETZT = datetime(2026, 12, 27, 9, tzinfo=UTC)
ALPHA = "https://alpha.test/geraet"
BETA = "https://beta.test/geraet"
GAMMA = "https://gamma.test/geraet"
WARENKORB = f"""
test_plz: "40213"
produkte:
  - {{ref: geraet, name: Testgerät, variante: 256 GB}}
anbieter:
  - marke: Gamma
    seiten: [{{produkt: geraet, url: "{GAMMA}"}}]
  - marke: Alpha
    ident: Video-Ident
    getrennte_sendung: true
    seiten: [{{produkt: geraet, url: "{ALPHA}"}}]
  - marke: Beta
    seiten: [{{produkt: geraet, url: "{BETA}"}}]
"""


def _messe(wurzel: Path, antworten: dict[str, str], jetzt: datetime = JETZT) -> dict:
    """Misst den Warenkorb; eine Adresse ohne Antwort ist nicht erreichbar."""

    def hole(url: str) -> str:
        if url not in antworten:
            raise OSError("nicht erreichbar")
        return antworten[url]

    return lieferzeit.messe(wurzel, hole, jetzt)


def _seite(wurzel: Path) -> BeautifulSoup:
    """Die Lieferzeit-Seite, wie sie nach den bisherigen Messungen aussieht."""
    werte = lieferzeit.ansicht(wurzel, ersatz_stand="")
    vorlage = html._env().get_template("lieferzeit/seite.html.j2")
    return BeautifulSoup(vorlage.render(prefix="", lieferzeit=werte), "html.parser")


def _messe_taeglich(wurzel: Path, antworten: list[dict[str, str]]) -> None:
    for tag, antwort in enumerate(antworten):
        _messe(wurzel, antwort, JETZT + timedelta(days=tag))


def _unlesbare_messdatei(wurzel: Path) -> Path:
    datei = wurzel / "data/state/lieferzeit.json"
    datei.parent.mkdir(parents=True)
    datei.write_text("{halb geschrieben", "utf-8")
    return datei


def _text(element) -> str:
    return " ".join(element.get_text(" ").split())


def _zelle(seite: BeautifulSoup, anbieter="Alpha", produkt="Testgerät"):
    """Das Feld, in dem sich Zeile (Produkt) und Spalte (Anbieter) treffen."""
    spalten = [_text(s) for s in seite.select(".lz-kopf .lz-feld")]
    zeilen = {_text(z.b): z.select(".lz-feld") for z in seite.select(".lz-zeile")}
    return zeilen[produkt][spalten.index(anbieter)]


@pytest.fixture
def wurzel(tmp_path: Path) -> Path:
    (tmp_path / "config").mkdir()
    (tmp_path / "config/lieferzeit_warenkorb.yaml").write_text(WARENKORB, "utf-8")
    return tmp_path


@pytest.mark.parametrize(
    "shopseite, angezeigt, kennzeichnung",
    [
        ("Sofort lieferbar, Lieferzeit 1-3 Werktage", "1–3 Tage", "sofort"),
        ("Sofort lieferbar", "sofort", "sofort"),
        ("Lieferzeit 4 Tage", "4 Tage", "verzoegert"),
        ("Lieferzeit ca. 14 Tage", "14 Tage", "verzoegert"),
        ("Nicht auf Lager (Lieferzeit ca. 14 Tage)", "14 Tage", "verzoegert"),
        ("Versand in 2 bis 4 Wochen", "14–28 Tage", "verzoegert"),
        ("Lieferzeit 90 Tage", "90 Tage", "verzoegert"),
        ("Derzeit nicht lieferbar", "nicht lieferbar", "nein"),
        ("Widerruf 14 Tage · Lieferzeit 2 Tage", "2 Tage", "sofort"),
    ],
)
def test_besucher_liest_die_lieferzeit_der_shopseite(
    wurzel, shopseite, angezeigt, kennzeichnung
):
    _messe(wurzel, {ALPHA: f"<p>{shopseite}</p>"})
    wert = _zelle(_seite(wurzel)).select_one(".lz-wert")
    assert wert is not None, f"erwartet {angezeigt!r}, gezeigt wird kein Wert"
    assert (_text(wert), wert["class"]) == (
        angezeigt,
        ["lz-wert", f"lz-{kennzeichnung}"],
    )


@pytest.mark.parametrize(
    "shopseite",
    [
        "<p>Tolles Handy</p>",
        "<p>Vertragslaufzeit 24 Monate, Widerruf 14 Tage</p>",
        "<p>Lieferzeit 14 Tage, sonst {DELIVERY_TIME} Tage</p>",
        "<script>'Lieferzeit 14 Tage'</script>",
        "<noscript>Lieferzeit 14 Tage</noscript>",
        "<p>Lieferzeit 91 Tage</p>",
        "<p>Lieferzeit ca. 200 Tage</p>",
    ],
)
def test_ohne_brauchbare_angabe_steht_nicht_erfasst(wurzel, shopseite):
    _messe(wurzel, {ALPHA: shopseite})
    assert _text(_zelle(_seite(wurzel))) == "nicht erfasst"


VERSAND = {
    "deliveryTime": {
        "handlingTime": {"minValue": 1, "maxValue": 1},
        "transitTime": {"minValue": 1, "maxValue": 2},
    }
}


@pytest.mark.parametrize(
    "angebot, angezeigt, kennzeichnung, belegstufe",
    [
        ({"shippingDetails": VERSAND}, "2–3 Tage", "lz-sofort", "hoch"),
        ({"price": 1}, "14 Tage", "lz-verzoegert", "niedrig"),
    ],
    ids=["mit schema.org-Lieferzeit", "schema.org ohne Versandangabe"],
)
def test_schema_org_gilt_vor_dem_fliesstext(
    wurzel, angebot, angezeigt, kennzeichnung, belegstufe
):
    daten = json.dumps({"@type": "Product", "offers": angebot})
    shopseite = (
        f'<script type="application/ld+json">{daten}</script><p>Lieferzeit 14 Tage</p>'
    )
    _messe(wurzel, {ALPHA: shopseite})
    zelle = _zelle(_seite(wurzel))
    wert = zelle.select_one(".lz-wert")
    assert (_text(wert), wert["class"][-1]) == (angezeigt, kennzeichnung)
    assert f"Beleg: {belegstufe}" in _text(zelle)


@pytest.mark.parametrize(
    "stelle, erwartet",
    [
        (".page-date", "Stand 29.12.2026"),
        (".lz-zeile .lz-produkt", "Testgerät 256 GB"),
        (".lz-roh", "„Lieferzeit 1-3 Werktage“"),
        (".lz-quelle", "28.12.2026 · Beleg: niedrig"),
        (f'.lz-quelle a[href="{ALPHA}"]', "Seite"),
        ('.lz-punkt.lz-verzoegert[title="27.12.2026: 5 Tage"]', ""),
        ('.lz-punkt.lz-sofort[title="28.12.2026: 3 Tage"]', ""),
        (".lz-grenzen", "Ident: Video-Ident · Gerät und SIM getrennt"),
    ],
)
def test_besucher_kann_jede_zahl_nachpruefen(wurzel, stelle, erwartet):
    nicht_erreichbar = {}
    erster, zweiter = {ALPHA: "Lieferzeit 5 Tage"}, {ALPHA: "Lieferzeit 1-3 Werktage"}
    _messe_taeglich(wurzel, [erster, zweiter, nicht_erreichbar])
    gefunden = _seite(wurzel).select_one(stelle)
    assert gefunden is not None, f"{stelle} fehlt auf der Seite"
    assert erwartet in _text(gefunden)


def test_unbrauchbare_messung_laesst_den_letzten_wert_stehen(wurzel):
    _messe_taeglich(
        wurzel, [{ALPHA: "Lieferzeit 3 Tage"}, {ALPHA: "Lieferzeit 200 Tage"}]
    )
    seite = _seite(wurzel)
    assert _text(_zelle(seite).select_one(".lz-wert")) == "3 Tage"
    assert "aktuell 1 Messungen in Quarantäne" in _text(seite)


@pytest.mark.parametrize(
    "messungen, markiert",
    [
        ("2 Tage, 21 Tage", True),
        ("5 Tage, 10 Tage", True),
        ("2 Tage, 21 Tage, unbekannt", True),
        ("2 Tage, 21 Tage, nicht lieferbar", True),
        ("2 Tage, nicht lieferbar, 21 Tage", True),
        ("21 Tage", False),
        ("20 Tage, 21 Tage", False),
        ("2 Tage, 20 Tage, 21 Tage", False),
        ("6 Tage, 10 Tage", False),
        ("3 Tage, 9 Tage", False),
        ("21 Tage, 2 Tage", False),
    ],
)
def test_nur_ein_sprung_auf_lange_lieferzeit_ist_markiert(wurzel, messungen, markiert):
    _messe_taeglich(wurzel, [{ALPHA: f"Lieferzeit {m}"} for m in messungen.split(", ")])
    assert ("lz-engpass" in _zelle(_seite(wurzel))["class"]) is markiert


def test_nicht_erreichbarer_shop_haelt_die_anderen_nicht_auf(wurzel):
    bilanz = _messe(wurzel, {BETA: "Lieferzeit 2 Tage", GAMMA: "keine Angabe"})
    erwartet = {"seiten": 3, "gemessen": 1, "quarantaene": 1, "fehler": 1}
    assert {name: bilanz[name] for name in erwartet} == erwartet
    wert = _zelle(_seite(wurzel), "Beta").select_one(".lz-wert")
    assert _text(wert) == "2 Tage"


def test_die_anbieter_stehen_alphabetisch(wurzel):
    _messe(wurzel, dict.fromkeys([ALPHA, BETA, GAMMA], "Lieferzeit 2 Tage"))
    assert _text(_seite(wurzel).select_one(".lz-kopf")) == "Produkt Alpha Beta Gamma"


def _sichtbarer_anbieter(seite) -> list[str]:
    """Je Feld der Name, den das Stylesheet davorsetzt; leer, wenn keiner erscheint."""
    return seite.eval_on_selector_all(
        ".lz-zeile .lz-feld",
        """felder => felder.map(feld => {
            const inhalt = getComputedStyle(feld, '::before').content;
            return inhalt === 'none' ? '' : inhalt.replaceAll('"', '');
        })""",
    )


@pytest.mark.parametrize(
    "breite, kopfzeile, am_wert",
    [(390, False, ["Alpha", "Beta", "Gamma"]), (1440, True, ["", "", ""])],
    ids=["Telefon", "Schreibtisch"],
)
def test_der_anbieter_steht_am_telefon_an_jedem_wert_sonst_in_der_kopfzeile(
    wurzel, chromium, breite, kopfzeile, am_wert
):
    _messe(wurzel, {ALPHA: "Lieferzeit 2 Tage", BETA: "", GAMMA: "Lieferzeit 9 Tage"})
    (wurzel / "data/reports").mkdir()
    html.render_site(wurzel / "site", wurzel / "data/reports")
    seite = chromium.new_page(viewport={"width": breite, "height": 844})
    try:
        seite.goto((wurzel / "site/lieferzeit.html").as_uri())
        assert seite.locator(".lz-kopf").is_visible() is kopfzeile
        assert _sichtbarer_anbieter(seite) == am_wert
    finally:
        seite.close()


def test_besucher_liest_dass_taeglich_gemessen_wird(wurzel):
    _messe(wurzel, {ALPHA: "Lieferzeit 2 Tage"})
    einleitung = _text(_seite(wurzel).select_one(".page-hero .page-lead"))
    assert "täglich gemessen" in einleitung
    assert "die Woche" not in einleitung


def test_von_121_messungen_bleiben_die_juengsten_120(wurzel):
    alt = {ALPHA: "keine Angabe", BETA: "Lieferzeit 5 Tage"}
    neu = {ALPHA: "keine Angabe", BETA: "Lieferzeit 7 Tage"}
    _messe_taeglich(wurzel, [alt] * 120 + [neu])
    seite = _seite(wurzel)
    assert "aktuell 120 Messungen in Quarantäne" in _text(seite)
    assert _text(_zelle(seite, "Beta").select_one(".lz-wert")) == "7 Tage"


def test_der_verlauf_zeigt_die_letzten_14_messungen(wurzel):
    _messe_taeglich(wurzel, [{ALPHA: f"Lieferzeit {n} Tage"} for n in range(1, 16)])
    punkte = _zelle(_seite(wurzel)).select(".lz-punkt")
    gezeigt = [punkt["title"].split(": ")[1] for punkt in punkte]
    assert gezeigt == [f"{n} Tage" for n in range(2, 16)]


def test_ohne_warenkorb_sagt_die_seite_dass_noch_nichts_gemessen_ist(tmp_path):
    _messe(tmp_path, {})
    assert "Noch keine Messung" in _text(_seite(tmp_path))


def test_ist_kein_shop_erreichbar_ist_noch_nichts_gemessen(wurzel):
    _messe(wurzel, {})
    assert "Noch keine Messung" in _text(_seite(wurzel))


def test_der_ausgelieferte_warenkorb_wird_vollstaendig_gezeigt(wurzel):
    """Jede Adresse meldet eine eigene Zahl; sie muss im richtigen Feld stehen."""
    echt = Path(__file__).parents[1] / "config/lieferzeit_warenkorb.yaml"
    shutil.copy(echt, wurzel / "config")
    korb = yaml.safe_load(echt.read_text("utf-8"))
    namen = {p["ref"]: p["name"] for p in korb["produkte"]}
    shops = [(a["marke"], s) for a in korb["anbieter"] for s in a["seiten"]]
    _messe(wurzel, {s["url"]: f"Lieferzeit {n} Tage" for n, (_, s) in enumerate(shops)})
    seite = _seite(wurzel)
    for n, (marke, shop) in enumerate(shops):
        zelle = _zelle(seite, marke, namen[shop["produkt"]])
        assert f"Lieferzeit {n} Tage" in _text(zelle), f"{marke}: {shop['url']}"
    assert f"Postleitzahl {korb['test_plz']}" in _text(seite)
    for anbieter in korb["anbieter"]:
        assert f"{anbieter['marke']} Ident: {anbieter['ident']}" in _text(seite)


def test_die_gebaute_website_zeigt_den_gemessenen_wert(wurzel):
    _messe(wurzel, {ALPHA: "Lieferzeit 2 Tage"})
    (wurzel / "data/reports").mkdir()
    html.render_site(wurzel / "site", wurzel / "data/reports")
    gebaut = (wurzel / "site/lieferzeit.html").read_text("utf-8")
    zelle = _zelle(BeautifulSoup(gebaut, "html.parser"))
    assert _text(zelle.select_one(".lz-wert")) == "2 Tage"


def test_unlesbare_messdatei_bleibt_liegen_und_wird_nicht_ueberschrieben(wurzel):
    datei = _unlesbare_messdatei(wurzel)
    with pytest.raises(ValueError):
        _messe(wurzel, {ALPHA: "Lieferzeit 2 Tage"})
    assert datei.read_text("utf-8") == "{halb geschrieben"


def test_unlesbare_messdatei_nennt_die_seite_als_ausfall(wurzel):
    _unlesbare_messdatei(wurzel)
    (wurzel / "data/reports").mkdir()
    ausfaelle = html.render_site(wurzel / "site", wurzel / "data/reports")
    seite = _text(
        BeautifulSoup(
            (wurzel / "site/lieferzeit.html").read_text("utf-8"), "html.parser"
        )
    )
    assert "Lieferzeiten" in [ausfall.teil for ausfall in ausfaelle]
    assert "Nicht neu gebaut: Lieferzeiten" in seite
    assert "Noch keine Messung" not in seite, "ein Ausfall ist kein leeres Ergebnis"
