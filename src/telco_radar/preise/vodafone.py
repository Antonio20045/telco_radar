"""Liest die Preise von Vodafone: je Gerät der Liste alle Tarife und Ratenlaufzeiten.

Die Liste nennt die Geräte, die Seite eines Geräts die Preise
(`collect.geraete.vodafone`). Bei der FamilyCard steckt das Gerät im Tarifpreis:
eine benannte Lücke, kein geschätzter Preis.

Start: python -m telco_radar.preise.vodafone
"""

from __future__ import annotations

import json
import logging
import time
from collections.abc import Callable
from typing import Any

from telco_radar.angebot_ende import ANGEBOT_VOLLSTAENDIG
from telco_radar.collect.geraete import vodafone
from telco_radar.collect.geraete.basis import GeraeteAbrufFehler

from .lesen import (
    Lauf,
    buendel_aus_zeile,
    gebremstes_loch,
    lade_http_cfg,
    lade_quellen,
    lege_ab,
    tabellenzeile,
)

log = logging.getLogger(__name__)

LISTE_URL = (
    "https://api.vodafone.de/glados/v2/hardware/v2"
    "?businessTransaction=newContract&salesChannel=Online.Consumer"
)
LISTE_WARTEZEIT = 90
"""Sekunden. Die Liste ist zweimal an den üblichen 20 Sekunden gescheitert."""
PAUSE_NACH_403 = 60


def finde_geraete(hole: Callable, lauf: Lauf) -> dict[str, str]:
    """Je Gerät der Liste die Adresse seiner Preise und sein Name."""
    text = _lies_liste(hole)
    adressen = vodafone.ernte(text, LISTE_URL)
    liste = json.loads(text).get("data") or {}
    namen = {
        str(g.get("virtualItemId") or "").strip(): str(g.get("modelName") or "").strip()
        for g in liste.get("devices") or []
    }
    if (nennt := liste.get("numberOfDevices")) != len(adressen):
        # Die Liste ist unvollständig: Kein fehlendes Gerät gilt als weg.
        lauf.ausgang("fehler", f"Liste zeigt {len(adressen)} von {nennt} Geräten")
    return {
        url: namen.get(url.split("/virtualItem/")[1].split("?")[0], "")
        for url in adressen
    }


def _lies_liste(hole: Callable) -> str:
    status, text = _mit_zweitem_versuch(hole)
    if status == 403:
        log.warning("Vodafone-Liste: HTTP 403, ein zweiter Versuch nach einer Pause")
        time.sleep(PAUSE_NACH_403)
        status, text = _mit_zweitem_versuch(hole)
    if not 200 <= status < 300:
        raise GeraeteAbrufFehler(f"Vodafone-Liste: HTTP {status}", status=status)
    return text


def _mit_zweitem_versuch(hole: Callable) -> Any:
    try:
        return hole(LISTE_URL)
    except Exception as exc:  # noqa: BLE001 - die Liste ist langsam
        log.warning("Vodafone-Liste: zweiter Versuch nach %s", exc)
        return hole(LISTE_URL)


def lies_geraet(
    hole: Callable, kopfzeilen: dict, url: str, geraet: str, lauf: Lauf
) -> list[dict] | None:
    """Alle Zeilen eines Geräts; None, wenn der Shop seine Seite nicht zeigt."""
    try:
        status, text = hole(url, kopfzeilen=kopfzeilen)
    except Exception as exc:  # noqa: BLE001 - ein Gerät hält die anderen nicht auf
        _nicht_gelesen(lauf, geraet, f"{type(exc).__name__}: {exc}")
        return None
    if not 200 <= status < 300:
        _nicht_gelesen(lauf, geraet, f"HTTP {status}")
        return None
    saetze = vodafone.lies_buendel(text, url)
    if not saetze:
        lauf.ausgang("keine_zeilen", "keine Angebote gelesen", geraet=geraet)
        return []
    _benenne_tarife(hole, kopfzeilen, saetze, geraet, lauf)
    if not all(satz.get(ANGEBOT_VOLLSTAENDIG) for satz in saetze):
        lauf.ausgang("fehler", "nicht alle Tarife lesbar", geraet=geraet)
    zeilen = []
    for satz in saetze:
        if not str(satz.get("tarif_name") or "").strip():
            lauf.luecke("Angebot ohne Tarifname")
            continue
        name = str(satz.get("strukturierter_name") or "").strip()
        buendel = buendel_aus_zeile("Vodafone", satz, name)
        if buendel is None:
            lauf.ausgang("keine_zeilen", "Angebot verworfen", geraet=geraet)
            continue
        zeilen.append(tabellenzeile(buendel, name))
    return zeilen


def _nicht_gelesen(lauf: Lauf, geraet: str, grund: str) -> None:
    lauf.fehler.append(f"{geraet}: {grund}")
    lauf.ausgang("fehler", grund, geraet=geraet)


def _benenne_tarife(
    hole: Callable, kopfzeilen: dict, saetze: list[dict], geraet: str, lauf: Lauf
) -> None:
    """Die Seite des Geräts nennt nur Kennungen; die Namen stehen in der Tarifliste."""
    proben: dict = {"verworfen": [], "total_ok": 0, "total_fehlt": 0}
    try:
        vodafone.loese_tarifnamen(hole, kopfzeilen, saetze, proben)
    except Exception as exc:  # noqa: BLE001 - ohne Namen bleibt eine benannte Lücke
        lauf.fehler.append(f"{geraet}: Tarifnamen: {type(exc).__name__}: {exc}")
    for satz in proben["verworfen"]:
        lauf.luecke(f"Verworfen: {satz.get('grund') or 'unbekannt'}")


def main() -> int:
    """Liest alle Geräte und legt Tabelle und Bericht ab."""
    lauf = Lauf("Vodafone")
    http_cfg, quelle = lade_http_cfg(), lade_quellen()["Vodafone"]
    kopfzeilen = dict(quelle.get("kopfzeilen") or {})
    hole = gebremstes_loch(http_cfg, quelle, lauf)
    hole_liste = gebremstes_loch(
        {**http_cfg, "timeout_seconds": LISTE_WARTEZEIT}, quelle, lauf
    )
    try:
        geraete = finde_geraete(
            lambda url: hole_liste(url, kopfzeilen=kopfzeilen), lauf
        )
    except Exception as exc:  # noqa: BLE001 - ohne Liste gibt es keine Zeile von heute
        lauf.fehler.append(f"Geräteliste: {type(exc).__name__}: {exc}")
        geraete = {}
    je_geraet = [
        lies_geraet(hole, kopfzeilen, url, name, lauf) for url, name in geraete.items()
    ]
    gelesene = [eines for eines in je_geraet if eines is not None]
    zeilen = [zeile for eines in gelesene for zeile in eines]
    for zeile in zeilen:
        lauf.luecke(zeile["luecke"])
    lege_ab("vodafone", zeilen, lauf, soll=len(geraete), gelesen=len(gelesene))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
