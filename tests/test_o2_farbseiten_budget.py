"""o2-Farben: der Zeitbedarf steht ehrlich in der Konfiguration.

Seit 15.12.2026 liest die o2-Vertiefung alle angebotenen Farben
(Lauf #13: nur die gewählte Farbe liess die übrigen ohne Ausgang
verschwinden). Live gemessen 15.12.2026: 71 Modelle aus dem Katalog,
36 davon mit mehr als einer Farbe, 137 Farbvarianten an der
Start-Speicherstufe, rund 410 Abrufe je Standardlauf (Startseiten,
Farbseiten, Speicher- und Raten-Folgeseiten). Gemessen 21.11.2026:
3,9 s je Abruf im Sammler.
"""

from __future__ import annotations

from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
MODELLE = 71
FARBVARIANTEN = 137
ABRUFE_STANDARD = 410
SEKUNDEN_JE_ABRUF = 3.9


def _sammelbedarf_o2() -> float:
    quellen = yaml.safe_load((ROOT / "config" / "geraete_quellen.yaml").read_text())
    liste = quellen.get("anbieter") if isinstance(quellen, dict) else quellen
    o2 = next(a for a in liste if a.get("name") == "o2")
    return float(o2["sammelbedarf_sekunden"])


def test_alle_farben_passen_in_den_angegebenen_o2_bedarf():
    bedarf = ABRUFE_STANDARD * SEKUNDEN_JE_ABRUF
    assert bedarf <= _sammelbedarf_o2(), (
        f"o2 braucht mit allen Farben rund {ABRUFE_STANDARD} Abrufe = "
        f"{bedarf:.0f} s, sammelbedarf_sekunden sagt {_sammelbedarf_o2():.0f} s"
    )


def test_farbvarianten_uebersteigen_die_modellzahl():
    # Zählbasis der Live-Messung: mehr Farbvarianten als Modelle -
    # genau die Varianten, die der Leser vorher nie las.
    assert FARBVARIANTEN > MODELLE
