"""Paired review-load figures: computed titles, lint-clean and deterministic SVG."""
from __future__ import annotations

from mailroom_sandbox import review_hours_figures as rf
from mailroom_sandbox.figure_style import lint_svg


def _arm(label, correct, wrong, fields, full, hours, flags=None):
    return {"label": label, "run": f"run-{label.lower()}", "documents": correct + wrong + fields + full,
            "archived_correct": correct, "misarchived": wrong, "field_checks": fields, "document_reviews": full,
            "hours_per_100": {"0.5": hours / 2, "1": hours, "2": hours * 2},
            "flags": flags or {"flagged": 0, "missed_requested": 0, "missed_unrequested": 0}}


ARMS = [_arm("Baseline", 37, 9, 0, 28, 20.0),
        _arm("Flags", 32, 13, 27, 2, 4.0, {"flagged": 8, "missed_requested": 41, "missed_unrequested": 4}),
        _arm("Floors", 40, 4, 23, 7, 7.3, {"flagged": 8, "missed_requested": 38, "missed_unrequested": 6})]


def test_titles_are_computed_from_the_data():
    assert rf.outcomes_title(ARMS) == "Floors cut misarchives from 9 to 4 of 74"
    assert rf.hours_title(ARMS) == "Flags needs an estimated 80% fewer review hours than Baseline"
    assert rf.flags_title(ARMS[1:]) == "The judge flagged 16 of 105 fields that scored below 0.9 in field checks"
    worse = [ARMS[0], _arm("Flags", 30, 15, 27, 2, 4.0)]
    assert rf.outcomes_title(worse).startswith("No arm misarchived fewer documents than Baseline")


def test_the_set_is_lint_clean_and_deterministic():
    first, second = rf.build(ARMS, source="Runs run-{a, b}"), rf.build(ARMS, source="Runs run-{a, b}")
    assert set(first) == {"outcomes.svg", "hours.svg", "flags.svg", "figure-data.csv"}
    assert first == second
    for name, content in first.items():
        if name.endswith(".svg"):
            assert lint_svg(content) == [], name
    rows = first["figure-data.csv"].splitlines()
    assert rows[0].startswith("label,run,documents,archived_correct") and len(rows) == 4


def test_no_flag_figure_without_field_checks():
    assert "flags.svg" not in rf.build(ARMS[:1], source="Runs run-a")
