"""Woran man eine Preiszeile und ihren Anbieter erkennt."""

from __future__ import annotations

from collections import Counter


def anbieter_schluessel(wert: str) -> str:
    """Name der Anbieter-Dateien unter `teile/` zum Anbieter einer Zeile."""
    wert = (wert or "").strip()
    if wert.startswith(("Saturn/MediaMarkt", "MediaMarkt/Saturn")):
        return "tarifwelt"
    return {
        "Vodafone": "vodafone",
        "o2": "o2",
        "Telekom": "telekom",
        "congstar": "congstar",
    }.get(wert, wert.lower())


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
