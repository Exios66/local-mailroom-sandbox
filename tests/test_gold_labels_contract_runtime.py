"""Contract runtime fields are catalog targets, gated on the document text like the original nine."""
from mailroom_sandbox import gold_labels as gl
from mailroom_sandbox.eval.scoring import score_extraction_row

RUNTIME = ("document_name", "parties", "effective_date", "term_length", "renewal_terms", "governing_law")

TEXT = (
    "DISTRIBUTION AGREEMENT\n"
    "This Distribution Agreement is made and entered into effective as of March 1, 2012 (the "
    "\"Effective Date\") by and between Acme Holdings, Inc., a Delaware corporation (\"Acme\"), "
    "and Beta Trading LLC (\"Distributor\").\n"
    "The initial term of this Agreement shall be five (5) years from the Effective Date. "
    "Thereafter it shall automatically renew for successive one (1) year periods unless either "
    "party gives ninety (90) days written notice of non-renewal.\n"
    "This Agreement shall be governed by the laws of the State of New York."
)


def gate(field, value, evidence=None, absent=None):
    entry = {"value": value, "evidence": [TEXT] if evidence is None else evidence}
    if absent:
        entry["absent"] = absent
    result = gl.validate_submission({"doc_id": "D", "fields": {field: entry}}, TEXT, "contract")
    return result.fields[field]


def test_runtime_fields_are_tier2_targets_after_the_original_nine():
    tier2 = gl.TARGET_FIELDS["contract"]["tier2"]
    assert tier2[:3] == ("dispute_forum", "payment_terms", "territory")
    assert set(RUNTIME) <= set(tier2)
    assert set(RUNTIME) <= set(gl.target_fields("contract"))
    assert not set(RUNTIME) & set(gl.target_fields("contract", ("tier1",)))


def test_work_queue_offers_runtime_fields_the_hub_leaves_empty():
    row = {"document_id": "D", "filename": "d", "expected": "contract",
           "gt_fields": {"governing_law": "New York", "gt_presence": {"document_name": "populated"}}}
    fields = gl.work_queue([row])[0]["fields"]
    assert {"parties", "effective_date", "term_length", "renewal_terms"} <= set(fields)
    assert "governing_law" not in fields and "document_name" not in fields


def test_supported_runtime_values_pass_the_gate():
    quotes = {
        "document_name": ("Distribution Agreement", ["This Distribution Agreement is made"]),
        "parties": (["Acme Holdings, Inc.", "Beta Trading LLC"],
                    ["by and between Acme Holdings, Inc., a Delaware corporation", "and Beta Trading LLC"]),
        "effective_date": ("2012-03-01", ["effective as of March 1, 2012"]),
        "term_length": ("five (5) years from the Effective Date",
                        ["The initial term of this Agreement shall be five (5) years from the Effective Date."]),
        "renewal_terms": ("automatically renew for successive one (1) year periods",
                          ["it shall automatically renew for successive one (1) year periods"]),
        "governing_law": ("State of New York", ["governed by the laws of the State of New York"]),
    }
    for field, (value, evidence) in quotes.items():
        result = gate(field, value, evidence)
        assert result.ok, (field, result.reason)
        assert result.presence == "populated"


def test_values_the_text_does_not_state_are_rejected():
    assert not gate("effective_date", "2012-04-01", ["effective as of March 1, 2012"]).ok
    assert not gate("governing_law", "State of Delaware", ["governed by the laws of the State of New York"]).ok
    assert not gate("parties", ["Acme Holdings, Inc."], ["a party not in this document"]).ok
    # A quote that is not a verbatim slice of the document never supports a value.
    assert not gate("document_name", "Supply Agreement", ["This Supply Agreement is made"]).ok


def test_each_party_needs_its_own_quote():
    # Every token is quoted, but "Beta Trading LLC" is split across two quotes.
    split = ["by and between Acme Holdings, Inc.", "and Beta Trading", 'LLC ("Distributor")']
    whole = gate("parties", ["Acme Holdings, Inc.", "Beta Trading LLC"], split)
    assert not whole.ok
    assert whole.reason == "each list member needs its own supporting quote"
    ok, reason = gl.evidence_support("contract", "parties", ["Acme Holdings, Inc.", "Beta Trading LLC"], split)
    assert not ok and reason == "each list member needs its own supporting quote"


def test_signatories_keep_their_existing_list_rule():
    # The per-member rule is new for contract parties only; stored signatories are not re-gated.
    text = "Signed: /s/ Jane Roe and /s/ John Doe"
    entry = {"value": ["Jane Roe", "John Doe"], "evidence": [text]}
    result = gl.validate_submission({"doc_id": "D", "fields": {"signatories": entry}}, text, "contract")
    assert result.fields["signatories"].ok


def test_documented_absences_need_a_reason():
    assert gate("renewal_terms", None, [], absent="not found in full read").presence == "schema_documented_absence"
    assert gate("parties", [], [], absent="not found in full read").ok
    assert not gate("term_length", None, []).ok


def test_admitted_runtime_labels_are_scored_fields():
    expected = {"governing_law": "State of New York", "effective_date": "2012-03-01",
                "gt_presence": {"governing_law": "populated", "effective_date": "populated"}}
    score = score_extraction_row("contract", {"governing_law": "State of New York",
                                              "effective_date": "2012-03-01"}, expected)
    assert score["n_targeted"] == 2
