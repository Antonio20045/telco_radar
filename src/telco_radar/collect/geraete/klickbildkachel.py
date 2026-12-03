"""Bild des Schritts „Tarif“, wenn der Tarif eine Kachel ist (1&1).

Die Tarifkacheln der Tarifauswahl sind keine Knöpfe: jede wird gelesen, nie geklickt,
und keine trägt eine Markierung. Trägt die Bildregel des Schritts ``kachel`` (Klasse des
Behälters, 1&1: ``tariffbox``), zeigt das Bild die Treffer des ``selektor`` im Behälter
der Kachel (1&1: den Namen der Tarifwelt) und die Kachel der Kombination selbst, die
``stelle``-te Kachel der Lesung, also genau das Element, aus dem die Werte stammen.
Dieses Modul ruft kein Netz und klickt nichts.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from playwright.sync_api import Error as PlaywrightFehler

from .klickbildfolge import schnappe
from .klickbildregeln import aufnahme_css
from .klicktor import kurz

if TYPE_CHECKING:
    from playwright.sync_api import Page

    from .klickbildfolge import Folgebild
    from .klickkarte import Klickkarte
    from .klickkartenteile import Bildregel

GRUND_KEINE_KACHEL = "Kachel der Kombination nicht gefunden"
VORFAHR = "ancestor::*[contains(concat(' ', normalize-space(@class), ' '), ' {} ')][1]"


def lies_kachelbild(
    seite: Page,
    karte: Klickkarte,
    schritt_dimension: tuple[str, str],
    regel: Bildregel,
    stelle: int,
    frist_ms: int,
) -> Folgebild | str:
    """Das Bild des Schritts (``schritt``, ``dimension``) oder der Grund; wirft nie."""
    schritt, dimension = schritt_dimension
    selektor = karte.bildfolge.get(schritt)
    kachel = karte.knoepfe[dimension].selektor
    if selektor is None or kachel is None or regel.kachel is None:
        return GRUND_KEINE_KACHEL
    try:
        treffer = seite.locator(kachel)
        if stelle >= treffer.count():
            return GRUND_KEINE_KACHEL
        eigene = treffer.nth(stelle)
        behaelter = eigene.locator("xpath=" + VORFAHR.format(regel.kachel))
        zeigt = behaelter.locator(selektor).or_(eigene)
    except PlaywrightFehler as fehler:
        return f"Kachel nicht lesbar: {kurz(fehler)}"
    return schnappe(
        seite,
        zeigt,
        schritt,
        frist_ms,
        eigene,
        None,
        regel.hoehe,
        style=aufnahme_css(karte.aufnahme_ohne),
    )
