"""1&1 Unlimited XL im Export: Rechnung, Stufe und Herkunft gegen echte Daten.

Die Fixture ``tests/fixtures/einsundeins_unlimited`` ist ein Auszug aus dem Bestand
vom 09.11.2026: die 40 Gerätezeilen und die SIM-only-Zeile von "1&1 Unlimited XL"
(``stand.json``), der Tarif so, wie der Sammler ihn schreibt, mit Vodafones Leiter
(``tarife.jsonl``, Volumen unbegrenzt), und der Verlauf der zehn Zeilen, die am
Gerät gemessen sind oder deren Verlauf die Ursache zeigt (``historie.jsonl``, ab
01.11.). Erwartet wird nichts aus
festen Zahlen: jede Summe kommt aus den Feldern derselben Zeile, jede Stufe aus der
Herkunft und dem Verlauf der Fixture.

Die Ursache der zwei Stände (iPhone 18 Pro 256: 74,99 EUR/420 EUR und 77,99 EUR/460 EUR
im Wechsel) ist ein A/B-Test von 1&1 (``analyze/geraete_schwankung``).
"""

from __future__ import annotations

import copy
import json
from pathlib import Path

import pytest
from bestand_pfad import lese_wurzel

from telco_radar.band_regel import band_fuer
from telco_radar.geraete_config import lade_katalog
from telco_radar.report import geraete_tco_view
from telco_radar.report.geraete_laufzeit import raten_text
from telco_radar.report.geraete_zeilenband import zeilen_baender
from telco_radar.tarif_bezug import Tarifbestand
from telco_radar.tco_model import Buendel

FIXTURE = Path(__file__).parent / "fixtures" / "einsundeins_unlimited"
HEUTE = "2026-11-09"
TARIF = "1&1 Unlimited XL"


@pytest.fixture(scope="module")
def stand() -> dict:
    return json.loads((FIXTURE / "stand.json").read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def tarife() -> dict:
    return Tarifbestand.aus_datei(FIXTURE / "tarife.jsonl").je_id


def _auswertung(stand: dict, tarife: dict, tco_historie: dict | None) -> dict:
    return geraete_tco_view.aufbereiten(
        copy.deepcopy(stand["buendel"]),
        copy.deepcopy(stand["sim_only"]),
        copy.deepcopy(stand["listungen"]),
        lade_katalog(lese_wurzel()),
        tarife=tarife,
        tco_historie=tco_historie,
        heute=HEUTE,
    )


def _zeilen_je_sku(auswertung: dict) -> dict[str, dict]:
    return {
        z["sku_id"]: z for z in auswertung["export"]["buendel"] if z["tarif"] == TARIF
    }


def _buendel(satz: dict, **aenderung) -> Buendel:
    felder = {k: v for k, v in satz.items() if k in Buendel.__dataclass_fields__}
    felder.pop("rabatte", None)
    return Buendel(**{**felder, **aenderung})


def test_ohne_gelesenen_verlauf_bekommt_keine_unbegrenzt_zeile_eine_stufe(
    stand, tarife
):
    """Fail-closed: ist der Verlauf unbekannt, trägt keine Zeile des Tarifs ein Band;
    die SIM-only-Zeile (kein Gerät, keine Ablöse) bleibt in XL."""
    auswertung = _auswertung(stand, tarife, None)
    zeilen = _zeilen_je_sku(auswertung)
    assert zeilen and all(z["band"] == "" for z in zeilen.values())
    sim = [z for z in auswertung["export"]["sim_only"] if z["tarif"] == TARIF]
    assert sim and all(z["band"] == "XL" for z in sim)


def test_eine_andere_herleitung_ist_nicht_sache_dieser_regel(stand, tarife):
    """Was die Notbremse als Schätzung führt (z.B. o2 'Tarifsumme minus Geräterate'),
    behält seine Stufe: hier geht es nur um das Raster und die Klick-Messung."""
    satz = next(b for b in stand["buendel"] if "iphone-17-pro-256" in b["id"])
    b = _buendel(satz, herleitung="tarifsumme_minus_geraeterate", quelle_art="")
    baender = zeilen_baender(tarife, [b], [])
    assert band_fuer(baender, b.tarif_id, b.id) == "xl"


def test_das_etikett_nennt_die_monatsraten_des_vertrags(stand):
    satz = next(b for b in stand["buendel"] if b["tarif_name"] == TARIF)
    karte = {
        "raten_laufzeit": satz["laufzeit_monate"],
        "buendel_monatlich": satz["buendel_monatlich"],
    }
    assert raten_text(karte) == f"{satz['laufzeit_monate']} Monatsraten"
