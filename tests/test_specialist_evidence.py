"""HF-060: with ``confidence.specialist_evidence`` every gated specialist cites evidence per field.

The contracts and merger schemas carry a ``reasoning`` trace (quote and section per populated field);
the corporate, correspondence and insurance schemas did not, so the judge (HF-059) and the evaluation
had no evidence for them. Network-free; no model call.
"""

from __future__ import annotations

import pytest
from _arbiter_harness import activate_profile

from mailroom_sandbox import vendor_hotfixes as vh

SCHEMA = {"type": "object", "properties": {"sender": {"type": ["string", "null"]}, "confidence": {"type": "number"}},
          "required": ["sender", "confidence"], "additionalProperties": False}


@pytest.fixture
def openrouter(monkeypatch, tmp_path):
    return activate_profile(monkeypatch, tmp_path, "openrouter")


def _switch(monkeypatch, value):
    from graph import routing

    original = routing._thresholds_for
    monkeypatch.setattr(routing, "_thresholds_for", lambda state: {**original(state), vh.SPECIALIST_TRACE_KEY: value})


class _Agent:
    def __init__(self, name):
        self.agent_name = name

    def system_prompt(self):
        return "BASE PROMPT"


def _spy():
    seen = []

    def _call_structured(self, user_message, json_schema, temperature=0.1, system_prompt=None, max_tokens=None,
                         reasoning_effort=None, pages=None):
        seen.append({"schema": json_schema, "system_prompt": system_prompt})
        return {"sender": "A", "confidence": 0.9}

    return _call_structured, seen


def test_hf060_is_applied(openrouter):
    assert vh.apply_hotfixes()["HF-060"] == "applied"


@pytest.mark.parametrize("agent", sorted(vh.TRACE_AGENTS))
def test_with_the_switch_the_three_specialists_are_asked_for_the_trace(openrouter, monkeypatch, agent):
    from langchain_agents.specialist_agents import CONTRACTS_SCHEMA

    vh.apply_hotfixes()
    _switch(monkeypatch, True)
    original, seen = _spy()
    wrapped = vh._install_specialist_trace(None, original)
    wrapped(_Agent(agent), "msg", json_schema=SCHEMA, temperature=0.1)
    sent = seen[0]["schema"]
    assert list(sent["properties"])[0] == "reasoning" and sent["required"][0] == "reasoning"
    assert sent["properties"]["reasoning"] == CONTRACTS_SCHEMA["properties"]["reasoning"]
    assert {k: v for k, v in sent["properties"].items() if k != "reasoning"} == SCHEMA["properties"]
    assert seen[0]["system_prompt"] == "BASE PROMPT\n\n" + vh.SPECIALIST_TRACE_INSTRUCTION
    assert "reasoning" not in SCHEMA["properties"]  # the vendored schema is not mutated


@pytest.mark.parametrize(("agent", "value"), [("correspondence_specialist", False), ("contracts_specialist", True),
                                              ("judge", True), ("correspondence_specialist", None)])
def test_other_agents_and_the_switch_off_call_exactly_as_before(openrouter, monkeypatch, agent, value):
    vh.apply_hotfixes()
    _switch(monkeypatch, value)
    original, seen = _spy()
    vh._install_specialist_trace(None, original)(_Agent(agent), "msg", json_schema=SCHEMA, system_prompt="S")
    assert seen == [{"schema": SCHEMA, "system_prompt": "S"}]


def test_corporate_validation_ignores_the_trace_only_with_the_switch(openrouter, monkeypatch):
    vh.apply_hotfixes()
    reply = {"sender": "A", "confidence": 0.9, "reasoning": {"summary": "s", "entries": []}}
    _switch(monkeypatch, True)
    assert vh._without_trace(reply) == {"sender": "A", "confidence": 0.9}
    _switch(monkeypatch, False)
    assert vh._without_trace(reply) is reply  # an unasked trace still breaks the strict schema, as before


def test_the_switch_is_a_run_spec_flag_on_by_overlay_default_and_a_run_may_turn_it_off():
    from mailroom_sandbox.job import spec as spec_mod
    from mailroom_sandbox.job.routing_audit import effective_thresholds

    assert spec_mod._threshold_error(vh.SPECIALIST_TRACE_KEY, True) is None
    assert spec_mod._threshold_error(vh.SPECIALIST_TRACE_KEY, 1) is not None
    # Promoted to an overlay default on 2026-12-01 (rb1-r13b af-base/at-base dev pair).
    assert effective_thresholds({})[vh.SPECIALIST_TRACE_KEY] is True
    assert effective_thresholds({vh.SPECIALIST_TRACE_KEY: False})[vh.SPECIALIST_TRACE_KEY] is False
