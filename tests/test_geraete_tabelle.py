"""Was in der täglichen Preis-Tabelle steht, steht so auf der Geräteseite."""

from __future__ import annotations

from preisseite import HEUTE, ansicht, einmal, karten, raten


def _karte(tmp_path, **werte):
    [karte] = karten(ansicht(tmp_path, [raten(**werte)]))
    return karte


def test_hauptansicht_zeigt_nur_angebote_mit_ratenzahlung(tmp_path):
    sofort_bezahlt = einmal(preis=649, gesamt=1369)
    [karte] = karten(ansicht(tmp_path, [raten(anbieter="o2"), sofort_bezahlt]))
    assert (karte["anbieter"], karte["abgerufen_am"]) == ("o2", HEUTE)
    assert karte["quelle_url"] == "https://example.de/angebot"


def test_steigt_der_tarifpreis_rechnet_die_seite_jeden_abschnitt_einzeln(tmp_path):
    karte = _karte(
        tmp_path,
        zahlweise="Raten 36 Monate",
        laufzeit_monate=36,
        tarif_phasen="Monat 1-24: 30; Monat 25-36: 50; Monat 37-offen: 55",
        geraet_zuzahlung=1,
        geraet_monatsrate=10,
    )
    assert karte["gesamt"] == 1681  # 24 x 30 + 12 x 50 + 1 + 36 x 10


def test_fehlt_ein_bestandteil_zeigt_die_seite_keine_summe(tmp_path):
    karte = _karte(tmp_path, anschlusspreis="", luecke="Anschlusspreis")
    assert karte["gesamt"] is None
    assert "Anschlusspreis" in karte["luecken"]


def test_bonus_steht_beim_angebot_und_mindert_die_summe_nicht(tmp_path):
    bonus = "wechselbonus (50.00 EUR, eingerechnet: nein): Bei Rufnummernmitnahme"
    karte = _karte(tmp_path, aktionen=bonus)
    [aktion] = karte["aktionen"]
    assert (aktion["betrag"], aktion["eingerechnet"]) == (50, False)
    assert karte["gesamt"] == 1200


def test_gebrauchtes_geraet_ist_gekennzeichnet(tmp_path):
    karte = _karte(tmp_path, geraet="iPhone 17 (gebraucht)")
    assert karte["zustand"] == "refurbished"


def test_geraet_ausserhalb_des_katalogs_steht_unter_seinem_namen(tmp_path):
    [modell] = ansicht(tmp_path, [raten("Samsung Galaxy A17 5G")])["katalog_modelle"]
    assert (modell["hersteller"], modell["modell"]) == ("Samsung", "Galaxy A17 5G")


def test_zwei_schreibweisen_aus_dem_katalog_sind_ein_geraet(tmp_path):
    angebote = [
        raten("Fairphone 6+", "Vodafone"),
        raten("Fairphone (Gen. 6+)", "o2"),
    ]
    daten = ansicht(tmp_path, angebote)
    assert len(daten["tco"]["modelle"]) == 1
    assert {k["anbieter"] for k in karten(daten)} == {"Vodafone", "o2"}


def test_ohne_tabelle_nennt_die_seite_den_ausfall(tmp_path):
    daten = ansicht(tmp_path, [])
    assert "nicht gelesen" in daten["tabelle_fehler"]
    assert daten["tco"]["modelle"] == []
