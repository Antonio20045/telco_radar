"""Die Ansichten einer Position im Manifest: gemeinsame Streifen im Ansichts-Bogen.

Die Bilder der Schritte vor dem Preis (Produktseite, Tarifauswahl) gleichen sich: alle
sieben Tarifkacheln einer 1&1-Startseite haben dieselbe Produktseite. Sie liegen darum
nur einmal als Streifen in einem Bogen ``…__bogen-ansicht__…`` des (Gerät, Anbieter,
Tag) (``beleg_bogen``, ``ANSICHT``); der Streifen heißt nach seinem Inhalt
(``klickbildfolge.ANSICHT_LAENGE`` Zeichen SHA-256 des Bilds). Welche Position welchen
Streifen nutzt, steht nicht im Dateinamen, sondern im Klick-Ergebnis der Position
(``bildfolge[i].ansicht``, ``beleg_folgen``; je Tag gesichert in ``beleg_zuordnung``).
Bögen im Format von PR 231 (``…__bogen-<schritt>__…``, ein Streifen je Position) liest
``ansicht_schritte`` weiter. Ein Streifen gilt nur für Positionen desselben Paares und
Tages, denn er liegt im Bogen dieses Paares; fehlt er im Release, fehlt der Schritt mit
Grund. ``ansichten`` ist
``Schritt -> (Gerät, Anbieter, Tag) -> Kennung -> {url, ausschnitt, gross}``, bei den
Bögen unter dem Schritt ``ANSICHT``. Kein Netz.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from .beleg_folgen import Folgeninfo
from .beleg_raster import ANSICHT
from .beleg_regeln import KENNUNG_ANSICHT

Paar = tuple[str, str, str]
Ansichten = Mapping[str, Mapping[Paar, Mapping[str, dict[str, Any]]]]


def ansicht_schritte(
    ansichten: Ansichten, paar: Paar, kennungen: Mapping[str, str], kurz: str
) -> tuple[dict[str, str], dict[str, dict[str, int]], dict[str, str]]:
    """Adresse und Streifen je Schritt, dessen Bild im Bogen des Paares liegt, und die
    Kennung der gemeinsamen Streifen unter ihnen.

    ``kennungen``: Schritt -> Kennung aus dem Klick-Ergebnis; sie nennt den Streifen im
    Ansichts-Bogen (``ANSICHT``). Fehlt er dort, gilt der Streifen der Position ``kurz``
    in einem Bogen dieses Schritts (``…__bogen-<schritt>__…``, Format von PR 231 bis
    23.11.2026, noch im Release: nichts geht verloren)."""
    je_paar = ansichten.get(ANSICHT, {}).get(paar, {})
    adressen: dict[str, str] = {}
    streifen: dict[str, dict[str, int]] = {}
    geteilt: dict[str, str] = {}
    for schritt, kennung in kennungen.items():
        stelle = je_paar.get(kennung[:KENNUNG_ANSICHT])
        if stelle is not None:
            adressen[schritt] = stelle["url"]
            streifen[schritt] = stelle["ausschnitt"]
            geteilt[schritt] = kennung
    for schritt, je_schritt in ansichten.items():
        stelle = je_schritt.get(paar, {}).get(kurz)
        if schritt != ANSICHT and schritt not in adressen and stelle is not None:
            adressen[schritt] = stelle["url"]
            streifen[schritt] = stelle["ausschnitt"]
    return adressen, streifen, geteilt


def info_der_position(
    folgen: Mapping[str, Folgeninfo], kennung: str, kurz: str
) -> Folgeninfo | None:
    """Text und Lückengründe der Position: nach voller Kennung, sonst nach der kurzen,
    wenn genau eine Messung so beginnt (mehrere gelten als unbeweisbar)."""
    if kennung in folgen:
        return folgen[kennung]
    treffer = [k for k in folgen if k.startswith(kurz)]
    return folgen[treffer[0]] if len(treffer) == 1 else None
