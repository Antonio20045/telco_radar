"""Von der Preis-Tabelle zur Geräteseite: Tests schreiben ihre Tabelle selbst."""

from __future__ import annotations

import csv
import json
from pathlib import Path

import yaml
from bs4 import BeautifulSoup
from tarifleiter_testbestand import leiter_saetze

from telco_radar.geraete_config import lade_katalog, lade_quellen
from telco_radar.report import geraete_view
from telco_radar.report.html import render_site

HEUTE = "2027-01-02"
KATALOG = [
    {"hersteller": "Apple", "modell": "iPhone 17", "speicher": [256]},
    {
        "hersteller": "Fairphone",
        "modell": "6+",
        "aliase": ["Fairphone (Gen. 6+)"],
        "speicher": [256],
    },
]


def raten(geraet="iPhone 17", anbieter="Vodafone", tarif="Mobil 40 GB", **werte):
    """Zeile mit 24 Raten. Tarife ab 21 GB liegen in Stufe M, ab 61 GB in Stufe L."""
    sku = f"{geraet} 256gb schwarz".lower().replace(" ", "-")
    return {
        "anbieter": anbieter,
        "geraet": geraet,
        "speicher_gb": 256,
        "farbe": "schwarz",
        "sku_id": sku,
        "tarif_name": tarif,
        "tarif_id": f"{anbieter}-{tarif}".lower().replace(" ", "-"),
        "kundengruppe": "Standard",
        "zahlweise": "Raten 24 Monate",
        "laufzeit_monate": 24,
        "tarif_monatlich": 30,
        "geraet_zuzahlung": 0,
        "geraet_monatsrate": 20,
        "anschlusspreis": 0,
        "zeitraum_monate": 24,
        "quelle_url": "https://example.de/angebot",
        "abgerufen_am": HEUTE,
    } | werte


def einmal(geraet="iPhone 17", anbieter="Telekom", *, preis, gesamt, **werte):
    """Zeile, bei der das Gerät sofort bezahlt wird (Tarif 30 € im Monat)."""
    return raten(geraet, anbieter) | {
        "zahlweise": "Einmalzahlung mit Tarif",
        "laufzeit_monate": "",
        "geraet_monatsrate": 0,
        "geraet_zuzahlung": preis,
        "gesamtkosten_eur": gesamt,
        **werte,
    }


def _wurzel(ordner: Path, zeilen: list[dict]) -> Path:
    for name, inhalt in (
        ("geraete_katalog", {"geraete": KATALOG}),
        ("geraete_quellen", {"anbieter": []}),
        ("farben", {"farben": {"schwarz": ["Schwarz"]}}),
    ):
        datei = ordner / "config" / f"{name}.yaml"
        datei.parent.mkdir(exist_ok=True)
        datei.write_text(yaml.safe_dump(inhalt), encoding="utf-8")
    state = ordner / "data" / "state"
    state.mkdir(parents=True)
    (state / "tarife.jsonl").write_text(
        "\n".join(map(json.dumps, leiter_saetze(HEUTE))), encoding="utf-8"
    )
    if zeilen:
        tabelle = ordner / "outputs" / "poc-daten" / "tabelle-alle.csv"
        tabelle.parent.mkdir(parents=True)
        spalten = list(dict.fromkeys(spalte for z in zeilen for spalte in z))
        with tabelle.open("w", newline="", encoding="utf-8") as datei:
            schreiber = csv.DictWriter(datei, spalten)
            schreiber.writeheader()
            schreiber.writerows(zeilen)
    return ordner


def ansicht(ordner: Path, zeilen: list[dict]) -> dict:
    """Die Daten, aus denen die Geräteseite gebaut wird."""
    wurzel = _wurzel(ordner, zeilen)
    return geraete_view.aufbereiten(
        wurzel / "data" / "state",
        lade_quellen(wurzel),
        lade_katalog(wurzel),
        heute=HEUTE,
    )


def seite(ordner: Path, zeilen: list[dict]) -> BeautifulSoup:
    """Die fertige Geräteseite."""
    wurzel = _wurzel(ordner, zeilen)
    berichte = wurzel / "data" / "reports"
    berichte.mkdir()
    bericht = {"date": HEUTE, "briefing_md": "", "stats": {}, "regions": []}
    (berichte / f"{HEUTE}.json").write_text(json.dumps(bericht), encoding="utf-8")
    render_site(wurzel / "site", berichte)
    html = (wurzel / "site" / "geraete.html").read_text(encoding="utf-8")
    return BeautifulSoup(html, "html.parser")


def karten(ansicht: dict) -> list[dict]:
    """Alle Angebote mit Ratenzahlung, ohne die Karten „kein Angebot“."""
    modelle = ansicht["tco"]["modelle"]
    return [k for m in modelle for k in m["karten"] if k.get("quelle_url")]
