"""Pflichtmodelle zuerst in die Buendel-Vertiefung.

`vertiefe_buendel` (siehe `o2.py`) teilt ihr Zeitbudget ueber ALLE Geraete
eines Katalogs, in Katalogreihenfolge. Ohne eigene Reihenfolge verbraucht
sich das Budget an Geraeten ohne Pflichtzelle (Befund 07.11.2026, o2:
einige Pflichtmodelle blieben bei einer Speichergroesse stehen, waehrend
andere Geraete alle Speicher und Laufzeiten bekamen). Die Reihenfolge kommt
aus `config/geraete_abdeckung.yaml` - derselben Liste, gegen die der
Waechter schon misst, keine neue Sonderliste.
"""

from __future__ import annotations

import re
from functools import lru_cache
from pathlib import Path

import yaml

_ABDECKUNG_PFAD = (
    Path(__file__).resolve().parents[4] / "config" / "geraete_abdeckung.yaml"
)


@lru_cache(maxsize=1)
def _abdeckung() -> dict:
    """Die Abdeckung-Config. Eine fehlende Datei ist eine leere Config, kein Fehler
    - dieselbe Konvention wie bei den anderen Loadern dieses Pakets."""
    try:
        return yaml.safe_load(_ABDECKUNG_PFAD.read_text(encoding="utf-8")) or {}
    except OSError:
        return {}


def pflicht_modelle() -> frozenset[str]:
    """`pflicht_modelle` aus der Abdeckung-Config."""
    return frozenset(_abdeckung().get("pflicht_modelle") or [])


def nach_prioritaet(gemappt: list[dict]) -> list[dict]:
    """Pflichtmodelle stabil nach vorn - innerhalb jeder Gruppe bleibt die
    Katalogreihenfolge."""
    prioritaet = pflicht_modelle()
    if not prioritaet:
        return gemappt
    return sorted(gemappt, key=lambda satz: satz.get("device_id") not in prioritaet)


_STUFE_RE = re.compile(r"^(\d+)gb$")


def belegte_luecken(anbieter: str, heute: str) -> dict[str, set | None]:
    """device_id -> Speicherstufen (GB), die der Anbieter belegt NICHT führt, nach den
    gültigen `belegte_luecken` der Abdeckung-Config (`heute` <= `bis`); `None` heißt
    das ganze Modell. Nach Ablauf zählt die Stufe wieder, der Lauf prüft sie neu."""
    out: dict[str, set | None] = {}
    for e in _abdeckung().get("belegte_luecken") or []:
        if e.get("anbieter") != anbieter or str(e.get("bis")) < heute:
            continue
        stufen = {
            int(m[1]) for s in e.get("speicher") or [] if (m := _STUFE_RE.match(s))
        }
        for modell in e.get("modelle") or []:
            alt = out.get(modell, set())
            out[modell] = None if not stufen or alt is None else alt | stufen
    return out


def mit_katalogstufen(
    gemappt: list[dict], katalog, anbieter: str = "", heute: str = "0000-00-00"
) -> list[dict]:
    """Jedem Satz die Speicherstufen seines Katalogeintrags mitgeben
    (`katalog_speicher`, leer ohne Eintrag), ohne die belegten Lücken des Anbieters
    (`belegte_luecken`). Die Vertiefung liest damit nur dort weitere Seiten, wo eine
    Stufe der Startseite fehlt, die der Anbieter führen könnte (`o2_folgeseiten`)."""
    luecken = belegte_luecken(anbieter, heute)
    out = []
    for satz in gemappt:
        geraet = katalog.nach_id(satz.get("device_id") or "")
        stufen = sorted(geraet.speicher) if geraet is not None else []
        weg = luecken.get(satz.get("device_id") or "", set())
        stufen = [] if weg is None else [s for s in stufen if s not in weg]
        out.append({**satz, "katalog_speicher": stufen})
    return out


def zeitvermerke(zaehler: dict, url: str) -> list[str]:
    """Was die Zeit der Vertiefung abgeschnitten hat, als benannte Lücke für
    `Anbieterbilanz.gedeckelt` (nicht nur im Zählerlog)."""
    out = []
    if n := zaehler.get("young_frist"):
        out.append(f"{url}: Young: {n} Geraete (Frist)")
    if n := int(zaehler.get("farbseiten_gedeckelt", 0)) + int(
        zaehler.get("young_farbseiten_gedeckelt", 0)
    ):
        out.append(f"{url}: Farbseiten: Deckel erreicht, {n} Geraete ohne Farbpruefung")
    return out
