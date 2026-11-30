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


def test_in_the_judge_band_it_retries_before_asking_the_judge(openrouter, monkeypatch):
    """A complete verdict could not archive it, so the budget is spent on a re-read first."""
    _floor(monkeypatch, 0.9)
    out = run(openrouter, monkeypatch, Script(confs=[IN_BAND, 1.0], judge=[("complete", "accurate")] * 3))
    assert out["stage"] == "archived" and out["extract_calls"] == 2, out["path"]
    path = out["path"]
    assert path[path.index("extract") + 1] == "retry_extract", path


def test_with_the_budget_spent_a_complete_verdict_parks_with_its_cause(openrouter, monkeypatch):
    _floor(monkeypatch, 0.9)
    out = run(openrouter, monkeypatch, Script(confs=[IN_BAND] * 6, judge=[("complete", "accurate")] * 3))
    assert out["stage"] == "review" and "compile_report" not in out["path"], out["path"]
    path = out["path"]
    assert path.index("retry_extract") < path.index("judge_verify"), path
    causes, cause = _causes(openrouter, monkeypatch, out)
    assert vh.ARCHIVE_FLOOR_CAUSE in causes and cause.startswith("extraction:"), (causes, cause)


def test_a_document_over_the_floor_gets_no_floor_cause(openrouter, monkeypatch):
    _floor(monkeypatch, 0.5)
    out = run(openrouter, monkeypatch, Script(confs=[IN_BAND] * 6, judge=[("partial", "accurate")] * 3))
    assert out["stage"] == "review", out["path"]
    assert vh.ARCHIVE_FLOOR_CAUSE not in _causes(openrouter, monkeypatch, out)[0]


def test_a_document_that_never_extracted_gets_no_floor_cause(openrouter, monkeypatch):
    """A park at the classification arbiter has no extraction, so the floor is not its reason.

    Recorded on DOC-72ef2b99af10225c in judge-vs-gate-shadow-0050 and production-slice-0100-r3.
    """
    _floor(monkeypatch, 0.9)
    from pipeline import reconsideration

    state = {"doc_type": "corporate_record", "classification_arbiter_decision": "human_review",
             "extracted_data": None, "extraction_confidence": None}
    assert vh.ARCHIVE_FLOOR_CAUSE not in reconsideration.collect_review_causes(state)
    extracted = {**state, "extraction_attempt_history": [{"attempt_no": 1, "kind": "extract"}]}
    assert vh.ARCHIVE_FLOOR_CAUSE in reconsideration.collect_review_causes(extracted)


def _causes(bg, monkeypatch, out: dict) -> tuple[list[str], str]:
    """The review causes the sandbox runner records for ``out``'s document, and the gate's primary cause."""
    from mailroom_sandbox.eval import runners
    from mailroom_sandbox.job import gate_causes

    monkeypatch.setattr(bg, "run_pipeline", lambda *a, **k: out["state"])
    item = runners._run_pipeline_doc_once({"id": "d0", "filename": "d0.txt", "doc_text": "x",
                                           "expected_doc_class": "corporate_record"}, mock=False)
    cause = gate_causes.primary_cause({"row": {"expected_doc_class": "corporate_record", "id": "d0"},
                                       "item": {"pred": item}}, {"outcome": "review", "class": "corporate_record"})
    return list(item.get("review_causes") or []), cause


def test_a_judge_ordered_reread_keeps_its_owed_ruling(monkeypatch):
    """HF-027 sends it to the judge's second ruling; the floor then gates that ruling's archive."""
    import graph.routing as routing

    _floor(monkeypatch, 0.9)
    decide = vh.archive_floor_rule(routing, "retry_extract")
    state = {"doc_type": "insurance_claim", "extraction_confidence": 0.5, "extraction_attempts": 1}
    assert vh.apply_hotfixes()["HF-035"] == "applied"
    assert decide(state, "judge_verify") == "retry_extract"
    monkeypatch.setattr(vh, "_judge_ruling_owed", lambda state: True)
    assert decide(state, "judge_verify") is None and decide(state, "compile_report") is None


def test_the_review_cause_hotfix_is_registered():
    from pipeline import reconsideration

    assert vh.apply_hotfixes()["HF-036"] == "applied"
    assert getattr(reconsideration.collect_review_causes, "__wrapped__", None) is not None


@pytest.mark.parametrize(("below", "archives"), [(False, True), (True, False)])
def test_a_governor_stop_does_not_archive_under_the_floor(monkeypatch, below, archives):
    import graph.routing as routing

    from mailroom_sandbox import governor

    monkeypatch.setattr(routing, "_extraction_still_unsure", lambda state: False)
    monkeypatch.setattr(routing, "_unadjudicated_conflict", lambda state: False)
    monkeypatch.setattr(vh, "below_archive_floor", lambda routing, state: below)
    assert governor._archive_guards_hold({"doc_type": "insurance_claim"}) is archives


def _slice(**confidence_class):
    import yaml

    from mailroom_sandbox.job.spec import RunSpec

    raw = yaml.safe_load(open("config/runs/production/slice-0100.yaml"))
    raw["confidence"]["by_class"]["insurance_claim"] = {"caveat_acceptance_parks": True, **confidence_class}
    return raw, RunSpec


def test_the_floor_applies_to_one_class_only():
    raw, RunSpec = _slice()
    raw["confidence"][vh.ARCHIVE_FLOOR_KEY] = 0.96
    raw["confidence"]["archive_floor_model"] = "qwen/qwen3.7-flash"
    with pytest.raises(ValueError, match="confidence.by_class.<class>"):
        RunSpec.model_validate(raw)


def test_the_floor_names_its_calibration_model():
    raw, RunSpec = _slice(**{vh.ARCHIVE_FLOOR_KEY: 0.96})
    with pytest.raises(ValueError, match="go together"):
        RunSpec.model_validate(raw)


def test_a_run_on_another_specialist_model_is_refused():
    raw, RunSpec = _slice(**{vh.ARCHIVE_FLOOR_KEY: 0.96, "archive_floor_model": "qwen/qwen3.7-flash"})
    assert RunSpec.model_validate(raw).confidence["by_class"]["insurance_claim"][vh.ARCHIVE_FLOOR_KEY] == 0.96
    raw["engine"]["model"] = "qwen/qwen3.7-plus"
    with pytest.raises(ValueError, match="calibrated on qwen/qwen3.7-flash"):
        RunSpec.model_validate(raw)
    raw["engine"]["model"] = "qwen/qwen3.7-flash"
    raw["agent_models"] = {"insurance_claims_specialist": "qwen/qwen3.7-plus"}
    with pytest.raises(ValueError, match="extracts insurance_claim with qwen/qwen3.7-plus"):
        RunSpec.model_validate(raw)
    raw["agent_models"] = {"contracts_specialist": "qwen/qwen3.7-plus"}  # another class's specialist
    RunSpec.model_validate(raw)


def test_preflight_refuses_a_cli_model_override_on_a_floored_class():
    """``--model`` sets ``engine.model`` after the spec validators ran."""
    from mailroom_sandbox.job import preflight
    from mailroom_sandbox.job.spec import load_run_spec

    spec = load_run_spec("config/runs/production/slice-0100.yaml")
    assert not [e for e in preflight._engine_errors(spec) if vh.ARCHIVE_FLOOR_KEY in e]
    spec.engine.model = "qwen/qwen3.7-plus"
    assert [e for e in preflight._engine_errors(spec) if vh.ARCHIVE_FLOOR_KEY in e]


def test_the_class_specialist_map_matches_the_eval_one():
    from mailroom_sandbox.eval.primary import SPECIALISTS
    from mailroom_sandbox.job import spec

    assert spec._CLASS_SPECIALIST == SPECIALISTS


def test_an_agent_model_override_cannot_hide_behind_a_calibrated_route():
    raw, RunSpec = _slice(**{vh.ARCHIVE_FLOOR_KEY: 0.96, "archive_floor_model": "qwen/qwen3.7-flash"})
    raw["agent_routes"] = {"insurance_claims_specialist": {"provider": "openrouter", "model": "qwen/qwen3.7-flash"}}
    raw["agent_models"] = {"insurance_claims_specialist": "qwen/qwen3.7-plus"}
    with pytest.raises(ValueError, match="extracts insurance_claim with qwen/qwen3.7-plus"):
        RunSpec.model_validate(raw)


def test_a_calibrated_agent_model_override_wins_over_its_route():
    from mailroom_sandbox import agent_routes

    raw, RunSpec = _slice(**{vh.ARCHIVE_FLOOR_KEY: 0.96, "archive_floor_model": "qwen/qwen3.7-flash"})
    raw["agent_routes"] = {"insurance_claims_specialist": {"provider": "openrouter", "model": "qwen/qwen3.7-plus"}}
    raw["agent_models"] = {"insurance_claims_specialist": "qwen/qwen3.7-flash"}
    spec = RunSpec.model_validate(raw)
    assert agent_routes.describe(spec)["insurance_claims_specialist"]["model"] == "qwen/qwen3.7-flash"


def test_preflight_checks_the_agent_model_override_after_the_route():
    from mailroom_sandbox.job import preflight

    raw, RunSpec = _slice(**{vh.ARCHIVE_FLOOR_KEY: 0.96, "archive_floor_model": "qwen/qwen3.7-flash"})
    raw["agent_routes"] = {"insurance_claims_specialist": {"provider": "openrouter", "model": "qwen/qwen3.7-flash"}}
    spec = RunSpec.model_validate(raw)
    spec.agent_models = {"insurance_claims_specialist": "qwen/qwen3.7-plus"}
    assert preflight._effective_model(spec, "insurance_claims_specialist") == "qwen/qwen3.7-plus"
    assert any(vh.ARCHIVE_FLOOR_KEY in error for error in preflight._engine_errors(spec))
