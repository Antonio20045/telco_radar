"""Der Index der Seite: jede Preiszeile bekommt ihr eigenes Bild (22.11.2026).

Vorher zeigte höchstens eine Zeile je (Gerät, Anbieter) ihr Bild; bei gleich teuren
Positionen keine. Jetzt gilt die Kennung der ``beleg_id`` im Dateinamen des Bilds: eine
Zeile bekommt genau das Bild ihrer eigenen Messung, nie das einer anderen. Vodafone
misst der Adapter; die Klick-Messung ist als ``gebunden`` an die Adapterzeile gebunden
(``klick_beleg_bindung``), nur dann zeigt sie ihr Bild. Feste Daten, ohne Netz und ohne
Uhr (CLAUDE.md Regel 7).
"""

from __future__ import annotations

from datetime import date

import pytest
import test_beleg_position as pos
from bestand_pfad import lese_wurzel

from telco_radar.analyze import beleg_position as grund
from telco_radar.analyze.klick_beleg_bindung import ABWEICHEND, GEBUNDEN
from telco_radar.beleg_manifest import bild_url
from telco_radar.beleg_regeln import KENNUNG_LAENGE, dateiname
from telco_radar.geraete_config import lade_katalog
from telco_radar.report import geraete_zeilenbelege as zeilen
from telco_radar.report import geraete_zeilenindex as indexbau

TAG = pos.TAG
HEUTE = pos.HEUTE
MODELL = pos.MODELL
SKU = "apple-iphone-17-pro-256gb-ohne-farbe"
FARBE = "apple-iphone-17-pro-256gb-orange"


def beleg(n: int) -> str:
    return f"{n:016x}" + "0" * 48


def bild(anbieter_id: str, n: int, tag: date = TAG, **extra) -> dict:
    """Ein Eintrag wie ``geraete_belege.sortiert_je_preis`` ihn liefert."""
    name = dateiname(MODELL, anbieter_id, tag).removesuffix(".webp")
    datei = f"{name}__preis__{beleg(n)[:KENNUNG_LAENGE]}.webp"
    return {
        "datum": tag.isoformat(),
        "gross": False,
        "url": bild_url(f"belege-{tag.isoformat()}", datei),
        **extra,
    }


def karte(satz: dict) -> dict:
    """Die Felder der Preiszeile, die ``passt`` prüft, aus einem Bestandssatz."""
    return {
        "beleg_id": satz["beleg_id"],
        "modell_id": MODELL,
        "anbieter": satz["anbieter"],
        "sku_id": satz["sku_id"],
        "tarif": satz["tarif_name"],
        "tarif_id": satz["tarif_id"],
        "raten_laufzeit": satz["laufzeit_monate"],
    }


@pytest.fixture(scope="module")
def katalog():
    return lade_katalog(lese_wurzel())


def telekom(tarif: str, rate: float, n: int, **extra) -> dict:
    return {
        **pos._satz("Telekom", tarif, f"tk:{tarif}", 24, rate, beleg(n)),
        **extra,
    }


def test_jede_zeile_des_paares_bekommt_ihr_eigenes_bild(katalog):
    """Drei Telekom-Tarife; M und L gleich teuer (der Fall, der vorher gar kein Bild
    bekam). Jede Zeile bekommt das Bild ihrer Kennung und kein anderes."""
    s1 = telekom("S", 10.0, 1)
    s2 = telekom("M", 20.0, 2)
    s3 = telekom("L", 20.0, 3)
    bilder = {(MODELL, "telekom"): [bild("telekom", n) for n in (1, 2, 3)]}
    index, gruende = indexbau.baue_index([s1, s2, s3], bilder, katalog)
    fuer = zeilen.zeilenbeleg_fuer(index)
    urls = {n: fuer(karte(s))["url"] for n, s in ((1, s1), (2, s2), (3, s3))}
    assert len(set(urls.values())) == 3
    for n, url in urls.items():
        assert url.endswith(f"__preis__{beleg(n)[:KENNUNG_LAENGE]}.webp")
    assert gruende == {}


def test_eine_zeile_ohne_ihr_bild_bekommt_keins_auch_nicht_ein_fremdes(katalog):
    s1 = telekom("S", 10.0, 1)
    s2 = telekom("M", 20.0, 2)
    bilder = {(MODELL, "telekom"): [bild("telekom", 1)]}
    index, _ = indexbau.baue_index([s1, s2], bilder, katalog)
    fuer = zeilen.zeilenbeleg_fuer(index)
    assert fuer(karte(s1)) is not None
    assert fuer(karte(s2)) is None


def test_gegenprobe_abweichender_tarif_oder_laufzeit_bekommt_das_bild_nicht(katalog):
    """Dieselbe ``beleg_id``, aber anderer Tarif, andere Raten oder andere SKU auf der
    Zeile: kein Bild (``passt``)."""
    s1 = telekom("S", 10.0, 1)
    bilder = {(MODELL, "telekom"): [bild("telekom", 1)]}
    index, _ = indexbau.baue_index([s1], bilder, katalog)
    fuer = zeilen.zeilenbeleg_fuer(index)
    assert fuer(karte(s1)) is not None
    assert fuer({**karte(s1), "tarif": "Anderer Tarif"}) is None
    assert fuer({**karte(s1), "tarif_id": "tk:anders"}) is None
    assert fuer({**karte(s1), "raten_laufzeit": 36}) is None
    assert fuer({**karte(s1), "sku_id": FARBE}) is None


def test_ein_bild_mit_der_kennung_einer_anderen_messung_zaehlt_nicht(katalog):
    """Die Zeile hat ihre ``beleg_id`` 1; das Paar hat nur das Bild der Messung 9. Der
    Grund sagt, was stimmt: die Messung hat kein Bild (nicht „Bild einer fremden
    Messung“, das heißt nur ein Bild mit falschem Ausschnitt oder Namen)."""
    s1 = telekom("S", 10.0, 1)
    bilder = {(MODELL, "telekom"): [bild("telekom", 9)]}
    index, gruende = indexbau.baue_index([s1], bilder, katalog)
    assert zeilen.zeilenbeleg_fuer(index)(karte(s1)) is None
    assert gruende[(MODELL, "telekom")][0] == zeilen.GRUND_BILD_FEHLT


def test_die_folge_gehoert_nur_zur_position_mit_dieser_kennung(katalog):
    s1 = telekom("S", 10.0, 1)
    s2 = telekom("M", 20.0, 2)
    folge = [{"url": bild("telekom", 1)["url"], "schritt": "preis", "text": ""}]
    bilder = {
        (MODELL, "telekom"): [
            bild("telekom", 1, bildfolge=folge),
            bild("telekom", 2),
        ]
    }
    index, _ = indexbau.baue_index([s1, s2], bilder, katalog)
    fuer = zeilen.zeilenbeleg_fuer(index)
    assert fuer(karte(s1))["bildfolge"] and fuer(karte(s2))["bildfolge"] == []


def vodafone(sku: str, n: int, status: str, tarif: str = "Mobil XS") -> dict:
    """Eine Adapterzeile: keine ``quelle_art``, ``beleg_id`` der gebundenen Messung."""
    satz = pos._satz("Vodafone", tarif, "vodafone:xs", 36, 33.5, beleg(n), sku=sku)
    return {**satz, "quelle_art": None, "beleg_status": status}


def test_gebundene_adapterzeile_zeigt_das_bild_der_klick_messung(katalog):
    """Vodafone-Zeilen haben keine ``quelle_art``; vorher sprang ``baue_index`` über sie
    und die Seite sagte „keine Klick-Messungen“. Beide Farben derselben Messung zeigen
    das Bild, weil der Preis farbunabhängig gebunden ist."""
    a = vodafone(SKU, 5, GEBUNDEN)
    b = vodafone(FARBE, 5, GEBUNDEN)
    bilder = {(MODELL, "vodafone"): [bild("vodafone", 5)]}
    index, gruende = indexbau.baue_index([a, b], bilder, katalog)
    fuer = zeilen.zeilenbeleg_fuer(index)
    assert fuer(karte(a))["url"] == fuer(karte(b))["url"]
    assert gruende == {}


def test_abweichende_klick_messung_zeigt_kein_bild_und_nennt_die_abweichung(katalog):
    """Fail-closed: weicht die Klick-Messung vom Adapterpreis ab, ist sie nicht
    gebunden; die Seite sagt es, statt „keine Klick-Messungen“ zu behaupten."""
    a = vodafone(SKU, 5, ABWEICHEND)
    bilder = {(MODELL, "vodafone"): [bild("vodafone", 5)]}
    index, gruende = indexbau.baue_index([a], bilder, katalog)
    assert zeilen.zeilenbeleg_fuer(index)(karte(a)) is None
    assert gruende[(MODELL, "vodafone")] == (grund.GRUND_ABWEICHUNG, HEUTE)
    satz = zeilen.grund_satz(grund.GRUND_ABWEICHUNG, HEUTE)
    assert "weicht" in satz and "Klick-Messungen vor" not in satz


def test_adapterzeile_mit_beleg_id_ohne_bindung_bekommt_nie_ein_bild(katalog):
    """Eine ``beleg_id`` allein (kein Status ``gebunden``) beweist nichts."""
    a = vodafone(SKU, 5, "")
    bilder = {(MODELL, "vodafone"): [bild("vodafone", 5)]}
    index, _ = indexbau.baue_index([a], bilder, katalog)
    assert zeilen.zeilenbeleg_fuer(index)(karte(a)) is None


def test_keine_klick_messungen_sagt_die_seite_nur_wenn_es_keine_gibt(katalog):
    """Ein Bild mit Kennung (eine Klick-Messung gab es) ohne jede Zeile im Bestand
    heißt „keiner Preiszeile zuzuordnen“, nie „keine Klick-Messungen“."""
    bilder = {(MODELL, "vodafone"): [bild("vodafone", 5)]}
    index, gruende = indexbau.baue_index([], bilder, katalog)
    assert index == {}
    text = zeilen.grund_satz(*gruende[(MODELL, "vodafone")])
    assert "keine Klick-Messungen" not in text
    assert "Screenshot" in text


def test_ein_altes_bild_ohne_kennung_gilt_weiter_nach_der_regel_des_billigsten(katalog):
    """Alter Bestand (Dateiname ohne Kennung) bleibt lesbar wie bisher: Bild und
    billigste eindeutige Position."""
    s1 = telekom("S", 10.0, 1)
    s2 = telekom("M", 20.0, 2)
    alt = {
        "datum": HEUTE,
        "gross": False,
        "url": bild_url(f"belege-{HEUTE}", dateiname(MODELL, "telekom", TAG)),
    }
    index, _ = indexbau.baue_index([s1, s2], {(MODELL, "telekom"): [alt]}, katalog)
    fuer = zeilen.zeilenbeleg_fuer(index)
    assert fuer(karte(s1)) is not None
    assert fuer(karte(s2)) is None


def test_bild_einer_anderen_farbe_wird_an_der_zeile_genannt(katalog):
    """Die Klick-Messung liest keine Farbe (``…-ohne-farbe``): eine gebundene Zeile mit
    Farbe sagt kurz, dass das Bild die Farbe nicht zeigt, aber denselben Preis."""
    farbig = vodafone(FARBE, 5, GEBUNDEN)
    neutral = vodafone(SKU, 5, GEBUNDEN)
    bilder = {(MODELL, "vodafone"): [bild("vodafone", 5)]}
    index, _ = indexbau.baue_index([farbig, neutral], bilder, katalog)
    fuer = zeilen.zeilenbeleg_fuer(index)
    assert fuer(karte(farbig))["hinweis"] == "Bild: Farbe nicht erfasst, gleicher Preis"
    assert fuer(karte(neutral))["hinweis"] == ""


def test_eine_klick_zeile_traegt_keinen_farbhinweis(katalog):
    s1 = telekom("S", 10.0, 1, sku_id=FARBE)
    bilder = {(MODELL, "telekom"): [bild("telekom", 1)]}
    index, _ = indexbau.baue_index([s1], bilder, katalog)
    assert zeilen.zeilenbeleg_fuer(index)(karte(s1))["hinweis"] == ""


def test_die_abnahme_zaehlt_abweichende_zeilen_nicht_als_beleg():
    """``abweichend`` hat eine ``beleg_id``, aber kein Bild: sie zählt nicht mit."""
    from telco_radar.analyze import geraete_abnahme

    zeilen_der_abnahme = [
        ({"beleg_id": beleg(1), "beleg_status": GEBUNDEN}, None),
        ({"beleg_id": beleg(2), "beleg_status": ABWEICHEND}, None),
    ]
    punkt = geraete_abnahme._woertlich(zeilen_der_abnahme)
    assert "1 Bündel mit beleg_id" in punkt.grund
