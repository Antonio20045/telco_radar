"""Die Rechenweise einer Bündelmessung: welche Lesart der Anbieterantwort sie ergab.

Jede Zeile von `geraete_tco_historie.jsonl` und jeder Stand-Eintrag trägt `FELD`;
eine Zeile ohne das Feld ist `ERSTE`. Ändert sich, wie ein Adapter dieselbe Antwort
liest, steigt die Zahl seines Anbieters in `JE_ANBIETER`. Zwei Messungen verschiedener
Rechenweise sind nicht vergleichbar: der Unterschied ist ein benannter Bruch
(`BRUCH`), nie eine Preisbewegung - im Wochenblock (`report.geraete_bewegung`), in der
Zeitreihe und ihrem Rechenweg, beim Sprung zum Vortag (Regel 11) und beim Preissprung
der Abdeckung. Je Anbieter, weil sich die Lesart der übrigen nicht geändert hat: ein
Bruch bei allen hätte ihre Vergleiche ohne Grund gekappt.

Stufen:
  1  bis 07.10.2026 (Zeilen ohne Feld)
  2  Vodafone ab 07.10.2026: Online-Aktionspreis des Tarifs als Preisphase,
     `tarif_monatlich` ist der Preis in Monat 1 (`collect/geraete/vodafone_aktion.py`)
  2  1&1 ab 20.11.2026: "24 Monate Fix"/"36 Monate Fix" der Preiskarte statt 24+12
     mit Schlusszahlung; 36 Monate tragen keine Schlusszahlung mehr
     (Klick-Karte `config/klickkarten/1und1.yaml`)
  +1 ab 22.11.2026 für jedes Bündel mit getrennten Posten, dessen Raten länger laufen
     als die Mindestlaufzeit des Tarifs (36 Raten bei 24 Monaten Bindung): der Tarif
     zählt dort alle 36 Monate statt 24 (`tco_kosten`, Antonio 22.11.2026), die
     eingefrorene Leitzahl von gestern ist eine andere Rechnung. 12 und 24 Raten und
     der Ein-Vertrag-Fall (1&1: 36 × Bündelbetrag, schon immer 36 Monate) behalten
     ihre Stufe. Am Umstelltag springen die 36er-Zahlen deshalb nicht im Wächter
     „Leitzahlen springen > 25 %“ (`buendel_abdeckung`), nicht in Regel 11 und nicht in
     der Zeitreihe, die die ältere Stufe als Bruch abschneidet.
"""

from __future__ import annotations

from collections.abc import Mapping

from .geraete_model import normalisiere
from .tco_kosten import mindestlaufzeit, zeitraum
from .tco_model import Buendel

FELD = "rechenweise"
ERSTE = 1
JE_ANBIETER = {"vodafone": 2, "1-1": 2}
STUFEN_FUER_36_MONATE_TARIF = 1
"""Zuschlag auf die Stufe eines Bündels, dessen Tarif über die Mindestlaufzeit hinaus
zählt (36 Raten bei 24 Monaten Bindung), seit 22.11.2026."""
BRUCH = "Rechenweise geändert"
OPTIONAL = ("nachraten_monate", "nachrate", "tarif_danach")


def fuer_anbieter(anbieter: str) -> int:
    """Die Rechenweise, mit der heute die Bündel von `anbieter` gemessen werden."""
    return JE_ANBIETER.get(normalisiere(anbieter or ""), ERSTE)


def fuer_buendel(satz: Buendel) -> int:
    """Die Rechenweise dieses Bündels: die seines Anbieters, plus
    `STUFEN_FUER_36_MONATE_TARIF`, wenn sein Tarif über die Mindestlaufzeit zählt.

    Ein Ein-Vertrag-Bündel (`buendel_monatlich`) zählt seit jeher alle N Beträge und
    behält die Stufe seines Anbieters.
    """
    stufe = fuer_anbieter(satz.anbieter)
    h = zeitraum(satz)
    if satz.buendel_monatlich is None and h is not None and h > mindestlaufzeit(satz):
        return stufe + STUFEN_FUER_36_MONATE_TARIF
    return stufe


def felder(satz: object) -> dict:
    """`{FELD: Stufe}` für die gespeicherte Messung eines Bündels, sonst `{}`.

    Dazu `OPTIONAL`: die Zahlweise mit Nachraten (1&1 „36 + 12 Monate Flex“:
    `nachraten_monate`, `nachrate`) und der Tarifpreis nach den Raten (`tarif_danach`),
    nur wenn das Bündel sie hat: sie gehört zur Lesart der Messung und
    steht so im Stand wie in der Historie, ohne `null` in jeder anderen Zeile."""
    if not isinstance(satz, Buendel):
        return {}
    optional = {f: getattr(satz, f) for f in OPTIONAL if getattr(satz, f) is not None}
    return {FELD: fuer_buendel(satz), **optional}


def der_zeile(zeile: object) -> int:
    """Die Rechenweise einer gespeicherten Zeile; ohne lesbares Feld `ERSTE`."""
    wert = zeile.get(FELD) if isinstance(zeile, Mapping) else None
    return wert if isinstance(wert, int) and not isinstance(wert, bool) else ERSTE


def gleich(*zeilen: object) -> bool:
    """Tragen alle Zeilen dieselbe Rechenweise?"""
    return len({der_zeile(z) for z in zeilen}) <= 1


def juengste(messungen: Mapping) -> dict:
    """Die Messungen `{datum: {"satz": Zeile, ...}}` der jüngsten Rechenweise.

    Ältere stehen hinter einem Bruch und zeichnen keine Stufe in die Reihe.
    """
    stufe = max((der_zeile(m.get("satz")) for m in messungen.values()), default=ERSTE)
    return {d: m for d, m in messungen.items() if der_zeile(m.get("satz")) == stufe}
