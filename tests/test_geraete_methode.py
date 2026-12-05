"""Geräteseite aus der einen Methode: Gesamtkosten, Zuordnung, nur belegte Preise."""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path

from telco_radar import geraete_methode as gm


def _lauf(ordner: Path, datum: str, anbieter: str, kombis: list[dict], url: str):
    ziel = ordner / datum
    ziel.mkdir(parents=True, exist_ok=True)
    lauf = {
        "anbieter": anbieter,
        "start": f"https://{anbieter.lower()}.test/",
        "datum": datum,
        "geraete_gefunden": 7,
        "geraete": [{"url": url, "kombinationen": kombis}],
    }
    (ziel / f"{anbieter.lower()}.json").write_text(json.dumps(lauf), encoding="utf-8")


def _kombi(belegt: bool, gewaehlt: list[str], **werte) -> dict:
    return {"belegt": belegt, "geklickt": True, "gewaehlt": gewaehlt, "werte": werte}


def test_gesamtkosten_mit_tarif_raten_und_anschluss():
    w = {
        "heute_eur": 49,
        "anschluss_eur": 39.99,
        "rate_eur": 33,
        "raten": 36,
        "tarif_eur": 25,
        "laufzeit_monate": 24,
    }
    assert gm.gesamtkosten(w) == 49 + 39.99 + 33 * 36 + 25 * 24


def test_gesamtkosten_mit_abweichender_schlussrate():
    w = {"heute_eur": 1, "rate_eur": 10, "raten": 24, "schlussrate_eur": 4}
    assert gm.gesamtkosten(w) == 1 + 10 * 23 + 4


def test_ruckgabe_rabatt_zaehlt_nicht_und_ohne_betrag_keine_null():
    assert gm.gesamtkosten({"heute_eur": 999, "rueckgabe_rabatt_eur": 200}) == 999
    assert gm.gesamtkosten({}) is None


def test_modellschluessel_fasst_schreibweisen_zusammen():
    assert gm.modell_schluessel("Apple iPhone 18 Pro 256 GB") == gm.modell_schluessel(
        "iPhone 18 Pro"
    )


def test_nur_belegte_preise_und_der_juengste_gewinnt(tmp_path):
    url = "https://telekom.test/geraet/iphone-18-pro"
    _lauf(
        tmp_path,
        "2026-12-03",
        "Telekom",
        [_kombi(True, ["256 GB"], geraet="iPhone 18 Pro", heute_eur=1449)],
        url,
    )
    _lauf(
        tmp_path,
        "2026-12-04",
        "Telekom",
        [
            _kombi(True, ["256 GB"], geraet="iPhone 18 Pro", heute_eur=1399),
            _kombi(False, ["512 GB"], geraet="iPhone 18 Pro", heute_eur=1),
        ],
        url,
    )
    v = gm.aufbereiten(tmp_path)
    assert v["stand"] == "2026-12-04"
    zeilen = v["geraete"][0]["zeilen"]
    assert [z["heute"] for z in zeilen] == [1399]
    a = v["anbieter"][0]
    assert (a["gemessen"], a["belegt"]) == (3, 2)


def test_alte_tage_ausserhalb_des_fensters_fallen_weg(tmp_path):
    url = "https://o2.test/geraet/s26"
    _lauf(tmp_path, "2026-10-01", "o2", [_kombi(True, ["a"], heute_eur=5)], url)
    v = gm.aufbereiten(tmp_path, heute=date(2026, 12, 4))
    assert not v["hat_daten"]


def test_geraete_mehrerer_anbieter_stehen_zusammen(tmp_path):
    _lauf(
        tmp_path,
        "2026-12-04",
        "Telekom",
        [_kombi(True, ["256 GB"], geraet="Apple iPhone 18 Pro", heute_eur=1449)],
        "https://telekom.test/a",
    )
    _lauf(
        tmp_path,
        "2026-12-04",
        "congstar",
        [_kombi(True, ["256 GB"], geraet="iPhone 18 Pro", heute_eur=1543)],
        "https://congstar.test/b",
    )
    v = gm.aufbereiten(tmp_path)
    assert len(v["geraete"]) == 1
    assert v["geraete"][0]["anbieter"] == ["Telekom", "congstar"]


def test_leerer_oder_fehlender_ordner_hat_keine_daten(tmp_path):
    assert not gm.aufbereiten(tmp_path / "fehlt")["hat_daten"]


def test_gesamtkosten_mit_monatspreis_fuer_geraet_und_tarif_zusammen():
    w = {
        "heute_eur": 1,
        "anschluss_eur": 0,
        "monat_gesamt_eur": 52.99,
        "laufzeit_monate": 36,
    }
    assert gm.gesamtkosten(w) == round(1 + 52.99 * 36, 2)


def test_zitat_aus_mehreren_stellen_ist_belegt():
    from telco_radar.collect.eine_methode import zitat_belegt

    seite = (
        "Zahlungsoptionen 55,50 € mtl. x 24 +299 € Anzahlung Gesamtpreis "
        "EINMALIGE ZAHLUNG 338,95 € inkl. Bereitstellung 39,95 € "
        "GESAMTPREIS MONATLICH 95,45 € Monatlich"
    )
    zitat = "55,50 € mtl. x 24 +299 € Anzahlung EINMALIGE ZAHLUNG 338,95 €"
    assert zitat_belegt(zitat, seite)
    assert not zitat_belegt("Rate 19,00 € mtl. x 36", seite)
    assert not zitat_belegt("", seite)
