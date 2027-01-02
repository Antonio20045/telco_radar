"""Was die Redaktion aus den bewerteten Meldungen zu lesen bekommt."""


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
