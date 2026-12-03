"""1&1 „36 + 12 Monate Flex“: kein Ø €/Monat in Tafel und Export, Ratenwort „36 + 12“.

Nacharbeit zu #230. Summe ÷ H (36) rechnet die zwölf Raten danach in 36 Monate; der
Kunde zahlt aber 48 Monate. Ein Ø über 36 ist zu hoch, eines über 48 mischte Tarifmonate
mit Ratenmonaten. Die Zahl bleibt leer, mit Grund (`docs/geraete/gesamtkosten.md`,
Abschnitt 1&1 Flex); der Vergleichswert `schnitt_monat` (Summe ÷ H) bleibt die
Sortiergrundlage, und die Sortierung folgt dem vollständig bezahlten Gesamtbetrag.

Der Bestand ist der von `test_geraete_flex_ansicht` (iPhone 17 Pro, 1&1 Fix und Flex).
"""

from __future__ import annotations

import csv
import io
import re

import pytest
import test_laufzeit_vergleich as lv
from test_laufzeit_vergleich import GESTERN, HEUTE, SKU, ansicht, bestand

from telco_radar.geraete_model import Geraet, Katalog, device_id
from telco_radar.report import (
    geraete_export,
    geraete_katalog_buendel,
    geraete_laufzeit,
    geraete_tco_karten,
    geraete_view,
)
from telco_radar.report.geraete_tco_karten import modell_schluessel
from telco_radar.tco_model import TCO_HORIZONT, buendel_id

TARIF = "All-Net-Flat S"
FLEX = {"nachraten_monate": 12, "nachrate": 18.0}


def _vertrag_36(rate: float, **flex) -> dict:
    return {
        "id": buendel_id(SKU, "1&1", TARIF, 36, flex.get("nachraten_monate")),
        "sku_id": SKU,
        "anbieter": "1&1",
        "tarif_name": TARIF,
        "tarif_id": "11:s",
        "tarif_id_guete": "hoch",
        "buendel_monatlich": round(rate + 10.99, 2),
        "geraet_zuzahlung": 0.0,
        "laufzeit_monate": 36,
        "anschlusspreis": 39.9,
        "zustand": "neu",
        "rabatte": [],
        "quelle_url": f"https://example.de/1und1/36{'-flex' if flex else ''}",
        "abgerufen_am": HEUTE,
        "first_seen": GESTERN,
        "last_verified": HEUTE,
        "tarif_bindung_monate": 24,
        "tarif_danach": 24.99,
        **flex,
    }


@pytest.fixture(scope="module")
def flexbestand(tmp_path_factory) -> dict:
    saetze = [*bestand(), _vertrag_36(24.0), _vertrag_36(18.0, **FLEX)]
    return ansicht(tmp_path_factory.mktemp("flex"), saetze)


def _eins_und_eins(g) -> dict[str, dict]:
    modell = next(m for m in g["tco"]["modelle"] if m["id"] == lv.MODELL)
    return {
        ("flex" if k.get("nachraten") else "fix"): k
        for k in modell["karten"]
        if k.get("sku_id") and k["anbieter"] == "1&1" and k["laufzeit"] == 36
    }


def _text(html: str) -> str:
    return " ".join(re.sub(r"<[^>]+>", " ", html or "").split())


@pytest.fixture(scope="module")
def zeilen(tmp_path_factory) -> dict[str, str]:
    """Der Text der zwei 1&1-Bündelzeilen der 36er-Ansicht, wie die Seite sie baut."""
    import telco_radar.report.html as seitenbau

    saetze = [*bestand(), _vertrag_36(24.0), _vertrag_36(18.0, **FLEX)]
    ans = ansicht(tmp_path_factory.mktemp("zeilen"), saetze)
    modell = next(m for m in ans["tco"]["modelle"] if m["id"] == lv.MODELL)
    html = (
        seitenbau._env()
        .get_template("geraete_buendel_fragment.html.j2")
        .render(modelle=[modell], vorgabe=lv.MODELL)
    )
    teile = [t for t in html.split("<details") if 'data-lz="36"' in t[:700]]
    eins = [_text(t) for t in teile if "1&amp;1" in t[:200] or "1&1" in t[:200]]
    return {
        "flex": next(t for t in eins if "36 + 12 Monate Flex" in t),
        "fix": next(t for t in eins if "36 + 12" not in t),
    }


def _katalog() -> Katalog:
    return Katalog(
        geraete=[
            Geraet(
                hersteller="Apple", modell="Apple X", generation=1, segment="flagship"
            )
        ]
    )


def _listung() -> dict:
    did = device_id("Apple", "Apple X")
    return {
        "id": f"a--{did}",
        "sku_id": f"{did}-256gb-a",
        "device_id": did,
        "anbieter": "A",
        "anbieter_typ": "handel",
        "speicher_gb": 256,
        "farbe_roh": "Schwarz",
        "farbe_normalisiert": "schwarz",
        "zustand": "neu",
        "status": "aktiv",
        "missed_checks": 0,
        "preis_ohne_vertrag": 1000.0,
        "zuzahlung": None,
        "quelle_url": "https://example.de/a",
        "abgerufen_am": "2026-09-17",
        "verfuegbarkeit": "lieferbar",
    }


def _bundel_1und1_flex() -> dict:
    return {
        "sku_id": f"{device_id('Apple', 'Apple X')}-256gb-a",
        "anbieter": "1&1",
        "tarif_name": "M",
        "tarif_id": "anbieter:m",
        "buendel_monatlich": 28.99,
        "tarif_monatlich": None,
        "geraet_monatsrate": None,
        "geraet_zuzahlung": None,
        "zustand": "neu",
        "laufzeit_monate": 36,
        "nachraten_monate": 12,
        "nachrate": 18.0,
        "quelle_url": "https://example.de/1und1/buendel",
        "abgerufen_am": "2026-09-17",
    }


def _karte(anbieter: str, gesamt: float, monat: float = 41.0, **kw) -> dict:
    return {
        "anbieter": anbieter,
        "gesamt": gesamt,
        "schnitt_monat": monat,
        "zustand": "neu",
        "vergleichbar": True,
        "belastbar": True,
        "naeherung": False,
        "delta": None,
        "delta_kurz": None,
        "band": "xs",
        "eigen": False,
        "leitzahl_monate": TCO_HORIZONT,
        "delta_zustand": None,
        "laufzeit": TCO_HORIZONT,
        "raten_laufzeit": TCO_HORIZONT,
        "frisch": True,
        "quelle_url": f"https://example.de/{anbieter}",
        "sku_id": "s",
        **kw,
    }


def test_ratenwort_nennt_bei_flex_36_plus_12_monatsraten(flexbestand):
    karten = _eins_und_eins(flexbestand)

    assert karten["flex"]["raten_text"] == "36 + 12 Monatsraten"
    assert karten["fix"]["raten_text"] == "36 Monatsraten"


def test_ratenwort_ohne_buendelbetrag_bleibt_bei_raten():
    assert geraete_laufzeit.raten_text({"raten_laufzeit": 36}) == "36 Raten"
    assert (
        geraete_laufzeit.raten_text(
            {"raten_laufzeit": 36, "buendel_monatlich": 28.99, "nachraten": 12}
        )
        == "36 + 12 Monatsraten"
    )


def test_katalogzeile_nennt_das_ratenwort_von_flex():
    assert (
        geraete_laufzeit.monatsangabe_zusatz(36, 28.99, 12)
        == " mit 36 + 12 Monatsraten"
    )
    assert geraete_laufzeit.monatsangabe_zusatz(36, 34.99) == " mit 36 Monatsraten"
    assert geraete_laufzeit.monatsangabe_zusatz(24, None) == " mit 24 Raten"
    assert geraete_laufzeit.monatsangabe_zusatz(None, 28.99, 12) == ""
    beste, _ = geraete_katalog_buendel.buendel_je_anbieter_modell(
        [_bundel_1und1_flex()], [_listung()], _katalog()
    )
    (angabe,) = beste.values()
    assert angabe["raten_zusatz"] == " mit 36 + 12 Monatsraten"


def test_zeile_im_preisbereich_nennt_36_plus_12_monatsraten(zeilen):
    assert "36 + 12 Monatsraten" in zeilen["flex"]
    assert "36 + 12 Monatsraten" not in zeilen["fix"]
    assert "36 Monatsraten" in zeilen["fix"]
    assert " 36 Monatsraten" not in zeilen["flex"].replace("36 + 12 Monatsraten", "")


def test_schnitt_flex_ist_leer_fix_behaelt_ihn(flexbestand):
    karten = _eins_und_eins(flexbestand)

    assert geraete_laufzeit.schnitt_anzeige(karten["flex"]) is None
    fix = karten["fix"]
    assert geraete_laufzeit.schnitt_anzeige(fix) == 36.1 == fix["schnitt_monat"]


def test_vergleichswert_und_sortierung_bleiben_beim_gesamtbetrag(flexbestand):
    """Fix und Flex kosten vollständig bezahlt gleich viel: gleicher Vergleichswert,
    gleicher Platz in der Rangfolge. Ein Ø über 48 Monate (27,07 €) hätte Flex nach
    vorn geschoben."""
    karten = _eins_und_eins(flexbestand)

    assert karten["flex"]["gesamt"] == karten["fix"]["gesamt"] == 1299.54
    assert karten["flex"]["schnitt_monat"] == karten["fix"]["schnitt_monat"] == 36.1
    assert (
        geraete_tco_karten._rang(karten["flex"])[:-1]
        == geraete_tco_karten._rang(karten["fix"])[:-1]
    )


def test_buendelzeile_zeigt_bei_flex_kein_durchschnitt_bei_fix_schon(zeilen):
    assert (
        "Ø"
        not in zeilen["flex"]
        .split("Gerät vollständig bezahlt")[0]
        .split("Kosten über 36 Monate und 12")[-1]
    )
    assert "Kosten über 36 Monate 1.299,54 € · Ø 36,10 €/Monat" in zeilen["fix"]


MID = modell_schluessel(device_id("Apple", "Apple X"), 256)


def _zeile(karten) -> dict:
    tco = {"id": MID, "titel": MID, "karten": karten, "referenz": None}
    (zeile,) = geraete_view.katalog_modellzeilen(
        [_listung()], _katalog(), tco_modelle=[tco]
    )
    return zeile


def _flex_karte(gesamt: float, **kw) -> dict:
    return {
        **_karte("1&1", gesamt, monat=round(gesamt / TCO_HORIZONT, 2), **kw),
        "nachraten": 12,
        "nachrate": 18.0,
    }


def test_modellzeile_mit_flex_als_bester_zeigt_kein_durchschnitt_aber_den_grund():
    flex = _flex_karte(1000.0)
    andere = _karte("o2", 1100.0, monat=1.0)

    zeile = _zeile([andere, flex])

    assert zeile["tco_anbieter"] == "1&1" and zeile["tco_ab"] == 1000.0
    assert zeile["tco_monat"] is None
    assert zeile["tco_monat_grund"] == geraete_laufzeit.SCHNITT_OHNE_GRUND


def test_modellzeile_ohne_flex_behaelt_den_durchschnitt():
    zeile = _zeile([_karte("o2", 1100.0, monat=45.83)])

    assert zeile["tco_monat"] == 45.83
    assert zeile["tco_monat_grund"] is None


def test_modellexport_laesst_bei_flex_den_durchschnitt_leer_und_nennt_den_grund():
    flex = _zeile([_flex_karte(1000.0)])
    fix = _zeile([_karte("o2", 1100.0, monat=45.83)])

    text, anzahl = geraete_export.modell_tco_csv([flex, fix])

    zeilen = list(csv.DictReader(io.StringIO(text), delimiter=";"))
    assert anzahl == 2
    assert zeilen[0]["Ø EUR/Monat"] == ""
    assert geraete_laufzeit.SCHNITT_OHNE_GRUND in zeilen[0]["Status"]
    assert zeilen[1]["Ø EUR/Monat"] == "45,83"
    assert geraete_laufzeit.SCHNITT_OHNE_GRUND not in zeilen[1]["Status"]


@pytest.mark.parametrize("anbieter", ["1&1", "o2"])
def test_eine_karte_ohne_nachraten_hat_immer_ihren_durchschnitt(anbieter):
    assert geraete_laufzeit.schnitt_anzeige(_karte(anbieter, 1000.0, monat=41.67)) == (
        41.67
    )
    assert geraete_laufzeit.schnitt_anzeige({"schnitt_monat": None}) is None
