"""o2: aus den gespeicherten Shopantworten werden die Zeilen der Preistabelle."""

import json
import re
from base64 import b64decode

import pytest
from preislauf import Antwort, antwort, kurz, lies_shop

MITSCHNITT = json.loads(antwort("o2_vertiefung_iphone17pro.json.gz"))
YOUNG = json.loads(antwort("o2_young_iphone18pro_20261123.json.gz"))


MITSCHNITT_URL = next(iter(MITSCHNITT["antworten"]))  # Unlimited M Plus, 36 Raten
IPHONE_18 = YOUNG["std_url"]


def _shop(seiten, katalog, stattdessen):
    """Der Shop gibt jede gespeicherte Auswahl auch unter der Adresse ihrer
    Geräteseite aus. `stattdessen` ersetzt einzelne Antworten."""
    auswahl = {
        b64decode(url.rsplit("/", 1)[1]).decode(): text
        for url, text in seiten.items()
        if "/rest/configuration/" in url
    }

    def shop(url):
        if "/rest/catalog/" in url:
            return json.dumps(katalog) if "ratenzahlung" in url else None
        if url in stattdessen | seiten:
            return (seiten | stattdessen)[url]
        seite = re.search(
            r"/([^/]+)-details\?.*zielgruppe=(\w+)&ratenzahlung=(\d+).*&tarif=(.+)", url
        )
        if seite is None:
            return None
        geraet, gruppe, raten, tarif = seite.groups()
        tarif = tarif.removesuffix("-junge-leute")
        for name, text in auswahl.items():
            if f"{gruppe}-{geraet}-{raten}x" in name and f"{tarif}-online" in name:
                return text
        return None

    return shop


@pytest.fixture
def iphone_17(tmp_path, monkeypatch):
    """Die Zeilen des iPhone 17 Pro, 256 GB, 36 Raten, je Tarif."""

    def lauf(stattdessen=None):
        shop = _shop(MITSCHNITT["antworten"], MITSCHNITT["katalog"], stattdessen or {})
        zeilen = lies_shop("o2", shop, tmp_path, monkeypatch).zeilen
        return {
            z["tarif_id"].removeprefix("o2-mobile-"): z
            for z in zeilen
            if (z["speicher_gb"], z["laufzeit_monate"]) == ("256", "36")
        }

    return lauf


def test_jeder_tarif_steht_mit_seinem_anschlusspreis_in_der_summe(iphone_17):
    """Summe = 1 € + 36 x 36,50 € + 36 x Tarif + Anschluss + 6,99 € Versand."""
    assert {
        tarif: kurz(z, "tarif_monatlich", "anschlusspreis", "gesamtkosten_eur")
        for tarif, z in iphone_17().items()
    } == {
        "unlimited-l": (39.99, 0, 2761.63),
        "unlimited-l-plus": (29.99, 0, 2401.63),
        "unlimited-m": (29.99, 0, 2401.63),
        "unlimited-m-plus": (19.99, 0, 2041.63),
        "unlimited-s-special": (24.99, 39.99, 2261.62),
        "unlimited-s-special-plus": (19.99, 39.99, 2081.62),
        "l": (24.99, 0, 2221.63),
        "l-plus": (19.99, 0, 2041.63),
        "on-demand-m": (19.99, 39.99, 2081.62),
        "on-demand-m-plus": (14.99, 39.99, 1901.62),
        "s": (14.99, 39.99, 1901.62),
        # Ab Monat 25 kostet dieser Tarif 29,99 €.
        "special": (14.99, 0, 2041.63),
    }


def test_speicher_und_farbe_stimmen_auch_mit_bindestrich_im_namen(
    tmp_path, monkeypatch
):
    """Der Shop schreibt „256gb“ oder „256-gb“."""
    mitschnitt = {
        teil: json.loads(json.dumps(MITSCHNITT[teil]).replace("256gb", "256-gb"))
        for teil in ("antworten", "katalog")
    }
    shop = _shop(mitschnitt["antworten"], mitschnitt["katalog"], {})
    zeilen = lies_shop("o2", shop, tmp_path, monkeypatch).zeilen
    gelesen = {kurz(z, "speicher_gb", "farbe") for z in zeilen}
    assert gelesen == {(256, "silber"), (512, "silber")}


@pytest.mark.parametrize(
    "antwort_des_shops",
    [
        pytest.param("", id="Seite nicht lesbar"),
        pytest.param(MITSCHNITT["antworten"][MITSCHNITT_URL], id="anderer Tarif"),
    ],
)
def test_ohne_bestaetigten_anschlusspreis_gibt_es_keine_summe(
    iphone_17, antwort_des_shops
):
    seite = MITSCHNITT_URL.replace("-m-plus", "-l-plus")
    zeile = iphone_17({seite: antwort_des_shops})["unlimited-l-plus"]
    assert kurz(zeile, "anschlusspreis", "gesamtkosten_eur", "luecke") == (
        None,
        None,
        "Anschlusspreis",
    )


@pytest.fixture
def iphone_18(tmp_path, monkeypatch):
    """Die Zeilen des iPhone 18 Pro für Kunden unter 29 Jahren."""

    def lauf(stattdessen=None):
        # Den Katalog gibt es nur vom iPhone 17 Pro gespeichert.
        katalog = json.dumps(MITSCHNITT["katalog"])
        for alt, neu in (
            ("iphone-17", "iphone-18"),
            ("iPhone 17", "iPhone 18"),
            ("36xhigh", "24xhigh"),
            ("unlimited-m-plus", "unlimited-m"),
        ):
            katalog = katalog.replace(alt, neu)
        einstieg = IPHONE_18.replace("ratenzahlung=24", "ratenzahlung=36")
        seiten = {einstieg: YOUNG["seiten"][IPHONE_18]} | (stattdessen or {})
        shop = _shop(YOUNG["seiten"], json.loads(katalog), seiten)
        ergebnis = lies_shop("o2", shop, tmp_path, monkeypatch)
        lauf.ausgaenge = ergebnis.bericht["ausgaenge"]
        lauf.fehler = ergebnis.bericht["fehler"]
        return [z for z in ergebnis.zeilen if z["kundengruppe"] == "young"]

    return lauf


def test_angebote_fuer_junge_leute_stehen_mit_ihren_preisen_dabei(iphone_18):
    """Die Seite „Unter 29 Jahre“ nennt am 23.11.2026 „100 GB+ ab 84,99 €“, das
    sind 65,00 € für das Gerät und 19,99 € für den Tarif, bei 36 Raten 63,49 €."""
    assert {
        kurz(
            z,
            "tarif_name",
            "laufzeit_monate",
            "geraet_zuzahlung",
            "geraet_monatsrate",
            "tarif_monatlich",
        )
        for z in iphone_18()
    } == {
        (f"O2 Mobile {name} (24 Mon.)", raten, zuzahlung, rate, tarif)
        for raten, zuzahlung, rate in ((24, 7, 65), (36, 1, 43.5))
        for name, tarif in (
            ("Unlimited L mit 300 MBit/s", 39.99),
            ("Unlimited M mit 100 MBit/s", 29.99),
            ("Unlimited S Special mit 15 MBit/s", 24.99),
            ("L mit 300 GB+", 24.99),
            ("M mit 100 GB+", 19.99),
            ("S mit 30 GB+", 14.99),
        )
    }


def test_ein_normales_angebot_gilt_nie_als_angebot_fuer_junge_leute(iphone_18):
    """Der Shop antwortet unter der Young-Adresse mit dem normalen Angebot."""
    normal = YOUNG["seiten"][IPHONE_18]
    assert iphone_18({YOUNG["young_url"]: normal}) == []


def test_jeder_tarif_fuer_junge_leute_hat_seine_eigene_summe(iphone_18):
    """Alle Young-Tarife eines Geräts haben dieselbe Shop-Adresse.
    Summe = 7 € + 24 x 65 € + 24 x Tarif + Anschluss + 6,99 € Versand."""
    assert {
        z["tarif_id"].removeprefix("o2-mobile-").removesuffix("-junge-leute"): kurz(
            z, "tarif_monatlich", "anschlusspreis", "gesamtkosten_eur"
        )
        for z in iphone_18()
        if z["laufzeit_monate"] == "24"
    } == {
        "unlimited-l": (39.99, 0, 2533.75),
        "unlimited-m": (29.99, 0, 2293.75),
        "unlimited-s-special": (24.99, 0, 2173.75),
        "l": (24.99, 0, 2173.75),
        "m": (19.99, 0, 2053.75),
        "s": (14.99, 39.99, 1973.74),
    }


def _frueher_gemessen(tmp_path, tag):
    """Für den Tarif L stehen 11,11 € Anschlusspreis von `tag` in der Messdatei."""
    seite = IPHONE_18.split("&tarif=")[0]
    messseite = seite.replace("privatkunden", "studenten")
    satz = {
        "url": seite,
        "mess_url": f"{messseite}&tarif=o2-mobile-l-junge-leute",
        "status": "gemessen",
        "anschluss": 11.11,
        "tarif_slug": "o2-mobile-l-junge-leute",
        "gemessen_am": tag,
    }
    (tmp_path / "o2_nachmessung.jsonl").write_text(json.dumps(satz) + "\n")
    return satz["mess_url"]


def _mit_altem_wert(zeilen):
    return {z["tarif_id"] for z in zeilen if z["anschlusspreis"] == "11.11"}


def test_eine_fruehere_messung_gilt_weiter_und_nur_fuer_ihren_tarif(
    iphone_18, tmp_path
):
    """Gemessene Anschlusspreise werden nicht jeden Tag neu abgerufen."""
    _frueher_gemessen(tmp_path, "2026-12-26")
    assert _mit_altem_wert(iphone_18()) == {"o2-mobile-l-junge-leute"}


def test_nach_einer_woche_wird_neu_gemessen(iphone_18, tmp_path):
    _frueher_gemessen(tmp_path, "2026-12-25")
    assert _mit_altem_wert(iphone_18()) == set()


def test_laesst_sich_nicht_neu_messen_bleibt_der_alte_wert(iphone_18, tmp_path):
    messseite = _frueher_gemessen(tmp_path, "2026-12-25")
    assert _mit_altem_wert(iphone_18({messseite: ""})) == {"o2-mobile-l-junge-leute"}
    assert "1 alte Messungen nicht erneuert" in iphone_18.fehler
    # Ohne den Versuch zu merken, versperrt er jeden Tag einer anderen den Platz.
    letzte = (tmp_path / "o2_nachmessung.jsonl").read_text().splitlines()[-1]
    assert json.loads(letzte)["versucht_am"] == "2027-01-02"


def test_eine_gestoerte_young_seite_gilt_als_nicht_gelesen(iphone_18):
    """Nur so bleiben die Young-Preise des Geräts von gestern stehen."""
    assert iphone_18({YOUNG["young_url"]: ""}) == []
    assert ("Apple iPhone 18 Pro", "young", "fehler") in {
        (a.get("geraet"), a.get("kundengruppe"), a["ausgang"])
        for a in iphone_18.ausgaenge
    }


def test_wehrt_o2_mittendrin_ab_gilt_kein_geraet_als_gelesen(iphone_18):
    """Nach der Abwehr fragt der Lauf nicht weiter; was fehlt, ist unbekannt."""
    iphone_18({YOUNG["young_url"]: Antwort(403, "", schutz=True)})
    ohne_geraet = [a for a in iphone_18.ausgaenge if not a.get("geraet")]
    assert "fehler" in {a["ausgang"] for a in ohne_geraet if not a.get("url")}
