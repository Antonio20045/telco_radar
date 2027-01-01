"""Liest, was bei wem gemessen wird: ``config/lieferzeit_warenkorb.yaml``."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

import yaml


@dataclass(frozen=True)
class Produkt:
    """Ein Produkt in genau einer Variante, damit die Anbieter vergleichbar sind."""

    ref: str
    name: str
    variante: str = ""


@dataclass(frozen=True)
class Anbieter:
    """Was neben dem Versand bestimmt, ab wann ein Kunde lossurfen kann."""

    marke: str
    ident: str = ""
    getrennte_sendung: bool = False


@dataclass(frozen=True)
class Shopseite:
    """Die Seite, auf der ein Anbieter ein Produkt verkauft."""

    marke: str
    produkt_ref: str
    url: str


@dataclass(frozen=True)
class Warenkorb:
    """Alles, was gemessen wird; Produkte je ``ref``, Anbieter je Marke."""

    test_plz: str = ""
    produkte: dict[str, Produkt] = field(default_factory=dict)
    anbieter: dict[str, Anbieter] = field(default_factory=dict)
    seiten: list[Shopseite] = field(default_factory=list)


def lade_warenkorb(wurzel: Path) -> Warenkorb:
    """Der Warenkorb; ohne Datei ist er leer."""
    pfad = wurzel / "config/lieferzeit_warenkorb.yaml"
    if not pfad.exists():
        return Warenkorb()
    daten = yaml.safe_load(pfad.read_text("utf-8")) or {}
    korb = Warenkorb(test_plz=str(daten.get("test_plz") or ""))
    for p in daten.get("produkte") or []:
        if p.get("ref"):
            produkt = Produkt(p["ref"], p["name"], p.get("variante", ""))
            korb.produkte[produkt.ref] = produkt
    for a in daten.get("anbieter") or []:
        marke = a["marke"]
        korb.anbieter[marke] = Anbieter(
            marke, a.get("ident", ""), a.get("getrennte_sendung", False)
        )
        for s in a.get("seiten") or []:
            if s.get("url"):
                korb.seiten.append(Shopseite(marke, s["produkt"], s["url"]))
    return korb
