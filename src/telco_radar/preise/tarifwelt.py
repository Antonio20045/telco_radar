"""Liest die Preise der Tarifwelt von MediaMarkt und Saturn.

Beide Shops verkaufen dieselben Angebote. Das Netz steht in der Antwort und landet
in der Spalte `netz`. Gelesen werden die Modelle aus `tarifwelt_modelle`, jede Seite
über `collect.geraete.tarifwelt_lauf`.

Start: python -m telco_radar.preise.tarifwelt
"""

from __future__ import annotations

import logging
import time
from collections.abc import Callable

from telco_radar.collect.geraete import tarifwelt_lauf
from telco_radar.collect.geraete.basis import GeraeteAbrufFehler
from telco_radar.collect.geraete.tarifwelt_modelle import MODELL_SLUGS
from telco_radar.report.geraete_tco_band import tarifleiter
from telco_radar.tarif_bezug import Tarifbestand

from .lesen import (
    HEUTE,
    ROOT,
    Lauf,
    gebremstes_loch,
    lade_http_cfg,
    lade_quellen,
    lege_ab,
    tabellenzeile,
)

log = logging.getLogger(__name__)

ANBIETER = "MediaMarkt/Saturn Tarifwelt"
NICHT_IM_ANGEBOT = (
    "aussortiert",
    "nicht lieferbar",
    "waehlbar",
    "keine Tarife",
    "nicht vergleichbar",
)
"""Mit diesen Gründen fehlt ein Angebot zu Recht; jeder andere heißt, dass wir es
heute nicht lesen konnten."""
NETZE = {
    "Saturn/MediaMarkt · o2-Netz": "o2",
    "Saturn/MediaMarkt · Telekom-Netz": "freenet-Telekom",
    "Saturn/MediaMarkt · Vodafone-Netz": "freenet-Vodafone",
}


class ShopGesperrt(Exception):
    """Abwehr, robots.txt oder Wartung: Der ganze Shop ist heute zu."""


def lies_modell(
    modell_id: str, leiter: tuple, hole: Callable, lauf: Lauf
) -> list[dict]:
    """Alle Zeilen eines Modells. Was fehlt, steht mit Grund in `lauf`."""
    geraet = geraetename(*MODELL_SLUGS[modell_id][:2])
    ergebnis = tarifwelt_lauf.Lauf()
    gesperrt = False
    try:
        tarifwelt_lauf.lies_modell(
            modell_id, leiter, hole, HEUTE, warte=time.sleep, lauf=ergebnis
        )
    except Exception as exc:  # noqa: BLE001 - ein Modell hält die anderen nicht auf
        lauf.fehler.append(f"{modell_id}: {type(exc).__name__}: {exc}")
        ergebnis.luecken.append((modell_id, f"nicht gelesen: {exc}"))
        # Eine 404 oder 503 gilt nur für diese Seite.
        gesperrt = isinstance(exc, GeraeteAbrufFehler) and (
            exc.schutz or exc.status is None
        )
    gruende = [grund for _, grund in ergebnis.luecken]
    for grund in gruende:
        lauf.luecke(grund)
    if stoerung := next((g for g in gruende if not _fehlt_zu_recht(g)), None):
        lauf.ausgang("fehler", stoerung, geraet=geraet)
    zeilen = [
        tabellenzeile(b, geraet, netz=NETZE.get(b.anbieter, "unbekannt"))
        for b in ergebnis.buendel
    ]
    print(f"{modell_id}: {len(zeilen)} Zeilen", flush=True)
    if gesperrt:
        raise ShopGesperrt(zeilen)
    return zeilen


def _fehlt_zu_recht(grund: str) -> bool:
    return any(teil in grund for teil in NICHT_IM_ANGEBOT)


def geraetename(hersteller: str, name: str) -> str:
    """„Apple“ und „iPhone 17“ werden „Apple iPhone 17“, „HONOR 600“ bleibt."""
    if name.lower().startswith(hersteller.lower()):
        return name
    return f"{hersteller} {name}"


def main() -> int:
    """Liest alle Modelle und legt Tabelle und Bericht ab."""
    lauf = Lauf(ANBIETER)
    hole = gebremstes_loch(lade_http_cfg(), lade_quellen()[ANBIETER], lauf)
    bestand = Tarifbestand.aus_datei(ROOT / "data" / "state" / "tarife.jsonl")
    leiter = tuple(
        (s.key, s.gb) for s in tarifleiter(bestand.je_id_aktuell) if s.gb is not None
    )
    zeilen: list[dict] = []
    gelesen = 0
    for modell_id in sorted(MODELL_SLUGS):
        fehler_vorher = len(lauf.fehler)
        try:
            zeilen += lies_modell(modell_id, leiter, hole, lauf)
        except ShopGesperrt as exc:
            zeilen += exc.args[0]
            break
        gelesen += len(lauf.fehler) == fehler_vorher
    for zeile in zeilen:
        lauf.luecke(zeile["luecke"])
    lege_ab("tarifwelt", zeilen, lauf, soll=len(MODELL_SLUGS), gelesen=gelesen)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
