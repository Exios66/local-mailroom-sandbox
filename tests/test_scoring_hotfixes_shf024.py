"""SHF-024: a contract term or renewal the CUAD clause span states is a match.

The truth of term_length and renewal_terms is the whole CUAD clause, so a correct duration
scored about 0.15 on token overlap. Network-free; no LLM calls.
"""
from __future__ import annotations

from mailroom_sandbox import scoring_hotfixes as sh
from mailroom_sandbox.eval.scoring import score_extraction_row

TERM_SPAN = ("This Agreement shall commence on the Effective Date and shall extend for a period of "
             "Five (5) years, unless terminated earlier as provided herein.")
RENEWAL_SPAN = ("The term of this Agreement shall be two (2) years from the Effective Date and shall "
                "be automatically renewed for additional periods of one (1) year each.")


def _row(predicted, expected):
    return score_extraction_row("contract", predicted, expected, field_scores=True)


def test_shf024_is_registered_current_and_extraction_scoped():
    fix = next(f for f in sh.HOTFIXES if f.id == "SHF-024")
    assert sh.status(refresh=True)["SHF-024"] == "current"
    assert "SHF-024" in sh.EXTRACTION_FIXES
    described = next(f for f in sh.describe()["fixes"] if f["id"] == "SHF-024")
    assert {t["target"] for t in described["targets"]} == {t for t, _ in fix.targets}


def test_a_duration_the_clause_states_is_a_match_and_the_raw_side_keeps_the_overlap():
    expected = {"document_name": "Supply Agreement", "term_length": TERM_SPAN}
    predicted = {"document_name": "Supply Agreement", "term_length": "five (5) years"}
    out = _row(predicted, expected)
    assert out["field_scores"]["term_length"] == 1.0
    assert out["raw_dojo"]["field_scores"]["term_length"] < 0.5
    assert out["subclass_unscored"]["term_length"] == "cuad_span_contains"
    assert "SHF-024" in out["scoring_hotfixes"]


def test_digits_and_number_words_fold():
    _, predicted, notes = sh.credit_cuad_span_durations("contract", {"term_length": TERM_SPAN},
                                                        {"term_length": "5 years"})
    assert notes == {"term_length": "cuad_span_contains"} and predicted["term_length"] == TERM_SPAN


def test_a_wrong_duration_keeps_the_dojo_score():
    _, predicted, notes = sh.credit_cuad_span_durations("contract", {"term_length": TERM_SPAN},
                                                        {"term_length": "three (3) years"})
    assert notes == {} and predicted["term_length"] == "three (3) years"


def test_the_renewal_period_quoted_as_the_term_is_not_credited():
    span = {"term_length": RENEWAL_SPAN}
    _, _, term_notes = sh.credit_cuad_span_durations("contract", span, {"term_length": "one (1) year"})
    _, _, own_notes = sh.credit_cuad_span_durations("contract", span, {"term_length": "two (2) years"})
    assert term_notes == {} and own_notes == {"term_length": "cuad_span_contains"}


def test_a_renewal_the_clause_states_is_a_match():
    _, _, notes = sh.credit_cuad_span_durations(
        "contract", {"renewal_terms": RENEWAL_SPAN},
        {"renewal_terms": "automatically renewed for additional periods of one (1) year"})
    assert notes == {"renewal_terms": "cuad_span_contains"}


def test_other_classes_fields_and_short_or_missing_predictions_are_left_alone():
    span = {"term_length": TERM_SPAN}
    assert sh.credit_cuad_span_durations("merger_agreement", span, {"term_length": "five (5) years"})[2] == {}
    assert sh.credit_cuad_span_durations("contract", span, {"term_length": "years"})[2] == {}
    assert sh.credit_cuad_span_durations("contract", span, {"term_length": None})[2] == {}
    assert sh.credit_cuad_span_durations("contract", {"governing_law": TERM_SPAN},
                                         {"governing_law": "five (5) years"})[2] == {}


def test_the_initial_term_quoted_as_the_renewal_is_not_credited():
    """The renewal span also states the initial term; that fragment is not the renewal."""
    span = {"renewal_terms": RENEWAL_SPAN}
    for said in ("two years from the Effective Date", "two (2) years"):
        assert sh.credit_cuad_span_durations("contract", span, {"renewal_terms": said})[2] == {}, said
    assert sh.credit_cuad_span_durations("contract", span, {"renewal_terms": "one (1) year each"})[2] == {
        "renewal_terms": "cuad_span_contains"}


def test_a_prediction_with_no_duration_is_not_credited():
    span = {"term_length": TERM_SPAN, "renewal_terms": RENEWAL_SPAN}
    _, _, notes = sh.credit_cuad_span_durations(
        "contract", span, {"term_length": "shall commence", "renewal_terms": "shall be automatically renewed"})
    assert notes == {}


def test_teens_and_an_article_before_a_unit_fold_to_numbers():
    span = {"term_length": "The term shall continue for fourteen (14) years from the Effective Date."}
    assert sh.credit_cuad_span_durations("contract", span, {"term_length": "14 years"})[2] == {
        "term_length": "cuad_span_contains"}
    year = {"term_length": "This Agreement shall remain in force for a year after the Effective Date."}
    assert sh.credit_cuad_span_durations("contract", year, {"term_length": "one year"})[2] == {
        "term_length": "cuad_span_contains"}
    # an article that is not before a unit stays a word
    assert sh._span_tokens("a period of an extension") == ["a", "period", "of", "an", "extension"]
