"""Teile eines Belegs je Preis: Konfigurationsbild, Rohwerte, Messzeit.

Rechnet nichts (Vertrag ``report-rechnet-nur``); die Wahl der Gegenprobe steht in
``gegenprobe_belege``, die Liste der aufbewahrten Bilder in ``gegenprobe_ablage``.
Das Konfigurationsbild ist das Bild der Gegenprobe (Modulkopf von
``geraete_preisbeleg``); fehlt es, nennt ``konfig`` den Grund. ``ordnet_zu``: das Bild
zeigt Gerät, Speicher, Tarif, Raten (soweit das Bündel sie hat) und Preis
(``gegenprobe_belege.bild_ganz``); sonst ist es kein Beleg dieser Zeile, die Vorlage
sagt das und nennt, was fehlt. Liegt das Bild in einem Bogen (``gegenprobe_boegen``),
trägt das Konfigurationsbild den ``ausschnitt`` der Zeile (aus dem Namen des Bogens);
fehlt ihre Kennung dort, gibt es kein Bild und den Grund, nie den Streifen einer
anderen Zeile.
"""

from __future__ import annotations

from collections.abc import Mapping
from datetime import datetime
from zoneinfo import ZoneInfo

from .. import gegenprobe as gp
from .. import gegenprobe_belege as gb
from ..gegenprobe_ablage import Liste
from ..gegenprobe_boegen import ausschnitt_der_zeile
from .geraete_tco_grafik import euro

ZEITZONE = ZoneInfo("Europe/Berlin")

ROH_HOECHSTENS = 8
"""So viele gelesene Zeilen der Seite stehen am Beleg."""


def datum_de(iso: str | None) -> str:
    """„20.11.2026“ aus „2026-11-20“; leer bleibt leer."""
    if not iso:
        return ""
    jahr, monat, tag = iso[:10].split("-")
    return f"{tag}.{monat}.{jahr}"


def uhrzeit(iso: str | None) -> str:
    """„17:34 Uhr“ (Berlin) aus einem ISO-Zeitpunkt mit Zone; sonst leer."""
    if not iso:
        return ""
    try:
        zeit = datetime.fromisoformat(iso)
    except ValueError:
        return ""
    if zeit.tzinfo is None:
        return ""
    return f"{zeit.astimezone(ZEITZONE):%H:%M} Uhr"


def zeitpunkt(iso: str | None) -> str:
    """„20.11.2026, 03:48 Uhr“ (Berlin) aus einem ISO-Zeitpunkt; sonst leer."""
    if not uhrzeit(iso):
        return ""
    zeit = datetime.fromisoformat(iso or "").astimezone(ZEITZONE)
    return f"{zeit:%d.%m.%Y, %H:%M} Uhr"


def rohwerte(posten: Mapping | None) -> list[str]:
    """Die gespeicherten Posten der Messung („Tarif monatlich: 24,99 €“), wie der
    Sammler sie las; ein fehlender Anschlusspreis steht als „fehlt“."""
    out = []
    for feld in gp.FELDER:
        wert = (posten or {}).get(feld)
        name = gp.FELDNAMEN[feld]
        if wert is not None:
            out.append(f"{name}: {wert if feld in gp.GANZZAHLFELDER else euro(wert)}")
        elif feld == "anschlusspreis" and posten:
            out.append(f"{name}: fehlt")
    return out


def seite_roh(e: gp.Ergebnis | None) -> list[str]:
    """Was die Gegenprobe auf der Seite las, mit deren Beschriftung."""
    roh = (e.gelesen or {}).get("roh") if e is not None else None
    return [f"{k}: {v}" for k, v in (roh or {}).items()][:ROH_HOECHSTENS]


GRUND_NUR_PREIS = "nur Preisbereich (Aufnahme vor dem 22.11.2026)"
GRUND_ANDERE_ZEILE = "Bild der Seite, nicht der Zeile"
GRUND_NICHT_GANZ = "Preis nicht ganz bestätigt"
GRUND_ABWEICHT = "Preis weicht ab"
GRUND_AUSWAHL = "Bild zeigt die Auswahl nicht"


def grund_ohne_beleg(e: gp.Ergebnis) -> str:
    """Warum das Bild dieser Gegenprobe die Zeile nicht belegt (``zeigt_die_zeile``),
    in Alltagsworten; leer, wenn es sie belegt. DIE Stelle für Zeile und Verlauf."""
    if gb.zeigt_die_zeile(e):
        return ""
    if e.bild_ohne:
        return f"nicht im Bild: {', '.join(e.bild_ohne)}"
    if e.bild_zeigt is None:
        return GRUND_NUR_PREIS
    if not gb.bild_ganz(e):
        return GRUND_AUSWAHL
    if e.status not in gp.GEPRUEFT:
        return GRUND_ANDERE_ZEILE
    return GRUND_ABWEICHT if e.status == gp.ABWEICHEND else GRUND_NICHT_GANZ


def konfig(
    e: gp.Ergebnis | None,
    liste: Liste | None = None,
    datum: str = "",
    ohne_probe: str = gb.GRUND_KEINE,
) -> tuple[dict | None, str]:
    """(Konfigurationsbild, Grund ohne Bild) einer Gegenprobe (Modulkopf); ``datum``
    ist der Stand der Seite (die Liste des Belege-Manifests, ``liste``)."""
    if e is None:
        return None, ohne_probe
    if e.status == gp.NICHT_GEGENGEPRUEFT:
        return None, f"nicht geöffnet ({e.grund})"
    if not e.bild:
        return None, e.bild_fehlt or gb.GRUND_OHNE_BILD
    if liste is not None and not liste.vorhanden(e.bild, gb.MINDEST_TAGE):
        return None, gb.GRUND_GELOESCHT
    ausschnitt, grund = ausschnitt_der_zeile(e.buendel_id, e.datum, e.bild)
    if grund:
        return None, grund
    return {
        "url": e.bild,
        "ausschnitt": ausschnitt,
        "datum": datum_de(e.datum),
        "art": "Gegenprobe" if e.status in gp.GEPRUEFT else "Versuch",
        "zeigt": ", ".join(e.bild_zeigt or []),
        "ohne": ", ".join(e.bild_ohne or []),
        "scheiben": e.bild_scheiben,
        "nur_preis": e.bild_zeigt is None,
        "ordnet_zu": gb.bild_ganz(e),
        "grund": grund_ohne_beleg(e),
    }, ""


def messzeit(abgerufen_am: str, e: gp.Ergebnis | None) -> str:
    """Messtag des Sammlers, mit Uhrzeit, wenn die Gegenprobe den Messlauf kennt."""
    if e is not None and e.gemessen_um and e.gemessen_um[:10] == abgerufen_am:
        return zeitpunkt(e.gemessen_um) or datum_de(abgerufen_am)
    return datum_de(abgerufen_am)
