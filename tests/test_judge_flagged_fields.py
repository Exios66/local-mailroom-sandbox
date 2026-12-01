"""HF-061: the judge names the fields it doubts, on the calls it already makes.

With ``confidence.judge_flagged_fields`` on, each verification schema gains a required
``flagged_fields`` array (an enum of the requested field names), and ``judge_verify_node`` puts the
union of both calls' lists on the verdict update and on the judged attempt. The list never changes a
verdict, score or route. Network-free: the vendored judge's model call is stubbed.
"""
from __future__ import annotations

import pytest

import mailroom_sandbox.dojo_source  # noqa: F401 — puts the vendored pipeline on the path
from mailroom_sandbox import vendor_hotfixes as vh
from mailroom_sandbox.job.spec import _check_thresholds

DOC = "contract"


@pytest.fixture
def judge_run(monkeypatch):
    """Run the patched ``judge_verify_node`` with scripted judge replies; returns (update, schemas)."""
    assert vh.apply_hotfixes()["HF-061"] == "applied"
    import agents.judge as judge_mod
    import graph.build_graph as build_graph
    from graph import routing

    def run(replies, *, switch=True, history=True, should_run=True):
        schemas, prompts = [], []
        queue = list(replies)

        def call(self, user_message, *args, **kwargs):
            schemas.append(kwargs.get("json_schema"))
            prompts.append(kwargs.get("system_prompt") or "")
            return dict(queue.pop(0))

        monkeypatch.setattr(judge_mod.CompletenessJudge, "_call_structured", call)
        monkeypatch.setattr(judge_mod.CompletenessJudge, "__init__", lambda self, *a, **k: None)
        monkeypatch.setattr(judge_mod.CompletenessJudge, "system_prompt", lambda self: "BASE")
        thresholds = {vh.FLAGGED_FIELDS_KEY: True} if switch else {}
        monkeypatch.setattr(routing, "_thresholds_for", lambda _s: dict(thresholds))
        monkeypatch.setattr(build_graph, "judge_should_run", lambda _s: should_run)
        state = {"doc_id": "DOC-1", "doc_type": DOC, "doc_text": "Supply Agreement between A and B.",
                 "extracted_data": {"document_name": "Supply Agreement", "parties": ["A", "B"]},
                 "judge_pass_count": 0}
        if history:
            state["extraction_attempt_history"] = [{"attempt_no": 1}]
        return build_graph.judge_verify_node(state), schemas, prompts

    return run


def _complete(flags=None):
    reply = {"completeness": 1.0, "completeness_label": "complete", "reasoning": "ok"}
    return reply if flags is None else {**reply, "flagged_fields": flags}


def _partial(flags=None):
    reply = {"completeness": 0.7, "completeness_label": "partial", "reasoning": "term missing"}
    return reply if flags is None else {**reply, "flagged_fields": flags}


def _accuracy(label="accurate", flags=None):
    reply = {"extraction_correctness": 1.0 if label == "accurate" else 0.7,
             "extraction_correctness_label": label, "reasoning": "checked"}
    return reply if flags is None else {**reply, "flagged_fields": flags}


def test_spec_accepts_the_switch_top_level_only():
    _check_thresholds("confidence", {"judge_flagged_fields": True, "field_review_max_fields": 3})
    with pytest.raises(ValueError):
        _check_thresholds("confidence", {"judge_flagged_fields": "yes"})
    with pytest.raises(ValueError):
        _check_thresholds("confidence", {"field_review_max_fields": -1})
    from mailroom_sandbox.job.spec import RunSpec

    with pytest.raises(ValueError):
        RunSpec(confidence={"by_class": {"contract": {"judge_flagged_fields": True}}})


def test_requested_fields_are_the_judges_field_list():
    from agents.judge import CompletenessJudge

    fields = vh.requested_judge_fields(DOC)
    assert fields and "parties" in fields and len(fields) == len(set(fields))
    assert all(f"  - {name}:" in CompletenessJudge._field_list(DOC) for name in fields)


def test_switch_off_leaves_the_schema_and_verdict_unchanged(judge_run):
    update, schemas, prompts = judge_run([_partial()], switch=False)
    assert "flagged_fields" not in schemas[0]["properties"]
    assert "judge_flagged_fields" not in update
    assert "judge_flagged_fields" not in update["extraction_attempt_history"][-1]
    assert all(vh.FLAGGED_FIELDS_RULE not in p for p in prompts)


def test_switch_on_adds_an_enum_of_requested_fields(judge_run):
    update, schemas, prompts = judge_run([_partial(["parties"])])
    prop = schemas[0]["properties"]["flagged_fields"]
    assert prop["type"] == "array" and prop["items"]["enum"] == vh.requested_judge_fields(DOC)
    assert "flagged_fields" in schemas[0]["required"]
    assert vh.FLAGGED_FIELDS_RULE in prompts[0]
    assert update["judge_verdict"] == "partial" and update["judge_flagged_fields"] == ["parties"]
    assert update["extraction_attempt_history"][-1]["judge_flagged_fields"] == ["parties"]


def test_the_verdict_carries_the_union_of_both_calls(judge_run):
    flagged = vh.requested_judge_fields(DOC)[:1]
    update, schemas, _ = judge_run([_complete(flagged), _accuracy("partial", ["parties", *flagged])])
    assert len(schemas) == 2 and "flagged_fields" in schemas[1]["properties"]
    assert update["judge_verdict"] == "partial"
    assert update["judge_flagged_fields"] == [*flagged, "parties"]


def test_flags_never_change_the_verdict_or_score(judge_run):
    plain, _, _ = judge_run([_complete(), _accuracy()], switch=False)
    flagged, _, _ = judge_run([_complete(["parties"]), _accuracy(flags=["parties"])])
    for key in ("judge_verdict", "judge_score", "judge_findings", "judge_source_verified", "judge_pass_count"):
        assert plain[key] == flagged[key], key
    assert flagged["judge_flagged_fields"] == ["parties"]


def test_unknown_names_and_bad_lists_are_dropped():
    assert vh.clean_flags(["parties", "made_up", 3, "parties"], ["parties"]) == ["parties"]
    assert vh.clean_flags("parties", ["parties"]) == []
    assert vh.clean_flags(None, ["parties"]) == []


def test_a_parse_failure_has_no_flags(judge_run):
    failed = {"_parse_error": True, "flagged_fields": ["parties"]}
    update, _, _ = judge_run([failed, _partial(["document_name"])])  # HF-002 asks once more
    assert update["judge_verdict"] == "partial" and update["judge_flagged_fields"] == ["document_name"]
    update, _, _ = judge_run([failed, failed])  # a second failure is a judge error: nothing recorded
    assert update["judge_verdict"] == "judge_error" and "judge_flagged_fields" not in update


def test_a_skipped_judge_records_nothing(judge_run):
    update, schemas, _ = judge_run([], should_run=False)
    assert update["judge_verdict"] == "skipped" and "judge_flagged_fields" not in update and not schemas
