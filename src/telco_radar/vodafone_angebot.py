"""Was Vodafone auf der Produktseite verkauft: Ratenregel und Lesungsvermerke.

Wurzelmodul: Sammler (`collect.geraete.vodafone_raten`, `vodafone_sicht`), Speicher
und Seite teilen diese Namen, ohne eine Schicht zu importieren.

* `KEINE_36_RATEN_GROESSEN`: zuletzt belegte Regel (23.11.2026), XS und S nicht mit
  36 Raten (Seitentext in `collect.geraete.vodafone_raten`).
* Lesungsvermerke: Kennzeichen am Rohsatz und am gespeicherten Bündel, dass der Lauf
  die Seite NICHT gelesen hat, die das Angebot bestimmt. Die Seite nennt sie kurz.
"""

from __future__ import annotations

RATENLAUFZEIT_GESPERRT = 36
KEINE_36_RATEN_GROESSEN = ("XS", "S")

UNGEPRUEFT = "sichtbarkeit_nicht_geprueft"
"""Weder Tarifübersicht noch Produktseite lesbar: die Ausblendung gilt nach dem
zuletzt belegten Stand."""
REGEL_UNBELEGT = "regel_36_raten_nicht_belegt"
"""Der Meldungstext zu 36 Raten stand auf keiner gelesenen Seite."""
VERMERK_TEXT = {
    UNGEPRUEFT: "Sichtbarkeit heute nicht geprüft",
    REGEL_UNBELEGT: "Regel zu 36 Raten nicht belegt",
}


def marke(vermerke) -> str:
    """Der kurze Text zu den Lesungsvermerken eines Bündels; leer ohne Vermerk."""
    return " · ".join(VERMERK_TEXT[v] for v in vermerke or () if v in VERMERK_TEXT)


def ohne_36_raten(tarif_name: str) -> bool:
    """Endet der Tarifname auf XS oder S (Mobil XS, GigaMobil Young S)? Dieser Tarif
    wird nicht mit 36 Raten verkauft."""
    worte = (tarif_name or "").split()
    return bool(worte) and worte[-1] in KEINE_36_RATEN_GROESSEN


def nie_kaufbar(satz: dict) -> bool:
    """Ein Vodafone-Bündel, das es nie zu kaufen gab: Mobil XS und S mit 36 Raten
    (``ohne_36_raten``, Belege ``docs/belege/vodafone-36-raten-2311``). Solche Zeilen
    stammen aus der Schnittstelle vor der Regel; sie stehen nirgends, auch nicht als
    „nicht im Angebot seit …“ (Antonio, 21.11.2026: nur Kaufbares)."""
    return (
        satz.get("anbieter") == "Vodafone"
        and satz.get("laufzeit_monate") == RATENLAUFZEIT_GESPERRT
        and ohne_36_raten(str(satz.get("tarif_name") or ""))
    )
