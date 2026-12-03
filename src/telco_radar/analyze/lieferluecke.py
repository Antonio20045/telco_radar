"""Eine heute an der Anbieterseite belegte Nicht-Lieferbarkeit als belegte Lücke.

Pixel 11 Pro, 23.11.2026: die Tarifwelt (Saturn/MediaMarkt) führte alle acht Varianten
mit ``available: false``. Der Lauf markierte die älteren Bündel (``nicht_lieferbar_am``,
``tarifwelt_lieferbar``), legte aber kein neues an; der Wächter
(``buendel_abdeckung``) kannte als belegte Lücke nur die Config und meldete das Modell
für alle drei Netze als „ohne belegte Lücke“.

``luecken`` nennt je (Anbieter, Modell) eine Lücke mit Grund und Datum, wenn der
Messtag ``tag`` sie belegt: das Netz hat am Messtag kein Bündel des Modells, es gibt
ältere Bündel, und JEDES trägt die Marke dieses Tages (``ist_nicht_lieferbar``). Ein
einziges Bündel ohne Marke (eine Stufe nicht gelesen), mit Marke eines früheren Tages
(alter Beleg) oder ein am Messtag gelesenes Bündel (das Modell ist lieferbar)
verhindert die Lücke. Sie verjährt von selbst: morgen trägt sie ein anderer Messtag.
"""

from __future__ import annotations

from datetime import date

from ..tarifwelt_bestand import PRAEFIX
from ..tarifwelt_lieferbar import FELD, ist_nicht_lieferbar
from .buendel_angebot import modell_und_speicher

GRUND = (
    "bei Saturn/MediaMarkt derzeit nicht lieferbar "
    "(an der Anbieterseite am {datum} gelesen, alle Speicherstufen)"
)


def _datum_text(tag: str) -> str:
    try:
        return date.fromisoformat(tag).strftime("%d.%m.%Y")
    except ValueError:
        return tag


def luecken(buendel: list[dict], tag: str | None) -> dict[tuple[str, str], str]:
    """Belegte Lücken ``(Anbieter, Modell) -> Grund`` des Messtags ``tag``."""
    if not tag:
        return {}
    je: dict[tuple[str, str], list[dict]] = {}
    gelesen: set[tuple[str, str]] = set()
    for satz in buendel or []:
        if (satz.get("zustand") or "neu") != "neu":
            continue
        modell, _ = modell_und_speicher(str(satz.get("sku_id") or ""))
        if modell is None or not satz.get("anbieter"):
            continue
        if satz.get("last_verified") == tag:
            gelesen.add((satz["anbieter"], modell))
        if str(satz.get("tarif_id") or "").startswith(PRAEFIX):
            je.setdefault((satz["anbieter"], modell), []).append(satz)
    grund = GRUND.format(datum=_datum_text(tag))
    return {
        schluessel: grund
        for schluessel, saetze in je.items()
        if schluessel not in gelesen
        and all(s.get(FELD) == tag and ist_nicht_lieferbar(s) for s in saetze)
    }
