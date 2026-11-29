"""SHF-022: subsidiary jurisdictions are a set of distinct names.

A repeated jurisdiction is not an extra false positive. Network-free; no LLM calls.
"""
from __future__ import annotations

import os

from mailroom_sandbox import scoring_hotfixes as sh
from mailroom_sandbox.eval.scoring import score_extraction_row


def test_shf021_is_registered_current_and_extraction_scoped():
    fix = next(f for f in sh.HOTFIXES if f.id == "SHF-022")
    assert sh.status(refresh=True)["SHF-022"] == "current"
    assert "SHF-022" in sh.EXTRACTION_FIXES
    described = next(f for f in sh.describe()["fixes"] if f["id"] == "SHF-022")
    assert {t["target"] for t in described["targets"]} == {t for t, _ in fix.targets}


def test_repeated_jurisdictions_are_not_extra_false_positives():
    expected = {
        "entity_name": "Farmers Capital Bank Corp",
        "subsidiary_jurisdictions": ["Kentucky", "Delaware", "Indiana"],
    }
    predicted = {
        "entity_name": "Farmers Capital Bank Corp",
        "subsidiary_jurisdictions": ["Kentucky", "Kentucky", "Delaware", "Delaware", "Indiana"],
    }
    out = score_extraction_row(
        "corporate_record", predicted, expected, expected_subclass="subsidiary_list", field_scores=True)
    assert out["subclass_unscored"]["subsidiary_jurisdictions"] == "distinct_jurisdictions"
    assert out["field_scores"]["subsidiary_jurisdictions"] == 1.0
    assert out["raw_dojo"]["field_scores"]["subsidiary_jurisdictions"] < 1.0
    assert "SHF-022" in out["scoring_hotfixes"]


def test_a_case_variant_keeps_the_gold_spelling():
    expected = {"subsidiary_jurisdictions": ["Delaware", "Kentucky"]}
    predicted = {"subsidiary_jurisdictions": ["delaware", "Delaware", "kentucky"]}
    folded_expected, folded_predicted, changed = sh.fold_distinct_jurisdictions(expected, predicted)
    assert changed is True
    assert folded_expected["subsidiary_jurisdictions"] == ["Delaware", "Kentucky"]
    assert folded_predicted["subsidiary_jurisdictions"] == ["Delaware", "Kentucky"]
    out = score_extraction_row(
        "corporate_record", predicted, expected, expected_subclass="subsidiary_list", field_scores=True)
    assert out["field_scores"]["subsidiary_jurisdictions"] == 1.0


def test_a_different_jurisdiction_is_still_wrong():
    expected = {"subsidiary_jurisdictions": ["Kentucky", "Delaware"]}
    complete = {"subsidiary_jurisdictions": ["Kentucky", "Kentucky", "Delaware"]}
    extra = {"subsidiary_jurisdictions": ["Kentucky", "Kentucky", "Delaware", "Ohio"]}
    ok = score_extraction_row(
        "corporate_record", complete, expected, expected_subclass="subsidiary_list", field_scores=True)
    bad = score_extraction_row(
        "corporate_record", extra, expected, expected_subclass="subsidiary_list", field_scores=True)
    assert ok["field_scores"]["subsidiary_jurisdictions"] == 1.0
    assert bad["field_scores"]["subsidiary_jurisdictions"] < ok["field_scores"]["subsidiary_jurisdictions"]


def test_hotfix_check_imports_under_a_sink_none_run(monkeypatch):
    from mailroom_sandbox.job.preflight import _hotfix_check
    from mailroom_sandbox.job.spec import load_run_spec
    from mailroom_sandbox.paths import repo_root

    monkeypatch.setenv("OBSERVABILITY_PROVIDER", "langfuse")
    monkeypatch.delenv("LANGFUSE_TRACING_ENABLED", raising=False)
    seen: dict[str, str | None] = {}

    def fake_apply():
        seen["provider"] = os.environ.get("OBSERVABILITY_PROVIDER")
        seen["tracing"] = os.environ.get("LANGFUSE_TRACING_ENABLED")
        return {"HF-001": "applied"}

    monkeypatch.setattr("mailroom_sandbox.vendor_hotfixes.apply_hotfixes", fake_apply)
    spec = load_run_spec(repo_root() / "config/runs/production/slice-0100.yaml")
    assert spec.trace.sink == "none"
    assert _hotfix_check(spec)["ok"] is True
    assert seen == {"provider": "none", "tracing": "false"}
    assert os.environ["OBSERVABILITY_PROVIDER"] == "langfuse"
    assert "LANGFUSE_TRACING_ENABLED" not in os.environ
