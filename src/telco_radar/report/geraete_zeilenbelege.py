"""Beleg je Preisposition (Zeile): jede Zeile bekommt das Bild ihrer eigenen Messung.

Jede Klick-Messung hat ein Bild, dessen Dateiname die Kennung ihrer ``beleg_id`` trägt
(``beleg_regeln.folge_dateiname``). Eine Zeile mit ``beleg_id`` bekommt das Bild mit
genau dieser Kennung aus dem Paar (Gerät, Anbieter) ihrer SKU (Antonio, 22.11.2026:
zu jedem Preis der Screenshot, der genau diesen Preis zeigt). Zwei Zeilen mit gleichen
Gesamtkosten haben je ihr Bild; ein Bild einer anderen Messung kommt nie an eine Zeile.

Zeilen mit ``beleg_id``: Klick-Zeilen (``quelle_art`` klick) und Adapterzeilen, deren
Klick-Messung der Gerätelauf gebunden hat (``beleg_status`` ``gebunden``, Preise auf den
Cent gleich, ``klick_beleg_bindung``; Vodafone). Eine Adapterzeile mit abweichender
Klick-Messung (``abweichend``) oder mit einer ``beleg_id`` ohne Bindung bekommt kein
Bild.

Fail-closed: eine Zeile bekommt ihr Bild nur, wenn Einzelbild und Schritte der Folge die
Kennung ihrer ``beleg_id`` tragen (``fremd_zur_kennung``; ein Bild einer anderen Messung
gibt einen Vermerk statt eines Bilds) und Gerät, Anbieter, SKU, Tarif und
Ratenlaufzeit der Zeile mit dem Bildsatz übereinstimmen (``passt``). Ein Bild ohne
Kennung (alter Bestand, ein Bild je Paar und Tag) gilt weiter nach der alten Regel: das
Bild des Satzes mit den niedrigsten Gesamtkosten, wenn die Wahl eindeutig ist
(``analyze.beleg_position.position_des_bildes``). Die Quote zählt Zeilen mit belastbarem
Preis (``preis_anzeige``), je Anbieter, nie Paare; ``vollstaendig`` ist nur ein Beleg,
der Gerät, Speicher, Tarif, Raten und Preis zeigt (``klick_zeigt``), die Quote steht in
``geraete_zeilenquote``. Den Index aus Bestand und Manifest baut
``geraete_zeilenindex``.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Callable
from dataclasses import dataclass

from ..analyze.beleg_position import (
    GRUND_ABWEICHUNG,
    GRUND_BESTAND_NEUER,
    GRUND_GLEICHSTAND,
    GRUND_KEIN_KLICKSATZ,
    GRUND_KEIN_SATZ_VOM_TAG,
    GRUND_KEINE_KOSTEN,
    GRUND_KEINE_ZEILE,
)
from ..beleg_regeln import anbieter_schluessel
from .geraete_preisstand import anzeige as preis_anzeige
from .geraete_sortiment import datum_de

GRUND_FREMD = "Bild gehört zu einer anderen Messung"
GRUND_UNLESBAR = "Bildsatz unlesbar"
GRUND_BILD_FEHLT = "Bild der Messung fehlt"
"""Der technische Schlüssel steht nur im Log (``log.warning``); die Seite zeigt
einen laienverständlichen Satz (``grund_satz``), nie Fachsprache oder Kennungen."""

_GRUND_SAETZE: dict[str, str] = {
    GRUND_KEIN_KLICKSATZ: "Für dieses Paar liegen keine Klick-Messungen vor.",
    GRUND_BESTAND_NEUER: (
        "Es gibt einen Screenshot vom {datum}, das Angebot hat sich seither geändert."
    ),
    GRUND_KEIN_SATZ_VOM_TAG: (
        "Es gibt einen Screenshot vom {datum}, dazu fehlt eine Messung von diesem Tag."
    ),
    GRUND_KEINE_KOSTEN: (
        "Es gibt einen Screenshot vom {datum}, die Kosten dazu fehlen."
    ),
    GRUND_GLEICHSTAND: (
        "Es gibt einen Screenshot vom {datum}, er lässt sich keinem einzelnen "
        "Tarif zuordnen."
    ),
    GRUND_KEINE_ZEILE: (
        "Es gibt einen Screenshot vom {datum}, er lässt sich keiner Preiszeile "
        "zuordnen."
    ),
    GRUND_ABWEICHUNG: (
        "Die Klick-Messung vom {datum} weicht vom Preis dieser Zeile ab, ihr "
        "Screenshot gehört zu keiner Zeile."
    ),
    GRUND_FREMD: "Es gibt einen Screenshot, er gehört zu einer anderen Messung.",
    GRUND_BILD_FEHLT: (
        "Zu dieser Messung gibt es keinen Screenshot; der vom {datum} gehört zu einer "
        "anderen."
    ),
    GRUND_UNLESBAR: (
        "Es gibt einen Screenshot, die Zuordnung ist derzeit nicht lesbar."
    ),
}
_GRUND_UNBEKANNT = "Es gibt einen Screenshot, er lässt sich keiner Preiszeile zuordnen."


def grund_satz(grund: str, datum: str | None) -> str:
    """Der technische Grund (``GRUND_*``) als EIN laienverständlicher Satz.

    Nennt das Datum des Bilds, wenn die Vorlage eines verlangt und ``datum``
    bekannt ist; ein unbekannter Schlüssel fällt auf einen allgemeinen, aber
    ehrlichen Satz zurück (nie eine leere Zeile, Clean Code 5)."""
    vorlage = _GRUND_SAETZE.get(grund, _GRUND_UNBEKANNT)
    if "{datum}" in vorlage and not datum:
        return _GRUND_UNBEKANNT
    return vorlage.format(datum=datum_de(datum)) if "{datum}" in vorlage else vorlage


ZeilenbelegFuer = Callable[[dict], "dict | None"]
BelegeFuer = Callable[[dict], "dict | list[dict] | None"]
"""Die Belege einer Zeile: keiner, einer oder mehrere (vollständiger zuerst)."""

SCHRITT_ZEIGT = {
    "geraet_speicher": "Gerät, Speicher",
    "tarif": "Tarif",
    "laufzeit": "Raten",
    "preis": "Preis",
}
"""Was das Bild eines Schritts des Klickwegs zeigt (``beleg_bildfolge.SCHRITTE``)."""


@dataclass(frozen=True)
class Zeilenbeleg:
    """Das Bild einer Preisposition mit allem, was die Zeile bestätigen muss."""

    geraet_id: str
    anbieter_id: str
    sku_id: str
    tarif: str
    tarif_id: str | None
    raten_laufzeit: int | None
    beleg_id: str
    datum: str
    gross: bool
    url: str
    bildfolge: tuple[dict[str, str], ...] = ()
    hinweis: str = ""
    ausschnitt: dict[str, int] | None = None
    """Streifen im Bogen (``url`` ist der Bogen); ``None``: das Bild ist ganz."""


def passt(beleg: Zeilenbeleg, karte: dict) -> bool:
    """Gehört das Bild zu dieser Zeile? Jede Abweichung in Gerät, Anbieter, SKU, Tarif
    oder Ratenlaufzeit lehnt ab (kein Bild einer anderen Variante oder eines anderen
    Tarifs)."""
    return (
        bool(beleg.beleg_id)
        and karte.get("beleg_id") == beleg.beleg_id
        and karte.get("modell_id") == beleg.geraet_id
        and anbieter_schluessel(karte.get("anbieter") or "") == beleg.anbieter_id
        and karte.get("sku_id") == beleg.sku_id
        and karte.get("tarif") == beleg.tarif
        and karte.get("tarif_id") == beleg.tarif_id
        and karte.get("raten_laufzeit") == beleg.raten_laufzeit
    )


HINWEIS_FARBE = "Bild: Farbe nicht erfasst, gleicher Preis"


def farbhinweis(sku_id: str, gebunden: bool) -> str:
    """Eine gebundene Adapterzeile mit Farbe: die Klick-Messung liest keine Farbe, das
    Bild gilt für den Preis, nicht für die Farbe der Zeile."""
    return HINWEIS_FARBE if gebunden and not sku_id.endswith("-ohne-farbe") else ""


def preishinweis(ab_monat: int | None) -> str:
    """Eine gebundene Adapterzeile mit Folgephase: das Bild zeigt nur die Monate, die
    Vodafone nennt; ab ``ab_monat`` steht der Preis nur in den Vodafone-Daten."""
    return (
        f"Preis ab Monat {ab_monat} nicht im Bild (Vodafone-Daten)" if ab_monat else ""
    )


def zeilenhinweis(sku_id: str, gebunden: bool, ab_monat: int | None) -> str:
    """Alle Hinweise der Zuordnungszeile, durch „ · “ getrennt."""
    teile = [
        farbhinweis(sku_id, gebunden),
        preishinweis(ab_monat if gebunden else None),
    ]
    return " · ".join(t for t in teile if t)


def index_schluessel(beleg_id: str, sku_id: str, gebunden: bool) -> str:
    """Der Schlüssel einer Zeile im Index: die ``beleg_id`` ihrer Klick-Messung; eine
    gebundene Adapterzeile hat zusätzlich ihre SKU, denn dieselbe Messung gehört zu
    jeder Farbe."""
    return f"{beleg_id}|{sku_id}" if gebunden else beleg_id


def zeilenbeleg_fuer(index: dict[str, Zeilenbeleg]) -> ZeilenbelegFuer:
    """``karte -> {datum, gross, url, bildfolge}`` oder ``None``: nur bei ``passt``.

    ``bildfolge`` ist leer (ein Bild: ``url``) oder die Schritte des Klickwegs in
    Reihenfolge (``beleg_bildfolge``).
    """

    def finde(karte: dict) -> dict | None:
        beleg_id = str(karte.get("beleg_id") or "")
        beleg = index.get(
            index_schluessel(beleg_id, str(karte.get("sku_id") or ""), True)
        ) or index.get(beleg_id)
        if beleg is None or not passt(beleg, karte):
            return None
        zeigt = klick_zeigt(beleg.bildfolge)
        return {
            "datum": beleg.datum,
            "gross": beleg.gross,
            "url": beleg.url,
            "bildfolge": list(beleg.bildfolge),
            "hinweis": beleg.hinweis,
            "ausschnitt": beleg.ausschnitt,
            "zeigt": ", ".join(zeigt),
            "vollstaendig": len(zeigt) == len(SCHRITT_ZEIGT),
        }

    return finde


def klick_zeigt(bildfolge: tuple[dict[str, str], ...]) -> list[str]:
    """Was der Klick-Beleg zeigt, in der Reihenfolge des Wegs: die Schritte der
    Bildfolge mit Bild. Ein Einzelbild (Streifen mit dem Preisbereich) zeigt nur den
    Preis; eine Lücke (``bildfolge_fehlt``) zeigt nichts."""
    if not bildfolge:
        return [SCHRITT_ZEIGT["preis"]]
    da = {s.get("schritt") for s in bildfolge if s.get("url")}
    return [wort for schritt, wort in SCHRITT_ZEIGT.items() if schritt in da]


def belege_der(beleg: dict | list[dict] | None) -> list[dict]:
    """Der Rückgabewert einer ``BelegeFuer`` als Liste, vollständige zuerst."""
    liste = [beleg] if isinstance(beleg, dict) else list(beleg or [])
    return sorted(liste, key=lambda b: not b.get("vollstaendig", True))


def belastbare_zeilen(modell: dict) -> list[dict]:
    """Die belastbaren Preiszeilen eines Modells (``preis_anzeige``)."""
    karten = [*modell.get("zeilen_band", []), *modell.get("zeilen_ohne_band", [])]
    return [k for k in karten if preis_anzeige(k).get("belastbar")]


KUNDENGRUPPE = "kundengruppe"
"""Stufenschlüssel einer Kundengruppen-Zeile (Young) ohne Tarifstufe: er ist keine
Stufe des Katalogs, die Zeile gehört damit zu keiner gewählten."""


def kombi(karte: dict) -> str:
    """``Band:Laufzeit-Ansicht`` einer Preiszeile, wie die Seite sie blendet.

    Dieselben Felder wie ``data-band`` und ``data-lz`` der Bündelzeile; leer heißt
    „unter jeder Wahl sichtbar“ (``app.js`` ``stelleZeilen``). Eine Kundengruppen-Zeile
    ohne Stufe (Telekom Young: Datenvolumen nicht erhoben) steht unter keiner Stufe
    (Abnahme 24.11.2026: vorher unter jeder, alle 18 Folgen).
    """
    band = karte.get("band") or (KUNDENGRUPPE if karte.get("nur_kundengruppe") else "")
    return f"{band}:{karte.get('laufzeit_sichtbar') or ''}"


def ergaenze_paare(
    paare: list[dict],
    modell: dict,
    fuer: BelegeFuer,
    gruende: dict[tuple[str, str], tuple[str, str]] | None = None,
) -> list[dict]:
    """Jedes Paar nennt seine Preiszeilen mit eigenem Bild (Gerät, Tarif, Raten, Preis).

    ``zeilen_mit`` und ``zeilen_gesamt`` zählen die belastbaren Zeilen des Paares,
    ``zeilenbilder`` sind die Belege (je mit ``kombi``; eine Zeile mit zwei Belegen
    steht zweimal, der vollständige zuerst, ``vollstaendig``), ``kombis`` nennt alle
    Kombinationen (Band:Laufzeit) des Paares, damit die Seite bei der Wahl einer
    Kombination ohne Bild den Vermerk zeigt statt eines anderen Bildes; ohne eine
    belegte Zeile nennt ``zeilen_grund`` (wenn bekannt) den laienverständlichen Satz,
    warum das Bild des Paares keiner Zeile zugeordnet wird (``grund_satz``) - EINE
    Zeile auf der Seite, verschieden von „kein Bild überhaupt“ (UI-D-1717,
    17.11.2026, Antonios Befund: der Grund darf nicht verschwinden).
    """
    gesamt: dict[str, int] = defaultdict(int)
    kombis: dict[str, set[str]] = defaultdict(set)
    bilder: dict[str, list[dict]] = defaultdict(list)
    mit: dict[str, int] = defaultdict(int)
    for karte in belastbare_zeilen(modell):
        schluessel = anbieter_schluessel(karte.get("anbieter") or "")
        gesamt[schluessel] += 1
        kombis[schluessel].add(kombi(karte))
        belege = belege_der(fuer(karte))
        mit[schluessel] += 1 if belege else 0
        for beleg in belege:
            bilder[schluessel].append(
                {
                    "geraet": karte.get("geraet"),
                    "tarif": karte.get("tarif"),
                    "raten_text": karte.get("raten_text"),
                    "label": karte.get("label"),
                    "gesamt": karte.get("gesamt"),
                    "kombi": kombi(karte),
                    **beleg,
                }
            )
    ergebnis = []
    for paar in paare:
        schluessel = anbieter_schluessel(paar["anbieter"])
        grund, bild_datum = (gruende or {}).get(
            (modell.get("id", ""), schluessel), ("", "")
        )
        ergebnis.append(
            {
                **paar,
                "zeilen_mit": mit[schluessel],
                "zeilen_gesamt": gesamt[schluessel],
                "zeilenbilder": bilder[schluessel],
                "kombis": " ".join(sorted(kombis[schluessel])),
                "zeilen_grund": (
                    ""
                    if bilder[schluessel] or not grund
                    else grund_satz(grund, bild_datum)
                ),
            }
        )
    return ergebnis
