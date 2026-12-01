"""The correcting judge reads the definition the specialist read, for every requested field.

``judge_references.guide_for`` showed the curated ``schema_guide`` text even with
``job.schema_guide`` off, and nothing for the fields the curated guide and the subclass field lists
do not describe (CUAD/MAUD fields, intent/subject_matter/keywords, corporate extension fields,
every insurance field). ``judge.field_definitions: specialist`` (the default for new locks) shows
the descriptions of the request schema the specialist was sent. Network-free; no LLM calls.
"""
from __future__ import annotations

from unittest.mock import MagicMock

import pytest

from mailroom_sandbox import correcting_judge as cj
from mailroom_sandbox import judge_references as jr
from mailroom_sandbox.job import call_guard
from mailroom_sandbox.job.spec import JudgeSpec, judge_core


@pytest.fixture(autouse=True)
def _guide_off():
    from mailroom_sandbox.schema_guide import apply_schema_guide

    apply_schema_guide(False)
    yield
    apply_schema_guide(False)


def _live(doc_class: str) -> dict:
    from langchain_agents.specialist_agents import get_extraction_schema

    return dict(get_extraction_schema(doc_class).get("properties") or {})


def test_with_the_guide_off_the_judge_reads_the_vendored_text_the_specialist_read():
    from mailroom_sandbox.schema_guide import GUIDE_DESCRIPTIONS

    requested = cj.requested_fields("contract")
    defs = jr.specialist_definitions("contract", requested)
    props = _live("contract")
    differ = [f for f, text in GUIDE_DESCRIPTIONS["contract"].items() if props[f].get("description") != text]
    assert differ  # the curated text is not what the specialist reads with the guide off
    for name in differ:
        assert defs.get(name) == props[name].get("description")
        assert defs.get(name) != GUIDE_DESCRIPTIONS["contract"][name]


def test_with_the_guide_on_the_judge_reads_the_guide_text():
    from mailroom_sandbox.schema_guide import GUIDE_DESCRIPTIONS, apply_schema_guide

    apply_schema_guide(True)
    defs = jr.specialist_definitions("contract", cj.requested_fields("contract"))
    for name, text in GUIDE_DESCRIPTIONS["contract"].items():
        assert defs[name] == text


@pytest.mark.parametrize("doc_class", ["contract", "merger_agreement", "correspondence", "insurance_claim"])
def test_every_described_requested_field_has_its_definition(doc_class):
    """The fields guide_for left out (cuad_clauses, maud_clauses, intent, every insurance field ...)."""
    requested = cj.requested_fields(doc_class)
    props = _live(doc_class)
    defs = jr.specialist_definitions(doc_class, requested)
    described = {n for n in requested if (props.get(n) or {}).get("description")}
    assert described and set(defs) == described


def test_a_composed_corporate_request_is_read_as_sent():
    """The corporate composer records what it sent, so an extension field reads its registry text
    only when the specialist read it (confidence.specialist_field_definitions)."""
    from langchain_agents.specialist_agents import SPECIALIST_SCHEMAS

    from mailroom_sandbox.corporate_extraction import entity_definitions, request_schema
    from mailroom_sandbox.subclass_extraction import composed_schema

    base = SPECIALIST_SCHEMAS["corporate_record"]
    for described in (True, False):
        with call_guard.document():
            composed_schema(base, request_schema("indenture", base, definitions=described),
                            entity_definitions("indenture"))
            requested = cj.requested_fields("corporate_record")
            defs = jr.specialist_definitions("corporate_record", requested)
        assert "trustee" in requested
        if described:
            assert defs["trustee"] == entity_definitions("indenture")["trustee"]
        else:
            assert "trustee" not in defs  # the specialist was sent no definition, so neither is the judge


def test_the_spec_defaults_to_specialist_definitions_and_locks_it():
    spec = JudgeSpec(mode="correct")
    assert spec.field_definitions == "specialist"
    assert judge_core(spec)["field_definitions"] == "specialist"
    assert JudgeSpec(mode="correct", field_definitions="guide").field_definitions == "guide"


@pytest.mark.parametrize("locked, expect_guide", [({"field_definitions": "specialist"}, False),
                                                  ({"field_definitions": "guide"}, True),
                                                  ({}, True)])  # a lock from before the key: today's guide
def test_rule_reads_the_locked_choice(locked, expect_guide, monkeypatch):
    from mailroom_sandbox.schema_guide import GUIDE_DESCRIPTIONS

    prompts: list[str] = []
    monkeypatch.setattr("agents.base.get_llm", lambda *a, **k: (MagicMock(), "m"))
    monkeypatch.setattr(cj.CorrectingJudge, "_call_structured",
                        lambda self, msg, *a, **k: prompts.append(msg) or {"ruling": "accept", "score": 1.0,
                                                                            "reason": "", "wrong_fields": [],
                                                                            "retry_fields": [], "fixes": []})
    cj.activate({"mode": "correct", "model": "qwen/qwen3.7-plus", "models_by_class": {}, "references": "off",
                 "max_examples": 2, "max_attempt_chars": 4000, "max_example_chars": 3000, **locked},
                pool_sha256=None)
    try:
        cj.rule({"doc_type": "contract", "contract_subtype": "license", "doc_text": "Text.",
                 "extracted_data": {"governing_law": "Delaware"}}, pass_no=1)
    finally:
        cj.deactivate()
    curated = GUIDE_DESCRIPTIONS["contract"]["dispute_forum"]
    assert (curated in prompts[0]) is expect_guide
    if not expect_guide:
        assert _live("contract")["cuad_clauses"]["description"] in prompts[0]
