"""Klickliste aus dem Katalog: kein Platz fällt heraus, die Rotation trägt das Budget.

Ein Platz (Gerät und Stufe) hat bei Telekom bis zu fünf Seiten, acht Plätze also bis zu
40. Eine Telekom-Seite braucht bis zu ``SEITENZEIT_S``, ein Matrix-Job hat rund
10.258 s: 40 Seiten passen nicht in einen Lauf, die Rotation des Tageslaufs
(``klicktageslauf``, Lesestand) liest die übrigen am nächsten Tag zuerst. Die Liste
darf dabei keinen Platz verlieren: ein Bündel, das drei Tage nicht gelesen wurde, ist
„veraltet“ und bleibt Quelle seiner Adresse (Prüfung PR 85, 10.11.2026; der Stand
2d15fe31 warf es weg, der Platz kam nie zurück). Nach ``QUELLE_HOECHSTALTER_TAGE``
nicht mehr: ein Gerät, das der Anbieter nicht mehr führt, bliebe sonst ewig.

Die Tage laufen mit dem echten ``leite_ab`` und dem echten ``fahre``; Uhr und Crawler
sind Attrappen, die Alterung der Bündel ist die der Prüfstelle (Regel 16,
``FRISCHEGRENZE_TAGE``). Kein Browser, kein Netz.
"""

from __future__ import annotations

import json
import shutil
from datetime import date, timedelta
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import pytest
import yaml

from telco_radar.collect.geraete.klickliste_auto import (
    HOECHSTE_SEITEN_JE_ANBIETER,
    leite_ab,
)
from telco_radar.geraete_config import lade_katalog

WURZEL = Path(__file__).resolve().parents[1]
TAGESDATEI = Path("config") / "klick_tageslauf.yaml"
TARIFE = ("MF_17779", "MF_17785", "MF_17791", "MF_17797", "MF_17803")
SEITE = (
    "https://www.telekom.de/shop/geraet/samsung/{n}/x-256-gb?tariffId={t}"
    "&categoryId=smartphones&forwardTradeInApplied=false"
)
O2_SEITE = (
    "https://www.o2online.de/e-shop/samsung/{n}-256gb-x-details"
    "?ohne-tarif=nein&zielgruppe=privatkunden&ratenzahlung=24&tarif=o2-mobile-m"
)
GERAETE = (
    "samsung-galaxy-s26",
    "samsung-galaxy-s26-plus",
    "samsung-galaxy-s26-ultra",
    "samsung-galaxy-s26-fe",
    "samsung-galaxy-s25",
    "samsung-galaxy-s25-plus",
    "samsung-galaxy-s25-ultra",
    "samsung-galaxy-s25-fe",
    "samsung-galaxy-s24",
    "samsung-galaxy-s24-ultra",
)
ALLE_SEITEN = HOECHSTE_SEITEN_JE_ANBIETER * len(TARIFE)
TAG0 = date(2026, 11, 1)


@pytest.fixture
def wurzel(tmp_path: Path) -> Path:
    (tmp_path / "config").mkdir()
    for name in ("geraete_quellen.yaml", "geraete_katalog.yaml"):
        shutil.copy(WURZEL / "config" / name, tmp_path / "config" / name)
    hand = {
        "anbieter": [
            {
                "schluessel": "telekom",
                "name": "Telekom",
                "seiten": [
                    {
                        "geraet": "samsung-galaxy-s26",
                        "speicher_gb": 256,
                        "url": SEITE.format(n="samsung-galaxy-s26", t=TARIFE[2]),
                    }
                ],
            }
        ]
    }
    (tmp_path / TAGESDATEI).write_text(yaml.safe_dump(hand), encoding="utf-8")
    return tmp_path


def _buendel(
    n: str, tarif: str, messung: date, anbieter="Telekom", pruefung="gueltig"
) -> dict:
    return {
        "anbieter": anbieter,
        "sku_id": f"{n}-256gb-x",
        "quelle_url": SEITE.format(n=n, t=tarif)
        if anbieter == "Telekom"
        else O2_SEITE.format(n=n),
        "quelle_art": "klick",
        "pruefung": pruefung,
        "abgerufen_am": messung.isoformat(),
    }


def _bestand(wurzel: Path, buendel: list[dict]) -> None:
    pfad = wurzel / "data" / "state" / "geraete_tco.json"
    pfad.parent.mkdir(parents=True, exist_ok=True)
    pfad.write_text(json.dumps({"buendel": buendel}), encoding="utf-8")


def _alle_plaetze(messung: date) -> list[dict]:
    """Zehn Geräte mit je fünf Tarifen: mehr als die Platzgrenze von acht."""
    assert len(GERAETE) > HOECHSTE_SEITEN_JE_ANBIETER
    return [_buendel(n, tarif, messung) for n in GERAETE for tarif in TARIFE]


def _tarif(url: str) -> str:
    return parse_qs(urlsplit(url).query)["tariffId"][0]


def test_veraltetes_buendel_bleibt_quelle_der_adresse(wurzel):
    """Der Stand 2d15fe31 warf jedes Bündel „veraltet“ weg: kein Platz, keine Seite."""
    bestand = _alle_plaetze(TAG0 - timedelta(days=10))
    for eintrag in bestand:
        eintrag["pruefung"] = "veraltet 16"
    _bestand(wurzel, bestand)

    seiten = leite_ab(wurzel, lade_katalog(wurzel), set())

    assert len(seiten) == ALLE_SEITEN
    assert {_tarif(s.url) for s in seiten} == set(TARIFE)


def test_gegenprobe_sehr_altes_buendel_ist_keine_quelle_mehr(wurzel):
    """Ein Gerät, das der Anbieter nicht mehr führt, bleibt nicht ewig in der Liste:
    ein veraltetes Bündel zählt nur ``QUELLE_HOECHSTALTER_TAGE`` Tage hinter dem
    jüngsten des Bestands (1&1 iPhone 15, 32 Tage, bleibt draußen)."""
    from telco_radar.collect.geraete.klickliste_auto import QUELLE_HOECHSTALTER_TAGE

    jung = TAG0
    grenze = jung - timedelta(days=QUELLE_HOECHSTALTER_TAGE)
    bestand = [_buendel(GERAETE[0], TARIFE[0], jung)]
    bestand += [
        _buendel(GERAETE[1], TARIFE[0], grenze, pruefung="veraltet 16"),
        _buendel(
            GERAETE[2], TARIFE[0], grenze - timedelta(days=1), "Telekom", "veraltet 16"
        ),
    ]
    ohne_datum = _buendel(GERAETE[3], TARIFE[0], jung, pruefung="veraltet 16")
    del ohne_datum["abgerufen_am"]
    _bestand(wurzel, [*bestand, ohne_datum])

    seiten = leite_ab(wurzel, lade_katalog(wurzel), set())

    assert {s.geraet for s in seiten} == {GERAETE[0], GERAETE[1]}


def test_frisches_buendel_geht_vor_dem_veralteten_derselben_stelle(wurzel):
    """Nennt ein veraltetes Bündel eine andere Adresse für denselben Platz als ein
    frisches, gilt die frische (o2 Galaxy S25 Ultra: andere Farbe)."""
    alt = O2_SEITE.format(n="samsung-galaxy-s25-ultra").replace(
        "x-details", "alt-details"
    )
    neu = O2_SEITE.format(n="samsung-galaxy-s25-ultra")
    veraltet = _buendel("samsung-galaxy-s25-ultra", "", TAG0, "o2", "veraltet 16")
    veraltet["quelle_url"] = alt
    frisch = _buendel("samsung-galaxy-s25-ultra", "", TAG0, "o2")
    frisch["quelle_url"] = neu
    _bestand(wurzel, [veraltet, frisch])

    seiten = leite_ab(wurzel, lade_katalog(wurzel), set())

    assert [s.url for s in seiten] == [neu]


def test_gegenprobe_andere_anbieter_haben_keine_seitengrenze(wurzel):
    """Ohne Tarifparameter ist eine Seite ein Platz: acht Plätze bleiben acht Seiten,
    auch mit veralteten Bündeln."""
    _bestand(
        wurzel,
        [_buendel(n, "", TAG0, anbieter="o2", pruefung="veraltet 16") for n in GERAETE],
    )

    seiten = leite_ab(wurzel, lade_katalog(wurzel), set())

    assert len(seiten) == HOECHSTE_SEITEN_JE_ANBIETER
    assert {s.anbieter for s in seiten} == {"o2"}


def test_kommentar_der_klickliste_nennt_plaetze_und_rotation():
    """Die Config sagte „höchstens 8 Seiten“; gemeint waren Plätze."""
    text = (WURZEL / TAGESDATEI).read_text(encoding="utf-8")
    kopf = text.split("anbieter:", 1)[0]

    assert "höchstens 8 Seiten" not in kopf
    assert "8 Plätzen" in kopf
    assert "keine Seitengrenze" in kopf
    assert "veraltetes Bündel" in kopf
