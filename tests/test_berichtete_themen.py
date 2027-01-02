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
