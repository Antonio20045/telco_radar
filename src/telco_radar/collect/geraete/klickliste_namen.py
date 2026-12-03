"""Der Name einer Kachel aus dem Bestand des Adapter-Laufs (``geraete_db.json``).

Eine besuchte Seite kennt den Namen ihrer Kachel nicht. Fehlt er in den Dateien der
Quelle (``klickliste_kacheln._seiten_des_laufs``), steht er noch in den Listungen: der
Titel der Kachel, davor der Hersteller, dahinter Speicher und Farbe (1&1: „Samsung
Samsung Galaxy S26+ 256 GB cobalt violet“). Rein, ohne Netz.
"""

from __future__ import annotations

import json
import logging
import re
from pathlib import Path

log = logging.getLogger(__name__)

_SPEICHER_UND_FARBE = re.compile(r"\s+\d{1,4}\s*(?:GB|TB)\b.*$", re.IGNORECASE)
BESTAND = Path("data") / "state" / "geraete_db.json"
"""Die Listungen des Adapter-Laufs: ``quelle_url`` und ``titel_roh`` je Listung, der
letzte Ort, an dem der Name der Kachel steht, wenn keine Datei der Quelle ihn kennt."""


def bestandstitel(root: Path) -> dict[str, str]:
    """Der Titel je Produktadresse aus den Listungen des Adapter-Laufs
    (``titel_roh`` ohne Speicher und Farbe, ohne den doppelten Hersteller davor); die
    jüngste Listung gilt. Ohne lesbaren Bestand leer, nie eine Ausnahme."""
    try:
        daten = json.loads((root / BESTAND).read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {}
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as fehler:
        log.warning("Kachelnamen: %s nicht lesbar (%s)", BESTAND.name, fehler)
        return {}
    listungen = daten.get("listungen") if isinstance(daten, dict) else None
    juengste: dict[str, tuple[str, str]] = {}
    for listung in listungen if isinstance(listungen, list) else []:
        if not isinstance(listung, dict):
            continue
        adresse = str(listung.get("quelle_url") or "")
        text = _ohne_speicher_und_farbe(str(listung.get("titel_roh") or ""))
        stand = str(listung.get("last_verified") or "")
        bisher = juengste.get(adresse)
        if adresse and text and (bisher is None or stand > bisher[0]):
            juengste[adresse] = (stand, text)
    return {adresse: text for adresse, (_, text) in juengste.items()}


def _ohne_speicher_und_farbe(titel_roh: str) -> str:
    """„Samsung Samsung Galaxy S26+ 256 GB cobalt violet“ → „Samsung Galaxy S26+“."""
    teile = _SPEICHER_UND_FARBE.sub("", " ".join(titel_roh.split())).split(" ")
    if len(teile) > 1 and teile[0].casefold() == teile[1].casefold():
        teile = teile[1:]
    return " ".join(teile)
