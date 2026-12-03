"""Eine an der Anbieterseite belegte Nicht-Lieferbarkeit ist eine belegte Lücke.

Pixel 11 Pro, 23.11.2026: die Tarifwelt (Saturn/MediaMarkt) führte alle acht Varianten
mit ``available: false``; der Lauf markierte die älteren Bündel
(``nicht_lieferbar_am``), legte aber kein neues an. Der Wächter kannte als belegte
Lücke nur die Config und meldete „1 Pflichtmodelle ohne Bündel und ohne belegte
Lücke: google-pixel-11-pro“ für alle drei Netze. Belegt ist nur, was HEUTE gemessen
wurde und ALLE Speicherstufen des Modells in diesem Netz betrifft; ein Teil der
Stufen oder ein alter Beleg zählt nicht.
"""

from __future__ import annotations

import json
from pathlib import Path

import yaml

from telco_radar.analyze.buendel_abdeckung import (
    als_markdown,
    lade_pflicht,
    lade_und_pruefe,
)

TAG = "2026-11-23"
GESTERN = "2026-11-22"
MODELL = "google-pixel-11-pro"
NETZE = (
    "Saturn/MediaMarkt · Telekom-Netz",
    "Saturn/MediaMarkt · Vodafone-Netz",
    "Saturn/MediaMarkt · o2-Netz",
)


def _alt(netz, speicher, *, markiert=TAG, abgerufen="2026-11-21", modell=MODELL):
    satz = {
        "id": f"buendel--{netz}--{modell}-{speicher}gb--t",
        "sku_id": f"{modell}-{speicher}gb-ohne-farbe",
        "anbieter": netz,
        "tarif_id": "mediamarkt_tarifwelt:77",
        "tarif_name": "Allnet 50",
        "laufzeit_monate": 24,
        "abgerufen_am": abgerufen,
        "last_verified": abgerufen,
        "zustand": "neu",
    }
    if markiert is not None:
        satz["nicht_lieferbar_am"] = markiert
    return satz


def _frisch(netz, modell="apple-iphone-17"):
    return {
        "id": f"buendel--{netz}--{modell}-256gb--t",
        "sku_id": f"{modell}-256gb-ohne-farbe",
        "anbieter": netz,
        "tarif_name": "Allnet 50",
        "laufzeit_monate": 24,
        "abgerufen_am": TAG,
        "last_verified": TAG,
        "zustand": "neu",
    }


def _wurzel(tmp_path: Path, buendel: list[dict], netze=NETZE, luecken=()) -> Path:
    """Repo-Abbild: Bestand am Messtag und eine Pflichtliste mit den Netzen."""
    zustand = tmp_path / "data" / "state"
    zustand.mkdir(parents=True)
    tco = {"updated": TAG, "buendel": buendel}
    (zustand / "geraete_tco.json").write_text(json.dumps(tco), encoding="utf-8")
    pflicht = {
        "pflicht_anbieter": list(netze),
        "pflicht_modelle": ["apple-iphone-17", MODELL],
    }
    if luecken:
        pflicht["belegte_luecken"] = list(luecken)
    (tmp_path / "config").mkdir()
    (tmp_path / "config" / "geraete_abdeckung.yaml").write_text(
        yaml.safe_dump(pflicht, allow_unicode=True), encoding="utf-8"
    )
    return tmp_path


def _ergebnis(tmp_path, alt, netze=NETZE, luecken=(), frisch=None):
    buendel = [_frisch(n) for n in netze] + (frisch or []) + alt
    return lade_und_pruefe(_wurzel(tmp_path, buendel, netze, luecken))


def _modell_befunde(ergebnis):
    return [b for b in ergebnis.befunde if b.art == "modell_fehlt"]


def test_heute_gemessen_und_alle_stufen_belegt_die_luecke_mit_grund_und_datum(tmp_path):
    alt = [_alt(n, gb) for n in NETZE for gb in (256, 512)]
    ergebnis = _ergebnis(tmp_path, alt)

    assert _modell_befunde(ergebnis) == []
    assert not ergebnis.rot
    grund = ergebnis.luecken[(NETZE[0], MODELL)]
    assert "bei Saturn/MediaMarkt derzeit nicht lieferbar" in grund
    assert "23.11.2026" in grund
    pfad = tmp_path / "config" / "geraete_abdeckung.yaml"
    assert "belegt: " + grund in als_markdown(ergebnis, lade_pflicht(pfad))


def test_gegenprobe_nur_ein_teil_der_stufen_belegt_nichts(tmp_path):
    alt = [_alt(NETZE[0], 256), _alt(NETZE[0], 512, markiert=None)]
    alt += [_alt(n, gb) for n in NETZE[1:] for gb in (256, 512)]
    ergebnis = _ergebnis(tmp_path, alt)

    befunde = _modell_befunde(ergebnis)
    assert [b.anbieter for b in befunde] == [NETZE[0]]
    assert "ohne belegte Lücke: google-pixel-11-pro" in befunde[0].text
    assert (NETZE[0], MODELL) not in ergebnis.luecken


def test_gegenprobe_ein_alter_beleg_zaehlt_nicht(tmp_path):
    alt = [_alt(n, gb, markiert=GESTERN) for n in NETZE for gb in (256, 512)]
    ergebnis = _ergebnis(tmp_path, alt)

    assert {b.anbieter for b in _modell_befunde(ergebnis)} == set(NETZE)
    assert ergebnis.luecken == {}


def test_gegenprobe_ohne_marke_oder_mit_marke_vor_dem_abruf_belegt_nichts(tmp_path):
    ohne = [_alt(n, 256, markiert=None) for n in NETZE]
    vorher = [
        _alt(n, 512, markiert="2026-11-20", abgerufen="2026-11-21") for n in NETZE
    ]

    assert {
        b.anbieter for b in _modell_befunde(_ergebnis(tmp_path / "a", ohne))
    } == set(NETZE)
    assert {
        b.anbieter for b in _modell_befunde(_ergebnis(tmp_path / "b", vorher))
    } == set(NETZE)


def test_gegenprobe_ein_heute_gelesenes_geraet_ist_keine_luecke(tmp_path):
    """Liefert das Netz heute ein Bündel des Modells, gilt die Matrix."""
    heute = {**_frisch(NETZE[0], MODELL), "tarif_id": "mediamarkt_tarifwelt:77"}
    ergebnis = _ergebnis(tmp_path, [_alt(NETZE[0], 512)], NETZE[:1], frisch=[heute])

    assert (NETZE[0], MODELL) not in ergebnis.luecken
    assert _modell_befunde(ergebnis) == []


def test_eine_config_luecke_behaelt_ihren_grund(tmp_path):
    eintrag = {
        "anbieter": NETZE[0],
        "modelle": [MODELL],
        "grund": "Händler führt es nicht",
        "geprueft": TAG,
        "bis": TAG,
    }
    ergebnis = _ergebnis(tmp_path, [_alt(NETZE[0], 256)], NETZE[:1], [eintrag])

    assert ergebnis.luecken[(NETZE[0], MODELL)] == "Händler führt es nicht"


def test_die_seite_nennt_das_geraet_bei_saturn_derzeit_nicht_lieferbar():
    from telco_radar.geraete_vollstaendigkeit import Signale, grund_fuer

    signale = Signale(
        tarifwelt={
            "status": "ok",
            "nicht_lieferbar_liste": [[MODELL, 256], [MODELL, 512]],
        }
    )
    modell = {"im_katalog": True, "schluessel": MODELL}

    assert (
        grund_fuer(NETZE[0], modell, signale, {})
        == "bei Saturn/MediaMarkt derzeit nicht lieferbar"
    )
