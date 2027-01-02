"""Bewerten: Die gute KI liest jede Meldung und schreibt auf, was sie bedeutet."""

from __future__ import annotations

import json
import logging
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any
from urllib.parse import urlsplit

from ..config import Config, is_theme_key
from ..models import Item
from ..textwerkzeug import extract_json
from . import anweisungen
from .ereignisse import Ereignis, Ereignisgedaechtnis, Frage
from .gedaechtnis import SeenStore
from .vorsortieren import Bereiche, lesetext

log = logging.getLogger(__name__)

STAPEL = 24
TEXT_ZEICHEN = 2500
ZAHLEN = ("relevance", "ctm_bezug")
"""Alle anderen Angaben der KI zu einer Meldung sind Text."""


@dataclass(frozen=True)
class Ki:
    """``billig`` und ``gut`` bekommen Anweisung und Text und liefern die Antwort.

    ``modell`` nennt das Modell hinter ``gut``; es steht auf der Transparenzseite.
    """

    billig: Frage
    gut: Frage
    modell: str


@dataclass(frozen=True)
class Urteil:
    """Je Bereich Zusammenfassung und bewertete Meldungen, und was liegen blieb.

    ``ungelesen`` sind Kennungen von Meldungen, ``gescheitert`` Schlüssel von
    Bereichen, von denen die KI gar nichts gelesen hat.
    """

    bereiche: dict[str, dict[str, Any]]
    protokoll: list[dict[str, Any]] = field(default_factory=list)
    ungelesen: set[str] = field(default_factory=set)
    gescheitert: set[str] = field(default_factory=set)


_Gelesen = tuple[dict[str, Any], dict[str, Any], list[str]]
"""Inhalt eines Bereichs, seine Zeile im Protokoll, Kennungen ungelesener Meldungen."""


def bewerte(bereiche: Bereiche, cfg: Config, ki: Ki, sprache: str) -> Urteil:
    """Lässt jeden Bereich in Stapeln lesen; ein Ausfall kostet nur seinen Teil."""

    def lies(bereich: str) -> _Gelesen:
        name = cfg.bereich_names.get(bereich, bereich)
        meldungen = bereiche[bereich][: _hoechstmenge(cfg)]
        return _lies_bereich(bereich, name, meldungen, cfg, ki, sprache)

    urteil = Urteil({})
    gleichzeitig = max(1, int(cfg.settings.get("llm_max_workers", 4)))
    with ThreadPoolExecutor(gleichzeitig) as pool:
        ergebnisse = pool.map(lies, bereiche)
        for bereich, ergebnis in zip(bereiche, ergebnisse, strict=True):
            inhalt, protokoll, offen = ergebnis
            urteil.bereiche[cfg.bereich_names.get(bereich, bereich)] = inhalt
            urteil.ungelesen.update(offen)
            urteil.protokoll.append(protokoll)
            if not protokoll["batches_ok"]:
                urteil.gescheitert.add(bereich)
    return urteil


def ohne_urteil(bereiche: Bereiche, cfg: Config) -> Urteil:
    """Alle Meldungen unbewertet, für einen Lauf ohne KI."""
    return Urteil(
        {
            cfg.bereich_names.get(bereich, bereich): {
                "region_summary": "",
                "highlights": [
                    {
                        "title": m.title,
                        "operator": m.operator or m.source_name,
                        "url": m.url,
                        "category": "Unbewertet",
                        "relevance": None,
                        "summary": m.summary[:220],
                        "why_it_matters": "",
                    }
                    for m in meldungen[: _hoechstmenge(cfg)]
                ],
            }
            for bereich, meldungen in bereiche.items()
        }
    )


def ergaenze_herkunft(
    urteil: Urteil, meldungen: list[Item], ereignisse: list[Ereignis]
) -> None:
    """Trägt Datum, Quelle, Bild und weitere Quellen in die bewerteten Meldungen ein."""
    nach_adresse = {m.url: m for m in meldungen}
    belege = {e.meldung.url: e.belege for e in ereignisse}
    for bereich in urteil.bereiche.values():
        for h in bereich["highlights"]:
            url = h.get("url", "")
            m = nach_adresse.get(url)
            tag = m.published.date().isoformat() if m and m.published else None
            h.setdefault("date", tag)
            h.setdefault("source", m.source_name if m else "")
            h.setdefault("source_url", m.source_url if m else "")
            if m and m.image_url:
                h.setdefault("image_url", m.image_url)
            if belege.get(url):
                weitere = [
                    {"source": b.source_name, "url": b.url, "title": b.title}
                    for b in belege[url]
                ]
                h.setdefault("weitere_quellen", weitere)
                h.setdefault("quellenzahl", 1 + len(weitere))


def merke_gelesenes(
    ereignisse: list[Ereignis],
    nachdrucke: list[Ereignis],
    urteil: Urteil,
    gedaechtnisse: tuple[SeenStore, Ereignisgedaechtnis],
    jetzt: datetime,
) -> int:
    """Merkt sich, was gelesen ist, und zählt, was im nächsten Lauf wiederkommt.

    Ein Beleg gilt als gelesen, sobald es die führende Meldung ist.
    """

    def gelesen(e: Ereignis) -> bool:
        m = e.meldung
        return m.id not in urteil.ungelesen and m.region not in urteil.gescheitert

    alle = [*ereignisse, *nachdrucke]
    fertig = [m for e in alle if gelesen(e) for m in (e.meldung, *e.belege)]
    gesehen, berichtet = gedaechtnisse
    gesehen.add(fertig, jetzt)
    berichtet.add(filter(gelesen, ereignisse), jetzt)
    return sum(1 + len(e.belege) for e in alle) - len(fertig)


def _lies_bereich(
    bereich: str,
    name: str,
    meldungen: list[Item],
    cfg: Config,
    ki: Ki,
    sprache: str,
) -> _Gelesen:
    themenfeld = is_theme_key(bereich)
    vorlage = anweisungen.THEMENFELD if themenfeld else anweisungen.BETREIBER
    anweisung = vorlage.format(
        region=name,
        language=sprache,
        CTM_FELDER=anweisungen.CTM_FELDER.format(language=sprache),
        TEXTFELD=anweisungen.TEXTFELD,
    )
    stapel = [meldungen[n : n + STAPEL] for n in range(0, len(meldungen), STAPEL)]

    def lies(nr: int, teil: list[Item]) -> dict[str, Any] | None:
        kopf = f"NEW items for region {name} (batch {nr}/{len(stapel)}, "
        text = f"{kopf}{len(teil)} items):\n{_als_text(teil)}"
        try:
            return _lesbar(extract_json(ki.gut(anweisung, text)))
        except Exception as exc:  # noqa: BLE001 - der nächste Lauf liest sie erneut
            log.error("%s: %d Meldungen nicht gelesen: %s", name, len(teil), exc)
            return None

    gleichzeitig = max(1, int(cfg.settings.get("analyst_batch_workers") or 1))
    with ThreadPoolExecutor(gleichzeitig) as pool:
        antworten = list(pool.map(lies, range(1, len(stapel) + 1), stapel))
    gelesen = [a for a in antworten if a is not None]
    inhalt = {
        "region_summary": " ".join(
            a["region_summary"] for a in gelesen if a["region_summary"]
        ),
        "highlights": [h for a in gelesen for h in a["highlights"]],
    }
    offen = [
        m.id
        for teil, antwort in zip(stapel, antworten, strict=True)
        if antwort is None
        for m in teil
    ]
    protokoll = {
        "items_in": len(meldungen),
        "batches": len(stapel),
        "batches_ok": len(gelesen),
        "highlights": len(inhalt["highlights"]),
        "unread_items": len(offen),
        "model": ki.modell,
        "region": name,
    }
    return inhalt, protokoll, offen


def _lesbar(antwort: Any) -> dict[str, Any]:
    """Zusammenfassung und Meldungen; taugt nichts davon, gilt alles als ungelesen."""
    if not isinstance(antwort, dict):
        raise ValueError("die Antwort ist kein Objekt")
    eintraege = antwort.get("highlights") or []
    if not isinstance(eintraege, list):
        raise ValueError("die Meldungen sind keine Liste")
    meldungen = [h for e in eintraege if (h := _lesbare_meldung(e))]
    if eintraege and not meldungen:
        raise ValueError("keine Meldung ist lesbar")
    zusammenfassung = _ohne_bruchstuecke(str(antwort.get("region_summary") or ""))
    return {"region_summary": zusammenfassung, "highlights": meldungen}


def _lesbare_meldung(eintrag: Any) -> dict[str, Any] | None:
    """Die Meldung ohne Angaben, mit denen die Seite nichts anfangen kann.

    Ohne Adresse fällt sie ganz weg: Jede Aussage verlinkt auf ihre Quelle.
    """
    angaben = eintrag if isinstance(eintrag, dict) else {}
    h: dict[str, Any] = {
        feld: _ohne_bruchstuecke(wert)
        for feld, wert in angaben.items()
        if isinstance(wert, str) and feld not in ZAHLEN
    }
    for feld in ZAHLEN:
        try:
            h[feld] = int(angaben[feld])
        except (KeyError, TypeError, ValueError, OverflowError):
            continue
    try:
        if urlsplit(h.get("url", "")).netloc:
            return h
    except ValueError:
        pass
    log.warning("Unlesbarer Eintrag der KI übergangen: %.160r", eintrag)
    return None


def _ohne_bruchstuecke(text: str) -> str:
    """Ein halbes Emoji in der Antwort ließe sich nicht speichern."""
    return text.encode("utf-8", "ignore").decode("utf-8")


def _als_text(meldungen: list[Item]) -> str:
    """Was die KI je Meldung sieht; ein neues Feld muss hier dazu."""
    zeilen = [
        {
            "title": m.title,
            "operator": m.operator or "",
            "source": m.source_name,
            "date": m.published.date().isoformat() if m.published else None,
            "url": m.url,
            "text": lesetext(m)[:TEXT_ZEICHEN],
        }
        for m in meldungen
    ]
    return json.dumps(zeilen, ensure_ascii=False)


def _hoechstmenge(cfg: Config) -> int | None:
    """Ohne Einstellung gibt es keine; alles wird gelesen."""
    return int(cfg.settings.get("max_items_per_region") or 0) or None
