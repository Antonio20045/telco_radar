"""Bedingte Vorteile der Produktseite auf die Zeilen des Geräts übertragen.

Der Klick liest die Aktionskarte einer Produktseite (Vodafone: Tauschbonus und
Zusatzbonus, ``collect.geraete.klickaktion``); sie gilt für das Gerät, nicht für einen
Tarif. Ersetzt der Klick-Satz den Adaptersatz nicht (``klick_vollstaendig``: der
Adapter misst, der Klick ist Beleg), käme die Aktion nie an eine angezeigte Zeile. Darum
bekommt jede Zeile des Geräts (Anbieter, Gerät, Speicher, Zustand neu) die Aktionen,
die ihr noch fehlen (je Art eine), außer Tarifen, die der Text ausnimmt
(``AUSGENOMMEN``). Ein Preis ändert sich dadurch nie: Aktionen sind nicht eingerechnet.
"""

from __future__ import annotations

from collections.abc import Callable

from ..collect.geraete.klickrohsatz_teile import ZUSTAND_NEU

Geraet = Callable[[str], tuple[str, int | None]]
AUSGENOMMEN = ("selbständig", "soho")
"""Wortteile im Tarifnamen, die die Karte ausnimmt („gilt nicht“, Selbständige)."""


def _aktionen_je_geraet(klicksaetze: list[dict]) -> dict[tuple, list[dict]]:
    je_geraet: dict[tuple, list[dict]] = {}
    for satz in klicksaetze:
        liste = satz.get("aktionen") or []
        if not liste or str(satz.get("zustand") or ZUSTAND_NEU) != ZUSTAND_NEU:
            continue
        schluessel = (
            satz.get("anbieter"),
            satz.get("device_id"),
            satz.get("speicher_gb"),
        )
        bekannt = je_geraet.setdefault(schluessel, [])
        arten = {a.get("art") for a in bekannt}
        bekannt.extend(a for a in liste if a.get("art") not in arten)
    return je_geraet


def uebertrage_aktionen(
    zeilen: list[dict], klicksaetze: list[dict], geraet: Geraet
) -> list[dict]:
    """Die Zeilen, ergänzt um die Aktionen der Klick-Sätze desselben Geräts."""
    je_geraet = _aktionen_je_geraet(klicksaetze)
    if not je_geraet:
        return zeilen
    fertig = []
    for zeile in zeilen:
        device, speicher = geraet(str(zeile.get("sku_id") or ""))
        speicher = zeile.get("speicher_gb") if speicher is None else speicher
        schluessel = (zeile.get("anbieter"), device, speicher)
        tarif = str(zeile.get("tarif_name") or "").lower()
        neu_da = je_geraet.get(schluessel) or []
        if str(zeile.get("zustand") or ZUSTAND_NEU) != ZUSTAND_NEU or any(
            wort in tarif for wort in AUSGENOMMEN
        ):
            neu_da = []
        vorhanden = zeile.get("aktionen") or []
        arten = {a.get("art") for a in vorhanden}
        dazu = [a for a in neu_da if a.get("art") not in arten]
        fertig.append({**zeile, "aktionen": [*vorhanden, *dazu]} if dazu else zeile)
    return fertig
