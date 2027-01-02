"""Eine Aktion kommt vom Shop-Leser über die Tabelle unverfälscht zur Website."""

import pytest

from telco_radar.preise.lesen import tabellenzeile
from telco_radar.report import geraete_tabelle
from telco_radar.tco_model import Aktion, Buendel


@pytest.mark.parametrize("anbieter", ["Telekom", "Vodafone"])
@pytest.mark.parametrize("im_preis", [True, False])
def test_ein_rabatt_der_schon_im_preis_steckt_bleibt_so_gekennzeichnet(
    anbieter, im_preis
):
    url = "https://shop.example/handy"
    buendel = Buendel(
        sku_id="apple-iphone-17-256gb-schwarz",
        anbieter=anbieter,
        tarif_name="Tarif L",
        tarif_monatlich=60.0,
        geraet_zuzahlung=1.0,
        geraet_monatsrate=30.0,
        laufzeit_monate=24,
        quelle_url=url,
        abgerufen_am="2027-01-02",
        aktionen=[
            Aktion(
                art="geraeterabatt",
                bedingung="Rabatt mit dem Tarif",
                quelle_url=url,
                betrag=100.0,
                eingerechnet=im_preis,
            )
        ],
    )

    zelle = tabellenzeile(buendel, "Apple iPhone 17")["aktionen"]
    (gelesen,) = geraete_tabelle._aktionen(zelle, url)

    assert gelesen["eingerechnet"] is im_preis
    assert gelesen["betrag"] == 100.0
