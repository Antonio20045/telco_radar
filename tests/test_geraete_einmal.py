"""Ansicht „Einzelgerät“: Gerät sofort bezahlt, dazu ein Tarif über 24 Monate."""

from __future__ import annotations

import pytest
from preisseite import ansicht, einmal, raten, seite

# Gerät 649 € + 24 x 30 € Tarif + Versand des Anbieters
TELEKOM = einmal(preis=649, gesamt=1369, anbieter="Telekom")
CONGSTAR = einmal(preis=649, gesamt=1373.99, anbieter="congstar")


def _modell(ansicht, name="iPhone 17"):
    [modell] = [m for m in ansicht["katalog_modelle"] if m["modell"] == name]
    return modell


def test_guenstigstes_angebot_steht_beim_geraet(tmp_path):
    daten = ansicht(tmp_path, [raten(), TELEKOM, CONGSTAR])
    modell = _modell(daten)
    assert (modell["einmal_ab"], modell["einmal_ab_anbieter"]) == (1369, "Telekom")
    assert len(modell["einmal_zeilen"]) == 2
    assert modell["tco_ab"] == 1209.98  # 24 x 50 € + 9,98 € Versand, nur Raten
    assert daten["katalog_einmal_ab"] == 1369


@pytest.mark.parametrize(
    ("name_im_shop", "eigene_zeile"),
    [
        ("Apple iPhone 17", False),
        ("iPhone 17 Pro", True),
        ("iPhone 17 5G", True),
        ("Apple iPhone 17 Erneuert", True),
        ("Apple iPhone 17 (Erneuert Premium)", True),
        ("Apple iPhone 17 (gebraucht)", True),
    ],
)
def test_nur_dasselbe_geraet_teilt_sich_eine_zeile(
    tmp_path, name_im_shop, eigene_zeile
):
    angebot = einmal(name_im_shop, preis=649, gesamt=1369)
    daten = ansicht(tmp_path, [raten(), angebot])
    assert len(daten["katalog_modelle"]) == 1 + eigene_zeile
    assert (_modell(daten).get("einmal_ab") is None) == eigene_zeile


CONGSTAR_ERNEUERT = {
    "anbieter": "congstar",
    "quelle_url": "https://www.congstar.de/geraete/apple-iphone-17-refurbished-premium/",
}


def test_congstar_nennt_erneuerte_geraete_nur_in_der_adresse(tmp_path):
    """Ihr Preis darf nicht als Preis des neuen Geräts erscheinen."""
    daten = ansicht(
        tmp_path,
        [raten(), raten(geraet_monatsrate=5) | CONGSTAR_ERNEUERT]
        + [einmal(preis=300, gesamt=1024.99) | CONGSTAR_ERNEUERT],
    )
    neu = _modell(daten)
    assert (neu["tco_ab"], neu["einmal_ab"]) == (1209.98, None)
    assert _modell(daten, "iPhone 17 (Erneuert)")["einmal_ab"] == 1024.99


@pytest.mark.parametrize(
    ("abgerufen_am", "aktuell"), [("2026-12-30", True), ("2026-12-29", False)]
)
def test_preis_aelter_als_drei_tage_gilt_nicht_als_aktuell(
    tmp_path, abgerufen_am, aktuell
):
    angebot = TELEKOM | {"abgerufen_am": abgerufen_am}
    daten = ansicht(tmp_path, [raten(), angebot])
    marke = "" if aktuell else "kein aktueller Stand seit 29.12.2026"
    assert _modell(daten)["einmal_ab_alt_marke"] == marke
    assert daten["katalog_einmal_ab"] == (1369 if aktuell else None)


def test_angebot_mit_falscher_summe_wird_nicht_gezeigt(tmp_path):
    falsch = CONGSTAR | {"gesamtkosten_eur": 999}
    modell = _modell(ansicht(tmp_path, [raten(), TELEKOM, falsch]))
    assert [z["anbieter"] for z in modell["einmal_zeilen"]] == ["Telekom"]


@pytest.mark.parametrize(
    ("zeilen", "grund"), [([], "nicht gelesen"), ([raten()], "keine gueltige")]
)
def test_ohne_angebote_nennt_die_ansicht_den_grund(tmp_path, zeilen, grund):
    assert grund in ansicht(tmp_path, zeilen)["einmal_fehler"]


def test_seite_zeigt_preis_und_tarif(tmp_path):
    angebot = TELEKOM | {"tarif_name": "MagentaMobil M"}
    text = seite(tmp_path, [raten(), angebot]).get_text(" ", strip=True)
    assert "1.369,00 €" in text
    assert "MagentaMobil M" in text
