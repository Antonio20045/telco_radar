"""Fehlt die Vodafone-Basis (Tarif M, 24 Raten), nennt die Seite den Grund.

Befund 23.11.2026: Vodafone nahm Mobil M und L aus dem Angebot (Black Week). Alle
Vodafone-Zeilen des Referenzbands tragen `nicht_mehr_im_angebot`, zählen nicht mehr,
und die Seite zeigte „0 Geräte sind über 10 % teurer“, „Kein Gerät“ und „kein Preis“
beim Wettbewerber - eine Aussage, die niemand gemessen hat (harte Regel 6, Clean Code
3 und 4). Die Vergleichsbasis bleibt Tarif M; nur die Lücke bekommt ihren Namen.

Jede Zahl mit Gegenprobe: mit Vodafone-Zeilen im Referenzband bleibt alles wie bisher.
Tests ohne Netz und ohne Uhr.
"""

from __future__ import annotations

import jinja2
import pytest
import test_geraete_hersteller as th
import test_geraete_seite
import test_geraete_teurer as tt
from bs4 import BeautifulSoup

from telco_radar.report import geraete_antwort, geraete_delta_wort, geraete_view
from telco_radar.report import geraete_hersteller as hm
from telco_radar.report import geraete_preisposition_preise as pre
from telco_radar.report import geraete_teurer as gt
from telco_radar.report.html import render_site

ZULETZT = "2026-11-21"
ZULETZT_DE = "21.11.2026"


def _weg(karte: dict, abgerufen: str = ZULETZT) -> dict:
    """Dieselbe Karte, wie die Seite sie nach `nicht_mehr_im_angebot` führt."""
    return {
        **karte,
        "zaehlt": False,
        "nicht_mehr_im_angebot": True,
        "veraltet_pruefung": True,
        "abgerufen_am": abgerufen,
    }


def _modell(kennung: str, vodafone: float | None, *, weg: bool = False) -> dict:
    """Ein Modell: Vodafone M (vorhanden, weg oder gar nicht) gegen congstar M 1000."""
    karten = [tt._karte_m("congstar", "m", 1000.0)]
    if vodafone is not None:
        vf = tt._karte_m("Vodafone", "m", vodafone)
        karten.append(_weg(vf) if weg else vf)
    eigen = {k["band"]: k["gesamt"] for k in karten if k["eigen"]}
    return {
        "id": kennung,
        "karten": [
            k
            if k["eigen"] or "m" not in eigen
            else {**k, "delta": {"betrag": round(k["gesamt"] - eigen["m"], 2)}}
            for k in karten
        ],
    }


def _zeile(modell: dict) -> dict:
    """Die Modellzeile wie `geraete_view` sie führt (Produktionsweg)."""
    return {
        "schluessel": modell["id"],
        "titel": modell["id"].upper(),
        **geraete_delta_wort.ergaenze(geraete_view._tco_spalte(modell), modell),
    }


def _katalog(*spezifikation: tuple[str, float | None, bool]) -> dict:
    return {
        "katalog_modelle": [
            _zeile(_modell(k, vf, weg=weg)) for k, vf, weg in spezifikation
        ],
        "verlauf": {"geraete": []},
    }


def test_vodafone_m_nicht_mehr_im_angebot_ist_eine_benannte_luecke_mit_grund():
    modell = _modell("a", 1500.0, weg=True)
    assert pre.preise_je_anbieter(modell).get("Vodafone") is None
    zustand = pre.eigen_zustand(modell)
    assert zustand["grund"] == pre.NICHT_MEHR_IM_ANGEBOT
    assert zustand["zuletzt"] == ZULETZT


def test_gegenprobe_mit_vodafone_m_zeile_gibt_es_keine_luecke():
    zustand = pre.eigen_zustand(_modell("a", 1500.0))
    assert zustand["grund"] == pre.DA
    assert zustand["zuletzt"] is None


def test_gegenprobe_ganz_ohne_vodafone_zeile_ist_es_nicht_der_grund_weg():
    """Nicht gelesen ist nicht „nicht mehr im Angebot“ (Clean Code 6)."""
    assert pre.eigen_zustand(_modell("a", None))["grund"] == pre.FEHLT


def test_kopfzahl_ohne_vodafone_basis_zeigt_keine_null_sondern_den_grund():
    geraete = _katalog(("a", 1500.0, True), ("b", 1400.0, True), ("c", 1300.0, True))
    teurer = gt.listen(geraete)
    luecke = teurer.get("tarif_luecke")
    assert luecke, "ohne Vodafone-Basis darf die Kopfzahl keine 0 sein"
    assert "Kein Vergleich" in luecke
    assert "Tarif M" in luecke
    assert ZULETZT_DE in luecke
    assert teurer["tarif"] == []


def test_gegenprobe_mit_vodafone_m_zeilen_bleibt_die_zahl_wie_bisher():
    geraete = _katalog(("a", 1500.0, False), ("b", 1400.0, False), ("c", 900.0, False))
    teurer = gt.listen(geraete)
    assert teurer.get("tarif_luecke") is None
    assert [z["id"] for z in teurer["tarif"]] == ["a", "b"]


def test_schwelle_genau_die_haelfte_der_geraete_mit_basis_zaehlt():
    """MIN_BASIS_PROZENT: bei 2 von 4 Geräten mit Vodafone-Basis gilt der Vergleich,
    bei 1 von 4 nicht (und die Zahl der einen wird nicht als Gesamtzahl ausgegeben)."""
    haelfte = _katalog(
        ("a", 1500.0, False),
        ("b", 1500.0, False),
        ("c", 1500.0, True),
        ("d", 1.0, True),
    )
    drittel = _katalog(
        ("a", 1500.0, False), ("b", 1500.0, True), ("c", 1500.0, True), ("d", 1.0, True)
    )
    assert pre.MIN_BASIS_PROZENT == 50
    assert gt.listen(haelfte).get("tarif_luecke") is None
    assert len(gt.listen(haelfte)["tarif"]) == 2
    assert gt.listen(drittel).get("tarif_luecke")
    assert gt.listen(drittel)["tarif"] == []


def test_gegenprobe_modelle_ohne_jede_vodafone_zeile_zaehlen_nicht_in_den_nenner():
    """Ein Gerät, das Vodafone nie führte, ist keine Lücke: 1 vorhanden + 1 weg + 3
    ohne Vodafone ergibt 50 %, der Vergleich gilt."""
    geraete = _katalog(
        ("a", 1500.0, False),
        ("b", 1500.0, True),
        ("c", None, False),
        ("d", None, False),
        ("e", None, False),
    )
    assert gt.listen(geraete).get("tarif_luecke") is None


def test_alle_modelle_ohne_vodafone_zeile_sind_kein_vergleich():
    """Ohne einen einzigen Vodafone-Preis gibt es keine Zahl, auch keine 0; einen
    Grund, den niemand gemessen hat, nennt der Satz nicht."""
    geraete = _katalog(("a", None, False), ("b", None, False))
    teurer = gt.listen(geraete)
    assert "Kein Vergleich" in teurer["tarif_luecke"]
    assert "nicht mehr" not in teurer["tarif_luecke"]
    assert teurer["tarif"] == []


@pytest.fixture
def kopf(tmp_path, monkeypatch):
    def bauen(teurer: dict):
        echt = gt.listen
        monkeypatch.setattr(gt, "listen", lambda g: {**echt(g), **teurer}, raising=True)
        site = test_geraete_seite._baue(tmp_path)
        return BeautifulSoup(
            (site / "geraete.html").read_text(encoding="utf-8"), "html.parser"
        )

    return bauen


def test_seite_nennt_im_kopf_und_in_der_liste_keinen_grund_mehr(kopf):
    """Seit 09.12.2026 steht der Grund (die Lücken-Notiz) weder im Kopf noch in
    der Liste (Antonios Auftrag: keine Lücken-Notizen): Der Held zeigt keine
    Tarif-Kunst und keine große Zahl, die Liste keine Tarif-Spalte; die
    Geräte-Seite zeigt weiter ihre Zahl. Die Lücke selbst steht weiter in den
    Daten (`gt.listen` liefert `tarif_luecke`, geprüft in
    `test_vodafone_m_nicht_mehr_im_angebot_ist_eine_benannte_luecke_mit_grund`)."""
    satz = (
        f"Kein Vergleich: Vodafone bietet Tarif M nicht mehr an "
        f"(zuletzt genannt am {ZULETZT_DE})."
    )
    s = kopf({"tarif": [], "tarif_luecke": satz, "geraet_luecke": None})
    held = s.select_one("h1.gx-held .gx-art--tarif")
    assert held is None, "keine Tarif-Kunst ohne Vergleich"
    liste = s.select_one("#teuer > div.gx-art--tarif")
    assert liste is None, "keine Tarif-Spalte ohne Vergleich"
    assert s.select_one("h1.gx-held .gx-art--geraet b") is not None


def test_gegenprobe_ohne_luecke_steht_die_zahl_im_kopf(kopf):
    s = kopf({"tarif": [], "tarif_luecke": None})
    assert s.select_one("h1.gx-held .gx-art--tarif b").get_text() == "0"
    assert "Kein Gerät" in s.select_one("#teuer > div.gx-art--tarif").get_text()


def _welt_vodafone_m(weg: bool) -> dict:
    """Die Welt des Herstellertests mit `eigen` an den Vodafone-Karten (wie die Seite
    sie führt); `weg`: Vodafone M „nicht mehr im Angebot“ (Messtage der Historie
    bleiben)."""
    welt = th._welt()
    for m in welt["tco"]["modelle"]:
        m["karten"] = [
            (_weg if weg else dict)({**k, "eigen": True})
            if k["anbieter"] == "Vodafone"
            else k
            for k in m["karten"]
        ]
    return welt


def _html(welt: dict) -> tuple[dict, BeautifulSoup]:
    daten = hm.aufbereiten(
        welt["messungen"], welt["tco"], welt["katalog"], "2026-11-01"
    )
    env = jinja2.Environment(
        loader=jinja2.FileSystemLoader(th.VORLAGEN), autoescape=True
    )
    html = env.get_template("_geraete_hersteller.html.j2").render(
        geraete={"hersteller": daten}
    )
    return daten, BeautifulSoup(html, "html.parser")


BASIS_KURZ = "Vodafone-Basis fehlt"
GRUND = f"{BASIS_KURZ} (Tarif M nicht im Angebot)"


def test_diagramm_nennt_den_grund_einmal_statt_kein_preis_je_zeile():
    daten, s = _html(_welt_vodafone_m(weg=True))
    text = " ".join(s.get_text(" ", strip=True).split())
    assert text.count(GRUND) == 1, text
    assert "kein Preis" not in text
    assert "Monats-Preis" not in text
    assert daten["basis_luecke"].startswith(GRUND)


def test_gegenprobe_mit_vodafone_m_bleibt_das_diagramm_wie_bisher():
    daten, s = _html(_welt_vodafone_m(weg=False))
    text = " ".join(s.get_text(" ", strip=True).split())
    assert GRUND not in text
    assert daten.get("basis_luecke") is None
    assert "kein Preis" in text or "kein geprüfter" in text


def _satz(vodafone_karte: dict) -> str:
    eigen = {**vodafone_karte, "sku_id": "sku-vf", "band": "m", "raten_laufzeit": 24}
    fremd = {
        **tt._karte_m("congstar", "m", 1000.0),
        "sku_id": "sku-cs",
        "tarif": "Allnet M",
    }
    modell = {"id": "a", "modell": "Galaxy S26", "karten": [eigen, fremd]}
    return geraete_antwort._antwort_html(
        modell, "m", [fremd], {"label": "M"}, laufzeit=24
    )


def test_antwortsatz_sagt_dass_vodafone_das_band_nicht_anbietet():
    satz = _satz(_weg(tt._karte_m("Vodafone", "m", 1500.0)))
    assert satz.endswith("Vodafone bietet Band M derzeit nicht an.")
    assert "ohne Zahl" not in satz


def test_gegenprobe_andere_luecke_bleibt_ohne_zahl():
    karte = {
        **tt._karte_m("Vodafone", "m", 1500.0),
        "zaehlt": False,
        "quarantaene": True,
    }
    satz = _satz(karte)
    assert "ohne Zahl" in satz
    assert "nicht an" not in satz


@pytest.fixture(scope="module")
def site(tmp_path_factory):
    root = tmp_path_factory.mktemp("kopfzahl")
    ziel = root / "site"
    (root / "reports").mkdir()
    render_site(ziel, root / "reports", cfg=None)
    return ziel


def test_browser_grund_steht_nur_in_der_ansicht_aktuell(chromium, site):
    """`app.js` schreibt beim Zurückschalten auf „Aktuell“ kein „kein Preis“ in die
    Zeilen; in einem Zeitraum (Messtage der Historie) gilt der Satz nicht."""
    d, seite, fehler = th._lade(chromium, site, _welt_vodafone_m(weg=True))
    try:
        with th._server(site) as basis:
            seite.goto(f"{basis}/hm.html", wait_until="load")
            assert fehler == []
            for modus in ("aktuell", "30", "aktuell"):
                seite.click(f"button[data-zeit='{modus}']")
                if modus == "aktuell":
                    assert seite.is_visible("#hm-basis")
                    assert set(th._luecken(seite).values()) == {""}
                    titel = {t for _, t in th._zellenwerte(seite).values()}
                    assert all(BASIS_KURZ in t for t in titel), titel
                else:
                    assert not seite.is_visible("#hm-basis")
    finally:
        seite.close()
