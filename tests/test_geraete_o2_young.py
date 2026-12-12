"""o2 Young („Unter 29 Jahre“): dieselbe Schnittstelle, eigene Bündel, nie im Vergleich.

DER BEFUND (Konfigurator, 23.11.2026)
-------------------------------------
Jede Konfigurationsantwort nennt unter ``customerSegments`` die Gruppen Neukunden,
O2 Kunden und „Unter 29 Jahre“ (``STUDENTEN``), je mit eigener ``selectCall``-Adresse
im selben Medientyp. Die Seitenadresse ``zielgruppe=studenten`` hilft nicht: die Seite
setzt sie auf ``privatkunden`` zurück.

DIE FIXTURE (``o2_young_iphone18pro_20261123.json.gz``) sind echte Abrufe vom
23.11.2026 (TelcoRadar/1.0, robots.txt geprüft), gekürzt, Werte unverändert: die
Startseite Apple iPhone 18 Pro 256 GB silber (Standard), ihre Young-Antwort mit 24 und
36 Raten und die fünf anderen Young-Tarife. Gegenprobe der Seite: „Unlimited 15 MBit/s
ab 89,99 €“ = 65,00 € Rate + 24,99 € Tarif, „100 GB+ ab 84,99 €“ = 65,00 € + 19,99 €;
bei 36 Raten 63,49 € = 43,50 € + 19,99 € (Angabe Antonio, selbe Seite).
"""

from __future__ import annotations

import copy
import dataclasses
import gzip
import json
import shutil
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import pytest
import test_geraete_buendel_kopf_zeitraum as basis
from bestand_pfad import ZUSTAND
from bs4 import BeautifulSoup
from test_geraete_browser_fixture import HEUTE as SEITEN_HEUTE

from telco_radar.analyze.geraete_pruefstatus import buendel_zaehlt
from telco_radar.analyze.tco_buendel import aus_rohsaetzen
from telco_radar.analyze.tco_store import TcoDB
from telco_radar.collect.geraete import GeraeteAbrufFehler, o2
from telco_radar.collect.geraete import o2_young as young
from telco_radar.collect.geraete.ratenlaufzeit import phasen_aus_preiszeilen
from telco_radar.collect.geraete.sammelfrist import Frist
from telco_radar.report.html import render_site
from telco_radar.tarif_bezug import Tarifbestand
from telco_radar.tco_kosten import kosten_ueber

_FIX = Path(__file__).parent / "fixtures" / "geraete"
SKU = "apple-iphone-18-pro-256gb-silber"
TAG = "2026-11-23"


@pytest.fixture(scope="module")
def mitschnitt() -> dict:
    with gzip.open(_FIX / "o2_young_iphone18pro_20261123.json.gz", "rt") as fh:
        return json.load(fh)


def _hole(mitschnitt, protokoll=None):
    def hole(url):
        if protokoll is not None:
            protokoll.append(url)
        if url not in mitschnitt["seiten"]:
            raise GeraeteAbrufFehler("nicht im Mitschnitt", status=404)
        return mitschnitt["seiten"][url]

    return hole


def _basis(mitschnitt) -> dict:
    return {
        "url": mitschnitt["std_url"],
        "quelle": "o2_buendel",
        "strukturierter_name": "Apple iPhone 18 Pro",
        "sku": "x",
    }


def _lesen(mitschnitt, weiter=None, zaehler=None, protokoll=None):
    z = {} if zaehler is None else zaehler
    return o2.vertiefe_buendel(
        _hole(mitschnitt, protokoll), [_basis(mitschnitt)], weiter, z
    )


@pytest.fixture(scope="module")
def saetze(mitschnitt) -> list[dict]:
    return _lesen(mitschnitt)


def _jung(saetze):
    return [s for s in saetze if s.get("kundengruppe") == "young"]


def _je(saetze, raten, tarif):
    (s,) = [
        s
        for s in _jung(saetze)
        if s["laufzeit_monate"] == raten and tarif in s["tarif_name"]
    ]
    return s


def test_die_antwort_nennt_die_gruppe_unter_29_mit_eigener_adresse(mitschnitt):
    standard = o2.lies_konfiguration(mitschnitt["seiten"][mitschnitt["std_url"]])
    antwort = o2.lies_konfiguration(mitschnitt["seiten"][mitschnitt["young_url"]])

    assert young.young_link(standard) == mitschnitt["young_url"]
    assert young.young_link(antwort) == mitschnitt["young_url"]
    assert not young.ist_young(standard) and young.ist_young(antwort)
    assert (standard["targetGroup"], antwort["targetGroup"]) == (
        "PRIVATKUNDEN",
        "STUDENTEN",
    )


def test_gegenprobe_antwort_ohne_gruppe_hat_keine_young_adresse(mitschnitt):
    antwort = o2.lies_konfiguration(mitschnitt["seiten"][mitschnitt["std_url"]])
    antwort["customerSegments"]["customerSegmentOptions"].pop()

    assert young.young_link(antwort) == ""


def test_die_young_saetze_tragen_die_preise_der_seite(saetze):
    """Die Zahlen der Seite „Unter 29 Jahre“ (Unlimited 15 MBit/s 89,99 €, 100 GB+
    84,99 €, bei 36 Raten 63,49 €), je als Rate + Tarif."""
    s24 = _je(saetze, 24, "Unlimited S Special")
    assert (s24["geraet_monatsrate"], s24["tarif_monatlich"]) == (65.0, 24.99)
    assert s24["geraet_zuzahlung"] == 7.0
    s24 = _je(saetze, 24, "Mobile M mit 100 GB+")
    assert round(s24["geraet_monatsrate"] + s24["tarif_monatlich"], 2) == 84.99
    s36 = _je(saetze, 36, "Mobile M mit 100 GB+")
    assert round(s36["geraet_monatsrate"] + s36["tarif_monatlich"], 2) == 63.49
    assert s36["geraet_zuzahlung"] == 1.0


def test_nur_angebotene_kombinationen_je_gruppe(saetze):
    """Sechs Tarife, 24 und 36 Raten, 256 GB: zwölf Zeilen; der Standard bleibt eine."""
    jung = _jung(saetze)
    assert sorted((s["laufzeit_monate"], s["speicher_gb"]) for s in jung) == sorted(
        [(24, 256)] * 6 + [(36, 256)] * 6
    )
    assert len({s["tarif_name"] for s in jung}) == 6
    assert all(s["angebot"].startswith("studenten-") for s in jung)
    standard = [s for s in saetze if "kundengruppe" not in s]
    assert [s["angebot"] for s in standard] == [
        "privatkunden-apple-iphone-18-pro-256gb-silber-24xhigh"
    ]


def test_der_originalname_des_tarifs_bleibt(saetze):
    namen = {s["tarif_name"] for s in _jung(saetze)}
    assert "O2 Mobile Unlimited M mit 100 MBit/s (24 Mon.)" in namen
    assert not any("young" in n.lower() or "junge" in n.lower() for n in namen)


def test_der_beleglink_wahlt_keinen_tarif_den_die_seite_nicht_kennt(saetze):
    """``tarif=…-junge-leute`` gibt es auf der Seite der Privatkunden nicht; die REST-
    Adresse ist keine Seite für Leser."""
    for s in _jung(saetze):
        frage = parse_qs(urlsplit(s["url"]).query)
        assert "tarif" not in frage and "/e-shop/rest/" not in s["url"]
        assert f"ratenzahlung={s['laufzeit_monate']}" in s["url"]
        assert "Unter 29 Jahre" in s["kundengruppe_beleg"]


def test_ohne_phase_ist_die_aktionszeit_kein_beleg(saetze):
    """Die Antwort nennt keinen Preis „ab dem X. Monat“: keine Phase."""
    assert all(s["tarif_phasen"] == [] for s in _jung(saetze))


def test_nennt_die_seite_einen_preis_ab_monat_25_entstehen_zwei_phasen(mitschnitt):
    pv = o2.lies_konfiguration(mitschnitt["seiten"][mitschnitt["young_url"]])
    pv = copy.deepcopy(pv)
    pv["priceSummary"]["recurringChargesListEntries"].append(
        {"description": "ab dem 25. Monat: 39,99 €", "amount": "39,99 €"}
    )
    assert phasen_aus_preiszeilen(pv, 36, 29.99) == [
        {
            "von_monat": 1,
            "bis_monat": 24,
            "betrag": 29.99,
            "beleg": "priceSummary: Tarif mtl. (Mindestlaufzeit 24 Monate): 29,99 €",
        },
        {
            "von_monat": 25,
            "bis_monat": 36,
            "betrag": 39.99,
            "beleg": "priceSummary: ab dem 25. Monat: 39,99 €",
        },
    ]
    assert (
        phasen_aus_preiszeilen(
            o2.lies_konfiguration(mitschnitt["seiten"][mitschnitt["young_url"]]),
            36,
            29.99,
        )
        == []
    )


def test_eine_standardantwort_unter_der_young_adresse_wird_nie_young(mitschnitt):
    seiten = dict(mitschnitt["seiten"])
    seiten[mitschnitt["young_url"]] = seiten[mitschnitt["std_url"]]
    z: dict = {}

    saetze = o2.vertiefe_buendel(
        _hole({"seiten": seiten}), [_basis(mitschnitt)], None, z
    )

    assert _jung(saetze) == [] and z["young_andere_gruppe"] == 1
    assert len(saetze) == 1


def test_standard_bleibt_unberuehrt_wenn_young_nicht_gelesen_wird(mitschnitt, saetze):
    ohne = o2.vertiefe_buendel(
        _hole(
            {
                "seiten": {
                    mitschnitt["std_url"]: mitschnitt["seiten"][mitschnitt["std_url"]]
                }
            }
        ),
        [_basis(mitschnitt)],
        None,
        {},
    )
    standard = [s for s in saetze if "kundengruppe" not in s]
    assert ohne == standard


class _Restzeit(Frist):
    def __init__(self, rest: float):
        super().__init__(None)
        self._rest = rest

    def restzeit(self) -> float:
        return self._rest


def test_bei_knapper_restzeit_faellt_young_aus_und_wird_benannt(mitschnitt, saetze):
    """Regel 8: Young läuft nach dem Standard und nur mit Reserve in der Frist des
    Anbieters. Der Standard bleibt gleich, Young fehlt mit Zähler `young_frist`."""
    z: dict = {}
    protokoll: list = []

    knapp = _lesen(
        mitschnitt, _Restzeit(young.YOUNG_RESERVE_SEKUNDEN - 1), z, protokoll
    )

    assert _jung(knapp) == [] and z["young_frist"] == 1
    assert mitschnitt["young_url"] not in protokoll
    assert knapp == [s for s in saetze if "kundengruppe" not in s]

    genug = _lesen(mitschnitt, _Restzeit(young.YOUNG_RESERVE_SEKUNDEN + 60))
    assert len(_jung(genug)) == 12


def test_ist_die_frist_des_anbieters_abgelaufen_gibt_es_kein_young(mitschnitt):
    z: dict = {}
    abgelaufen = Frist(0.0)

    assert abgelaufen() is False and abgelaufen.restzeit() < 0
    assert _jung(_lesen(mitschnitt, abgelaufen, z)) == []


def test_young_hoechstens_so_lange_wie_die_konstante(mitschnitt):
    zeit = iter([0.0])
    z: dict = {}

    def uhr():
        return next(zeit, young.YOUNG_HOECHSTENS_SEKUNDEN + 1.0)

    ergebnis = young.vertiefe_young(
        [(_basis(mitschnitt), mitschnitt["std_url"], mitschnitt["young_url"])],
        lambda: True,
        z,
        abruf=lambda u, zz: None,
        folge=lambda w, zz: lambda s, a: [],
        referenz=lambda ab, w, zz: None,
        saetze_aus=lambda *a: [],
        uhr=uhr,
    )

    assert ergebnis == [] and z["young_frist"] == 1


def _buendel(saetze, bestand=None):
    bestand = bestand or Tarifbestand.aus_datei(ZUSTAND / "tarife.jsonl")
    roh = [{**s, "anbieter": "o2", "sku_id": SKU} for s in saetze]
    return aus_rohsaetzen(roh, bestand, TAG)


def test_die_kette_ergibt_eigene_buendel_mit_young_schluessel(saetze):
    bilanz = _buendel(saetze)

    assert bilanz.ohne_tarif == 0 and bilanz.ungueltig == 0
    jung = [b for b in bilanz.buendel if b.kundengruppe == "young"]
    standard = [b for b in bilanz.buendel if b.kundengruppe is None]
    assert (len(jung), len(standard)) == (12, 1)
    ids = {b.id for b in bilanz.buendel}
    assert len(ids) == 13
    assert all(b.id.endswith(f"-young--{b.laufzeit_monate}m") for b in jung)
    assert not any("-young" in b.id for b in standard)
    assert all(
        not buendel_zaehlt("", [], TAG, None, "o2", b.tarif_name, "young") for b in jung
    )
    assert buendel_zaehlt("", [], TAG, None, "o2", standard[0].tarif_name, None)


def test_rechnung_24_raten_young(saetze):
    b = next(
        b
        for b in _buendel(saetze).buendel
        if b.kundengruppe == "young"
        and b.laufzeit_monate == 24
        and "Unlimited S Special" in b.tarif_name
    )

    kosten = kosten_ueber(b)

    # Anschlusspreis: seit dem Gegenbefund 11.12.2026 (Fußnote „0 €“,
    # berechnet 39,99 €) ist auch die 0 aus der Fußnote kein Beleg mehr.
    # Ohne eigene Messung (o2_nachmessen im Lauf) bleibt die benannte
    # Lücke statt einer Summe mit geratenem Anschlusspreis.
    assert (kosten.monate, kosten.luecken) == (24, ["Anschlusspreis"])
    assert kosten.gesamt is None


def test_36_raten_young_zaehlt_den_flachen_preis(saetze):
    """Der flache Young-Preis gilt bis zur letzten Rate (Antonio, 08.12.2026):
    1 + 36 × 29,99 + 36 × 43,50 + 0 = 1 + 1.079,64 + 1.566,00 = 2.646,64 €."""
    b = next(
        b
        for b in _buendel(saetze).buendel
        if b.kundengruppe == "young" and b.laufzeit_monate == 36
    )

    kosten = kosten_ueber(b)

    assert (kosten.monate, kosten.luecken) == (36, [])
    assert kosten.gesamt == 2646.64


def _baue_seite(tmp_path, saetze, billig: bool | None):
    """Die synthetische Geräteseite mit den Young-Bündeln der echten Kette; ``billig``
    setzt Anzahlung und Rate auf 1 €, ``None`` lässt Young weg."""
    site = basis._baue(tmp_path)
    wurzel = site.parent
    db = TcoDB(wurzel / "data" / "state" / "geraete_tco.json")
    kosten = {"geraet_monatsrate": 1.0, "geraet_zuzahlung": 1.0} if billig else {}
    jung = [b for b in _buendel(saetze).buendel if b.kundengruppe == "young"]
    db.upsert_buendel(
        [
            dataclasses.replace(
                b,
                sku_id=f"{basis.DEVICE}-256gb-schwarz",
                abgerufen_am=SEITEN_HEUTE,
                **kosten,
            )
            for b in (jung if billig is not None else [])
        ],
        SEITEN_HEUTE,
    )
    db.save(SEITEN_HEUTE)
    # Die Hauptansicht liest die Preis-Tabelle; die erste Fixture-Runde hat
    # sie schon ohne Young geschrieben. Löschen, damit die Brücke sie aus
    # dem ergänzten Bestand (inkl. kundengruppe Young) neu baut.
    (wurzel / "outputs" / "poc-daten" / "tabelle-alle.csv").unlink(missing_ok=True)
    shutil.rmtree(site)
    render_site(site, wurzel / "data" / "reports")
    return site


def _zeilen(seite):
    html = (seite / "data" / "bnd" / f"{basis.MODELL}.html").read_text(encoding="utf-8")
    return BeautifulSoup(html, "html.parser").select(".gr-bnd")


def _young_zeilen(zeilen):
    return [z for z in zeilen if "Young" in z.get_text(" ", strip=True)]


def _preise(zeilen):
    """Die Leitzahlen der Zeilen; eine Zeile mit Lücke (36 Raten) hat keine."""
    return [float(z["data-gesamt"]) for z in zeilen if z.get("data-gesamt")]


def _fuer_alle(zeilen):
    felder = ("data-anbieter", "data-lz", "data-gesamt", "data-band", "data-delta")
    return sorted(
        tuple(z.get(f) for f in felder)
        for z in zeilen
        if "Young" not in z.get_text(" ", strip=True)
    )


@pytest.fixture(scope="module")
def seite_billig(tmp_path_factory, saetze):
    return _baue_seite(tmp_path_factory.mktemp("o2young_billig"), saetze, True)


@pytest.fixture(scope="module")
def seite_ohne(tmp_path_factory, saetze):
    return _baue_seite(tmp_path_factory.mktemp("o2young_ohne"), saetze, None)


def test_o2_young_zeilen_sind_markiert_und_zaehlen_nicht_im_vergleich(
    seite_billig, seite_ohne
):
    """Die Young-Zeilen (1 € Rate) liegen unter jeder anderen. Ohne die Gegenprobe
    ``nur_kundengruppe`` verschöben sie Sieger, Δ und Band der Zeilen für alle."""
    billig = _zeilen(seite_billig)
    jung = _young_zeilen(billig)

    assert jung and {z["data-anbieter"] for z in jung} == {"o2"}
    assert all("Young · unter 29" in z.get_text(" ", strip=True) for z in jung)
    assert all(z.get("data-band") is None for z in jung)
    assert min(_preise(billig)) == min(_preise(jung))
    assert min(_preise(jung)) < min(_preise(_zeilen(seite_ohne)))

    assert _fuer_alle(billig) == _fuer_alle(_zeilen(seite_ohne))
    radar = "data/geraete-radar.html"
    assert (seite_billig / radar).read_text(encoding="utf-8") == (
        seite_ohne / radar
    ).read_text(encoding="utf-8")
