"""1&1 „36 + 12 Monate Flex“ an der Bündelzeile, im Export und im Rechenweg.

Der Bestand ist der der Laufzeit-Tests (iPhone 17 Pro 256 GB, Band XS) mit zwei
zusätzlichen 1&1-Bündeln in der 36er-Ansicht, beide mit 10,99 €-Tarif nach der Messung
vom 23.11.2026 und einem Gerät zu 864,– €:

  „36 Monate Fix“       Rate 24,– €: Bündel 34,99 €, 36 × 34,99 = 1.259,64 €
  „36 + 12 Monate Flex“ Rate 18,– €: Bündel 28,99 €, 36 × 28,99 = 1.043,64 €,
                        danach 12 × 18,– = 216,– €

Dazu Anschluss 39,90 €. Gerät vollständig bezahlt ist bei beiden 1.299,54 €; im Zeitraum
bezahlt Flex 1.083,54 € (1.043,64 + 39,90), Fix 1.299,54 €. Ein Vergleich über die
36 Monate allein stellte Flex 216,– € zu billig dar.
"""

from __future__ import annotations

import csv
import io
import json
import re

import pytest
import test_laufzeit_vergleich as lv
from test_laufzeit_vergleich import (
    GESTERN,
    HEUTE,
    SKU,
    SOLL,
    ansicht,
    bestand,
)

from telco_radar.report import geraete_export, geraete_rechenweg
from telco_radar.tco_model import buendel_id

TARIF = "All-Net-Flat S"


def _vertrag_36(rate: float, **flex) -> dict:
    flexion = bool(flex)
    return {
        "id": buendel_id(SKU, "1&1", TARIF, 36, flex.get("nachraten_monate")),
        "sku_id": SKU,
        "anbieter": "1&1",
        "tarif_name": TARIF,
        "tarif_id": "11:s",
        "tarif_id_guete": "hoch",
        "buendel_monatlich": round(rate + 10.99, 2),
        "geraet_zuzahlung": 0.0,
        "laufzeit_monate": 36,
        "anschlusspreis": 39.9,
        "zustand": "neu",
        "rabatte": [],
        "quelle_url": f"https://example.de/1und1/36{'-flex' if flexion else ''}",
        "abgerufen_am": HEUTE,
        "first_seen": GESTERN,
        "last_verified": HEUTE,
        **flex,
    }


FLEX = {"nachraten_monate": 12, "nachrate": 18.0}


@pytest.fixture(scope="module")
def g(tmp_path_factory):
    saetze = [*bestand(), _vertrag_36(24.0), _vertrag_36(18.0, **FLEX)]
    return ansicht(tmp_path_factory.mktemp("flex"), saetze)


def _eins_und_eins_36(g) -> dict[str, dict]:
    _modell, karten = lv._karten(g)
    return {
        ("flex" if k.get("nachraten") else "fix"): k
        for k in karten
        if k["anbieter"] == "1&1" and k["laufzeit"] == 36
    }


def test_fix_und_flex_sind_zwei_karten_mit_zwei_schluesseln(g):
    karten = _eins_und_eins_36(g)

    assert set(karten) == {"fix", "flex"}
    assert karten["fix"]["buendel_id"].endswith("--36m")
    assert karten["flex"]["buendel_id"].endswith("--36m-flex12")
    assert karten["flex"]["ratenmodell"] == "36 + 12 Monate Flex"
    assert karten["fix"]["ratenmodell"] is None


def test_karte_traegt_zeitraum_danach_und_vollstaendig_bezahlt_getrennt(g):
    flex, fix = _eins_und_eins_36(g)["flex"], _eins_und_eins_36(g)["fix"]

    assert flex["gesamt"] == fix["gesamt"] == 1299.54
    assert flex["im_zeitraum"] == 1083.54
    assert (flex["nachraten"], flex["nachrate"]) == (12, 18.0)
    assert flex["danach_geschuldet"] == 216.0
    assert flex["label"] == "Kosten über 36 Monate und 12 Raten danach"
    assert flex["zeitraum"] == "36 Monate und 12 Raten danach"
    assert fix["label"] == "Kosten über 36 Monate"
    assert (fix["nachraten"], fix["danach_geschuldet"], fix["im_zeitraum"]) == (
        None,
        None,
        None,
    )


def test_rechnung_der_zeile_nennt_die_nachraten_als_eigenen_term(g):
    flex = _eins_und_eins_36(g)["flex"]

    assert [(s["wort"], s["anzahl"], s["betrag"]) for s in flex["rechnung"]] == [
        ("Tarif mit Gerät", 36, 28.99),
        ("Raten danach", 12, 18.0),
        ("Anschluss", None, 39.9),
    ]
    summe = sum((s["anzahl"] or 1) * s["betrag"] for s in flex["rechnung"])
    assert round(summe, 2) == flex["gesamt"]


def test_delta_zu_vodafone_rechnet_mit_dem_vollstaendig_bezahlten_geraet(g):
    """Flex und Fix mit demselben Gerätepreis und Tarif liegen gleich weit unter
    Vodafone (gleiches Band, gleiche Laufzeit 36: 2.195,20 €). Ohne die Nachraten läge
    Flex um 216 € weiter vorn, also bei −1.111,66 € statt −895,66 €."""
    karten = _eins_und_eins_36(g)

    for karte in karten.values():
        assert karte["delta"]["referenz_gesamt"] == SOLL[36]["Vodafone"] == 2195.2
        assert karte["delta"]["betrag"] == round(1299.54 - 2195.2, 2) == -895.66
    assert round(karten["flex"]["im_zeitraum"] - 2195.2, 2) == -1111.66


def _export(g, tmp_path) -> list[dict]:
    info = geraete_export.schreibe_exporte(
        tmp_path, [], [], None, tco=g["tco"]["export"]
    )
    text = (tmp_path / info["tco"]["datei"]).read_text(encoding="utf-8-sig")
    return list(csv.DictReader(io.StringIO(text), delimiter=";"))


def test_export_hat_spalten_zahlweise_und_raten_danach_nur_mit_flex(g, tmp_path):
    zeilen = [
        z
        for z in _export(g, tmp_path)
        if z["Art"] == "Bündel"
        and z["Anbieter"] == "1&1"
        and z["Laufzeit Monate"] == "36"
    ]
    nach_weise = {z["Zahlweise"]: z for z in zeilen}

    assert set(nach_weise) == {"", "36 + 12 Monate Flex"}
    assert nach_weise["36 + 12 Monate Flex"]["Raten danach EUR"] == "216,00"
    assert nach_weise[""]["Raten danach EUR"] == ""
    for z in zeilen:
        assert z[geraete_export.SPALTE_UEBER_LAUFZEIT] == "1299,54"
    assert all(z["Zahlweise"] is not None for z in _export(g, tmp_path))


def test_export_ohne_flex_bleibt_wie_er_war(tmp_path):
    ohne = ansicht(tmp_path, bestand())
    (tmp_path / "x").mkdir()
    kopf = _export(ohne, tmp_path / "x")[0].keys()

    assert list(kopf) == geraete_export.SPALTEN_TCO


def _messung(rate_satz: dict) -> dict:
    stand = {k: rate_satz[k] for k in ("sku_id", "anbieter", "tarif_name")}
    satz = {**rate_satz, "datum": HEUTE}
    return {"satz": satz, "stand": stand}


def test_rechenweg_der_zeitreihe_zerlegt_wie_die_karte_und_geht_auf(g):
    flex = _vertrag_36(18.0, **FLEX)

    r = geraete_rechenweg._rechung(_messung(flex))

    assert [(p["label"], p["anzahl"], p["betrag"]) for p in r["posten"]] == [
        ("Gerätezuzahlung", None, 0.0),
        ("Anschlusspreis", None, 39.9),
        ("Bündelpreis (Tarif und Gerät zusammen)", 36, 1043.64),
        ("Raten danach", 12, 216.0),
    ]
    assert round(sum(p["betrag"] for p in r["posten"]), 2) == r["gesamt"] == 1299.54
    html = geraete_rechenweg._rechung_html("1&1", _messung(flex))
    assert (
        "12 × 18,00 €" in html and "Kosten über 36 Monate und 12 Raten danach" in html
    )
    assert json.dumps(r)


def _text(html: str) -> str:
    return " ".join(re.sub(r"<[^>]+>", " ", html or "").split())


def _zeilen(tmp_path_factory, danach: float | None) -> dict[str, str]:
    import telco_radar.report.html as seitenbau

    extra = {} if danach is None else {"tarif_danach": danach}
    saetze = [
        *bestand(),
        {**_vertrag_36(24.0), "tarif_bindung_monate": 24, **extra},
        {**_vertrag_36(18.0, **FLEX), "tarif_bindung_monate": 24, **extra},
    ]
    g = ansicht(tmp_path_factory.mktemp("zeilen"), saetze)
    modell = next(m for m in g["tco"]["modelle"] if m["id"] == lv.MODELL)
    html = (
        seitenbau._env()
        .get_template("geraete_buendel_fragment.html.j2")
        .render(modelle=[modell], vorgabe=lv.MODELL)
    )
    teile = [t for t in html.split("<details") if 'data-lz="36"' in t[:700]]
    eins = [_text(t) for t in teile if "1&amp;1" in t[:200] or "1&1" in t[:200]]
    return {
        "flex": next(t for t in eins if "36 + 12 Monate Flex" in t),
        "fix": next(t for t in eins if "36 + 12" not in t),
    }


def test_1und1_zeile_nennt_dauer_des_buendelbetrags_und_preis_danach(
    tmp_path_factory,
):
    """Der Bündelbetrag gilt für die Dauer der Raten (Preisleiste „1. - 36. Monat“),
    kein „ab Monat 25: nicht belegt“ neben der bestätigten 36-Monats-Zahl.
    „Anschließend“ nennt den Tarif allein; ohne gelesenen Preis steht „danach nicht
    belegt“."""
    mit = _zeilen(tmp_path_factory, 24.99)
    ohne = _zeilen(tmp_path_factory, None)

    assert (
        "Monat 1–36: 34,99 € (Tarif und Gerät) · danach 24,99 € Tarif laut Anbieter"
        in mit["fix"]
    )
    assert (
        "Monat 1–48: 28,99 € (Tarif und Gerät) · danach 24,99 € Tarif laut Anbieter"
        in mit["flex"]
    )
    assert "Monat 1–36: 34,99 € (Tarif und Gerät) · danach nicht belegt" in ohne["fix"]
    for zeile in (*mit.values(), *ohne.values()):
        assert "ab Monat 25" not in zeile


def test_flex_zeile_sagt_36_plus_12_und_nimmt_den_tarif_nach_der_laufzeit_heraus(
    tmp_path_factory,
):
    flex = _zeilen(tmp_path_factory, 24.99)["flex"]

    assert "die Monatsraten laufen 36 + 12" in flex
    assert (
        "danach zählt nur die Rate, der Tarif ist nach der Mindestlaufzeit kündbar"
        in flex
    )
    assert "Kosten über 36 Monate und 12 Raten danach 1.299,54 €" in flex
    assert (
        "Ø"
        not in flex.split("36 + 12 Monate Flex:")[0].split(
            "Kosten über 36 Monate und 12"
        )[-1]
    )


def test_siegersatz_nennt_flex_mit_den_raten_danach_ohne_durchschnitt(tmp_path_factory):
    """In 36 Monaten zahlt der Kunde 1.083,54 €, die Summe 1.299,54 € enthält die zwölf
    Raten danach. Der Satz trägt dieselbe Beschriftung wie die Karte und keinen Ø."""
    nur_flex = [*bestand(), _vertrag_36(18.0, **FLEX)]
    g = ansicht(tmp_path_factory.mktemp("flexsieger"), nur_flex)
    satz = _text(lv._paar(g, 36)["antwort_html"])

    assert "1&1 am günstigsten" in satz.replace("&amp;", "&")
    assert (
        "1.299,54 € Kosten über 36 Monate und 12 Raten danach (All-Net-Flat S" in satz
    )
    assert "Ø" not in satz


def test_siegersatz_ohne_flex_behaelt_den_durchschnitt(tmp_path_factory):
    g = ansicht(tmp_path_factory.mktemp("fix"), [*bestand(), _vertrag_36(24.0)])

    satz = _text(lv._paar(g, 36)["antwort_html"])

    assert "1.299,54 € Kosten über 36 Monate, Ø 36,10 €/Monat" in satz
