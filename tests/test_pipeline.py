"""Was Analyst und Redaktion aus den neuen Meldungen zu lesen bekommen."""

from datetime import UTC, datetime


def test_interleave_gives_every_source_a_slot():
    """The analyst only reads the first `max_items_per_region` items, so one
    high-volume feed must not take the whole budget from the operator
    newsrooms."""

    from telco_radar.models import Item
    from telco_radar.pipeline import _interleave_by_source

    def mk(source, day, operator=None):
        return Item(
            title=f"{source} {day}",
            url=f"https://x.test/{source}/{day}",
            source_name=source,
            region="europa",
            operator=operator,
            published=datetime(2026, 7, day, tzinfo=UTC),
        )

    items = [mk("Light Reading", d) for d in (31, 30, 29, 28, 27)]
    items += [mk("Orange Newsroom", 26, "Orange"), mk("Telia Newsroom", 25, "Telia")]

    ordered = _interleave_by_source(items)
    top3 = {i.operator or i.source_name for i in ordered[:3]}
    assert "Orange" in top3 and "Telia" in top3
    assert len(ordered) == len(items)
    assert ordered[0].source_name == "Light Reading"


def test_interleave_keeps_dated_sources_ahead_of_undated():

    from telco_radar.models import Item
    from telco_radar.pipeline import _interleave_by_source

    dated = Item(
        title="dated",
        url="https://x.test/a",
        source_name="A",
        region="europa",
        operator="A",
        published=datetime(2026, 7, 30, tzinfo=UTC),
    )
    undated = Item(
        title="undated",
        url="https://x.test/b",
        source_name="B",
        region="europa",
        operator="B",
        published=None,
    )
    assert _interleave_by_source([undated, dated])[0].title == "dated"


def test_analyst_reads_every_item_when_uncapped():
    """The seen-store marks every new item as known regardless of whether an
    analyst read it, so a dropped item is dropped for good. max_items=None
    (config 0) therefore means: assess everything."""
    from unittest.mock import patch

    from telco_radar.analyze import agents

    anzahl = agents.BATCH_SIZE * 2 + 7
    items = [_mk_item(n) for n in range(anzahl)]
    seen_batches = []

    def fake_complete(system, user, model=None, max_tokens=None, **kw):
        seen_batches.append(user)
        return '{"region_summary": "s", "highlights": []}'

    with patch.object(agents, "complete", fake_complete):
        agents.analyze_region("Europa", items, model="m", max_items=None)
    assert len(seen_batches) == 3
    for n in range(anzahl):
        assert any(
            f"item-{n}\n" in b or f"item-{n} " in b or f"item-{n}" in b
            for b in seen_batches
        ), n

    seen_batches.clear()
    with patch.object(agents, "complete", fake_complete):
        agents.analyze_region("Europa", items, model="m", max_items=agents.BATCH_SIZE)
    assert len(seen_batches) == 1


def _mk_item(n):

    from telco_radar.models import Item

    return Item(
        title=f"item-{n}",
        url=f"https://x.test/{n}",
        source_name="S",
        region="europa",
        operator=f"Op{n}",
        published=datetime(2026, 7, 30, tzinfo=UTC),
    )


def test_editor_gets_everything_by_default():
    """Default is no limit: a weekly briefing that silently skips half the
    week is not a briefing, and the seen-store gives no second chance."""
    from telco_radar.analyze.editor import EDITOR_HIGHLIGHT_BUDGET, _select_for_editor

    assert EDITOR_HIGHLIGHT_BUDGET == 0
    clean = {"Global": {"highlights": [{"t": i, "relevance": 1} for i in range(500)]}}
    out, omitted = _select_for_editor(clean, EDITOR_HIGHLIGHT_BUDGET)
    assert out == clean and omitted == 0


def test_editor_budget_keeps_breadth_across_regions():
    """Fallback for providers that force a shorter prompt: one busy region
    must not crowd out the rest."""
    from telco_radar.analyze.editor import _select_for_editor

    clean = {
        "Global": {"highlights": [{"t": i, "relevance": 5} for i in range(120)]},
        "Ozeanien": {"highlights": [{"t": "o", "relevance": 3}]},
    }
    out, omitted = _select_for_editor(clean, 90)
    assert len(out["Ozeanien"]["highlights"]) == 1
    assert len(out["Global"]["highlights"]) == 89
    assert omitted == 31

    small = {"Europa": {"highlights": [{"t": 1, "relevance": 2}]}}
    out2, omitted2 = _select_for_editor(small, 90)
    assert out2 == small and omitted2 == 0
