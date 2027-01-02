"""MediaMarkt und Saturn: aus den gespeicherten Antworten der gemeinsamen
Tarifwelt werden die Zeilen der Preistabelle (Abrufe vom 08.11.2026)."""

import json
import re

import pytest
from preislauf import Antwort, antwort, kurz, lies_shop

from telco_radar.collect.geraete.basis import GeraeteAbrufFehler

TELEKOM = "6a3e48fce8ef8ed1c9722b21"
ZWEITER_TELEKOM = "6a4fa953e99afc2623440c61"
O2_IPHONE, O2_GALAXY = "6a1e946e959a3938fb86c58d", "694953fa6ea7f51cc6762f38"
IPHONE, GALAXY = "iphone-17", "galaxy-s26"
SEITEN = {
    IPHONE: "productdetail_iphone17_o2doppelkarte",
    GALAXY: "productdetail_galaxys26_standard",
}
LISTEN = {
    "68c2d649b31debf7ff0c86c4": "tarifliste_iphone17",
    "66868692b87d976eef0a0b7b": "tarifliste_galaxys26",
}
ANGEBOTE = {
    (IPHONE, TELEKOM): "detail_iphone17_256_telekom_allnet50",
    (IPHONE, O2_IPHONE): "detail_iphone17_256_o2_unlimited_m",
    (GALAXY, TELEKOM): "detail_galaxys26_256_telekom_allnet50",
    (GALAXY, O2_GALAXY): "detail_galaxys26_256_o2_mobile_m_promo",
}
NICHT_WAEHLBAR = '{"offerId": "", "tariff": {"_id": ""}, "hardware": null}'


def _datei(name):
    return antwort(f"tarifwelt_mm_{name}_20261108.json")


@pytest.fixture
def lies(tmp_path, monkeypatch):
    """Ein Lauf; `stoerung(art, geraet, tarif)` ersetzt eine Antwort, `aendere(daten)`
    verändert jedes Angebot, `seite(daten)` jede Geräteseite."""

    def lauf(aendere=None, seite=None, stoerung=lambda *_: None, sitemap=None):
        def shop(url):
            if url == "https://tarife.mediamarkt.de/sitemap.xml":
                return sitemap
            if "/v1/productdetail/" not in url:
                return None
            rest = url.split("/v1/productdetail/")[1]
            if "/tariff?" in rest:
                return stoerung("liste", "", "") or _datei(LISTEN[rest.split("/")[0]])
            geraet, _, abfrage = rest.partition("?")
            if not abfrage:
                text = stoerung("seite", geraet, "")
                if text or geraet not in SEITEN:
                    return text or NICHT_WAEHLBAR
                return _veraendert(_datei(SEITEN[geraet]), seite)
            tarif = re.search("tfi=([0-9a-f]+)", abfrage)[1]
            if text := stoerung("angebot", geraet, tarif):
                return text
            if (geraet, tarif) not in ANGEBOTE:
                return NICHT_WAEHLBAR
            return _veraendert(_datei(ANGEBOTE[geraet, tarif]), aendere)

        # Die unbegrenzte Stufe XL lässt auch o2 Unlimited M zu.
        return lies_shop(
            "tarifwelt", shop, tmp_path, monkeypatch, leiter=[("XL", float("inf"))]
        )

    return lauf


def _veraendert(text, aendere):
    daten = json.loads(text)
    if aendere:
        aendere(daten)
    return json.dumps(daten)


SPALTEN = (
    "geraet",
    "anbieter",
    "geraet_zuzahlung",
    "tarif_monatlich",
    "anschlusspreis",
    "gesamtkosten_eur",
)


def test_jedes_angebot_wird_mit_allen_kosten_eine_zeile(lies):
    """Summe = Zuzahlung + 24 x Tarif + Anschluss + 5,95 € Versand."""
    zeilen = lies().zeilen
    assert {kurz(z, *SPALTEN) for z in zeilen} == {
        (
            "Apple iPhone 17",
            "Saturn/MediaMarkt · Telekom-Netz",
            419.99,
            29.99,
            39.99,
            1185.69,
        ),
        (
            "Apple iPhone 17",
            "Saturn/MediaMarkt · o2-Netz",
            369.99,
            29.99,
            39.99,
            1135.69,
        ),
        (
            "Samsung Galaxy S26",
            "Saturn/MediaMarkt · Telekom-Netz",
            159.99,
            29.99,
            39.99,
            925.69,
        ),
        (
            "Samsung Galaxy S26",
            "Saturn/MediaMarkt · o2-Netz",
            379.99,
            19.99,
            39.99,
            905.69,
        ),
    }
    assert {
        kurz(z, "speicher_gb", "laufzeit_monate", "kundengruppe") for z in zeilen
    } == {(256, 24, "Standard")}


def _variante(**felder):
    return lambda daten: daten["hardware"]["variants"][0].update(felder)


def _tarif(**felder):
    return lambda daten: daten["tariff"].update(felder)


def test_eine_monatliche_geraeterate_zaehlt_ueber_24_monate(lies):
    zeilen = lies(_variante(monthlyPrice=12.5)).zeilen
    summen = {z["gesamtkosten_eur"] for z in zeilen if "iPhone" in z["geraet"]}
    assert summen == {"1485.69", "1435.69"}  # je 300 € mehr


def test_der_link_oeffnet_genau_die_gelesene_variante(lies):
    (link,) = [
        z["quelle_url"] for z in lies().zeilen if z["geraet_zuzahlung"] == "419.99"
    ]
    assert link == (
        "https://tarife.mediamarkt.de/smartphones/apple/iphone-17/?speicher=256"
        f"&tfi={TELEKOM}&ogi=68c2d649b31debf7ff0c86c4"
        "&ofi=6ada20a5903654b324c7ead4&hwi=68c2cc264a986e88ff5cfb12_HW110228-1"
    )


def test_ein_wechselbonus_steht_dabei_und_senkt_den_preis_nicht(lies):
    (zeile,) = [z for z in lies().zeilen if z["geraet_zuzahlung"] == "419.99"]
    assert "50.00 EUR, eingerechnet: nein" in zeile["aktionen"]
    assert zeile["gesamtkosten_eur"] == "1185.69"


def test_ein_young_tarif_steht_unter_seiner_kundengruppe(lies):
    zeilen = lies(_tarif(name="Magenta Mobil XL Young 5G")).zeilen
    assert {z["kundengruppe"] for z in zeilen} == {"Young"}


def test_gleichnamige_tarife_behalten_je_eine_eigene_zeile(lies):
    """Der Shop führt „Allnet Flat 50GB“ im Telekom-Netz zweimal."""
    zweiter = _datei(ANGEBOTE[IPHONE, TELEKOM]).replace(TELEKOM, ZWEITER_TELEKOM)
    zeilen = lies(
        stoerung=lambda art, geraet, tarif: (
            zweiter if (geraet, tarif) == (IPHONE, ZWEITER_TELEKOM) else None
        )
    ).zeilen
    namen = [z["tarif_name"] for z in zeilen if z["geraet_zuzahlung"] == "419.99"]
    assert len(set(namen)) == 2
    assert all(name.startswith("Allnet Flat 50GB") for name in namen)


def test_ein_geraet_mit_einem_terabyte_hat_1024_gb(lies):
    """Der Shop schreibt 1.000 GB, die übrigen Anbieter 1.024."""

    def terabyte(daten):
        geraet = daten["hardware"]
        for variante in geraet["variants"] + geraet.get("variantFilter", []):
            variante["storage"] = 1000
        for posten in daten.get("costs", {}).get("oneTimeCosts", {}).get("items", []):
            posten["label"] = posten["label"].replace("256 GB", "1000 GB")

    zeilen = lies(terabyte, seite=terabyte).zeilen
    assert {z["speicher_gb"] for z in zeilen} == {"1024"}


def _ohne(daten, *pfad):
    for teil in pfad[:-1]:
        daten = daten[teil]
    del daten[pfad[-1]]


def _posten(daten, art="oneTimeCosts"):
    return daten["costs"][art]["items"]


def _preise(*abschnitte):
    return {
        "averagePrice": 0,
        "intervals": [
            {
                "ebootisId": "x",
                "monthInterval": 0,
                "startMonth": von,
                "endMonth": bis,
                "price": preis,
            }
            for von, bis, preis in abschnitte
        ],
    }


@pytest.mark.parametrize(
    "aendere, grund",
    [
        # Die Antwort gehört zu einem anderen Gerät.
        (lambda d: d["hardware"].update(name="iPhone 17e"), "'iPhone 17e' statt"),
        (_variante(ebootisId="HW999999-9"), "andere Hardware"),
        (_variante(storage=512), "anderer Speicher"),
        (lambda d: d["hardware"]["variants"].append({}), "2 Varianten statt 1"),
        # Das Gerät ist nicht lieferbar.
        (_variante(stock=0), "nicht lieferbar"),
        (lambda d: _ohne(d["hardware"]["variants"][0], "stock"), "Lieferbarkeit"),
        # Ein Betrag fehlt oder passt nicht zu den anderen.
        (_variante(price=189.99), "weicht vom Geraetepreis"),
        (
            lambda d: _ohne(d["hardware"]["variants"][0], "monthlyPrice"),
            "geraet_monatsrate fehlt",
        ),
        (_variante(monthlyPrice=-1), "negativ"),
        (
            lambda d: _posten(d).append({"label": "Hülle", "amount": 0}),
            "2 Geraeteposten",
        ),
        (lambda d: _posten(d)[2].update(amount=6.95), "Versand 6.95"),
        (lambda d: _posten(d).pop(2), "Versand None"),
        (lambda d: _posten(d, "monthlyCosts")[0].update(amount=35), "Monatsposten"),
        (lambda d: _posten(d, "monthlyCosts").clear(), "Kostenposten fehlen"),
        (lambda d: d["costs"]["oneTimeCosts"].update(totalAmount=1), "Einmalsumme"),
        (
            lambda d: _ohne(d, "costs", "oneTimeCosts", "totalAmount"),
            "totalAmount fehlt",
        ),
        # Der Preis gilt nicht für jeden oder nicht für die ganzen 24 Monate.
        (
            _tarif(pricingIntervals=_preise((1, 6, 9.99), (7, 0, 29.99))),
            "Preis wechselt",
        ),
        (_tarif(cashback=100), "Cashback"),
        (_tarif(seniors=True), "Senioren"),
        (_tarif(name="Allnet Flat Kids"), "kids"),
        (_tarif(name="Allnet Flat Aktion"), "aktion"),
        (_tarif(name="Doppelkarte Allnet"), "doppelkarte"),
    ],
)
def test_ein_zweifelhaftes_angebot_bekommt_keinen_preis(lies, aendere, grund):
    ergebnis = lies(aendere)
    assert ergebnis.zeilen == []
    assert grund in ergebnis.gruende()


def test_ein_hoeherer_preis_nach_24_monaten_stoert_nicht(lies):
    spaeter = _tarif(pricingIntervals=_preise((1, 24, 29.99), (25, 0, 34.99)))
    assert len(lies(spaeter).zeilen) == 4


def _farben(daten):
    """Die Farben des Geräts; die erste ist vorgewählt."""
    return daten["hardware"]["variantFilter"]


@pytest.mark.parametrize(
    "aendere",
    [
        pytest.param(lambda farbe: farbe.update(available=False), id="ausverkauft"),
        pytest.param(lambda farbe: farbe.pop("available"), id="Angabe fehlt"),
    ],
)
def test_ohne_lieferbare_farbe_gibt_es_keinen_preis(lies, aendere):
    ergebnis = lies(seite=lambda d: [aendere(farbe) for farbe in _farben(d)])
    assert ergebnis.zeilen == []
    assert "nicht lieferbar" in ergebnis.gruende()
    # Ausverkauft ist gelesen: Der Preis von gestern verschwindet.
    gestoert = {a["geraet"] for a in ergebnis.bericht["ausgaenge"]}
    assert not gestoert & {"Apple iPhone 17", "Samsung Galaxy S26"}


def test_ist_nur_die_vorgewaehlte_farbe_ausverkauft_gilt_eine_andere(lies):
    zweite = {}

    def erste_ausverkauft(daten):
        _farben(daten)[0]["available"] = False
        zweite[daten["hardware"]["id"]] = _farben(daten)[1]["hwi"].split("_")[1]

    def zweite_farbe(daten):
        kennung = zweite[daten["hardware"]["id"]]
        daten["hardware"]["variants"][0]["ebootisId"] = kennung

    zeilen = lies(zweite_farbe, seite=erste_ausverkauft).zeilen
    assert len(zeilen) == 4
    assert not [z for z in zeilen if z["quelle_url"].endswith("-1")]


def test_zwischen_zwei_abrufen_liegt_mindestens_eine_sekunde(lies):
    ergebnis = lies()
    assert ergebnis.gewartet > 0.9 * (len(ergebnis.abrufe) - 1)


def test_super_select_laeuft_im_o2_netz(lies):
    netze = {z["anbieter"] for z in lies(_tarif(carrierName="Super Select")).zeilen}
    assert netze == {"Saturn/MediaMarkt · o2-Netz"}


@pytest.mark.parametrize(
    "abwehr", [Antwort(403, "Forbidden"), Antwort(503, "", schutz=True)]
)
def test_wehrt_der_shop_ab_endet_der_lauf_ohne_zweiten_versuch(lies, abwehr):
    ergebnis = lies(stoerung=lambda *_: abwehr)
    assert ergebnis.zeilen == []
    assert len(ergebnis.abrufe) == 1


def test_ein_kurzer_serverfehler_kostet_keine_zeile(lies):
    fehler = [Antwort(503, "")] * 2
    ergebnis = lies(stoerung=lambda *_: fehler.pop() if fehler else None)
    assert len(ergebnis.zeilen) == 4


def _zeitueberschreitung():
    raise OSError("Zeitüberschreitung")


@pytest.mark.parametrize(
    "antwort_des_shops, grund",
    [
        (lambda: Antwort(404, ""), "404"),
        (lambda: Antwort(503, ""), "503"),
        (_zeitueberschreitung, "Zeitüberschreitung"),
    ],
)
def test_eine_kaputte_geraeteseite_kostet_nur_dieses_geraet(
    lies, antwort_des_shops, grund
):
    ergebnis = lies(
        stoerung=lambda art, geraet, _: (
            antwort_des_shops() if (art, geraet) == ("seite", IPHONE) else None
        )
    )
    assert {z["geraet"] for z in ergebnis.zeilen} == {"Samsung Galaxy S26"}
    # Nur so bleiben seine Preise von gestern stehen.
    (gestoert,) = [
        a for a in ergebnis.bericht["ausgaenge"] if a["geraet"] == "Apple iPhone 17"
    ]
    assert gestoert["ausgang"] == "fehler"
    assert grund in gestoert["grund"]


def test_verbietet_robots_txt_den_abruf_endet_der_lauf(lies):
    def verboten():
        raise GeraeteAbrufFehler("robots.txt verbietet die Adresse")

    ergebnis = lies(stoerung=lambda *_: verboten())
    assert ergebnis.zeilen == []
    assert len(ergebnis.abrufe) == 1


def _sitemap(*modelle):
    seiten = (f"https://tarife.mediamarkt.de/smartphones/{m}/" for m in modelle)
    return "<urlset>" + "".join(f"<loc>{s}</loc>" for s in seiten) + "</urlset>"


BEKANNT = "apple/iphone-17", "samsung/galaxy-a18"
NEU = "apple/iphone-99"


def _neue_modelle(ergebnis):
    fehler = ergebnis.bericht["fehler"]
    return [f.split(" fehlt in ")[0] for f in fehler if " fehlt in " in f]


def _seite_von_iphone_99(text):
    def antworte(art, geraet, _):
        return text if (art, geraet) == ("seite", "iphone-99") else None

    return antworte


def test_verkauft_der_shop_ein_unbekanntes_modell_warnt_der_lauf(lies, capsys):
    ergebnis = lies(
        stoerung=_seite_von_iphone_99(_datei(SEITEN[IPHONE])),
        sitemap=_sitemap(*BEKANNT, NEU, f"{NEU}-aktion"),
    )
    assert _neue_modelle(ergebnis) == ["apple iphone-99"]
    assert "::warning::" in capsys.readouterr().out
    assert len(ergebnis.zeilen) == 4
    # Die bekannten Geräte sind trotzdem gelesen.
    assert ergebnis.bericht["modelle_gelesen"] == ergebnis.bericht["modelle_soll"]


def test_ein_unbekanntes_modell_ohne_lieferbare_farbe_ist_keine_warnung(lies):
    def ausverkauft(daten):
        for farbe in _farben(daten):
            farbe["available"] = False

    seite = _veraendert(_datei(SEITEN[IPHONE]), ausverkauft)
    ergebnis = lies(stoerung=_seite_von_iphone_99(seite), sitemap=_sitemap(NEU))
    assert ergebnis.bericht["fehler"] == []


def test_ohne_modellliste_des_shops_bleiben_die_preise(lies):
    ergebnis = lies(sitemap=Antwort(500, ""))
    assert len(ergebnis.zeilen) == 4
    assert "HTTP 500" in " ".join(ergebnis.bericht["fehler"])
