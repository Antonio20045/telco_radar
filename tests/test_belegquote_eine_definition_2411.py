"""Quote und Zeilenhinweis lesen EINE Definition des Belegs (Live-Abnahme 24.11.2026).

Befund: die Seite meldete „vollständiger Screenshot: 1&1 0 von 1.960“, und zugleich
trugen 840 1&1-Zeilen im Beleg den Hinweis „Gegenprobe vom 22.11.2026 · zeigt Gerät,
Speicher, Tarif, Raten, Preis“ ohne den Satz „kein Beleg dieser Zeile“. Die Quote
(``Gegenbelege.urteil``) verlangt das Bild vom Messtag der Zeile mit bestätigtem Preis,
der Zeilenhinweis (``geraete_belegbild.konfig``) fragte nur, was das Bild zeigt. Jetzt
entscheidet ``urteil`` für beide (``Gegenbelege.zeilenbild``).

Die Daten unter ``fixtures/belegquote_2411`` sind echt, Stand 24.11.2026 (Hermetik:
Tests lesen nie ``data/``). ``karten.json`` hat die Preiszeilen der Seite, je Anbieter
und Fall eine: ``zaehlt`` (die Quote zählt sie), ``anderer_tag`` (ein Bild der
Gegenprobe zeigt alles, ist aber von einem anderen Tag), ``ohne`` (kein ganzes Bild).
``gegenproben.jsonl`` sind die Gegenproben ihrer Angebote, unverändert. Feste Daten,
nie das heutige Datum.
"""

from __future__ import annotations

import collections
import dataclasses
import json
import re
from pathlib import Path

import pytest
from jinja2 import Environment, FileSystemLoader

from telco_radar import gegenprobe as gp
from telco_radar.gegenprobe_belege import bild_ganz, zeigt_die_zeile
from telco_radar.gegenprobe_fenster import Gegenproben
from telco_radar.report import geraete_belegbild as bb
from telco_radar.report import geraete_preisbeleg
from telco_radar.report import geraete_zeilengegenprobe as gz
from telco_radar.report import geraete_zeilenquote as quote_modul
from telco_radar.report.geraete_zeilenbelege import SCHRITT_ZEIGT, klick_zeigt

DATEN = Path(__file__).parent / "fixtures" / "belegquote_2411"
VORLAGEN = Path(bb.__file__).parent / "templates"
FALL_ZAEHLT = "zaehlt"
FALL_ANDERER_TAG = "anderer_tag"
FALL_OHNE = "ohne"
MIT_JE_ANBIETER = {
    "1&1": 0,
    "Saturn/MediaMarkt · Telekom-Netz": 1,
    "Saturn/MediaMarkt · Vodafone-Netz": 1,
    "Saturn/MediaMarkt · o2-Netz": 1,
    "Telekom": 1,
    "Vodafone": 1,
    "congstar": 0,
    "o2": 0,
}
"""Je Anbieter die Zeilen der Fixture, die die Quote als vollständig zählt (nur
Gegenprobe: die Fixture hat keine Klick-Belege). 1&1 hat kein bestätigtes Bild, auch das
vom Vortag nicht: dessen Status ist teilweise."""


@pytest.fixture(scope="module")
def karten() -> list[dict]:
    return json.loads((DATEN / "karten.json").read_text("utf-8"))["karten"]


@pytest.fixture(scope="module")
def ergebnisse() -> list[gp.Ergebnis]:
    zeilen = (DATEN / "gegenproben.jsonl").read_text("utf-8").splitlines()
    return [gp.Ergebnis(**json.loads(z)) for z in zeilen]


@pytest.fixture(scope="module")
def proben(ergebnisse) -> Gegenproben:
    return Gegenproben(ergebnisse)


KLICK_TAG = "2026-11-24"
HISTORIE_TAGE = ("2026-11-22", "2026-11-23", "2026-11-24")


def _folge(schritte) -> tuple[dict, ...]:
    return tuple(
        {"schritt": s, "url": f"https://example.de/{s}.webp"} for s in schritte
    )


def klick_beleg(schritte=tuple(SCHRITT_ZEIGT)) -> dict:
    """Der Klick-Beleg einer Zeile, wie ``zeilenbeleg_fuer`` ihn liefert (Felder von
    ``Zeilenbeleg``); ``schritte`` bestimmt über ``klick_zeigt``, ob er ganz ist."""
    folge = _folge(schritte) if len(schritte) > 1 else ()
    zeigt = klick_zeigt(folge)
    return {
        "datum": KLICK_TAG,
        "gross": False,
        "url": "https://example.de/streifen.webp",
        "bildfolge": list(folge),
        "hinweis": "",
        "ausschnitt": None,
        "zeigt": ", ".join(zeigt),
        "vollstaendig": len(zeigt) == len(SCHRITT_ZEIGT),
    }


class Lage:
    """Eine Preiszeile mit ihren Belegquellen: Gegenproben (real), Klick-Beleg
    (``klick``) und Preisverlauf (``verlauf``: Tag -> Gesamtkosten, je Zeile)."""

    def __init__(self, proben, tmp, klick=None, verlauf=None):
        (tmp / "geraete_tco.json").write_text(
            json.dumps({"updated": KLICK_TAG, "buendel": [], "sim_only": []}),
            encoding="utf-8",
        )
        self.klick = klick or {}
        self.verlauf = verlauf or {}
        self.gegen = gz.Gegenbelege(
            proben,
            None,
            lambda: KLICK_TAG,
            lambda bid: self.verlauf.get(bid, {}),
        )
        self.seite = geraete_preisbeleg.Preisbelege(
            tmp,
            proben,
            lambda karte: self.klick.get(karte["buendel_id"]),
            None,
            self.gegen,
            lambda karte: gz.zusammen(
                lambda k: self.klick.get(k["buendel_id"]), self.gegen
            )(karte),
        )

    def panel(self, karte) -> dict:
        return self.seite.der_karte(karte)

    def quote(self, karten) -> dict:
        modelle = [{"zeilen_band": list(karten), "zeilen_ohne_band": []}]
        return quote_modul.quote(
            gz.zusammen(lambda k: self.klick.get(k["buendel_id"]), self.gegen),
            modelle,
            True,
            self.gegen.grund,
        )


@pytest.fixture
def lage(proben, tmp_path):
    return Lage(proben, tmp_path)


def _karte(karten, anbieter, fall):
    return next(
        x["karte"]
        for x in karten
        if x["karte"]["anbieter"] == anbieter and x["klasse"] == fall
    )


def zeilen_unter_dem_bild(b: dict) -> list[str]:
    """Die Zeilen, die die Vorlage unter dem Bild der Zeile setzt (Text je Zeile)."""
    umgebung = Environment(loader=FileSystemLoader(VORLAGEN), autoescape=True)
    html = umgebung.from_string(
        '{% from "_geraete_preisbeleg.html.j2" import bildzeile %}'
        "{{ bildzeile(b, 'x') }}"
    ).render(b=b)
    return [
        re.sub(r"<[^>]+>", "", m)
        for m in re.findall(r'<span class="gr-pb-bildzeile[^"]*">(.*?)</span>', html)
    ]


def test_die_fixture_hat_je_anbieter_alle_faelle_die_sie_nennt(karten):
    assert {x["karte"]["anbieter"] for x in karten} == set(MIT_JE_ANBIETER)
    assert {x["klasse"] for x in karten} == {FALL_ZAEHLT, FALL_ANDERER_TAG, FALL_OHNE}


def test_zeilenhinweis_und_quote_urteilen_je_zeile_gleich(karten, lage):
    for x in karten:
        karte = x["karte"]
        konfig = lage.panel(karte)["konfig"]
        ordnet_zu = bool(konfig and konfig["ordnet_zu"])
        quote_zaehlt = lage.gegen.bild(karte) is not None
        assert ordnet_zu == quote_zaehlt == (x["klasse"] == FALL_ZAEHLT), (
            karte["anbieter"],
            x["klasse"],
        )


def test_die_quote_zaehlt_je_anbieter_genau_die_zeilen_mit_beleg_im_zeilenhinweis(
    karten, lage
):
    quote = lage.quote([x["karte"] for x in karten])
    assert {e["anbieter"]: e["mit"] for e in quote["je_anbieter"]} == MIT_JE_ANBIETER
    am_hinweis: dict[str, int] = {}
    for x in karten:
        konfig = lage.panel(x["karte"])["konfig"]
        name = x["karte"]["anbieter"]
        am_hinweis[name] = am_hinweis.get(name, 0) + int(
            bool(konfig and konfig["ordnet_zu"])
        )
    assert am_hinweis == MIT_JE_ANBIETER
    assert quote["gesamt"] == len(karten)


def test_ein_vollstaendiger_klick_beleg_zaehlt_in_quote_und_zeile(
    karten, proben, tmp_path
):
    """Prüfer 1: die Quote zählt die Zeile über den Klick-Beleg, die Zeile sagte
    trotzdem „kein Beleg“ (Gegenprobe vom Vortag): eine Funktion für beide."""
    for anbieter in ("Telekom", "Saturn/MediaMarkt · o2-Netz"):
        karte = _karte(karten, anbieter, FALL_ANDERER_TAG)
        lage = Lage(proben, tmp_path, {karte["buendel_id"]: klick_beleg()})
        assert lage.quote([karte])["mit"] == 1
        b = lage.panel(karte)
        assert b["konfig"]["ordnet_zu"] is False, (
            "das Bild vom Vortag ist nicht der Beleg"
        )
        zeilen = zeilen_unter_dem_bild(b)
        assert not any("kein Beleg" in z for z in zeilen), zeilen
        assert len(zeilen) == 1, zeilen
        assert zeilen[0].endswith(
            "Messung vom 24.11.2026 · Beleg: Messbild vom 24.11.2026"
        ), zeilen


def test_ohne_hinweis_steht_nur_der_gezaehlte_beleg_da(karten, proben, tmp_path):
    """Prüfer: ``ordnet_zu`` heißt, genau dieses Bild zählt die Quote. Ein Bild vom
    anderen Tag oder mit Lücke („nicht im Bild: …“) trägt seinen Grund, auch wenn ein
    Klick-Beleg die Zeile belegt."""
    gesehen = collections.Counter()
    for x in karten:
        karte = x["karte"]
        for klick in ({}, {karte["buendel_id"]: klick_beleg()}):
            lage = Lage(proben, tmp_path, klick)
            b = lage.panel(karte)
            k = b["konfig"]
            if k is None:
                continue
            belege = lage.gegen.bild(karte)
            gezaehlt = belege["url"] if belege else None
            zeilen = zeilen_unter_dem_bild(b)
            if k["ordnet_zu"]:
                assert k["url"] == gezaehlt and not k["ohne"], karte["anbieter"]
                gesehen["gezaehlt"] += 1
                continue
            assert len(zeilen[0]) > len(k["art"] + " vom " + k["datum"]), zeilen
            assert ("kein Beleg dieser Zeile" in zeilen[0]) == (not klick), zeilen
            gesehen["mit Grund", bool(klick)] += 1
            if k["ohne"]:
                assert f"nicht im Bild: {k['ohne']}" in zeilen[0], zeilen
                gesehen["ohne"] += 1
    assert gesehen["gezaehlt"] >= 5 and gesehen["ohne"] >= 4
    assert gesehen["mit Grund", True] >= 10 and gesehen["mit Grund", False] >= 10


def test_ein_teilbeleg_zaehlt_nicht_und_sagt_es_in_einer_zeile(
    karten, proben, tmp_path
):
    karte = _karte(karten, "Telekom", FALL_ANDERER_TAG)
    lage = Lage(proben, tmp_path, {karte["buendel_id"]: klick_beleg(("preis",))})
    assert lage.quote([karte])["mit"] == 0
    zeilen = zeilen_unter_dem_bild(lage.panel(karte))
    assert zeilen == [
        "Gegenprobe vom 23.11.2026 · kein Beleg dieser Zeile · Messung vom 24.11.2026"
        " · Messbild vom 24.11.2026 (nur Preis)"
    ]


def test_ein_bild_von_einem_anderen_tag_ist_kein_beleg_mit_einer_zeile(karten, lage):
    gesehen = 0
    for x in karten:
        if x["klasse"] != FALL_ANDERER_TAG:
            continue
        karte = x["karte"]
        b = lage.panel(karte)
        assert b["konfig"]["ordnet_zu"] is False
        zeilen = zeilen_unter_dem_bild(b)
        assert len(zeilen) == 1 and "kein Beleg dieser Zeile" in zeilen[0], zeilen
        assert f"Messung vom {bb.datum_de(karte['abgerufen_am'])}" in zeilen[0]
        gesehen += 1
    assert gesehen >= 5


def test_flex_ohne_gegenprobe_nennt_die_luecke_einmal_und_nie_neben_dem_messbild(
    karten, proben, tmp_path
):
    """Prüfer 2: „Kein Screenshot“ stand über dem Messbild vom Messtag."""
    satz = json.loads((DATEN / "satz_1und1_flex.json").read_text("utf-8"))
    karte = next(x["karte"] for x in karten if x["karte"]["buendel_id"] == satz["id"])
    for klick, erwartet in (
        (
            {satz["id"]: klick_beleg(("preis",))},
            "Messbild vom 24.11.2026 (nur Preis)",
        ),
        ({}, ""),
    ):
        lage = Lage(proben, tmp_path, klick)
        (tmp_path / "geraete_tco.json").write_text(
            json.dumps({"updated": KLICK_TAG, "buendel": [satz], "sim_only": []}),
            encoding="utf-8",
        )
        b = lage.panel(karte)
        assert "fällig bis" not in b["gegenprobe_fehlt"]
        assert (
            b["gegenprobe_fehlt"]
            == "Nicht gegengeprüft: Flex-Tarife prüft die Gegenprobe nicht"
        )
        zeilen = zeilen_unter_dem_bild(b)
        if klick:
            assert zeilen == [erwartet]
        else:
            assert b["konfig_fehlt"] == (
                "Kein Screenshot zu diesem Preis: "
                "Flex-Tarife prüft die Gegenprobe nicht"
            )


def test_ein_frueherer_beleg_gleichen_preises_heisst_nicht_kein_beleg(
    karten, proben, tmp_path
):
    """Entscheidung 24.11.: er zählt nicht in die Quote, die Zeile nennt ihn."""
    karte = _karte(karten, "Saturn/MediaMarkt · o2-Netz", FALL_ANDERER_TAG)
    bid, gesamt = karte["buendel_id"], karte["gesamt"]
    gleich = {t: gesamt for t in HISTORIE_TAGE}
    lage = Lage(proben, tmp_path, verlauf={bid: gleich})
    assert lage.quote([karte])["mit"] == 0
    b = lage.panel(karte)
    assert b["konfig"]["ordnet_zu"] is False
    assert zeilen_unter_dem_bild(b) == ["Beleg vom 23.11.2026 · Preis seither gleich"]
    for verlauf in (
        {**gleich, "2026-11-24": gesamt + 1.0},
        {t: v for t, v in gleich.items() if t != "2026-11-24"},
        {},
    ):
        lage = Lage(proben, tmp_path, verlauf={bid: verlauf})
        zeilen = zeilen_unter_dem_bild(lage.panel(karte))
        assert len(zeilen) == 1 and "kein Beleg dieser Zeile" in zeilen[0], verlauf


def test_verlauf_zeile_und_quote_lesen_dieselbe_definition(ergebnisse):
    """Prüfer #243: der Verlauf nahm jedes Bild mit Tarif und Preis, die Zeile sagt bei
    „widersprüchlicher Preis“ oder einer Probe ohne Bestätigung „kein Beleg“."""
    gesehen = collections.Counter()
    for e in ergebnisse:
        zeigt = zeigt_die_zeile(e)
        assert zeigt == (e.status == gp.BESTAETIGT and bild_ganz(e)), e.buendel_id
        gesehen[(e.status, bool(e.bild_ohne), e.bild_zeigt is None, zeigt)] += 1
    assert gesehen[(gp.BESTAETIGT, True, False, False)] >= 4
    assert gesehen[(gp.NICHT_PRUEFBAR, False, True, False)] >= 1
    assert gesehen[(gp.BESTAETIGT, False, False, True)] >= 10


def test_verlauf_und_preiszeile_zeigen_dieselben_bilder_mit_demselben_grund(ergebnisse):
    """Prüfer #241: der Verlauf blendete Bilder aus, die die Preiszeile mit Grund zeigt.
    Beide lesen ``grund_ohne_beleg``; ausgeblendet wird nur, was eine andere Seite zeigt
    (``nicht_pruefbar``)."""
    from telco_radar.gegenprobe_boegen import ausschnitt_der_zeile
    from telco_radar.report import geraete_verlauf_belege as verlauf

    gesehen = collections.Counter()
    for e in ergebnisse:
        if not e.bild or ausschnitt_der_zeile(e.buendel_id, e.datum, e.bild)[1]:
            continue
        zeile = verlauf._gegenprobe(e.anbieter, e)
        grund = bb.grund_ohne_beleg(e)
        konfig = bb.konfig(e)[0]
        if konfig is not None:
            assert konfig["grund"] == grund
        if e.status in gp.GEPRUEFT:
            assert grund in zeile, e.buendel_id
            gesehen["mit Grund" if grund else "Beleg"] += 1
    assert gesehen["mit Grund"] >= 10 and gesehen["Beleg"] >= 10


def test_nur_ein_vollstaendiges_messbild_vom_messtag_verdraengt_den_frueheren_beleg(
    karten, proben, tmp_path
):
    """Prüfer 24.11.: ein Messbild nur vom Preis darf den früheren vollen Beleg
    desselben Preises nicht verdrängen; das Messbild steht als Link in derselben
    Zeile, eine Zeile an der Preiszeile."""
    karte = _karte(karten, "Saturn/MediaMarkt · o2-Netz", FALL_ANDERER_TAG)
    gleich = {t: karte["gesamt"] for t in HISTORIE_TAGE}
    verlauf = {karte["buendel_id"]: gleich}
    teil = Lage(
        proben, tmp_path, {karte["buendel_id"]: klick_beleg(("preis",))}, verlauf
    )
    assert zeilen_unter_dem_bild(teil.panel(karte)) == [
        "Beleg vom 23.11.2026 · Preis seither gleich"
        " · Messbild vom 24.11.2026 (nur Preis)"
    ]
    voll = Lage(proben, tmp_path, {karte["buendel_id"]: klick_beleg()}, verlauf)
    assert zeilen_unter_dem_bild(voll.panel(karte)) == [
        "Gegenprobe vom 23.11.2026 · Messung vom 24.11.2026"
        " · Beleg: Messbild vom 24.11.2026"
    ]


def test_abweichend_heisst_preis_weicht_ab(ergebnisse):
    """Aus einer echten bestätigten Probe mit ganzem Bild abgeleitet: nur der Status
    ändert sich (``abweichend`` verlangt die Abweichung, ``teilweise`` die Lücke)."""
    echt = next(
        e
        for e in ergebnisse
        if e.status == gp.BESTAETIGT and bb.grund_ohne_beleg(e) == ""
    )
    abweichend = dataclasses.replace(
        echt,
        status=gp.ABWEICHEND,
        abweichungen=[{"feld": "anschlusspreis", "gelesen": 39.99, "gespeichert": 0.0}],
    )
    teilweise = dataclasses.replace(
        echt,
        status=gp.TEILWEISE,
        nicht_gelesen=["anschlusspreis"],
        grund="Bestätigt: Monatsbetrag; nicht gelesen: Anschlusspreis",
    )
    assert bb.grund_ohne_beleg(abweichend) == "Preis weicht ab"
    assert bb.grund_ohne_beleg(teilweise) == "Preis nicht ganz bestätigt"
    assert bb.grund_ohne_beleg(echt) == ""
