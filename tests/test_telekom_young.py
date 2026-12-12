"""Telekom Young (MagentaMobil S/M/L/XL Young, unter 28): vom Klick-Ergebnis zur Seite.

Fixtures (Herkunft in ``tests/fixtures/geraete/_herkunft.json``):

- ``telekom_young_tarife_20261123.json`` und ``telekom_young_details_20261123.json``:
  die Antworten ``/v2/tariffs`` und ``/v2/details`` der Klick-Erkundung vom 23.11.2026
  (iPhone 18 Pro 256 GB, ``tariffId=MF_17743&tariffCategoryId=page-1679``), gekürzt.
- ``telekom_young_ergebnis_20261123_abgeleitet.json``: ABGELEITET aus der Ergebnisdatei
  ``data/state/klick/telekom-4.json`` (Nachtlauf 23.11.2026, MagentaMobil L), mit Namen,
  Adresse und Phasen des Young-Tarifs; kein eigener Abruf.

``TEXT_YOUNG`` ist der Zusammenfassungstext der Seite (Erkundung 23.11.2026,
``karte-1.json``, Feld „text“); die Kachel eines Standardtarifs liest der Test aus
``tests/fixtures/gegenprobe/telekom.html``.

Gemessen wird die Kette: Antwort und Text geben dieselben zwei Phasen (sonst ein Befund,
kein Wert) → Rohsatz → eigenes Bündel mit Kundengruppe ``young`` → Rechnung → Seite.
Jede Zahl steht mit Gegenprobe da: der Standardtarif bleibt bei einer Phase, ein Young-
Tarif ohne den Aktionspreis ist eine Lücke, nie ein geschätzter Preis.
"""

from __future__ import annotations

import copy
import dataclasses
import json
import shutil

import pytest
import test_geraete_buendel_kopf_zeitraum as basis
from bestand_pfad import KACHELN, ZUSTAND, kachel_wurzel, lese_wurzel
from bs4 import BeautifulSoup
from tabelle_testbestand import schreibe_tabelle
from test_geraete_browser_fixture import HEUTE as SEITEN_HEUTE

from telco_radar.analyze.klick_ablage import lege_ab
from telco_radar.analyze.klick_zusammenfuehrung import zusammenfuehren
from telco_radar.analyze.tco_buendel import aus_rohsaetzen
from telco_radar.analyze.tco_store import TcoDB
from telco_radar.collect.geraete.klickantwort import lies_antwort
from telco_radar.collect.geraete.klickkarte import lade_klickkarte
from telco_radar.collect.geraete.klickliste_kacheln import seiten_aus_kacheln
from telco_radar.collect.geraete.klickrohsatz import ausbeute
from telco_radar.collect.geraete.klicktext import (
    phasen_der_stelle,
    zahlen_ohne_leerraum,
)
from telco_radar.collect.geraete.klicktextleser import musterwert
from telco_radar.collect.geraete.klickziele import TAGESDATEI, lade_ziele
from telco_radar.geraete_config import lade_katalog
from telco_radar.report.html import render_site
from telco_radar.tarif_bezug import Tarifbestand
from telco_radar.tarif_model import Preisphase
from telco_radar.tco_kosten import kosten_ueber

FIX = basis.WURZEL / "tests" / "fixtures" / "geraete"
KARTE = basis.WURZEL / "config" / "klickkarten" / "telekom.yaml"
HEUTE = "2026-11-23"
GERAET = "apple-iphone-18-pro"
SKU = "apple-iphone-18-pro-256gb-ohne-farbe"
YOUNG_L = (Preisphase(1, 24, 29.95), Preisphase(25, None, 49.95))
UEBERSICHT_L = (
    "https://www.telekom.de/shop/geraete/smartphones"
    "?tariffId=MF_17743&tariffCategoryId=page-1679"
)
"""Je Young-Tarif: (tariffId, Name, Preis Monat 1-24, Preis ab Monat 25), 23.11.2026."""
YOUNG = (
    ("MF_17731", "MagentaMobil S Young", 19.95, 29.95),
    ("MF_17737", "MagentaMobil M Young", 24.95, 39.95),
    ("MF_17743", "MagentaMobil L Young", 29.95, 49.95),
    ("MF_17749", "MagentaMobil XL Young", 42.45, 74.95),
)
TEXT_YOUNG = (
    "UNSERE EMPFEHLUNG\n49,95 €\nUnbegrenzt\nMagentaMobil L Young\n29,95 €\n"
    "49,95 € ab dem 25. Monatzzgl. 39,95 € ⌀ pro Karte einmalig\nTarif ändern"
)


def _json(name: str):
    return json.loads((FIX / name).read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def quellen():
    return lade_klickkarte(KARTE).lesequellen


@pytest.fixture(scope="module")
def katalog():
    return lade_katalog(lese_wurzel())


@pytest.fixture(scope="module")
def bestand():
    return Tarifbestand.aus_datei(ZUSTAND / "tarife.jsonl")


def _waehle(tarife: dict, tarif_id: str) -> dict:
    tarife = copy.deepcopy(tarife)
    for tarif in tarife["tariffs"]:
        tarif["isSelected"] = tarif["id"] == tarif_id
    return tarife


def _ohne_aktionspreis(tarif: dict) -> None:
    tarif["totalPrices"] = [
        p for p in tarif["totalPrices"] if p.get("name") != "promotionDiscount"
    ]


def _bilanz(daten, katalog, bestand):
    aus = ausbeute(daten, katalog)
    return aus, aus_rohsaetzen(aus.rohsaetze, bestand, HEUTE)


def _zusammen(daten, katalog, tmp_path):
    """Ablage (``klick_ablegen.py``) und Zusammenführung des Gerätelaufs, wie im
    Betrieb: die Ergebnisdatei liegt in ``data/state/klick``, einen Adaptersatz zu Young
    gibt es nie."""
    ordner = tmp_path / "klick"
    lege_ab([daten], ordner)
    return zusammenfuehren(
        [], ordner, kachel_wurzel(), katalog, HEUTE, lambda sku: (GERAET, 256)
    )


def _buendel(katalog, bestand) -> dict[int, object]:
    daten = _json("telekom_young_ergebnis_20261123_abgeleitet.json")
    bilanz = _bilanz(daten, katalog, bestand)[1]
    return {b.laufzeit_monate: b for b in bilanz.buendel}


@pytest.mark.parametrize("tarif_id, name, erste, folge", YOUNG)
def test_tarifantwort_nennt_je_young_tarif_zwei_phasen(
    quellen, tarif_id, name, erste, folge
):
    tarife = _waehle(_json("telekom_young_tarife_20261123.json"), tarif_id)

    lesung = lies_antwort(tarife, quellen[1], None, {})

    assert lesung.variante["tarif"] == name
    assert lesung.werte.tarifphasen == (
        Preisphase(1, 24, erste),
        Preisphase(25, None, folge),
    )


def test_detailantwort_nennt_dieselben_phasen_wie_die_tarifantwort(quellen):
    details = _json("telekom_young_details_20261123.json")
    tarife = _waehle(_json("telekom_young_tarife_20261123.json"), "MF_17743")

    aus_details = lies_antwort(details, quellen[0], None, {"plan": "RTK-14790-36-1"})
    aus_tarifen = lies_antwort(tarife, quellen[1], None, {})

    assert aus_details.werte.tarifphasen == aus_tarifen.werte.tarifphasen == YOUNG_L


def test_gegenprobe_ohne_aktionspreis_bleibt_nur_der_folgepreis_ab_monat_25(quellen):
    """Fehlt der Preis für Monat 1-24, nennt die Antwort nur „ab Monat 25“: das ist
    keine Phase ab Monat 1, also kein Tarifpreis für das Bündel (nie 49,95 € ab
    Monat 1)."""
    tarife = _waehle(_json("telekom_young_tarife_20261123.json"), "MF_17743")
    gewaehlt = next(t for t in tarife["tariffs"] if t["isSelected"])
    _ohne_aktionspreis(gewaehlt)

    lesung = lies_antwort(tarife, quellen[1], None, {})

    assert lesung.werte.tarifphasen == (Preisphase(25, None, 49.95),)


def test_gegenprobe_standardtarif_bleibt_bei_einer_phase_ohne_ende():
    standard = _json("telekom_tarife_iphone17pro_20261007.json")
    quelle = lade_klickkarte(KARTE).lesequellen[1]

    lesung = lies_antwort(standard, quelle, None, {})

    assert lesung.werte.tarifphasen == (Preisphase(1, None, 49.95),)


def test_text_der_seite_nennt_dieselben_phasen_wie_die_antwort():
    muster = lade_klickkarte(KARTE).textlesung.muster["tarifphasen"]
    treffer = muster.muster.search(zahlen_ohne_leerraum(TEXT_YOUNG))

    assert treffer is not None
    assert musterwert("tarifphasen", treffer[1]) == YOUNG_L


def test_text_ohne_folgepreis_ist_ein_betrag_ab_monat_1_und_kein_bereitstellungspreis():
    """Standardtarif (Kachel „MagentaMobil M / 49,95 € / zzgl. 39,95 €“): eine Phase,
    die Bereitstellung steht nie als Folgephase da."""
    muster = lade_klickkarte(KARTE).textlesung.muster["tarifphasen"]
    html = (basis.WURZEL / "tests/fixtures/gegenprobe/telekom.html").read_text(
        encoding="utf-8"
    )
    text = BeautifulSoup(html, "html.parser").get_text("\n", strip=True)

    treffer = muster.muster.search(zahlen_ohne_leerraum(text))

    assert treffer is not None
    assert musterwert("tarifphasen", treffer[1]) == (Preisphase(1, None, 49.95),)


def test_uebersichtssatz_mit_49_95_euro_widerspricht_der_seite_nie(
    katalog, bestand, tmp_path
):
    """Die Übersicht nennt für Young 49,95 € (Preis ab Monat 25), die Seite 29,95 € in
    Monat 1-24. Als Satz der Übersicht stünden zwei verschiedene Werte auf einem
    Schlüssel (``mehrdeutig``) und beide Bündel fielen weg (Lokallauf 23.11.2026)."""
    daten = _json("telekom_young_ergebnis_20261123_abgeleitet.json")
    (uebersicht,) = daten["uebersichten"]
    assert [s["tarif_monatlich"] for s in uebersicht["saetze"]] == [49.95]

    zusammen = _zusammen(daten, katalog, tmp_path)
    bilanz = zusammen.buendel(bestand, HEUTE, lambda _id: None)

    assert zusammen.bilanz["mehrdeutig"] == []
    assert zusammen.bilanz["dateien"][0]["luecken"] == {
        "kundengruppe_nur_aus_der_seite": 1
    }
    assert sorted(b.laufzeit_monate for b in bilanz.buendel) == [24, 36]
    assert {b.tarif_monatlich for b in bilanz.buendel} == {29.95}


def test_young_kombination_wird_ein_eigenes_buendel_mit_zwei_phasen(katalog, bestand):
    daten = _json("telekom_young_ergebnis_20261123_abgeleitet.json")

    aus, bilanz = _bilanz(daten, katalog, bestand)

    assert dict(aus.luecken) == {"kundengruppe_nur_aus_der_seite": 1}
    assert bilanz.ohne_tarif == 0 and bilanz.ungueltig == 0
    assert {b.laufzeit_monate for b in bilanz.buendel} == {24, 36}
    for b in bilanz.buendel:
        assert (b.tarif_name, b.kundengruppe) == ("MagentaMobil L Young", "young")
        assert b.tarif_id == "telekom:magentamobil-l-young"
        assert b.tarif_id != "telekom:magentamobil-l"
        assert [(p.von_monat, p.bis_monat, p.betrag) for p in b.tarif_phasen] == [
            (1, 24, 29.95),
            (25, None, 49.95),
        ]


def test_bundelschluessel_faellt_nie_mit_dem_tarif_ohne_young_zusammen(
    katalog, bestand
):
    young = _buendel(katalog, bestand)[36]
    standard = dataclasses.replace(
        young, tarif_name="MagentaMobil L", kundengruppe=None
    )

    assert young.id.endswith("--magentamobil-l-young--36m")
    assert standard.id.endswith("--magentamobil-l--36m")
    assert young.id != standard.id
    assert standard.kundengruppe is None


def test_rechnung_24_raten_ist_24_mal_phase_1_plus_raten_anzahlung_anschluss(
    katalog, bestand
):
    b = _buendel(katalog, bestand)[24]

    kosten = kosten_ueber(b)

    erwartet = 24 * 29.95 + 24 * 47.0 + 99.0 + 39.95
    assert (kosten.monate, kosten.luecken) == (24, [])
    assert kosten.gesamt == round(erwartet, 2) == 1985.75


def test_rechnung_36_raten_ist_24_mal_phase_1_plus_12_mal_phase_2_plus_raten(
    katalog, bestand
):
    b = _buendel(katalog, bestand)[36]

    kosten = kosten_ueber(b)

    erwartet = 24 * 29.95 + 12 * 49.95 + 36 * 31.0 + 99.0 + 39.95
    assert (kosten.monate, kosten.luecken) == (36, [])
    assert kosten.gesamt == round(erwartet, 2) == 2573.15


def test_gegenprobe_ohne_folgepreis_ist_die_36er_zahl_eine_luecke(katalog, bestand):
    """Nennt die Quelle nur den Preis für Monat 1-24, ist Monat 25-36 offen: keine
    Zahl, die Lücke „nach Monat 24 nicht belegt“ - nie 29,95 € über 36 Monate."""
    b = _buendel(katalog, bestand)[36]
    nur_erste = dataclasses.replace(b, tarif_phasen=b.tarif_phasen[:1])

    kosten = kosten_ueber(nur_erste)

    assert kosten.gesamt is None and kosten.folgepreis_ab == 25


def test_gegenprobe_tarif_ohne_young_im_namen_bleibt_ohne_tarifblatt_verworfen(
    katalog, bestand
):
    daten = _json("telekom_young_ergebnis_20261123_abgeleitet.json")
    for kombi in daten["seiten"][0]["kombinationen"]:
        kombi["variante"]["tarif"] = kombi["auswahl"]["tarif"] = "MagentaMobil Neu"

    bilanz = _bilanz(daten, katalog, bestand)[1]

    assert bilanz.buendel == [] and bilanz.ohne_tarif == 2


def test_kachel_einer_young_uebersicht_ist_eine_eigene_seite_neben_dem_standardtarif(
    katalog,
):
    """Dieselbe Produktseite mit anderer ``tariffId`` ist eine weitere Seite: die Young-
    Adresse bleibt wörtlich die der Kachel (mit ``tariffCategoryId``), nie
    zusammengesetzt."""
    roh = json.loads(KACHELN.read_text(encoding="utf-8"))
    standard = next(
        s
        for u in roh["uebersichten"]
        for s in u["saetze"]
        if "/apple-iphone-18-pro/" in s["url"] and "tariffId=MF_17797" in s["url"]
    )
    young_url = (
        "https://www.telekom.de/shop/geraet/apple/apple-iphone-18-pro/polar-256-gb"
        "?tariffId=MF_17743&tariffCategoryId=page-1679"
    )
    vorher = seiten_aus_kacheln(roh, katalog).seiten
    roh["uebersichten"].append(
        {
            "adresse": UEBERSICHT_L,
            "status": "gelesen",
            "grund": None,
            "saetze": [
                {**standard, "tarif_name": "MagentaMobil L Young", "url": young_url}
            ],
        }
    )

    nachher = seiten_aus_kacheln(roh, katalog).seiten

    assert len(nachher) == len(vorher) + 1
    neu = [s for s in nachher if s["url"] == young_url]
    assert [(s["geraet"], s["speicher_gb"]) for s in neu] == [
        ("apple-iphone-18-pro", 256)
    ]
    assert sum("/apple-iphone-18-pro/" in s["url"] for s in nachher) == 6


def test_klickliste_liest_die_vier_young_uebersichten_und_hat_genug_plaetze():
    alle = lade_ziele(kachel_wurzel(), TAGESDATEI, hoechste=None)
    ziele = {z.schluessel: z for z in alle}

    uebersichten = ziele["telekom"].uebersichten
    for tarif_id, _name, _a, _b in YOUNG:
        adresse = f"tariffId={tarif_id}&tariffCategoryId=page-1679"
        assert any(u.endswith(adresse) for u in uebersichten), tarif_id
    assert len(uebersichten) == 9
    telekom = [z for z in ziele.values() if z.name == "Telekom"]
    assert [z.schluessel for z in telekom] == ["telekom"] + [
        f"telekom-{n}" for n in range(2, 15)
    ]
    assert {z.kartenschluessel for z in telekom} == {"telekom"}


def _baue_seite(tmp_path, katalog, bestand, billig: bool | None, quarantaene=False):
    """Die synthetische Geräteseite (``test_geraete_buendel_kopf_zeitraum``) mit den
    Young-Bündeln der echten Kette; ``billig`` setzt Anzahlung und Rate auf 1 €, damit
    die Young-Zeile unter jeder anderen liegt, ``None`` lässt sie weg."""
    site = basis._baue(tmp_path)
    wurzel = site.parent
    db = TcoDB(wurzel / "data" / "state" / "geraete_tco.json")
    kosten = {} if not billig else {"geraet_monatsrate": 1.0, "geraet_zuzahlung": 1.0}
    db.upsert_buendel(
        [
            dataclasses.replace(
                b,
                sku_id=f"{basis.DEVICE}-256gb-schwarz",
                abgerufen_am=SEITEN_HEUTE,
                **kosten,
            )
            for b in (_buendel(katalog, bestand).values() if billig is not None else [])
        ],
        SEITEN_HEUTE,
    )
    db.save(SEITEN_HEUTE)
    if quarantaene:
        pfad = wurzel / "data" / "state" / "geraete_tco.json"
        daten = json.loads(pfad.read_text(encoding="utf-8"))
        for satz in daten["buendel"]:
            if satz["anbieter"] == "Telekom" and "Young" not in satz["tarif_name"]:
                satz["pruefung"] = "quarantaene 11"
        pfad.write_text(json.dumps(daten, ensure_ascii=False), encoding="utf-8")
    # Die Hauptansicht liest die Preis-Tabelle, die basis._baue schon ohne
    # die Young-Buendel geschrieben hat; sie hier aus dem Bestand neu
    # schreiben, sonst fehlen die Young-Zeilen (kundengruppe steht an der
    # Tabellenzeile, wie im Tageslauf).
    state = wurzel / "data" / "state"
    buendel = json.loads((state / "geraete_tco.json").read_text(encoding="utf-8"))[
        "buendel"
    ]
    tarife = [
        json.loads(z)
        for z in (state / "tarife.jsonl").read_text(encoding="utf-8").splitlines()
        if z.strip()
    ]
    schreibe_tabelle(
        wurzel,
        buendel,
        {f"{basis.DEVICE}-256gb-schwarz": ("Apple iPhone 17 Pro", 256, "schwarz")},
        tarife,
    )
    shutil.rmtree(site)
    render_site(site, wurzel / "data" / "reports")
    return site


@pytest.fixture(scope="module")
def seite(tmp_path_factory, katalog, bestand):
    return _baue_seite(tmp_path_factory.mktemp("young"), katalog, bestand, False)


@pytest.fixture(scope="module")
def seite_billig(tmp_path_factory, katalog, bestand):
    return _baue_seite(tmp_path_factory.mktemp("young_billig"), katalog, bestand, True)


@pytest.fixture(scope="module")
def seite_ohne(tmp_path_factory, katalog, bestand):
    return _baue_seite(tmp_path_factory.mktemp("ohne_young"), katalog, bestand, None)


def _zeilen(seite):
    html = (seite / "data" / "bnd" / f"{basis.MODELL}.html").read_text(encoding="utf-8")
    return BeautifulSoup(html, "html.parser").select(".gr-bnd")


def _young(zeilen):
    return [z for z in zeilen if "Young" in z.get_text(" ", strip=True)]


def _fuer_alle(zeilen):
    """Je Zeile ohne Young Anbieter, Laufzeit, Leitzahl, Band und Δ, wie die Seite sie
    für den Vergleich nennt."""
    felder = ("data-anbieter", "data-lz", "data-gesamt", "data-band", "data-delta")
    return sorted(
        tuple(z.get(f) for f in felder)
        for z in zeilen
        if "Young" not in z.get_text(" ", strip=True)
    )


def test_young_zeilen_stehen_im_fragment_mit_leitzahl_rechenweg_und_ohne_tarifband(
    seite,
):
    zeilen = _young(_zeilen(seite))

    assert sorted(float(z["data-gesamt"]) for z in zeilen) == [1985.75, 2573.15]
    assert {z["data-anbieter"] for z in zeilen} == {"Telekom"}
    assert all(z.get("data-band") is None for z in zeilen)
    assert all("nur unter 28" in z.get_text(" ", strip=True) for z in zeilen)
    zeile_36 = next(z for z in zeilen if z["data-lz"] == "36")
    weg = " ".join(zeile_36.get_text(" ", strip=True).split())
    assert "24 × 29,95 € Tarif" in weg and "12 × 49,95 € Tarif" in weg


def test_billigste_young_zeile_aendert_keine_zeile_fuer_alle(seite_billig, seite_ohne):
    """Die Young-Zeile (783,75 €) liegt unter jeder anderen (ab 845,75 €). Ohne die
    Gegenprobe ``vergleichbar`` würde sie Sieger, Δ und Band der übrigen verschieben:
    Zeilen für alle, Radar und Modellzeile bleiben, wie ohne Young."""
    billig = _zeilen(seite_billig)
    assert [
        float(z["data-gesamt"]) for z in _young(billig) if z["data-lz"] == "24"
    ] == [783.75]
    assert min(float(z["data-gesamt"]) for z in billig) == 783.75

    assert _fuer_alle(billig) == _fuer_alle(_zeilen(seite_ohne))
    radar = "data/geraete-radar.html"
    assert (seite_billig / radar).read_text(encoding="utf-8") == (
        seite_ohne / radar
    ).read_text(encoding="utf-8")


def _telekom_zeilen_im_radar(site):
    html = (site / "data/geraete-radar.html").read_text(encoding="utf-8")
    zeilen = (
        tr.get_text(" ", strip=True)
        for tr in BeautifulSoup(html, "html.parser").select("tr")
    )
    return [" ".join(z.split()) for z in zeilen if "Telekom" in z]


@pytest.mark.xfail(
    strict=True,
    reason=(
        "Entscheidung offen: Die Quarantaene (pruefung='quarantaene 11') "
        "stand am Buendel im alten geraete_tco.json; die Preis-Tabelle "
        "traegt keine Pruef-/Quarantaene-Kennzeichnung je Zeile - das Tor "
        "des Tageslaufs stoppt die Veroeffentlichung, statt eine Zeile zu "
        "quarantaenisieren. Ob die Young-Rueckfall-Regel ohne Quarantaene "
        "noch einen Fall braucht (und welchen), ist nicht entschieden. "
        "Die Young-Zeilen selbst pruefen die Tests oben."
    ),
)
def test_young_karte_ersetzt_den_grund_des_standardpreises_im_radar_nicht(
    tmp_path_factory, katalog, bestand
):
    """Der Telekom-Standardpreis ist in Quarantäne (Prüfregel 11); das Radar sagt es.
    Eine billigere Young-Karte tritt nicht als Rückfall an ihre Stelle."""
    ohne = _baue_seite(tmp_path_factory.mktemp("q_ohne"), katalog, bestand, None, True)
    mit = _baue_seite(tmp_path_factory.mktemp("q_mit"), katalog, bestand, True, True)

    vorher = _telekom_zeilen_im_radar(ohne)

    assert any("Prüfregel" in z for z in vorher), vorher
    assert _telekom_zeilen_im_radar(mit) == vorher


def test_danach_mit_monat_gibt_keine_doppelte_folgephase():
    """„Betrag ab dem N. Monat“ liest einen Betrag nicht noch einmal, den „danach“
    schon als Folgephase hat."""
    zwei = (Preisphase(1, 6, 9.99), Preisphase(7, None, 29.99))

    assert phasen_der_stelle("9,99 € in den ersten 6 Monaten, danach 29,99 €") == zwei
    text = "9,99 € in den ersten 6 Monaten, danach 29,99 € ab dem 7. Monat"
    assert phasen_der_stelle(text) == zwei
