"""Bleibt ein Lauf ohne Bewertung, zeigt die Website die letzte Ausgabe mit ihrem Stand.

Welche Ausgabe das ist, prüft ``test_meldungen_redaktion``; hier geht es um die Seiten
und einen ganzen Lauf ohne Quellen.
"""

from __future__ import annotations

import json
import shutil
import socket
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import pytest
from bestand_pfad import verlinke_neben_data

from telco_radar import pipeline
from telco_radar.analyze import redaktion_kontinuitaet as rk
from telco_radar.naehte import Naehte
from telco_radar.report.html import render_site

PROJECT_ROOT = Path(__file__).resolve().parents[1]
HEUTE = date(2026, 7, 20)


def _bericht(
    datum: str,
    *,
    editor_used: bool = True,
    highlights: list[dict] | None = None,
    redaktion_ausfall: dict | None = None,
) -> dict:
    d = {
        "date": datum,
        "generated_with_llm": True,
        "stats": {"new": 12, "collected": 12, "sources_ok": 1, "sources_failed": 0},
        "briefing_md": (
            "## Auf einen Blick\n"
            "- Der Testbetreiber senkt den Preis für Unlimited-Tarife.\n\n"
            "## Das Wichtigste\n\nDer Testbetreiber hat den Preis gesenkt.\n"
        ),
        "regions": {
            "Europa": {
                "region_summary": "",
                "highlights": highlights
                if highlights is not None
                else [
                    {
                        "title": "Testbetreiber senkt Preis für Unlimited-Tarife",
                        "headline": "Testbetreiber senkt Preis für Unlimited-Tarife",
                        "operator": "Testbetreiber",
                        "url": "https://example.de/a",
                        "source": "Testpresse",
                        "relevance": 4,
                        "ctm_bezug": 2,
                        "category": "Tarif/Pricing",
                        "date": datum,
                    },
                ],
            },
        },
        "competitors": [],
        "run": {
            "editor_used": editor_used,
            "duration_seconds": 1.0,
            "models": {
                "analyst": "m" if editor_used else None,
                "editor": "m" if editor_used else None,
            },
            "source_summary": {"total": 1, "ok": 1, "empty": 0, "failed": 0},
            "phases": [],
            "sources": [],
            "analysts": [],
        },
    }
    if redaktion_ausfall:
        d["redaktion_ausfall"] = redaktion_ausfall
    return d


def test_titelseite_zeigt_die_uebernommene_redaktion_mit_stand(tmp_path):
    reports = tmp_path / "data" / "reports"
    reports.mkdir(parents=True)
    (reports / "2026-08-01.json").write_text(
        json.dumps(_bericht("2026-08-01")), encoding="utf-8"
    )
    ausfall = {
        "stand": "2026-08-01",
        "grund": "es gab in dieser Runde keine neuen Meldungen zu bewerten",
    }
    leer = _bericht("2026-08-10", highlights=[], redaktion_ausfall=ausfall)
    leer["regions"] = json.loads((reports / "2026-08-01.json").read_text())["regions"]
    leer["run"]["editor_used"] = False
    (reports / "2026-08-10.json").write_text(json.dumps(leer), encoding="utf-8")

    site = tmp_path / "site"
    render_site(site, reports)
    html = (site / "index.html").read_text(encoding="utf-8")

    assert "Testbetreiber senkt Preis" in html
    assert "Der Testbetreiber hat den Preis gesenkt" in html
    assert html.count("Stand: 1. August 2026") == 2
    assert "es gab in dieser Runde keine neuen Meldungen" in html
    assert "Diese Woche keine priorisierte Meldung" not in html
    assert "Redaktions-Fallback" not in html
    assert "Roh-Digest" not in html


def test_transparenzseite_behauptet_keine_bewertung_die_nicht_stattfand(tmp_path):
    """E1: die eine Seite, die "kann ich dem Ding trauen" beantwortet, darf
    die uebernommenen Meldungen nicht als Ausbeute DIESER Runde zeigen."""
    reports = tmp_path / "data" / "reports"
    reports.mkdir(parents=True)
    (reports / "2026-08-01.json").write_text(
        json.dumps(_bericht("2026-08-01")), encoding="utf-8"
    )
    ausfall = {"stand": "2026-08-01", "grund": "keine neuen Meldungen"}
    leer = _bericht("2026-08-10", highlights=[], redaktion_ausfall=ausfall)
    leer["regions"] = json.loads((reports / "2026-08-01.json").read_text())["regions"]
    leer["run"]["editor_used"] = False
    leer["stats"]["bewertete"] = 0
    (reports / "2026-08-10.json").write_text(json.dumps(leer), encoding="utf-8")

    site = tmp_path / "site"
    render_site(site, reports)

    transparenz = (site / "transparenz.html").read_text(encoding="utf-8")
    assert "<b>0</b><span>davon relevant</span>" in transparenz
    assert "<b>1</b><span>davon relevant</span>" not in transparenz

    index = (site / "index.html").read_text(encoding="utf-8")
    assert "ausfall-hinweis" in index
    assert "aus 12 neuen" not in index


def test_normale_woche_zeigt_keinen_ausfall_hinweis(tmp_path):
    """Der Hinweis darf nur bei einer echten Uebernahme erscheinen."""
    reports = tmp_path / "data" / "reports"
    reports.mkdir(parents=True)
    verlinke_neben_data(tmp_path)
    (reports / "2026-08-10.json").write_text(
        json.dumps(_bericht("2026-08-10")), encoding="utf-8"
    )
    site = tmp_path / "site"
    render_site(site, reports)
    html = (site / "index.html").read_text(encoding="utf-8")
    assert "ausfall-hinweis" not in html


def test_meldungenseite_normale_woche_ohne_hinweis(tmp_path):
    """E3B-R3: dieselbe Pruefung wie oben, aber fuer meldungen.html - als
    eigene Testfunktion statt als angehaengte Zeilen an den Aufmacher-Test,
    damit beide Seiten unabhaengig fassbar sind (R2-Befund des Evaluators)."""
    reports = tmp_path / "data" / "reports"
    reports.mkdir(parents=True)
    verlinke_neben_data(tmp_path)
    (reports / "2026-08-10.json").write_text(
        json.dumps(_bericht("2026-08-10")), encoding="utf-8"
    )
    site = tmp_path / "site"
    render_site(site, reports)
    meldungen = (site / "meldungen.html").read_text(encoding="utf-8")
    assert "ausfall-hinweis" not in meldungen


def test_meldungenseite_zeigt_die_uebernommene_redaktion_mit_stand(tmp_path):
    """E3B-R2: meldungen.html zeigte dieselbe uebernommene Redaktion wie die
    Titelseite unter der Ueberschrift der HEUTIGEN Ausgabe - ohne jeden
    Alters- oder Ausfallhinweis (die Luecke aus Runde 1). Die Korrektur aus
    Runde 1 war nur auf woche.html.j2 angewendet."""
    reports = tmp_path / "data" / "reports"
    reports.mkdir(parents=True)
    (reports / "2026-08-01.json").write_text(
        json.dumps(_bericht("2026-08-01")), encoding="utf-8"
    )
    ausfall = {
        "stand": "2026-08-01",
        "grund": "es gab in dieser Runde keine neuen Meldungen zu bewerten",
    }
    leer = _bericht("2026-08-10", highlights=[], redaktion_ausfall=ausfall)
    leer["regions"] = json.loads((reports / "2026-08-01.json").read_text())["regions"]
    leer["run"]["editor_used"] = False
    (reports / "2026-08-10.json").write_text(json.dumps(leer), encoding="utf-8")

    site = tmp_path / "site"
    render_site(site, reports)
    meldungen = (site / "meldungen.html").read_text(encoding="utf-8")

    assert "Ausgabe vom 10. August 2026" in meldungen
    assert "Stand: 1. August 2026" in meldungen
    assert "es gab in dieser Runde keine neuen Meldungen" in meldungen
    assert "Testbetreiber senkt Preis" in meldungen


@pytest.fixture()
def leeres_projekt(tmp_path, monkeypatch):
    """Eine Projektwurzel ganz ohne Quellen - "quellen=[]"."""
    shutil.copytree(PROJECT_ROOT / "config", tmp_path / "config")
    settings = (tmp_path / "config" / "settings.yaml").read_text(encoding="utf-8")
    settings += (
        "\nfocus_competitors: []\npromo_enabled: false\n"
        "crawl_newsrooms: false\n"
        "lieferzeit_radar_aktiv: false\naenderungsradar_aktiv: false\n"
        "tarif_radar_aktiv: false\nct_radar_aktiv: false\n"
        "ki_ranglisten_aktiv: false\nki_videos_aktiv: false\n"
    )
    (tmp_path / "config" / "settings.yaml").write_text(settings, encoding="utf-8")
    (tmp_path / "config" / "watchlist.yaml").write_text(
        "regions: {}\n", encoding="utf-8"
    )
    (tmp_path / "config" / "news_sources.yaml").write_text(
        "news_sources: []\n", encoding="utf-8"
    )
    (tmp_path / "config" / "tech_sources.yaml").write_text(
        "themen: {}\n", encoding="utf-8"
    )
    for var in (
        "ANTHROPIC_API_KEY",
        "OPENAI_API_KEY",
        "OPENAI_BASE_URL",
        "AWS_BEDROCK_REGION",
    ):
        monkeypatch.delenv(var, raising=False)
    monkeypatch.setattr(socket.socket, "connect", _kein_netz)
    return tmp_path


def _kein_netz(*_args, **_kwargs):
    raise OSError("Test ohne Netz: Verbindungsaufbau verboten")


def test_pipeline_behaelt_redaktion_bei_leerer_quellenliste(
    leeres_projekt, monkeypatch
):
    stand = (HEUTE - timedelta(days=5)).isoformat()
    reports_dir = leeres_projekt / "data" / "reports"
    reports_dir.mkdir(parents=True)
    (reports_dir / f"{stand}.json").write_text(
        json.dumps(_bericht(stand)), encoding="utf-8"
    )

    mittag = datetime.combine(HEUTE, datetime.min.time(), UTC) + timedelta(hours=12)
    naehte = Naehte(uhr=lambda: mittag)
    report_path, _ = pipeline.run(
        leeres_projekt, use_llm=True, lookback_days=8, naehte=naehte
    )
    assert report_path.stem == HEUTE.isoformat()

    daten = json.loads(report_path.with_suffix(".json").read_text(encoding="utf-8"))
    alte = json.loads((reports_dir / f"{stand}.json").read_text())
    assert rk.bewertete_meldungen(alte) == 1

    assert daten["stats"]["new"] == 0
    assert daten["run"]["editor_used"] is False
    assert daten["redaktion_ausfall"]["stand"] == stand
    assert rk.bewertete_meldungen(daten) == 1

    render_site(leeres_projekt / "site", reports_dir)
    html = (leeres_projekt / "site" / "index.html").read_text(encoding="utf-8")
    assert "Testbetreiber senkt Preis" in html
    assert "Diese Woche keine priorisierte Meldung" not in html
    assert "Roh-Digest" not in html
