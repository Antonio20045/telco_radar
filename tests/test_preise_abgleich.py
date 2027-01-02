"""Was heute fehlt: Verschwindet es von der Website, oder bleibt es stehen?"""

import pytest

from telco_radar.preise.abgleich import weiterfuehren
from telco_radar.preise.neu_berechnen import unmoeglich

GESTERN, HEUTE = "2027-01-01", "2027-01-02"


def _zeile(geraet="Gerät A", tarif="Tarif S", tag=GESTERN, farbe="schwarz"):
    return {
        "anbieter": "o2",
        "geraet": geraet,
        "speicher_gb": "256",
        "farbe": farbe,
        "tarif_name": tarif,
        "kundengruppe": "Standard",
        "zahlweise": "Raten 24 Monate",
        "laufzeit_monate": "24",
        "quelle_url": "https://example.invalid/a",
        "abgerufen_am": tag,
    }


def _heute(*angebote):
    return [_zeile(geraet, tarif, HEUTE) for geraet, tarif in angebote]


A_S, A_M, B_S = ("Gerät A", "Tarif S"), ("Gerät A", "Tarif M"), ("Gerät B", "Tarif S")
LISTE_GELESEN = {"modelle_soll": 2, "modelle_gelesen": 2}
LISTE_HALB = {"modelle_soll": 2, "modelle_gelesen": 1}


def _mit(ausgang, **felder):
    return LISTE_GELESEN | {"ausgaenge": [{"ausgang": ausgang, **felder}]}


@pytest.mark.parametrize(
    "heute, bericht, bleibt",
    [
        pytest.param([A_M, B_S], LISTE_GELESEN, False, id="nicht mehr zusammen"),
        pytest.param([B_S], LISTE_GELESEN, False, id="Gerät aus der Liste"),
        pytest.param([B_S], LISTE_HALB, True, id="Liste nur halb gelesen"),
        pytest.param([A_M], LISTE_GELESEN, True, id="Tarif nirgends zu sehen"),
        pytest.param(
            [A_M, B_S], _mit("fehler", geraet="Gerät A"), True, id="Gerät gestört"
        ),
        pytest.param([A_M, B_S], _mit("fehler"), True, id="ganzer Shop gestört"),
        pytest.param([A_M, B_S], _mit("blockiert"), True, id="Shop wehrt ab"),
        pytest.param([A_M, B_S], _mit("keine_zeilen"), True, id="Seite ohne Preis"),
        pytest.param(
            [A_M, B_S],
            _mit("fehler", geraet="Gerät A", farbe="weiß"),
            False,
            id="nur andere Farbe gestört",
        ),
        pytest.param(
            [A_M], _mit("kein_angebot", geraet="Gerät A"), False, id="Shop sagt: weg"
        ),
    ],
)
def test_ein_fehlendes_angebot_bleibt_nur_wenn_es_nicht_gelesen_wurde(
    heute, bericht, bleibt
):
    alte, masse = weiterfuehren([_zeile(*A_S)], _heute(*heute), bericht, HEUTE)
    assert alte == ([_zeile(*A_S)] if bleibt else [])
    assert not masse


@pytest.mark.parametrize("tag, bleibt", [("2026-12-26", True), ("2026-12-25", False)])
def test_ein_nicht_gelesenes_angebot_bleibt_hoechstens_sieben_tage(tag, bleibt):
    alte, _ = weiterfuehren([_zeile(tag=tag)], _heute(B_S), LISTE_HALB, HEUTE)
    assert bool(alte) == bleibt


def _tarife(von, bis, tag, farbe="schwarz"):
    return [_zeile(tarif=f"Tarif {n}", tag=tag, farbe=farbe) for n in range(von, bis)]


WEG = {"ausgaenge": [{"ausgang": "kein_angebot"}]}


@pytest.mark.parametrize(
    "noch_da, masse",
    [pytest.param(140, False, id="30 %"), pytest.param(139, True, id="mehr als 30 %")],
)
def test_fehlt_zu_viel_auf_einmal_glaubt_niemand_dem_wegfall(noch_da, masse):
    gestern, heute = _tarife(0, 200, GESTERN), _tarife(0, noch_da, HEUTE)
    alte, ist_masse = weiterfuehren(gestern, heute, WEG, HEUTE)
    assert ist_masse == masse
    assert len(alte) == (200 - noch_da if masse else 0)


def test_eine_andere_farbe_ist_kein_wegfall():
    gestern = _tarife(0, 100, GESTERN)
    heute = _tarife(0, 100, HEUTE, farbe="blau")
    assert weiterfuehren(gestern, heute, LISTE_GELESEN, HEUTE) == ([], False)


@pytest.mark.parametrize(
    "falsch",
    [{"tarif_monatlich": "-9.0"}, {"quelle_url": ""}, {"abgerufen_am": ""}],
    ids=lambda f: next(iter(f)),
)
def test_eine_unmoegliche_zeile_wird_erkannt(falsch):
    assert unmoeglich(_zeile()) is None
    assert unmoeglich(_zeile() | falsch)
