"""Ein gestörter Klick-Lauf nennt auf geraete.html seinen Grund (Pitch 1, Schnitt 2).

Die Klick-Ergebnisdatei ``data/state/klick/<anbieter>.json`` eines gestörten Laufs
(``laufstatus`` „gestoert“, ``grund`` mit „HTTP 202“) wird zum Erfassungsgrund der
Bilanz: „Telekom nicht erfasst: Seite sperrt automatisches Lesen (HTTP 202,
08.10.2026)“, Anbieter, Status und Datum aus der Datei. Der Gerätelauf legt ihn in
``geraete_tco.json`` ab, und wo der Anbieter im Radar „kein Bündel erhoben“ zeigt,
steht er stattdessen. Gemessen am Bestand vom 2026-10-03 (iPhone 17 Pro 256 GB ohne
Telekom-Bündel). Gegenprobe: ohne Störung bleibt der alte Satz.
"""

from __future__ import annotations

import json
import shutil

import pytest
from bestand_pfad import ZUSTAND, abbild, lese_wurzel

from telco_radar.analyze.tco_store import TcoDB
from telco_radar.config import load_config
from telco_radar.geraete_config import lade_katalog, lade_quellen
from telco_radar.report import geraete_radar, geraete_view
from telco_radar.report.html import render_site

TAG = "2026-10-08"
BESTAND_TAG = "2026-10-02"
MODELL = "apple-iphone-17-pro-256"
SATZ = "Telekom nicht erfasst: Seite sperrt automatisches Lesen (HTTP 202, 08.10.2026)"
ALT = "Für dieses Modell ist bei Telekom kein Bündel erhoben."


def test_tco_speicher_behaelt_den_grund(tmp_path):
    pfad = tmp_path / "geraete_tco.json"
    referenz = {"id": "vf--xs", "anbieter": "Vodafone", "tarif_name": "Mobil XS"}
    pfad.write_text(json.dumps({"updated": TAG, "sim_only": [referenz]}))
    tco = TcoDB(pfad)
    assert tco.erfassung == {}
    tco.erfassung = {"Telekom": SATZ}
    assert tco.save(TAG)
    assert TcoDB(pfad).erfassung == {"Telekom": SATZ}


def _telekom_iphone(zustand) -> dict:
    """Die Telekom-Zeile des iPhone 17 Pro 256 GB im Radar."""
    wurzel = lese_wurzel()
    geraete = geraete_view.aufbereiten(
        zustand, lade_quellen(wurzel), lade_katalog(wurzel), heute=BESTAND_TAG
    )
    sicht = geraete_radar.radar(
        geraete["tco"], geraete["vergleich"]["ohne_vertrag"], geraete["quellenlage"]
    )
    (gruppe,) = [g for g in sicht["gruppen"] if g["id"] == MODELL]
    (zeile,) = [z for z in gruppe["zeilen"] if z["anbieter"] == "Telekom"]
    return zeile


def _mit_grund(zustand) -> None:
    pfad = zustand / "geraete_tco.json"
    daten = json.loads(pfad.read_text(encoding="utf-8"))
    daten["erfassung"] = {"Telekom": SATZ}
    pfad.write_text(json.dumps(daten, ensure_ascii=False), encoding="utf-8")


def _ohne_telekom_buendel(zustand) -> None:
    """Der Fall „kein Bündel“: Telekom ohne Bündel zum Modell. Seit der Tarif nur
    seine 24 Monate zählt, trägt der Bestand sonst eine Telekom-Zahl."""
    pfad = zustand / "geraete_tco.json"
    daten = json.loads(pfad.read_text(encoding="utf-8"))
    daten["buendel"] = [
        b
        for b in daten["buendel"]
        if not (b["anbieter"] == "Telekom" and b["sku_id"].startswith(f"{MODELL}gb-"))
    ]
    pfad.write_text(json.dumps(daten, ensure_ascii=False), encoding="utf-8")


@pytest.mark.xfail(
    strict=True,
    reason=(
        "Entscheidung offen: Der Stoerungsgrund kam aus der gestoerten "
        "Klick-Ergebnisdatei ueber erfassung im alten geraete_tco.json; "
        "die Preis-Tabelle traegt keinen Anbieter-Status und die Ansicht "
        "speist erfassung mit {}. Ein gestoerter Tageslauf veroeffentlicht "
        "heute gar nichts (Tor rot) statt einen Satz je Anbieter zu "
        "liefern - ob die Seite einen Stoerungsgrund nennen soll und woher "
        "er kommt, ist nicht entschieden."
    ),
)
def test_radar_nennt_den_grund_statt_kein_buendel(tmp_path):
    # data/state unter der Wurzel (nicht nacktes state/): sonst findet die
    # Tabellen-Bruecke den alten Bestand nicht und die Hauptansicht ist leer.
    zustand = tmp_path / "data" / "state"
    shutil.copytree(ZUSTAND, zustand)
    _ohne_telekom_buendel(zustand)
    vorher = _telekom_iphone(zustand)
    assert (vorher["status"], vorher["grund"]) == ("kein_buendel", ALT)

    _mit_grund(zustand)
    nachher = _telekom_iphone(zustand)
    assert (nachher["status"], nachher["grund"]) == ("kein_buendel", SATZ)
    assert nachher["gesamt"] is None


@pytest.mark.xfail(
    strict=True,
    reason=(
        "Entscheidung offen: wie test_radar_nennt_den_grund_statt_kein_"
        "buendel - der Satz haengt an der Klick-Erfassung im alten Store, "
        "die Preis-Tabelle traegt keinen Anbieter-Status, die Ansicht "
        "speist erfassung mit {}. Erst entscheiden, ob/woher die Seite "
        "einen Stoerungsgrund des Tageslaufs nennt."
    ),
)
def test_gerenderte_seite_traegt_den_satz(tmp_path):
    """UI-1717: der Satz steht in der Radar-TAFEL, die seitdem im
    nachgeladenen Fragment ``data/geraete-radar.html`` liegt, nicht mehr
    direkt in ``geraete.html``."""
    berichte = abbild(tmp_path)
    _mit_grund(tmp_path / "data" / "state")
    site = tmp_path / "site"
    render_site(site, berichte, load_config(tmp_path))
    seite = (site / "geraete.html").read_text(encoding="utf-8")
    fragment = (site / "data" / "geraete-radar.html").read_text(encoding="utf-8")
    inhalt = seite + fragment
    assert f'<span class="wr-grund">{SATZ}</span>' in inhalt
    assert ALT not in inhalt
