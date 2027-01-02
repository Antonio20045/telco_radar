"""Die Geräteseite nennt die Geräte, die bei Vodafone über 10 % teurer sind."""

from __future__ import annotations

import pytest
from preisseite import ansicht, raten, seite

from telco_radar.report.geraete_teurer import listen


def _angebot(geraet, anbieter, gesamt, gb=40):
    """Angebot, das über 24 Monate `gesamt` kostet: 1.200 € plus Zuzahlung."""
    tarif = f"Mobil {gb} GB"
    return raten(geraet, anbieter, tarif, geraet_zuzahlung=gesamt - 1200)


VERGLEICHBAR = [_angebot("Pixel", "Vodafone", 1300), _angebot("Pixel", "o2", 1300)]


@pytest.mark.parametrize(
    ("vodafone", "wettbewerber", "prozent"),
    [(2250, 1500, 50.0), (1650, 1500, 10.0), (1649, 1500, None), (1300, 1500, None)],
)
def test_ein_geraet_steht_ab_zehn_prozent_aufpreis_in_der_liste(
    tmp_path, vodafone, wettbewerber, prozent
):
    """Die Prozente beziehen sich auf den Preis des Wettbewerbers."""
    angebote = [
        _angebot("iPhone 17", "Vodafone", vodafone),
        _angebot("iPhone 17", "congstar", wettbewerber),
        _angebot("iPhone 17", "o2", wettbewerber + 100),
    ]
    liste = listen(ansicht(tmp_path, angebote))["tarif"]
    erwartet = [("congstar", vodafone, wettbewerber, vodafone - wettbewerber, prozent)]
    assert [
        (z["anbieter"], z["vodafone"], z["preis"], z["abstand"], z["prozent"])
        for z in liste
    ] == (erwartet if prozent else [])


def test_der_groesste_aufpreis_steht_oben(tmp_path):
    angebote = [
        _angebot(geraet, anbieter, gesamt)
        for geraet, vodafone in (("Pixel", 1700), ("Galaxy", 1900))
        for anbieter, gesamt in (("Vodafone", vodafone), ("o2", 1500))
    ]
    liste = listen(ansicht(tmp_path, angebote))["tarif"]
    assert [z["abstand"] for z in liste] == [400, 200]


def test_verglichen_wird_nur_tarifstufe_m(tmp_path):
    grosser_tarif = [
        _angebot("iPhone 17", "Vodafone", 2500, gb=100),
        _angebot("iPhone 17", "o2", 1500, gb=100),
    ]
    assert listen(ansicht(tmp_path, VERGLEICHBAR + grosser_tarif))["tarif"] == []


def test_geraete_ohne_vertrag_werden_mit_dem_guenstigsten_wettbewerber_verglichen():
    def geraet(name, **preise):
        aktuell = [
            {"anbieter": a, "eigen": a == "Vodafone", "preis": p}
            for a, p in preise.items()
        ]
        return {"id": name, "label": name, "aktuell": aktuell}

    geraete = [
        geraet("teurer", Vodafone=550, congstar=400, o2=540),
        geraet("knapp darunter", Vodafone=1000, o2=950),
        geraet("nicht bei Vodafone", congstar=200, o2=300),
    ]
    [zeile] = listen({"verlauf": {"geraete": geraete}})["geraet"]
    assert (zeile["id"], zeile["anbieter"]) == ("teurer", "congstar")
    assert (zeile["abstand"], zeile["prozent"]) == (150, 37.5)


def test_seite_zeigt_acht_geraete_und_den_rest_nach_einem_klick(tmp_path):
    angebote = [
        _angebot(f"Galaxy S{i}", anbieter, gesamt)
        for i in range(20, 31)
        for anbieter, gesamt in (("Vodafone", 2000), ("o2", 1500))
    ]
    html = seite(tmp_path, angebote)
    assert html.select_one(".gx-held .gx-art--tarif b").string == "11"
    liste = html.select_one("#teuer .gx-art--tarif")
    assert len(liste.select(":scope > ol > li")) == 8
    assert liste.select_one("details summary").string == "Alle 11 zeigen"
    assert len(liste.select("details li")) == 3


def test_seite_zeigt_null_wenn_vodafone_nirgends_teurer_ist(tmp_path):
    html = seite(tmp_path, VERGLEICHBAR)
    assert html.select_one(".gx-held .gx-art--tarif b").string == "0"
    assert "Kein Gerät" in html.select_one("#teuer .gx-art--tarif").get_text()


def test_seite_zeigt_ohne_vergleichbare_angebote_keine_zahl(tmp_path):
    html = seite(tmp_path, [_angebot("iPhone 17", "o2", 1500)])
    assert html.select_one(".gx-held").select("b") == []
    assert "Kein Gerät" not in html.select_one("#teuer").get_text()
