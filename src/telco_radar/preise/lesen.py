"""Was alle Leser der Gerätepreise gemeinsam brauchen.

Der gebremste Weg zum Shop (robots.txt, Besuchszeit, Abstand) und der Weg von
einer gelesenen Zeile über die Rechnung in die Tabelle. Was nur ein Shop hat,
steht in dessen Modul.
"""

from __future__ import annotations

import csv
import json
import logging
import os
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import yaml

from telco_radar.geraete_abruf import hole_fabrik, hole_fuer_anbieter
from telco_radar.geraete_model import device_id, sku_id
from telco_radar.tarif_model import buendelphasen_aus
from telco_radar.tco_kosten import kosten_ueber
from telco_radar.tco_model import Buendel, aktionen_aus

log = logging.getLogger(__name__)

ROOT = Path(__file__).resolve().parents[3]
TEILE = ROOT / "outputs" / "poc-daten" / "teile"
"""Je Anbieter eine Tabelle (`<anbieter>.csv`) und ein Bericht (`.json`)."""
HEUTE = os.environ.get("MESSTAG") or datetime.now(UTC).strftime("%Y-%m-%d")
"""`tageslauf` gibt den Tag vor: Ein Lauf über Mitternacht hat nur einen."""

SPALTEN = [
    "anbieter",
    "geraet",
    "speicher_gb",
    "farbe",
    "sku_id",
    "tarif_name",
    "tarif_id",
    "netz",
    "kundengruppe",
    "zahlweise",
    "laufzeit_monate",
    "tarif_bindung_monate",
    "tarif_monatlich",
    "tarif_listenpreis",
    "tarif_phasen",
    "geraet_zuzahlung",
    "geraet_monatsrate",
    "anschlusspreis",
    "gesamtkosten_eur",
    "zeitraum_monate",
    "monatlich_schnitt_eur",
    "luecke",
    "aktionen",
    "quelle_url",
    "abgerufen_am",
]


class Lauf:
    """Was ein Leser außer den Preisen festhält.

    `ausgaenge` nennt, was er heute nicht lesen konnte (`fehler`, `blockiert`,
    `keine_zeilen`) oder was der Shop nicht mehr anbietet (`kein_angebot`); danach
    entscheidet `abgleich`, was stehen bleibt."""

    def __init__(self, name: str = "") -> None:
        self.name = name
        self.abrufe = 0
        self.luecken: dict[str, int] = {}
        self.fehler: list[str] = []
        self.ausgaenge: list[dict] = []

    def ausgang(self, art: str, grund: str, **wofuer: Any) -> None:
        """Hält fest, warum etwas fehlt; `wofuer` grenzt es ein (Gerät, Tarif …)."""
        self.ausgaenge.append({**wofuer, "ausgang": art, "grund": grund})

    def luecke(self, grund: str) -> None:
        """Zählt den Grund; eine Zeile ohne Lücke hat keinen."""
        if grund:
            self.luecken[grund] = self.luecken.get(grund, 0) + 1


def lege_ab(
    stamm: str,
    zeilen: list[dict],
    lauf: Lauf,
    *,
    soll: int,
    gelesen: int,
    spalten: list[str] = SPALTEN,
) -> None:
    """Schreibt die Tabelle und den Bericht eines Anbieters.

    `soll` sind die Geräte, die der Shop nennt, `gelesen` die davon lesbaren."""
    with (TEILE / f"{stamm}.csv").open("w", newline="", encoding="utf-8") as f:
        schreiber = csv.DictWriter(f, fieldnames=spalten)
        schreiber.writeheader()
        schreiber.writerows(zeilen)
    bericht = {
        "modelle_soll": soll,
        "modelle_gelesen": gelesen,
        "luecken": lauf.luecken,
        "fehler": lauf.fehler,
        "ausgaenge": lauf.ausgaenge,
    }
    with (TEILE / f"{stamm}.json").open("w", encoding="utf-8") as f:
        json.dump(bericht, f, ensure_ascii=False, indent=2)
    print(
        f"{stamm}: {gelesen} von {soll} Geräten gelesen, {len(zeilen)} Zeilen, "
        f"{lauf.abrufe} Abrufe",
        flush=True,
    )
    for fehler in lauf.fehler:
        print(f"  Fehler: {fehler}", flush=True)


def lade_quellen() -> dict[str, dict]:
    """Die Shops aus `config/geraete_quellen.yaml` nach Namen."""
    with open(ROOT / "config" / "geraete_quellen.yaml", encoding="utf-8") as f:
        return {a["name"]: a for a in yaml.safe_load(f)["anbieter"]}


def lade_http_cfg() -> dict:
    """Kennung und Wartezeiten aus `config/settings.yaml`."""
    with open(ROOT / "config" / "settings.yaml", encoding="utf-8") as f:
        return yaml.safe_load(f).get("http", {})


def uhr() -> datetime:
    """Jetzt, für die Besuchszeiten der Shops."""
    return datetime.now(UTC)


def gebremstes_loch(http_cfg: dict, quelle: dict, lauf: Lauf) -> Callable[..., Any]:
    """Abrufweg mit robots.txt, Besuchszeit und Abstand; `lauf` zählt die Abrufe."""
    roh = hole_fabrik(http_cfg)

    def zaehlend(url: str, **kwargs: Any) -> Any:
        lauf.abrufe += 1
        return roh(url, **kwargs)

    anbieter = SimpleNamespace(
        user_agent=(quelle.get("user_agent") or "").strip(),
        rate_limit_sekunden=float(quelle.get("rate_limit_sekunden") or 0.0),
    )
    return hole_fuer_anbieter(zaehlend, anbieter, uhr)


def buendel_aus_zeile(anbieter: str, zeile: dict, geraet: str) -> Buendel | None:
    """Eine gelesene Zeile als Bündel für die Rechnung; None, wenn sie keines ist.

    `geraet` trägt den Hersteller vorn („Apple iPhone 17“)."""
    if not geraet:
        log.warning("Zeile ohne Gerätename verworfen (%s)", anbieter)
        return None
    try:
        return Buendel(
            sku_id=sku_id(
                device_id(geraet.split()[0], geraet),
                zeile.get("speicher_gb"),
                zeile.get("farbe") or None,
            ),
            anbieter=anbieter,
            tarif_name=str(zeile.get("tarif_name") or "").strip(),
            tarif_id=str(zeile.get("tarif_slug") or zeile.get("tarif_id") or ""),
            tarif_monatlich=zeile.get("tarif_monatlich"),
            tarif_listenpreis=zeile.get("tarif_listenpreis"),
            tarif_bindung_monate=zeile.get("tarif_bindung_monate"),
            geraet_zuzahlung=zeile.get("geraet_zuzahlung"),
            geraet_monatsrate=zeile.get("geraet_monatsrate"),
            laufzeit_monate=zeile.get("laufzeit_monate"),
            nachraten_monate=zeile.get("nachraten_monate"),
            nachrate=zeile.get("nachrate"),
            anschlusspreis=zeile.get("anschlusspreis"),
            aktionen=aktionen_aus(zeile.get("aktionen")),
            quelle_url=str(zeile.get("url") or ""),
            abgerufen_am=HEUTE,
            herleitung=str(zeile.get("quelle") or ""),
            tarif_phasen=buendelphasen_aus(zeile.get("tarif_phasen")),
            kundengruppe=zeile.get("kundengruppe"),
        )
    except (ValueError, TypeError) as exc:
        log.warning("Zeile verworfen (%s, %s): %s", anbieter, geraet, exc)
        return None


def tabellenzeile(buendel: Buendel, geraet: str, **eigene: Any) -> dict:
    """Die Zeile der Tabelle samt Gesamtkosten und Lücken.

    `eigene` sind Spalten, die nur dieser Shop füllt."""
    kosten = kosten_ueber(buendel)
    return {
        "anbieter": buendel.anbieter,
        "geraet": geraet,
        "speicher_gb": speicher_aus_sku(buendel.sku_id),
        "farbe": farbe_aus_sku(buendel.sku_id),
        "sku_id": buendel.sku_id,
        "tarif_name": buendel.tarif_name,
        "tarif_id": buendel.tarif_id,
        "netz": "",
        "kundengruppe": buendel.kundengruppe or "Standard",
        "zahlweise": zahlweise(buendel),
        "laufzeit_monate": buendel.laufzeit_monate,
        "tarif_bindung_monate": buendel.tarif_bindung_monate,
        "tarif_monatlich": buendel.tarif_monatlich,
        "tarif_listenpreis": buendel.tarif_listenpreis,
        "tarif_phasen": phasen_text(buendel),
        "geraet_zuzahlung": buendel.geraet_zuzahlung,
        "geraet_monatsrate": buendel.geraet_monatsrate,
        "anschlusspreis": buendel.anschlusspreis,
        "gesamtkosten_eur": kosten.gesamt,
        "zeitraum_monate": kosten.monate,
        "monatlich_schnitt_eur": kosten.monatlich,
        "luecke": "; ".join(kosten.luecken),
        "aktionen": aktionen_text(buendel),
        "quelle_url": buendel.quelle_url,
        "abgerufen_am": HEUTE,
        **eigene,
    }


def zahlweise(buendel: Buendel) -> str:
    """Wie der Shop das Gerät bezahlen lässt, als Text der Tabelle."""
    if buendel.geraet_monatsrate is not None:
        return f"Raten {buendel.laufzeit_monate} Monate"
    if buendel.laufzeit_monate is None:
        return "Einmalzahlung mit Tarif"
    # FamilyCard: Das Gerät steckt im Tarifpreis, der Shop nennt keine Rate.
    return "Geraet im Tarifpreis"


def phasen_text(buendel: Buendel) -> str:
    """Die Preisphasen des Tarifs: „Monat 1-24: 29.99; …“."""
    teile = []
    for p in buendel.tarif_phasen or []:
        ende = p.bis_monat if p.bis_monat is not None else "offen"
        teile.append(f"Monat {p.von_monat}-{ende}: {p.betrag:.2f}")
    return "; ".join(teile)


def aktionen_text(buendel: Buendel) -> str:
    """Die Aktionen als Text, wie `report.geraete_tabelle` sie liest."""
    teile = []
    for a in buendel.aktionen or []:
        betrag = f"{a.betrag:.2f} EUR" if a.betrag is not None else "ohne Betrag"
        drin = "ja" if a.eingerechnet else "nein"
        teile.append(f"{a.art} ({betrag}, eingerechnet: {drin}): {a.bedingung}")
    return " | ".join(teile)


def speicher_aus_sku(sku: str) -> str:
    """Der Speicher in GB, leer bei Geräten ohne Speicher."""
    for teil in (sku or "").split("-"):
        if teil.endswith("gb"):
            return teil[:-2]
    return ""


def farbe_aus_sku(sku: str) -> str:
    """Die Farbe steht hinter dem Speicher, bei Uhren hinter „ohne-speicher“."""
    teile = (sku or "").split("-")
    for i, teil in enumerate(teile):
        if teil.endswith("gb"):
            return "-".join(teile[i + 1 :])
    _, _, farbe = (sku or "").partition("-ohne-speicher-")
    return "" if farbe == "ohne-farbe" else farbe
