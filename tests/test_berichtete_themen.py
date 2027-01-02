"""Das Gedächtnis der Redaktion: worüber schon berichtet wurde."""

from telco_radar.meldungen import ReportedTopics


def test_reported_topics_memory(tmp_path):
    path = tmp_path / "topics.jsonl"
    topics = ReportedTopics(path, max_entries=2)
    topics.add(
        ["Vodafone: OneNumber Launch", "Jio: AI plan", "MTN: MoMo"], "2026-07-16"
    )

    reloaded = ReportedTopics(path, max_entries=2)
    assert reloaded.recent() == ["Jio: AI plan", "MTN: MoMo"]


def test_eine_unlesbare_zeile_stoert_die_uebrigen_themen_nicht(tmp_path):
    path = tmp_path / "topics.jsonl"
    path.write_text('5\n{kaputt\n{"topic": "Orange: Fusion"}\n', encoding="utf-8")
    assert ReportedTopics(path).recent() == ["Orange: Fusion"]
