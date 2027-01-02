"""Welches Datenvolumen hat ein Tarif der Preis-Tabelle?

Die Seite vergleicht Anbieter nach Datenvolumen (`geraete_tco_band`). Die
Tabelle nennt nur Tarifname und Shop-ID. Das Volumen steht entweder im
Namen („Allnet Flat 50GB“, „O2 Mobile L mit 150 GB+“) oder im täglich
gelesenen Tarifbestand unter einem etwas anderen Namen („Mobil M“ heißt
dort „Vodafone Mobil M mit Smartphone“). Trifft keins von beiden
eindeutig, fehlt der Tarif hier, und seine Zeilen bleiben ohne Stufe.
"""

from __future__ import annotations

import re

from .geraete_tco_band import _zahl

_GB_IM_NAMEN = re.compile(r"(\d+(?:,\d+)?)\s*GB\b", re.I)
_UNBEGRENZT = re.compile(r"\bunlimited\b", re.I)
_KLAMMER = re.compile(r"\([^)]*\)")
_MIT_SMARTPHONE = "mit smartphone"
_ZUSAETZE = re.compile(r"\b(?:vodafone|5g|mit smartphone|mit gb\+)(?!\w)")


def _kern(name: str) -> str:
    """Der Tarifname ohne Marke, Zusätze und Trennzeichen."""
    ohne = _ZUSAETZE.sub(" ", _KLAMMER.sub(" ", name.lower()))
    return re.sub(r"[^a-z0-9]", "", ohne)


def _bestand(tarife: dict) -> dict[tuple[str, str], float]:
    """{(Anbieter, Kern des Namens): Volumen}. Das Volumen „mit Smartphone“
    geht vor, weil hier Bündel mit Gerät stehen; nennen gleichrangige
    Tarife verschiedene Volumen, gilt keins."""
    mit: dict[tuple, set] = {}
    ohne: dict[tuple, set] = {}
    for satz in tarife.values():
        name, gb = satz.get("name") or "", _zahl(satz.get("datenvolumen_gb"))
        if gb is None:
            continue
        ziel = mit if _MIT_SMARTPHONE in name.lower() else ohne
        ziel.setdefault((satz.get("anbieter"), _kern(name)), set()).add(gb)
    return {k: min(v) for k, v in {**ohne, **mit}.items() if len(v) == 1}


def _netzbetreiber(zeile: dict) -> str:
    """„Saturn/MediaMarkt · Vodafone-Netz“ verkauft Tarife von Vodafone."""
    return zeile["anbieter"].rpartition(" · ")[2].removesuffix("-Netz")


def tarif_saetze(zeilen: list[dict], tarife: dict) -> dict[str, dict]:
    """{Tarif-ID der Tabelle: Tarifsatz mit Volumen}, nur wo es bekannt ist."""
    bestand = _bestand(tarife)
    saetze: dict[str, dict] = {}
    for zeile in zeilen:
        name = zeile.get("tarif_name") or ""
        tarif_id = (zeile.get("tarif_id") or "").strip()
        if not tarif_id or tarif_id in saetze:
            continue
        if im_namen := _GB_IM_NAMEN.search(name):
            gb: float | None = float(im_namen.group(1).replace(",", "."))
        elif _UNBEGRENZT.search(name):
            gb = float("inf")
        else:
            gb = bestand.get((_netzbetreiber(zeile), _kern(name)))
        if gb is not None:
            saetze[tarif_id] = {
                "anbieter": zeile["anbieter"],
                "name": name,
                "datenvolumen_gb": gb,
            }
    return saetze
