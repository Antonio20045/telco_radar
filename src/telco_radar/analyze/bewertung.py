"""Die Phase Bewerten & Schreiben: Analysten, Redaktion oder Roh-Digest ohne LLM."""

from __future__ import annotations

import logging
from collections.abc import Callable
from dataclasses import dataclass

from .. import meldungen
from ..config import Config
from ..models import Item
from . import editor
from .takt import Absicherung, Takt

log = logging.getLogger(__name__)


def redaktion_zweistufig(settings: dict, bewertete: int) -> bool:
    """Ob die Redaktion bei ``bewertete`` Meldungen zweistufig schreibt."""
    modus = str(settings.get("editor_modus", "auto") or "auto").lower()
    if modus == "zweistufig":
        return True
    if modus == "einstufig":
        return False
    if modus != "auto":
        log.warning("Unbekannter editor_modus %r - benutze auto", modus)
    schwelle = int(settings.get("editor_zweistufig_ab_meldungen", 120) or 120)
    return bewertete >= schwelle


@dataclass(frozen=True)
class Bewertung:
    """Ergebnis der Phase Bewerten & Schreiben: das Urteil der KI und das Briefing."""

    urteil: meldungen.Urteil
    body: str
    covered: list[str]
    editor_used: bool


def _redigieren(
    cfg: Config,
    urteil: meldungen.Urteil,
    items_by_region: dict[str, list[Item]],
    redaktion: tuple[list, str, str],
    abgesichert: Absicherung,
) -> Bewertung:
    recent, editor_model, language = redaktion
    regional = urteil.bereiche
    themen_mit_inhalt = [
        name
        for name in cfg.theme_names.values()
        if regional.get(name, {}).get("highlights")
    ]
    bewertete = sum(len(r.get("highlights") or []) for r in regional.values())

    def _schreiben() -> Bewertung:
        if redaktion_zweistufig(cfg.settings, bewertete):
            body, covered = editor.synthesize_zweistufig(
                regional,
                recent,
                model=editor_model,
                language=language,
                themenbereiche=themen_mit_inhalt,
                workers=int(cfg.settings.get("llm_max_workers", 4)),
            )
        else:
            body, covered = editor.synthesize(
                regional,
                recent,
                model=editor_model,
                language=language,
                highlight_budget=int(cfg.settings.get("editor_max_highlights", 0) or 0),
                themenbereiche=themen_mit_inhalt,
            )
        return Bewertung(urteil, body, covered, True)

    def _ausfall(exc: Exception) -> Bewertung:
        if cfg.settings.get("publish_requires_editorial_briefing", True):
            raise RuntimeError(
                "Editorial synthesis failed; refusing to publish a raw "
                "source digest. The previous briefing remains live."
            ) from exc
        log.warning(
            "Editorial synthesis failed (%s); publishing a labelled "
            "source-linked fallback digest",
            str(exc)[:180],
        )
        fallback, covered = editor.build_digest(
            items_by_region,
            cfg.bereich_names,
            llm_was_available=False,
            include_note=False,
        )
        body = (
            "## Redaktions-Fallback\n\n"
            "> Die aktuelle Quellenliste konnte wegen einer vorübergehenden "
            "Störung des Analyse-Dienstes nicht redaktionell verdichtet "
            "werden. Die Links und Meldungen stammen trotzdem aus diesem "
            "Lauf; die automatische Redaktion wird im nächsten Lauf erneut "
            "versucht.\n\n" + fallback
        )
        return Bewertung(urteil, body, covered, False)

    return abgesichert(_schreiben, _ausfall)


def _roh_digest(
    cfg: Config,
    items_by_region: dict[str, list[Item]],
    use_llm: bool,
    first_run: bool,
) -> Bewertung:
    body, covered = editor.build_digest(
        items_by_region, cfg.bereich_names, llm_was_available=use_llm
    )
    if first_run:
        body = (
            "> **Erster Lauf (Baseline):** Alle Quellen wurden initial "
            "eingelesen. Ab dem naechsten Lauf erscheinen nur noch "
            "wirklich neue Meldungen.\n\n" + body
        )
    return Bewertung(meldungen.ohne_urteil(items_by_region, cfg), body, covered, False)


def bewerten(
    cfg: Config,
    items_by_region: dict[str, list[Item]],
    neu: tuple[list[Item], bool],
    llm_modus: tuple[bool, bool],
    ki: meldungen.Ki | None,
    editor_model: str,
    language: str,
    recent: Callable[[], list],
    takt: Takt,
) -> Bewertung:
    """Phase Bewerten & Schreiben: Analysten und Redaktion oder Roh-Digest ohne LLM."""
    use_llm, abgeschaltet = llm_modus
    new_items, first_run = neu
    ta = takt.stoppuhr()
    if ki and new_items:
        urteil = meldungen.bewerte(items_by_region, cfg, ki, language)
        bewertung = _redigieren(
            cfg,
            urteil,
            items_by_region,
            (recent(), editor_model, language),
            takt.abgesichert,
        )
    else:
        if (
            new_items
            and not abgeschaltet
            and cfg.settings.get("publish_requires_editorial_briefing", True)
        ):
            raise RuntimeError(
                "No editorial model is available; refusing to publish a raw "
                "source digest. The previous briefing remains live."
            )
        if use_llm and not new_items:
            log.info("No new items - writing empty briefing")
        bewertung = _roh_digest(cfg, items_by_region, bool(use_llm), first_run)
    takt.phase(
        "Bewerten & Schreiben",
        takt.stoppuhr() - ta,
        f"{sum(len(r.get('highlights') or []) for r in bewertung.urteil.bereiche.values())} "
        f"bewertete Meldungen"
        if use_llm
        else "ohne KI (Roh-Digest)",
    )
    return bewertung
