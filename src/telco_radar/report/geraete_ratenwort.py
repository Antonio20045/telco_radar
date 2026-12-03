"""Ratenwort und „Ø €/Monat“ einer Zeile (aus `geraete_laufzeit` ausgelagert).

`geraete_laufzeit` führt die Namen weiter; Aufrufer importieren dort.
"""

from __future__ import annotations


def _raten_zahl(laufzeit: int, nachraten: int | None) -> str:
    """„36“, bei Nachraten (1&1 Flex) „36 + 12“."""
    return str(laufzeit) if not nachraten else f"{laufzeit} + {nachraten}"


def raten_text(karte: dict) -> str | None:
    """Das Ratenwort neben dem Tarif: nennt nur, was die Summe der Zeile trägt.

    „36 Raten“ steht, wo 36 Geräteraten in der Summe stecken, „36 Monatsraten“ bei
    einem Bündelbetrag (1&1), „36 + 12 Monatsraten“ bei 1&1 Flex (36 im Bündelbetrag,
    12 danach). Dieselbe Angabe liest die Zeile und die Beschriftung des Zeilenbilds;
    sie wird an der Karte gebildet, bevor `preis_anzeige` den Preis leert
    (`setze_ansicht`).
    """
    laufzeit = karte.get("raten_laufzeit")
    buendel = karte.get("buendel_monatlich")
    if not laufzeit:
        return None
    zahl = _raten_zahl(laufzeit, karte.get("nachraten"))
    return f"{zahl} {'Raten' if buendel is None else 'Monatsraten'}"


def monatsangabe_zusatz(
    laufzeit: int | None,
    buendel_monatlich: float | None,
    nachraten: int | None = None,
) -> str:
    """Der Zusatz hinter „ab X €/Monat“ im Katalog: dieselbe Regel wie `raten_text`.

    „mit N Raten“, bei einem Bündelbetrag (1&1) „mit N Monatsraten“, bei 1&1 Flex
    „mit 36 + 12 Monatsraten“; ohne Laufzeit nichts.
    """
    if not laufzeit:
        return ""
    wort = "Raten" if buendel_monatlich is None else "Monatsraten"
    return f" mit {_raten_zahl(laufzeit, nachraten)} {wort}"


SCHNITT_OHNE_GRUND = (
    "Die Raten laufen über den Zeitraum hinaus – ein Durchschnitt je Monat "
    "wäre irreführend."
)
"""Warum eine Zeile mit Nachraten (1&1 Flex) kein „Ø €/Monat“ zeigt
(`docs/geraete/gesamtkosten.md`, Abschnitt 1&1 Flex)."""


def schnitt_anzeige(karte: dict) -> float | None:
    """Das „Ø €/Monat“, das die Seite zeigt: DIE EINE Definition für Tafel, Export,
    Siegersatz und Bündelzeile.

    Summe ÷ H gilt nur, wenn alle Zahlungen in die H Monate fallen. Bei Nachraten
    (1&1 „36 + 12 Monate Flex“) zahlt der Kunde 48 Monate, ein Ø über 36 wäre zu hoch,
    eines über 48 mischte Tarifmonate mit Ratenmonaten: die Zahl bleibt leer
    (`SCHNITT_OHNE_GRUND`). Der Vergleichswert `schnitt_monat` (Summe ÷ H) bleibt
    Sortiergrundlage und Δ, er ist keine Anzeige.
    """
    return None if karte.get("nachraten") else karte.get("schnitt_monat")


def schnitt_grund(karte: dict) -> str | None:
    """Der Grund, warum die Zeile kein „Ø €/Monat“ zeigt, sonst `None`."""
    return SCHNITT_OHNE_GRUND if karte.get("nachraten") else None
