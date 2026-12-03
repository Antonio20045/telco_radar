"""Der Index der Zeilenbelege: welche Zeile welches Bild bekommt (``baue_index``).

Regeln und Begründung stehen im Kopf von ``geraete_zeilenbelege``: die Kennung der
``beleg_id`` im Dateinamen des Bilds entscheidet, ein Bild ohne Kennung (alter Bestand)
gilt nach der alten Regel des billigsten, eindeutigen Satzes. Fail-closed: kein Bild
ohne Beweis, und ein Paar, dessen Bilder keiner Zeile gehören, nennt seinen Grund.
"""

from __future__ import annotations

import logging
from collections import defaultdict
from collections.abc import Iterable
from typing import Any

from ..analyze.beleg_position import (
    ABWEICHEND,
    GEBUNDEN,
    GRUND_ABWEICHUNG,
    GRUND_KEIN_KLICKSATZ,
    GRUND_KEINE_ZEILE,
    position_des_bildes,
)
from ..analyze.geraete_pruefstatus import buendel_aus_satz
from ..beleg_bildfolge import fremd_zur_kennung, kennung_der_adresse
from ..beleg_regeln import KENNUNG_BOGEN, KENNUNG_LAENGE, anbieter_schluessel
from ..gegenprobe import FELDER
from ..tarif_model import QUELLE_KLICK
from .geraete_laufzeit import raten_laufzeit
from .geraete_tco_karten import geraet_aus_sku, modell_schluessel
from .geraete_zeilenbelege import (
    GRUND_BILD_FEHLT,
    GRUND_FREMD,
    GRUND_UNLESBAR,
    Zeilenbeleg,
    index_schluessel,
    zeilenhinweis,
)

log = logging.getLogger(__name__)


def _zeilenbeleg(
    schluessel: tuple[str, str], buendel: Any, bild: dict, gebunden: bool = False
) -> Zeilenbeleg:
    folge = bild.get("bildfolge") or ()
    return Zeilenbeleg(
        geraet_id=schluessel[0],
        anbieter_id=schluessel[1],
        sku_id=buendel.sku_id,
        tarif=buendel.tarif_name,
        tarif_id=buendel.tarif_id,
        raten_laufzeit=raten_laufzeit(buendel),
        beleg_id=buendel.beleg_id,
        datum=bild["datum"],
        gross=bool(bild["gross"]),
        url=bild["url"],
        ausschnitt=bild.get("ausschnitt"),
        bildfolge=tuple(folge),
        hinweis=zeilenhinweis(buendel.sku_id, gebunden, buendel.beleg_ohne_preis_ab),
    )


def kennung_des_bilds(bild: dict) -> str | None:
    """Die Kennung der Messung, zu der ein Bild gehört: die im Manifest genannte (ein
    Streifen im Bogen trägt die kurze, mit Folgebildern die volle), sonst die im Namen
    des Einzelbilds; ``None`` bei einem alten Bild ohne Kennung."""
    return bild.get("kennung") or kennung_der_adresse(bild["url"])


def _je_kennung(bilder: list[dict]) -> dict[str, dict]:
    """Die Bilder eines Paares nach Kennung; bei gleicher Kennung das neueste."""
    erg: dict[str, dict] = {}
    for bild in bilder:
        kennung = kennung_des_bilds(bild)
        if kennung is not None:
            erg.setdefault(kennung, bild)
    return erg


def bild_der_messung(je_kennung: dict[str, dict], beleg_id: str) -> dict | None:
    """Das Bild einer Messung: das mit ihrer vollen Kennung, sonst ein Streifen im Bogen
    mit der kurzen. Eine Verwechslung ist ausgeschlossen: ``fremd_zur_kennung`` prüft
    den Namen des Bogens gegen die Kennung der Zeile."""
    return je_kennung.get(beleg_id[:KENNUNG_LAENGE]) or je_kennung.get(
        beleg_id[:KENNUNG_BOGEN]
    )


def baue_index(
    saetze: Iterable[dict[str, Any]],
    bilder_je_paar: dict[tuple[str, str], list[dict]],
    katalog: Any,
) -> tuple[dict[str, Zeilenbeleg], dict[tuple[str, str], tuple[str, str]]]:
    """``index_schluessel`` zu ``Zeilenbeleg``; je Paar Grund und Bilddatum, warum keine
    Zeile belegt ist (``grund_satz`` übersetzt den Grund für die Seite).

    ``bilder_je_paar`` sind die angezeigten Bilder je (Gerät, Anbieter), neueste zuerst
    (``geraete_belege.sortiert_je_preis``), auch mehrere je Tag. Der Grund steht nur für
    ein Paar, dessen Bilder keiner Zeile zugeordnet wurden.
    """
    gruppen, mit_beleg, abweichend = _saetze_je_paar(saetze, katalog)
    index: dict[str, Zeilenbeleg] = {}
    gruende: dict[tuple[str, str], tuple[str, str]] = {}
    for schluessel, bilder in bilder_je_paar.items():
        if not bilder:
            continue
        zeilen_des_paares = mit_beleg.get(schluessel, [])
        treffer, unlesbar, fremd = _ordne_zeilen(
            schluessel, zeilen_des_paares, _je_kennung(bilder), index
        )
        neuestes = bilder[0]
        if kennung_des_bilds(neuestes) is None:
            treffer += _alte_regel(schluessel, gruppen, neuestes, index, gruende)
            hat_messung = bool(zeilen_des_paares) or schluessel in abweichend
            alt = gruende.get(schluessel, ("", ""))[0]
            if treffer or (alt == GRUND_KEIN_KLICKSATZ and hat_messung):
                gruende.pop(schluessel, None)
        if treffer or schluessel in gruende:
            continue
        if schluessel in abweichend and not zeilen_des_paares:
            grund = GRUND_ABWEICHUNG
        elif unlesbar:
            grund = GRUND_UNLESBAR
        elif fremd:
            grund = GRUND_FREMD
        elif zeilen_des_paares:
            grund = GRUND_BILD_FEHLT
        else:
            grund = GRUND_KEINE_ZEILE
        log.info("Zeilenbeleg %s: %s", schluessel, grund)
        gruende[schluessel] = (grund, neuestes["datum"])
    return index, gruende


def _saetze_je_paar(
    saetze: Iterable[dict[str, Any]], katalog: Any
) -> tuple[
    dict[tuple[str, str], list[dict[str, Any]]],
    dict[tuple[str, str], list[dict[str, Any]]],
    set[tuple[str, str]],
]:
    """Die Bestandssätze je Paar: alle Klick-Sätze (alte Regel), die Sätze, die ein Bild
    tragen dürfen (Klick oder gebunden, mit ``beleg_id``), und die Paare mit einer
    abweichenden Klick-Messung."""
    gruppen: dict[tuple[str, str], list[dict[str, Any]]] = defaultdict(list)
    mit_beleg: dict[tuple[str, str], list[dict[str, Any]]] = defaultdict(list)
    abweichend: set[tuple[str, str]] = set()
    for satz in saetze:
        klick = satz.get("quelle_art") == QUELLE_KLICK
        status = satz.get("beleg_status")
        if not (klick or status in (GEBUNDEN, ABWEICHEND)):
            continue
        geraet, speicher = geraet_aus_sku(str(satz.get("sku_id") or ""), katalog)
        if not geraet:
            continue
        schluessel = (
            modell_schluessel(geraet, speicher),
            anbieter_schluessel(str(satz.get("anbieter") or "")),
        )
        if klick:
            gruppen[schluessel].append(satz)
        if satz.get("beleg_id") and (klick or status == GEBUNDEN):
            mit_beleg[schluessel].append(satz)
        elif status == ABWEICHEND:
            abweichend.add(schluessel)
    return gruppen, mit_beleg, abweichend


FARBLOS = "-ohne-farbe"


def _farblose_messungen(saetze: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    """Die Klick-Sätze ohne Farbe je ``beleg_id``: die Messung, deren Bild die
    Farbvarianten desselben Angebots teilen (Telekom Duo: „...-nachthimmel“ und
    „...-ohne-farbe“ tragen dieselbe Kennung)."""
    return {
        str(s["beleg_id"]): s
        for s in saetze
        if s.get("quelle_art") == QUELLE_KLICK
        and str(s.get("sku_id") or "").endswith(FARBLOS)
    }


def _farbmessung(satz: dict[str, Any], farblos: dict[str, dict]) -> bool | None:
    """Teilt der Klick-Satz mit Farbe die Messung der farblosen Zeile seiner Kennung?
    ``True``: gleiche Posten (Tarif, Laufzeit, alle Preise), das Bild gilt mit dem
    Hinweis „Farbe nicht erfasst“; ``None``: der Satz hat dieselbe Kennung, aber andere
    Posten, er bekommt kein Bild und nimmt der farblosen Zeile ihres nicht weg;
    ``False``: kein solcher Fall (andere Regel)."""
    ref = farblos.get(str(satz.get("beleg_id") or ""))
    if ref is None or satz.get("quelle_art") != QUELLE_KLICK or ref is satz:
        return False
    if str(satz.get("sku_id") or "").endswith(FARBLOS):
        return False
    gleich = all(
        satz.get(f) == ref.get(f)
        for f in (*FELDER, "tarif_name", "tarif_id", "anbieter", "zustand")
    )
    return True if gleich else None


def _ordne_zeilen(
    schluessel: tuple[str, str],
    zeilen_des_paares: list[dict[str, Any]],
    je_kennung: dict[str, dict],
    index: dict[str, Zeilenbeleg],
) -> tuple[int, int, int]:
    """Hängt jeder Zeile des Paares das Bild ihrer Kennung an; gibt die Zahl der
    Zeilen mit Bild, der unlesbaren Sätze und der abgelehnten Bilder zurück."""
    treffer = unlesbar = fremd = 0
    farblos = _farblose_messungen(zeilen_des_paares)
    for satz in zeilen_des_paares:
        bild = bild_der_messung(je_kennung, str(satz["beleg_id"]))
        if bild is None:
            continue
        try:
            buendel = buendel_aus_satz(satz)
        except (TypeError, ValueError, KeyError) as fehler:
            log.warning("Zeilenbeleg %s: Bildsatz unlesbar: %s", schluessel, fehler)
            unlesbar += 1
            continue
        folge = bild.get("bildfolge") or ()
        grund = fremd_zur_kennung(
            bild["url"],
            folge,
            buendel.beleg_id[:KENNUNG_LAENGE],
            bild.get("ausschnitt"),
        )
        if grund:
            log.warning("Zeilenbeleg %s: %s: %s", schluessel, GRUND_FREMD, grund)
            fremd += 1
            continue
        farbe = _farbmessung(satz, farblos)
        if farbe is None:
            log.warning("Zeilenbeleg %s: Farbvariante mit anderen Posten", schluessel)
            continue
        gebunden = satz.get("quelle_art") != QUELLE_KLICK or farbe
        index[index_schluessel(buendel.beleg_id, buendel.sku_id, gebunden)] = (
            _zeilenbeleg(schluessel, buendel, bild, gebunden)
        )
        treffer += 1
    return treffer, unlesbar, fremd


def _alte_regel(
    schluessel: tuple[str, str],
    gruppen: dict[tuple[str, str], list[dict[str, Any]]],
    bild: dict,
    index: dict[str, Zeilenbeleg],
    gruende: dict[tuple[str, str], tuple[str, str]],
) -> int:
    """Ein Bild ohne Kennung (alter Bestand): die Zeile mit den niedrigsten Gesamtkosten
    des Tages, wenn die Wahl eindeutig ist (``position_des_bildes``); sonst der Grund.
    Gibt 1 zurück, wenn eine Zeile ein Bild bekam."""
    wahl = position_des_bildes(gruppen.get(schluessel, []), bild["datum"])
    if wahl.satz is None:
        gruende[schluessel] = (wahl.grund, bild["datum"])
        return 0
    try:
        buendel = buendel_aus_satz(wahl.satz)
    except (TypeError, ValueError, KeyError) as fehler:
        log.warning("Zeilenbeleg %s: Bildsatz unlesbar: %s", schluessel, fehler)
        gruende[schluessel] = (GRUND_UNLESBAR, bild["datum"])
        return 0
    folge = bild.get("bildfolge") or ()
    fremd = fremd_zur_kennung(bild["url"], folge, buendel.beleg_id[:KENNUNG_LAENGE])
    if fremd:
        log.warning("Zeilenbeleg %s: %s: %s", schluessel, GRUND_FREMD, fremd)
        gruende[schluessel] = (GRUND_FREMD, bild["datum"])
        return 0
    index.setdefault(
        index_schluessel(buendel.beleg_id, buendel.sku_id, False),
        _zeilenbeleg(schluessel, buendel, bild),
    )
    return 1
