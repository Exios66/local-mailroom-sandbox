"""HF-041: both judge requests carry the field contract the specialist was given."""

from __future__ import annotations

from unittest.mock import MagicMock

import pytest
from _arbiter_harness import activate_profile
from _arbiter_harness import arbiter_harness_state as arbiter_harness_state

from mailroom_sandbox import vendor_hotfixes as vh

pytestmark = pytest.mark.usefixtures("arbiter_harness_state")

CLASSES = ("contract", "merger_agreement", "corporate_record", "correspondence", "insurance_claim")
METHODS = ("judge_completeness", "judge_extraction_correctness")


@pytest.fixture
def requests(monkeypatch, tmp_path):
    activate_profile(monkeypatch, tmp_path, "openrouter")
    monkeypatch.setattr("agents.base.get_llm", lambda *args, **kwargs: (MagicMock(), "harness-model"))
    monkeypatch.setattr("agents.judge.get_managed_prompt", lambda name, default: (f"managed:{name}", None))
    from agents.judge import CompletenessJudge

    captured = []

    def call(self, user_message, *args, **kwargs):
        system = kwargs.get("system_prompt")
        captured.append({"user": user_message, **kwargs, "system_prompt": self.system_prompt() if system is None else system})
        if user_message.startswith("Evaluate extraction completeness"):
            return {"completeness": 0.8, "completeness_label": "partial", "reasoning": "unsupported date"}
        return {"extraction_correctness": 0.8, "extraction_correctness_label": "partial", "reasoning": "wrong date"}

    monkeypatch.setattr(CompletenessJudge, "_call_structured", call)
    return CompletenessJudge(), captured


def _enable(monkeypatch, contract=True, guidance=None):
    from graph import routing

    original = routing._thresholds_for
    monkeypatch.setattr(routing, "_thresholds_for", lambda state: {
        **original(state), "judge_field_contract": contract, "judge_class_guidance": guidance})


def _properties(doc_type):
    from langchain_agents.specialist_agents import SPECIALIST_SCHEMAS

    return SPECIALIST_SCHEMAS[doc_type]["properties"]


@pytest.mark.parametrize("doc_type", CLASSES)
@pytest.mark.parametrize("method", METHODS)
def test_each_requested_field_definition_reaches_both_judges(requests, monkeypatch, doc_type, method):
    judge, captured = requests
    _enable(monkeypatch)
    result = getattr(judge, method)(doc_type=doc_type, extracted={}, doc_text="VISIBLE SOURCE ONLY")
    assert len(captured) == 1
    system = captured[0]["system_prompt"]
    assert system.startswith("managed:judge")
    assert vh.JUDGE_FIELD_CONTRACT_RULES in system
    for name, spec in _properties(doc_type).items():
        line = f"  - {name}:"
        if name in ("confidence", "reasoning"):
            assert line not in system
        else:
            assert line in system
            assert spec["description"] in system
    assert "VISIBLE SOURCE ONLY" in captured[0]["user"]
    assert "VISIBLE SOURCE ONLY" not in system
    assert "partial" in result.values()


def test_a_closed_vocabulary_is_shown_as_the_specialist_saw_it(requests, monkeypatch):
    """The r3 shadow judge proposed intents outside the list; the list now reaches it."""
    judge, captured = requests
    _enable(monkeypatch)
    judge.judge_extraction_correctness("correspondence", {"intent": "press_communication"}, "SOURCE")
    system = captured[0]["system_prompt"]
    assert "press_communication" in system
    assert "email, letter, memo, notice, demand, attorney_demand, press_release, meeting_request" in system


@pytest.mark.parametrize("setting", [False, None, "true", 1])
def test_existing_judge_prompts_are_unchanged_without_the_boolean_switch(requests, monkeypatch, setting):
    judge, captured = requests
    _enable(monkeypatch, setting)
    judge.judge_completeness("correspondence", {}, "SOURCE")
    judge.judge_extraction_correctness("correspondence", {}, "SOURCE")
    assert [c["system_prompt"] for c in captured] == ["managed:judge", "managed:judge-correctness"]


def test_an_unknown_class_receives_no_contract(requests, monkeypatch):
    judge, captured = requests
    _enable(monkeypatch)
    judge.judge_extraction_correctness("unknown", {}, "SOURCE")
    assert captured[0]["system_prompt"] == "managed:judge-correctness"


def test_a_subclass_schema_narrows_the_contract_as_it_narrows_the_field_list(requests, monkeypatch):
    """HF-024's dropped fields leave the contract and its added fields join it."""
    judge, captured = requests
    _enable(monkeypatch)
    from mailroom_sandbox import subclass_extraction as sx

    added = {"type": ["string", "null"], "description": "ADDED FIELD DEFINITION"}
    monkeypatch.setattr(sx, "_review", lambda: {"drop": ["territory"], "add": {"license_scope": added}})
    judge.judge_completeness("contract", {}, "SOURCE")
    system = captured[0]["system_prompt"]
    assert "  - territory:" not in system
    assert "  - license_scope: ADDED FIELD DEFINITION" in system


def test_a_subclass_guide_description_reaches_the_contract_for_a_retained_field(requests, monkeypatch):
    """The specialist read the subclass guide's text for a kept field; the judge audits against it."""
    judge, captured = requests
    _enable(monkeypatch)
    from mailroom_sandbox import subclass_extraction as sx

    monkeypatch.setattr(sx, "_review", lambda: {"drop": [], "add": {},
                                                "describe": {"effective_date": "SUBCLASS GUIDE TEXT"}})
    judge.judge_completeness("contract", {}, "SOURCE")
    assert "  - effective_date: SUBCLASS GUIDE TEXT" in captured[0]["system_prompt"]


def test_the_review_records_only_descriptions_the_subclass_changed(monkeypatch):
    from mailroom_sandbox import subclass_extraction as sx
    from mailroom_sandbox.job import call_guard

    scope: dict = {}
    monkeypatch.setattr(call_guard, "scope", lambda: scope)
    base = {"properties": {"kept": {"description": "base"}, "guided": {"description": "base"},
                           "gone": {"description": "base"}}}
    narrowed = {"properties": {"kept": {"description": "base"}, "guided": {"description": "subclass"},
                               "new": {"description": "added"}}}
    sx._record_review(base, narrowed)
    assert scope["subclass_schema"] == {"drop": ["gone"], "add": {"new": {"description": "added"}},
                                        "describe": {"guided": "subclass"},
                                        # what the request schema itself said (the correcting judge reads it)
                                        "sent": {"guided": "subclass", "kept": "base", "new": "added"}}


def test_contract_and_class_guidance_stack_once_each(requests, monkeypatch):
    judge, captured = requests
    _enable(monkeypatch, guidance=True)
    for _attempt in range(2):
        statuses = vh.apply_hotfixes()
        assert statuses["HF-039"] == statuses["HF-041"] == "applied"
    judge.judge_extraction_correctness("contract", {}, "SOURCE")
    judge.judge_completeness("contract", {}, "SOURCE")
    for request in captured:
        system = request["system_prompt"]
        assert system.count(vh.JUDGE_FIELD_CONTRACT_RULES) == 1
        assert system.count(vh.CLASS_JUDGE_GUIDANCE["contract"]) == 1


def _corporate_subclasses():
    from mailroom_sandbox.corporate_extraction import registry

    return sorted(registry.SUBCLASS_SCHEMAS)


@pytest.mark.parametrize("specialist", [True, False])
@pytest.mark.parametrize("subclass", _corporate_subclasses())
def test_each_corporate_extension_field_reaches_the_judge_with_its_registry_definition(requests, monkeypatch,
                                                                                       subclass, specialist):
    """The corporate composer's registry schema has no descriptions, so an indenture's trustee and
    guarantors reached the judge as '(no definition given)'; the Dojo registry's definition reaches it,
    whether or not the specialist was sent it (``specialist_field_definitions``)."""
    judge, captured = requests
    from graph import routing

    original = routing._thresholds_for
    monkeypatch.setattr(routing, "_thresholds_for", lambda state: {
        **original(state), "judge_field_contract": True, "specialist_field_definitions": specialist})
    from langchain_agents.specialist_agents import CorporateRecordsSpecialist

    from mailroom_sandbox.corporate_extraction import registry
    from mailroom_sandbox.job import call_guard

    vh.apply_hotfixes()
    agent = object.__new__(CorporateRecordsSpecialist)
    agent.handoff_context = f"Sorter classification: doc_type=corporate_record doc_subclass={subclass}."
    agent.truncate_input = lambda text: text
    agent._last_usage = None
    sent = []
    agent._call_structured = lambda message, **kwargs: sent.append(kwargs["json_schema"]) or {"_parse_error": True}
    with call_guard.document():
        agent.extract("SOURCE")
        judge.judge_completeness("corporate_record", {}, "SOURCE")
    system = captured[-1]["system_prompt"]
    assert "(no definition given)" not in system
    for entity in registry.subclass_schema(subclass).entities:
        assert f"  - {entity.key}: {entity.description}" in system
    # The specialist reads the same text only with its own switch on.
    assert sent and all(("description" in sent[0]["properties"][e.key]) is specialist
                        for e in registry.subclass_schema(subclass).entities)


def test_the_native_corporate_path_gives_the_judge_the_same_registry_definitions(requests, monkeypatch):
    judge, captured = requests
    _enable(monkeypatch)
    from agents.corporate_records_specialist import CorporateRecordsSpecialist

    from mailroom_sandbox.job import call_guard

    vh.apply_hotfixes()
    agent = object.__new__(CorporateRecordsSpecialist)
    agent._configured_max_input_chars = lambda: 5000
    agent._call_structured = lambda message, **kwargs: {"_parse_error": True}
    with call_guard.document():
        agent.extract("SOURCE", handoff_context="Sorter classification: doc_type=corporate_record doc_subclass=indenture.")
        judge.judge_extraction_correctness("corporate_record", {}, "SOURCE")
    system = captured[-1]["system_prompt"]
    assert "  - trustee: Indenture trustee. Where: Preamble, 'as Trustee'." in system
    assert "(no definition given)" not in system
