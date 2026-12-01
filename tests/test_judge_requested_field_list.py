"""HF-042: the completeness judge expects exactly the fields the specialist was asked for.

The vendored judge lists every content field of the class's Pydantic model. Insurance
``cms_source_table`` is in that model (the pipeline derives it from the sorter subclass) but never
in the specialist's request schema, so the judge expected a field no extraction can supply.
Network-free; no LLM calls.
"""
from __future__ import annotations

import re

import pytest

from mailroom_sandbox import vendor_hotfixes as vh

CLASSES = ("contract", "merger_agreement", "corporate_record", "correspondence", "insurance_claim")
_LINE = re.compile(r"^  - ([A-Za-z0-9_]+):")


def _listed(doc_type: str) -> list[str]:
    vh.apply_hotfixes()
    from agents.judge import CompletenessJudge

    return [m.group(1) for line in CompletenessJudge._field_list(doc_type).split("\n") if (m := _LINE.match(line))]


def _requested(doc_type: str) -> set[str]:
    from agents.judge import _is_content_field
    from langchain_agents.specialist_agents import get_extraction_schema

    return {n for n in (get_extraction_schema(doc_type).get("properties") or {}) if _is_content_field(n)}


def test_hf042_is_registered_and_applied():
    fix = next(f for f in vh.HOTFIXES if f.id == "HF-042")
    assert fix.module == "agents.judge"
    assert vh.apply_hotfixes()["HF-042"] == "applied"


def test_the_insurance_judge_no_longer_expects_the_derived_cms_table():
    listed = _listed("insurance_claim")
    assert "cms_source_table" not in listed
    assert "claim_number" in listed and "claim_checklist" in listed


@pytest.mark.parametrize("doc_type", CLASSES)
def test_the_judge_field_list_is_the_specialist_request(doc_type):
    assert set(_listed(doc_type)) == _requested(doc_type)


def test_a_field_the_subclass_schema_adds_stays_listed(monkeypatch):
    """HF-024's added fields (from the document's review scope) are requested, so they stay."""
    from mailroom_sandbox import subclass_extraction as sx

    monkeypatch.setattr(sx, "_review", lambda: {"drop": [], "add": {"cms_source_table": {"type": ["string", "null"]}}})
    assert "cms_source_table" in _listed("insurance_claim")


# --- a sandbox schema extension is expected exactly when the request record lists it ------------

def _merger_scope(monkeypatch, subclass: str, confidence: float) -> dict:
    """The call-guard scope the extraction set-up leaves: HF-024's review and SHF-025's request record."""
    from mailroom_sandbox import runtime
    from mailroom_sandbox import subclass_extraction as sx
    from mailroom_sandbox import subclass_fields as sf
    from mailroom_sandbox.job import call_guard

    runtime.activate(load_env_file=False)
    from langchain_agents.specialist_agents import SPECIALIST_SCHEMAS

    scope: dict = {}
    monkeypatch.setattr(call_guard, "scope", lambda: scope)
    base = SPECIALIST_SCHEMAS["merger_agreement"]
    schema, _ = sx.choose_schema("merger_agreement", subclass, confidence, base, sf.load_field_lists(),
                                 low=0.5, guide=False)
    if schema is not base:
        sx._record_review(base, schema)
    sx._record_extensions("merger_agreement", schema)
    return scope


def test_the_merger_judge_expects_agreement_date_only_when_it_was_requested(monkeypatch):
    from mailroom_sandbox.schema_extensions import RECORD_KEY

    asked = _merger_scope(monkeypatch, "all_cash", 0.99)
    assert asked[RECORD_KEY] == ["agreement_date"]
    assert "agreement_date" in _listed("merger_agreement")
    fallback = _merger_scope(monkeypatch, "other", 0.99)
    assert fallback[RECORD_KEY] == []
    assert "agreement_date" not in _listed("merger_agreement")


def test_the_request_record_decides_over_a_stale_review_add(monkeypatch):
    """A review that lists the extension while the record says it was not asked: not expected."""
    from mailroom_sandbox.schema_extensions import RECORD_KEY

    scope = _merger_scope(monkeypatch, "all_cash", 0.99)
    scope[RECORD_KEY] = []
    assert "agreement_date" in scope["subclass_schema"]["add"]
    assert "agreement_date" not in _listed("merger_agreement")
