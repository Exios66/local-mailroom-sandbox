"""HF-063: structured calls to Anthropic models send a schema Anthropic's structured outputs accept.

Every schema here is captured from the production sorter call (``agents.sorter.SorterAgent.classify_json``,
the call the isolated sorter arm makes, with every hotfix applied), not from the vendored helper.
"""
from __future__ import annotations

import json

import pytest

from mailroom_sandbox import vendor_hotfixes as vh

pytest.importorskip("agents.sorter")

HAIKU = "anthropic/claude-haiku-5.5"
QWEN = "qwen/qwen3.7-flash"
REPLY = {"doc_type": "contract", "contract_subtype": "license", "doc_subclass": "license", "confidence": 0.97,
         "reasoning": "a license agreement"}


class _Recorder:
    """Stands in for the chat model: records the schema the agent sends and returns ``reply``."""

    def __init__(self, sent: list, reply: dict):
        self.sent, self.reply = sent, reply

    def bind(self, **_kwargs):
        return self

    def with_structured_output(self, schema, method=None, include_raw=False):
        recorder = self

        class _Structured:
            def invoke(self, messages, config=None):
                from langchain_core.messages import AIMessage

                recorder.sent.append(schema)
                return {"raw": AIMessage(content=json.dumps(recorder.reply)), "parsed": dict(recorder.reply),
                        "parsing_error": None}

        return _Structured()


def _production_sorter(model: str, reply: dict = REPLY) -> tuple[dict, dict]:
    """(schema sent, classify_json result) for one production sorter call on ``model``."""
    from agents.sorter import SorterAgent

    assert vh.apply_hotfixes()["HF-063"] == "applied"
    sent: list = []
    agent = SorterAgent(model=model)
    agent.llm = lambda *_a, **_k: _Recorder(sent, reply)
    result = agent.classify_json("LICENSE AGREEMENT between Licensor A and Licensee B. " * 40)
    assert len(sent) == 1
    return sent[0], result


def _keywords(node, found=None):
    found = set() if found is None else found
    if isinstance(node, dict):
        found.update(node)
        for value in node.values():
            _keywords(value, found)
    elif isinstance(node, list):
        for value in node:
            _keywords(value, found)
    return found


def _type_lists(node):
    if isinstance(node, dict):
        if isinstance(node.get("type"), list):
            yield node
        for value in node.values():
            yield from _type_lists(value)
    elif isinstance(node, list):
        for value in node:
            yield from _type_lists(value)


@pytest.fixture(scope="module")
def production_schema() -> dict:
    """What the production sorter sends every model but Anthropic's (qwen3.7-flash, the production sorter)."""
    schema, _ = _production_sorter(QWEN)
    return schema


def test_the_production_sorter_schema_has_the_constructs_anthropic_rejected(production_schema):
    props = production_schema["properties"]
    assert props["contract_subtype"]["type"] == ["string", "null"] and "enum" in props["contract_subtype"]
    assert {"minimum", "maximum"} <= set(props["confidence"])


def test_haiku_is_sent_the_production_schema_as_anyof_branches_without_bounds(production_schema):
    schema, result = _production_sorter(HAIKU)
    assert result["doc_type"] == "contract" and result["confidence"] == 0.97
    assert schema == vh.anthropic_schema(production_schema)[0]
    assert not list(_type_lists(schema))
    assert not _keywords(schema) & set(vh.ANTHROPIC_UNSUPPORTED_KEYWORDS)
    want = production_schema["properties"]["contract_subtype"]
    subtype = schema["properties"]["contract_subtype"]
    assert subtype["anyOf"] == [{"type": "string", "enum": want["enum"]}, {"type": "null"}]
    assert subtype["description"] == want["description"]
    assert schema["properties"]["doc_subclass"]["anyOf"] == [{"type": "string"}, {"type": "null"}]
    assert "(minimum 0.0, maximum 1.0)" in schema["properties"]["confidence"]["description"]
    for key in ("type", "required", "additionalProperties", "title"):
        assert schema.get(key) == production_schema.get(key)
    assert list(schema["properties"]) == list(production_schema["properties"])


def test_qwen_keeps_the_production_schema_byte_for_byte(production_schema):
    schema, _ = _production_sorter(QWEN)
    assert json.dumps(schema, sort_keys=True) == json.dumps(production_schema, sort_keys=True)
    out_of_range, _ = _production_sorter(QWEN, {**REPLY, "confidence": 1.4})
    assert out_of_range == production_schema  # no client-side bound check off Anthropic


@pytest.mark.parametrize("confidence, fails", [(0.0, False), (1.0, False), (0.73, False), (1.2, True),
                                               (-0.1, True), (95, True)])
def test_a_haiku_reply_outside_the_dropped_bounds_fails_like_an_unreadable_reply(confidence, fails):
    _, result = _production_sorter(HAIKU, {**REPLY, "confidence": confidence})
    if fails:
        assert result["doc_type"] != "contract" or result.get("confidence") != confidence
    else:
        assert result["doc_type"] == "contract" and result["confidence"] == confidence


def test_the_dropped_bounds_are_checked_and_nested_bounds_stay_nested(production_schema):
    _, dropped = vh.anthropic_schema(production_schema)
    assert dropped == {("confidence",): {"minimum": 0.0, "maximum": 1.0}}
    assert vh.anthropic_limit_violations({"confidence": None}, dropped) == []
    schema, nested = vh.anthropic_schema({
        "type": "object",
        "properties": {"kind": {"type": ["string", "null"], "enum": ["a", "b", None]},
                       "tags": {"type": "array", "items": {"type": "string", "maxLength": 5}}},
    })
    assert schema["properties"]["kind"]["anyOf"] == [{"type": "string", "enum": ["a", "b"]}, {"type": "null"}]
    assert ("tags",) not in nested and len(nested) == 1
    assert vh.anthropic_limit_violations({"tags": ["much too long"]}, nested) == []


def test_hf063_wraps_the_structured_call_the_production_sorter_inherits():
    from agents.sorter import SorterAgent
    from langchain_agents.base_agent import BaseAgent

    fix = next(f for f in vh.HOTFIXES if f.id == "HF-063")
    assert (fix.module, fix.attr) == ("langchain_agents.base_agent", "BaseAgent._call_structured")
    assert issubclass(SorterAgent, BaseAgent)
    assert all("_call_structured" not in vars(cls) for cls in SorterAgent.__mro__ if cls is not BaseAgent)
