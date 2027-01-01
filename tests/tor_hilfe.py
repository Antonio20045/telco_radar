"""Gemeinsame Aussage der Tor-Tests zu Regel 7."""

from __future__ import annotations


def weitergefuehrt(befunde: list[dict]) -> str:
    """Kein ROT: Die alte Zeile bleibt als benannte Lücke stehen.

    Gibt die Texte dieser Lücken zurück, damit ein Test den Grund prüft."""
    assert not [b for b in befunde if b["art"] == "ROT"], befunde
    texte = [b["text"] for b in befunde
             if b["art"] == "LUECKE" and "weitergeführt" in b["text"]]
    assert texte, f"keine Lücke nennt weitergeführte Zeilen: {befunde}"
    return " ".join(texte)
