"""Belegbezug einer Historienzeile: welches Bild gehört zu welcher Messung.

Jede Zeile von ``data/state/geraete_tco_historie/<datum>.jsonl`` trägt seit dem
23.11.2026 den Bezug ihrer Messung (Antonio: der Beleg hängt dauerhaft an Anbieter,
Quelle, Abrufzeit, Lauf und den damals erfassten Preisbestandteilen):

``beleg_id``       volle Kennung des Bilds (SHA-256 aus Screenshot und Mitschnitt,
                   ``klickbeleg.beleg_id``); ihre ersten Zeichen stehen im Dateinamen
``beleg_status``   ``gebunden`` | ``abweichend`` | ``offen`` (``klick_beleg_bindung``)
``quelle_art``     ``klick`` für ein Klick-Bündel, sonst leer (Adapterzeile)
``abgerufen_um``   Zeitpunkt des Belegs, UTC ``JJJJ-MM-TTTHH:MM:SSZ``; nur wenn das
                   Bild ihn nennt, nie aus dem Messtag erfunden
``lauf_id``        Kennung des Laufs (``lauf_kennung``: Actions-Lauf und Versuch)
``tages_belege``   die Bezüge früherer Läufe DESSELBEN Tages mit ihren
                   Preisbestandteilen (``PREISFELDER``): ein zweiter Lauf ersetzt die
                   Zeile des Tages, aber keinen Beleg

Altbestand (vor dem 23.11.2026) trägt keines dieser Felder und bleibt unverändert: die
Seite nennt ihn „Beleg nicht archiviert“, nie mit einem heutigen Bild aufgefüllt. Reines
Stdlib-Modul ohne Netz (Clean Code 1: ein Ort für Bau und Lesen des Bezugs).
"""

from __future__ import annotations

import os
from collections.abc import Mapping

BEZUGSFELDER = ("beleg_id", "beleg_status", "quelle_art", "abgerufen_um", "lauf_id")
"""Die Felder des Bezugs einer Zeile; leere stehen nicht in der Historie."""
FRUEHERE = "tages_belege"
PREISFELDER = (
    "tarif_monatlich",
    "buendel_monatlich",
    "geraet_zuzahlung",
    "geraet_monatsrate",
    "laufzeit_monate",
    "anschlusspreis",
    "gesamt",
)
"""Die Preisbestandteile, die ein früherer Lauf des Tages mit seinem Beleg behält."""


def lauf_kennung(umgebung: Mapping[str, str] | None = None) -> str:
    """Kennung des Laufs: ``<GITHUB_RUN_ID>-<Versuch>`` in Actions, sonst ``lokal``."""
    env = os.environ if umgebung is None else umgebung
    lauf = (env.get("GITHUB_RUN_ID") or "").strip()
    if not lauf:
        return "lokal"
    return f"{lauf}-{(env.get('GITHUB_RUN_ATTEMPT') or '1').strip()}"


def bezug_aus_buendel(satz: object, lauf_id: str) -> dict[str, str]:
    """Der Bezug eines ``tco_model.Buendel`` als Felder der Historienzeile; leere Werte
    entfallen (nie ein leerer Wert, der nach einem Bild aussähe)."""
    roh = {
        "beleg_id": getattr(satz, "beleg_id", ""),
        "beleg_status": getattr(satz, "beleg_status", ""),
        "quelle_art": getattr(satz, "quelle_art", ""),
        "abgerufen_um": getattr(satz, "beleg_zeit", ""),
        "lauf_id": lauf_id,
    }
    return {k: str(v) for k, v in roh.items() if v}


def hat_bezug(zeile: Mapping) -> bool:
    """Trägt die Zeile einen Beleg (``beleg_id``)? Altbestand und Adapterzeilen ohne
    Bild: nein."""
    return bool(str(zeile.get("beleg_id") or "").strip())


def bezug_der_zeile(zeile: Mapping) -> dict:
    """Der Bezug einer Zeile mit ihren Preisbestandteilen, für ``tages_belege``."""
    eintrag = {k: zeile[k] for k in BEZUGSFELDER if zeile.get(k)}
    eintrag.update({k: zeile.get(k) for k in PREISFELDER if k in zeile})
    return eintrag


def _gleiches_bild(a: Mapping, b: Mapping) -> bool:
    """Dieselbe Kennung ist dasselbe Bild: ein späterer Lauf, der die Messung ohne neue
    Aufnahme übernimmt, trägt eine andere ``lauf_id`` und dieselbe ``beleg_id``."""
    kennung = a.get("beleg_id")
    return bool(kennung) and kennung == b.get("beleg_id")


def tages_bezuege(zeile: Mapping) -> list[dict]:
    """Alle Bezüge der Zeile eines Tages, der jüngste (die Zeile selbst, wenn sie einen
    trägt) zuletzt; die Reihenfolge ist die der Läufe. Gleiche ``beleg_id`` zählt
    einmal (auch im Altbestand, der sie doppelt führt); es bleibt der spätere Bezug."""
    frueher = [dict(e) for e in zeile.get(FRUEHERE) or [] if isinstance(e, Mapping)]
    alle = frueher + ([bezug_der_zeile(zeile)] if hat_bezug(zeile) else [])
    einzeln: list[dict] = []
    for bezug in alle:
        stelle = next(
            (i for i, e in enumerate(einzeln) if _gleiches_bild(e, bezug)), None
        )
        if stelle is None:
            einzeln.append(bezug)
        else:
            einzeln[stelle] = bezug
    return einzeln


def fuehre_zusammen(alt: Mapping | None, neu: dict) -> dict:
    """Setzt ``neu`` an die Stelle von ``alt`` (dasselbe Bündel am selben Tag) und
    behält die Bezüge der älteren Läufe in ``tages_belege``.

    Der Beleg des ersetzten Laufs geht mit seinen Preisbestandteilen in die Liste, wenn
    er einen trägt und nicht dasselbe Bild ist (gleiche ``beleg_id``, auch aus einem
    anderen Lauf); ``neu`` bleibt sonst unverändert. Ein Altbestand ohne Bezug fügt
    nichts hinzu (nichts zum Aufbewahren, nichts zum Erfinden)."""
    if alt is None:
        return neu
    bisher = tages_bezuege(alt)
    eigene = bezug_der_zeile(neu) if hat_bezug(neu) else None
    behalten: list[dict] = []
    for eintrag in bisher:
        if eigene is not None and _gleiches_bild(eintrag, eigene):
            continue
        if any(_gleiches_bild(eintrag, e) for e in behalten):
            continue
        behalten.append(eintrag)
    if behalten:
        neu[FRUEHERE] = behalten
    else:
        neu.pop(FRUEHERE, None)
    return neu


def merke(vorgemerkt: dict, schluessel: tuple, zeile: dict) -> None:
    """Merkt ``zeile`` unter ``schluessel`` vor; eine schon vorgemerkte Zeile desselben
    Bündels am selben Tag geht mit ihrem Bezug in ``tages_belege``."""
    vorgemerkt[schluessel] = fuehre_zusammen(vorgemerkt.get(schluessel), zeile)
