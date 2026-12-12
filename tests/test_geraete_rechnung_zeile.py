"""Die Rechnung steht an der Bündelzeile: wie der Preis zustande kommt, ohne Klick.

Antonio, 07.10.2026: „Man sollte direkt erkennen, wie der Preis zustande kommt“ und
„keiner weiß, was du mit Schätzung meinst“. Jede belastbare Zeile zeigt deshalb im
zugeklappten Kopf ``24 × 69,49 € Monatspreis (54,50 € Gerät + 14,99 € Tarif) + … =
1.714,75 €``, den Monatspreis wie beim Anbieter (Antonio, 07.10.2026: Vodafone
nennt nur ihn); die
Schritte kommen aus ``kosten_ueber`` (``Kosten.rechnung``) und ergeben genau die
Kernzahl. Ein vom Anbieter nicht direkt genannter Preis sagt in einem Satz, wie er
berechnet ist, statt „Schätzung“. Gerendert wird der Bestand vom 2026-10-03.
"""

from __future__ import annotations

import contextlib
import functools
import http.server
import json
import re
import threading

import pytest
from bestand_pfad import abbild
from bs4 import BeautifulSoup

from telco_radar.config import load_config
from telco_radar.geraete_config import lade_katalog, lade_quellen
from telco_radar.report import geraete_view
from telco_radar.report.geraete_preisstand import preis_veraltet
from telco_radar.report.geraete_tco_grafik import euro
from telco_radar.report.html import render_site
from telco_radar.tarif_model import Buendelphase, Preisphase
from telco_radar.tco_kosten import monatsschritte
from telco_radar.tco_model import Buendel, kosten_ueber


@contextlib.contextmanager
def _server(site):
    """Ein Server auf 127.0.0.1 für den gerenderten Ordner, kein ``file://``."""
    handler = functools.partial(
        http.server.SimpleHTTPRequestHandler, directory=str(site)
    )
    httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    try:
        yield f"http://127.0.0.1:{httpd.server_address[1]}"
    finally:
        httpd.shutdown()


def _buendel(**felder) -> Buendel:
    werte = {
        "anbieter": "o2",
        "sku_id": "apple-iphone-17-pro-256gb",
        "tarif_name": "O2 Mobile S",
        "tarif_monatlich": 14.99,
        "geraet_monatsrate": 54.5,
        "laufzeit_monate": 24,
        "geraet_zuzahlung": 7.0,
        "anschlusspreis": 39.99,
        "tarif_bindung_monate": 24,
    }
    werte.update(felder)
    return Buendel(**werte)


def _schritte(kosten) -> list[tuple]:
    return [(s.anzahl, s.betrag, s.art) for s in kosten.rechnung]


def test_rechnung_nennt_jeden_posten_mit_anzahl_und_preis():
    k = kosten_ueber(_buendel())
    assert _schritte(k) == [
        (24, 54.5, "geraet"),
        (24, 14.99, "tarif"),
        (None, 7.0, "anzahlung"),
        (None, 39.99, "anschluss"),
    ]
    assert k.gesamt == 1714.75
    assert round(sum(s.summe for s in k.rechnung), 2) == k.gesamt


def test_geraet_und_tarif_gleich_lang_sind_ein_monatspreis():
    """Vodafone zeigt 81,45 € im Monat, nicht 49,50 € und 31,95 € getrennt."""
    k = kosten_ueber(
        _buendel(anbieter="Vodafone", tarif_monatlich=31.95, geraet_monatsrate=49.5)
    )
    schritte = monatsschritte(k.rechnung)
    assert [(s.art, s.anzahl, s.betrag) for s in schritte] == [
        ("monat", 24, 81.45),
        ("anzahlung", None, 7.0),
        ("anschluss", None, 39.99),
    ]
    assert [(t.art, t.betrag) for t in schritte[0].teile] == [
        ("geraet", 49.5),
        ("tarif", 31.95),
    ]
    assert round(sum(s.summe for s in schritte), 2) == k.gesamt


def test_ungleich_lange_raten_bleiben_getrennt():
    """12 Raten, Tarif 24 Monate: ein gemeinsamer Monatspreis wäre falsch."""
    k = kosten_ueber(_buendel(laufzeit_monate=12, geraet_monatsrate=99.0))
    assert [s.art for s in monatsschritte(k.rechnung)] == [
        "geraet",
        "tarif",
        "anzahlung",
        "anschluss",
    ]


def test_rechnung_teilt_den_tarif_nach_preisphasen():
    """Phasen teilen den Tarif; bei 36 Raten zählt auch der Preis ab Monat 25 mit
    (Antonio, 22.11.2026). Handrechnung: 12 × 9,99 + 12 × 14,99 + 12 × 19,99 = 119,88 +
    179,88 + 239,88 = 539,64; dazu 36 × 54,50 + 7,00 + 39,99 = 1.962,00 + 46,99, also
    2.548,63 €."""
    phasen = [
        Preisphase(1, 12, 9.99),
        Preisphase(13, 24, 14.99),
        Preisphase(25, None, 19.99),
    ]
    k = kosten_ueber(_buendel(laufzeit_monate=36, tarif_phasen=phasen))
    tarif = [(s.anzahl, s.betrag) for s in k.rechnung if s.art == "tarif"]
    assert tarif == [(12, 9.99), (12, 14.99), (12, 19.99)]
    assert k.gesamt == 2548.63
    assert round(sum(s.summe for s in k.rechnung), 2) == k.gesamt


def test_ohne_phase_fuer_monat_25_bis_36_ist_die_rechnung_eine_luecke():
    """Gegenprobe: die Phasen enden mit Monat 24 - für Monat 25 bis 36 steht kein Preis
    da. Es gibt keine Zahl, die Lücke trägt ihren Namen, der letzte Preis wird nicht
    fortgeschrieben. Mit 24 Raten rechnen dieselben Phasen unverändert: 12 × 9,99 +
    12 × 14,99 + 24 × 54,50 + 46,99 = 119,88 + 179,88 + 1.308,00 + 46,99 = 1.654,75."""
    phasen = [Preisphase(1, 12, 9.99), Preisphase(13, 24, 14.99)]
    k = kosten_ueber(_buendel(laufzeit_monate=36, tarif_phasen=phasen))
    assert k.gesamt is None
    assert k.luecken == ["Tarifgrundpreis Monat 25–36"] and k.folgepreis_ab == 25
    kurz = kosten_ueber(_buendel(laufzeit_monate=24, tarif_phasen=phasen))
    assert kurz.gesamt == 1654.75 and kurz.luecken == []


def test_die_luecke_nach_monat_24_heisst_im_lesbaren_text_wie_auf_der_seite():
    """Die Felder der Karte: ohne Preis nach der Mindestlaufzeit steht keine Summe, die
    Lücke heißt „Tarifpreis nach Monat 24 nicht belegt“ (nicht „Tarifgrundpreis Monat
    25–36 nicht genannt“); mit belegter Phase gibt es die Zahl und keine Lücke. Der
    flache Preis ohne Ende trägt die Zahl genauso (Antonio, 08.12.2026)."""
    from telco_radar.report.geraete_rechnung import felder

    ohne = felder(
        kosten_ueber(
            _buendel(
                laufzeit_monate=36, tarif_phasen=[Preisphase(1, 24, 14.99)]
            )
        )
    )
    assert ohne["rechnung_luecken"] == ["Tarifpreis nach Monat 24 nicht belegt"]
    phase = Buendelphase(1, 36, 14.99, beleg="Ratenplan-Hinweis")
    mit = felder(kosten_ueber(_buendel(laufzeit_monate=36, tarif_phasen=[phase])))
    assert mit["rechnung_luecken"] == []
    assert [(s["anzahl"], s["betrag"]) for s in mit["rechnung"]][0] == (36, 69.49)


def test_rechnung_eines_vertrags_mit_einem_monatsbetrag():
    b = _buendel(
        anbieter="1&1",
        buendel_monatlich=61.99,
        laufzeit_monate=36,
        tarif_monatlich=None,
        geraet_monatsrate=None,
        geraet_zuzahlung=0.0,
        tarif_bindung_monate=24,
    )
    k = kosten_ueber(b)
    assert (36, 61.99, "vertrag") in _schritte(k)
    assert k.gesamt == round(36 * 61.99 + 39.99, 2)
    assert round(sum(s.summe for s in k.rechnung), 2) == k.gesamt


def test_nullbetraege_stehen_nicht_in_der_rechnung():
    k = kosten_ueber(_buendel(anschlusspreis=0.0))
    assert [s.art for s in k.rechnung] == ["geraet", "tarif", "anzahlung"]


def test_ohne_gesamtpreis_nur_die_gemessenen_posten():
    """Gegenprobe: fehlt ein Posten, gibt es keine Kernzahl; die Rechnung nennt
    nur, was gemessen ist, die Lücke steht in `luecken`."""
    k = kosten_ueber(_buendel(geraet_monatsrate=None))
    assert k.gesamt is None
    assert [s.art for s in k.rechnung] == ["tarif", "anzahlung", "anschluss"]
    assert k.luecken == ["Geräterate"]


def test_36_raten_mit_flachem_preis_sind_eine_zahl_ueber_36_monate():
    """Antonio, 08.12.2026: bei 36 Raten zählt der Tarif 36 Monate. Der flache Preis
    14,99 € gilt bis zur letzten Rate: 36 × 54,50 € + 36 × 14,99 € + 7,00 € + 39,99 €
    = 2.548,63 €. Nur eine Phase, die mit Monat 24 endet, nennt den Preis danach
    nicht: dann gibt es keine Zahl (kein Fortschreiben)."""
    k = kosten_ueber(_buendel(laufzeit_monate=36))
    assert k.gesamt == 2548.63 and k.luecken == []
    assert k.folgepreis_ab is None and k.tarifmonate == 36
    mit_ende = kosten_ueber(
        _buendel(
            laufzeit_monate=36, tarif_phasen=[Preisphase(1, 24, 14.99)]
        )
    )
    assert mit_ende.gesamt is None
    assert mit_ende.luecken == ["Tarifgrundpreis Monat 25–36"]
    assert mit_ende.folgepreis_ab == 25 and mit_ende.tarifmonate == 36


def test_36_raten_mit_belegter_phase_sind_ein_monatspreis_ueber_36_monate():
    """Eine belegte Phase 1 bis 36 (o2/congstar: Rabatt über die gesamte Ratenlaufzeit,
    kein Preissprung) macht Gerät und Tarif zu einem Monatspreis: 36 × 69,49 € (54,50 €
    Gerät + 14,99 € Tarif) + 7,00 € + 39,99 € = 2.501,64 + 46,99 = 2.548,63 €."""
    phase = Buendelphase(1, 36, 14.99, beleg="Ratenplan-Hinweis: Rabatt über 36 Monate")
    k = kosten_ueber(_buendel(laufzeit_monate=36, tarif_phasen=[phase]))
    assert k.gesamt == 2548.63 and k.luecken == []
    schritte = monatsschritte(k.rechnung)
    assert [(s.art, s.anzahl, s.betrag) for s in schritte] == [
        ("monat", 36, 69.49),
        ("anzahlung", None, 7.0),
        ("anschluss", None, 39.99),
    ]
    assert [(t.art, t.anzahl, t.betrag) for t in schritte[0].teile] == [
        ("geraet", 36, 54.5),
        ("tarif", 36, 14.99),
    ]
    assert round(sum(s.summe for s in schritte), 2) == k.gesamt


def test_36_raten_mit_folgepreis_zaehlen_24_und_12_tarifmonate_zu_ihrem_preis():
    """Folgepreis 20,00 € ab Monat 25 (offene Phase mit Beleg): 24 × 14,99 € +
    12 × 20,00 € = 359,76 + 240,00 = 599,76 € Tarif, 36 × 54,50 € = 1.962,00 €
    Rate, dazu 46,99 €:
    2.608,75 €. Die Schritte teilen den Tarif nach Preisphasen."""
    phasen = [
        Buendelphase(1, 24, 14.99, beleg="Aktion"),
        Buendelphase(25, None, 20.0, beleg="ab dem 25. Monat"),
    ]
    k = kosten_ueber(_buendel(laufzeit_monate=36, tarif_phasen=phasen))
    assert k.gesamt == 2608.75 and k.luecken == []
    assert [(s.art, s.anzahl, s.betrag) for s in k.rechnung] == [
        ("geraet", 36, 54.5),
        ("tarif", 24, 14.99),
        ("tarif", 12, 20.0),
        ("anzahlung", None, 7.0),
        ("anschluss", None, 39.99),
    ]
    assert round(sum(s.summe for s in k.rechnung), 2) == k.gesamt


@pytest.mark.parametrize(
    "phasen,tarif_summe",
    [
        ([Preisphase(1, 12, 10.0), Preisphase(25, None, 30.0)], 480.0),
        ([Preisphase(25, None, 30.0)], 240.0),
    ],
)
def test_referenzrechnung_ergibt_ihre_tarifsumme(phasen, tarif_summe):
    """Die Summanden der Referenz ergeben genau ihre Tarifsumme, auch wenn die
    Phasen Monate offen lassen."""
    from telco_radar.report.geraete_rechnung import referenz

    ref = {
        "tarif_monate": 24,
        "monatlich": 10.0,
        "geraet_betrag": 1000.0,
        "tarif_summe": tarif_summe,
        "phasen": phasen,
    }
    schritte = referenz(ref)
    summe = sum(s["betrag"] * (s["anzahl"] or 1) for s in schritte)
    assert round(summe, 2) == 1000.0 + tarif_summe


@pytest.fixture(scope="module")
def bestand(tmp_path_factory):
    wurzel = tmp_path_factory.mktemp("rechnung-zeile")
    berichte = abbild(wurzel)
    # Die Preis-Tabelle kann Lückenzeilen tragen (z. B. leerer
    # Anschlusspreis); der Schnappschuss hat keine mehr, seit 1&1 ohne
    # Aufteilung nicht in der Tabelle steht. Eine synthetische Zeile in
    # die Kopie legen: congstar-Klon mit 24 Raten, Anschlusspreis offen.
    tco_pfad = wurzel / "data" / "state" / "geraete_tco.json"
    bestand_daten = json.loads(tco_pfad.read_text(encoding="utf-8"))
    vorlage = next(
        b
        for b in bestand_daten["buendel"]
        if b["anbieter"] == "congstar"
        and b.get("laufzeit_monate") == 24
        and b.get("anschlusspreis") is not None
        and b.get("buendel_monatlich") is None
    )
    bestand_daten["buendel"].append(
        {
            **vorlage,
            "id": vorlage["id"] + "-anschluss-offen",
            "tarif_name": vorlage["tarif_name"] + " (Anschluss offen)",
            "anschlusspreis": None,
        }
    )
    tco_pfad.write_text(json.dumps(bestand_daten), encoding="utf-8")
    site = wurzel / "site"
    render_site(site, berichte, load_config(wurzel))
    juengste = sorted(berichte.glob("*.json"))[-1]
    heute = json.loads(juengste.read_text(encoding="utf-8"))["date"]
    tco = geraete_view.aufbereiten(
        wurzel / "data" / "state",
        lade_quellen(wurzel),
        lade_katalog(wurzel),
        heute=heute,
    )["tco"]
    karten = [
        k for m in tco["modelle"] for k in [*m["zeilen_band"], *m["zeilen_ohne_band"]]
    ]
    seiten = "".join(
        (site / p).read_text(encoding="utf-8")
        for p in ("geraete.html", "data/geraete-buendel.html")
    )
    return site, karten, BeautifulSoup(seiten, "html.parser")


def _text(knoten) -> str:
    return re.sub(r"\s+", " ", knoten.get_text(" ", strip=True))


def test_jede_belastbare_zeile_zeigt_ihre_rechnung_im_kopf(bestand):
    _, karten, soup = bestand
    zeilen = soup.select("details.gr-bnd > summary")
    belastbar = [
        k
        for k in karten
        if k["belastbar"] and not preis_veraltet(k) and not k.get("bedingter_tarif")
    ]
    assert len(belastbar) > 20, "Bestand ohne belastbare Zeilen – der Test prüft nichts"
    rechnungen = [z.select_one(".gr-bnd-rechnung") for z in zeilen]
    mit = [_text(r) for r in rechnungen if r is not None and "=" in _text(r)]
    assert len(mit) == len(belastbar), (
        f"{len(mit)} Zeilen mit Summe, {len(belastbar)} belastbare Karten"
    )
    falsch = [t for t in mit if not re.search(r"= [\d.]+,\d\d €$", t)]
    assert not falsch, f"Rechnung ohne Summe am Ende: {falsch[:3]}"
    summen = sorted(t.rsplit("= ", 1)[1] for t in mit)
    assert summen == sorted(euro(k["gesamt"]) for k in belastbar)


def test_o2_zeile_rechnet_wie_die_karte(bestand):
    """Die Zahlen der Rechnung sind die Felder der Karte, die Summe ihre Kernzahl."""
    _, karten, soup = bestand
    o2 = [
        k
        for k in karten
        if k["anbieter"] == "o2"
        and k["belastbar"]
        and not k.get("bedingter_tarif")
        and k["rate"] is not None
        and k["raten_laufzeit"] == 24
    ]
    assert o2, "Bestand ohne o2-Zeile mit 24 Raten"
    texte = {
        _text(r).replace("( ", "(").replace(" )", ")")
        for r in soup.select(".gr-bnd-rechnung")
    }
    k = o2[0]
    assert k["leitzahl_monate"] == 24
    erwartet = (
        f"24 × {euro(round(k['rate'] + k['monatlich'], 2))} Monatspreis "
        f"({euro(k['rate'])} Gerät + {euro(k['monatlich'])} Tarif) + "
        f"{euro(k['zuzahlung'])} Anzahlung"
    )
    treffer = [
        t
        for t in texte
        if t.startswith(erwartet) and t.endswith(f"= {euro(k['gesamt'])}")
    ]
    assert treffer, f"keine Rechnung für {k['tarif']}: erwartet „{erwartet}…“"


def test_zeile_ohne_kernzahl_nennt_was_fehlt(bestand):
    """Eine Zeile ohne belastbare Zahl zeigt die gemessenen Posten und benennt
    den fehlenden, ohne Summe - die Lückenzeile der Fixture (Anschlusspreis
    offen, s. `bestand`). Die 36-Raten-Zeilen von Telekom, Vodafone, o2 und
    congstar tragen seit 08.12.2026 ihre Zahl: der flache Preis gilt bis zur
    letzten Rate (Antonio, 08.12.2026)."""
    _, karten, soup = bestand
    offen = [
        k
        for k in karten
        if not k["belastbar"] and k.get("sku_id") and k.get("rechnung")
    ]
    assert offen, "Bestand ohne Zeile mit Lücke – der Test prüft nichts"
    erwartet = [
        luecke
        for k in offen
        for luecke in k.get("rechnung_luecken") or []
        if luecke in ("Anschluss nicht genannt", "Anzahlung nicht genannt")
    ]
    assert erwartet, "keine Karte nennt Anschluss/Anzahlung als Lücke"
    texte = [_text(r) for r in soup.select(".gr-bnd-rechnung") if "=" not in _text(r)]
    assert texte and all("nicht genannt" in t for t in texte), texte[:3]
    assert any(luecke in t for luecke in erwartet for t in texte), texte[:3]
    assert not any("Monat 25–36" in t for t in texte), texte[:3]
    folge = [
        k
        for k in karten
        if k["anbieter"] in ("Telekom", "Vodafone", "o2", "congstar")
        and k["raten_laufzeit"] == 36
    ]
    assert folge, "Bestand ohne 36 Raten dieser Anbieter - der Test prüft nichts"
    for k in folge:
        assert k["gesamt"] is not None and k["belastbar"], k["tarif"]
        assert k["luecke_kurz"] == "", k["tarif"]
    kurz = [
        k
        for k in karten
        if k["anbieter"] in ("Vodafone", "o2", "congstar")
        and k["raten_laufzeit"] in (12, 24)
        and k["belastbar"]
    ]
    assert kurz, "Gegenprobe: 12 und 24 Raten behalten ihre Zahl"
    assert all(k["leitzahl_monate"] == 24 and k["gesamt"] for k in kurz)


def test_kein_wort_schaetzung_auf_der_geraeteseite(bestand):
    # Die Preis-Tabelle trägt keine Herleitung, die Zahl berechneter Preise
    # darf also 0 sein - das Wortverbot gilt unabhängig davon.
    site, _, soup = bestand
    assert "Schätzung" not in soup.get_text()
    assert "Schätzung" not in (site / "geraete.html").read_text(encoding="utf-8")


# Gestrichen (12.12.2026): Berechnete statt gemessene Tarifpreise
# (herleitung tarifsumme_minus_geraeterate) sind ein Artefakt der alten
# Klick-Methode; die Preis-Tabelle misst den Tarifpreis direkt und trägt
# keine Herleitung.


@pytest.mark.parametrize("breite,hoehe", [(1440, 900), (390, 844)])
def test_rechnung_ist_zugeklappt_sichtbar_ohne_querscroll(
    bestand, chromium, breite, hoehe
):
    """Seit 10.10.2026 steht die Bündelliste nicht mehr auf der Seite; geprüft
    wird das Fragment: jede Rechnung steht im Kopf (`summary`) ihrer Zeile,
    nicht im Rechenweg-Template, ist also zugeklappt lesbar. Die Seite selbst
    hat bei dieser Breite keinen Querscroll und trägt keine Bündelzeile."""
    site, _, _ = bestand
    lager = BeautifulSoup(
        (site / "data" / "geraete-buendel.html").read_text(encoding="utf-8"),
        "html.parser",
    )
    rechnungen = lager.select("details.gr-bnd .gr-bnd-rechnung")
    assert rechnungen, "keine Zeile mit Rechnung im Fragment"
    ausserhalb = [
        r
        for r in rechnungen
        if r.find_parent("summary") is None or r.find_parent("template") is not None
    ]
    assert not ausserhalb, f"{len(ausserhalb)} Rechnungen nicht im Zeilenkopf"
    with _server(site) as basis:
        seite = chromium.new_page(viewport={"width": breite, "height": hoehe})
        try:
            seite.goto(f"{basis}/geraete.html", wait_until="networkidle")
            mass = seite.evaluate(
                """() => ({
                  zeilen: document.querySelectorAll('details.gr-bnd').length,
                  quer: document.documentElement.scrollWidth > innerWidth + 1,
                })"""
            )
        finally:
            seite.close()
    assert mass["zeilen"] == 0, "die Seite trägt wieder Bündelzeilen"
    assert not mass["quer"]


def test_summanden_der_karten_ergeben_die_kernzahl(bestand):
    """Die Summanden jeder Karte ergeben die Kernzahl ohne weiteren Betrag. Der
    Versand (Ziel 1b) ist ein Summand wie die anderen; mit echten Beträgen
    prüft ihn `test_versandkosten.py`, hier rechnet die Fixture mit 0 €."""
    site, karten, soup = bestand
    seite = BeautifulSoup(
        (site / "geraete.html").read_text(encoding="utf-8"), "html.parser"
    )
    assert seite.select(".gr-bnd-versand") == []
    belastbar = [k for k in karten if k["belastbar"] and k.get("rechnung")]
    assert belastbar, "Bestand ohne belastbare Rechnung - der Test prüft nichts"
    worte = [
        w
        for k in karten
        for w in [
            *(s["wort"] for s in k.get("rechnung") or []),
            *(t["wort"] for s in k.get("rechnung") or [] for t in s["teile"]),
            *(p["name"] for p in k.get("bestandteile") or []),
        ]
    ]
    assert worte, "keine Summanden gelesen - der Test prüft nichts"
    for k in belastbar:
        summe = sum(s["betrag"] * (s["anzahl"] or 1) for s in k["rechnung"])
        assert round(summe, 2) == pytest.approx(k["gesamt"], abs=0.011), k["tarif"]

