"""Das Raster eines Ansichtsbogens (``beleg_regeln``, ``beleg_bogen``).

Ein Bogen ist ein Upload, und das Stundenlimit des Tokens zählt Uploads. Mit den echten
Bildhöhen eines Klick-Tags (Vodafone Tarifbild bis 1450, 1&1 Kachel bis 1250 hoch)
füllte ein einspaltiger Ansichtsbogen nach 11 bzw. 12 Streifen die 16000 Pixel Höhe:
zwei Uploads je Paar, 672 Aufrufe an einem Tag. Darum stehen die Zellen eines
Ansichtsbogens zeilenweise in so wenigen Spalten wie nötig. Die Spaltenzahl steht nicht
im Dateinamen (1&1: 20 Streifen sind mit dem Namen schon 200 Zeichen lang), sie folgt
aus Anzahl und Zellhöhe (``ansicht_spalten``); ``ANSICHT_RASTER_HOEHE`` gehört deshalb
zum Namensschema und darf sich nie ändern, sonst würden alte Namen im Archiv anders
gelesen. Preisbögen bleiben eine Spalte. Stdlib, kein Netz.
"""

from __future__ import annotations

ANSICHT = "ansicht"
"""Der Schritt der gemeinsamen Streifen (``beleg_ansichten``)."""
ANSICHT_RASTER_HOEHE = 16000
"""Ab dieser Höhe beginnt im Ansichtsbogen die nächste Spalte (WebP erlaubt 16383)."""
SPALTEN_MAX = 4
"""Mehr Spalten hat kein Ansichtsbogen."""
BOGEN_MAX_PIXEL = 20_480_000
"""Größte Fläche eines Bogens (1280 x 16000, der größte Preisbogen bis heute): ein
Browser muss den ganzen Bogen laden, um einen Streifen zu zeigen."""


def ansicht_spalten(anzahl: int, hoehe: int) -> int | None:
    """Spalten eines Ansichtsbogens mit ``anzahl`` Zellen der Höhe ``hoehe``: so wenige,
    dass er nicht höher als ``ANSICHT_RASTER_HOEHE`` wird; ``None``, wenn auch
    ``SPALTEN_MAX`` nicht reichen (oder ohne Zellen)."""
    if anzahl < 1 or hoehe < 1:
        return None
    for spalten in range(1, SPALTEN_MAX + 1):
        if -(-anzahl // spalten) * hoehe <= ANSICHT_RASTER_HOEHE:
            return spalten
    return None


def spalten_von(schritt: str, anzahl: int, hoehe: int) -> int:
    """Spalten eines Bogens: eine, bei einem Ansichtsbogen ``ansicht_spalten``; wirft
    ``ValueError``, wenn er in kein Raster passt."""
    if schritt != ANSICHT:
        return 1
    spalten = ansicht_spalten(anzahl, hoehe)
    if spalten is None:
        raise ValueError(
            f"Ansichtsbogen mit {anzahl} Zellen: mehr als {SPALTEN_MAX} Spalten"
        )
    return spalten


def pruefe_flaeche(anzahl: int, spalten: int, breite: int, hoehe: int) -> None:
    """Wirft ``ValueError``, wenn der Bogen größer als ``BOGEN_MAX_PIXEL`` würde
    (``breite`` und ``hoehe`` sind Maße einer Zelle)."""
    zeilen = -(-anzahl // spalten)
    if breite * spalten * hoehe * zeilen > BOGEN_MAX_PIXEL:
        raise ValueError(f"Bogen größer als {BOGEN_MAX_PIXEL} Pixel")


def zelle(
    nr: int, anzahl: int, spalten: int, breite: int, hoehe: int
) -> dict[str, int]:
    """Lage und Größe der Zelle ``nr`` und des ganzen Bogens (``x``, ``y``, ``b``,
    ``h``, ``bw``, ``bh``); ``breite`` und ``hoehe`` sind Maße einer Zelle."""
    zeilen = -(-anzahl // spalten)
    return {
        "x": (nr % spalten) * breite,
        "y": (nr // spalten) * hoehe,
        "b": breite,
        "h": hoehe,
        "bw": breite * spalten,
        "bh": hoehe * zeilen,
    }
