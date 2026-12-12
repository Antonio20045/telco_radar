"""Notbremse der Geräteseite: eine gesperrte Karte geht nie in Sieger oder Δ ein.

Ein gesperrtes Bündel (o2 „Plus“ mit Zweitprodukt-Rabatt oder abgelaufene
Aktion im Preis) bleibt als Zeile sichtbar, aber keine Karte daraus trägt
ein Δ zu Vodafone, und kein Modell nennt es als günstigsten Tarif. Gemessen
am Bestand vom 2026-10-03 über den öffentlichen Eingang
``geraete_view.aufbereiten``.

Seit 12.12.2026 liest die Hauptansicht die Preis-Tabelle; die Schätzung
(``herleitung``) der toten Klick-Methode steht darin nicht mehr, gesperrt
ist o2 über den Tarifnamen („Plus“). Das Orakel kennt dieselben zwei Gründe
aus den Rohsätzen.
"""

from __future__ import annotations

import json
import shutil

import pytest
from bestand_pfad import ZUSTAND, lese_wurzel

from telco_radar.analyze.geraete_pruefstatus import ist_bedingter_tarif
from telco_radar.geraete_config import lade_katalog, lade_quellen
from telco_radar.report import geraete_view

HEUTE = "2026-10-03"
MELDUNG = "Gesperrte Karte: erwartet kein Δ und kein Sieger"


def _schluessel(sku, anbieter, tarif, laufzeit) -> tuple:
    texte = tuple((t or "").strip() for t in (sku, anbieter, tarif))
    return (*texte, laufzeit)


def _gesperrt(satz: dict) -> bool:
    """Sperrt die Notbremse den Rohsatz - o2 „Plus“ oder abgelaufene Aktion?

    Sätze mit ``herleitung`` (Schätzung der toten Klick-Methode) oder
    ``buendel_monatlich`` (1&1 ohne Aufteilung) stehen nicht in der
    Preis-Tabelle und damit auf keiner Karte."""
    if satz.get("herleitung") or satz.get("buendel_monatlich") is not None:
        return False
    if ist_bedingter_tarif(satz["anbieter"], satz["tarif_name"]):
        return True
    return any(
        a.get("eingerechnet") and a.get("gueltig_bis") and a["gueltig_bis"] < HEUTE
        for a in satz.get("aktionen") or []
    )


@pytest.fixture(scope="module")
def bestand(tmp_path_factory):
    # Als data/state unter einer Wurzel: die Hauptansicht liest die
    # Preis-Tabelle unter outputs/poc-daten derselben Wurzel (die
    # Fixture-Brücke übersetzt den alten Bestand dorthin); ein bloßes
    # state daneben fände keine Tabelle und bliebe benannt leer.
    zustand = tmp_path_factory.mktemp("notbremse") / "data" / "state"
    shutil.copytree(ZUSTAND, zustand)
    saetze = json.loads((ZUSTAND / "geraete_tco.json").read_text(encoding="utf-8"))
    gesperrt = {
        _schluessel(s["sku_id"], s["anbieter"], s["tarif_name"], s["laufzeit_monate"])
        for s in saetze["buendel"]
        if _gesperrt(s)
    }
    wurzel = lese_wurzel()
    geraete = geraete_view.aufbereiten(
        zustand, lade_quellen(wurzel), lade_katalog(wurzel), heute=HEUTE
    )
    return geraete["tco"]["modelle"], gesperrt


def _ist_gesperrt(karte: dict, gesperrt: set) -> bool:
    if karte.get("aus_listung") or not karte.get("sku_id"):
        return False
    sku, anbieter, tarif = karte["sku_id"], karte["anbieter"], karte["tarif"]
    return _schluessel(sku, anbieter, tarif, karte["raten_laufzeit"]) in gesperrt


def test_bestand_traegt_gesperrte_karten_auf_der_seite(bestand):
    modelle, gesperrt = bestand
    assert len(gesperrt) > 100, "Bestand ohne gesperrte Bündel"
    alle = [k for m in modelle for k in m["karten"]]
    zeilen = [k for k in alle if _ist_gesperrt(k, gesperrt)]
    assert {k["anbieter"] for k in zeilen} >= {"o2", "congstar"}, (
        "Gesperrte Karten sollen als Zeile sichtbar bleiben, nicht verschwinden"
    )


def test_gesperrte_ohne_delta_und_nie_sieger(bestand):
    modelle, gesperrt = bestand
    mit_delta = []
    sieger = []
    for modell in modelle:
        gesperrte = [k for k in modell["karten"] if _ist_gesperrt(k, gesperrt)]
        mit_delta += [
            f"{modell['id']} {k['anbieter']} {k['tarif']} {k['raten_laufzeit']}: "
            f"Δ {k['delta']['betrag']}"
            for k in gesperrte
            if k.get("delta") is not None
        ]
        antwort = modell["antwort"]
        if antwort["tarif_gesamt"] is None:
            continue
        traeger = [
            k
            for k in modell["karten"]
            if k["anbieter"] == antwort["tarif_anbieter"]
            and k["gesamt"] == antwort["tarif_gesamt"]
        ]
        if traeger and all(_ist_gesperrt(k, gesperrt) for k in traeger):
            wer, wieviel = antwort["tarif_anbieter"], antwort["tarif_gesamt"]
            sieger.append(f"{modell['id']}: {wer} {wieviel}")
    assert not mit_delta and not sieger, (
        f"{MELDUNG} – {len(mit_delta)} Karten mit Δ (z. B. {mit_delta[:3]}), "
        f"{len(sieger)} Modelle mit gesperrter Karte als Sieger (z. B. {sieger[:3]})"
    )


def test_gemessene_karten_behalten_delta_und_sieger(bestand):
    modelle, gesperrt = bestand
    gemessen_mit_delta = [
        k
        for m in modelle
        for k in m["karten"]
        if k.get("delta") is not None and not _ist_gesperrt(k, gesperrt)
    ]
    mit_sieger = [m for m in modelle if m["antwort"]["tarif_gesamt"] is not None]
    assert gemessen_mit_delta, "gemessene Karten verlieren ihr Δ"
    assert mit_sieger, "kein Modell nennt mehr einen günstigsten Tarif"


def test_abgelaufene_aktion_macht_den_satz_veraltet(bestand):
    """Eine eingerechnete Aktion, die vor dem Bezugstag endete, steckt noch im
    Preis; der Satz ist veraltet und stellt weder Δ noch Sieger."""
    modelle, _ = bestand
    alle = [k for m in modelle for k in m["karten"] if not k.get("aus_listung")]
    veraltet = [k for k in alle if k.get("veraltet_aktion")]
    assert veraltet, "Aktion abgelaufen: erwartet markierte Karten im Bestand"
    mit_delta = [k for k in veraltet if k.get("delta") is not None]
    assert not mit_delta, f"Aktion abgelaufen: {len(mit_delta)} Karten mit Δ"
    assert all(not k["zaehlt"] for k in veraltet)
    assert {k["anbieter"] for k in veraltet} == {"congstar"}
