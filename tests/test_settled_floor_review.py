"""HF-040: no verification calls once HF-035's floor and the spent budgets settle a review.

An extraction under its class's archive floor (HF-035) can archive only through a re-read that
earns its own confidence. Once the confidence retry and the arbiter retry are both spent, every
judge, arbiter and boss outcome ends in ``human_review``: those calls cannot change the route.
"""

from __future__ import annotations

import pytest
from _arbiter_harness import Script, activate_profile, run
from _arbiter_harness import arbiter_harness_state as arbiter_harness_state

from mailroom_sandbox import vendor_hotfixes as vh

pytestmark = pytest.mark.usefixtures("arbiter_harness_state")

FLOOR = {"archive_min_extraction_confidence": 0.96, "retry_max": 1, "arbiter_retry_max": 1,
         "judge_max_passes": 2}


@pytest.fixture
def openrouter(monkeypatch, tmp_path):
    return activate_profile(monkeypatch, tmp_path, "openrouter")


def _configure(monkeypatch, **overrides):
    from graph import routing

    original = routing._thresholds_for
    monkeypatch.setattr(routing, "_thresholds_for", lambda state: {**original(state), **overrides})


# Floor reread (0.95) -> judge partial -> arbiter repair -> re-read still 0.95, both budgets spent.
SPENT = dict(confs=[0.95, 0.95, 0.95], judge=[("partial", "accurate"), ("complete", "accurate")],
             arbiter=["retry_extraction", "accept_with_caveats"])


@pytest.mark.parametrize("second_judge", [("complete", "accurate"), ("partial", "accurate")])
def test_spent_budgets_under_the_floor_park_without_more_verification(openrouter, monkeypatch, second_judge):
    script = dict(SPENT, judge=[("partial", "accurate"), second_judge])
    _configure(monkeypatch, **FLOOR, skip_settled_verification=False)
    before = run(openrouter, monkeypatch, Script(**script))
    _configure(monkeypatch, **FLOOR, skip_settled_verification=True)
    after = run(openrouter, monkeypatch, Script(**script))

    assert before["stage"] == after["stage"] == "review"
    assert before["judge_passes"] == 2 and after["judge_passes"] == 1
    assert after["arbiter"] == before["arbiter"] == 1 and after["state"]["arbiter_retry_count"] == 1
    assert after["extract_calls"] == before["extract_calls"] == 3
    # The second judge pass is the saving: completeness, plus accuracy when completeness says complete.
    saved = (before["judge_c"] + before["judge_a"]) - (after["judge_c"] + after["judge_a"])
    assert saved == (2 if second_judge[0] == "complete" else 1)
    assert after["path"][-2:] == ["retry_extract", "human_review"]
    # Same park, same recorded reason: only the calls that could not change it are gone.
    assert after["state"].get("escalation_reason") == before["state"].get("escalation_reason")


def test_a_reread_that_clears_the_floor_is_still_judged_and_archives(openrouter, monkeypatch):
    _configure(monkeypatch, **FLOOR, skip_settled_verification=True)
    out = run(openrouter, monkeypatch, Script(confs=[0.95, 0.95, 0.97],
              judge=[("partial", "accurate"), ("complete", "accurate")], arbiter=["retry_extraction"]))
    assert out["stage"] == "archived" and out["judge_passes"] == 2


def test_an_unspent_arbiter_repair_keeps_its_judge(openrouter, monkeypatch):
    """Under the floor with the confidence retry spent, a partial verdict can still order a repair."""
    _configure(monkeypatch, **FLOOR, skip_settled_verification=True)
    out = run(openrouter, monkeypatch, Script(confs=[0.95, 0.95, 0.98],
              judge=[("partial", "accurate"), ("complete", "accurate")], arbiter=["retry_extraction"]))
    assert out["judge_passes"] == 2 and out["arbiter"] == 1 and out["stage"] == "archived"


def test_a_class_without_a_floor_is_unchanged(openrouter, monkeypatch):
    budgets = {k: v for k, v in FLOOR.items() if k != "archive_min_extraction_confidence"}
    _configure(monkeypatch, **budgets, skip_settled_verification=True)
    out = run(openrouter, monkeypatch, Script(**SPENT))
    assert out["judge_passes"] == 2


def test_decide_answers_only_settled_verification_proposals(monkeypatch, openrouter):
    from graph import routing

    _configure(monkeypatch, **FLOOR, skip_settled_verification=True)
    settled = {"doc_type": "corporate_record", "extraction_confidence": 0.95, "extraction_attempts": 3,
               "arbiter_retry_count": 1, "extracted_data": {"entity_name": "x"}}
    extract_rule = vh.settled_verification_rule(routing, "retry_extract")
    judge_rule = vh.settled_verification_rule(routing, "judge_verify")
    assert extract_rule(settled, "judge_verify") == "human_review"
    assert extract_rule(settled, "boss_escalation") == "human_review"
    assert judge_rule(settled, "arbiter") == "human_review"
    for proposed in ("retry_extract", "human_review", "compile_report"):
        assert extract_rule(settled, proposed) is None
    assert extract_rule({**settled, "transient_error": True}, "judge_verify") is None
    assert extract_rule({**settled, "arbiter_retry_count": 0}, "judge_verify") is None
    assert extract_rule({**settled, "extraction_attempts": 1}, "judge_verify") is None
    assert extract_rule({**settled, "extraction_confidence": 0.97}, "judge_verify") is None
    _configure(monkeypatch, **FLOOR, skip_settled_verification=False)
    assert extract_rule(settled, "judge_verify") is None


def test_the_rule_is_registered_once_on_each_node_and_refresh_is_stable(openrouter, monkeypatch):
    from graph import route_spec

    assert vh.apply_hotfixes()["HF-040"] == "applied"
    before = {node: route_spec.route_rules(node) for node in vh.SETTLED_VERIFICATION_NODES}
    for node, rules in before.items():
        names = [rule.name for rule in rules]
        assert names.count(vh.SETTLED_VERIFICATION_RULE) == 1
        anchor = next(i for i, name in enumerate(names) if name in vh._SETTLED_ANCHORS)
        assert names.index(vh.SETTLED_VERIFICATION_RULE) == anchor - 1
    monkeypatch.setattr(route_spec, "remove_route_rule",
                        lambda *a, **k: pytest.fail("a refresh removed a live route rule"))
    vh.apply_hotfixes()
    assert {node: route_spec.route_rules(node) for node in vh.SETTLED_VERIFICATION_NODES} == before
