"""Die Rechnung an der Bündelzeile: die Summanden der Kernzahl in Worten.

Antonio, 07.10.2026: auf einen Blick sehen, wie der Preis zustande kommt. Die
Summanden rechnet `tco_kosten.kosten_ueber` (`Kosten.rechnung`), die Referenz-
rechnung `tco_kosten.tarifschritte`; hier bekommen sie ihr Wort. Die Summanden
der Referenz werden gegen ihre Tarifsumme gehalten, nie an ihre Stelle gesetzt.
"""

from __future__ import annotations

import re

from ..tarif_model import Preisphase
from ..tco_kosten import (
    SCHRITT_ANSCHLUSS,
    SCHRITT_ANZAHLUNG,
    SCHRITT_BARPREIS,
    SCHRITT_DANACH,
    SCHRITT_GERAET,
    SCHRITT_MONAT,
    SCHRITT_NUR_GERAET,
    SCHRITT_TARIF,
    SCHRITT_VERSAND,
    SCHRITT_VERTRAG,
    Kosten,
    Rechenschritt,
    monatsschritte,
    tarifpreis_im_monat,
    tarifschritte,
)
from ..tco_model import POSTEN_ANSCHLUSS, POSTEN_BUENDEL, POSTEN_TARIF, POSTEN_ZUZAHLUNG
from ..tco_monatsspannen import spannen

WORT_JE_SCHRITT = {
    SCHRITT_BARPREIS: "Gerät ohne Vertrag",
    SCHRITT_GERAET: "Gerät",
    SCHRITT_VERTRAG: "Tarif mit Gerät",
    SCHRITT_TARIF: "Tarif",
    SCHRITT_ANZAHLUNG: "Anzahlung",
    SCHRITT_ANSCHLUSS: "Anschluss",
    SCHRITT_VERSAND: "Versand",
    SCHRITT_MONAT: "Monatspreis",
    SCHRITT_NUR_GERAET: "nur Gerät",
    SCHRITT_DANACH: "Raten danach",
}
WORT_JE_LUECKE = {
    POSTEN_TARIF: "Tarif",
    POSTEN_ZUZAHLUNG: "Anzahlung",
    POSTEN_ANSCHLUSS: "Anschluss",
    POSTEN_BUENDEL: "Tarif mit Gerät",
}


WORT_TARIF_NACH_RABATT = "Tarifanteil nach Rabatten"


def zum_lesen(
    schritte: list[Rechenschritt], tarif_rabattiert: bool = False
) -> list[dict]:
    """Die Summanden mit ihrem Wort für die Zeile; ein Monatspreis mit Gerät und
    Tarif als `teile`. Ein rabattierter Tarif heißt `WORT_TARIF_NACH_RABATT`."""
    worte = dict(WORT_JE_SCHRITT)
    if tarif_rabattiert:
        worte[SCHRITT_TARIF] = WORT_TARIF_NACH_RABATT
    return [
        {
            "anzahl": s.anzahl,
            "betrag": s.betrag,
            "wort": worte[s.art],
            "teile": [{"betrag": t.betrag, "wort": worte[t.art]} for t in s.teile],
        }
        for s in schritte
    ]


def tarif_rabattiert(monatlich: float | None, listenpreis: float | None) -> bool:
    """Liegt der eingerechnete Tarifpreis unter dem Listenpreis des Anbieters?

    Vodafone nennt den Tarif mit Gerät nur rabattiert (`tariff.month.withDiscounts`,
    Hardware-Bonus eingerechnet); einen Tarif zu diesem Preis gibt es nicht, also
    heißt der Teil dann nicht „Tarif“ (Preisprüfung 26.10.2026).
    """
    return monatlich is not None and listenpreis is not None and monatlich < listenpreis


def folgepreis_wort(folgepreis_ab: int) -> str:
    """Die Lücke hinter der Mindestlaufzeit: „Tarifpreis nach Monat 24 nicht belegt“."""
    return f"Tarifpreis nach Monat {folgepreis_ab - 1} nicht belegt"


GRUND_FOLGEPREIS = (
    "Preis des Tarifs nach Monat {monat} nicht belegt: der Anbieter nennt ihn nicht, "
    "darum gibt es keine Zahl über die ganze Laufzeit."
)


GRUND_WIDERSPRUCH = (
    "Tarifblatt und Anbieterseite nennen für Monat {monate} verschiedene Preise: "
    "ohne einen eindeutigen Preis gibt es keine Zahl."
)


def grund_tarifluecke(kosten: Kosten) -> str:
    """Der Satz an der Karte ohne Zahl, weil der Tarifpreis nach der Mindestlaufzeit
    fehlt oder Blatt und Anbieter sich widersprechen, sonst ""."""
    if kosten.preiswiderspruch:
        return GRUND_WIDERSPRUCH.format(
            monate=" und ".join(spannen(kosten.preiswiderspruch))
        )
    if kosten.folgepreis_ab is not None:
        return GRUND_FOLGEPREIS.format(monat=kosten.folgepreis_ab - 1)
    return ""


def widerspruch_wort(monate: list[int]) -> str:
    """Die Lücke, in der Blatt und Anbieter verschiedene Preise nennen."""
    return f"Tarifpreis Monat {spannen(monate)[0]} widersprüchlich"


def luecke_kurz(kosten: Kosten) -> str:
    """Das kurze Wort der Zeile ohne Zahl wegen fehlendem oder widersprüchlichem
    Tarifpreis, sonst ""."""
    if kosten.gesamt is not None:
        return ""
    if kosten.preiswiderspruch:
        return widerspruch_wort(kosten.preiswiderspruch)
    if kosten.folgepreis_ab is not None:
        return folgepreis_wort(kosten.folgepreis_ab)
    return ""


def _lesbar(luecke: str, kosten: Kosten) -> str | None:
    """Das Wort zur Tarif-Lücke hinter der Mindestlaufzeit oder im Widerspruch, sonst
    None."""
    if not luecke.startswith(f"{POSTEN_TARIF} Monat"):
        return None
    if kosten.preiswiderspruch:
        return widerspruch_wort(kosten.preiswiderspruch)
    ab = kosten.folgepreis_ab
    if ab is not None and re.fullmatch(rf"{POSTEN_TARIF} Monat {ab}(?:–\d+)?", luecke):
        return folgepreis_wort(ab)
    return None


def luecken_mit_folgepreis(luecken: list[str], kosten: Kosten) -> list[str]:
    """Die Tarif-Lücken hinter der Mindestlaufzeit oder im Widerspruch mit ihrem Wort;
    alle anderen unverändert."""
    return [_lesbar(luecke, kosten) or luecke for luecke in luecken]


def luecken_zum_lesen(luecken: list[str], kosten: Kosten) -> list[str]:
    """„Tarif Monat 13–24 nicht genannt“ statt „Tarifgrundpreis Monat 13–24“; die Monate
    hinter der Mindestlaufzeit heißen „Tarifpreis nach Monat 24 nicht belegt“, ein
    Widerspruch von Blatt und Anbieter „Tarifpreis Monat 25–36 widersprüchlich“."""
    fertig = []
    for luecke in luecken:
        wort = _lesbar(luecke, kosten)
        if wort is not None:
            fertig.append(wort)
            continue
        for posten, bezeichnung in WORT_JE_LUECKE.items():
            if luecke.startswith(posten):
                luecke = bezeichnung + luecke[len(posten) :]
                break
        fertig.append(f"{luecke} nicht genannt")
    return fertig


def felder(kosten: Kosten, rabattiert: bool = False) -> dict:
    """Die Felder der Bündelkarte: Summanden und, ohne Kernzahl, was fehlt. Gerät
    und Tarif über gleich viele Monate stehen als Monatspreis wie beim Anbieter
    (Antonio, 07.10.2026); fehlt der Tarifpreis nach der Mindestlaufzeit, stehen die
    gemessenen Summanden einzeln, ohne „nur Gerät“. `rechnung_einzeln` sind dieselben
    Summanden ungebündelt (Tarif und Gerät je für sich) für den Beleg."""
    return {
        "luecke_kurz": luecke_kurz(kosten),
        "rechnung": zum_lesen(
            kosten.rechnung
            if kosten.folgepreis_ab is not None
            else monatsschritte(kosten.rechnung),
            rabattiert,
        ),
        "rechnung_einzeln": zum_lesen(kosten.rechnung, rabattiert),
        "rechnung_luecken": luecken_zum_lesen(kosten.luecken, kosten),
        "versand_hinweise": list(kosten.hinweise),
        **_flex(kosten),
    }


def _flex(kosten: Kosten) -> dict:
    """Die Felder einer Zeile mit Raten nach dem Zeitraum (1&1 „36 + 12 Monate Flex“):
    gezahlt im Zeitraum, danach geschuldet; sonst leer. `gesamt` ist das vollständig
    bezahlte Gerät."""
    n = kosten.nachraten
    return {
        "ratenmodell": None
        if n is None
        else f"{kosten.ratenlaufzeit} + {n} Monate Flex",
        "nachraten": n,
        "nachrate": kosten.nachrate,
        "danach_geschuldet": kosten.danach_geschuldet,
        "im_zeitraum": kosten.im_zeitraum,
    }


def export_felder(kosten: Kosten, veraltet: object) -> dict:
    """Die Exportfelder `zahlweise` und `danach_geschuldet` (1&1 Flex); ein veralteter
    Preis trägt keinen Betrag."""
    flex = _flex(kosten)
    return {
        "zahlweise": flex["ratenmodell"] or "",
        "danach_geschuldet": None if veraltet else flex["danach_geschuldet"],
    }


def angebotsschluessel(karte: dict) -> tuple:
    """Was zwei Karten zu DEMSELBEN Angebot macht (Dedupe in `modelle()`): Anbieter,
    Tarif, Ratenlaufzeit, Nachraten (1&1 Flex ist neben Fix ein eigenes Angebot),
    Zustand und Standard/Young (o2 führt Young unter dem Namen des Standardtarifs)."""
    return (
        karte["anbieter"],
        karte["tarif"],
        karte["raten_laufzeit"],
        karte.get("nachraten"),
        karte["zustand"],
        bool(karte.get("nur_kundengruppe")),
    )


def phasen_der_monate(b, monate: int) -> list[tuple[int, float]]:
    """Die Preisphasen als (Anzahl, Preis) aus `tarifpreis_im_monat`, derselben
    Lesung wie `kosten_ueber` (F4); ein Monat ohne eindeutigen Preis: []."""
    folge: list[tuple[int, float]] = []
    for monat in range(1, monate + 1):
        preis = tarifpreis_im_monat(b, monat)
        if preis is None:
            return []
        n = folge.pop()[0] if folge and folge[-1][1] == preis else 0
        folge.append((n + 1, preis))
    return folge


def referenz(ref: dict) -> list[dict]:
    """Die Summanden der Vodafone-Referenzrechnung: Barpreis plus Tarif über die
    Monate der Referenz, je Preisphase wie `phasensumme` sie zählt. Ergeben die
    Schritte nicht die Tarifsumme der Referenz (`tarif_summe`), steht sie als ein
    Betrag; leer für eine Referenz ohne diese Angaben."""
    monate, monatlich = ref.get("tarif_monate"), ref.get("monatlich")
    if not monate or monatlich is None or ref.get("geraet_betrag") is None:
        return []
    bar = ref["geraet_betrag"]
    summe = ref.get("tarif_summe")
    tarif = tarifschritte(ref.get("phasen") or [], monate)
    if summe is not None and round(sum(t.summe for t in tarif), 2) != summe:
        tarif = tarifschritte([Preisphase(1, None, monatlich)], monate)
    if summe is not None and round(sum(t.summe for t in tarif), 2) != summe:
        tarif = [Rechenschritt(SCHRITT_TARIF, None, summe, summe)]
    return zum_lesen([Rechenschritt(SCHRITT_BARPREIS, None, bar, bar), *tarif])
