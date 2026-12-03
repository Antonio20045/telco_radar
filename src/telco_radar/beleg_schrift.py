"""Die Schrift für Texte, die wir selbst in ein Bild zeichnen (Bogen, Montage).

Pillows eingebaute Schrift (``ImageFont.load_default``) hat keine Umlaute: „Gerät und
Speicher gewählt“ stand am 24.11.2026 mit Hohlzeichen im Ansichtsbogen, im
Actions-Runner wie auf dem Mac. Darum zeichnen wir mit der Schrift der Website
(Instrument Sans, OFL, ``report/templates/static/schrift``); Pillow liest sie über
FreeType mit Brotli. Fehlt die Datei oder lässt sie sich nicht lesen, steht eine Warnung
im Protokoll und die eingebaute Schrift springt ein: das Bild entsteht dann trotzdem,
aber ohne Umlaute. Kein Netz, keine Uhr.
"""

from __future__ import annotations

import functools
import logging
from pathlib import Path

from PIL import ImageFont

log = logging.getLogger(__name__)

SCHRIFT_DATEI = (
    Path(__file__).parent
    / "report"
    / "templates"
    / "static"
    / "schrift"
    / "instrument-sans.woff2"
)


@functools.cache
def schrift(groesse: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    """Die Schrift der Website in ``groesse`` Pixel; ersatzweise Pillows eingebaute."""
    try:
        return ImageFont.truetype(str(SCHRIFT_DATEI), groesse)
    except OSError as fehler:
        log.warning(
            "Beschriftungsschrift %s nicht lesbar (%s), Umlaute fehlen im Bild",
            SCHRIFT_DATEI,
            fehler,
        )
    try:
        return ImageFont.load_default(size=groesse)
    except (OSError, TypeError):
        return ImageFont.load_default()
