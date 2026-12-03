"""Der Zeitraum einer Kostenzahl in Worten - die EINE Quelle für jedes Etikett.

Die Summe eines Bündels mit 36 Geräteraten enthält den Tarif über 36 Monate und 36
Geräteraten (Antonio, 22.11.2026), sie heißt „36 Monate“. Nur eine Zahl, deren Tarif
kürzer läuft als die Summe (die Referenz „Barkauf plus Tarif“), nennt ihre
Tarifmonate und Geräteraten getrennt. Etikett, Antwortsatz, Graphen, Rechenweg,
Radar und Export lesen ihren Zeitraum alle von hier.
"""

from __future__ import annotations

from ..tco_kosten import ZEITRAUM_OHNE_BINDUNG

NICHT_GEMESSEN = "eine nicht gemessene Laufzeit"
LABEL_OHNE_LAUFZEIT = "Kosten – Laufzeit nicht gemessen"


def zeitraum_text(
    monate: int | None, tarifmonate: int | None = None, nachraten: int | None = None
) -> str:
    """„24 Monate“ oder „24 Tarifmonate und 36 Geräteraten“.

    Läuft der Tarif kürzer als die Summe (`tarifmonate` < `monate`), nennt der Text
    beide Zahlen; sonst heißt es „24 Monate“. Ohne `tarifmonate` zählt der Tarif alle
    `monate` (Antonio, 22.11.2026). Ein nicht gelesener Zeitraum (`None`) wird
    benannt, nie geraten. Zählt die Summe auch `nachraten` Raten nach dem Zeitraum
    (1&1 Flex), heißt es „36 Monate und 12 Raten danach“.
    """
    if monate is None:
        return NICHT_GEMESSEN
    tarif = monate if tarifmonate is None else tarifmonate
    text = (
        f"{monate} Monate"
        if monate <= tarif
        else f"{tarif} Tarifmonate und {monate} Geräteraten"
    )
    return text if not nachraten else f"{text} und {nachraten} Raten danach"


def label_der_leitzahl(
    monate: int | None, tarifmonate: int | None = None, nachraten: int | None = None
) -> str:
    """ "Kosten über 36 Monate" - das Etikett der Leitzahl.

    Zeitraum aus `Kosten.monate` (Clean Code 7), Tarifmonate aus `Kosten.tarifmonate`,
    Nachraten (1&1 Flex) aus `Kosten.nachraten` („Kosten über 36 Monate und 12 Raten
    danach“); den Text baut `zeitraum_text`.
    """
    if monate is None:
        return LABEL_OHNE_LAUFZEIT
    return f"Kosten über {zeitraum_text(monate, tarifmonate, nachraten)}"


def zeitraum_wort(monate: list, tarifmonate: int | None = None) -> str:
    """„24 Monate“ / „24 und 36 Monate“ / „24 Tarifmonate und 36 Geräteraten“.

    P0-B-z1: der Titel darf keinen Zeitraum behaupten, der nicht für ALLE Kurven
    gilt. Kommen mehrere vor, nennt er sie; die Zuordnung zur einzelnen Kurve
    steht am Kurvenende. Leere Liste heißt „kein Zeitraum gelesen“ und ergibt
    KEIN Wort (der Aufrufer lässt die Angabe dann weg).
    """
    zahlen = [str(m) for m in monate]
    if not zahlen:
        return ""
    grenze = max(monate) if tarifmonate is None else tarifmonate
    if all(m <= grenze for m in monate):
        if len(zahlen) == 1:
            return f"{zahlen[0]} Monate"
        return f"{', '.join(zahlen[:-1])} und {zahlen[-1]} Monate"
    return " bzw. ".join(zeitraum_text(m, tarifmonate) for m in monate)


def raten_zusatz(monate: list, laufzeit: int | None, trenner: str) -> str:
    """„ · 12 Raten“ - die Ratenzahl neben dem Zeitraum, solange er nur Tarif trägt.

    Über 24 Monate nennt der Zeitraum die Geräteraten schon selbst; die Ratenzahl
    ein zweites Mal wäre dieselbe Angabe doppelt.
    """
    if laufzeit is None or max(monate, default=0) > ZEITRAUM_OHNE_BINDUNG:
        return ""
    return f"{trenner}{laufzeit} Raten"


def zeitraum_der_karte(karte: dict, kurz: bool = True) -> str:
    """Der Zeitraum der Kostenzahl einer Karte, oder "" ohne gelesene Monate.

    `kurz` ist bis 24 Monate die Form „24 Mon.“ neben der Zahl, sonst „24 Monate“.
    """
    monate = karte.get("leitzahl_monate")
    if monate is None:
        return ""
    text = zeitraum_text(monate, karte.get("tarif_monate"), karte.get("nachraten"))
    return f"{monate} Mon." if kurz and text == f"{monate} Monate" else text


def grund_anderer_zeitraum(
    anbieter: str,
    karte: dict,
    vf_monate: int | None,
    raten: tuple,
    vf_tarifmonate: int | None = None,
) -> str:
    """Der Satz, der eine Zahl mit fremdem Zeitraum benennt (P0-B-h3).

    Er nennt BEIDE Zeitraeume - "nicht vergleichbar" allein liest sich
    wie ein Mangel des Angebots, und der Strich der Prozentspalte hiesse
    "kein Angebot" (A2). Dieselbe Aussage wie an der Buendelzeile
    (`geraete_tco_karten.delta_zustand`), nur an dieser Tabelle in einem
    Satz statt in zwei Feldern. Ein unbekannter Zeitraum wird benannt,
    nicht als 24 geraten (Clean Code 3/4); `raten` nennt beide Ratenlaufzeiten.
    """
    monate = karte.get("leitzahl_monate")
    dieses, gegen = (
        (f"{r} Raten über " if r is not None else "") + zeitraum_text(m, t)
        for r, m, t in zip(
            raten,
            (monate, vf_monate),
            (karte.get("tarif_monate"), vf_tarifmonate),
            strict=True,
        )
    )
    return (
        f"Die Zahl von {anbieter} trägt {dieses}, die Vodafone-Zahl "
        f"{gegen} – über zwei Laufzeiten gibt es keinen Abstand."
    )
