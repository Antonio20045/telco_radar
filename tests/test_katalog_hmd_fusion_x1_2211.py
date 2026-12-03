"""HMD Fusion X1 im Katalog (22.11.2026).

Vodafone führt das Gerät (Titel „HMD Fusion X1“ in der Geräteliste, „HMD Fusion X1
128 GB Noir“ im Detail); der Katalog kannte es nicht, `geraete_unbekannt.jsonl`
verwarf beide Titel, und die Soll/Ist-Zählung nannte es als einzige Lücke
(„beim Anbieter gelistet, nicht im Katalog“).
"""

import pytest
from bestand_pfad import lese_wurzel

from telco_radar.geraete_config import lade_katalog
from telco_radar.geraete_model import erkenne_geraet, sku_id

TITEL = [
    "HMD Fusion X1",
    "HMD Fusion X1 128 GB Noir",
    "hmd fusion x1 128gb",
]

ANDERE = [
    "HMD Fusion",
    "HMD Pulse+ 128 GB",
    "HMD Skyline 256 GB",
    "Nokia X1 128 GB",
    "Hülle für HMD Fusion X1",
]


@pytest.fixture(scope="module")
def katalog():
    return lade_katalog(lese_wurzel())


@pytest.mark.parametrize("titel", TITEL)
def test_vodafone_titel_findet_das_geraet(katalog, titel):
    geraet = erkenne_geraet(titel, katalog)
    assert geraet is not None, f"{titel!r} ohne Katalogtreffer"
    assert geraet.device_id == "hmd-fusion-x1"
    assert geraet.hersteller == "HMD"


def test_speicherstufe_gehoert_zum_eintrag(katalog):
    geraet = katalog.nach_id("hmd-fusion-x1")
    assert geraet is not None
    assert geraet.speicher == [128]
    assert sku_id(geraet.device_id, 128, "noir") == "hmd-fusion-x1-128gb-noir"


@pytest.mark.parametrize("titel", ANDERE)
def test_gegenprobe_andere_titel_treffen_den_eintrag_nicht(katalog, titel):
    geraet = erkenne_geraet(titel, katalog)
    assert geraet is None or geraet.device_id != "hmd-fusion-x1", (
        f"{titel!r} wurde dem Fusion X1 zugeordnet"
    )
