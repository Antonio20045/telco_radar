"""Anbieter werden in der gleichen Stufe des Datenvolumens verglichen.

Die tägliche Preis-Tabelle nennt nur Tarifname und Shop-ID. Ohne Zuordnung zum
Datenvolumen zeigte die Seite „0 Geräte teurer“, ohne etwas verglichen zu haben
(Live-Befund 01.01.2027).
"""

from __future__ import annotations

import json
import math

import pytest
from bs4 import BeautifulSoup
from tabelle_testbestand import schreibe_tabelle
from tarifleiter_testbestand import leiter_saetze

from telco_radar.geraete_config import QuellenConfig
from telco_radar.geraete_model import Geraet, Katalog
from telco_radar.report import geraete_teurer, geraete_view
from telco_radar.report.geraete_datenvolumen import tarif_saetze
from telco_radar.tco_schluessel import buendel_id

HEUTE = "2027-01-01"
ABRUF = "2026-12-31"
FRUEHER = "2026-12-11"
SKU = "apple-iphone-17-pro-256gb-schwarz"


# --- Datenvolumen eines Tarifs -------------------------------------------------


def _volumen(tarif_name, bestand=(), anbieter="Vodafone"):
    """Zugeordnetes Volumen oder `None`; `bestand`: (Anbieter, Tarifname, GB)."""
    tarife = {
        f"bestand-{i}": {"anbieter": wer, "name": name, "datenvolumen_gb": gb}
        for i, (wer, name, gb) in enumerate(bestand)
    }
    zeile = {"anbieter": anbieter, "tarif_name": tarif_name, "tarif_id": "shop-1"}
    saetze = tarif_saetze([zeile], tarife)
    return saetze["shop-1"]["datenvolumen_gb"] if "shop-1" in saetze else None


@pytest.mark.parametrize(
    ("tarif_name", "gb"),
    [
        ("Allnet Flat 50GB", 50),
        ("O2 Mobile L mit 150 GB+", 150),
        ("Allnet Flat 7,5 GB", 7.5),
        ("O2 Mobile Unlimited M", math.inf),
        ("Allnet Flat 1 GBit/s", None),
    ],
)
def test_volumen_steht_im_tarifnamen(tarif_name, gb):
    assert _volumen(tarif_name) == gb


def test_volumen_im_namen_geht_dem_tarifbestand_vor():
    bestand = [("Vodafone", "Allnet Flat 50GB", 40)]
    assert _volumen("Allnet Flat 50GB", bestand) == 50


@pytest.mark.parametrize("anbieter", ["Vodafone", "Saturn/MediaMarkt · Vodafone-Netz"])
def test_volumen_kommt_sonst_aus_dem_tarifbestand_des_netzbetreibers(anbieter):
    bestand = [
        ("Vodafone", "Vodafone Mobil M mit Smartphone", 60),
        ("o2", "Mobil M", 10),
    ]
    assert _volumen("Mobil M", bestand, anbieter) == 60


def test_tarif_mit_smartphone_geht_dem_ohne_geraet_vor():
    bestand = [
        ("Vodafone", "Vodafone Mobil XS mit Smartphone", 15),
        ("Vodafone", "Vodafone Mobil XS", 18),
    ]
    assert _volumen("Mobil XS", bestand) == 15


@pytest.mark.parametrize(
    "bestand",
    [
        pytest.param([], id="unbekannter Tarif"),
        pytest.param([("Vodafone", "Vodafone Mobil M", None)], id="Volumen fehlt"),
        pytest.param([("o2", "Mobil M", 10)], id="nur bei anderem Anbieter"),
        pytest.param(
            [("Vodafone", "Mobil M", 50), ("Vodafone", "Vodafone Mobil M", 60)],
            id="Widerspruch",
        ),
    ],
)
def test_ohne_eindeutiges_volumen_fehlt_der_tarif(bestand):
    assert _volumen("Mobil M", bestand) is None


# --- Von der Preis-Tabelle bis zur Seite ---------------------------------------


def _buendel(anbieter, tarif, tarif_id, monatlich, rate, tag=ABRUF, gruppe=None):
    return {
        "id": buendel_id(SKU, anbieter, tarif, 24, None, gruppe),
        "sku_id": SKU,
        "anbieter": anbieter,
        "tarif_name": tarif,
        "tarif_id": tarif_id,
        "kundengruppe": gruppe,
        "tarif_monatlich": monatlich,
        "geraet_monatsrate": rate,
        "geraet_zuzahlung": 1.0,
        "anschlusspreis": 0.0,
        "laufzeit_monate": 24,
        "quelle_url": "https://example.de/angebot",
        "abgerufen_am": tag,
    }


TABELLE = [
    _buendel("Vodafone", "Mobil M", "shop-vf", 50.0, 30.0),
    _buendel("o2", "O2 Mobile M mit 40 GB+", "shop-o2", 40.0, 25.0),
    _buendel("congstar", "Allnet Flat Spezial", "shop-cs", 30.0, 20.0),
    _buendel(
        "Telekom", "MagentaMobil M Young 40 GB", "shop-tk", 20, 20, gruppe="young"
    ),
]
# Zuzahlung + 24 Monate (Tarif + Geräterate); Versand ist in Tests 0 € (conftest)
VODAFONE = 1921.0  # 1 + 24 * (50 + 30)
O2 = 1561.0  # 1 + 24 * (40 + 25)

# Früher gemessen, mit anderen Preisen; `rechenweise` ist die heutige des Anbieters.
HISTORIE = [
    _buendel("Vodafone", "Mobil M", "leiter-m", 50.0, 20.0, FRUEHER)
    | {"rechenweise": 2},
    _buendel("o2", "O2 Mobile M mit 40 GB+", "o2-m", 40.0, 35.0, FRUEHER)
    | {"rechenweise": 1},
]


@pytest.fixture(scope="module")
def ansicht(tmp_path_factory):
    """Die Geräteseite aus Tabelle, Tarifbestand (Mobil XS 5, M 36, L 85 GB) und
    Historie. Keine Shop-ID der Tabelle steht im Tarifbestand."""
    wurzel = tmp_path_factory.mktemp("tarifstufe")
    state = wurzel / "data" / "state"
    state.mkdir(parents=True)
    o2_tarif = {"anbieter": "o2", "name": "O2 Mobile M", "datenvolumen_gb": 40}
    tarife = leiter_saetze(HEUTE) + [
        leiter_saetze(HEUTE)[1] | {"tarif_id": "leiter-m"},
        leiter_saetze(HEUTE)[1] | o2_tarif | {"tarif_id": "o2-m"},
    ]
    historie = [b | {"datum": FRUEHER, "gesamt": 1.0} for b in HISTORIE]
    (state / "tarife.jsonl").write_text(
        "\n".join(map(json.dumps, tarife)), encoding="utf-8"
    )
    (state / "geraete_tco.json").write_text(
        json.dumps({"buendel": HISTORIE}), encoding="utf-8"
    )
    (state / "geraete_tco_historie.jsonl").write_text(
        "\n".join(map(json.dumps, historie)), encoding="utf-8"
    )
    schreibe_tabelle(wurzel, TABELLE, {SKU: ("iPhone 17 Pro", 256, "schwarz")})
    katalog = Katalog(
        geraete=[Geraet(hersteller="Apple", modell="iPhone 17 Pro", speicher=[256])]
    )
    return geraete_view.aufbereiten(state, QuellenConfig(), katalog, heute=HEUTE)


def _karte(ansicht, anbieter):
    [modell] = ansicht["tco"]["modelle"]
    [karte] = [k for k in modell["karten"] if k["anbieter"] == anbieter]
    return karte


def test_gleiche_stufe_wird_mit_den_preisen_der_tabelle_verglichen(ansicht):
    """Der Tarifbestand nennt für Mobil M 49,93 € im Monat, die Tabelle 50,00 €:
    die Zuordnung darf nur die Stufe liefern, nie einen Preis."""
    assert _karte(ansicht, "Vodafone")["gesamt"] == VODAFONE
    assert _karte(ansicht, "o2")["gesamt"] == O2

    [zeile] = geraete_teurer.listen(ansicht)["tarif"]
    assert (zeile["anbieter"], zeile["band_label"]) == ("o2", "M")
    assert (zeile["vodafone"], zeile["preis"]) == (VODAFONE, O2)
    assert (zeile["abstand"], zeile["prozent"]) == (360.0, 23.1)


def test_preisverlauf_endet_mit_dem_heutigen_kartenpreis(ansicht):
    """Young (Telekom) zählt nicht für alle Kunden und bekommt keinen Punkt."""
    [paar] = [
        p
        for p in ansicht["zeitreihe"]["paare"]
        if (p["band"], p["laufzeit"]) == ("m", 24)
    ]
    punkte = BeautifulSoup(paar["svg_breit"], "html.parser").select(".gr-zr-punkt")
    assert sorted((p["data-anb"], p["data-m"]) for p in punkte) == [
        ("Vodafone", FRUEHER),
        ("Vodafone", ABRUF),
        ("o2", FRUEHER),
        ("o2", ABRUF),
    ]
    rechenwege = BeautifulSoup(paar["rechenweg_html"], "html.parser")
    summen = {
        t["data-anb"]: t.select_one(".gr-zr-rsumme b").string
        for t in rechenwege.select(f"template[data-m='{ABRUF}']")
    }
    assert summen == {"Vodafone": "1.921,00 €", "o2": "1.561,00 €"}


def test_ohne_bekanntes_volumen_kein_abstand_zu_vodafone(ansicht):
    karte = _karte(ansicht, "congstar")
    assert karte["delta"] is None
    assert karte["delta_zustand"]["kurz"] == "Datenvolumen unbekannt"
