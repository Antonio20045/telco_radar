"""Der Kopfsatz „Kein Vergleich“ nennt die Stufen, die Vodafone nicht mehr anbietet.

Befund der Live-Abnahme 24.11.2026 (Galaxy S26, gewählt Tarifstufe L): der Satz sagte
„Vodafone bietet Tarif M nicht mehr an“, obwohl Vodafone auch L ausgeblendet hat
(`bntPromoHiddenSubscriptions`). Er nennt jetzt jede Stufe, bei der die Vodafone-Basis
fehlt (`basis_luecke`, je Stufe mit derselben Schwelle); die Vergleichsbasis bleibt M.
Gegenproben: nur M weg bleibt der alte Satz, eine Stufe mit Vodafone-Zeile steht nie
im Satz, und ohne Lücke bei M gibt es keinen Satz.
Tests ohne Netz und ohne Uhr.
"""

from __future__ import annotations

import test_geraete_teurer as tt
import test_kopfzahl_ohne_referenztarif as basis

from telco_radar.report import geraete_preisposition_preise as pre
from telco_radar.report import geraete_teurer as gt

ZULETZT_DE = basis.ZULETZT_DE


def _modell(kennung: str, bander: dict[str, str]) -> dict:
    """Vodafone je Stufe: `da` mit Preis, `weg` nicht mehr im Angebot, sonst keine
    Zeile; congstar führt jede genannte Stufe."""
    karten = []
    for band, zustand in bander.items():
        karten.append(tt._karte_m("congstar", band, 1000.0))
        if zustand == "da":
            karten.append(tt._karte_m("Vodafone", band, 1500.0))
        elif zustand == "weg":
            karten.append(basis._weg(tt._karte_m("Vodafone", band, 1500.0)))
    return tt._modell_m(kennung, karten)


def _katalog(*modelle: dict) -> dict:
    return {
        "katalog_modelle": [
            {
                "schluessel": m["id"],
                "titel": m["id"].upper(),
                **basis.geraete_delta_wort.ergaenze(
                    basis.geraete_view._tco_spalte(m), m
                ),
            }
            for m in modelle
        ],
        "verlauf": {"geraete": []},
    }


def _satz(stufen: str) -> str:
    return (
        f"Kein Vergleich: Vodafone bietet Tarif {stufen} nicht mehr an "
        f"(zuletzt genannt am {ZULETZT_DE})."
    )


def test_m_und_l_weg_nennt_beide_stufen():
    geraete = _katalog(
        _modell("a", {"m": "weg", "l": "weg"}), _modell("b", {"m": "weg", "l": "weg"})
    )
    assert gt.listen(geraete)["tarif_luecke"] == _satz("M und L")


def test_nur_m_weg_bleibt_der_alte_satz():
    geraete = _katalog(
        _modell("a", {"m": "weg", "l": "da"}), _modell("b", {"m": "weg", "l": "da"})
    )
    assert gt.listen(geraete)["tarif_luecke"] == _satz("M")


def test_nur_l_weg_ist_keine_luecke_der_vergleichsbasis():
    geraete = _katalog(
        _modell("a", {"m": "da", "l": "weg"}), _modell("b", {"m": "da", "l": "weg"})
    )
    assert gt.listen(geraete).get("tarif_luecke") is None


def test_stufe_unter_der_schwelle_steht_nicht_im_satz():
    """L ist nur bei 1 von 4 Geräten weg: kein Ausfall, nur M steht im Satz."""
    geraete = _katalog(
        _modell("a", {"m": "weg", "l": "weg"}),
        _modell("b", {"m": "weg", "l": "da"}),
        _modell("c", {"m": "weg", "l": "da"}),
        _modell("d", {"m": "weg", "l": "da"}),
    )
    assert gt.listen(geraete)["tarif_luecke"] == _satz("M")


def test_drei_stufen_in_leiterfolge_mit_komma():
    assert pre.stufen_wort(["m", "l", "xl"]) == "Tarif M, L und XL"
    assert pre.stufen_wort(["m", "l"]) == "Tarif M und L"
    assert pre.stufen_wort(["m"]) == "Tarif M"
