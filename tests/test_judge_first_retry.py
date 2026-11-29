"""HF-038: default judge-first routing saves a blind read without weakening guards."""

from __future__ import annotations

import pytest
from _arbiter_harness import Script, activate_profile, run
from _arbiter_harness import arbiter_harness_state as arbiter_harness_state

from mailroom_sandbox import vendor_hotfixes as vh

pytestmark = pytest.mark.usefixtures("arbiter_harness_state")


@pytest.fixture
def openrouter(monkeypatch, tmp_path):
    return activate_profile(monkeypatch, tmp_path, "openrouter")


def _configure(monkeypatch, **overrides):
    from graph import routing

    original = routing._thresholds_for
    monkeypatch.setattr(routing, "_thresholds_for", lambda state: {**original(state), **overrides})


def _state(**overrides):
    return {
        "doc_type": "corporate_record",
        "doc_subclass": "minutes",
        "doc_text": "Cedar Sample Ltd board minutes.",
        "extracted_data": {"entity_name": "Cedar Sample Ltd", "record_type": "minutes"},
        "extraction_confidence": 0.5,
        "extraction_attempts": 1,
        **overrides,
    }


def test_judge_first_saves_a_blind_read_and_preserves_the_arbiter_repair(openrouter, monkeypatch):
    script = Script(confs=[0.5, 0.95], judge=[("partial", "accurate"), ("complete", "accurate")],
                    arbiter=["retry_extraction"])
    _configure(monkeypatch, judge_before_confidence_retry=False)
    before = run(openrouter, monkeypatch, script)
    assert before["extract_calls"] == 3
    _configure(monkeypatch, judge_before_confidence_retry=True)
    after = run(openrouter, monkeypatch, script)
    assert after["extract_calls"] == 2
    assert after["path"][after["path"].index("extract") + 1] == "judge_verify"
    assert after["arbiter"] == 1 and after["judge_passes"] == 2
    assert after["state"]["arbiter_retry_count"] == 1
    assert after["stage"] == "archived"


def test_judge_first_never_clears_the_insurance_style_archive_floor(openrouter, monkeypatch):
    _configure(monkeypatch, judge_before_confidence_retry=True, archive_min_extraction_confidence=0.96)
    out = run(openrouter, monkeypatch, Script(confs=[0.95]))
    assert out["extract_calls"] == 2 and out["judge_passes"] == 1
    assert out["stage"] == "review" and "compile_report" not in out["path"]


def test_a_full_source_complete_judge_can_save_the_confidence_retry(openrouter, monkeypatch):
    out = run(openrouter, monkeypatch, Script(confs=[0.5]))
    assert out["extract_calls"] == 1 and out["judge_passes"] == 1
    assert out["stage"] == "archived" and out["state"]["judge_source_verified"] is True


def test_judge_first_preserves_a_floor_retry_that_can_recover(openrouter, monkeypatch):
    _configure(monkeypatch, judge_before_confidence_retry=True, archive_min_extraction_confidence=0.96)
    out = run(openrouter, monkeypatch, Script(confs=[0.88, 0.97]))
    assert out["extract_calls"] == 2 and out["stage"] == "archived"
    assert out["path"][out["path"].index("extract") + 1] == "retry_extract"
    assert out["state"]["extraction_confidence"] >= 0.96


def test_even_a_low_band_floor_retry_is_not_discarded(openrouter, monkeypatch):
    _configure(monkeypatch, judge_before_confidence_retry=True, archive_min_extraction_confidence=0.96)
    out = run(openrouter, monkeypatch, Script(confs=[0.5, 0.97]))
    assert out["extract_calls"] == 2 and out["stage"] == "archived"
    assert out["path"][out["path"].index("extract") + 1] == "retry_extract"


@pytest.mark.parametrize("overrides", [
    {"transient_error": True},
    {"extraction_guardrail": True},
    {"extracted_data": {}},
    {"extracted_data": {"_parse_error": True}},
    {"extracted_data": {"entity_name": ["wrong type"], "record_type": "minutes"}},
    {"conflict_detected": True},
    {"extraction_attempts": 2},
    {"judge_pass_count": 1},
    {"arbiter_retry_count": 1},
])
def test_failed_reads_and_later_attempts_keep_the_existing_route(openrouter, monkeypatch, overrides):
    from graph import routing

    _configure(monkeypatch, judge_before_confidence_retry=True)
    assert vh.judge_first_retry_rule(routing)(_state(**overrides), "retry_extract") is None


@pytest.mark.parametrize("setting", [False, None, "true", 1])
def test_only_an_explicit_true_enables_judge_first(openrouter, monkeypatch, setting):
    from graph import routing

    _configure(monkeypatch, judge_before_confidence_retry=setting)
    assert vh.judge_first_retry_rule(routing)(_state(), "retry_extract") is None


def test_judge_kill_switch_and_pass_budget_keep_the_existing_route(openrouter, monkeypatch):
    from graph import routing

    _configure(monkeypatch, judge_before_confidence_retry=True)
    monkeypatch.setenv("MAILROOM_JUDGE_VERIFY", "off")
    assert vh.judge_first_retry_rule(routing)(_state(), "retry_extract") is None
    monkeypatch.delenv("MAILROOM_JUDGE_VERIFY")
    _configure(monkeypatch, judge_max_passes=0)
    assert vh.judge_first_retry_rule(routing)(_state(), "retry_extract") is None


def test_lost_windows_and_low_coverage_keep_the_existing_route(openrouter, monkeypatch):
    from graph import routing
    from pipeline import reconsideration

    _configure(monkeypatch, judge_before_confidence_retry=True)
    with monkeypatch.context() as patch:
        patch.setattr(routing, "_chunks_lost", lambda state: True)
        assert vh.judge_first_retry_rule(routing)(_state(), "retry_extract") is None
    monkeypatch.setattr(reconsideration, "coverage_below_floor", lambda *args, **kwargs: True)
    assert vh.judge_first_retry_rule(routing)(_state(), "retry_extract") is None


def test_a_disabled_high_band_never_creates_a_skipped_judge_archive(openrouter, monkeypatch):
    from graph import routing

    _configure(monkeypatch, judge_before_confidence_retry=True, archive_min_extraction_confidence=0.99)
    monkeypatch.setenv("MAILROOM_JUDGE_HIGH_BAND", "off")
    assert vh.judge_first_retry_rule(routing)(_state(extraction_confidence=0.98), "compile_report") is None


def test_extraction_specific_low_band_is_respected(openrouter, monkeypatch):
    from graph import routing

    _configure(monkeypatch, judge_before_confidence_retry=True, low=0.5, extraction_low=0.9)
    assert vh.judge_first_retry_rule(routing)(_state(extraction_confidence=0.85), "retry_extract") == "judge_verify"
    assert vh.judge_first_retry_rule(routing)(_state(extraction_confidence=0.95), "retry_extract") is None


def test_reinstallation_keeps_one_rule_ahead_of_the_archive_floor(openrouter):
    from graph import route_spec

    for _attempt in range(2):
        assert vh.apply_hotfixes()["HF-038"] == "applied"
        names = [rule.name for rule in route_spec.route_rules("extract")]
        assert names.count(vh.JUDGE_FIRST_RETRY_RULE) == 1
        assert names.index(vh.JUDGE_FIRST_RETRY_RULE) < names.index(vh.ARCHIVE_FLOOR_RULE)
