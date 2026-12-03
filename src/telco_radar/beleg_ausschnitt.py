"""Der Streifen einer Position in einem Bildbogen, wie ihn das Manifest trägt.

``x``, ``y``, ``b``, ``h`` sind Lage und Größe des Streifens im Bogen, ``bw``, ``bh``
die Größe des ganzen Bogens (Pixel); ``beleg_regeln.Bogenname.ausschnitt`` rechnet ihn
aus dem Dateinamen, die Seite zeigt nur diesen Streifen. Stdlib, kein Netz.
"""

from __future__ import annotations

from collections.abc import Mapping

FELDER = ("x", "y", "b", "h", "bw", "bh")


def ausschnitt_gueltig(roh: object) -> dict[str, int] | None:
    """Ein Streifen aus dem Manifest, geprüft: ganze positive Maße, ganz im Bogen;
    sonst ``None`` (fail-closed: lieber kein Bild als ein falscher Ausschnitt)."""
    if not isinstance(roh, Mapping):
        return None
    try:
        werte = {k: roh[k] for k in FELDER}
    except KeyError:
        return None
    if any(type(v) is not int for v in werte.values()):
        return None
    if min(werte["b"], werte["h"], werte["bw"], werte["bh"]) <= 0:
        return None
    if werte["x"] < 0 or werte["y"] < 0:
        return None
    if werte["x"] + werte["b"] > werte["bw"] or werte["y"] + werte["h"] > werte["bh"]:
        return None
    return werte
