"""Vodafone Young: die Tarife „GigaMobil Young“ als eigene Buendel (23.11.2026).

Dieselbe Tarifschnittstelle liefert mit `salesChannel=Online.Young` die Tarife
„GigaMobil Young XS“ bis „XL“ (`virtualItemId` 138 bis 142) in derselben Form wie
Mobil XS bis XL. Welche die Produktseite waehlbar macht, sagt ihre Young-Liste
(`vodafone_sicht.junge_tarife`: 138, 139 und 142; 140 und 141 sind ausgeblendet).
Sie werden eigene Saetze mit `kundengruppe: "young"` und dem Originalnamen des
Anbieters; der Name trennt sie im Schluessel von den Standardtarifen. Ein
Young-Satz ohne „Young“ im Namen wuerde einen Standardsatz ueberschreiben und wird
verworfen. Ein Geraet, dessen Young-Abruf scheitert, gilt nicht als vollstaendig
gelesen (`vodafone_sicht.vermerke`). Auch fuer Young gilt `vodafone_raten`.
"""

from __future__ import annotations

import logging
import time
from collections.abc import Callable
from dataclasses import dataclass, field

from ..http import _frist_reicht_fuer
from . import vodafone_sicht as sicht

log = logging.getLogger("telco_radar.collect.geraete.vodafone")

KUNDENGRUPPE_YOUNG = "young"
"""`Buendel.kundengruppe` der Tarife fuer Kunden unter 28; `None` heisst Standard."""
CONSUMER = "Online.Consumer"


@dataclass
class Antworten:
    """Was die Tarifschnittstelle je Variante (`hardwareId`) gesagt hat."""

    vollstaendig: dict = field(default_factory=dict)
    """hwid -> sichtbare (Tarifname, Komposition)-Paare des Kanals consumer."""
    hash_namen: dict = field(default_factory=dict)
    verborgen: set = field(default_factory=set)
    junge: dict = field(default_factory=dict)
    """hwid -> sichtbare Young-Paare."""
    young_gelesen: set = field(default_factory=set)
    """hwid, deren Young-Antwort gelesen wurde (auch ohne sichtbares Angebot)."""


YOUNG_RESERVE_SEKUNDEN = 300.0
"""Restzeit des Jobs, die nach allen Young-Abrufen noch uebrig sein muss; sonst
bleibt Young ungelesen (CLAUDE.md Regel 8: das Budget rechnet gegen die Restzeit)."""


def hole_je_geraet(
    abruf: Callable, je_geraet: dict, lesung: sicht.Lesung, je_abruf: int, takt: float
) -> Antworten:
    """Je Geraet die Tarifantworten holen: ZUERST alle des Kanals consumer, danach
    Young (wenn die Produktseite eine Young-Liste hat und die Restzeit des Jobs
    reicht), gefiltert nach dem, was die Seite zeigt. `abruf(geraet, hardware_ids,
    kanal)` liefert `hwid -> Paare` (leer bei Scheitern); zwischen zwei Abrufen
    liegen mindestens `takt` Sekunden. Die Abrufe sind SAMMEL-ABRUFE ueber alle
    `hardwareId` des Laufs (Beleg 08.12.2026: ein Abruf mit allen 164 IDs, HTTP
    200, alle beantwortet); `je_abruf` ist nur noch die Obergrenze je Abruf
    (URL-Laenge), keine Stueckelung je Geraet mehr. Young kommt nach den
    Standardtarifen, damit ein Zeitmangel sie nie kostet;
    reicht die Restzeit nicht, bleiben die uebrigen Geraete „Young nicht gelesen“."""
    antworten = Antworten()
    alle_ids = sorted({hwid for geraet in je_geraet for hwid in je_geraet[geraet]})
    teile = [
        (f"alle ({len(alle_ids)} IDs)", alle_ids[i : i + je_abruf])
        for i in range(0, len(alle_ids), je_abruf)
    ]
    letzter = 0.0
    for kanal in (CONSUMER, sicht.SALES_CHANNEL_YOUNG):
        if kanal != CONSUMER and lesung.young_sichtbar is None:
            break
        for nr, (geraet, teil) in enumerate(teile):
            rest = takt * (len(teile) - nr) + YOUNG_RESERVE_SEKUNDEN
            if kanal != CONSUMER and not _frist_reicht_fuer(rest):
                log.warning(
                    "Vodafone: Restzeit des Jobs reicht nicht fuer die Young-Abrufe - "
                    "%d von %d Abrufen ausgelassen, Young dieser Geraete nicht gelesen",
                    len(teile) - nr,
                    len(teile),
                )
                break
            warte = takt - (time.monotonic() - letzter)
            if letzter and warte > 0:
                time.sleep(warte)
            letzter = time.monotonic()
            _lies(antworten, abruf(geraet, teil, kanal), teil, kanal, lesung)
    return antworten


def _lies(antworten: Antworten, antwort: dict, teil: list, kanal: str, lesung) -> None:
    for hwid, alle in antwort.items():
        if kanal != CONSUMER:
            if hwid in teil:
                antworten.young_gelesen.add(hwid)
                antworten.junge[hwid] = sicht.sichtbare_young(
                    alle, lesung.young_sichtbar, lesung.keine_36
                )
            continue
        eintraege, weg = sicht.sichtbare_angebote(
            alle, lesung.ausgeblendet, lesung.keine_36
        )
        antworten.verborgen |= weg
        if hwid in teil and eintraege:
            antworten.vollstaendig[hwid] = eintraege
        for name, k in eintraege:
            h = str(k.get("offerCoreHash") or "").strip()
            if h:
                antworten.hash_namen[h] = name


def junge_saetze(alle_angebote: Callable, vorlage: dict, hwid: str, antworten,
                 proben: dict | None = None) -> list:
    """Die Young-Rohsaetze einer Variante mit `kundengruppe` (`alle_angebote` ist
    `vodafone._alle_angebote`). `proben` merkt verworfene Sätze mit Grund."""
    return nur_young(
        alle_angebote(
            vorlage,
            hwid,
            antworten.junge.get(hwid, []),
            {"kundengruppe": KUNDENGRUPPE_YOUNG},
            proben,
        )
    )


def nur_young(saetze: list) -> list:
    """Die Young-Rohsaetze, deren Name „Young“ nennt; ein anderer wird gezaehlt
    verworfen (Schluessel = Name, er wuerde einen Standardsatz ueberschreiben)."""
    echte = [s for s in saetze if "young" in str(s["tarif_name"]).casefold()]
    if len(echte) != len(saetze):
        log.warning(
            "Vodafone: %d Young-Angebote ohne „Young“ im Tarifnamen verworfen",
            len(saetze) - len(echte),
        )
    return echte
