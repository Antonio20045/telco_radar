"""Leser mit Bildfolge: nimmt die drei Wahl-Schritte auf (``klickbildfolge``).

``Leser`` (``klicklesung``) erbt davon. ``nimm_bildfolge`` läuft einmal je Lesung,
nachdem alle Dimensionen gewählt sind und bevor ein Dialog der Zusammenfassung sie
verdeckt; ``folgefelder`` gibt die Bilder und Lücken dieser Lesung an die Belegquelle
weiter. ``_screenshot`` liest den sichtbaren Text des Preisbereichs unmittelbar vor dem
Bild (``bildtext``): nur Beträge, die dort stehen, nennt der Text des Preisschritts.
Dieses Modul ruft kein Netz.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING, Any

from playwright.sync_api import Error as PlaywrightFehler

from .klickbildfolge import SCHRITT_JE_DIMENSION, TARIF, Folgebild, lies_folge
from .klickbildkachel import lies_kachelbild
from .klickbildregeln import aufnahme_css
from .klickecho import Befund
from .klicktextleser import Textleser
from .klicktor import kurz

if TYPE_CHECKING:
    from playwright.sync_api import Locator, Page

    from .klickkarte import Klickkarte

LUFT_PX = 12
UNTER_KOPF_JS = """(el, luft) => {
  let kopf = 0;
  for (const e of document.querySelectorAll('body *')) {
    const s = getComputedStyle(e);
    if (s.position !== 'fixed' && s.position !== 'sticky') continue;
    const r = e.getBoundingClientRect();
    if (r.height > 0 && r.width > innerWidth / 2 && r.top <= 1 && r.bottom > 0
        && r.bottom < innerHeight / 2) kopf = Math.max(kopf, r.bottom);
  }
  const diff = el.getBoundingClientRect().top - (kopf + luft);
  if (diff < 0) window.scrollBy(0, diff);
}"""
"""Rollt die Seite, bis ``el`` unter der festen oder klebenden Kopfzeile am oberen Rand
beginnt (breiter als das halbe Fenster, höchstens halb so hoch), plus ``luft`` Pixel."""


def unter_kopf(bereich: Locator) -> None:
    """Rollt die Seite, bis ``bereich`` unter einer festen Kopfzeile beginnt; sonst
    verdeckt sie im Screenshot den Preis (1&1: 142 von 994 Bildern am 22.11.2026).
    Es wird nur gerollt, nichts ausgeblendet oder verändert; liegt der Bereich schon
    darunter, geschieht nichts."""
    bereich.evaluate(UNTER_KOPF_JS, LUFT_PX)


class Bildleser(Textleser):
    """Textleser, der die Bilder der Wahl-Schritte der letzten Lesung hält."""

    modell: str | None = None
    folge: Mapping[str, Folgebild] = {}
    folge_fehlt: Mapping[str, str] = {}
    bildtext: str | None = None
    vorbilder: Mapping[str, Folgebild] = {}
    vorluecken: Mapping[str, str] = {}
    tarifname: str | None = None
    aufnahme_style: str | None = None
    """``klickbildregeln.aufnahme_css`` der Karte; ohne ``aufnahme_ohne`` ``None``."""

    def __init__(self, seite: Page, karte: Klickkarte, frist_ms: int) -> None:
        super().__init__(seite, karte, frist_ms)
        self.aufnahme_style = aufnahme_css(karte.aufnahme_ohne)

    def nimm_vorbilder(self, ziel: Mapping[str, str | None]) -> None:
        """Nimmt die Bilder der Schritte auf, die die Karte vor dem Weiter-Klick
        aufnimmt (``Bildregel.vorab``); sie gelten für jede Kachel dieser Startseite
        und ersetzen die der Startseite davor."""
        self.vorbilder, self.vorluecken = lies_folge(
            self.seite, self.karte, ziel, self.frist_ms, vorab=True
        )

    def nimm_bildfolge(
        self,
        ziel: Mapping[str, str | None],
        nachweise: Mapping[str, str] | None = None,
        stelle: int = 0,
    ) -> None:
        """Nimmt die Bilder für ``ziel`` auf, dazu die der Startseite (``vorbilder``);
        vergisst die der Lesung davor. ``stelle`` ist die Kachel der Lesung (1&1)."""
        bilder, luecken = lies_folge(
            self.seite, self.karte, ziel, self.frist_ms, nachweise=nachweise
        )
        for dimension, schritt in SCHRITT_JE_DIMENSION.items():
            regel = self.karte.bildfolge_regeln.get(schritt)
            if regel is not None and regel.kachel and not regel.vorab:
                ergebnis = lies_kachelbild(
                    self.seite,
                    self.karte,
                    (schritt, dimension),
                    regel,
                    stelle,
                    self.frist_ms,
                )
                if isinstance(ergebnis, str):
                    luecken[schritt] = ergebnis
                else:
                    bilder[schritt] = ergebnis
        regel = self.karte.bildfolge_regeln.get(TARIF)
        name = (regel.nachweis or regel.text_aus) if regel else None
        self.tarifname = (
            (nachweise or {}).get(name) if name and TARIF in bilder else None
        )
        self.folge = {**self.vorbilder, **bilder}
        self.folge_fehlt = {**self.vorluecken, **luecken}

    def folgefelder(self) -> dict[str, Any]:
        """Die Felder der Belegquelle zur Bildfolge."""
        return {
            "folge": self.folge,
            "folge_fehlt": self.folge_fehlt,
            "modell": self.modell,
            "bildtext": self.bildtext,
            "tarifname": self.tarifname,
        }

    def _screenshot(self, bereich: Locator) -> tuple[bytes | None, tuple[Befund, ...]]:
        """Das Bild des Preisbereichs; sein Text wird davor gelesen (``bildtext``).

        Was die Karte unter ``aufnahme_ohne`` nennt, ist nur für diese Aufnahme
        unsichtbar (Chat-Symbol, das den Preis verdeckte)."""
        self.bildtext = None
        try:
            text = self._text(bereich)
            unter_kopf(bereich)
            bild = bereich.screenshot(
                type="png",
                timeout=self.frist_ms,
                style=self.aufnahme_style,
            )
        except PlaywrightFehler as fehler:
            return None, (Befund("screenshot", f"Screenshot fehlt: {kurz(fehler)}"),)
        self.bildtext = text
        return bild, ()
