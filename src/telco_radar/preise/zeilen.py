"""Woran man eine Preiszeile wiedererkennt."""

from __future__ import annotations

from collections import Counter


def zeilen_schluessel(zeile: dict) -> tuple:
    """Was ein Angebot von Tag zu Tag wiedererkennbar macht."""
    return (
        zeile.get("anbieter") or "",
        zeile.get("geraet") or "",
        zeile.get("speicher_gb") or "",
        zeile.get("farbe") or "",
        zeile.get("tarif_name") or "",
        zeile.get("zahlweise") or "",
        zeile.get("laufzeit_monate") or "",
        (zeile.get("kundengruppe") or "").strip().lower(),
    )


def doppelte(zeilen: list[dict]) -> int:
    """Wie viele Angebote eines Anbieters mehr als einmal dastehen."""
    felder = (
        "geraet",
        "speicher_gb",
        "farbe",
        "tarif_name",
        "tarif_id",
        "netz",
        "zahlweise",
        "laufzeit_monate",
        "kundengruppe",
    )
    schluessel = Counter(tuple(z.get(f) or "" for f in felder) for z in zeilen)
    return sum(1 for anzahl in schluessel.values() if anzahl > 1)
