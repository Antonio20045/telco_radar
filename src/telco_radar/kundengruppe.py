"""Tarife nur für eine Kundengruppe (Vodafone „GigaMobil Young“, unter 28).

Der Vergleich nennt Neuvertragspreise für alle. Ein Tarif, den nur eine Kundengruppe
buchen kann, steht als Zeile da, stellt aber weder Δ noch Referenz noch Sieger
(``geraete_pruefstatus.buendel_zaehlt``). Das Merkmal ist das Wort im Tarifnamen, den
die Anbieterseite selbst trägt (wie ``GERAETETARIF_MERKMAL``); der Sammler lässt
einen Young-Satz ohne dieses Wort nicht zu (``collect.geraete.vodafone_young``).
Wurzelmodul: importiert keine Schicht.
"""

from __future__ import annotations

KUNDENGRUPPEN_MERKMAL = {"vodafone": "Young", "telekom": "Young"}
"""Wort im Namen eines Tarifs nur für Kunden unter 28 (normalisierter Anbieter)."""


ALTERSGRENZE_UNTER = {"vodafone": 28, "telekom": 28, "o2": 29}
"""Altersgrenze der Young-Angebote („unter 28“) je Anbieter, wo er sie nennt: Vodafone
GigaMobil Young, Telekom „Für Junge Leute unter 28“ (telekom.de, Navigation, Link
/shop/tarife/smartphone-tarife-young; Antonio 23.11.2026), o2 „Unter 29 Jahre“
(Auswahl auf o2online.de). Fehlt der Anbieter, nennt die Seite keine Grenze."""

KUNDENGRUPPE_YOUNG = "young"
"""Wert von ``Buendel.kundengruppe`` für Tarife nur für junge Kunden; fehlt das Feld,
ist es ein Standardangebot."""


def ist_kundengruppentarif(
    anbieter: str, tarif_name: str, kundengruppe: object = None
) -> bool:
    """Ist der Tarif nur für eine Kundengruppe buchbar? Entweder trägt das Bündel die
    Kundengruppe (``kundengruppe`` „young“: Telekom, o2, Vodafone) oder der Name das
    Merkmal des Anbieters. Unbekannter Anbieter, leerer Name, kein Feld: nein."""
    if str(kundengruppe or "").strip().lower() == KUNDENGRUPPE_YOUNG:
        return True
    merkmal = KUNDENGRUPPEN_MERKMAL.get((anbieter or "").strip().lower())
    return merkmal is not None and merkmal in (tarif_name or "").split()


def alter_unter(anbieter: str) -> int | None:
    """Altersgrenze („unter 28“) der Young-Angebote des Anbieters, sonst ``None``."""
    return ALTERSGRENZE_UNTER.get((anbieter or "").strip().lower())


def id_suffix(tarif_name: str, kundengruppe: object) -> str:
    """„-young“ am Tarif-Segment der Bündel-ID, wenn die Kundengruppe gesetzt ist und
    der Tarifname sie nicht selbst trägt (o2 führt Young zum SELBEN Namen wie den
    Standardtarif); sonst leer. Ein Name mit „Young“ (Vodafone, Telekom) behält seine
    bisherige ID."""
    gruppe = str(kundengruppe or "").strip().lower()
    if not gruppe or gruppe in (tarif_name or "").lower().split():
        return ""
    return f"-{gruppe}"
