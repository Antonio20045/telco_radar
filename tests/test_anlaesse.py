"""Feste Themenseiten fuer bekannte grosse Ereignisse."""

import json
from pathlib import Path

from telco_radar.analyze import anlaesse
from telco_radar.analyze.themen_store import lade_themen

ROOT = Path(__file__).resolve().parents[1]


def _h(i: int, titel: str, datum: str) -> dict:
    return {
        "url": f"https://x.example/{i}",
        "title": titel,
        "headline": titel,
        "summary": "",
        "date": datum,
        "relevance": 3,
    }


def _bericht(reports: Path, tag: str, highlights: list[dict]) -> None:
    reports.mkdir(parents=True, exist_ok=True)
    (reports / f"{tag}.json").write_text(
        json.dumps({"regions": {"germany": {"highlights": highlights}}}),
        encoding="utf-8",
    )


def test_konfiguration_ist_lesbar():
    alle = anlaesse.lade(ROOT)
    slugs = {a["slug"] for a in alle}
    assert {"black-week", "neue-apple-produkte"} <= slugs


def test_bindestrich_und_leerzeichen_treffen_gleich():
    m = anlaesse.muster(["black friday"])
    assert anlaesse.trifft({"title": "Black-Friday-Aktion bei O2"}, m)
    assert not anlaesse.trifft({"title": "Blackberry kehrt zurueck"}, m)


def test_black_week_wird_seite_ab_vier_meldungen(tmp_path):
    reports = tmp_path / "reports"
    state = tmp_path / "state"
    _bericht(
        reports,
        "2026-11-27",
        [_h(i, f"Black Friday Deal {i}", "2026-11-27") for i in range(3)],
    )
    bilanz = anlaesse.pflege(state, reports, ROOT, "2026-11-27")
    assert bilanz["black-week-2026"] == 0
    assert lade_themen(state) == []

    _bericht(
        reports,
        "2026-11-28",
        [_h(9, "Cyber Monday: Telekom senkt Preise", "2026-11-28")],
    )
    bilanz = anlaesse.pflege(state, reports, ROOT, "2026-11-28")
    assert bilanz["black-week-2026"] == 4
    themen = lade_themen(state)
    assert [t["slug"] for t in themen] == ["black-week-2026"]
    assert themen[0]["art"] == "anlass"


def test_black_week_endet_nach_dem_nachlauf(tmp_path):
    reports = tmp_path / "reports"
    state = tmp_path / "state"
    _bericht(
        reports,
        "2026-11-28",
        [_h(i, f"Black Week Angebot {i}", "2026-11-28") for i in range(5)],
    )
    anlaesse.pflege(state, reports, ROOT, "2026-11-28")
    assert lade_themen(state)
    anlaesse.pflege(state, reports, ROOT, "2027-01-10")
    assert lade_themen(state) == []


def test_nach_einer_pause_schaut_der_lauf_weiter_zurueck(tmp_path):
    from datetime import UTC, datetime
    from types import SimpleNamespace

    from telco_radar.dedupe import rueckschau_tage

    sammlung = SimpleNamespace(state_dir=tmp_path / "state")
    jetzt = datetime(2026, 12, 4, 11, tzinfo=UTC)
    assert rueckschau_tage(sammlung, jetzt, 8) == 8
    _bericht(tmp_path / "reports", "2026-11-23", [])
    assert rueckschau_tage(sammlung, jetzt, 8) == 12
    _bericht(tmp_path / "reports", "2026-12-03", [])
    assert rueckschau_tage(sammlung, jetzt, 8) == 8
