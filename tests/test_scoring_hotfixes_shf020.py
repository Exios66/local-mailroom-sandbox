"""SHF-020: a merger with subclass entity labels keeps that schema score as the headline.

MAUD accuracy stays beside it. A row whose only gold is MAUD questions still uses the MAUD
headline. Network-free; no LLM calls.
"""
from __future__ import annotations

import json

from mailroom_sandbox import scoring_hotfixes as sh
from mailroom_sandbox.eval.scoring import score_extraction_row
from mailroom_sandbox.job.gate_causes import extraction_miss

MAUD = json.dumps({"No-Shop": {"answer": "Yes", "valid_classes": ["No", "Yes"]}})


def test_shf020_is_registered_current_and_extraction_scoped():
    fix = next(f for f in sh.HOTFIXES if f.id == "SHF-020")
    assert sh.status(refresh=True)["SHF-020"] == "current"
    assert "SHF-020" in sh.EXTRACTION_FIXES
    described = next(f for f in sh.describe()["fixes"] if f["id"] == "SHF-020")
    assert {t["target"] for t in described["targets"]} == {t for t, _ in fix.targets}


def test_a_labelled_subclass_keeps_the_schema_score_and_records_maud():
    expected = {
        "document_name": "Agreement and Plan of Merger",
        "parties": ["Parent Co", "Target Co"],
        "acquirer": "Parent Co",
        "target": "Target Co",
        "maud_clause_labels": MAUD,
    }
    predicted = {
        **{k: v for k, v in expected.items() if k != "maud_clause_labels"},
        "maud_clauses": ["No-Shop: No"],
        "exchange_ratio": "1.5",  # all_cash does not request this
    }
    out = score_extraction_row(
        "merger_agreement", predicted, expected, expected_subclass="all_cash")
    assert out["merger_schema_headline"] is True
    assert out["scoring_method"].endswith("+merger_schema")
    assert out["overall_extraction_score"] == out["suite_overall_extraction_score"]
    assert out["maud_accuracy"] == 0.0
    assert out["overall_extraction_score"] != out["maud_accuracy"]
    assert out["raw_dojo"]["overall_extraction_score"] == out["raw_dojo"]["maud_accuracy"]
    assert "SHF-020" in out["scoring_hotfixes"]
    assert "overall_extraction_score" in out["scoring_hotfixes_changed"]
    assert out["subclass_unscored"]["exchange_ratio"] == "not_in_subclass_schema"
    # The wrong MAUD answer counts once, in maud_accuracy, not again as a schema field.
    assert out["subclass_unscored"]["maud_clauses"] == "scored_as_maud_accuracy"
    assert out["overall_extraction_score"] == 1.0


def test_the_gate_counts_and_diagnoses_the_same_truth_the_headline_scores():
    from mailroom_sandbox.job import gate

    row = {"expected_doc_class": "merger_agreement", "expected_subclass": "all_cash",
           "expected_fields": {"document_name": "Agreement and Plan of Merger", "target": "Target Co",
                               "maud_clause_labels": MAUD}}
    assert gate.labelled_count(row, "merger_agreement") == 2  # entity labels, MAUD excluded
    right = {"extracted_data": {"document_name": "Agreement and Plan of Merger", "target": "Target Co",
                                "maud_clauses": ["No-Shop: No"]}}
    from mailroom_sandbox.job.gate_causes import _field_scores

    # The diagnosis compares the schema fields the headline scored; MAUD is never the lowest field.
    assert _field_scores(row, right) == {"document_name": 1.0, "target": 1.0}
    assert extraction_miss(row, right) != "maud_wrong"


def test_maud_accuracy_reads_the_maud_answers_the_schema_pair_leaves_out():
    expected = {"document_name": "Agreement and Plan of Merger", "maud_clause_labels": MAUD}
    predicted = {"document_name": "Agreement and Plan of Merger", "maud_clauses": ["No-Shop: Yes"]}
    out = score_extraction_row(
        "merger_agreement", predicted, expected, expected_subclass="all_cash")
    assert out["scoring_method"].endswith("+merger_schema")
    assert out["maud_accuracy"] == 1.0  # the right answer, though not a schema field
    assert out["raw_dojo"]["maud_accuracy"] == 1.0


def test_maud_only_gold_still_uses_the_maud_headline():
    expected = {"maud_clause_labels": MAUD}
    predicted = {"maud_clauses": ["No-Shop: Yes"], "document_name": "Agreement and Plan of Merger"}
    out = score_extraction_row(
        "merger_agreement", predicted, expected, expected_subclass="all_cash")
    assert "merger_schema_headline" not in out
    assert out["scoring_method"].endswith("+maud")
    assert out["overall_extraction_score"] == out["maud_accuracy"] == 1.0


def test_a_stale_fix_leaves_the_maud_headline(monkeypatch):
    expected = {"document_name": "Agreement and Plan of Merger", "maud_clause_labels": MAUD}
    predicted = {"document_name": "Agreement and Plan of Merger", "maud_clauses": ["No-Shop: No"]}
    fix = next(f for f in sh.HOTFIXES if f.id == "SHF-020")
    stale = sh.ScoringHotfix(fix.id, fix.layer, tuple((t, "0" * 64) for t, _ in fix.targets),
                             fix.upstream, fix.summary)
    monkeypatch.setattr(sh, "HOTFIXES", tuple(stale if f.id == fix.id else f for f in sh.HOTFIXES))
    monkeypatch.setattr(sh, "_STATUS", {})
    out = score_extraction_row(
        "merger_agreement", predicted, expected, expected_subclass="all_cash")
    assert "merger_schema_headline" not in out
    assert out["overall_extraction_score"] == out["maud_accuracy"]
    monkeypatch.setattr(sh, "_STATUS", {})


def test_the_gate_diagnoses_a_schema_miss_on_the_field_and_maud_only_gold_as_maud():
    labelled = {
        "id": "DOC-schema",
        "expected_doc_class": "merger_agreement",
        "expected_subclass": "all_cash",
        "expected_fields": {"document_name": "Agreement and Plan of Merger", "maud_clause_labels": MAUD},
    }
    missing = {"extracted_data": {"document_name": None, "maud_clauses": ["No-Shop: No"]}}
    assert extraction_miss(labelled, missing) == "missing_field"
    maud_only = {
        "id": "DOC-maud",
        "expected_doc_class": "merger_agreement",
        "expected_subclass": "all_cash",
        "expected_fields": {"maud_clause_labels": MAUD},
    }
    assert extraction_miss(maud_only, missing) == "maud_wrong"


def test_a_schema_labelled_merger_is_not_unit_scored_anywhere():
    from mailroom_sandbox.job import gate

    schema = {"expected_fields": {"document_name": "Agreement and Plan of Merger", "maud_clause_labels": MAUD}}
    maud_only = {"expected_fields": {"maud_clause_labels": MAUD}}
    assert gate.unit_scored(schema, "merger_agreement") is False  # the cause path names its lowest field
    assert gate.unit_scored(maud_only, "merger_agreement") is True
    assert gate.unit_scored(schema, "correspondence") is False
