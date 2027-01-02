"""Lässt die KI aus dem Text einer Aktionsseite die laufenden Angebote lesen."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from ..textwerkzeug import extract_json
from .anbieterseite import Anbieterseite, Link

MAX_ANGEBOTE = 6
MAX_ZEICHEN_AN_DIE_KI = 10_000

_ANWEISUNG = """\
Du extrahierst fuer ein internes Vodafone-Wettbewerbsbriefing die aktuell
laufenden Tarif-, Rabatt- und Kampagnenangebote von {brand} in Deutschland
(Kategorie: Preis-/Promo-Aktionen - NICHT Netzausbau, NICHT
Unternehmens-Differenzierung jenseits des Preises).

Du bekommst den Klartext der oeffentlichen Aktions-/Tarifseite von {brand}.
Gib NUR Eintraege zurueck, die ein KONKRETES, aktuell beworbenes Angebot fuer
Endkunden beschreiben (Tarifrabatt, Startguthaben, Datenvolumen-Bonus,
Geraete-Bundle, saisonale Aktion, Wechsler-Praemie). VERWIRF Navigations-/
Menuereste, rechtliche Fussnoten, Cookie-Hinweise, allgemeine
Markenaussagen ohne konkretes Angebot und alles, was nicht wie ein Angebot
fuer Endkunden aussieht.

NUR MOBILFUNK. Verwirf Festnetz-, DSL-, Kabel- und Glasfaserangebote
(z. B. MagentaZuhause, "Internet fuer Zuhause", Homespot-/Router-Tarife) -
dieses Segment wird bewusst nicht beobachtet. Mobile Datentarife fuer
Tablet, Smartwatch oder Multi-SIM gehoeren dagegen dazu.

Erfinde NIE einen Preis, Rabattbetrag oder ein Enddatum, das nicht woertlich
oder eindeutig sinngemaess im Text steht. Wenn kein Enddatum genannt wird,
lasse "valid_until" weg (null) - nicht raten. Beschreibe die Mechanik in
eigenen Worten, kurz und laienverstaendlich, statt den Werbetext zu kopieren.

WICHTIG - keine Geraete-/SKU-Liste: Wenn dieselbe Kampagne (gleicher Rabatt,
gleiche Vertragsmechanik) nur mit unterschiedlichen Geraetemodellen oder
Tarifvarianten wiederholt wird (z. B. "iPhone 17 ab X", "Galaxy S26 ab Y",
"Xiaomi ab Z" - alle mit demselben Grundtarif), fasse das zu EINEM Eintrag
zusammen und nenne die Preisspanne oder 1-2 Beispiele in der Beschreibung,
statt jedes Geraetemodell einzeln aufzulisten. Ziel ist eine kleine Zahl klar
unterscheidbarer Aktionen pro Anbieter (typischerweise 1-6), keine
SKU-fuer-SKU-Liste - das Ergebnis muss sich auf einen Blick ueberblicken
lassen.

Pro gueltigem Eintrag:
- "headline": kurzer Titel des Angebots auf Deutsch (max. 12 Woerter)
- "description": 1-2 Saetze auf Deutsch, was das Angebot konkret ist
- "valid_until": Enddatum/Gueltigkeitszeitraum, GENAU wie im Text angegeben,
  sonst null

Wenn die Seite KEIN erkennbares Angebot mehr enthaelt oder nur Navigation
zeigt, gib [] zurueck. Antworte AUSSCHLIESSLICH mit einem JSON-Array, kein
weiterer Text.
"""

_ANWEISUNG_LINKS = """

Zusaetzlich bekommst du unten eine NUMMERIERTE LISTE echter Links von dieser
Seite ("LINK-KANDIDATEN"). Wenn einer dieser Kandidaten eindeutig und
konkret auf die Detailseite GENAU DIESES Angebots verweist (nicht nur
allgemein auf die Marken-/Uebersichtsseite), gib zusaetzlich
"link_index": <Nummer> zurueck. Nutze IMMER eine Nummer aus der Liste, NIE
eine selbst erdachte oder veraenderte URL. Bist du unsicher, welcher
Kandidat passt, oder passt keiner wirklich zu diesem konkreten Angebot,
lasse "link_index" ganz weg (oder setze null) - raten ist schlimmer als
gar keinen Link vorzuschlagen."""


def lies_angebote(
    marke: str, seite: Anbieterseite, url: str, frage: Callable[[str, str], str]
) -> list[dict[str, Any]]:
    """Die Angebote der Seite; ``url`` gilt, wo die KI keinen eigenen Link nennt.

    Eine leere Liste heißt: Hier läuft keine Aktion. Scheitert die KI oder ist ihre
    Antwort keine Liste, wirft der Aufruf, damit die Seite als ungelesen gilt.
    """
    anweisung = _ANWEISUNG.format(brand=marke)
    text = seite.text[:MAX_ZEICHEN_AN_DIE_KI]
    if seite.links:
        anweisung += _ANWEISUNG_LINKS
        liste = (
            f'{nr}. "{link.text[:120]}" -> {link.url}'
            for nr, link in enumerate(seite.links, 1)
        )
        text += "\n\nLINK-KANDIDATEN:\n" + "\n".join(liste)
    zeilen = extract_json(frage(anweisung, text))
    if not isinstance(zeilen, list):
        raise ValueError("KI-Antwort ist keine Liste")
    angebote = [
        {
            "headline": str(z["headline"]).strip(),
            "description": str(z.get("description") or "").strip(),
            "valid_until": str(z["valid_until"]).strip()
            if z.get("valid_until")
            else None,
            "url": _gewaehlter_link(z.get("link_index"), seite.links) or url,
        }
        for z in zeilen
        if isinstance(z, dict) and str(z.get("headline") or "").strip()
    ]
    return angebote[:MAX_ANGEBOTE]


def _gewaehlter_link(nummer: object, links: list[Link]) -> str:
    """Nur ein Link der Seite zählt, nie eine Adresse, die die KI selbst nennt."""
    text = str(nummer).strip().removesuffix(".0")
    if text.isdecimal() and 1 <= int(text) <= len(links):
        return links[int(text) - 1].url
    return ""
