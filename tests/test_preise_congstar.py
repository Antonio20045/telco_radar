"""congstar: aus der gespeicherten Produktseite werden die Zeilen der Preistabelle."""

import re

import pytest
from preislauf import Antwort, antwort, kurz, lies_shop

IPHONE = "https://www.congstar.de/geraete/apple/apple-iphone-17/"
SITEMAP = "https://www.congstar.de/sitemap/devices.xml"
UEBERSICHT = "https://www.congstar.de/geraete/"
SEITE = "congstar_produkt_iphone17_20260929.html.gz"


def _sitemap(*adressen):
    return "<urlset>" + "".join(f"<loc>{a}</loc>" for a in adressen) + "</urlset>"


def _uebersicht(*adressen):
    """Die Übersicht verlinkt relativ und mit vorgewählter Variante."""
    return "".join(
        f'<a href="{a.removeprefix("https://www.congstar.de")}?deviceVariantId=7&amp;x=1">'
        for a in adressen
    )


@pytest.fixture
def lies(tmp_path, monkeypatch):
    """Ein Lauf über die Seiten des Shops (Adresse -> Antwort). Beide Gerätelisten
    nennen alle Seiten, außer `sitemap` oder `uebersicht` ersetzen sie."""

    def lauf(seiten, sitemap=None, uebersicht=None):
        listen = {
            SITEMAP: _sitemap(*seiten) if sitemap is None else sitemap,
            UEBERSICHT: _uebersicht(*seiten) if uebersicht is None else uebersicht,
        }
        return lies_shop("congstar", (seiten | listen).get, tmp_path, monkeypatch)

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
    (ohne,) = ergebnis.bericht["ausgaenge"]
    assert (ohne["url"], ohne["ausgang"]) == (weg, ausgang)


@pytest.mark.parametrize("liste", ["sitemap", "uebersicht"])
def test_ein_neues_geraet_wird_gelesen_sobald_eine_liste_es_nennt(lies, liste):
    andere = IPHONE.replace("17", "16")
    nur_altes = {"sitemap": _sitemap, "uebersicht": _uebersicht}[liste](andere)
    ergebnis = lies({IPHONE: antwort(SEITE)}, **{liste: nur_altes})
    assert IPHONE in {z["quelle_url"] for z in ergebnis.zeilen}


@pytest.mark.parametrize("liste", ["sitemap", "uebersicht"])
@pytest.mark.parametrize("inhalt", [Antwort(500, ""), "<urlset></urlset>"])
def test_fehlt_eine_liste_gilt_kein_geraet_als_weg(lies, liste, inhalt):
    """Gelesen wird trotzdem, was die andere Liste nennt."""
    ergebnis = lies({IPHONE: antwort(SEITE)}, **{liste: inhalt})
    assert len(ergebnis.zeilen) == 48
    (ausgang,) = ergebnis.bericht["ausgaenge"]
    assert ausgang["ausgang"] == "fehler"
    assert not {"geraet", "url"} & set(ausgang)


def test_uhren_kopfhoerer_und_tablets_sind_keine_handys(lies):
    andere = [
        IPHONE.replace("apple-iphone-17", geraet)
        for geraet in ("apple-watch-12-5g-42mm", "airpods-5", "apple-ipad-11-m4-wifi")
    ]
    uebersicht = _uebersicht(IPHONE, *andere, IPHONE.replace("apple-iphone-17/", ""))
    ergebnis = lies({IPHONE: antwort(SEITE)}, uebersicht=uebersicht)
    assert ergebnis.bericht["modelle_soll"] == 1
