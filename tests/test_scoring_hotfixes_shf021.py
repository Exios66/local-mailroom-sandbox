"""SHF-021: a contract labelled on its entity schema keeps that score as the headline.

CUAD presence F1, precision and recall stay beside it, read from the unscoped prediction; the
raw side keeps the CUAD headline; a CUAD-only row still uses CUAD F1. Network-free; no LLM calls.
"""
from __future__ import annotations

from mailroom_sandbox import scoring_hotfixes as sh
from mailroom_sandbox.eval.scoring import score_extraction_row
from mailroom_sandbox.job import gate
from mailroom_sandbox.job.gate_causes import _field_scores, extraction_miss

CUAD = {"Governing Law": [{"start": 3, "text": "governed by the laws of Delaware"}],
        "Anti-Assignment": [{"start": 9, "text": "may not assign"}],
        "Parties": []}
ENTITIES = {"governing_law": "Delaware", "parties": ["Acme Corp", "Beta LLC"]}


def _labelled():
    expected = {**ENTITIES, "cuad_family": "license", "cuad_clause_labels": CUAD,
                "cuad_clauses": ["Governing Law", "Anti-Assignment"]}
    predicted = {**ENTITIES, "cuad_family": "service", "cuad_clauses": ["Governing Law"]}
    return expected, predicted


def test_shf021_is_registered_current_and_extraction_scoped():
    fix = next(f for f in sh.HOTFIXES if f.id == "SHF-021")
    assert sh.status(refresh=True)["SHF-021"] == "current"
    assert "SHF-021" in sh.EXTRACTION_FIXES
    described = next(f for f in sh.describe()["fixes"] if f["id"] == "SHF-021")
    assert {t["target"] for t in described["targets"]} == {t for t, _ in fix.targets}


def test_an_entity_labelled_contract_keeps_the_schema_score_with_cuad_beside_it():
    expected, predicted = _labelled()
    out = score_extraction_row("contract", predicted, expected, field_scores=True)
    assert out["contract_schema_headline"] is True
    assert out["scoring_method"].endswith("+contract_schema")
    assert out["overall_extraction_score"] == out["suite_overall_extraction_score"] == 1.0
    assert set(out["field_scores"]) == set(ENTITIES)  # neither CUAD field nor the family is scored again
    assert out["subclass_unscored"]["cuad_clauses"] == "scored_as_cuad_f1"
    assert out["subclass_unscored"]["cuad_family"] == "follows_subclass"
    # CUAD reads the unscoped prediction, so it equals the raw side's CUAD headline
    assert out["cuad_presence_recall"] == 0.5  # Governing Law found, Anti-Assignment missed
    assert out["cuad_presence_f1"] == out["raw_dojo"]["overall_extraction_score"]
    assert out["raw_dojo"]["overall_extraction_score"] == out["raw_dojo"]["cuad_presence_f1"]
    assert "overall_extraction_score" in out["scoring_hotfixes_changed"]


def test_cuad_only_gold_still_uses_the_cuad_headline():
    out = score_extraction_row("contract", {"cuad_clauses": ["Governing Law"]},
                               {"cuad_family": "license", "cuad_clause_labels": CUAD})
    assert "contract_schema_headline" not in out
    assert out["scoring_method"].endswith("+cuad")
    assert out["overall_extraction_score"] == out["cuad_presence_f1"]


def test_an_entity_labelled_row_with_an_empty_cuad_map_is_marked_unlabeled():
    expected, predicted = _labelled()
    expected["cuad_clause_labels"] = "{}"  # the map names no category, stored as rows store it
    out = score_extraction_row("contract", predicted, expected)
    assert out["contract_schema_headline"] is True
    assert out["cuad_unlabeled"] is True
    assert "cuad_presence_f1" not in out
    expected["cuad_clause_labels"] = {}
    parsed = score_extraction_row("contract", predicted, expected)
    assert parsed["cuad_unlabeled"] is True
    del expected["cuad_clause_labels"]
    missing = score_extraction_row("contract", predicted, expected)
    assert "cuad_unlabeled" not in missing


def test_a_stale_fix_leaves_the_cuad_headline(monkeypatch):
    fix = next(f for f in sh.HOTFIXES if f.id == "SHF-021")
    stale = sh.ScoringHotfix(fix.id, fix.layer, tuple((t, "0" * 64) for t, _ in fix.targets),
                             fix.upstream, fix.summary)
    monkeypatch.setattr(sh, "HOTFIXES", tuple(stale if f.id == fix.id else f for f in sh.HOTFIXES))
    monkeypatch.setattr(sh, "_STATUS", {})
    expected, predicted = _labelled()
    out = score_extraction_row("contract", predicted, expected)
    assert "contract_schema_headline" not in out
    assert out["overall_extraction_score"] == out["cuad_presence_f1"]
    monkeypatch.setattr(sh, "_STATUS", {})


def test_the_gate_counts_and_diagnoses_the_same_truth_the_headline_scores():
    expected, _ = _labelled()
    row = {"expected_doc_class": "contract", "expected_subclass": "license", "expected_fields": expected}
    assert gate.unit_scored(row, "contract") is False
    assert gate.labelled_count(row, "contract") == len(ENTITIES)  # entity labels, CUAD excluded
    wrong = {"extracted_data": {"governing_law": "New York", "parties": ENTITIES["parties"],
                                "cuad_clauses": []}}
    assert set(_field_scores(row, wrong)) == set(ENTITIES)
    assert extraction_miss(row, wrong) == "wrong_value"  # on governing_law, not cuad_missed
    cuad_only = {"expected_doc_class": "contract", "expected_fields": {"cuad_clause_labels": CUAD}}
    assert gate.unit_scored(cuad_only, "contract") is True
    assert extraction_miss(cuad_only, wrong) == "cuad_missed"
