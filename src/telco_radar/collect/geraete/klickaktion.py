"""Bedingte Vorteile aus dem Text einer Aktionskarte (Auftrag 23.11.2026).

Vodafone zeigt auf der Produktseite eines Geräts eine Karte „Möchtest Du Dein altes
Smartphone verkaufen?“: „Nur bis 30. November“, „240 € Tauschbonus + 160 €
Zusatzbonus – zusätzlich zum Restwert. Das gilt nicht für Tarife mit
Selbständigen-Vorteil.“ Die Klick-Karte liest diesen Text als Seitenwert
``aktionstext`` (Nachweis der Kombination, kein neuer Abruf); hier wird er zur
Aktion. Beide Boni setzen den Verkauf des Altgeräts voraus und gehen nie in die
Leitzahl ein (``Aktion.eingerechnet`` ist ``False``, ``tco_kosten`` liest keine
Aktion).

Nur Belegtes: ein Betrag entsteht nur, wenn „<Betrag> € Tauschbonus“ oder „<Betrag> €
Zusatzbonus“ im Text steht; die Voraussetzung setzt sich aus Wörtern des Textes
zusammen, fehlt sie, steht ``BEDINGUNG_UNGELESEN``. Ein Text ohne Bonus ergibt keine
Aktion.
"""

from __future__ import annotations

import re
from datetime import date

from ...tarif_model import zahl
from ...tco_model import (
    AKTION_TAUSCHBONUS,
    AKTION_ZUSATZBONUS,
    BEDINGUNG_UNGELESEN,
)

NACHWEIS_AKTIONSTEXT = "aktionstext"
_BETRAG = r"(\d{1,3}(?:\.\d{3})*(?:,\d{1,2})?|\d+)\s*(?:€|Euro)\s*"
BONUS = (
    (AKTION_TAUSCHBONUS, re.compile(_BETRAG + r"Tauschbonus", re.I)),
    (AKTION_ZUSATZBONUS, re.compile(_BETRAG + r"Zusatzbonus", re.I)),
)
_VERKAUF = re.compile(r"\bVerkauf\w*\s+Dein|\bAnkauf\b|\bverkaufen\b|in Zahlung", re.I)
_RESTWERT = re.compile(r"zusätzlich zum\s+Restwert", re.I)
_AUSSCHLUSS = re.compile(r"Das gilt nicht für [^.]+", re.I)
_BIS = re.compile(
    r"\bbis\s+(?:einschließlich\s+)?(\d{1,2})\.\s*([A-Za-zäÄ]+)(?:\s+(\d{4}))?", re.I
)
MONATE = {
    m: n
    for n, m in enumerate(
        (
            "januar",
            "februar",
            "märz",
            "april",
            "mai",
            "juni",
            "juli",
            "august",
            "september",
            "oktober",
            "november",
            "dezember",
        ),
        start=1,
    )
}


def _gueltig_bis(text: str, datum: str) -> str:
    """Das genannte Ende als ISO-Datum. Ein Ende ohne Jahr gilt im Lesejahr; liegt es
    vor dem Lesetag, ist die Aktion vorbei (``Aktion.gilt_am``), nie im Folgejahr.
    Leer, wo der Text kein Ende nennt."""
    treffer = _BIS.search(text)
    if not treffer or treffer[2].lower() not in MONATE:
        return ""
    try:
        jahr = int(treffer[3]) if treffer[3] else date.fromisoformat(datum).year
        return date(jahr, MONATE[treffer[2].lower()], int(treffer[1])).isoformat()
    except ValueError:
        return ""


def _bedingung(art: str, text: str) -> str:
    teile = []
    if _VERKAUF.search(text):
        teile.append("Altgerät verkaufen")
    if art == AKTION_ZUSATZBONUS and _RESTWERT.search(text):
        teile.append("zusätzlich zum Restwert")
    if teile and (ausschluss := _AUSSCHLUSS.search(text)):
        teile.append(ausschluss.group(0).replace("Das gilt", "gilt", 1))
    return " · ".join(teile) or BEDINGUNG_UNGELESEN


def aktionen_aus_text(text: str, quelle_url: str, datum: str) -> list[dict]:
    """Die Boni des Aktionstextes als Aktions-Rohsätze (``tco_model.aktionen_aus``).

    ``datum`` ist der Lesetag und ergänzt das Jahr eines Endes („Nur bis 30.
    November“). Ohne Quelladresse entsteht nichts: eine Aktion ohne Beleg gibt es
    nicht."""
    text = " ".join((text or "").replace("\xa0", " ").split())
    if not text or not (quelle_url or "").strip():
        return []
    ende = _gueltig_bis(text, datum)
    saetze = []
    for art, muster in BONUS:
        treffer = muster.search(text)
        betrag = zahl(treffer[1]) if treffer else None
        if not betrag:
            continue
        saetze.append(
            {
                "art": art,
                "bedingung": _bedingung(art, text),
                "quelle_url": quelle_url,
                "betrag": betrag,
                "eingerechnet": False,
                "gueltig_bis": ende,
            }
        )
    return saetze
