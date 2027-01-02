"""congstar: aus der gespeicherten Produktseite werden die Zeilen der Preistabelle."""

import re

import pytest
from preislauf import Antwort, antwort, kurz, lies_shop

IPHONE = "https://www.congstar.de/geraete/apple/apple-iphone-17/"
SEITE = "congstar_produkt_iphone17_20260929.html.gz"


@pytest.fixture
def lies(tmp_path, monkeypatch):
    """Ein Lauf über die Seiten des Shops (Adresse -> Antwort)."""

    def lauf(seiten):
        sitemap = "".join(f"<url><loc>{url}</loc></url>" for url in seiten)
        seiten = seiten | {
            "https://www.congstar.de/sitemap.xml": f"<urlset>{sitemap}</urlset>"
        }
        return lies_shop("congstar", seiten.get, tmp_path, monkeypatch)

    return lauf


def test_jeder_tarif_hat_raten_und_einmalzahlung_mit_allen_kosten(lies):
    """Summe = Zuzahlung + Raten + Tarif je Monat + 4,99 € Versand."""
    zeilen = lies({IPHONE: antwort(SEITE)}).zeilen
    assert len(zeilen) == 2 * 8 * 3  # Speicher x Tarife x Zahlweisen
    assert [
        kurz(
            z, "zahlweise", "geraet_zuzahlung", "geraet_monatsrate", "gesamtkosten_eur"
        )
        for z in zeilen
        if (z["speicher_gb"], z["tarif_name"]) == ("256", "Allnet Flat XS")
    ] == [
        # Gerät 1.045 €, Tarif 15 € im Monat
        ("Raten 24 Monate", 19, 42.75, 1409.99),
        ("Raten 36 Monate", 19, 28.5, 1589.99),
        ("Einmalzahlung mit Tarif", 1045, None, 1409.99),
    ]


def test_eine_aktion_mit_bedingung_senkt_den_preis_nicht(lies):
    """300 € gibt es nur, wer ein altes Gerät eintauscht."""
    zeile = lies({IPHONE: antwort(SEITE)}).zeilen[0]
    assert "trade_in (300.00 EUR, eingerechnet: nein)" in zeile["aktionen"]
    # 69 + 24 x 51 + 24 x 15 + 4,99
    assert zeile["gesamtkosten_eur"] == "1657.99"


def test_nennt_der_shop_nur_24_raten_bleibt_die_einmalzahlung(lies):
    seite = antwort(SEITE).replace(
        '\\"contractDuration\\":36', '\\"contractDuration\\":0'
    )
    zahlweisen = {z["zahlweise"] for z in lies({IPHONE: seite}).zeilen}
    assert zahlweisen == {"Raten 24 Monate", "Einmalzahlung mit Tarif"}


def test_ohne_belegten_geraetepreis_gibt_es_keine_einmalzahlung(lies):
    """Der Einmalpreis muss der Summe aus Anzahlung und Raten entsprechen."""
    einmalkauf = r'(ONE_TIME_PURCHASE.{,80}?discounted\\":)\d+(.+?total\\":)\d+'
    seite = re.sub(einmalkauf, r"\g<1>1\g<2>1", antwort(SEITE))
    zahlweisen = {z["zahlweise"] for z in lies({IPHONE: seite}).zeilen}
    assert zahlweisen == {"Raten 24 Monate", "Raten 36 Monate"}


@pytest.mark.parametrize(
    "status, ausgang", [(404, "kein_angebot"), (403, "blockiert"), (500, "fehler")]
)
def test_nur_eine_geloeschte_seite_heisst_nicht_mehr_im_angebot(lies, status, ausgang):
    """Eine gesperrte oder gestörte Seite sagt nichts über das Angebot."""
    weg = IPHONE.replace("17", "16")
    ergebnis = lies({weg: Antwort(status, ""), IPHONE: antwort(SEITE)})
    assert len(ergebnis.zeilen) == 48
    (ohne,) = ergebnis.bericht["modelle_ohne_zeilen"]
    assert (ohne["url"], ohne["ausgang"]) == (weg, ausgang)
