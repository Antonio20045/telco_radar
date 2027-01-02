"""Die Marken des Laufs ersetzen keinen schärferen Vermerk (Prüferbefund PR 211).

Quarantäne und `veraltet 17` waren nie ein gültiger Vergleich; „nicht lieferbar“ und
„nicht mehr im Angebot“ gelten nur für heute und ließen den Punkt in der Zeitreihe
zeichnen (echter Fall: Pixel 11 Pro 256, Saturn/MM o2-Netz, 21.11. 794,70 €).
"""

from __future__ import annotations

import json

import pytest
import test_geraete_zeitreihe_ansicht as basis

from telco_radar.geraete_config import lade_katalog, lade_quellen
from telco_radar.report import geraete_sortiment, geraete_view, geraete_zeitreihe

HEUTE = basis.HEUTE
MARKEN = ["nicht_lieferbar_am", "nicht_mehr_im_angebot_am"]


def _satz(pruefung, feld):
    return {"id": "x", "abgerufen_am": "2026-09-14", "pruefung": pruefung, feld: HEUTE}


@pytest.mark.parametrize("feld", MARKEN)
@pytest.mark.parametrize(
    "vermerk", ["quarantaene 11", "quarantaene 3 11", "veraltet 17", "unbekannt x"]
)
def test_schaerferer_vermerk_bleibt(feld, vermerk):
    (aus,) = geraete_sortiment.markiere_ohne_angebot([_satz(vermerk, feld)])
    assert aus["pruefung"] == vermerk


@pytest.mark.parametrize("feld", MARKEN)
@pytest.mark.parametrize("vermerk", ["gueltig", None, "veraltet 16"])
def test_gegenprobe_gueltige_zeile_bekommt_die_marke(feld, vermerk):
    (aus,) = geraete_sortiment.markiere_ohne_angebot([_satz(vermerk, feld)])
    assert aus["pruefung"] in ("veraltet 19", "veraltet 20")


@pytest.mark.parametrize("feld", MARKEN)
def test_tafel_lies_haelt_die_quarantaene(feld, tmp_path):
    (aus,) = geraete_sortiment.lies(
        [_satz("quarantaene 11", feld)], tmp_path / "data" / "state", HEUTE
    )
    assert aus["pruefung"] == "quarantaene 11"


def _paar(tmp_path, feld):
    root, state = basis.baue(tmp_path)
    datei = state / "geraete_tco.json"
    d = json.loads(datei.read_text("utf-8"))
    for b in d["buendel"]:
        if b["anbieter"] == "Vodafone":
            b["abgerufen_am"] = "2026-09-14"
            b["pruefung"] = "quarantaene 11"
            if feld:
                b[feld] = HEUTE
    datei.write_text(json.dumps(d), "utf-8")
    g = geraete_view.aufbereiten(
        state, lade_quellen(root), lade_katalog(root), heute=HEUTE
    )
    a = geraete_zeitreihe.aufbereiten(
        state, basis.nur_historie(g["tco"]), heute=HEUTE
    )
    return next(
        p
        for p in a["paare"]
        if p["modell"] == "apple-iphone-17-pro-256"
        and p["band"] == "xs"
        and p["laufzeit"] == 24
    )


@pytest.mark.parametrize("feld", MARKEN)
def test_quarantaenierter_punkt_wird_nicht_gezeichnet(tmp_path, feld):
    assert "Vodafone" not in _paar(tmp_path / "a", None)["anbieter"], "Voraussetzung"
    assert "Vodafone" not in _paar(tmp_path / "b", feld)["anbieter"], (
        f"quarantänierte Messung gezeichnet, weil {feld} den Vermerk ersetzt"
    )
