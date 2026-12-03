"""Das Angebot hinter einer Preiszeile: Tarif, Vergleichsstufe, Young, Schritte.

Die Seite zeigt zuerst den Tarif, wie der Anbieter ihn nennt, mit Datenvolumen
(„MagentaMobil S · 90 GB“). Die Vergleichsstufe XS bis XL ist unser Maßstab (nächstes
Volumen der Vodafone-Tarifleiter, ``band_regel.stufe_fuer``), nicht der Name des
Anbieters: ein Tarif „S“ mit Aktionsvolumen 90 GB steht in L. Sie steht darum als
eigenes Merkmal mit ihrer Zuordnung („90 GB → nächste Vodafone-Stufe L (120 GB)“) neben
dem Tarifnamen, nie statt seiner.

Ein Young-Angebot (``kundengruppe`` „young“, ``kundengruppe.py``) trägt
seine Marke („Young · unter 28“); ob es zählt, entscheidet allein die Notbremse
(``geraete_notbremse``, Feld ``nur_kundengruppe``).

Wählt der Link eines Anbieters die gezeigte Kombination nicht vor (``LINK_VORWAHL``),
stehen die Auswahlschritte neben dem Link, gebildet aus den Werten der Zeile. Das
Modul rechnet nichts; jede Zahl kommt fertig aus Karte und Tarifleiter.
"""

from __future__ import annotations

import re
from typing import NamedTuple
from urllib.parse import parse_qs, urlsplit

from ..kundengruppe import alter_unter
from .geraete_preisbeleg import farbe as farbe_aus_buendel_id
from .geraete_tco_band import baender_katalog, gb_text
from .geraete_tco_grafik import euro


class Vorwahl(NamedTuple):
    """Was der Link der Anbieterseite aus der gezeigten Kombination übernimmt."""

    waehlt_vor: bool
    parameter: tuple[str, ...]
    beleg: str


BELEG_KONFIGURATOR_2311 = "Antonio, 23.11.2026: Konfigurator und Link von Hand geprüft"
LINK_VORWAHL: dict[str, Vorwahl] = {
    "telekom": Vorwahl(
        True,
        ("tariffId", "instalmentId"),
        "Der Link wählt nur mit tariffId UND instalmentId vor; "
        + BELEG_KONFIGURATOR_2311,
    ),
    "saturn/mediamarkt": Vorwahl(
        True,
        ("tfi", "ofi", "hwi"),
        "Parameter tfi, ofi, hwi in den Links im Bestand (data/state/geraete_tco.json, "
        "tarife.mediamarkt.de); einige Links tragen nur speicher und tfi",
    ),
    "o2": Vorwahl(
        True,
        ("tarif", "ratenzahlung"),
        "Parameter tarif und ratenzahlung in den Links im Bestand "
        f"(o2online.de); die Kundengruppe setzt o2 zurück; {BELEG_KONFIGURATOR_2311}",
    ),
    "vodafone": Vorwahl(
        False,
        (),
        "Link ist die Produktseite des Geräts; Farbe, Speicher, Raten und Tarif "
        f"werden dort gewählt; {BELEG_KONFIGURATOR_2311}",
    ),
    "congstar": Vorwahl(
        False,
        (),
        f"Link ist die Geräteseite ohne geprüfte Auswahl; {BELEG_KONFIGURATOR_2311}",
    ),
    "1&1": Vorwahl(
        False,
        (),
        "Link öffnet die Geräteseite ohne Vorwahl der Kombination; die Tarifauswahl "
        "gehört zu einem Warenkorb (traceId) und ist kein Link; Live-Abnahme "
        "24.11.2026: der Sitzungslink landete auf der Tarif-Startseite",
    ),
}
"""Welcher Anbieter wählt die Kombination vor, EINE Stelle (Schlüssel: klein
geschrieben, ohne Zusatz hinter „·“). ``parameter`` sind die Angaben, die der Link der
ZEILE tragen muss (``waehlt_vor`` prüft ihn, nicht den Anbieter allein). Ein Anbieter,
der hier fehlt, ist nicht bekannt: für ihn steht keine Schrittfolge (keine Aussage
statt einer geratenen)."""

KUNDENGRUPPE_ZURUECKGESETZT: dict[str, str] = {"o2": "Unter 29 Jahre"}
"""Anbieter, dessen Link die Kundengruppe zurücksetzt, mit dem Wort der Auswahl auf
seiner Seite (o2: ``zielgruppe=studenten`` wird beim Öffnen verworfen; Beleg wie
``BELEG_KONFIGURATOR_2311``). Für ein Young-Angebot dieser Anbieter bleibt die
Kundengruppe ein Schritt."""

VODAFONE_ALTERSFRAGE = "„Bist Du unter {alter}?“ mit „Ja“ beantworten"
"""Vodafone fragt in der Tarifauswahl nach dem Alter; ohne „Ja“ steht kein Young-Tarif
zur Wahl."""

HINWEIS_NICHTS = "Der Link wählt nichts vor. Auf der Anbieterseite:"
HINWEIS_TEILWEISE = (
    "Der Link wählt die Auswahl nicht vollständig vor. Auf der Anbieterseite:"
)
HINWEIS_KUNDENGRUPPE = "Der Link wählt Tarif und Raten vor, nicht die Kundengruppe:"

ZUORDNUNG_NAECHSTE = "{gb} → nächstgelegene Vodafone-Stufe {stufe} ({bereich})"
ZUORDNUNG_GLEICH = "{gb} → Vodafone-Stufe {stufe}"
ZUORDNUNG_UNBEGRENZT = "unbegrenzt → Vodafone-Stufe {stufe}"
UNBEGRENZT = "unbegrenzt"
KENNUNG_SUFFIX = re.compile(r"\s*\([0-9a-f]{6}\)$")
"""Die Kennung, die ein Händler hinter den Tarifnamen setzt („Mobile Unlimited L Promo
(86c594)“): intern Teil des Schlüssels, in der Anzeige nicht der Originalname."""


def anbieter_schluessel(anbieter: str) -> str:
    """„Saturn/MediaMarkt · o2-Netz“ -> „saturn/mediamarkt“, „Telekom“ -> „telekom“."""
    kopf = (anbieter or "").split("·", 1)[0]
    return kopf.replace("\u200b", "").strip().lower()


def tarif_original(tarif: str) -> str:
    """Der Tarifname ohne die Kennung des Händlers (``KENNUNG_SUFFIX``)."""
    return KENNUNG_SUFFIX.sub("", tarif or "")


def _fehlende_parameter(eintrag: Vorwahl, url: str) -> list[str]:
    da = parse_qs(urlsplit(url).query)
    return [p for p in eintrag.parameter if p not in da]


def waehlt_vor(anbieter: str, young: bool = False, url: str = "") -> bool | None:
    """Wählt der Link DIESER ZEILE die gezeigte Kombination vor?

    ``None``: der Anbieter ist nicht erfasst (``LINK_VORWAHL``) oder die Zeile hat
    keinen Link, keine Aussage. Sonst entscheidet die URL: der Anbieter wählt vor und
    alle ``parameter`` stehen im Link. Ein Young-Angebot eines Anbieters in
    ``KUNDENGRUPPE_ZURUECKGESETZT`` wird nie vorgewählt (die Kundengruppe fehlt)."""
    schluessel = anbieter_schluessel(anbieter)
    eintrag = LINK_VORWAHL.get(schluessel)
    if eintrag is None or not (url or "").strip():
        return None
    if young and schluessel in KUNDENGRUPPE_ZURUECKGESETZT:
        return False
    return eintrag.waehlt_vor and not _fehlende_parameter(eintrag, url)


def young_marke(karte: dict) -> str:
    """„Young · unter 28“ (Altersgrenze des Anbieters, wenn bekannt), „Young“ ohne
    Grenze, leer für ein Standardangebot (Notbremse-Feld ``nur_kundengruppe``)."""
    if not karte.get("nur_kundengruppe"):
        return ""
    grenze = alter_unter(karte.get("anbieter") or "")
    return f"Young · unter {grenze}" if grenze else "Young"


KUNDENGRUPPE_WORT = re.compile(r"\s*\b(?:Young|Junge Leute)\b", re.IGNORECASE)
ZUORDNUNG_GRUNDTARIF = "Stufe wie {tarif}"
"""Eine Kundengruppen-Zeile ohne eigenes Volumen trägt die Stufe ihres Grundtarifs
(``band_regel.band_fuer``); die Zeile nennt ihn, nicht ein Volumen."""


def grundtarif_satz(karte: dict, gb, stufe: dict | None) -> str:
    """„Stufe wie MagentaMobil L“ bei geerbter Stufe, sonst leer."""
    if gb is not None or not stufe or not karte.get("nur_kundengruppe"):
        return ""
    name = " ".join(
        KUNDENGRUPPE_WORT.sub("", tarif_original(karte.get("tarif") or "")).split()
    )
    return ZUORDNUNG_GRUNDTARIF.format(tarif=name) if name else ""


def stufe_satz(gb, stufe: dict | None, eigen: bool = False) -> str:
    """Die Zuordnung zur Vergleichsstufe in einer Zeile; leer, wo sie nichts erklärt:
    ohne Stufe, ohne erhobenes Volumen und beim eigenen Tarif (er IST die Stufe)."""
    text = gb_text(gb)
    if not stufe or not text or eigen:
        return ""
    if text == UNBEGRENZT:
        return ZUORDNUNG_UNBEGRENZT.format(stufe=stufe["label"])
    if text == stufe.get("bereich"):
        return ZUORDNUNG_GLEICH.format(gb=text, stufe=stufe["label"])
    return ZUORDNUNG_NAECHSTE.format(
        gb=text, stufe=stufe["label"], bereich=stufe.get("bereich") or "?"
    )


def _farbe(karte: dict) -> str:
    name = farbe_aus_buendel_id(karte.get("buendel_id") or "")
    return "" if name in ("", "ohne farbe") else name.title()


def auswahl(karte: dict, speicher) -> tuple[str, list[str]]:
    """Der Hinweis und die Schritte auf der Anbieterseite, wo der Link der Zeile die
    Kombination nicht vorwählt; sonst ``("", [])``.

    Gebildet aus den Werten der Zeile: Farbe (wenn der Bündelschlüssel sie nennt),
    Speicher, Raten, Tarif. Die Reihenfolge ist die der Anbieterseite (Vodafone: Farbe,
    Speicher, Monatsrate, „Zur Tarifauswahl“, bei Young die Altersfrage, Tarif;
    congstar: Speicher, Zahlung, Tarif; 1&1: Farbe, Speicher, Zahlung, „Weiter zur
    Tarifauswahl“, Tarif; ein Link mit ``tariffFirst`` nennt den Tarif zuerst). Wählt
    der Anbieter vor und fehlt nur ein Parameter oder die Kundengruppe (o2 Young), sind
    es die Schritte der ganzen Auswahl beziehungsweise die der Kundengruppe."""
    anbieter = karte.get("anbieter") or ""
    young = bool(karte.get("nur_kundengruppe"))
    url = karte.get("quelle_url") or ""
    if waehlt_vor(anbieter, young, url) is not False:
        return "", []
    schluessel = anbieter_schluessel(anbieter)
    eintrag = LINK_VORWAHL[schluessel]
    tarif = tarif_original(karte.get("tarif") or "")
    raten = karte.get("raten_laufzeit")
    farbe = _farbe(karte)
    speicher_schritt = f"Speicher {int(speicher)} GB wählen" if speicher else ""
    farbe_schritt = f"Farbe {farbe} wählen" if farbe else ""
    tarif_schritt = f"Tarif {tarif} wählen" if tarif else ""
    gruppe = KUNDENGRUPPE_ZURUECKGESETZT.get(schluessel, "") if young else ""
    gruppe_schritt = f"Kundengruppe „{gruppe}“ wählen" if gruppe else ""
    vollstaendig = not _fehlende_parameter(eintrag, url)
    if not eintrag.waehlt_vor:
        hinweis = HINWEIS_NICHTS
    elif gruppe and vollstaendig:
        hinweis = HINWEIS_KUNDENGRUPPE
    else:
        hinweis = HINWEIS_TEILWEISE
    if schluessel == "vodafone":
        alter = alter_unter(anbieter)
        schritte = [
            farbe_schritt,
            speicher_schritt,
            f"Monatsrate „{raten} Raten“ wählen" if raten else "",
            "„Zur Tarifauswahl“",
            VODAFONE_ALTERSFRAGE.format(alter=alter) if young and alter else "",
            tarif_schritt,
        ]
    elif schluessel == "congstar":
        schritte = [
            farbe_schritt,
            speicher_schritt,
            f"Zahlung „{raten} mtl. Zahlungen“ wählen" if raten else "",
            "„Wähle deinen Tarif“",
            tarif_schritt,
        ]
    elif schluessel == "1&1" and "tariffFirst" in parse_qs(urlsplit(url).query):
        schritte = [
            tarif_schritt,
            farbe_schritt,
            speicher_schritt,
            f"{raten} Monatsraten wählen" if raten else "",
        ]
    elif schluessel == "1&1":
        schritte = [
            farbe_schritt,
            speicher_schritt,
            f"Zahlung „{raten} Monate“ wählen" if raten else "",
            "„Weiter zur Tarifauswahl“",
            tarif_schritt,
        ]
    elif gruppe and vollstaendig:
        schritte = [
            gruppe_schritt,
            f"Tarif {tarif} mit {raten} Raten prüfen" if tarif and raten else "",
        ]
    else:
        schritte = [
            gruppe_schritt,
            farbe_schritt,
            speicher_schritt,
            tarif_schritt,
            f"{raten} Raten wählen" if raten else "",
        ]
    return hinweis, [s for s in schritte if s]


def felder(karte: dict, gb, stufen: dict[str, dict], speicher) -> dict:
    """Die Anzeigefelder einer Karte: ``tarif_anzeige`` (Originalname ohne Kennung),
    ``stufe`` (Name der Vergleichsstufe), ``stufe_satz``, ``young_marke``,
    ``auswahl_hinweis`` und ``auswahlschritte``. ``stufen`` ist
    ``{Schlüssel: {"label", "bereich"}}`` der Tarifleiter."""
    stufe = stufen.get(karte.get("band") or "")
    hinweis, schritte = auswahl(karte, speicher)
    return {
        "tarif_anzeige": tarif_original(karte.get("tarif") or ""),
        "stufe": stufe["label"] if stufe else "",
        "stufe_satz": stufe_satz(gb, stufe, bool(karte.get("eigen")))
        or grundtarif_satz(karte, gb, stufe),
        "young_marke": young_marke(karte),
        "auswahl_hinweis": hinweis,
        "auswahlschritte": schritte,
    }


def _unterscheide(karten: list) -> None:
    """Zwei Zeilen eines Anbieters mit gleichem Anzeigenamen und gleicher Ratenzahl
    unterscheidet der Tarifpreis im Monat, nicht die Kennung des Händlers."""
    je_name: dict[tuple, list] = {}
    for k in karten:
        schluessel = (k.get("anbieter"), k["tarif_anzeige"], k.get("raten_laufzeit"))
        je_name.setdefault(schluessel, []).append(k)
    for gleiche in je_name.values():
        if len(gleiche) < 2:
            continue
        for k in gleiche:
            monat = k.get("buendel_monatlich")
            monat = k.get("monatlich") if monat is None else monat
            if monat is not None:
                k["tarif_anzeige"] += f" · {euro(monat)}/Monat"


def ergaenze(modell: dict, gb_je_tarif: dict, leiter) -> None:
    """Hängt die Anzeigefelder (``felder``) an jede Karte des Modells; ihr ``band`` ist
    gesetzt, ``leiter`` ist die Tarifleiter (``geraete_tco_band.tarifleiter``)."""
    stufen = {b["key"]: b for b in baender_katalog(leiter)}
    for k in modell["karten"]:
        gb = gb_je_tarif.get((k.get("tarif_id") or "").strip())
        k.update(felder(k, gb, stufen, modell.get("speicher")))
    _unterscheide([k for k in modell["karten"] if k.get("sku_id")])
