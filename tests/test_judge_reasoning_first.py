"""HF-052: with ``confidence.judge_reasoning_first`` the judge writes its reasoning before its verdict.

The vendored judge schemas order ``score -> label -> reasoning``. With the schema embedded in the json-mode prompt and no
hidden reasoning (the judge's default effort is ``none``), the model commits its score and label
before it reasons, so a reply whose reasoning clears the extraction still says ``partial``
(15 of 27 partial verdicts in the rc17 smoke). The switch moves ``reasoning`` first.
"""

from __future__ import annotations

import pytest
from _arbiter_harness import activate_profile

from mailroom_sandbox import vendor_hotfixes as vh


@pytest.fixture
def openrouter(monkeypatch, tmp_path):
    return activate_profile(monkeypatch, tmp_path, "openrouter")


def _switch(monkeypatch, value):
    from graph import routing

    original = routing._thresholds_for
    monkeypatch.setattr(routing, "_thresholds_for",
                        lambda state: {**original(state), "judge_reasoning_first": value})


def _sent_schemas(monkeypatch):
    from agents.judge import CompletenessJudge

    sent = []

    def fake_call(self, user_message, json_schema=None, **kwargs):
        sent.append(json_schema)
        return {"completeness": 1.0, "completeness_label": "complete", "reasoning": "ok",
                "extraction_correctness": 1.0, "extraction_correctness_label": "accurate"}

    monkeypatch.setattr(CompletenessJudge, "_call_structured", fake_call, raising=False)
    monkeypatch.setattr(CompletenessJudge, "__init__", lambda self, *a, **k: None)
    return CompletenessJudge(), sent


def test_hf052_is_applied_against_the_vendored_schema_builder(openrouter):
    assert vh.apply_hotfixes()["HF-052"] == "applied"


@pytest.mark.parametrize("method", ["judge_completeness", "judge_extraction_correctness"])
def test_with_the_switch_reasoning_is_the_first_property_and_required_key(openrouter, monkeypatch, method):
    _switch(monkeypatch, True)
    judge, sent = _sent_schemas(monkeypatch)
    getattr(judge, method)(doc_type="contract", extracted={"parties": ["A"]}, doc_text="A and B agree.")
    schema = sent[-1]
    assert list(schema["properties"])[0] == "reasoning"
    assert schema["required"][0] == "reasoning"
    assert set(schema["required"]) == set(schema["properties"])  # nothing dropped, only reordered


@pytest.mark.parametrize("value", [False, None])
def test_without_the_switch_the_vendored_order_stands(openrouter, monkeypatch, value):
    _switch(monkeypatch, value)
    judge, sent = _sent_schemas(monkeypatch)
    judge.judge_completeness(doc_type="contract", extracted={"parties": ["A"]}, doc_text="A and B agree.")
    assert list(sent[-1]["properties"]) == ["completeness", "completeness_label", "reasoning"]


def test_schemas_without_a_reasoning_key_are_untouched(openrouter, monkeypatch):
    _switch(monkeypatch, True)
    import agents.judge as judge_module

    schema = judge_module.build_structured_schema({"a": {"type": "string"}, "b": {"type": "number"}})
    assert list(schema["properties"]) == ["a", "b"] and schema["required"] == ["a", "b"]


def test_the_switch_is_a_run_spec_flag_and_on_in_the_overlay():
    from mailroom_sandbox.job import spec as spec_mod
    from mailroom_sandbox.job.routing_audit import effective_thresholds

    assert spec_mod._threshold_error("judge_reasoning_first", True) is None
    assert spec_mod._threshold_error("judge_reasoning_first", "true") is not None
    assert effective_thresholds({})["judge_reasoning_first"] is True  # overlay default since 2026-12-01
    assert effective_thresholds({"judge_reasoning_first": False})["judge_reasoning_first"] is False


def test_the_switch_is_refused_under_a_class():
    """HF-052 reads the run-wide value, so a per-class switch would validate and silently do nothing."""
    from mailroom_sandbox.job.spec import RunSpec

    base = {"task": "pipeline", "profile": "openrouter"}
    RunSpec.model_validate({**base, "confidence": {"judge_reasoning_first": True}})
    with pytest.raises(ValueError, match="apply to the whole run"):
        RunSpec.model_validate({**base, "confidence": {"by_class": {"contract": {"judge_reasoning_first": True}}}})
