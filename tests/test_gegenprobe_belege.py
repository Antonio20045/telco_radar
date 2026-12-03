"""Welche Gegenprobe einen Preis und eine Preisänderung belegt, welche Bilder darum
bleiben, und die Zahl „mit Bild“ je Anbieter (Abnahmekriterium 3). Feste Daten, keine
Uhr, kein Netz."""

from __future__ import annotations

import json
from datetime import date

from beleg_attrappe import AttrappeReleases
from test_beleg_skripte import lade_skript

from telco_radar import gegenprobe as gp
from telco_radar import gegenprobe_ablage as ga
from telco_radar import gegenprobe_belege as gb
from telco_radar import gegenprobe_bilanz as bz
from telco_radar.gegenprobe_fenster import Gegenproben
from telco_radar.report import geraete_gegenprobe_stand as stand

BID = "buendel--o2--apple-iphone-17-256gb-schwarz--o2-mobile-l--24m"
BLAU = "buendel--o2--apple-iphone-17-256gb-blau--o2-mobile-l--24m"
ALT_TAG, NEU_TAG = "2026-11-18", "2026-11-22"
GANZ = ["Gerät", "Speicher", "Tarif", "Raten", "Preis"]


def _messung(datum: str, rate: float, bid: str = BID) -> dict:
    return {
        "id": bid,
        "datum": datum,
        "abgerufen_am": datum,
        "tarif_monatlich": 24.99,
        "geraet_monatsrate": rate,
        "laufzeit_monate": 24,
        "geraet_zuzahlung": 1.0,
        "anschlusspreis": 0.0,
    }


def _probe(datum: str, rate: float, status=gp.BESTAETIGT, bid=BID, **anders):
    werte = {
        "datum": datum,
        "buendel_id": bid,
        "anbieter": "o2",
        "status": status,
        "anlass": gp.ANLASS_FENSTER,
        "gespeichert": gp.gespeicherte_werte(_messung(datum, rate, bid)),
        "bild": ga.url(f"gegenprobe-{datum}-o2", f"{datum}-{rate}.webp"),
        "bild_zeigt": GANZ,
        "bild_ohne": [],
    }
    if status == gp.NICHT_PRUEFBAR:
        werte["grund"] = "Auswahl nicht gefunden: 256 GB"
    werte.update(anders)
    return gp.Ergebnis(**werte)


def test_alter_preis_ist_die_letzte_gute_pruefung_davor():
    proben = Gegenproben(
        [
            _probe("2026-11-15", 18.0),
            _probe("2026-11-17", 18.0),
            _probe("2026-11-17", 16.0, bid=BLAU),
            _probe("2026-11-20", 18.0, status=gp.NICHT_PRUEFBAR),
            _probe(NEU_TAG, 20.0),
        ]
    )
    vorher = _messung(ALT_TAG, 18.0)
    e = gb.alter_preis(proben, vorher, NEU_TAG)
    assert (e.datum, e.buendel_id, e.status) == ("2026-11-17", BID, gp.BESTAETIGT)
    assert gb.alter_preis(proben, _messung(ALT_TAG, 17.0), NEU_TAG) is None


def test_alter_preis_darf_eine_andere_farbe_mit_gleichen_posten_sein():
    proben = Gegenproben([_probe("2026-11-17", 18.0, bid=BLAU)])
    e = gb.alter_preis(proben, _messung(ALT_TAG, 18.0), NEU_TAG)
    assert e is not None and e.buendel_id == BLAU


def test_neuer_preis_ist_die_pruefung_des_aenderungstags():
    proben = Gegenproben([_probe("2026-11-21", 20.0), _probe(NEU_TAG, 20.0)])
    e = gb.neuer_preis(proben, _messung(NEU_TAG, 20.0), NEU_TAG)
    assert e.datum == NEU_TAG
    assert gb.neuer_preis(proben, _messung(NEU_TAG, 21.0), NEU_TAG) is None


def test_ungeoeffnete_pruefung_des_tages_steht_mit_grund():
    offen = _probe(
        NEU_TAG,
        20.0,
        status=gp.NICHT_GEGENGEPRUEFT,
        grund=gp.GRUND_ZEITBUDGET,
        bild=None,
    )
    e = gb.neuer_preis(Gegenproben([offen]), _messung(NEU_TAG, 20.0), NEU_TAG)
    assert e is offen


def _tage():
    return [
        (ALT_TAG, [_messung(ALT_TAG, 18.0)]),
        (NEU_TAG, [_messung(NEU_TAG, 20.0)]),
    ]


def test_mit_bild_zaehlt_nur_ganze_konfiguration_im_fenster():
    saetze = [
        _messung(NEU_TAG, 20.0),
        _messung(NEU_TAG, 20.0, BLAU),
        _messung(NEU_TAG, 20.0, BID.replace("256gb", "512gb")),
    ]
    proben = Gegenproben(
        [
            _probe(NEU_TAG, 20.0),
            _probe(NEU_TAG, 20.0, bid=BLAU, bild_ohne=["Speicher"]),
        ]
    )
    bilanz = bz.zusammenfassung(NEU_TAG, saetze, proben, [])
    o2 = bilanz["anbieter"]["o2"]
    assert (o2["angezeigt"], o2["im_fenster"], o2["mit_bild"]) == (3, 2, 1)
    ganz = [
        s
        for s in saetze
        if gb.bild_ganz(proben.letzte_gute(s["id"], bz.gesamt_von(s), s))
    ]
    assert o2["mit_bild"] == len(ganz)
    assert bilanz["summe"]["mit_bild"] == 1


def test_bild_vor_dem_22_11_zaehlt_nicht_als_konfiguration():
    assert not gb.bild_ganz(_probe(NEU_TAG, 20.0, bild_zeigt=None))
    assert not gb.bild_ganz(_probe(NEU_TAG, 20.0, bild=None))
    assert gb.bild_ganz(_probe(NEU_TAG, 20.0))


def _bilanzdatei(state, datum, anbieter):
    ordner = state / "gegenprobe" / "bilanz"
    ordner.mkdir(parents=True, exist_ok=True)
    daten = {"format": 1, "datum": datum, "fenster_tage": 7, "anbieter": anbieter}
    (ordner / f"{datum}.json").write_text(json.dumps(daten), encoding="utf-8")


def test_zeile_je_anbieter_liest_die_felder_der_bilanz(tmp_path):
    _bilanzdatei(
        tmp_path,
        NEU_TAG,
        {
            "o2": {"name": "o2", "angezeigt": 2704, "im_fenster": 812, "mit_bild": 790},
            "telekom": {"name": "Telekom", "angezeigt": 10, "im_fenster": 3},
        },
    )
    gs = stand.stand(tmp_path, NEU_TAG)
    assert [z["name"] for z in gs["zeilen"]] == ["Telekom", "o2"]
    o2 = gs["zeilen"][1]
    assert (o2["im_fenster"], o2["angezeigt"], o2["mit_bild"]) == (812, 2704, 790)
    assert o2["satz"] == ("o2: 812 von 2.704 in 7 Tagen gegengeprüft · 790 mit Bild")
    assert gs["zeilen"][0]["satz"].endswith("gegengeprüft")
    assert gs["stand"] == ""


def test_aeltere_bilanz_traegt_den_stand_und_fehlende_ist_benannt(tmp_path):
    assert stand.stand(tmp_path, NEU_TAG)["fehlt"] == stand.FEHLT
    _bilanzdatei(tmp_path, "2026-11-20", {})
    gs = stand.stand(tmp_path, NEU_TAG)
    assert gs["stand"] == "Stand vom 20.11." and gs["fehlt"] == ""
    (tmp_path / "gegenprobe" / "bilanz" / "2026-11-21.json").write_text("{kaputt")
    assert stand.stand(tmp_path, NEU_TAG)["fehlt"].startswith(
        "Gegenprobe: Bilanz unlesbar"
    )


def test_gegenprobe_bilder_werden_nie_geloescht_der_alte_stand_bleibt_im_manifest(
    tmp_path,
):
    """Antonio 23.11.2026: auch die Gegenprobe-Bilder bleiben. Das Manifest-Skript
    liest und löscht sie nicht mehr und hält den Abschnitt der früheren Löschfrist
    unverändert; ``verlinkt.json`` und ihre Frist von 90 Tagen gibt es nicht mehr."""
    alt = "gegenprobe-2026-11-01-o2"
    pfad = tmp_path / "data" / "state" / "belege_manifest.json"
    pfad.parent.mkdir(parents=True)
    abschnitt = ga.als_abschnitt(date(2026, 12, 9), {alt: ["a.webp"]})
    pfad.write_text(
        json.dumps(
            {
                "format": 1,
                "erstellt": "2026-12-09",
                "belege": [],
                ga.SCHLUESSEL: abschnitt,
            }
        ),
        encoding="utf-8",
    )
    gh = AttrappeReleases({alt: ["a.webp", "b.webp"]})
    modul = lade_skript("belege_manifest")
    assert modul.erneuere(tmp_path, date(2026, 12, 10), False, gh) is None
    assert gh.releases_geloescht == [] and gh.assets_geloescht == []
    assert not [t for t in gh.gelesen if t.startswith("gegenprobe")], "nie gelesen"
    assert json.loads(pfad.read_text("utf-8"))[ga.SCHLUESSEL] == abschnitt
    for name in ("verlinkte", "schreibe_verlinkt", "lies_verlinkt", "aufbewahrt"):
        assert not hasattr(gb, name), name
    assert not hasattr(gb, "AUFBEWAHRUNG_TAGE")
