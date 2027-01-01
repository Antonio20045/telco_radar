"""Macht aus den Messungen die Werte für ``seite.html.j2``: ohne Netz, ohne Dateien."""

from __future__ import annotations

from typing import Any

from ..textwerkzeug import datum_de
from .messung import Messung
from .warenkorb import Anbieter, Warenkorb

MAX_PUNKTE_IM_VERLAUF = 14
ENGPASS_AB_TAGEN = 10
ENGPASS_SPRUNG_TAGE = 5


def baue_ansicht(
    korb: Warenkorb, messungen: list[Messung], stand: str
) -> dict[str, Any]:
    """Eine Zeile je Produkt, darin ein Feld je Anbieter.

    Messungen in Quarantäne zählt die Seite nur; ihren Wert zeigt sie nicht.
    """
    brauchbar = [m for m in messungen if not m.quarantaene]
    marken = sorted({m.anbieter for m in messungen})
    return {
        "stand": datum_de(stand),
        "test_plz": korb.test_plz,
        "anbieter": [korb.anbieter.get(marke, Anbieter(marke)) for marke in marken],
        "zeilen": [
            {
                "produkt": produkt,
                "felder": [_feld(brauchbar, produkt.ref, marke) for marke in marken],
            }
            for produkt in korb.produkte.values()
        ],
        "n_quarantaene": len(messungen) - len(brauchbar),
    }


def _feld(brauchbar: list[Messung], ref: str, marke: str) -> dict[str, Any] | None:
    """Was in der Tabelle steht; ``None`` heißt „nicht erfasst“."""
    reihe = [m for m in brauchbar if (m.produkt_ref, m.anbieter) == (ref, marke)]
    if not reihe:
        return None
    letzte, verlauf = reihe[-1], reihe[-MAX_PUNKTE_IM_VERLAUF:]
    return {
        "text": _tage_text(letzte),
        "lage": letzte.verfuegbarkeit,
        "originaltext": letzte.lieferzeit_roh,
        "gemessen": datum_de(letzte.zeitstempel),
        "belastbarkeit": letzte.belastbarkeit,
        "url": letzte.url,
        "engpass": _ist_engpass(verlauf),
        "verlauf": [
            {
                "datum": datum_de(m.zeitstempel),
                "tage": m.tage_max,
                "lage": m.verfuegbarkeit,
            }
            for m in verlauf
        ],
    }


def _tage_text(messung: Messung) -> str:
    if messung.verfuegbarkeit == "nein":
        return "nicht lieferbar"
    if messung.tage_min != messung.tage_max:
        return f"{messung.tage_min}–{messung.tage_max} Tage"
    return "sofort" if messung.tage_max == 0 else f"{messung.tage_max} Tage"


def _ist_engpass(verlauf: list[Messung]) -> bool:
    """Ob die Lieferzeit zuletzt gesprungen ist; manche liefern immer langsam."""
    tage = [m.tage_max for m in verlauf if m.tage_max is not None]
    if len(tage) < 2:
        return False
    return tage[-1] >= ENGPASS_AB_TAGEN and tage[-1] - tage[-2] >= ENGPASS_SPRUNG_TAGE
