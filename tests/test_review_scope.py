"""Field-level review scope and review minutes (HF-061 readout). Network-free."""
from __future__ import annotations

import pytest

from mailroom_sandbox import review_scope as rs

COST = rs.load_review_cost()


def _reviewed(**pred):
    base = {"stage": "review", "doc_type": "contract", "judge_verdict": "partial",
            "review_causes": ["judge_partial"], "judge_flagged_fields": ["parties", "term_length"]}
    return {**base, **pred}


def test_partial_with_one_to_k_flags_and_a_settled_class_is_a_field_check():
    assert rs.review_scope(_reviewed()) == ("fields", ["parties", "term_length"])


@pytest.mark.parametrize("change", [
    {"judge_verdict": "incomplete"},
    {"judge_flagged_fields": []},
    {"judge_flagged_fields": ["parties", "term_length", "governing_law", "payment_terms"]},
    {"review_causes": ["judge_partial", "classification_arbiter_escalated"]},
    {"error": "boom"},
    {"judge_flagged_fields": None},
])
def test_document_scope_for_incomplete_empty_or_long_lists_class_doubt_and_errors(change):
    pred = _reviewed(**change)
    if change.get("judge_flagged_fields", 0) is None:
        pred.pop("judge_flagged_fields")
    assert rs.review_scope(pred, max_fields=3) == ("document", [])


def test_archived_documents_cost_nothing():
    assert rs.review_scope({"stage": "archived", "judge_flagged_fields": ["parties"]}) == ("archive", [])
    assert rs.review_minutes("archive", chars=50_000, schema_fields=12, flagged=0, cost=COST) == 0


def test_minutes_follow_the_yaml():
    assert rs.review_minutes("document", chars=15_000, schema_fields=12, flagged=0, cost=COST) == 25
    assert rs.review_minutes("fields", chars=15_000, schema_fields=12, flagged=2, cost=COST) == 4
    assert rs.review_minutes("document", chars=900_000, schema_fields=0, flagged=0, cost=COST) == 33


def test_sensitivity_scales_reading_and_per_field_only():
    assert rs.review_minutes("document", chars=15_000, schema_fields=12, flagged=0, cost=COST, factor=2) == 47
    assert rs.review_minutes("fields", chars=15_000, schema_fields=12, flagged=2, cost=COST, factor=2) == 7


def test_cost_file_is_hashed_and_class_doubt_causes_are_the_classification_tokens():
    assert len(COST["sha256"]) == 64
    assert rs.CLASS_DOUBT_CAUSES == {"classification_arbiter_escalated", "reviewer_low_confidence",
                                     "reviewer_disagreement", "reviewer_ineligible_label",
                                     "sorter_low_confidence", "class_conflict"}


def test_schema_field_count_follows_the_subclass_lists():
    full = rs.schema_field_count("contract", None)
    affiliate = rs.schema_field_count("contract", "affiliate")
    assert full > 0 and affiliate <= full
    assert rs.schema_field_count(None, None, cost=COST) == COST["default_schema_fields"]


def test_pipeline_item_records_scope_and_fields():
    from mailroom_sandbox.eval.runners import _pipeline_item

    result = {"doc_type": "contract", "stage": "review", "judge_verdict": "partial",
              "judge_flagged_fields": ["parties"], "extracted_data": {"parties": ["A"]}}
    outcome = {**result, "review_causes": ["judge_partial"]}
    item = _pipeline_item({"id": "DOC-1"}, result, outcome, None)
    assert item["judge_flagged_fields"] == ["parties"]
    assert (item["review_scope"], item["review_fields"]) == ("fields", ["parties"])
    archived = _pipeline_item({"id": "DOC-2"}, {**result, "stage": "archived"}, {**outcome, "stage": "archived"}, None)
    assert (archived["review_scope"], archived["review_fields"]) == ("archive", [])


def test_flags_come_from_the_judged_attempt_when_the_state_dropped_the_top_level_key():
    pred = _reviewed(extraction_attempt_history=[{"attempt_no": 1, "judge_flagged_fields": ["parties"]},
                                                 {"attempt_no": 2, "judge_flagged_fields": ["term_length"]}])
    pred.pop("judge_flagged_fields")
    assert rs.review_scope(pred) == ("fields", ["term_length"])
    assert rs.review_scope({**pred, "selected_attempt": 1}) == ("fields", ["parties"])
    assert rs.review_scope({**pred, "extraction_attempt_history": [{"attempt_no": 1}]}) == ("document", [])


def test_a_soft_failed_document_is_a_full_review():
    assert rs.review_scope(_reviewed(error_message="judge blip")) == ("document", [])


def test_judged_flags_follow_the_selected_attempt_not_the_last_one():
    history = [{"attempt_no": 1, "judge_flagged_fields": ["parties"]},
               {"attempt_no": 2, "judge_flagged_fields": ["term_length", "payment_terms"]}]
    assert rs.judged_flags({"extraction_attempt_history": history, "selected_attempt": 1}) == ["parties"]
    assert rs.judged_flags({"extraction_attempt_history": history}) == ["term_length", "payment_terms"]
    assert rs.judged_flags({"extraction_attempt_history": [{"attempt_no": 1}]}) is None
