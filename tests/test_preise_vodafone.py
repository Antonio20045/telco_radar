"""Vodafone: aus der gespeicherten Shopantwort werden die Zeilen der Preistabelle."""

import json

from preislauf import antwort, kurz, lies_shop

# Gekürzt auf die Tarife Mobil XS, S, XL und FamilyCard XL (Abruf 21.11.2026).
TARIFE = "vodafone_tarif_hardware_a17_20261121.json"


def _shop(liste_nennt=None, detail=True):
    liste = antwort("vodafone_hardware_liste.json")
    liste = liste.replace('"287"', '"216"').replace(
        "Google Pixel 11", "Samsung Galaxy A17 5G"
    )
    if liste_nennt:
        daten = json.loads(liste)
        daten["data"]["numberOfDevices"] = liste_nennt
        liste = json.dumps(daten)

    def shop(url):
        if "/virtualItem/" in url:
            return antwort("vodafone_virtualitem_a17_20261121.json") if detail else None
        if "tariff/v2/hardware" in url:
            return None if "Online.Young" in url else antwort(TARIFE)
        return liste if "hardware/v2?" in url else None

    return shop


def test_jeder_tarif_mit_geraet_wird_mit_allen_kosten_eine_zeile(tmp_path, monkeypatch):
    """Summe = Zuzahlung + Raten + Tarif je Monat + 9,98 € Versand."""
    zeilen = lies_shop("vodafone", _shop(), tmp_path, monkeypatch).zeilen
    assert {
        kurz(
            z,
            "tarif_name",
            "laufzeit_monate",
            "geraet_zuzahlung",
            "geraet_monatsrate",
            "gesamtkosten_eur",
        )
        for z in zeilen
        if z["geraet_monatsrate"]
    } == {
        # 1 + 24 x 19,95 + 198 + 9,98
        ("Mobil XS", 12, 1, 16.5, 687.78),
        ("Mobil XS", 24, 1, 8.25, 687.78),
        # 1 + 12 x 21,95 + 12 x 24,95 + 198 + 9,98 und 24 x 23,45
        ("Mobil S", 12, 1, 16.5, 771.78),
        ("Mobil S", 24, 1, 8.25, 771.78),
        # 1 + 12 x 25,95 + 12 x 34,95 + 198 + 9,98 und 24 x 30,45
        ("Mobil XL", 12, 1, 16.5, 939.78),
        ("Mobil XL", 24, 1, 8.25, 939.78),
        # 1 + 24 x 31,95 + 12 x 78,95 + 198 + 9,98
        ("Mobil XL", 36, 1, 5.5, 1923.18),
    }
    assert {
        kurz(z, "anbieter", "geraet", "speicher_gb", "farbe", "kundengruppe")
        for z in zeilen
    } == {("Vodafone", "Samsung Galaxy A17 5G", 128, "black", "Standard")}


def test_ein_geraet_im_tarifpreis_bleibt_eine_benannte_luecke(tmp_path, monkeypatch):
    """Die FamilyCard nennt keine Geräterate. Eine Summe wäre geraten."""
    zeilen = lies_shop("vodafone", _shop(), tmp_path, monkeypatch).zeilen
    (karte,) = [z for z in zeilen if z["tarif_name"] == "FamilyCard XL"]
    assert kurz(karte, "geraet_monatsrate", "gesamtkosten_eur") == (None, None)
    assert "Geräterate" in karte["luecke"]


def test_fehlen_die_young_tarife_gilt_das_geraet_als_nicht_gelesen(
    tmp_path, monkeypatch
):
    """Nur so bleiben seine Young-Preise von gestern stehen."""
    bericht = lies_shop("vodafone", _shop(), tmp_path, monkeypatch).bericht
    (gestoert,) = bericht["ausgaenge"]
    assert kurz(gestoert, "geraet", "ausgang") == ("Samsung Galaxy A17 5G", "fehler")


def test_eine_gestoerte_geraeteseite_gilt_als_nicht_gelesen(tmp_path, monkeypatch):
    bericht = lies_shop("vodafone", _shop(detail=False), tmp_path, monkeypatch).bericht
    (gestoert,) = bericht["ausgaenge"]
    assert kurz(gestoert, "geraet", "ausgang") == ("Samsung Galaxy A17 5G", "fehler")


def test_nennt_der_shop_mehr_geraete_als_er_auflistet_gilt_keines_als_weg(
    tmp_path, monkeypatch
):
    bericht = lies_shop(
        "vodafone", _shop(liste_nennt=99), tmp_path, monkeypatch
    ).bericht
    (liste,) = [a for a in bericht["ausgaenge"] if "geraet" not in a]
    assert liste["ausgang"] == "fehler"
