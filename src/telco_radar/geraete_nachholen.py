"""Nachholen am selben Tag: Pflichtanbieter ohne frisches Bündel (Nacht 22.11.2026).

Befund: o2 war in der Nacht in Wartung, der Lauf maß o2 mit 0 Zeilen. Die Ersatztermine
(09:47 und 15:47 UTC) maßen NICHT nach, denn der Wächter „Heute schon gemessen?“ in
``geraete.yml`` verglich nur ``updated`` aus ``geraete_tco.json``, und ``TcoDB.save``
setzt es bei jedem Lauf: ein ganzer Tag ohne o2.

Jetzt schreibt der Lauf vor dem Speichern das Feld ``nachholen``
(``offene_pflichtanbieter``): die Pflichtanbieter aus ``config/geraete_abdeckung.yaml``
ohne frisches Bündel am Messtag, nach derselben Definition wie der Abdeckungswächter
(``buendel_abdeckung.pruefe``).
Ist es nicht leer, crawlt ein Ersatztermin mit ``--nur <Liste>``; der Lauf misst dann
nur diese Anbieter (``teil_quellen``) und fasst die übrigen nicht an:

* ihre Listungen altern nicht und ihre Messtage bleiben (kein Sammeln, kein
  ``mark_stale``: „nicht gelesen“ ist nicht „leer“);
* Händler (Tarifwelt, SIM-only-Referenzen) werden am selben Tag nicht zweimal gemessen;
* die Klick-Sätze und ``erfassung`` der übrigen Anbieter bleiben, wie der Morgenlauf sie
  schrieb (``klick_fuer``);
* die Historie des Tages wird je (Bündel, Datum) ersetzt, nie gekürzt
  (``tco_historie.schreibe_tag``);
* die Lauf-Datei des Tages ersetzt nur die Zeilen der nachgeholten Anbieter
  (``vereine``).
"""

from __future__ import annotations

import logging
from collections.abc import Iterable, Sequence
from pathlib import Path

import yaml

from .analyze.buendel_abdeckung import lade_pflicht, pruefe
from .analyze.klick_ausfall import luecken_im_repo
from .analyze.klick_erfassung import TRENNER
from .geraete_config import QuellenConfig

log = logging.getLogger(__name__)

PFLICHT_DATEI = ("config", "geraete_abdeckung.yaml")
TARIFWELT_NICHT_NACHGEHOLT = {
    "status": "nicht_nachgeholt",
    "grund": "Nachhollauf: Händler werden am selben Tag nicht zweimal gemessen",
}


def pflichtanbieter(root: Path) -> list[str]:
    """Die festen Pflichtanbieter (Netzbetreiber) der Abdeckungs-Konfiguration."""
    daten = yaml.safe_load(Path(root).joinpath(*PFLICHT_DATEI).read_text("utf-8"))
    return [str(a) for a in (daten or {}).get("pflicht_anbieter") or []]


def nur_aus_text(text: str) -> tuple[str, ...]:
    """``--nur o2,congstar`` als Tupel; leer heißt: kein Nachhollauf."""
    return tuple(dict.fromkeys(n.strip() for n in (text or "").split(",") if n.strip()))


def offene_pflichtanbieter(
    buendel: Iterable[dict], heute: str, root: Path
) -> list[str] | None:
    """Pflichtanbieter ohne frisches Bündel am Messtag ``heute``.

    Dieselbe Zählung wie der Abdeckungswächter (Befund ``anbieter_leer``): frisch ist
    ein Bündel mit ``last_verified == heute`` im Zustand ``neu``; ein Anbieter mit
    belegter Lücke (nicht erreichbar) zählt nicht, sonst crawlte jeder Ersatztermin
    ihn erneut. ``None`` heißt „nicht bestimmbar“ (Konfiguration unlesbar), nie
    „nichts offen“; der Grund steht im Log.
    """
    try:
        pflicht = lade_pflicht(Path(root).joinpath(*PFLICHT_DATEI))
        pflicht["luecken"] = {
            **luecken_im_repo(Path(root), heute),
            **pflicht["luecken"],
        }
        gezaehlt = pruefe({"updated": heute, "buendel": list(buendel)}, [], pflicht)
        leer = {b.anbieter for b in gezaehlt.befunde if b.art == "anbieter_leer"}
        offen = [a for a in pflicht["stufen_quellen"] if a in leer]
    except (OSError, ValueError, KeyError, TypeError, yaml.YAMLError) as exc:
        log.warning("Nachholen nicht bestimmbar: %s: %s", type(exc).__name__, exc)
        return None
    if offen:
        log.warning("Nachholen: kein frisches Bündel für %s", ", ".join(offen))
    return offen


def teil_quellen(quellen: QuellenConfig, nur: Sequence[str], root: Path):
    """Nur die genannten Anbieter; ohne ``nur`` unverändert.

    Erlaubt sind nur Pflichtanbieter (Netzbetreiber) mit eigener Quelle: Händler sind
    kein Nachhol-Ziel. Ein anderer Name ist ein Fehler, kein stilles Weglassen."""
    if not nur:
        return quellen
    erlaubt = set(pflichtanbieter(root))
    vorhanden = {a.name for a in quellen.anbieter}
    falsch = [n for n in nur if n not in erlaubt or n not in vorhanden]
    if falsch:
        raise ValueError(
            f"--nur: {', '.join(falsch)} ist kein Pflichtanbieter mit eigener Quelle "
            f"(erlaubt: {', '.join(sorted(erlaubt & vorhanden))})"
        )
    return QuellenConfig(anbieter=[a for a in quellen.anbieter if a.name in nur])


def _anbieter_von(schluessel: str) -> str:
    return schluessel.split(TRENNER, 1)[0]


def klick_fuer(zug, erfassung_alt: dict, nur: Sequence[str]):
    """Die Klick-Zusammenführung eines Nachhollaufs auf ``nur`` begrenzt.

    Gibt ``(zug, erfassung)`` zurück: die Rohsätze nur der nachgeholten Anbieter und
    ``erfassung`` mit deren neuem Grund, die übrigen Gründe unverändert aus dem Bestand.
    Ohne ``nur`` bleibt alles, wie es ist."""
    if not nur:
        return zug, zug.erfassung
    zug.rohsaetze = [s for s in zug.rohsaetze if s.get("anbieter") in nur]
    behalten = {k: v for k, v in erfassung_alt.items() if _anbieter_von(k) not in nur}
    neu = {k: v for k, v in zug.erfassung.items() if _anbieter_von(k) in nur}
    return zug, {**behalten, **neu}


def lauf_brauchbar(alt: dict | None) -> bool:
    """Trägt die Lauf-Datei des Tages eine Zählung, in die man Zeilen einsetzen kann?"""
    voll = (alt or {}).get("vollstaendigkeit") or {}
    return bool(voll.get("anbieter")) and not voll.get("fehler")


def vermerke_fehler(alt: dict, nur: Sequence[str], text: str, um: str) -> dict:
    """Lauf-Datei des Tages mit dem Fehler des Teil-Laufs als Vermerk unter
    ``nachgeholt``; Zählung und Bilanz des Morgens bleiben, wie sie sind."""
    bilanz = dict(alt.get("bilanz") or {})
    bilanz["nachgeholt"] = [
        *bilanz.get("nachgeholt", []),
        {"anbieter": list(nur), "um": um, "fehler": text},
    ]
    return {"bilanz": bilanz, "vollstaendigkeit": alt["vollstaendigkeit"]}


def vereine(alt: dict, neu: dict, nur: Sequence[str], um: str) -> dict:
    """Lauf-Datei des Tages: Zeilen von ``nur`` aus ``neu``, der Rest aus ``alt``.

    Bilanz und Zählung der übrigen Anbieter bleiben, wie der Morgenlauf sie schrieb;
    was der Nachhollauf gemessen hat, steht unter ``nachgeholt``."""
    voll = dict(alt["vollstaendigkeit"])
    ersatz = {
        z["name"]: z for z in neu["vollstaendigkeit"]["anbieter"] if z["name"] in nur
    }
    voll["anbieter"] = [ersatz.pop(z["name"], z) for z in voll["anbieter"]] + list(
        ersatz.values()
    )
    bilanz = dict(alt.get("bilanz") or {})
    neue = {
        b["anbieter"]: b
        for b in neu["bilanz"].get("anbieter") or []
        if b["anbieter"] in nur
    }
    bilanz["anbieter"] = [
        neue.pop(b["anbieter"], b) for b in bilanz.get("anbieter") or []
    ] + list(neue.values())
    bilanz["nachgeholt"] = [
        *bilanz.get("nachgeholt", []),
        {"anbieter": list(nur), "um": um, "bilanz": neu["bilanz"]},
    ]
    voll["nachgeholt"] = {
        "anbieter": list(nur),
        "gezaehlt_um": neu["vollstaendigkeit"].get("gezaehlt_um"),
    }
    return {"bilanz": bilanz, "vollstaendigkeit": voll}
