"""Ein Angebot, das der Anbieter bei vollständig gelesenem Gerät nicht mehr nennt.

Befund 22.11.2026: Vodafone nimmt Mobil M und L aus dem Angebot (Black Week,
`vodafone_sicht`). Der Lauf vom 22.11. las je Gerät XS, S und XL, M und L fehlten. Die
Zeilen vom 21.11. blieben im Bestand (`analyze/tco_store` löscht nie) und zählten
über `ist_frisch` noch drei Tage: die Seite nannte „Vodafone: 1.029,78 €“ für ein
Angebot, das es nicht gibt.

`markiere` setzt deshalb beim Sammeln an jeder Zeile eines Geräts, das der Anbieter
HEUTE VOLLSTÄNDIG gelesen hat und die dabei nicht mehr vorkam, das Feld `FELD`
(Lauftag, ISO); `ist_nicht_mehr_im_angebot` liest es beim Bericht
(`report/geraete_sortiment.lies`, Vermerk `veraltet 20`). Wieder mit Preis gelesen
(abgerufen am oder nach dem Feld) zählt die Zeile wieder. Der Bestand behält die Zeile.

Was „vollständig gelesen“ heißt
-------------------------------
Nicht jede Zeile vom Lauftag beweist das. Telekom, 1&1 und o2 messen je Gerät nur einen
Teil der Tarife (Klick-Rotation, o2 misst einen Tarif und leitet die übrigen ab); der
Verlauf der letzten 28 Tage zeigt dort bei 20 bis 35 Prozent der Geräte-Paare „Zeile
fehlt am Folgetag“, ohne dass etwas aus dem Angebot genommen wurde. Eine Zeile vom
Lauftag am selben Gerät genügt also nicht. Es gilt nur, was der ADAPTER selbst
behauptet: er setzt an jedem Rohsatz, den er aus der vollständigen Angebotsantwort des
Geräts gebaut hat, `ANGEBOT_VOLLSTAENDIG`. Heute tut das nur Vodafone, und nur für
Varianten, die die Tarifschnittstelle gelesen hat (`loese_tarifnamen`); eine Variante im
Vorschau-Rückfall (Schnittstelle gescheitert, vier feste Angebote) trägt es nicht. Dazu
verlangt `lesungen`:

* ALLE Rohsätze einer (Anbieter, SKU) tragen das Kennzeichen (sonst ist das Gerät
  teilweise gelesen),
* der Anbieterlauf war `ok` und hatte einen gelesenen Einstieg (`Anbieterbilanz.status`,
  `.vollstaendig`; ein `lesefehler`-Tag liefert keine Rohsätze und markiert nichts).

„Nicht gelesen“ ist nie „nicht mehr im Angebot“ (CLAUDE.md Clean Code 6): ein Gerät
ohne Lesung, ein gestörter Lauf, ein anderer Anbieter oder eine Zeile vom Lauftag selbst
bleiben unberührt und altern wie bisher über `ALT_AB_TAGEN`.

Wurzelmodul: importiert keine Schicht, damit Sammeln und Bericht es teilen.
"""

from __future__ import annotations

import logging
from collections import defaultdict
from collections.abc import Iterable, Mapping
from datetime import date

from .tco_model import buendel_id_aus_satz

log = logging.getLogger(__name__)

FELD = "nicht_mehr_im_angebot_am"
"""Tag, an dem ein vollständig gelesenes Gerät diese Zeile nicht mehr nannte."""
ANGEBOT_VOLLSTAENDIG = "angebot_vollstaendig"
"""Kennzeichen am Rohsatz: aus der vollständigen Angebotsantwort des Geräts gebaut."""
REGEL_NICHT_MEHR_IM_ANGEBOT = 20
"""Keine Regel der Prüfstelle, sondern die Marke, die die Seite beim Lesen setzt
(`report/geraete_sortiment.lies`, Vermerk „veraltet 20“), wie `REGEL_NICHT_LIEFERBAR`.
Steht darum nicht in `geraete_pruefstatus.REGELN`."""

Lesungen = dict[tuple[str, str], set[str]]
"""(Anbieter, SKU) -> IDs aller Zeilen, die das Gerät heute nannte."""


def _datum(wert: object) -> date | None:
    """Ein ISO-Datum als Text, sonst `None` (Zahl, Liste, leer, „unbekannt“)."""
    if not isinstance(wert, str):
        return None
    try:
        return date.fromisoformat(wert)
    except ValueError:
        return None


def lesungen(rohsaetze: Iterable[Mapping]) -> Lesungen:
    """Die vollständig gelesenen Geräte eines Anbieterlaufs mit den Zeilen, die sie
    heute nannten. Ein Gerät, bei dem auch nur ein Rohsatz das Kennzeichen nicht trägt,
    fehlt hier (teilweise gelesen), ebenso eines ohne Zeile (leer gelesen ist nicht
    „nichts angeboten“)."""
    je_geraet: dict[tuple[str, str], list[Mapping]] = defaultdict(list)
    for satz in rohsaetze:
        anbieter = str(satz.get("anbieter") or "").strip()
        sku = str(satz.get("sku_id") or "").strip()
        if anbieter and sku:
            je_geraet[(anbieter, sku)].append(satz)
    aus: Lesungen = {}
    for (anbieter, sku), saetze in je_geraet.items():
        if not all(s.get(ANGEBOT_VOLLSTAENDIG) is True for s in saetze):
            continue
        ids = {
            buendel_id_aus_satz(s)
            for s in saetze
            if str(s.get("tarif_name") or "").strip()
        }
        if ids:
            aus[(anbieter, sku)] = ids
    return aus


def markiere(saetze: Iterable[dict], gelesen: Lesungen, lauftag: str) -> int:
    """Setzt `FELD` = `lauftag` an jeder Zeile eines in `gelesen` genannten Geräts, die
    vor `lauftag` abgerufen wurde und unter den heute genannten Zeilen nicht steht.
    Ändert die übergebenen Sätze (Bestand); gibt die Zahl der neu markierten zurück.
    Ein früheres, noch gültiges Feld bleibt (seit wann, nicht seit zuletzt)."""
    tag = _datum(lauftag)
    if tag is None or not gelesen:
        return 0
    markiert = 0
    for satz in saetze:
        ids = gelesen.get(
            (str(satz.get("anbieter") or ""), str(satz.get("sku_id") or ""))
        )
        if ids is None or satz.get("id") in ids:
            continue
        abgerufen = _datum(satz.get("abgerufen_am"))
        if abgerufen is None or abgerufen >= tag:
            continue
        if ist_nicht_mehr_im_angebot(satz):
            continue
        satz[FELD] = tag.isoformat()
        markiert += 1
    return markiert


def nach_lauf(saetze: Iterable[dict], bilanzen: Iterable, lauftag: str) -> dict:
    """`markiere` für die Anbieterbilanzen eines Gerätelaufs (`Anbieterbilanz`: `name`,
    `status`, `vollstaendig`, `buendel` = Rohsätze). Ein Anbieter, dessen Lauf nicht
    `ok` war oder keinen gelesenen Einstieg hatte, trägt nichts bei. Gibt je Anbieter
    die Zahl markierter Zeilen zurück (nur Anbieter mit Treffer) und protokolliert."""
    saetze = list(saetze)
    je_anbieter: dict[str, int] = {}
    for bilanz in bilanzen:
        if getattr(bilanz, "status", None) != "ok" or not getattr(
            bilanz, "vollstaendig", False
        ):
            continue
        gelesen = lesungen(getattr(bilanz, "buendel", None) or [])
        anzahl = markiere(saetze, gelesen, lauftag)
        if anzahl:
            je_anbieter[str(bilanz.name)] = anzahl
            log.info(
                "%s: %d Zeilen nicht mehr im Angebot (Gerät am %s vollständig "
                "gelesen, Zeile fehlt)",
                bilanz.name,
                anzahl,
                lauftag,
            )
    return je_anbieter


def ist_nicht_mehr_im_angebot(satz: Mapping) -> bool:
    """Hat ein vollständig gelesenes Gerät diese Zeile NACH ihrem Abruf nicht mehr
    genannt? Unlesbares Datum (Feld oder Abruf) heißt nein."""
    am = _datum(satz.get(FELD))
    abgerufen = _datum(satz.get("abgerufen_am"))
    return am is not None and abgerufen is not None and am > abgerufen
