"""Bedingte Vorteile: nie im Gesamtpreis, immer daneben (Auftrag 23.11.2026).

Telekom Black Days („240 € Cashback“, je Kachel der Lauf-Quelle) und
Vodafone („240 € Tauschbonus + 160 € Zusatzbonus“ bis 30.11.) hängen an einer
Voraussetzung. Sie stehen wie der congstar-Trade-in als „nicht eingerechnet ·
Voraussetzung: …“ neben der Leitzahl; die Leitzahl ändert sich nicht. Jede Aussage
steht wörtlich im gelesenen Seitentext; ohne Beleg erscheint nichts.

Die Telekom-Daten sind gespeicherte DOMs der Lauf-Quelle /shop/tarife/handyvertrag;
das Aktionsvolumen („90 GB statt 30 GB“) steht nur auf /shop/tarife/smartphone-tarife,
das der Lauf nicht liest, und fehlt darum. Vodafone: Text der Aktionskarte der
Produktseite Galaxy S26 vom 23.11.2026.
Kein Test hängt vom heutigen Datum ab.
"""

from __future__ import annotations

import gzip
import json
from pathlib import Path

import pytest
import yaml
from bs4 import BeautifulSoup, NavigableString
from tarifleiter_testbestand import mit_leiter

from telco_radar import tco_kosten
from telco_radar.collect import tarif_telekom_kacheln
from telco_radar.collect.geraete import klickaktion
from telco_radar.collect.geraete.klickkarte import lade_klickkarte
from telco_radar.collect.geraete.klickrohsatz_teile import aktionen_felder
from telco_radar.collect.geraete.vodafone_aktion import ist_bedingt
from telco_radar.report import geraete_tco_karten as karten
from telco_radar.report.html import render_site
from telco_radar.tco_model import (
    AKTION_CASHBACK,
    AKTION_TAUSCHBONUS,
    AKTION_ZUSATZBONUS,
    Aktion,
    Buendel,
    aktionen_aus_tarif,
)

HEUTE = "2026-09-11"
GERAET = "apple-iphone-17-pro"
KATALOG = {
    "geraete": [
        {
            "hersteller": "Apple",
            "modell": "iPhone 17 Pro",
            "generation": 17,
            "marktstart": "2025-09-19",
            "speicher": [256],
            "segment": "premium",
        }
    ]
}
FARBEN = {"farben": {"schwarz": ["Schwarz"]}}
ANBIETER = [
    {
        "name": name,
        "typ": "netzbetreiber",
        "rang": rang,
        "methode": "ldjson",
        "basis_url": f"https://www.{name.lower()}.de",
        "einstiege": [{"url": f"https://www.{name.lower()}.de/handys"}],
        **({"eigen": True} if name == "Vodafone" else {}),
    }
    for rang, name in enumerate(("Vodafone", "Telekom"), start=1)
]


def _sku(device_id, speicher):
    return f"{device_id}-{speicher}gb-schwarz"


def _listung(anbieter, device_id, speicher, preis):
    return {
        "id": f"{anbieter.lower()}--{_sku(device_id, speicher)}",
        "sku_id": _sku(device_id, speicher),
        "device_id": device_id,
        "anbieter": anbieter,
        "anbieter_typ": "netzbetreiber",
        "netz": anbieter,
        "speicher_gb": speicher,
        "farbe_roh": "Schwarz",
        "farbe_normalisiert": "schwarz",
        "zustand": "neu",
        "first_seen": "2026-08-20",
        "last_verified": HEUTE,
        "status": "aktiv",
        "missed_checks": 0,
        "preis_ohne_vertrag": preis,
        "erstpreis": preis,
        "erstpreis_art": "ohne_vertrag",
        "erstpreis_am": "2026-08-20",
        "quelle_url": f"https://example.de/{anbieter.lower()}/{device_id}",
        "abgerufen_am": HEUTE,
        "verfuegbarkeit": "lieferbar",
        "confidence": "hoch",
        "einstiege": ["https://example.de/liste"],
    }


WURZEL = Path(__file__).resolve().parents[1]
TELEKOM_PAGE = "https://www.telekom.de/shop/tarife/smartphone-tarife"
KURZ = "Neuvertrag · MeinMagenta App · erste Rechnung"
VODAFONE_KARTE = (
    "Nur bis 30. November Mindestens 400 € für Dein altes Handy Verkauf Dein "
    "Smartphone. Und sicher Dir 240 € Tauschbonus + 160 € Zusatzbonus – "
    "zusätzlich zum Restwert. Das gilt nicht für Tarife mit Selbständigen-Vorteil. "
    "4 Mehr Infos zur Aktion"
)
VODAFONE_URL = "https://www.vodafone.de/privat/handys/samsung-galaxy-s26.html"


FIXTURES = WURZEL / "tests" / "fixtures" / "tarife"
HANDYVERTRAG = "https://www.telekom.de/shop/tarife/handyvertrag"


def _tarife(html):
    return {
        t.name: t
        for t, _ in tarif_telekom_kacheln.tarife_aus_html(
            html, anbieter="Telekom", seiten_url=HANDYVERTRAG, abgerufen_am=HEUTE
        )
    }


def _dom_kacheln():
    """Die Kacheln der Lauf-Quelle /shop/tarife/handyvertrag, gespeichertes DOM vom
    26.10.2026: „inkl. 240 € Cashback“ am Ø-Preis (S und XS 120 €)."""
    return _tarife((FIXTURES / "telekom_kacheln_2026-10-26.html").read_text("utf-8"))


def test_die_echte_kachel_nennt_den_cashback_je_tarif_mit_betrag():
    soll = {
        "MagentaMobil XL": 240.0,
        "MagentaMobil L": 240.0,
        "MagentaMobil M": 240.0,
        "MagentaMobil S": 120.0,
        "MagentaMobil XS": 120.0,
    }
    kacheln = _dom_kacheln()
    assert {n: t.cashback_eur for n, t in kacheln.items()} == soll
    for t in kacheln.values():
        t.pruefe_belege()


def test_die_lauf_quelle_nennt_kein_aktionsvolumen_und_keine_voraussetzung():
    """Das DOM der Lauf-Quelle hat kein Etikett „statt 30 GB“ (das steht nur auf
    /shop/tarife/smartphone-tarife, das der Lauf nicht liest) und keinen Satz zur
    Voraussetzung: beides bleibt leer, nichts wird geraten."""
    s = _dom_kacheln()["MagentaMobil S"]
    assert not hasattr(s, "volumen_regulaer_gb")
    assert s.cashback_bedingung == ""
    [a] = aktionen_aus_tarif({**s.als_dict(), "dokument_url": HANDYVERTRAG})
    assert a.betrag == 120.0 and "nicht gelesen" in a.bedingung


def test_der_satz_der_seite_gibt_die_kurze_voraussetzung_und_bleibt_fundstelle():
    """Gespeicherte echte Seite vom 05.09.2026 (FAQ der Übersicht): „Neukunden
    erhalten … Cashback in Höhe von bis zu 240 €! Registrieren Sie sich dafür einfach
    in Ihrer MeinMagenta App unter Angabe Ihrer Daten und der ersten Mobilfunk-
    Rechnung.“ Kurz in der Aktion, voller Wortlaut als Fundstelle des Tarifs."""
    with gzip.open(FIXTURES / "telekom_shop_tarife_handyvertrag.html.gz", "rt") as f:
        seite = f.read()
    assert "Neukunden erhalten" in seite
    suppe = BeautifulSoup(seite, "html.parser")
    satz = tarif_telekom_kacheln._hinweis(suppe)
    assert satz.startswith("Neukunden erhalten") and satz.endswith("Rechnung.")
    assert "{ln:" not in satz
    kurz = tarif_telekom_kacheln.kurze_voraussetzung(satz)
    assert kurz == "Neuvertrag · MeinMagenta App · erste Rechnung"
    assert len(kurz) < 60


def test_die_fundstelle_der_voraussetzung_steht_im_rohtext_der_kachel():
    html = (FIXTURES / "telekom_kacheln_2026-10-26.html").read_text("utf-8")
    satz = (
        "Neukunden erhalten darüber hinaus bei Abschluss eines regulären MagentaMobil "
        "XS-XL Handyvertrags mit oder ohne Endgerät Cashback in Höhe von bis zu 240 €! "
        "Registrieren Sie sich dafür einfach in Ihrer MeinMagenta App unter Angabe "
        "Ihrer Daten und der ersten Mobilfunk-Rechnung."
    )
    s = _tarife(html.replace("</body>", f"<p>{satz}</p></body>"))["MagentaMobil S"]
    assert s.cashback_bedingung == "Neuvertrag · MeinMagenta App · erste Rechnung"
    assert s.fundstellen["cashback_bedingung"].startswith("Neukunden erhalten")
    s.pruefe_belege()


def _satz(**kw):
    satz = {
        "dokument_url": TELEKOM_PAGE + "?tariffId=MF_17785",
        "cashback_eur": 240.0,
        "cashback_bedingung": KURZ,
    }
    satz.update(kw)
    return satz


def test_der_tarifsatz_wird_eine_nicht_eingerechnete_aktion():
    [a] = aktionen_aus_tarif(_satz())
    assert (a.art, a.betrag, a.eingerechnet) == (AKTION_CASHBACK, 240.0, False)
    assert a.quelle_url.startswith(TELEKOM_PAGE)
    assert a.bedingung == KURZ and len(a.bedingung) < 60


@pytest.mark.parametrize(
    "satz", [None, {}, _satz(cashback_eur=None), _satz(cashback_eur=0)]
)
def test_ohne_beleg_keine_aktion(satz):
    assert aktionen_aus_tarif(satz) == []


def _buendel(**kw):
    werte = dict(
        sku_id=_sku("apple-iphone-17-pro", 256),
        anbieter="Telekom",
        tarif_name="MagentaMobil S",
        tarif_id="telekom:magentamobil-s",
        tarif_monatlich=39.95,
        geraet_zuzahlung=1.0,
        geraet_monatsrate=30.0,
        laufzeit_monate=24,
        anschlusspreis=39.95,
        quelle_url="https://www.telekom.de/shop/x",
        abgerufen_am=HEUTE,
        zustand="neu",
    )
    werte.update(kw)
    return Buendel(**werte)


def test_der_gesamtpreis_aendert_sich_durch_bedingte_vorteile_nicht():
    ohne = _buendel()
    mit = _buendel()
    karten.tarif_anreichern(mit, _satz())
    assert [a.art for a in mit.aktionen] == [AKTION_CASHBACK]
    assert tco_kosten.kosten_ueber(mit).gesamt == tco_kosten.kosten_ueber(ohne).gesamt


def test_die_aktion_kommt_nur_einmal_auch_bei_wiederholter_anreicherung():
    b = _buendel()
    karten.tarif_anreichern(b, _satz())
    karten.tarif_anreichern(b, _satz())
    assert len(b.aktionen) == 1


def test_ein_bundle_ohne_cashback_im_tarifsatz_bekommt_keine_aktion():
    b = _buendel()
    karten.tarif_anreichern(b, _satz(cashback_eur=None))
    assert b.aktionen == []


def test_garantierte_rabatte_zaehlen_genau_einmal():
    """Telekom „Geräte-Rabatt im Ratenkauf“ steckt schon in der gemessenen Rate:
    eine eingerechnete Aktion zieht nichts ein zweites Mal ab, der Cashback nichts."""
    rabatt = Aktion(
        art="geraeterabatt",
        bedingung="Geräte-Rabatt im Ratenkauf −200 € angewendet",
        quelle_url="https://www.telekom.de/shop/x",
        betrag=200.0,
        eingerechnet=True,
    )
    ohne = tco_kosten.kosten_ueber(_buendel()).gesamt
    b = _buendel(aktionen=[rabatt])
    karten.tarif_anreichern(b, _satz())
    assert tco_kosten.kosten_ueber(b).gesamt == ohne


def test_vodafone_karte_gibt_tauschbonus_und_zusatzbonus_getrennt():
    liste = klickaktion.aktionen_aus_text(VODAFONE_KARTE, VODAFONE_URL, "2026-11-23")
    assert [(a["art"], a["betrag"], a["eingerechnet"]) for a in liste] == [
        (AKTION_TAUSCHBONUS, 240.0, False),
        (AKTION_ZUSATZBONUS, 160.0, False),
    ]
    assert {a["gueltig_bis"] for a in liste} == {"2026-11-30"}
    for a in liste:
        assert a["quelle_url"] == VODAFONE_URL
        assert "Altgerät verkaufen" in a["bedingung"]
        assert "Selbständigen-Vorteil" in a["bedingung"]
        Aktion(**a)
    assert "zusätzlich zum Restwert" in liste[1]["bedingung"]


def test_vodafone_text_ohne_bonus_gibt_nichts():
    assert (
        klickaktion.aktionen_aus_text(
            "Alles zur Inzahlungnahme", VODAFONE_URL, "2026-11-23"
        )
        == []
    )
    assert klickaktion.aktionen_aus_text("", VODAFONE_URL, "2026-11-23") == []


def test_vodafone_nur_tauschbonus_gibt_nur_eine_aktion():
    text = "Nur bis 14. Oktober 60 € Tauschbonus beim Ankauf Deines alten Handys."
    [a] = klickaktion.aktionen_aus_text(text, VODAFONE_URL, "2026-10-09")
    assert (a["art"], a["betrag"], a["gueltig_bis"]) == (
        AKTION_TAUSCHBONUS,
        60.0,
        "2026-10-14",
    )


def test_der_nachweis_der_kombination_wird_zur_aktion_im_rohsatz():
    kombination = {"nachweise": {"aktionstext": VODAFONE_KARTE}}
    liste = aktionen_felder(kombination, VODAFONE_URL, "2026-11-23")
    assert [a["art"] for a in liste["aktionen"]] == [
        AKTION_TAUSCHBONUS,
        AKTION_ZUSATZBONUS,
    ]
    assert aktionen_felder({"nachweise": {}}, VODAFONE_URL, "2026-11-23") == {}
    assert aktionen_felder({}, VODAFONE_URL, "2026-11-23") == {}


def test_die_vodafone_karte_liest_die_aktionskarte_der_produktseite():
    karte = lade_klickkarte(WURZEL / "config" / "klickkarten" / "vodafone.yaml")
    wert = karte.seite["aktionstext"]
    assert "tradein" in wert.selektor and "promotional-card" in wert.selektor
    quellen = [q for q in karte.lesequellen if q.seitenwerte]
    assert quellen and "aktionstext" in quellen[0].pfade


def test_die_karte_nennt_jede_offene_aktion_mit_voraussetzung():
    b = _buendel(
        anbieter="Vodafone",
        aktionen=[
            Aktion(**a)
            for a in klickaktion.aktionen_aus_text(
                VODAFONE_KARTE, VODAFONE_URL, "2026-11-23"
            )
        ],
    )
    liste, ueberhang = karten.aktionen_der_karte(b, "2026-11-23")
    assert [a["name"] for a in liste] == ["Tauschbonus", "Zusatzbonus"]
    assert ueberhang == {"betrag": 400.0, "kurz": "mit Altgerät"}, (
        "Summe aus einer Stelle"
    )
    liste, ueberhang = karten.aktionen_der_karte(b, "2026-12-01")
    assert liste == [] and ueberhang is None, "nach dem 30.11. nichts mehr"


def _text(knoten):
    teile = (s for s in knoten.descendants if isinstance(s, NavigableString))
    return " ".join(" ".join(teile).split())


def _baue(tmp_path, cashback=True):
    root = tmp_path / "baum"
    (root / "config").mkdir(parents=True)
    quellen = {"anbieter": ANBIETER}
    for name, daten in (
        ("geraete_katalog.yaml", KATALOG),
        ("farben.yaml", FARBEN),
        ("geraete_quellen.yaml", quellen),
    ):
        (root / "config" / name).write_text(
            yaml.safe_dump(daten, allow_unicode=True, sort_keys=False), encoding="utf-8"
        )
    state = root / "data" / "state"
    state.mkdir(parents=True)
    geraet = GERAET
    (state / "geraete_db.json").write_text(
        json.dumps(
            {
                "updated": HEUTE,
                "anbieter": {
                    n: {"laeufe": 4, "funde_gesamt": 1} for n in ("Vodafone", "Telekom")
                },
                "listungen": [
                    _listung("Vodafone", geraet, 256, 1199.90),
                    _listung("Telekom", geraet, 256, 1199.90),
                ],
            }
        ),
        encoding="utf-8",
    )
    (state / "geraete_preise.jsonl").write_text("", encoding="utf-8")
    vf_aktionen = klickaktion.aktionen_aus_text(
        VODAFONE_KARTE, VODAFONE_URL, "2026-09-01"
    )
    for a in vf_aktionen:
        a["gueltig_bis"] = "2099-11-30"
    saetze = [
        ("Vodafone", "vf:s", "Mobil S", 33.0, vf_aktionen),
        ("Telekom", "telekom:magentamobil-s", "MagentaMobil S", 30.0, []),
    ]
    buendel = [
        {
            "id": f"buendel--{a.lower()}--{_sku(geraet, 256)}--{tid}--24m",
            "sku_id": _sku(geraet, 256),
            "anbieter": a,
            "tarif_name": tarif,
            "tarif_id": tid,
            "tarif_id_guete": "hoch",
            "tarif_monatlich": 24.0,
            "geraet_zuzahlung": 1.0,
            "geraet_monatsrate": rate,
            "laufzeit_monate": 24,
            "anschlusspreis": 0.0,
            "zustand": "neu",
            "rabatte": [],
            "aktionen": aktionen,
            "quelle_url": f"https://example.de/{a.lower()}/{tid}",
            "abgerufen_am": HEUTE,
            "first_seen": HEUTE,
            "last_verified": HEUTE,
        }
        for a, tid, tarif, rate, aktionen in saetze
    ]
    (state / "geraete_tco.json").write_text(
        json.dumps({"updated": HEUTE, "buendel": buendel, "sim_only": []}),
        encoding="utf-8",
    )
    tarife = [
        {
            "anbieter": a,
            "name": tarif,
            "tarif_id": tid,
            "art": "mobilfunk",
            "grundgebuehr": 24.0,
            "laufzeit_monate": 24,
            "datenvolumen_gb": 90 if a == "Telekom" else 15,
            "preisphasen": [{"von_monat": 1, "bis_monat": None, "betrag": 24.0}],
            "dokument_url": TELEKOM_PAGE if a == "Telekom" else "https://example.de/p",
            "abgerufen_am": HEUTE,
            "confidence": {},
            "fundstellen": {},
            **(
                {"cashback_eur": 240.0, "cashback_bedingung": KURZ}
                if a == "Telekom" and cashback
                else {}
            ),
        }
        for a, tid, tarif, _r, _a in saetze
    ]
    (state / "tarife.jsonl").write_text(
        "\n".join(json.dumps(t) for t in mit_leiter(tarife, HEUTE)) + "\n",
        encoding="utf-8",
    )
    reports = root / "data" / "reports"
    reports.mkdir(parents=True)
    (reports / f"{HEUTE}.json").write_text(
        json.dumps(
            {
                "date": HEUTE,
                "language": "de",
                "briefing_md": "## Auf einen Blick\n\n- Nichts.\n",
                "stats": {},
                "regions": [],
            }
        ),
        encoding="utf-8",
    )
    (reports / f"{HEUTE}.md").write_text("# Bericht\n", encoding="utf-8")
    site = root / "site"
    render_site(site, reports)
    return site


@pytest.fixture(scope="module")
def fragment(tmp_path_factory):
    site = _baue(tmp_path_factory.mktemp("bedingte_vorteile"))
    html = (site / "data" / "geraete-buendel.html").read_text(encoding="utf-8")
    return BeautifulSoup(html, "html.parser")


def _zeile(fragment, anbieter):
    zeilen = [
        z
        for z in fragment.select("details.gr-bnd")
        if z.get("data-anbieter") == anbieter
    ]
    assert len(zeilen) == 1, (anbieter, len(zeilen))
    return zeilen[0]


def test_telekom_zeile_zeigt_cashback_nicht_eingerechnet_mit_voraussetzung(fragment):
    z = _zeile(fragment, "Telekom")
    assert _text(z.select_one(".gr-bnd-aktion")) == "bis −240,00 € als Cashback"
    detail = _text(z.select_one("template.gr-bnd-rw-vorlage .gr-kk-aktion"))
    assert "Cashback −240,00 €" in detail
    assert f"nicht eingerechnet · Voraussetzung: {KURZ}" in detail


def test_vodafone_zeile_zeigt_beide_boni_getrennt_mit_voraussetzung(fragment):
    z = _zeile(fragment, "Vodafone")
    detail = [_text(p) for p in z.select("template.gr-bnd-rw-vorlage .gr-kk-aktion")]
    assert len(detail) == 2, detail
    assert "Tauschbonus −240,00 €" in detail[0]
    assert "Zusatzbonus −160,00 €" in detail[1]
    assert all(
        "nicht eingerechnet · Voraussetzung: Altgerät verkaufen" in d for d in detail
    )


def test_die_leitzahl_ist_mit_und_ohne_bedingte_vorteile_gleich(fragment):
    """Telekom: 1 + 24 × 30 + 24 × 24 = 1.297 € (Anschluss 0 €); der Cashback
    steht daneben, nicht darin."""
    z = _zeile(fragment, "Telekom")
    assert "1.297,00 €" in _text(z.select_one(".gr-bnd-tco"))
    assert "1.057,00 €" not in _text(z.select_one(".gr-bnd-tco")), (
        "240 € Cashback abgezogen"
    )


def _beleg_zeile(fragment, anbieter):
    zeilen = [z for z in fragment.select("div.gr-pb") if z["data-anbieter"] == anbieter]
    assert len(zeilen) == 1, (anbieter, len(zeilen))
    return zeilen[0]


def test_sichtbare_telekom_belegzeile_nennt_cashback_und_voraussetzung(fragment):
    z = _beleg_zeile(fragment, "Telekom")
    assert _text(z.select_one(".gr-pb-tarif .gr-ang-aktion")) == (
        "nicht eingerechnet: Cashback 240,00 €"
    )
    assert _text(z.select_one(".gr-pb-summe")) == "1.297,00 €"
    inhalt = _text(z.select_one(".gr-pb-inhalt"))
    assert f"Nicht eingerechnet Cashback 240,00 € · Voraussetzung: {KURZ}" in inhalt
    assert z.select_one(".gr-ang-voraus a")["href"].startswith(TELEKOM_PAGE)


def test_sichtbare_vodafone_belegzeile_nennt_beide_boni_getrennt(fragment):
    z = _beleg_zeile(fragment, "Vodafone")
    assert _text(z.select_one(".gr-pb-tarif .gr-ang-aktion")) == (
        "nicht eingerechnet: bis 400,00 € (Tauschbonus 240,00 € + Zusatzbonus 160,00 €)"
    )
    zeilen = [_text(s) for s in z.select(".gr-ang-voraus")]
    assert len(zeilen) == 2, zeilen
    assert zeilen[0].startswith(
        "Tauschbonus 240,00 € · Voraussetzung: Altgerät verkaufen"
    )
    assert zeilen[1].startswith(
        "Zusatzbonus 160,00 € · Voraussetzung: Altgerät verkaufen"
    )
    assert "zusätzlich zum Restwert" in zeilen[1]
    assert "Selbständigen-Vorteil" in zeilen[0]
    assert "bis 30. November 2099" in zeilen[0]
    assert _text(z.select_one(".gr-pb-summe")) == "1.369,00 €"


def test_gleiche_summe_mit_und_ohne_cashback_im_tarifsatz(tmp_path_factory):
    """Gegenprobe: ohne Cashback im Tarifsatz fehlt die Zeile „nicht eingerechnet“,
    die Summe der Telekom-Zeile bleibt dieselbe."""
    site = _baue(tmp_path_factory.mktemp("ohne_cashback"), cashback=False)
    html = (site / "data" / "geraete-buendel.html").read_text(encoding="utf-8")
    z = _beleg_zeile(BeautifulSoup(html, "html.parser"), "Telekom")
    assert z.select_one(".gr-ang-aktion") is None
    assert z.select_one(".gr-ang-voraus") is None
    assert _text(z.select_one(".gr-pb-summe")) == "1.297,00 €"


@pytest.mark.parametrize("label", ["240 € Tauschbonus", "160 € Zusatzbonus"])
def test_ein_tausch_oder_zusatzbonus_der_tarifantwort_zaehlt_nie_als_preis(label):
    assert ist_bedingt({"displayLabel": label})
    assert not ist_bedingt({"displayLabel": "24 Monate: 25 % Vorteil auf Tarifpreis"})


def test_zahl_neben_der_leitzahl_und_in_der_karte_ist_dieselbe_summe(fragment):
    """Vodafone: Zeile und Beleg nennen 400 € (240 + 160), nicht 240 €."""
    z = _zeile(fragment, "Vodafone")
    assert _text(z.select_one(".gr-bnd-aktion")) == "bis −400,00 € mit Altgerät"
    beleg = _beleg_zeile(fragment, "Vodafone")
    assert "bis 400,00 €" in _text(beleg.select_one(".gr-ang-aktion"))
