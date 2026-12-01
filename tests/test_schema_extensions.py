"""Sandbox schema extensions: one declaration reaches labels, registry, extraction and the release.

Merger ``agreement_date`` is applied here through hotfixes ahead of the vendored schemas
(``docs/gold-labels/MERGER_AGREEMENT_DATE_SPEC.md``). Scoring is covered in
``tests/test_scoring_hotfixes_shf025.py``. Network-free; no LLM calls.
"""
from __future__ import annotations

import copy
import importlib.util
import json
from pathlib import Path

import pytest

from mailroom_sandbox import runtime, schema_extensions
from mailroom_sandbox import subclass_extraction as sx
from mailroom_sandbox import subclass_fields as sf
from mailroom_sandbox import vendor_hotfixes as vh

ROOT = Path(__file__).resolve().parents[1]
SUBCLASSES = ("all_cash", "all_stock", "mixed_cash_stock", "mixed_cash_stock_election", "other")


def _load(path: Path, name: str):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture(scope="module")
def schemas():
    runtime.activate(load_env_file=False)
    from langchain_agents import specialist_agents as sa

    return sa.SPECIALIST_SCHEMAS


@pytest.fixture(scope="module")
def lists():
    return sf.load_field_lists()


@pytest.fixture
def switch_off():
    sx.deactivate()
    yield
    sx.deactivate()


def test_the_extension_is_what_the_vendored_schemas_lack(schemas):
    """An extension the pinned pipeline model or Dojo already carries must be retired, not kept."""
    runtime.activate(load_env_file=False)
    from llm_dojo_scoring.schemas.maud_schema import MergerAgreementExtraction as dojo
    from schemas.documents import MergerAgreementExtraction as pipeline

    assert schema_extensions.field_types("merger_agreement") == {"agreement_date": "date"}
    for ext in schema_extensions.extension_fields("merger_agreement"):
        assert ext.name not in dojo.field_types and ext.name not in pipeline.model_fields
        assert ext.name not in schemas["merger_agreement"]["properties"]
        assert ext.after in pipeline.model_fields


def test_the_registry_lists_the_extension_on_every_merger_subclass():
    registry = json.loads((ROOT / "config" / "extraction" / "subclass_schemas.json").read_text(encoding="utf-8"))
    merger = registry["classes"]["merger_agreement"]
    assert "agreement_date" not in merger["output_schema_fields"]
    assert set(merger["subclasses"]) == set(SUBCLASSES)
    for sub, entry in merger["subclasses"].items():
        field = entry["fields"]["agreement_date"]
        assert (field["dojo_status"], field["type"], field["after"], field["in_output_schema"]) == (
            schema_extensions.STATUS, "date", "signatories", False), sub
        assert field["guide"].startswith("date: The date the merger agreement itself is dated")
    assert not [p for p in registry["problems"] if p["field"] == "agreement_date"]
    assert merger["fields"]["agreement_date"]["labeled_by_set"]["heldout"] == 0


def test_the_field_lists_add_it_for_every_merger_subclass_and_nowhere_else(lists):
    for sub in SUBCLASSES:
        entry = lists["classes"]["merger_agreement"][sub]
        assert entry["add"] == {"agreement_date": {"type": "date", "after": "signatories"}}, sub
        assert "Never the Effective Date" in entry["guide"]["agreement_date"]
    others = {cls: subs for cls, subs in lists["classes"].items() if cls != "merger_agreement"}
    assert not [1 for subs in others.values() for e in subs.values() if e["add"]]


def test_an_unlabeled_subclass_still_gets_the_extension():
    """The add is a schema decision: it does not wait for a subclass to have labels."""
    fields = {"agreement_date": {"dojo_status": schema_extensions.STATUS, "type": "date", "after": "signatories",
                                 "labeled_by_set": {"dev": 0, "calibration": 0, "pool": 0, "heldout": 0}},
              "side_letter": {"dojo_status": "absent_from_dojo", "type": None,
                              "labeled_by_set": {"dev": 5, "calibration": 0, "pool": 0, "heldout": 0}}}
    assert sf._subclass_lists(fields, {"signatories"})["add"] == {
        "agreement_date": {"type": "date", "after": "signatories"}}


@pytest.mark.parametrize("guide", [False, True])
def test_a_confident_subclass_is_asked_for_it_after_signatories_with_its_definition(schemas, lists, guide):
    schema, reason = sx.choose_schema("merger_agreement", "all_cash", 0.99, schemas["merger_agreement"], lists,
                                      low=0.5, guide=guide)
    assert reason == "subclass"
    names = list(schema["properties"])
    assert names[names.index("signatories") + 1:][:2] == ["agreement_date", "effective_date"]
    prop = schema["properties"]["agreement_date"]
    assert prop["type"] == ["string", "null"]
    assert prop["description"] == lists["classes"]["merger_agreement"]["all_cash"]["guide"]["agreement_date"]
    assert "YYYY-MM-DD" in prop["description"] and "dated as of" in prop["description"]
    assert "agreement_date" in schema["required"]
    assert "agreement_date" not in schemas["merger_agreement"]["properties"]  # the vendored schema is not mutated


@pytest.mark.parametrize(("sub", "confidence", "reason"), [
    ("other", 0.99, "fallback:unknown"), ("", 0.99, "fallback:unknown"), ("all_cash", 0.01, "fallback:low_confidence")])
def test_a_fallback_extraction_keeps_the_vendored_class_schema_and_is_not_asked(schemas, lists, sub, confidence, reason):
    """The documented limit: SHF-025 leaves such an extraction's agreement_date unscored."""
    schema, why = sx.choose_schema("merger_agreement", sub, confidence, schemas["merger_agreement"], lists,
                                   low=0.5, guide=True)
    assert why == reason and schema is schemas["merger_agreement"]
    assert "agreement_date" not in schema["properties"]


def test_the_added_field_reaches_the_stored_extraction_and_passes_the_vendored_guard(monkeypatch, schemas, lists,
                                                                                    switch_off):
    """HF-023 sends the field; the vendored model neither strips nor rejects the extra key."""
    import graph.build_graph as bg
    from langchain_agents import base_agent as lc_base
    from observability.scores import validate_extraction

    assert vh.apply_hotfixes()["HF-023"] == "applied"
    sent: list[dict] = []

    def stub(self, user_message, json_schema, *args, **kwargs):
        sent.append(json_schema)
        return {"acquirer": "Alpha Corp", "agreement_date": "2020-01-01", "confidence": 0.9}

    monkeypatch.setattr(lc_base.BaseAgent, "_call_structured", stub)
    sx.activate(lists, sha256=sf.field_lists_sha256(), guide=False)

    def extract(sub, confidence=0.99):
        handoff = bg._build_handoff_context({"doc_id": "d1", "doc_type": "merger_agreement", "doc_subclass": sub,
                                             "classification_confidence": confidence})
        return bg._extract_merger_agreement("AGREEMENT AND PLAN OF MERGER dated as of January 1, 2020.", [], handoff)

    out = extract("all_cash")
    assert "agreement_date" in sent[-1]["properties"]
    assert out["agreement_date"] == "2020-01-01"
    assert validate_extraction("merger_agreement", out) == {"parse_error": False, "schema_valid": True}
    monkeypatch.setattr(lc_base.BaseAgent, "_call_structured",
                        lambda self, user_message, json_schema, *a, **k: sent.append(json_schema) or {"confidence": 0.9})
    assert extract("all_cash")["agreement_date"] is None  # asked and not found: the key is still written
    fallback = extract("other")
    assert sent[-1] is schemas["merger_agreement"] and "agreement_date" not in fallback


def test_the_judge_field_list_names_the_added_field(monkeypatch, lists, schemas):
    from mailroom_sandbox.job import call_guard

    scope: dict = {}
    monkeypatch.setattr(call_guard, "scope", lambda: scope)
    schema, _ = sx.choose_schema("merger_agreement", "all_cash", 0.99, schemas["merger_agreement"], lists,
                                 low=0.5, guide=False)
    sx._record_review(schemas["merger_agreement"], schema)
    assert "  - agreement_date: str | None" in sx.review_field_list("  - acquirer: str | None")
    assert scope["subclass_schema"]["add"]["agreement_date"]["description"].startswith(
        "date: The date the merger agreement")


def test_schema_adherence_does_not_call_the_requested_field_an_extra_key():
    from mailroom_sandbox.eval.schema_adherence import assess_extraction_payload, schema_keys_for

    assert "agreement_date" in schema_keys_for("merger_agreement")
    out = assess_extraction_payload({"acquirer": "Alpha Corp", "agreement_date": "2020-01-01"}, "merger_agreement")
    assert out["extra_schema_keys"] == [] and out["schema_valid"] is True


def test_the_stager_checks_it_as_a_date():
    stager = _load(ROOT / "scripts" / "stage_label_overlay.py", "_stager_for_extension_test")
    types = stager._field_types()
    assert types["merger_agreement"]["agreement_date"] == "date"
    assert types["contract"]["agreement_date"] == "date"  # the vendored contract field keeps its own type


def test_the_schema_guide_keeps_effective_date_apart_from_the_signing_date():
    from mailroom_sandbox.schema_guide import GUIDE_DESCRIPTIONS

    assert "agreement_date" not in GUIDE_DESCRIPTIONS["merger_agreement"]  # not a vendored property to rewrite
    assert "never the date the agreement is dated, made or signed" in GUIDE_DESCRIPTIONS["merger_agreement"]["effective_date"]


def test_an_add_without_guide_text_or_anchor_is_appended_bare(schemas, lists):
    synthetic = copy.deepcopy(lists)
    synthetic["classes"]["merger_agreement"]["all_cash"]["add"] = {"side_letter": {"type": "name", "after": "nowhere"}}
    schema, _ = sx.choose_schema("merger_agreement", "all_cash", 0.99, schemas["merger_agreement"], synthetic,
                                 low=0.5, guide=False)
    assert list(schema["properties"])[-1] == "side_letter"
    assert schema["properties"]["side_letter"] == {"type": ["string", "null"]}


# --- the per-row request record SHF-025 reads ----------------------------------------------------

def _record(monkeypatch, state):
    from mailroom_sandbox.job import call_guard

    scope: dict = {"subclass_schema": {"stale": True}, "schema_extensions_requested": ["stale"]}
    monkeypatch.setattr(call_guard, "scope", lambda: scope)
    sx.record_choice(state)
    return scope


def test_the_extraction_set_up_records_which_extension_fields_it_asked_for(monkeypatch, lists, switch_off):
    from mailroom_sandbox import scoring_hotfixes as sh

    sx.activate(lists, sha256=sf.field_lists_sha256(), guide=False)
    base = {"doc_id": "d1", "doc_type": "merger_agreement", "doc_subclass": "all_cash"}
    asked = _record(monkeypatch, {**base, "classification_confidence": 0.99})
    assert asked[sh.EXTENSIONS_REQUESTED] == ["agreement_date"]
    for state in ({**base, "classification_confidence": 0.01}, {**base, "doc_subclass": "other",
                                                                "classification_confidence": 0.99}):
        assert _record(monkeypatch, state)[sh.EXTENSIONS_REQUESTED] == []  # a fallback: recorded as not asked
    # a class without extensions, or the switch off, leaves no record (the scorer then infers, as before)
    other = _record(monkeypatch, {"doc_id": "d1", "doc_type": "contract", "contract_subtype": "license",
                                  "classification_confidence": 0.99})
    assert sh.EXTENSIONS_REQUESTED not in other
    sx.deactivate()
    assert sh.EXTENSIONS_REQUESTED not in _record(monkeypatch, {**base, "classification_confidence": 0.99})


@pytest.mark.parametrize("requested", [["agreement_date"], []])
def test_the_record_reaches_the_stored_pipeline_result(monkeypatch, requested):
    from mailroom_sandbox import scoring_hotfixes as sh
    from mailroom_sandbox.eval import runners
    from mailroom_sandbox.job import call_guard

    def once(row, **kwargs):
        call_guard.scope()[sh.EXTENSIONS_REQUESTED] = list(requested)
        return {"doc_type": "merger_agreement", "stage": "archived", "extracted_data": {}}

    monkeypatch.setattr(runners, "_run_pipeline_doc_once", once)
    result = runners._run_pipeline_doc({"id": "DOC-1"}, mock=True)
    assert result[sh.EXTENSIONS_REQUESTED] == requested
