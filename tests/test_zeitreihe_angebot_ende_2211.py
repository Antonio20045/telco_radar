"""Zeitreihe: Vortagsmessungen eines nicht mehr genannten Angebots bleiben stehen.

Prüferbefund PR 211: die Zeitreihe filterte jeden Historienpunkt mit dem HEUTIGEN
``zaehlt`` des Bündels; ein am Ende markiertes Angebot (``nicht_mehr_im_angebot_am``,
ebenso ``nicht_lieferbar_am``) verlor so die ganze Linie samt echter Messungen.
Es gilt die Rückschau je Punkt (``zaehlt_am_tag``): die Linie endet am letzten Abruftag.
"""

from __future__ import annotations

import json

import pytest
import test_geraete_zeitreihe_ansicht as basis

from telco_radar.geraete_config import lade_katalog, lade_quellen
from telco_radar.report import geraete_view, geraete_zeitreihe

HEUTE = basis.HEUTE
LETZTER_ABRUF = "2026-09-14"


def _paar(tmp_path, feld: str | None) -> dict:
    root, state = basis.baue(tmp_path)
    datei = state / "geraete_tco.json"
    d = json.loads(datei.read_text("utf-8"))
    for b in d["buendel"]:
        if b["anbieter"] == "Vodafone":
            b["abgerufen_am"] = LETZTER_ABRUF
            if feld:
                b[feld] = HEUTE
    datei.write_text(json.dumps(d), "utf-8")
    g = geraete_view.aufbereiten(
        state, lade_quellen(root), lade_katalog(root), heute=HEUTE
    )
    a = geraete_zeitreihe.aufbereiten(state, g["tco"], heute=HEUTE)
    return next(
        p
        for p in a["paare"]
        if p["modell"] == "apple-iphone-17-pro-256"
        and p["band"] == "xs"
        and p["laufzeit"] == 24
    )


@pytest.mark.parametrize("feld", ["nicht_mehr_im_angebot_am", "nicht_lieferbar_am"])
def test_vortagsmessungen_bleiben_in_der_zeitreihe(tmp_path, feld):
    ohne = _paar(tmp_path / "a", None)
    mit = _paar(tmp_path / "b", feld)
    assert "Vodafone" in ohne["anbieter"], "Voraussetzung: Linie ohne Marke"
    assert "Vodafone" in mit["anbieter"], (
        f"ganze Vodafone-Linie verschwunden ({feld}); echte Messungen vor dem "
        f"{LETZTER_ABRUF}: {mit['anbieter']} Punkte {mit['punkte']} vs {ohne['punkte']}"
    )
    assert mit["punkte"] == ohne["punkte"]
