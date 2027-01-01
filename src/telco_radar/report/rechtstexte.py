"""Impressum und Datenschutzerklaerung.

Die Texte liegen als Markdown unter `content/legal/`; wer eine Anschrift
nachtraegt, aendert nur dort. Eine offene Stelle steht als Platzhalter
`{{ANSCHRIFT}}` im Text: die Seite wird trotzdem gebaut und nennt sie sichtbar.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

_PLATZHALTER = re.compile(r"\{\{([A-ZÄÖÜ_]+)\}\}")

_LUECKENTEXT = "— noch nicht eingetragen —"

SEITEN = {
    "impressum": ("impressum.md", "Impressum"),
    "datenschutz": ("datenschutz.md", "Datenschutzerklärung"),
}


@dataclass
class Rechtstext:
    schluessel: str
    titel: str
    markdown: str
    luecken: list[str] = field(default_factory=list)


def _legal_dir(root: Path) -> Path:
    return Path(root) / "content" / "legal"


def lade(root: Path, schluessel: str) -> Rechtstext | None:
    """Einen Rechtstext laden. `None`, wenn die Datei fehlt.

    Eine fehlende Datei kippt keine Seite - sie fuehrt zu genau demselben
    Zustand wie ein offener Platzhalter: die Schwelle ist nicht erreicht.
    """
    datei_name, titel = SEITEN[schluessel]
    datei = _legal_dir(root) / datei_name
    if not datei.exists():
        return None
    roh = datei.read_text(encoding="utf-8")
    luecken = sorted(set(_PLATZHALTER.findall(roh)))
    text = _PLATZHALTER.sub(_LUECKENTEXT, roh)
    text = re.sub(r"\A#\s+.*\n+", "", text)
    return Rechtstext(
        schluessel=schluessel, titel=titel, markdown=text, luecken=luecken
    )


def alle(root: Path) -> list[Rechtstext]:
    vorhanden = (lade(root, s) for s in SEITEN)
    return [t for t in vorhanden if t is not None]


def offene_stellen(root: Path) -> list[tuple[str, str]]:
    """(Seite, Platzhalter) fuer jede offene Stelle - die Arbeitsliste."""
    offen: list[tuple[str, str]] = []
    for schluessel, (datei_name, _) in SEITEN.items():
        text = lade(root, schluessel)
        if text is None:
            offen.append((schluessel, f"Datei fehlt: content/legal/{datei_name}"))
            continue
        offen.extend((schluessel, name) for name in text.luecken)
    return offen
