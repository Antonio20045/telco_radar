"""Besonderheiten je Schritt der Bildfolge in der Klick-Karte (``bildfolge``).

Neben ``selektor`` und ``zeigt_wert`` (``klickquellenleser.lies_bildfolge``) kennt ein
Schritt ``vorab`` (Bild auf der Startseite vor dem Weiter-Klick), ``zeigt_nachweis``
(das Bild muss den Wert dieses Nachweises der Preisantwort nennen) und ``hoehe``
(höchste Höhe des Ausschnitts in Pixel), dazu ``kachel`` und ``text_aus`` (1&1,
``Bildregel``). Dazu ``aufnahme_ohne`` (Kopf der Karte): schwebende Elemente, die nur
für die Dauer einer Aufnahme unsichtbar sind. Dieses Modul liest nur die Karte, kein
Netz.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from typing import TYPE_CHECKING

from .klickkartenteile import BILDFOLGE_SCHRITTE, Bildregel

if TYPE_CHECKING:
    from .klickkartenleser import Kartenleser

GRUND_HOEHE = "erwartet eine ganze Zahl von 1 bis 3000"
HOECHSTE_HOEHE_KARTE = 3000
REGELTEILE = (
    "selektor",
    "zeigt_wert",
    "vorab",
    "zeigt_nachweis",
    "hoehe",
    "kachel",
    "text_aus",
)
KLASSE = re.compile(r"[A-Za-z0-9_-]+")
GRUND_KLASSE = "erwartet einen Klassennamen"
GRUND_SELEKTOR = "erwartet einen CSS-Selektor als Text"


def lies_bildregeln(leser: Kartenleser, roh: object) -> dict[str, Bildregel]:
    """Die Regeln je Schritt; ein Schritt ohne eine der drei Angaben hat keine."""
    if roh is None:
        return {}
    regeln: dict[str, Bildregel] = {}
    for schritt, wert in leser.zuordnung(roh, "bildfolge", BILDFOLGE_SCHRITTE).items():
        if not isinstance(wert, Mapping) or "ohne" in wert:
            continue
        ort = f"bildfolge.{schritt}"
        teile = leser.zuordnung(wert, ort, REGELTEILE)
        hoehe = teile.get("hoehe")
        if hoehe is not None and (
            type(hoehe) is not int or not 0 < hoehe <= HOECHSTE_HOEHE_KARTE
        ):
            raise leser.fehler(f"{ort}.hoehe", GRUND_HOEHE)
        regel = Bildregel(
            vorab=leser.schalter(teile, "vorab", ort),
            nachweis=leser.wahlweise_text(teile, "zeigt_nachweis", ort),
            hoehe=hoehe,
            kachel=leser.wahlweise_text(teile, "kachel", ort),
            text_aus=leser.wahlweise_text(teile, "text_aus", ort),
        )
        if regel.kachel and not KLASSE.fullmatch(regel.kachel):
            raise leser.fehler(f"{ort}.kachel", GRUND_KLASSE)
        if regel != Bildregel():
            regeln[schritt] = regel
    return regeln


def lies_aufnahme_ohne(leser: Kartenleser, roh: object) -> tuple[str, ...]:
    """Die Selektoren aus ``aufnahme_ohne`` (Liste nicht leerer Texte); ohne das Feld
    keine."""
    if roh is None:
        return ()
    selektoren = leser.liste(roh, "aufnahme_ohne")
    for stelle, selektor in enumerate(selektoren):
        if not isinstance(selektor, str) or not selektor.strip():
            raise leser.fehler(f"aufnahme_ohne.{stelle}", GRUND_SELEKTOR)
    return tuple(s.strip() for s in selektoren)


def aufnahme_css(selektoren: tuple[str, ...]) -> str | None:
    """Das Stylesheet für ``Page.screenshot(style=...)``: jeder Selektor macht sein
    Element unsichtbar (``visibility: hidden``, der Platz bleibt, nichts rückt nach),
    nur für diese Aufnahme; Playwright nimmt es danach selbst wieder weg. Eine Regel je
    Selektor, denn ein ungültiger kippte sonst die ganze Liste. Ohne Selektoren
    ``None``.

    Das schwebende Chat-Symbol von Vodafone verdeckte den Preis im Beweisbild. Es
    verbirgt nichts vor dem Anbieter: die Seite lädt und zeigt es dem Browser wie
    immer, es ist keine Tarnung und umgeht keinen Bot-Schutz."""
    if not selektoren:
        return None
    return "\n".join(f"{s} {{ visibility: hidden !important; }}" for s in selektoren)
