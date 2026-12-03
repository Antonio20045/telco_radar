"""Die Wörter der Seite für Angebotsvorteile: Name und Kurzform je Aktionsart.

Die Kurzform steht neben der Leitzahl („bis −240 € als Cashback“), der Name im
Rechenweg. Eine Art ohne Kurzform zeigt ihren Namen.
"""

from __future__ import annotations

from datetime import date

from ..tco_model import (
    AKTION_ANSCHLUSS_ERLASSEN,
    AKTION_CASHBACK,
    AKTION_GERAETERABATT,
    AKTION_ONLINE_VORTEIL,
    AKTION_TARIFRABATT,
    AKTION_TAUSCHBONUS,
    AKTION_TRADE_IN,
    AKTION_WECHSELBONUS,
    AKTION_ZUSATZBONUS,
)

AKTION_NAME = {
    AKTION_TRADE_IN: "Trade-in",
    AKTION_GERAETERABATT: "Geräterabatt im Tarif",
    AKTION_TARIFRABATT: "Grundpreisnachlass",
    AKTION_ANSCHLUSS_ERLASSEN: "Anschlusspreis erlassen",
    AKTION_WECHSELBONUS: "Wechselbonus",
    AKTION_ONLINE_VORTEIL: "Online-Vorteil",
    AKTION_CASHBACK: "Cashback",
    AKTION_TAUSCHBONUS: "Tauschbonus",
    AKTION_ZUSATZBONUS: "Zusatzbonus",
}
AKTION_KURZ = {
    AKTION_TRADE_IN: "mit Altgerät",
    AKTION_TAUSCHBONUS: "mit Altgerät",
    AKTION_ZUSATZBONUS: "mit Altgerät",
    AKTION_CASHBACK: "als Cashback",
    AKTION_WECHSELBONUS: "mit Rufnummernmitnahme",
    AKTION_ONLINE_VORTEIL: "bei Online-Bestellung",
}
MONATE = (
    "Januar",
    "Februar",
    "März",
    "April",
    "Mai",
    "Juni",
    "Juli",
    "August",
    "September",
    "Oktober",
    "November",
    "Dezember",
)


def datum_de(iso: str) -> str:
    """„2026-11-30“ -> „30. November 2026“; leer oder unlesbar bleibt leer."""
    try:
        tag = date.fromisoformat(iso)
    except (TypeError, ValueError):
        return ""
    return f"{tag.day}. {MONATE[tag.month - 1]} {tag.year}"
