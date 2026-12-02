"""SHF-033 (a party name with a trailing role) and SHF-034 (free text differing only in filler).

Both come from the rc.18 contract scoring audit
(reports/campaigns/rb1/rb1-r13b-sorter-vs-decision/contract-scoring-audit/): each credited case is
a row the audit coded a scorer artifact, and each guard is a row it coded a real or minor real
extraction error. Network-free; no LLM calls.
"""
from __future__ import annotations

import pytest

from mailroom_sandbox import scoring_hotfixes as sh
from mailroom_sandbox.eval.scoring import _score_extraction_row_once, score_extraction_row

VERIZON_TRUTH = ["VERIZON OWNER TRUST 2020-A", "VERIZON ABS LLC", "Cellco Partnership d/b/a Verizon Wireless"]
VERIZON_SAID = ["VERIZON OWNER TRUST 2020-A, as Issuer", "VERIZON ABS LLC, as Depositor",
                "CELLCO PARTNERSHIP d/b/a VERIZON WIRELESS, as Servicer, Marketing Agent and Custodian"]


def _field(field, expected, predicted, doc_type="contract"):
    out = score_extraction_row(doc_type, {field: predicted}, {field: expected}, field_scores=True)
    return out["field_scores"][field], out


def _without(fix, field, expected, predicted, doc_type="contract"):
    """The field's score with every current fix on except ``fix``."""
    with sh.hotfixed(sorted(sh.current_ids() - {fix})):
        out = _score_extraction_row_once(doc_type, {field: predicted}, {field: expected}, field_scores=True)
    return out["field_scores"][field]


@pytest.mark.parametrize("fix", ["SHF-033", "SHF-034"])
def test_the_fixes_are_registered_current_and_extraction_scoped(fix):
    entry = next(f for f in sh.HOTFIXES if f.id == fix)
    assert sh.status(refresh=True)[fix] == "current"
    assert fix in sh.EXTRACTION_FIXES
    described = next(f for f in sh.describe()["fixes"] if f["id"] == fix)
    assert {t["target"] for t in described["targets"]} == {t for t, _ in entry.targets}


# --- SHF-033 --------------------------------------------------------------------------------------

def test_a_party_with_a_trailing_role_is_the_truth_party():
    score, out = _field("parties", VERIZON_TRUTH, VERIZON_SAID)
    assert score == 1.0
    assert _without("SHF-033", "parties", VERIZON_TRUTH, VERIZON_SAID) < 0.9
    assert out["subclass_unscored"]["parties"] == "party_role_descriptor"
    assert "SHF-033" in out["scoring_hotfixes"]


def test_a_role_is_dropped_only_when_the_name_left_is_a_truth_party():
    _expected, predicted, notes = sh.strip_party_roles(
        "contract", {"parties": ["Merck KGaA, Darmstadt, Germany"]},
        {"parties": ["Merck KGaA, as Licensor", "Intrexon Corporation, as Licensee"]})
    assert predicted["parties"] == ["Merck KGaA, as Licensor", "Intrexon Corporation, as Licensee"]
    assert notes == {}


def test_a_truth_party_that_carries_its_role_is_left_alone():
    truth = ["Wells Fargo Bank, N.A., as Trustee", "Acme Corp."]
    _expected, predicted, notes = sh.strip_party_roles("contract", {"parties": truth}, {"parties": list(truth)})
    assert predicted["parties"] == truth and notes == {}


def test_other_fields_and_classes_keep_the_dojo_score():
    for doc_type, field in (("contract", "signatories"), ("correspondence", "parties")):
        _e, predicted, notes = sh.strip_party_roles(doc_type, {field: ["Acme Corp."]}, {field: ["Acme Corp., as Seller"]})
        assert predicted[field] == ["Acme Corp., as Seller"] and notes == {}


# --- SHF-034 --------------------------------------------------------------------------------------

@pytest.mark.parametrize(("field", "truth", "said"), [
    ("dispute_forum", "arbitration in San Francisco, California, administered by the International Chamber of Commerce",
     "arbitration in San Francisco, California, administered by the International Chamber of Commerce under its "
     "Rules of Arbitration"),
    ("dispute_forum", "binding arbitration in Denver, Colorado with the Judicial Arbiter Group, under American "
     "Arbitration Association rules", "binding arbitration in Denver, Colorado with the Judicial Arbiter Group"),
    ("territory", "nationwide", "nationwide basis"),
    ("territory", "Grantor's Territorial Limits", "Territorial Limits of Grantor"),
    ("renewal_terms", "unless mutually extended by written agreement of the Parties",
     "mutually extended by written agreement of the Parties"),
    ("renewal_terms", "this Agreement may be renewed for such periods of time and under such terms and conditions as "
     "are mutually agreed to in writing", "renewed for such periods of time and under such terms and conditions as "
     "are mutually agreed to in writing"),
    # a bracketed appositive naming the Grantor (the Town of Vinton) after a correct territory
    ("territory", "Grantor's Territorial Limits", "Territorial Limits of Grantor (Town of Vinton)"),
    # a term's default start (the Effective Date, the date hereof) is not its duration
    ("term_length", "from the Effective Date until the date that payment is due for Minimum Payment Period 7",
     "until the date that payment is due for Minimum Payment Period 7"),
    # two open-ended terms that state no end
    ("term_length", "commencing from the date hereof until the date this Agreement is terminated", "indefinite period"),
])
def test_free_text_that_differs_from_its_truth_only_in_filler_is_a_match(field, truth, said):
    score, out = _field(field, truth, said)
    assert score == 1.0
    assert _without("SHF-034", field, truth, said) < 1.0
    assert out["subclass_unscored"][field] == "free_text_filler_match"


@pytest.mark.parametrize(("field", "truth", "said"), [
    # a narrower territory: "or online" is a second territory, not filler
    ("territory", "the United States or online", "United States"),
    # a notice period missing a route (breach, bankruptcy)
    ("termination_notice_period", "60 days' prior written notice for uncured material breach; immediate written "
     "notice on bankruptcy", "60 days' prior written notice"),
    ("termination_notice_period", "sixty days written notice and an opportunity to cure (ninety days for Depomed "
     "breach of Section 6.1)", "sixty days written notice"),
    # a forum missing its second, non-exclusive and reacquisition parts
    ("dispute_forum", "United States District Court for the Southern District of New York and any New York State "
     "Court sitting in New York, New York (nonexclusive); reacquisition disputes: JAMS mediation or AAA arbitration "
     "in New York, New York", "United States District Court for the Southern District of New York and of any New "
     "York State Court sitting in New York, New York"),
    # an open-ended answer against a term with an end date, or a duration
    ("term_length", "until terminated, but no later than December 31, 2025", "indefinite period"),
    ("term_length", "five (5) years", "indefinite period"),
    # an end the fact parser cannot read (OCR) is still an end
    ("term_length", '"Term" means: 1.5t January 2013 to 315t December 2013 or until terminated', "indefinite period"),
    # a start that is not the default is part of the term
    ("term_length", "from the First Commercial Sale until the date that payment is due for Minimum Payment Period 7",
     "until the date that payment is due for Minimum Payment Period 7"),
    # a bracketed note that adds or removes territory is not an appositive
    ("territory", "worldwide", "worldwide (excluding China)"),
    ("territory", "the United States", "United States (and Canada)"),
    # a filler-only difference that drops a negation is not filler
    ("renewal_terms", "does not renew automatically", "renews automatically"),
])
def test_free_text_missing_content_keeps_the_dojo_score(field, truth, said):
    score, _out = _field(field, truth, said)
    assert score < 0.9


def test_free_text_with_different_facts_is_not_a_filler_match():
    _e, predicted, notes = sh.credit_filler_free_text(
        "contract", {"renewal_terms": "renews for one (1) year"}, {"renewal_terms": "renews for two (2) years"})
    assert predicted["renewal_terms"] == "renews for two (2) years" and notes == {}


def test_filler_matching_is_scoped_to_contract_free_text():
    _e, predicted, notes = sh.credit_filler_free_text(
        "correspondence", {"subject": "the renewal"}, {"subject": "renewal"})
    assert predicted["subject"] == "renewal" and notes == {}
