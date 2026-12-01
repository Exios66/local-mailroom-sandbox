"""HF-047, HF-048 and HF-049: cost-audit switches, each off unless a run's confidence block sets it.

HF-047 names a schema-rejected corporate reply's violations in its retry; HF-048 does not resend a
judge request whose reply was cut at its output cap with the same cap; HF-049 (opt-in, unmeasured)
parks an extraction under its archive floor once its confidence re-read is spent.
"""

from __future__ import annotations

import pytest
from _arbiter_harness import activate_profile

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
