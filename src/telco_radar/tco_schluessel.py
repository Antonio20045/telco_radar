"""Schlüssel der Bündel: Ratenlaufzeit, Nachraten und die IDs (``tco_model``).

`laufzeit_in_monaten` entscheidet, was eine Ratenlaufzeit ist, `laufzeit_segment` und
`buendel_id` bilden den Schlüssel `buendel--<anbieter>--<sku>--<tarif>--<laufzeit>`.
`tco_model` führt alle Namen weiter.
"""

from __future__ import annotations

import logging
from collections.abc import Mapping

from .geraete_model import normalisiere
from .kundengruppe import id_suffix

log = logging.getLogger(__name__)

_TRENNER = "--"

BUENDEL_SEGMENTE = 5
BUENDEL_SEGMENTE_VOR_B1 = 4

LAUFZEIT_LUECKE = "ohne-laufzeit"
FLEX_SEGMENT = "-flex"
"""Hinter der Laufzeit im Schlüssel: `36m-flex12` ist „36 + 12 Monate Flex“, getrennt
von `36m` („36 Monate Fix“)."""


def laufzeit_in_monaten(laufzeit_monate) -> int | None:
    """Die Ratenlaufzeit als ganze Monatszahl - oder `None` als Luecke.

    DIE EINE STELLE, an der entschieden wird, ob ein Rohwert eine
    Ratenlaufzeit IST (Clean Code 1). `laufzeit_segment` (die ID) und
    `Buendel.__post_init__` (der Datensatz) lesen dasselbe Ergebnis; zwei
    eigene Pruefungen waeren zwei Definitionen derselben Zahl.

    `None` heisst hier immer "keine Ratenlaufzeit", nie "24":
      * fehlt (`None`) - die Quelle nennt keine Dauer,
      * keine Zahl ("ohne Angabe"),
      * kein Ganzes (24,5 Monate gibt es nicht - `int()` hat das bis
        P0-B-fix1 still auf 24 abgeschnitten, und damit war die
        angekuendigte Pruefung "kein Ganzes" eine leere Zusage),
      * null oder negativ - eine Laufzeit von null Monaten ist keine
        Zahlweise,
      * ein Wahrheitswert - `int(True)` waere 1 Monat, und "ja" ist keine
        Dauer.
    Jeder Fall ausser `None` wird protokolliert: ein Rohwert, der keine
    Laufzeit ist, ist eine Nutzlastaenderung und keine Lappalie.
    """
    if laufzeit_monate is None:
        return None
    if isinstance(laufzeit_monate, bool):
        log.warning(
            "Laufzeit %r ist ein Wahrheitswert, keine Monatszahl - "
            "gilt als nicht gemessen",
            laufzeit_monate,
        )
        return None
    try:
        monate = int(laufzeit_monate)
        if monate != float(laufzeit_monate):
            raise ValueError("keine ganze Monatszahl")
    except (TypeError, ValueError):
        log.warning(
            "Laufzeit %r ist keine ganze Monatszahl - gilt als nicht gemessen",
            laufzeit_monate,
        )
        return None
    if monate <= 0:
        log.warning(
            "Laufzeit %r ist keine Ratenlaufzeit - gilt als nicht gemessen",
            laufzeit_monate,
        )
        return None
    return monate


def laufzeit_segment(
    laufzeit_monate: int | None, nachraten_monate: int | None = None
) -> str:
    """Das Laufzeitsegment der Buendel-ID: `36m` - oder `ohne-laufzeit`.

    Mit Nachraten (1&1 „36 + 12 Monate Flex“) folgt `-flex<Zahl>`: `36m-flex12`. Flex
    ist eine eigene Kombination, nie dieselbe wie „36 Monate Fix“ (24,– € mal 36 gegen
    18,– € mal 48 sind zwei Angebote).

    Eine fehlende Laufzeit wird BENANNT und nie durch eine 24 ersetzt: eine
    geratene 24 im Schluessel wuerde ein Angebot, dessen Laufzeit die
    Quelle nicht nennt, mit dem echten 24-Monats-Angebot desselben Tarifs
    verschmelzen. Ein nicht bestimmbarer Zustand heisst `unbekannt` und
    wird nie als der Regelfall angenommen (CLAUDE.md, Clean Code 4).

    Was eine Laufzeit sein kann, entscheidet `laufzeit_in_monaten` - hier
    wird nur noch benannt. Diese Funktion WIRFT nicht, auch nicht bei einer
    unmoeglichen Zahl: sie bedient ausser `buendel_id` auch die
    Lesemigration gespeicherter IDs (`buendel_id_aktuell`), und dort darf
    eine einzelne kaputte Altzeile nicht die ganze Zeitreihe kosten. Der
    DATENSATZ ist strenger - `Buendel.__post_init__` weist eine unmoegliche
    Laufzeit als Nutzlastfehler zurueck, statt sie stumm zur Luecke zu
    machen.
    """
    monate = laufzeit_in_monaten(laufzeit_monate)
    if monate is None:
        return LAUFZEIT_LUECKE
    nach = laufzeit_in_monaten(nachraten_monate)
    return f"{monate}m" if nach is None else f"{monate}m{FLEX_SEGMENT}{nach}"


def buendel_id(
    sku_id: str,
    anbieter: str,
    tarif_name: str,
    laufzeit_monate: int | None,
    nachraten_monate: int | None = None,
    kundengruppe: object = None,
) -> str:
    """`buendel--<anbieter>--<sku>--<tarif>--<laufzeit>`.

    Ein Buendel ist ein NEUER Datensatz und bekommt eine neue ID. Das ist
    die Lehre aus dem Farbschluessel (`geraete_model.farbe_aus_titel`): eine
    Zuordnung, die bestehende Schluessel neu vergibt, laesst den Altbestand
    als ausgelistet erscheinen und ihn daneben neu entstehen - der Verlauf
    zerfaellt, ohne dass ein Fehler sichtbar wird.

    DIE RATENLAUFZEIT IST SEIT B1 (21.09.2026) TEIL DES SCHLUESSELS. Die
    Anbieter bieten zum SELBEN Tarif mehrere Ratenlaeufe an (Telekom
    6/12/24/36, o2 24/36, congstar 24/36, Vodafone 12/24/36, 1&1 "24+12"
    mit Schlusszahlung). Ohne die Laufzeit im Schluessel ueberschreiben
    sich diese Varianten gegenseitig, und der Bestand zeigt willkuerlich
    eine von ihnen - genau der Grund, aus dem der congstar-Adapter bis
    heute nur die 36er-Zahlweise liefert (`collect/geraete/congstar`).

    Der Altbestand von VOR B1 traegt IDs ohne dieses Segment. Er wird
    nicht umgeschrieben, sondern BEIM LESEN zugeordnet
    (`buendel_id_aktuell`, aufgerufen im Store) - dieselbe Lehre wie oben,
    nur von der anderen Seite.

    Die Namensmengen koennen sich nicht ueberschneiden, und zwar an der
    Form, nicht am Zufall: eine `listung_id` hat ZWEI Bestandteile
    (`o2--apple-iphone-14-128gb-schwarz`), eine Referenz DREI, ein Buendel
    seit B1 FUENF (vorher vier - beides bleibt eindeutig gegen die
    anderen beiden Mengen). Ein Anbieter, der wirklich "Buendel" hiesse,
    ergaebe `buendel--<sku>` - zwei Teile, also weiterhin kein Treffer.

    Fehlt ein Teil, sagt die ID das offen ("ohne-geraet", "ohne-tarif",
    "ohne-laufzeit"), statt ihn wegzulassen - dieselbe Regel wie in
    `sku_id`. Eine ID mit weggelassenem Segment waere kuerzer und damit
    aus der Form gefallen.

    Eine Kundengruppe, die der Tarifname nicht selbst nennt (`kundengruppe.id_suffix`,
    o2 Young), haengt "-young" an das Tarif-Segment; die Form bleibt fuenfteilig.
    """
    return _TRENNER.join(
        (
            "buendel",
            normalisiere(anbieter) or "ohne-anbieter",
            sku_id or "ohne-geraet",
            (normalisiere(tarif_name) or "ohne-tarif")
            + id_suffix(tarif_name, kundengruppe),
            laufzeit_segment(laufzeit_monate, nachraten_monate),
        )
    )


def buendel_id_aus_satz(satz: Mapping) -> str:
    """Die Buendel-ID eines SATZES (Rohsatz, Bestandszeile, Klick-Messung).

    DIE EINE STELLE, die aus den Feldern eines Satzes die ID bildet (Clean Code 1,
    „Zahl an einer Stelle“): Anbieter, SKU, Tarifname, Ratenlaufzeit, Nachraten
    (1&1 „36 + 12 Monate Flex“) und Kundengruppe. Wer die Nachraten weglaesst, gibt
    einer Flex-Zeile die ID der Fix-Zeile (`…--36m` statt `…--36m-flex12`): Ende des
    Angebots und Preisbeleg landen dann bei der falschen Zeile (Nacharbeit
    23.11.2026). `Buendel.id` bildet dieselbe ID aus dem Datensatz.
    """
    return buendel_id(
        str(satz.get("sku_id") or ""),
        str(satz.get("anbieter") or ""),
        str(satz.get("tarif_name") or ""),
        satz.get("laufzeit_monate"),
        satz.get("nachraten_monate"),
        satz.get("kundengruppe"),
    )


def buendel_id_aktuell(gespeicherte_id: str, laufzeit_monate: int | None) -> str | None:
    """Die heutige Buendel-ID eines GESPEICHERTEN Satzes - Lesemigration B1.

    `data/state/geraete_tco.json` und `geraete_tco_historie.jsonl` tragen
    IDs aus der Zeit vor B1: vier Segmente, ohne Laufzeit. Beide Dateien
    werden NICHT umgeschrieben (CLAUDE.md, harte Regeln 2 und 3) - der
    Altbestand wird beim Lesen demselben Buendel zugeordnet, und zwar aus
    dem Feld, das jede dieser Zeilen ohnehin traegt: `laufzeit_monate`.

    Ohne diese Zuordnung waere jede Zeile von vor B1 einem Buendel
    zugeordnet, das es im Stand nicht mehr gibt: der Altbestand gaelte als
    ausgelistet, entstuende daneben neu, und rund neun Messtage Verlauf
    fielen aus dem Graphen, ohne dass ein Fehler sichtbar wird.

    Gibt `None`, wenn die ID weder die alte noch die neue Form hat - der
    Aufrufer protokolliert sie benannt und verwirft sie nicht still.
    """
    roh = (gespeicherte_id or "").strip()
    if not roh:
        return None
    teile = roh.split(_TRENNER)
    if len(teile) == BUENDEL_SEGMENTE:
        return roh
    if len(teile) != BUENDEL_SEGMENTE_VOR_B1:
        return None
    return _TRENNER.join(teile + [laufzeit_segment(laufzeit_monate)])


def buendel_id_ohne_laufzeit(buendel_id_: str) -> str | None:
    """Die vier Segmente OHNE die Laufzeit - (Anbieter x SKU x Tarif).

    Der gemeinsame Teil aller Laufzeitvarianten eines Angebots. Er ist
    KEIN Bestandsschluessel (zwei Laufzeiten sind zwei Preise, also zwei
    Buendel), sondern nur der Weg zu den laufzeitUNabhaengigen Angaben
    eines Buendels - Anbieter, SKU, Tarifname. Die Zeitreihe braucht ihn,
    wenn eine gemessene Laufzeit im heutigen Stand nicht mehr steht:
    lieber der Punkt mit dem Stamm der Schwestervariante als ein
    verschwiegener Messtag (CLAUDE.md, Fallstricke: "Meldungen werden nie
    gekappt").
    """
    roh = (buendel_id_ or "").strip()
    if not roh:
        return None
    teile = roh.split(_TRENNER)
    if len(teile) not in (BUENDEL_SEGMENTE_VOR_B1, BUENDEL_SEGMENTE):
        return None
    return _TRENNER.join(teile[:BUENDEL_SEGMENTE_VOR_B1])


def sim_only_id(anbieter: str, tarif_name: str) -> str:
    """`simonly--<anbieter>--<tarif>` - drei Bestandteile, siehe oben."""
    return _TRENNER.join(
        (
            "simonly",
            normalisiere(anbieter) or "ohne-anbieter",
            normalisiere(tarif_name) or "ohne-tarif",
        )
    )
