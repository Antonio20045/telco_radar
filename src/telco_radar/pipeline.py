"""Telco Radar pipeline: collect -> dedupe -> analyze -> report -> site.

Usage:
    python -m telco_radar.pipeline [--root .] [--no-llm] [--lookback-days N]
"""

from __future__ import annotations

import argparse
import logging
import os
import sys
import time
from collections import Counter, defaultdict
from collections.abc import Callable
from functools import partial
from dataclasses import dataclass
from datetime import date, datetime, timezone
from pathlib import Path
from typing import TypeVar

from .analyze import diff_curator, llm, llm_frei
from .analyze.llm import llm_available, active_backend
from .analyze.takt import Takt, protokoll
from .collect.quellenabruf import zugang
from . import meldungen
from .config import Config, load_config
from .models import Item
from .naehte import PRODUKTION, Naehte
from .report import bilder as report_bilder
from .report.ausfall import Ausfall
from . import veroeffentlichen, zusatzstufen

log = logging.getLogger("telco_radar")

T = TypeVar("T")
Gesammelt = tuple[list[Item], dict]

LANGUAGES = {"de": "Deutsch", "en": "English"}

_STATUS_SCHLUESSEL = {
    "ok": "ok",
    "empty": "empty",
    "failed": "fail",
    "quarantaene": "quarantaene",
}
_STATUS_RANG = {"fail": 0, "ok": 1, "empty": 2}


OPENAI_KOMPATIBEL = {
    "openai": ("llm_api_base", "openai_analyst_model", "openai_editor_model"),
    "deepseek": (
        "deepseek_api_base",
        "deepseek_analyst_model",
        "deepseek_editor_model",
    ),
}

ANBIETER = ("auto", "anthropic", "bedrock", "frei", *OPENAI_KOMPATIBEL)


def _waehle_anbieter(settings: dict) -> str:
    wanted = str(settings.get("llm_provider", "auto") or "auto").lower()
    if wanted not in ANBIETER:
        log.warning("Unbekannter llm_provider %r - benutze auto", wanted)
        wanted = "auto"

    has_bedrock = bool(os.environ.get("AWS_BEARER_TOKEN_BEDROCK"))
    has_key = bool(os.environ.get("LLM_API_KEY"))

    if wanted == "auto":
        if has_bedrock:
            return "bedrock"
        return "openai" if (has_key and settings.get("llm_api_base")) else "anthropic"

    base_url = ""
    if wanted in OPENAI_KOMPATIBEL:
        base_url = str(settings.get(OPENAI_KOMPATIBEL[wanted][0]) or "")

    fehlt = (
        (wanted == "bedrock" and not has_bedrock)
        or (wanted in OPENAI_KOMPATIBEL and not (has_key and base_url))
        or (wanted == "anthropic" and not os.environ.get("ANTHROPIC_API_KEY"))
    )
    if fehlt:
        log.warning(
            "llm_provider=%s, aber Schluessel oder Basis-URL fehlen - "
            "der Lauf faellt auf den Notfall-Digest zurueck",
            wanted,
        )

    if wanted != "bedrock":
        os.environ.pop("AWS_BEARER_TOKEN_BEDROCK", None)
    if wanted not in OPENAI_KOMPATIBEL:
        os.environ.pop("LLM_API_KEY", None)
    elif base_url:
        os.environ["LLM_API_BASE"] = base_url
    return wanted


def _modelle_fuer_anbieter(
    settings: dict, anbieter: str, fallback_model: str
) -> tuple[str, str]:
    if anbieter == "bedrock":
        chain_head = llm.set_model_chain(settings.get("bedrock_model_chain") or [])
        return (
            (settings.get("bedrock_analyst_model") or chain_head or fallback_model),
            (settings.get("bedrock_editor_model") or chain_head or fallback_model),
        )
    if anbieter == "frei":
        return llm_frei.einrichten(settings, llm.set_model_chain, fallback_model)
    if anbieter in OPENAI_KOMPATIBEL:
        _, analyst_key, editor_key = OPENAI_KOMPATIBEL[anbieter]
        return (
            settings.get(analyst_key) or fallback_model,
            settings.get(editor_key) or fallback_model,
        )
    return (
        settings.get("analyst_model", fallback_model),
        settings.get("editor_model", fallback_model),
    )


def _mechanik_modell(settings: dict, anbieter: str, fallback: str) -> str:
    return str(settings.get(f"{anbieter}_mechanik_model") or "").strip() or fallback


ANKER_REDAKTION = "claude-sonnet-5"
ANKER_MECHANIK = "claude-haiku-4-5-20251001"


def anker_modelle(settings: dict) -> tuple[str, str]:
    """(Redaktionsanker, Mechanikanker), oder ``("", "")``, wenn abgeschaltet."""
    if not settings.get("llm_anker", True):
        return "", ""
    return (
        str(settings.get("anker_redaktion_model", ANKER_REDAKTION) or "").strip(),
        str(settings.get("anker_mechanik_model", ANKER_MECHANIK) or "").strip(),
    )


def _registriere_ausweichmodell(
    settings: dict, analyst_model: str, editor_model: str
) -> bool:
    erlaubt = settings.get("editor_model_fallback", True) and analyst_model
    if not erlaubt or any(anker_modelle(settings)):
        return False
    llm.set_fallback(editor_model, analyst_model)
    return True


def _registriere_anker(
    settings: dict, analyst_model: str, editor_model: str, mechanik_model: str
) -> dict[str, str]:
    redaktion, mechanik = anker_modelle(settings)
    if not (redaktion or mechanik):
        return {}
    gesetzt: dict[str, str] = {}
    anker_namen = {redaktion, mechanik} - {""}
    for modell, anker in (
        (editor_model, redaktion),
        (mechanik_model, mechanik),
        (analyst_model, mechanik),
    ):
        if not modell or not anker:
            continue
        kette = llm._chain_from(modell)
        ende = kette[-1]
        if anker in kette or ende in gesetzt or ende in anker_namen:
            continue
        llm.set_fallback(ende, anker)
        gesetzt[ende] = anker
    return gesetzt


def promo_stats(promo_result: dict) -> dict:
    """Die Promo-Zahlen fürs Laufprotokoll; leer, wenn die Stufe nicht lief."""
    if not promo_result:
        return {}
    return {
        "promo_seiten_gelesen": promo_result["seiten_gelesen"],
        "promo_angebote_neu": promo_result["neu"],
        "promo_angebote_bestaetigt": promo_result["bestaetigt"],
        "promo_extraktion_fehler": promo_result["fehler"],
    }


ANTWORT_TOKENS, URTEIL_TOKENS, BERICHT_TOKENS = 16_000, 26_000, 32_000
"""Das Nachdenken der KI zählt mit; zu knapp bemessen kommt eine leere Antwort."""


@dataclass(frozen=True)
class Modelle:
    """Die für einen Lauf gewählten Modelle samt Ausweich- und Ankermodellen."""

    analyst: str
    editor: str
    mechanik: str
    anker: dict
    anker_mechanik: str


@dataclass(frozen=True)
class Sammlung:
    """Ergebnis der Phase Sammeln: Meldungen, Quellenstatus, Zusatzbilanzen."""

    items: list[Item]
    source_results: list[dict]
    register: meldungen.Quellenregister
    bilanzen: dict[str, dict]
    state_dir: Path

    def zaehle(self, status: str) -> int:
        """Wie viele Quellen dieses Laufs den Status ``status`` hatten."""
        return sum(1 for r in self.source_results if r["status"] == status)

    def kennzahlen(self, cfg: Config) -> dict:
        """Die Quellenzahlen am Anfang von ``stats`` im Berichts-JSON."""
        return {
            "sources_total": sum(len(op.crawled_sources) for op in cfg.operators)
            + len(cfg.news_sources)
            + sum(1 for s in cfg.tech_sources if s.crawlable),
            "sources_ok": self.zaehle("ok"),
            "sources_empty": self.zaehle("empty"),
            "sources_failed": self.zaehle("fail"),
            "collected": len(self.items),
        }

    def zusatz_kennzahlen(self) -> dict:
        """Die Zahlen der Zusatzsammler für ``stats`` im Berichts-JSON."""
        b = self.bilanzen
        return {
            "tarif_seiten": b["aenderung"].get("gelesen", 0),
            "tarif_aenderungen": b["aenderung"].get("geaendert", 0),
            "lieferzeit_gemessen": b["lieferzeit"].get("gemessen", 0),
            "tarif_dokumente": b["tarif"].get("gelesen", 0),
            "tarif_dokument_aenderungen": b["tarif"].get("geaendert", 0),
            "tarif_kleingedruckt": b["tarif"].get("kleingedruckt", 0),
            "ct_domains": b["ct"].get("gelesen", 0),
            "ct_funde": b["ct"].get("meldungen", 0),
            "ct_zeitueberschreitung": b["ct"].get("zeitueberschreitung", 0),
        }

    def zusammenfassung(self) -> dict:
        """Quellenzahlen je Status und je Art für ``run.source_summary``."""
        return {
            "total": len(self.source_results),
            **{k: self.zaehle(s) for k, s in _STATUS_SCHLUESSEL.items()},
            "by_kind": dict(Counter(r["kind"] for r in self.source_results)),
        }

    def sortiert(self) -> list[dict]:
        """Quellen für ``run.sources``: erst gescheiterte, dann nach Meldungszahl."""
        return sorted(
            self.source_results,
            key=lambda r: (_STATUS_RANG.get(r["status"], 3), -r.get("count", 0)),
        )


@dataclass(frozen=True)
class Neuheit:
    """Ergebnis der Phase Nur Neues: Seen-Store, neue Meldungen, Registerbilanz."""

    seen: meldungen.SeenStore
    first_run: bool
    new_items: list[Item]
    register_zusammenfassung: dict


@dataclass(frozen=True)
class Buendel:
    """Ergebnis der Phase Bündeln: neue Ereignisse und schon berichtete."""

    gedaechtnis: meldungen.Ereignisgedaechtnis
    ereignisse: list[meldungen.Ereignis]
    nachdrucke: list[meldungen.Ereignis]


def _phase_eintragen(liste: list[dict], name: str, sek: float, detail: str) -> None:
    liste.append({"name": name, "seconds": round(sek, 1), "detail": detail})


def _modelle_waehlen(settings: dict) -> Modelle:
    fallback_model = settings.get("model", "claude-sonnet-5")
    anbieter = _waehle_anbieter(settings)
    analyst_model, editor_model = _modelle_fuer_anbieter(
        settings, anbieter, fallback_model
    )
    mechanik_model = _mechanik_modell(settings, anbieter, analyst_model)
    ausweich_aktiv = _registriere_ausweichmodell(settings, analyst_model, editor_model)
    _, anker_mechanik = anker_modelle(settings)
    anker = _registriere_anker(settings, analyst_model, editor_model, mechanik_model)
    llm.kosten_reset()
    llm.budget_setzen(
        settings.get("llm_budget_usd", 1.5), settings.get("llm_preise") or {}
    )
    log.info(
        "LLM backend: %s | analyst=%s editor=%s mechanik=%s "
        "(Ausweichmodell: %s, Anker: %s, Analystenanker: %s, "
        "Warnschwelle: %s $)",
        active_backend(),
        analyst_model,
        editor_model,
        mechanik_model,
        analyst_model if ausweich_aktiv else "keins",
        ", ".join(sorted(set(anker.values()))) or "keiner",
        anker_mechanik or "keiner",
        settings.get("llm_budget_usd", 1.5) or "keine",
    )
    return Modelle(analyst_model, editor_model, mechanik_model, anker, anker_mechanik)


def _meldungen_ki(modelle: Modelle) -> meldungen.Ki:
    """Das billige Modell sortiert, das gute bewertet, mit eigenem Ersatzmodell."""
    return meldungen.Ki(
        billig=partial(llm.complete, model=modelle.mechanik, max_tokens=ANTWORT_TOKENS),
        gut=partial(
            llm.complete,
            model=modelle.analyst,
            max_tokens=URTEIL_TOKENS,
            ausweich=modelle.anker_mechanik,
        ),
        redaktion=partial(
            llm.complete, model=modelle.editor, max_tokens=BERICHT_TOKENS
        ),
        modell=modelle.analyst,
    )


def _hole(art: str, root: Path, http: dict, modell: str, jetzt: datetime) -> Gesammelt:
    if art == "lieferzeit":
        from . import lieferzeit
        from .collect.http import fetch

        return [], lieferzeit.messe(root, lambda url: fetch(url, http).text, jetzt)
    if art == "aenderung":
        from .collect import aenderungen

        return aenderungen.sammle(root, http, heute=jetzt)
    if art == "tarif":
        from .collect import tarif_crawler

        return tarif_crawler.sammle(root, http, jetzt=jetzt)
    from .collect import ct_log

    return ct_log.sammle(root, http, jetzt=jetzt, modell=modell, komplett=llm.complete)


_ZUSATZSAMMLER = {
    "lieferzeit": ("lieferzeit_radar_aktiv", "Lieferzeit-Radar"),
    "aenderung": ("aenderungsradar_aktiv", "Aenderungsradar"),
    "tarif": ("tarif_radar_aktiv", "Tarif-Sammler"),
    "ct": ("ct_radar_aktiv", "CT-Radar"),
}


def _zusatzsammler(
    root: Path, settings: dict, ct_modell: str, jetzt: datetime
) -> tuple[list[Item], dict[str, dict]]:
    http = settings.get("http", {})
    items: list[Item] = []
    bilanzen: dict[str, dict] = {}
    for schluessel, (schalter, name) in _ZUSATZSAMMLER.items():
        bilanzen[schluessel] = {}
        if not settings.get(schalter, True):
            continue
        try:
            neue, bilanzen[schluessel] = _hole(schluessel, root, http, ct_modell, jetzt)
            items.extend(neue)
        except Exception as exc:  # noqa: BLE001
            log.error("%s uebersprungen: %s", name, exc)
    return items, bilanzen


def _sammeln(
    root: Path,
    cfg: Config,
    modell: str,
    use_llm: bool | None,
    jetzt: datetime,
    stoppuhr: Callable[[], float],
    phase: Callable[[str, float, str], None],
) -> Sammlung:
    ct_modell = modell if (use_llm is not False and llm_available()) else ""
    tc = stoppuhr()
    state_dir = root / "data" / "state"
    register = meldungen.Quellenregister(state_dir / "quellen_register.json")
    items, source_results = meldungen.sammle(cfg, zugang(cfg.settings), register, jetzt)
    zusatz, bilanzen = _zusatzsammler(root, cfg.settings, ct_modell, jetzt)
    items.extend(zusatz)
    sammlung = Sammlung(items, source_results, register, bilanzen, state_dir)
    n_quarantaene = sammlung.zaehle(meldungen.STILLGELEGT)
    phase(
        "Sammeln",
        stoppuhr() - tc,
        f"{len(source_results) - n_quarantaene} Quellen abgefragt, "
        f"{len(items)} Meldungen gefunden"
        + (f", {n_quarantaene} stillgelegt" if n_quarantaene else ""),
    )
    log.info(
        "Collected %d items (%d ok / %d leer / %d fehlgeschlagen / %d stillgelegt)",
        len(items),
        sammlung.zaehle("ok"),
        sammlung.zaehle("empty"),
        sammlung.zaehle("fail"),
        n_quarantaene,
    )
    return sammlung


def _nur_neues(
    sammlung: Sammlung,
    cfg: Config,
    lookback_days: int | None,
    jetzt: datetime,
    stoppuhr: Callable[[], float],
    phase: Callable[[str, float, str], None],
) -> Neuheit:
    td = stoppuhr()
    seen = meldungen.SeenStore(sammlung.state_dir / "seen.jsonl")
    first_run = len(seen) == 0
    lookback = lookback_days or meldungen.rueckschau_tage(
        sammlung.state_dir.parent / "reports", jetzt.date(), cfg.lookback_days
    )
    new_items = meldungen.filter_fresh(seen.filter_new(sammlung.items), lookback, jetzt)
    neu_je_quelle: dict[str, int] = defaultdict(int)
    for i in new_items:
        neu_je_quelle[i.source_url] += 1
    for rec in sammlung.source_results:
        rec["new"] = neu_je_quelle.get(rec["url"], 0)
    register_zusammenfassung = sammlung.register.verbuche_lauf(
        sammlung.source_results, jetzt.date().isoformat(), cfg
    )
    phase(
        "Nur Neues",
        stoppuhr() - td,
        f"{len(new_items)} neue Meldungen (Gedaechtnis: {len(seen)} bekannt)",
    )
    log.info(
        "Novelty filter: %d new items (seen store: %d known ids)",
        len(new_items),
        len(seen),
    )
    return Neuheit(seen, first_run, new_items, register_zusammenfassung)


def _buendeln(
    neuheit: Neuheit,
    cfg: Config,
    state_dir: Path,
    ki: meldungen.Ki | None,
    uhr: Callable[[], datetime],
    stoppuhr: Callable[[], float],
    phase: Callable[[str, float, str], None],
) -> Buendel:
    beginn = stoppuhr()
    gedaechtnis = meldungen.Ereignisgedaechtnis(state_dir / "clusters.jsonl")
    fragen = ki and cfg.settings.get("cluster_llm_pruefung", True)
    alle = meldungen.buendle(
        neuheit.new_items,
        ki.billig if ki and fragen else None,
        cfg.settings.get("cluster_max_llm_pruefungen"),
    )
    nachdrucke = gedaechtnis.nachdrucke(alle, uhr())
    ereignisse = [e for e in alle if e not in nachdrucke]
    detail = f"{len(ereignisse)} Ereignisse aus {len(neuheit.new_items)} Meldungen" + (
        f", {len(nachdrucke)} Nachklapp" if nachdrucke else ""
    )
    phase("Ereignisse buendeln", stoppuhr() - beginn, detail)
    log.info("Ereignisse gebuendelt: %s", detail)
    return Buendel(gedaechtnis, ereignisse, nachdrucke)


def _abgesichert(aufgabe: Callable[[], T], bei_fehler: Callable[[Exception], T]) -> T:
    try:
        return aufgabe()
    except Exception as exc:  # noqa: BLE001
        return bei_fehler(exc)


def _themenseiten(
    highlights: list[dict],
    root: Path,
    heute: date,
    modelle: Modelle | None,
    takt: Takt,
) -> None:
    """Führt erkannte Themen und feste Anlässe nach; ohne Modelle ohne neue Themen."""
    stand, berichte = root / "data/state", root / "data/reports"
    frage = None
    if modelle:
        modell = modelle.editor or modelle.analyst
        frage = partial(llm.complete, model=modell, max_tokens=ANTWORT_TOKENS)
    takt.abgesichert(
        lambda: meldungen.pflege_themen(highlights, stand, berichte, heute, frage),
        protokoll("Themenseiten nicht gepflegt: %s", None),
    )
    takt.abgesichert(
        lambda: meldungen.pflege_anlaesse(
            highlights, stand, berichte, heute, root / "config/anlaesse.yaml"
        ),
        protokoll("Anlässe nicht gepflegt: %s", None),
    )


def _vorsortieren(
    bereiche: dict[str, list[Item]],
    cfg: Config,
    ki: meldungen.Ki,
    t0: float,
    stoppuhr: Callable[[], float],
    phase: Callable[[str, float, str], None],
) -> tuple[dict[str, list[Item]], dict]:
    beginn = stoppuhr()
    try:
        fokus = meldungen.lade_fokus(cfg.root)
    except Exception as exc:  # noqa: BLE001
        log.error("Nicht vorsortiert, config/ctm_fokus.yaml ist unlesbar: %s", exc)
        return bereiche, {}
    uebrig, bilanz = meldungen.sortiere_vor(
        bereiche,
        cfg.settings,
        ki.billig,
        fokus.betrifft_uns,
        lambda: stoppuhr() - t0,
    )
    if bilanz:
        detail = (
            f"{bilanz['verworfen']} von {bilanz['angeboten']} aussortiert, "
            f"{bilanz['durchlass']} direkt durchgelassen"
        )
        phase("Vorsortieren", stoppuhr() - beginn, detail)
        log.info("Vorsortiert: %s", bilanz)
    return uebrig, bilanz


def _bilder(
    regional: dict[str, dict],
    root: Path,
    stoppuhr: Callable[[], float],
    phase: Callable[[str, float, str], None],
) -> list[dict]:
    tbild = stoppuhr()
    alle_highlights = [h for r in regional.values() for h in r.get("highlights", [])]
    try:
        bild_bilanz = report_bilder.hole_bilder(alle_highlights, root)
    except Exception as exc:  # noqa: BLE001
        log.error("Bildbeschaffung fehlgeschlagen: %s", exc)
        bild_bilanz = {}
    phase(
        "Bilder",
        stoppuhr() - tbild,
        f"{bild_bilanz.get('geladen', 0)} von {len(alle_highlights)} "
        "Meldungen mit Bild",
    )
    return alle_highlights


@dataclass(frozen=True)
class Analyse:
    """Ergebnis von Vorsortieren bis Themen: bewertete Bereiche samt Bilanzen."""

    vorsortierung: dict
    urteil: meldungen.Urteil
    bericht: meldungen.Bericht
    einordnung: meldungen.Einordnung
    wettbewerber: list[dict]
    alle_highlights: list[dict]
    by_url: dict[str, Item]
    topics_store: meldungen.ReportedTopics


def _bewerten(
    bereiche: dict[str, list[Item]],
    neuheit: Neuheit,
    cfg: Config,
    ki: meldungen.Ki | None,
    berichtet: list[str],
    sprache: str,
    takt: Takt,
) -> tuple[meldungen.Urteil, meldungen.Bericht]:
    """Phase Bewerten & Schreiben; ohne KI oder Neues bleibt es bei der Quellenliste."""
    beginn = takt.stoppuhr()
    if ki and neuheit.new_items:
        urteil = meldungen.bewerte(bereiche, cfg, ki, sprache)
        bericht = meldungen.redigiere(urteil, bereiche, cfg, ki, berichtet, sprache)
    else:
        urteil = meldungen.ohne_urteil(bereiche, cfg)
        bericht = meldungen.ohne_redaktion(bereiche, cfg, neuheit.first_run)
    anzahl = meldungen.anzahl_bewertete(urteil.bereiche)
    takt.phase(
        "Bewerten & Schreiben",
        takt.stoppuhr() - beginn,
        f"{anzahl} bewertete Meldungen" if ki else "ohne KI (Roh-Digest)",
    )
    return urteil, bericht


def _einordnen(
    regional: dict[str, dict], cfg: Config, ki: meldungen.Ki | None, takt: Takt
) -> meldungen.Einordnung:
    """Phase Einordnen für uns; ohne KI oder Belegprüfung erscheint kein Satz."""
    beginn = takt.stoppuhr()
    pruefen = ki and cfg.settings.get("ctm_belegpruefung", True)
    ergebnis = meldungen.ordne_ein(regional, cfg.root, ki.billig if pruefen else None)
    takt.phase(
        "Einordnen für uns",
        takt.stoppuhr() - beginn,
        f"{ergebnis.direkt} direkt handlungsrelevant, "
        f"{ergebnis.belegt} belegte Folgerungssätze",
    )
    return ergebnis


def _wettbewerber(
    cfg: Config, items: list[Item], ki: meldungen.Ki, sprache: str, takt: Takt
) -> list[dict]:
    """Phase Wettbewerber-Analyse: ein Profil je Fokus-Wettbewerber."""
    beginn = takt.stoppuhr()
    profile: list[dict] = takt.abgesichert(
        lambda: meldungen.beschreibe_wettbewerber(cfg, items, ki.redaktion, sprache),
        protokoll("Keine Wettbewerber-Profile: %s", []),
    )
    schritte = sum(len(p["moves"]) for p in profile)
    takt.phase(
        "Wettbewerber-Analyse",
        takt.stoppuhr() - beginn,
        f"{len(profile)} Profile ({schritte} Moves)",
    )
    return profile


def _analysieren(
    cfg: Config,
    root: Path,
    stufen: tuple[Sammlung, Neuheit, Buendel],
    modelle: Modelle,
    ki: meldungen.Ki | None,
    schalter: tuple[bool, bool],
    zeit: tuple[str, str, float],
    takt: Takt,
) -> Analyse:
    sammlung, neuheit, buendel = stufen
    use_llm, mit_llm = schalter
    language, today_iso, t0 = zeit
    state_dir = root / "data" / "state"
    bereiche = meldungen.je_bereich(buendel.ereignisse)
    vorsortierung: dict = {}
    if ki and mit_llm:
        bereiche, vorsortierung = _vorsortieren(
            bereiche, cfg, ki, t0, takt.stoppuhr, takt.phase
        )
    topics_store = meldungen.ReportedTopics(
        state_dir / "reported_topics.jsonl",
        max_entries=int(cfg.settings.get("reported_topics_memory", 300)),
    )
    urteil, bericht = _bewerten(
        bereiche, neuheit, cfg, ki, topics_store.recent(), language, takt
    )
    regional = urteil.bereiche
    einordnung = _einordnen(regional, cfg, ki if mit_llm else None, takt)
    wettbewerber: list[dict] = []
    if ki and cfg.focus_competitors:
        wettbewerber = _wettbewerber(cfg, sammlung.items, ki, language, takt)
    by_url = {i.url: i for i in neuheit.new_items}
    meldungen.ergaenze_herkunft(urteil, neuheit.new_items, buendel.ereignisse)
    alle_highlights = _bilder(regional, root, takt.stoppuhr, takt.phase)
    _themenseiten(
        [h for r in regional.values() for h in r.get("highlights", [])],
        cfg.root,
        date.fromisoformat(today_iso),
        modelle if mit_llm else None,
        takt,
    )
    takt.abgesichert(
        lambda: diff_curator.kuratiere_lauf(
            regional, cfg, state_dir, today_iso, modelle.mechanik, mit_llm
        ),
        protokoll("Differenzierungs-Kurator uebersprungen: %s", None),
    )
    return Analyse(
        vorsortierung,
        urteil,
        bericht,
        einordnung,
        wettbewerber,
        alle_highlights,
        by_url,
        topics_store,
    )


def _kennzahlen(
    cfg: Config,
    stufen: tuple[Sammlung, Neuheit, Buendel],
    einordnung: meldungen.Einordnung,
    zusatz: zusatzstufen.Zusatz,
) -> dict:
    sammlung, neuheit, buendel = stufen
    stats = {
        **sammlung.kennzahlen(cfg),
        "new": len(neuheit.new_items),
        "events": len(buendel.ereignisse),
        "bundled": len(neuheit.new_items) - len(buendel.ereignisse),
        "followups": len(buendel.nachdrucke),
        "ctm_saetze": einordnung.belegt,
        "ctm_saetze_verworfen": einordnung.verworfen,
        **sammlung.zusatz_kennzahlen(),
        "operators": len(cfg.operators),
        "regions": len(cfg.region_names) - 1,
        "themes": len(cfg.theme_names),
    }
    return stats | promo_stats(zusatz.promo)


def _lauf_protokoll(
    zeiten: tuple[datetime, datetime, float],
    mit_llm: bool,
    modelle: Modelle,
    phases: list[dict],
    stufen: tuple[Sammlung, Neuheit, Analyse],
) -> dict:
    started_at, finished_at, duration = zeiten
    sammlung, neuheit, analyse = stufen
    editor_used = analyse.bericht.von_ki
    return {
        "started_at": started_at.isoformat(),
        "finished_at": finished_at.isoformat(),
        "duration_seconds": round(duration, 1),
        "used_llm": mit_llm,
        "editor_used": editor_used,
        "models": {
            "analyst": modelle.analyst if mit_llm else None,
            "editor": modelle.editor if editor_used else None,
            "mechanik": modelle.mechanik if mit_llm else None,
            "unavailable": sorted(llm.dead_models()) or None,
            "anker": modelle.anker or None,
        },
        "kosten": llm.kosten_stand(),
        "vorsortierung": analyse.vorsortierung or None,
        "phases": phases,
        "source_summary": sammlung.zusammenfassung(),
        "register": neuheit.register_zusammenfassung,
        "sources": sammlung.sortiert(),
        "analysts": analyse.urteil.protokoll,
    }


def run(
    root: Path,
    use_llm: bool | None = None,
    lookback_days: int | None = None,
    naehte: Naehte = PRODUKTION,
) -> tuple[Path, list[Ausfall]]:
    """Execute one full radar run; returns the report path and unbuilt site parts."""
    uhr = naehte.setzen() or partial(datetime.now, timezone.utc)
    stoppuhr = naehte.stoppuhr or time.monotonic
    t0 = stoppuhr()
    started_at = uhr()
    cfg = load_config(root)
    language = LANGUAGES.get(cfg.settings.get("report_language", "de"), "Deutsch")
    modelle = _modelle_waehlen(cfg.settings)
    today = started_at.date()
    state_dir = root / "data" / "state"
    (root / "data" / "reports").mkdir(parents=True, exist_ok=True)

    phases: list[dict] = []
    phase = partial(_phase_eintragen, phases)
    sammlung = _sammeln(
        root, cfg, modelle.mechanik, use_llm, started_at, stoppuhr, phase
    )
    neuheit = _nur_neues(sammlung, cfg, lookback_days, started_at, stoppuhr, phase)
    if use_llm is None:
        use_llm = llm_available()

    ki = _meldungen_ki(modelle) if use_llm else None
    buendel = _buendeln(neuheit, cfg, state_dir, ki, uhr, stoppuhr, phase)
    mit_llm = bool(use_llm and neuheit.new_items)
    takt = Takt(stoppuhr, phase, _abgesichert)
    stufen = (sammlung, neuheit, buendel)
    analyse = _analysieren(
        cfg,
        root,
        stufen,
        modelle,
        ki,
        (use_llm, mit_llm),
        (language, today.isoformat(), t0),
        takt,
    )
    zusatz = zusatzstufen.ausfuehren(
        cfg,
        root,
        today,
        (modelle.editor, modelle.mechanik, language),
        bool(use_llm),
        takt,
    )
    stats = _kennzahlen(cfg, stufen, analyse.einordnung, zusatz)
    duration = stoppuhr() - t0
    run_log = _lauf_protokoll(
        (started_at, uhr(), duration),
        mit_llm,
        modelle,
        phases,
        (sammlung, neuheit, analyse),
    )
    bericht = veroeffentlichen.bericht_schreiben(
        root,
        today,
        (analyse.urteil.bereiche, analyse.bericht.text, analyse.wettbewerber),
        stats,
        run_log,
        mit_llm,
        len(neuheit.new_items),
    )
    offen = meldungen.merke_gelesenes(
        buendel.ereignisse,
        buendel.nachdrucke,
        analyse.urteil,
        (neuheit.seen, buendel.gedaechtnis),
        uhr(),
    )
    if offen:
        log.warning("%d Meldungen ungelesen, der naechste Lauf holt sie erneut", offen)
    analyse.topics_store.add(analyse.bericht.themen, today.isoformat())
    ausfaelle = veroeffentlichen.nachlauf(
        bericht,
        (analyse.alle_highlights, analyse.by_url),
        cfg,
        root,
        (modelle.mechanik, started_at, t0),
        takt,
    )
    return bericht.report_path, ausfaelle


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run the Telco Radar pipeline")
    parser.add_argument(
        "--root",
        type=Path,
        default=Path("."),
        help="project root (contains config/, data/, site/)",
    )
    parser.add_argument(
        "--no-llm", action="store_true", help="skip LLM analysis, produce raw digest"
    )
    parser.add_argument("--lookback-days", type=int, default=None)
    parser.add_argument("-v", "--verbose", action="store_true")
    args = parser.parse_args(argv)

    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.INFO,
        format="%(asctime)s %(levelname)-7s %(name)s: %(message)s",
        stream=sys.stdout,
    )
    logging.getLogger("httpx").setLevel(logging.WARNING)

    try:
        _, ausfaelle = run(
            args.root.resolve(),
            use_llm=False if args.no_llm else None,
            lookback_days=args.lookback_days,
        )
    except Exception:  # noqa: BLE001
        log.exception("Pipeline failed")
        return 1
    for ausfall in ausfaelle:
        log.error(
            "Seite nicht vollständig neu gebaut: %s (%s)", ausfall.teil, ausfall.grund
        )
    return 3 if ausfaelle else 0


if __name__ == "__main__":
    raise SystemExit(main())
