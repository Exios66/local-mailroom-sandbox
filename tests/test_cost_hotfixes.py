"""HF-047 and HF-048: cost-audit switches, and the retired HF-049.

HF-047 names a schema-rejected corporate reply's violations in its retry; HF-048 does not resend a
judge request whose reply was cut at its output cap with the same cap. HF-049 (opt-in, never
measured) is retired (config/hotfix_archive.yaml).
"""

from __future__ import annotations

import pytest
from _arbiter_harness import activate_profile
from _arbiter_harness import arbiter_harness_state as arbiter_harness_state

from mailroom_sandbox import vendor_hotfixes as vh
from mailroom_sandbox.corporate_extraction import schema_violations, validate_response


@pytest.fixture
def openrouter(monkeypatch, tmp_path):
    return activate_profile(monkeypatch, tmp_path, "openrouter")


def _configure(monkeypatch, **overrides):
    from graph import routing

    original = routing._thresholds_for
    monkeypatch.setattr(routing, "_thresholds_for", lambda state: {**original(state), **overrides})


# --- HF-047 -------------------------------------------------------------------------------------

SCHEMA = {"type": "object", "additionalProperties": False, "required": ["entity_name", "confidence"],
          "properties": {"entity_name": {"type": ["string", "null"]},
                         "record_type": {"enum": ["minutes", "bylaws", None]},
                         "officers": {"type": "array", "maxItems": 2, "items": {"type": "string"}},
                         "confidence": {"type": "number", "minimum": 0, "maximum": 1}}}


@pytest.mark.parametrize(("value", "expected"), [
    ({"entity_name": "A", "confidence": 0.9}, []),
    ({"entity_name": "A", "confidence": 0.9, "record_type": "Secret Memo"},
     ["record_type: not one of the allowed values"]),
    ({"entity_name": 7, "confidence": 0.9}, ["entity_name: must be string or null"]),
    ({"confidence": 0.9}, ["entity_name: required and missing"]),
    ({"entity_name": "A", "confidence": 0.9, "trustee": "Hidden Bank"}, ["trustee: not a field of this schema"]),
    ({"entity_name": "A", "confidence": 0.9, "officers": ["x", 3]}, ["officers[1]: must be string"]),
    ({"entity_name": "A", "confidence": 1.5}, ["confidence: outside 0..1"]),
])
def test_schema_violations_name_the_field_and_rule_exactly_when_validation_fails(value, expected):
    found = schema_violations(value, SCHEMA)
    assert (found == []) is validate_response(value, SCHEMA)
    assert [f.split(" (")[0] for f in found] == expected
    for text in found:  # never the value the model wrote (#253)
        assert "Secret Memo" not in text and "Hidden Bank" not in text


def _corporate_switch(monkeypatch, value):
    _configure(monkeypatch, schema_error_detail=value)


@pytest.mark.parametrize("switch", [True, False, None])
def test_a_schema_rejected_corporate_reply_keeps_its_violations_only_with_the_switch(openrouter, monkeypatch, switch):
    from agents.corporate_records_specialist import CorporateRecordsSpecialist

    assert vh.apply_hotfixes()["HF-047"] == "applied"
    _corporate_switch(monkeypatch, switch)
    agent = object.__new__(CorporateRecordsSpecialist)
    agent._configured_max_input_chars = lambda: 5000

    def call(message, **kwargs):
        props = kwargs["json_schema"]["properties"]
        reply = {key: [] if "array" in str(spec.get("type")) else None for key, spec in props.items()}
        return {**reply, "confidence": 0.9, "trustee": "Hidden Bank"}  # not a subsidiary-list field

    agent._call_structured = call
    out = agent.extract("Example", handoff_context="Sorter classification: doc_type=corporate_record "
                                                   "doc_subclass=subsidiary_list.")
    assert out["_parse_error"]
    if switch is True:
        assert out["_schema_violations"] == ["trustee: not a field of this schema"]
    else:
        assert "_schema_violations" not in out


@pytest.mark.parametrize("switch", [True, False])
def test_the_retry_handoff_names_the_violations_only_with_the_switch(openrouter, monkeypatch, switch):
    import graph.build_graph as bg

    assert vh.apply_hotfixes()["HF-047"] == "applied"
    _corporate_switch(monkeypatch, switch)
    state = {"doc_type": "corporate_record",
             "extracted_data": {"confidence": 0.3, "_parse_error": True,
                                "_schema_violations": ["record_type: not one of the allowed values (\"minutes\")"]}}
    text = bg._retry_handoff_summary(state)
    assert "could not be parsed" in text
    assert ("broke the extraction schema: record_type: not one of the allowed values" in text) is switch
    # An extraction without recorded violations keeps the vendored handoff.
    plain = {"doc_type": "corporate_record", "extracted_data": {"confidence": 0.3, "_parse_error": True}}
    assert "broke the extraction schema" not in bg._retry_handoff_summary(plain)


# --- HF-048 -------------------------------------------------------------------------------------

FAILED = {"completeness": 0.0, "reasoning": vh.JUDGE_PARSE_FAILURE}


class _Judge:
    """A judge whose model call replies with unparseable text; ``completions`` sets each reply's usage."""

    def __init__(self, model, completions, cap=4096, parses_at=None):
        self.model, self.cap, self.completions, self.parses_at = model, cap, list(completions), parses_at
        self.sent: list[dict] = []

    def _configured_max_tokens(self):
        return self.cap

    def _call_structured(self, user_message, **kwargs):
        from mailroom_sandbox.job.usage_capture import note_provider_call

        self.sent.append({"message": user_message, **kwargs})
        note_provider_call({"prompt_tokens": 1_000, "completion_tokens": self.completions.pop(0)})
        if self.parses_at is not None and len(self.sent) == self.parses_at:
            return {"completeness": 1.0, "reasoning": "complete"}
        return {"_raw": '{"completeness": 1.0, "missing_fields": ["a", "b", ', "_parse_error": True}


def _vendored_judge(self, doc_type, extracted, doc_text):
    result = self._call_structured(f"judge {doc_type}", json_schema={})
    return FAILED if result.get("_parse_error") else result


def _ask(judge):
    from mailroom_sandbox.job.usage_capture import reset_usage

    reset_usage()
    return vh._ask_once_more("completeness", _vendored_judge, vh._is_completeness_parse_failure, judge,
                             ("corporate_record", {}, "text"), {})


def _length_switch(monkeypatch, value):
    _configure(monkeypatch, judge_length_reask=value)
    monkeypatch.setitem(vh._STATUS, "HF-048", "applied")


def test_a_length_cut_judge_reply_is_re_asked_with_a_larger_cap(openrouter, monkeypatch):
    _length_switch(monkeypatch, True)
    judge = _Judge("qwen/qwen3.7-flash", [4096, 900], parses_at=2)
    assert _ask(judge)["completeness"] == 1.0
    assert "max_tokens" not in judge.sent[0]
    assert judge.sent[1]["max_tokens"] == 8192  # twice the cap, inside flash's 65,536 limit and its context
    assert "cut off at the output limit" in judge.sent[1]["message"]


def test_without_the_switch_the_re_ask_is_the_vendored_one(openrouter, monkeypatch):
    _length_switch(monkeypatch, False)
    judge = _Judge("qwen/qwen3.7-flash", [4096, 4096])
    with pytest.raises(vh.JudgeParseError):
        _ask(judge)
    assert len(judge.sent) == 2 and "max_tokens" not in judge.sent[1]
    assert "could not be read as the required JSON object" in judge.sent[1]["message"]


@pytest.mark.parametrize(("model", "cap"), [("harness-model", 4096), ("qwen/qwen3.7-flash", 16384)])
def test_no_identical_re_ask_when_no_larger_cap_fits(openrouter, monkeypatch, model, cap):
    _length_switch(monkeypatch, True)
    judge = _Judge(model, [cap], cap=cap)  # unknown output limit, or already at the 16,384 ceiling
    with pytest.raises(vh.JudgeParseError):
        _ask(judge)
    assert len(judge.sent) == 1


def test_a_parse_failure_under_the_cap_is_re_asked_as_before(openrouter, monkeypatch):
    _length_switch(monkeypatch, True)
    judge = _Judge("qwen/qwen3.7-flash", [300, 300], parses_at=2)
    assert _ask(judge)["completeness"] == 1.0
    assert "max_tokens" not in judge.sent[1]
    assert "could not be read as the required JSON object" in judge.sent[1]["message"]


def test_the_raised_cap_leaves_room_for_the_prompt_in_the_context_window():
    judge = _Judge("qwen/qwen3.7-flash", [])
    # flash: 1,000,000-token context. A prompt of ~995k tokens leaves no room for a larger cap.
    assert vh._raised_judge_cap(judge, 4096, prompt_chars=3_980_000) is None
    assert vh._raised_judge_cap(judge, 4096, prompt_chars=40_000) == 8192


# --- HF-049 (retired 2026-12-02, config/hotfix_archive.yaml) -----------------------------------


def test_the_retired_floor_reread_park_registers_nothing_and_its_key_is_refused(openrouter):
    from graph import route_spec

    from mailroom_sandbox import hotfix_archive
    from mailroom_sandbox.job.spec import RunSpec

    status = vh.apply_hotfixes()
    assert "HF-049" not in status and status["HF-040"] == "applied"
    for node in vh.SETTLED_VERIFICATION_NODES:
        assert "HF-049:park_below_floor_after_reread" not in {rule.name for rule in route_spec.route_rules(node)}
    spec = RunSpec.model_construct(job=None, confidence={"by_class": {"contract": {"park_below_floor_after_reread": True}}})
    errors = hotfix_archive.spec_errors(spec)
    assert len(errors) == 1 and "HF-049" in errors[0]


def test_the_three_switches_are_run_spec_flags_and_two_are_on_in_the_overlay():
    # park_below_floor_after_reread (HF-049) still parses so an old spec keeps its hash; preflight refuses it.
    from mailroom_sandbox.job import spec as spec_mod
    from mailroom_sandbox.job.routing_audit import effective_thresholds

    for key in ("schema_error_detail", "judge_length_reask", "park_below_floor_after_reread"):
        assert spec_mod._threshold_error(key, True) is None
        assert spec_mod._threshold_error(key, "true") is not None
    # HF-047 and HF-048 run by default since 2026-12-01 (overlay); HF-049 is retired.
    assert effective_thresholds({})["schema_error_detail"] is True
    assert effective_thresholds({})["judge_length_reask"] is True
    assert "park_below_floor_after_reread" not in effective_thresholds({})


def test_a_vllm_judged_pipeline_turns_the_length_reask_off():
    """HF-048 sizes the re-ask from the price sheet; a vLLM judge has no row, so its route sets it false."""
    from mailroom_sandbox.job.spec import load_run_spec
    from mailroom_sandbox.paths import repo_root

    spec = load_run_spec(repo_root() / "config/runs/examples/pipeline-modal.yaml")
    assert spec.engine.kind == "modal-vllm" and "judge" not in (spec.agent_routes or {})
    assert spec.confidence["judge_length_reask"] is False
