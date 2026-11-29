"""HF-035: with ``confidence.archive_min_extraction_confidence`` on a class, an extraction under it never archives.

Network-free: the real compiled graph with the judge and arbiter nodes real and their model calls
scripted (``_arbiter_harness``), on the OpenRouter route the live smokes ran.
"""
from __future__ import annotations

import pytest
from _arbiter_harness import Script, activate_profile, run, arbiter_harness_state  # noqa: F401 (fixture)

from mailroom_sandbox import source_windows
from mailroom_sandbox import vendor_hotfixes as vh

pytestmark = pytest.mark.usefixtures("arbiter_harness_state")

CLEAN = 0.99  # above corporate_record ``judge_band_high`` (0.94): the vendored route archives unjudged
IN_BAND = 0.88  # in corporate_record's judge band [0.86, 0.94)


@pytest.fixture
def openrouter(monkeypatch, tmp_path):
    yield activate_profile(monkeypatch, tmp_path, "openrouter")
    source_windows.apply_source_windows({})


def _with(monkeypatch, **keys):
    import graph.routing as routing

    original = routing._thresholds_for  # the keys a run's ``confidence`` block would carry
    monkeypatch.setattr(routing, "_thresholds_for", lambda state: {**original(state), **keys})


def _floor(monkeypatch, value, **keys):
    _with(monkeypatch, **{vh.ARCHIVE_FLOOR_KEY: value}, **keys)


def test_the_hotfix_registers_a_rule_on_every_archiving_node():
    assert vh.apply_hotfixes()["HF-035"] == "applied"
    from graph import route_spec

    for node in vh.ARCHIVE_FLOOR_NODES:
        names = [rule.name for rule in route_spec.route_rules(node)]
        assert vh.ARCHIVE_FLOOR_RULE in names, node
        slots = [i for i, name in enumerate(names) if name.startswith("decision_point:")]
        assert all(names.index(vh.ARCHIVE_FLOOR_RULE) < i for i in slots), names
    vh.apply_hotfixes()  # idempotent: one rule per node after a second activation
    assert all([r.name for r in route_spec.route_rules(n)].count(vh.ARCHIVE_FLOOR_RULE) == 1
               for n in vh.ARCHIVE_FLOOR_NODES)


def test_without_the_key_a_clean_extraction_archives(openrouter, monkeypatch):
    out = run(openrouter, monkeypatch, Script(confs=[CLEAN]))
    assert out["stage"] == "archived" and out["extract_calls"] == 1, out["path"]


def test_under_the_floor_it_retries_then_goes_to_a_person(openrouter, monkeypatch):
    """With the judge lane off, the extraction router proposes the report itself: retry first."""
    monkeypatch.setenv("MAILROOM_JUDGE_VERIFY", "off")
    _floor(monkeypatch, 0.995)
    out = run(openrouter, monkeypatch, Script(confs=[CLEAN] * 6))
    assert out["stage"] == "review", out["path"]
    assert out["path"][-1] == "human_review" and out["extract_calls"] >= 2
    assert "compile_report" not in out["path"]


def test_a_retry_that_reaches_the_floor_archives(openrouter, monkeypatch):
    monkeypatch.setenv("MAILROOM_JUDGE_VERIFY", "off")
    _floor(monkeypatch, 0.995)
    out = run(openrouter, monkeypatch, Script(confs=[CLEAN, 1.0]))
    assert out["stage"] == "archived" and out["extract_calls"] == 2, out["path"]


def test_the_floor_itself_archives(openrouter, monkeypatch):
    _floor(monkeypatch, CLEAN)
    assert run(openrouter, monkeypatch, Script(confs=[CLEAN]))["stage"] == "archived"


def test_a_complete_judge_verdict_does_not_clear_the_floor(openrouter, monkeypatch):
    """The judge passed most of the insurance archives under the floor, so its verdict does not clear it."""
    script = Script(confs=[IN_BAND] * 6, judge=[("complete", "accurate")] * 3)
    assert run(openrouter, monkeypatch, script)["stage"] == "archived"
    _floor(monkeypatch, 0.9)
    out = run(openrouter, monkeypatch, script)
    assert out["stage"] == "review" and "compile_report" not in out["path"], out["path"]


def test_a_lowered_hf014_floor_does_not_archive_under_it(openrouter, monkeypatch):
    unsure = Script(confs=[0.5] * 6, judge=[("complete", "partial")] * 3, arbiter=["accept_with_caveats"] * 3)
    _with(monkeypatch, **{vh.FULL_SOURCE_FLOOR_KEY: 0.4})
    assert run(openrouter, monkeypatch, unsure)["stage"] == "archived"
    _floor(monkeypatch, 0.6, **{vh.FULL_SOURCE_FLOOR_KEY: 0.4})
    out = run(openrouter, monkeypatch, unsure)
    assert out["stage"] == "review" and "compile_report" not in out["path"], out["path"]


def test_hf011_does_not_ask_the_arbiter_for_an_acceptance_that_would_park(openrouter, monkeypatch):
    script = Script(confs=[IN_BAND] * 6, judge=[("partial", "accurate")] * 3,
                    arbiter=["retry_extraction", "accept_with_caveats"])
    before = run(openrouter, monkeypatch, script)
    assert before["stage"] == "archived" and before["arbiter"] == 2, before["path"]
    _floor(monkeypatch, 0.9)
    after = run(openrouter, monkeypatch, script)
    assert after["stage"] == "review" and after["arbiter"] <= 1, after["path"]


def test_a_class_without_the_key_keeps_its_route(openrouter, monkeypatch):
    import graph.routing as routing

    original = routing._thresholds_for
    monkeypatch.setattr(routing, "_thresholds_for", lambda state: {
        **original(state), **({vh.ARCHIVE_FLOOR_KEY: 0.995} if state.get("doc_type") == "insurance_claim" else {})})
    assert run(openrouter, monkeypatch, Script(confs=[CLEAN]))["stage"] == "archived"  # a corporate record


@pytest.mark.parametrize(("value", "ok"), [(0.96, True), (1, True), (0, True), ("0.96", False), (True, False),
                                           (1.2, False), (float("nan"), False)])
def test_the_key_is_a_unit_threshold_in_a_run_spec(value, ok):
    from mailroom_sandbox.job import spec

    block = {vh.ARCHIVE_FLOOR_KEY: value}
    if ok:
        spec._check_thresholds("confidence.by_class.insurance_claim", block)
    else:
        with pytest.raises(ValueError, match=vh.ARCHIVE_FLOOR_KEY):
            spec._check_thresholds("confidence.by_class.insurance_claim", block)
