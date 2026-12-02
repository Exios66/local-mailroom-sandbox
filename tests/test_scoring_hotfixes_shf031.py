"""SHF-031: a free-text contract or insurance field that states every fact its truth states is a match.

Payment terms, notice periods, end-date terms and insurance prose are scored by token overlap, so a
prediction that states the truth's one checkable fact ("Net 30 days") scored about 0.3 against a
clause. Network-free; no LLM calls.
"""
from __future__ import annotations

from mailroom_sandbox import scoring_hotfixes as sh
from mailroom_sandbox.eval.scoring import score_extraction_row

PAYMENT = "Licensee shall pay each invoice within thirty (30) days of receipt of such invoice."
NOTICE = ("Either party may terminate this Agreement upon sixty (60) days prior written notice, or "
          "immediately upon the other party's bankruptcy.")
END_DATE = "This Agreement shall remain in effect until December 31, 2025, unless terminated earlier."


def _credit(field, expected, predicted, doc_type="contract"):
    return sh.credit_free_text_facts(doc_type, {field: expected}, {field: predicted})


def test_shf031_is_registered_current_and_extraction_scoped():
    fix = next(f for f in sh.HOTFIXES if f.id == "SHF-031")
    assert sh.status(refresh=True)["SHF-031"] == "current"
    assert "SHF-031" in sh.EXTRACTION_FIXES
    described = next(f for f in sh.describe()["fixes"] if f["id"] == "SHF-031")
    assert {t["target"] for t in described["targets"]} == {t for t, _ in fix.targets}


def test_a_prediction_stating_the_truth_facts_is_a_match_and_the_raw_side_keeps_the_overlap():
    expected = {"document_name": "License Agreement", "payment_terms": PAYMENT}
    predicted = {"document_name": "License Agreement", "payment_terms": "Net 30 days from invoice"}
    out = score_extraction_row("contract", predicted, expected, field_scores=True)
    assert out["field_scores"]["payment_terms"] == 1.0
    assert out["raw_dojo"]["field_scores"]["payment_terms"] < 0.9
    assert out["subclass_unscored"]["payment_terms"] == "free_text_facts_match"
    assert "SHF-031" in out["scoring_hotfixes"]


def test_number_words_paren_numerals_and_digits_fold():
    _, predicted, notes = _credit("payment_terms", PAYMENT, "within 30 days of receipt")
    assert notes == {"payment_terms": "free_text_facts_match"} and predicted["payment_terms"] == PAYMENT
    assert _credit("termination_notice_period", "forty-five (45) days' notice",
                   "45 days written notice")[2] == {"termination_notice_period": "free_text_facts_match"}



def test_and_inside_a_number_phrase_folds_and_between_numbers_does_not():
    assert sh._fold_fact_numbers("one hundred and five days") == "105 days"
    assert sh._fold_fact_numbers("one hundred and twenty (120) days") == "120 days"
    assert sh._fold_fact_numbers("two thousand and ten") == "2010"
    assert sh._fold_fact_numbers("thirty and sixty days") == "30 and 60 days"
    truth = "Payment is due within one hundred and five days of invoice."
    assert _credit("payment_terms", truth, "5 days from invoice")[2] == {}
    assert _credit("payment_terms", truth, "105 days from invoice")[2] == {"payment_terms": "free_text_facts_match"}

def test_a_wrong_or_missing_fact_keeps_the_dojo_score():
    _, predicted, notes = _credit("payment_terms", PAYMENT, "Net 45 days")
    assert notes == {} and predicted["payment_terms"] == "Net 45 days"
    assert _credit("payment_terms", PAYMENT, "payable on receipt of invoice")[2] == {}


def test_a_dropped_immediate_trigger_is_not_credited():
    assert _credit("termination_notice_period", NOTICE, "60 days")[2] == {}
    assert _credit("termination_notice_period", NOTICE,
                   "60 days written notice; immediately on bankruptcy")[2] == {
        "termination_notice_period": "free_text_facts_match"}


def test_an_end_date_term_is_credited_in_any_date_form():
    for said in ("until December 31, 2025", "expires 2025-12-31", "through 12/31/2025"):
        assert _credit("term_length", END_DATE, said)[2] == {"term_length": "free_text_facts_match"}, said
    assert _credit("term_length", END_DATE, "until December 31, 2026")[2] == {}


def test_business_days_are_not_calendar_days():
    assert _credit("payment_terms", "within ten (10) business days", "within 10 days")[2] == {}
    assert _credit("payment_terms", "within ten (10) business days", "10 business days")[2] == {
        "payment_terms": "free_text_facts_match"}


def test_amounts_percentages_and_identifiers_are_facts():
    expected = "Water damage to the kitchen under policy HO3-88412; repair estimate $12,500 (80% covered)."
    said = "kitchen water damage, policy HO3-88412, estimate USD 12500, 80 percent covered"
    assert _credit("damages_description", expected, said, "insurance_claim")[2] == {
        "damages_description": "free_text_facts_match"}
    assert _credit("damages_description", "Roof loss of $1.5 million", "roof loss $1,500,000",
                   "insurance_claim")[2] == {"damages_description": "free_text_facts_match"}
    assert _credit("damages_description", expected, "water damage, $12,500", "insurance_claim")[2] == {}


def test_a_prediction_listing_every_number_is_not_credited():
    shotgun = "30 days, 60 days, 90 days, 10 days"
    assert _credit("payment_terms", PAYMENT, shotgun)[2] == {}


def test_truth_without_facts_other_classes_and_other_fields_are_left_alone():
    assert _credit("damages_description", "Smoke damage to the living room", "smoke damage",
                   "insurance_claim")[2] == {}
    assert _credit("payment_terms", PAYMENT, "30 days", "merger_agreement")[2] == {}
    assert _credit("governing_law", PAYMENT, "30 days")[2] == {}
    assert _credit("payment_terms", PAYMENT, None)[2] == {}
    assert _credit("payment_terms", PAYMENT, "")[2] == {}


def test_the_gate_diagnosis_credits_the_same_field():
    from mailroom_sandbox.job import gate_causes

    expected = {"document_name": "License Agreement", "payment_terms": PAYMENT}
    answer = {"document_name": "License Agreement", "payment_terms": "Net 30 days"}
    row = {"expected_doc_class": "contract", "expected_fields": expected}
    scores = gate_causes._field_scores(row, {"extracted_data": answer})
    assert scores["payment_terms"] == 1.0


def test_the_truth_trigger_must_be_stated():
    """The same number from another event is not the same term: a quarter-end deadline is not an
    invoice deadline, and a breach notice is not a convenience notice."""
    royalty = "Royalties payable within forty-five (45) days after the end of each calendar quarter."
    assert _credit("payment_terms", royalty, "45 days after invoice")[2] == {}
    assert _credit("payment_terms", royalty, "royalties within 45 days of quarter end")[2] == {
        "payment_terms": "free_text_facts_match"}
    assert _credit("payment_terms", PAYMENT, "Net 30 days")[2] == {"payment_terms": "free_text_facts_match"}
    breach = "30 days' written notice to remedy a material breach"
    assert _credit("termination_notice_period", breach, "30 days notice for convenience")[2] == {}
    assert _credit("termination_notice_period", breach, "30 days to cure a breach")[2] == {
        "termination_notice_period": "free_text_facts_match"}
    mutual = "extended for additional one (1) year terms if both parties agree"
    assert _credit("renewal_terms", mutual, "renews automatically for one year terms")[2] == {}


def test_triggers_are_scoped_to_the_field():
    """Boilerplate around a term length and insurance prose bind no trigger."""
    term = "This Agreement commences on the Effective Date and continues for four (4) years."
    assert _credit("term_length", term, "four (4) years")[2] == {"term_length": "free_text_facts_match"}
    claim = "Professional services 2008-09-15; diagnoses 4011; 1 billed service line."
    assert _credit("damages_description", claim, "outpatient service on 2008-09-15, ICD-9 4011",
                   "insurance_claim")[2] == {"damages_description": "free_text_facts_match"}


def test_a_fraction_is_a_fact():
    split = "1/3 upon placement of order and 2/3 balance net thirty (30) days"
    assert _credit("payment_terms", split, "within 30 days after year end")[2] == {}
    assert _credit("payment_terms", split, "1/3 on order, 2/3 net 30 days")[2] == {
        "payment_terms": "free_text_facts_match"}


# --- reference and redaction facts (contract payment terms with no other checkable fact) ---------
REDACTED_TRUTH = "Royalties and Service Fees due quarterly, within a redacted number of days after quarter end, payable in U.S. Dollars."
EXHIBIT_TRUTH = "Sponsor pays an Up-Front Fee upon execution and quarterly fees, per the amounts set out in Exhibit A"


def test_a_redaction_marker_is_a_payment_fact_when_the_truth_states_no_other():
    _e, predicted, notes = _credit("payment_terms", REDACTED_TRUTH,
                                   "Payments of Royalties and Service Fees will be due on a calendar quarterly basis, "
                                   "within [] days after the end of the calendar quarter")
    assert predicted["payment_terms"] == REDACTED_TRUTH and notes == {"payment_terms": "free_text_facts_match"}


def test_an_exhibit_reference_is_a_payment_fact_and_its_trigger_still_binds():
    _e, predicted, _n = _credit("payment_terms", EXHIBIT_TRUTH,
                                "Up-front fee upon execution and quarterly fees as set forth on Exhibit A")
    assert predicted["payment_terms"] == EXHIBIT_TRUTH
    # without "upon execution" the truth's effective-date trigger is not stated
    said = "Sponsor pays Up-Front Fee and quarterly fees as set forth on Exhibit A"
    _e, predicted, notes = _credit("payment_terms", EXHIBIT_TRUTH, said)
    assert predicted["payment_terms"] == said and notes == {}


def test_a_different_reference_or_none_is_not_a_match():
    truth = "Issuer pays the Servicing Fee to the Servicer on each Payment Date per Section 8.2 of the Indenture."
    for said in ("Servicing Fee paid on each Payment Date per Section 8.3", "Servicing Fee paid on each Payment Date"):
        _e, predicted, notes = _credit("payment_terms", truth, said)
        assert predicted["payment_terms"] == said and notes == {}


def test_references_do_not_add_to_a_truth_that_states_numbers():
    truth = "Licensee pays each invoice within thirty (30) days of receipt, as set out in Exhibit C"
    _e, predicted, _n = _credit("payment_terms", truth, "Net 30 days from invoice")
    assert predicted["payment_terms"] == truth


def test_references_are_payment_facts_only():
    truth = ("The initial term shall end on the date that payment is due for Minimum Payment Period 7, pursuant to "
             "Section 2.4 hereof")
    said = "until the date that payment is due for Minimum Payment Period 7 under Section 2.4"
    _e, predicted, notes = _credit("term_length", truth, said)
    assert predicted["term_length"] == said and notes == {}
