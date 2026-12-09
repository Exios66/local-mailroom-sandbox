"""SHF-035: a core row (``job.core_fields``) is scored only on the fields its extraction was asked for.

The stored pipeline result of a core run carries ``schema_fields_requested`` (the fields of the schema
sent) and ``core_fields: "v1"``; a full-schema row carries neither and scores exactly as before.
Network-free.
"""
from __future__ import annotations

import pytest

from mailroom_sandbox import schema_extensions
from mailroom_sandbox import scoring_hotfixes as sh
from mailroom_sandbox.eval.scoring import score_extraction_row

REQUESTED = ["claim_number", "date_of_loss", "policy_number"]
CORE = {"fields_requested": REQUESTED, "core_marker": "v1"}
CUAD = {"Governing Law": [{"start": 3, "text": "the laws of Delaware"}], "Anti-Assignment": []}
MAUD = '{"No-Shop":{"answer":"Yes","valid_classes":[]}}'


def _insurance(predicted, expected, **kwargs):
    return score_extraction_row("insurance_claim", predicted, expected, doc_text="x", field_scores=True, **kwargs)


def _stale(monkeypatch, fix_id="SHF-035"):
    fix = next(f for f in sh.HOTFIXES if f.id == fix_id)
    stale = sh.ScoringHotfix(fix.id, fix.layer, tuple((t, "0" * 64) for t, _ in fix.targets), fix.upstream, fix.summary)
    monkeypatch.setattr(sh, "HOTFIXES", tuple(stale if f.id == fix.id else f for f in sh.HOTFIXES))
    monkeypatch.setattr(sh, "_STATUS", {})


def test_shf035_is_registered_current_and_extraction_scoped():
    fix = next(f for f in sh.HOTFIXES if f.id == "SHF-035")
    assert sh.status(refresh=True)["SHF-035"] == "current"
    assert fix.layer == "sandbox"
    assert "SHF-035" in sh.EXTRACTION_FIXES
    targets = {t for t, _ in fix.targets}
    for target in ("mailroom_sandbox.scoring_hotfixes:score_requested_fields",
                   "mailroom_sandbox.eval.scoring:_score_extraction_row_once",
                   "mailroom_sandbox.eval.scoring:score_extraction_row",
                   "mailroom_sandbox.job.gate:labelled_count"):
        assert target in targets
    assert sh.FIELDS_REQUESTED == schema_extensions.REQUESTED_KEY
    assert sh.CORE_MARKER_KEY == schema_extensions.CORE_KEY


def test_core_row_drops_unrequested():
    expected = {"claim_number": "C-1", "insurer": "Acme Mutual"}
    predicted = {"claim_number": "C-1", "insurer": "Other Insurer"}
    exp, pred, notes = sh.score_requested_fields("insurance_claim", expected, predicted, REQUESTED, "v1")
    assert exp == {"claim_number": "C-1"} and pred == {"claim_number": "C-1"}
    assert notes == {"insurer": sh.NOT_REQUESTED}
    out = _insurance(predicted, expected, **CORE)
    assert out["field_scores"] == {"claim_number": 1.0}
    assert out["overall_extraction_score"] == 1.0
    assert out["subclass_unscored"]["insurer"] == "not_requested"
    assert "SHF-035" in out["scoring_hotfixes"]
    # the raw side follows the Dojo pin: the unrequested label is scored there
    assert "insurer" in out["raw_dojo"]["field_scores"]
    assert out["raw_dojo"]["overall_extraction_score"] < 1.0


def test_no_op_without_the_marker_or_the_record():
    expected = {"claim_number": "C-1", "insurer": "Acme Mutual"}
    predicted = {"claim_number": "C-1", "claim_type": "auto"}
    # A list or object marker (a malformed stored result; regression, CodeAnt on #610) is not a core row
    # either: it must not raise TypeError on the set lookup.
    for record, marker in ((REQUESTED, None), (REQUESTED, "v3"), (None, "v1"), ("claim_number", "v1"), (None, None),
                           (REQUESTED, ["v1"]), (REQUESTED, {"v": "v1"})):
        assert sh.score_requested_fields("insurance_claim", expected, predicted, record, marker) == (
            expected, predicted, {}), (record, marker)
        assert sh.requested_fields("insurance_claim", record, marker) is None
        assert sh.wrong_class("insurance_claim", record, marker, "contract") is False


def test_backfill_not_scored():
    """enrich_extraction back-fills claim_type without being asked; the core row never scores it."""
    expected = {"claim_number": "C-1", "claim_type": "Auto"}
    backfilled = _insurance({"claim_number": "C-1", "claim_type": "Property"}, expected, **CORE)
    assert "claim_type" not in backfilled["field_scores"]
    assert backfilled["overall_extraction_score"] == 1.0
    assert backfilled["subclass_unscored"]["claim_type"] == sh.NOT_REQUESTED
    # the full-schema row scores the back-filled value, as before
    full = _insurance({"claim_number": "C-1", "claim_type": "Property"}, expected)
    assert full["field_scores"]["claim_type"] < 1.0


@pytest.mark.parametrize("sub", [None, "auto"])
def test_no_core_truth_is_unscored(sub):
    """A core row whose labels are all on unrequested fields is unscored, not zero."""
    expected = {"insurer": "Acme Mutual", "claim_type": "Auto"}
    out = _insurance({"claim_number": "C-1", "insurer": "Acme Mutual", "claim_type": "Auto"}, expected,
                     expected_subclass=sub, **CORE)
    assert out["overall_extraction_score"] is None
    for key in ("extraction_f1", "extraction_precision", "extraction_recall", "tp", "fp", "fn"):
        assert out.get(key) in (None, 0), key
    assert out.get("extraction_f1") is None
    # the full-schema row with the same labels is scored
    assert _insurance({"insurer": "Acme Mutual"}, expected, expected_subclass=sub)["overall_extraction_score"] is not None


FULL_ROWS = [
    ("insurance_claim", {"claim_number": "C-1", "insurer": "Acme", "claim_type": "auto"},
     {"claim_number": "C-1", "insurer": "Acme Mutual", "claim_type": "Auto",
      "gt_presence": '{"adjuster": "schema_documented_absence"}'}, None),
    ("insurance_claim", {"claim_number": "C-1", "adjuster": "J. Doe"},
     {"claim_number": "C-1", "adjuster": None, "gt_presence": '{"adjuster": "schema_documented_absence"}'}, "auto"),
    ("contract", {"governing_law": "Delaware", "cuad_clauses": ["Governing Law"]},
     {"governing_law": "Delaware", "parties": ["A", "B"], "cuad_clause_labels": CUAD}, None),
    ("contract", {"cuad_clauses": ["Governing Law"]}, {"cuad_clause_labels": CUAD}, None),
    ("merger_agreement", {"acquirer": "Alpha", "target": "Beta", "maud_clauses": ["No-Shop: Yes"]},
     {"acquirer": "Alpha Corp", "target": "Beta Inc", "maud_clause_labels": MAUD}, "all_cash"),
    ("corporate_record", {"entity_name": "Acme Corp", "record_type": "bylaws", "keywords": ["x"]},
     {"entity_name": "Acme Corp", "record_type": "bylaws", "jurisdiction": "",
      "gt_presence": '{"jurisdiction": "schema_documented_absence"}'}, "bylaws"),
]


@pytest.mark.parametrize("doc_type,predicted,expected,sub", FULL_ROWS)
def test_full_row_unchanged(monkeypatch, doc_type, predicted, expected, sub):
    """A row without core_fields scores to the identical payload with SHF-035 on and off."""
    on = score_extraction_row(doc_type, predicted, expected, doc_text="x", expected_subclass=sub, field_scores=True)
    assert "SHF-035" not in on["scoring_hotfixes"]
    # a record without the marker is not a core row either
    unmarked = score_extraction_row(doc_type, predicted, expected, doc_text="x", expected_subclass=sub,
                                    field_scores=True, fields_requested=["document_name"])
    _stale(monkeypatch)
    assert sh.status(refresh=True)["SHF-035"] == "stale"
    off = score_extraction_row(doc_type, predicted, expected, doc_text="x", expected_subclass=sub, field_scores=True)
    monkeypatch.setattr(sh, "_STATUS", {})
    assert on == off == unmarked


def test_clause_unit_kept():
    """A core contract labelled only on CUAD keeps its CUAD unit, and a core merger its MAUD unit."""
    requested = ["cuad_clauses", "document_name", "governing_law", "parties"]
    predicted = {"cuad_clauses": ["Governing Law"], "document_name": "Supply Agreement"}
    core = score_extraction_row("contract", predicted, {"cuad_clause_labels": CUAD}, doc_text="x",
                                fields_requested=requested, core_marker="v1")
    full = score_extraction_row("contract", predicted, {"cuad_clause_labels": CUAD}, doc_text="x")
    assert core["scoring_method"].endswith("+cuad")
    assert core["overall_extraction_score"] == core["cuad_presence_f1"] == full["cuad_presence_f1"] == 1.0
    # an unrequested entity label does not turn the row into a schema-headline row with nothing to score
    labelled = score_extraction_row("contract", predicted, {"territory": "Worldwide", "cuad_clause_labels": CUAD},
                                    doc_text="x", fields_requested=requested, core_marker="v1")
    assert "contract_schema_headline" not in labelled
    assert labelled["overall_extraction_score"] == 1.0 and labelled["scoring_method"].endswith("+cuad")
    assert labelled["subclass_unscored"]["territory"] == sh.NOT_REQUESTED

    merger = score_extraction_row("merger_agreement", {"maud_clauses": ["No-Shop: Yes"]},
                                  {"maud_clause_labels": MAUD}, doc_text="x", expected_subclass="all_cash",
                                  fields_requested=["acquirer", "maud_clauses", "target"], core_marker="v1")
    assert merger["overall_extraction_score"] == merger["maud_accuracy"] == 1.0


def test_clause_track_is_per_class():
    """Each class keeps only its own clause track: a core contract never scores maud_clauses."""
    truth = {"governing_law": "Delaware", "maud_clauses": ["No-Shop: Yes"], "maud_clause_labels": MAUD,
             "cuad_clauses": ["Governing Law"], "cuad_clause_labels": CUAD}
    pred = {"governing_law": "Delaware", "maud_clauses": ["No-Shop: No"], "cuad_clauses": ["Governing Law"]}
    exp, got, notes = sh.score_requested_fields("contract", truth, pred, ["governing_law"], "v1")
    assert set(exp) == {"governing_law", "cuad_clauses", "cuad_clause_labels"}
    assert set(got) == {"governing_law", "cuad_clauses"}
    assert notes == {"maud_clauses": sh.NOT_REQUESTED, "maud_clause_labels": sh.NOT_REQUESTED}
    exp, got, _ = sh.score_requested_fields("merger_agreement", truth, pred, ["governing_law"], "v1")
    assert set(exp) == {"governing_law", "maud_clauses", "maud_clause_labels"}
    assert set(got) == {"governing_law", "maud_clauses"}
    exp, got, _ = sh.score_requested_fields("insurance_claim", truth, pred, ["governing_law"], "v1")
    assert set(exp) == set(got) == {"governing_law"}
    out = score_extraction_row("contract", pred, {"governing_law": "Delaware", "maud_clauses": ["No-Shop: Yes"]},
                               doc_text="x", field_scores=True, fields_requested=["governing_law"],
                               core_marker="v1")
    assert "maud_clauses" not in out["field_scores"]


def test_annotation_metadata_stays_and_dropped_truth_is_pending():
    """gt_presence and the corpus extras are not extraction fields: they stay, and a dropped field is pending."""
    expected = {"entity_name": "Acme Corp", "jurisdiction": "",
                "gt_presence": '{"jurisdiction": "schema_documented_absence", "entity_name": "populated"}',
                "content_topic": "governance"}
    exp, _pred, notes = sh.score_requested_fields("corporate_record", expected, {}, ["entity_name"], "v1")
    assert set(exp) == {"entity_name", "gt_presence", "content_topic"}
    assert sh.presence_map(exp)["jurisdiction"] == "pending_annotation"
    assert notes == {"jurisdiction": sh.NOT_REQUESTED}


def test_an_unrequested_documented_absence_is_not_a_hallucination():
    expected = {"claim_number": "C-1", "adjuster": None,
                "gt_presence": '{"adjuster": "schema_documented_absence"}'}
    out = _insurance({"claim_number": "C-1", "adjuster": "J. Doe"}, expected, **CORE)
    assert out["n_hallucinated"] == 0 and out["n_documented_absent"] == 0
    full = _insurance({"claim_number": "C-1", "adjuster": "J. Doe"}, expected)
    assert full["hallucinated_fields"] == ["adjuster"]


def test_the_pipeline_scorer_reads_the_record_from_the_stored_result():
    from mailroom_sandbox.eval.runners import _score_pipeline_extraction

    row = {"id": "DOC-c", "expected_doc_class": "insurance_claim",
           "expected_fields": {"claim_number": "C-1", "insurer": "Acme Mutual"}}
    extracted = {"claim_number": "C-1", "insurer": "Other Insurer"}
    core = {"extracted_data": extracted, sh.FIELDS_REQUESTED: REQUESTED, sh.CORE_MARKER_KEY: "v1"}
    assert _score_pipeline_extraction(row, core)["overall_extraction_score"] == 1.0
    assert _score_pipeline_extraction(row, {"extracted_data": extracted})["overall_extraction_score"] < 1.0


def test_gate_counts_only_requested():
    from mailroom_sandbox.job import gate

    row = {"id": "DOC-g", "expected_doc_class": "insurance_claim",
           "expected_fields": {"claim_number": "C-1", "insurer": "Acme Mutual", "claim_type": "Auto",
                               "policy_number": "P-9"}}
    core = {"extracted_data": {"claim_number": "C-1"}, sh.FIELDS_REQUESTED: REQUESTED, sh.CORE_MARKER_KEY: "v1"}
    assert gate.labelled_count(row, "insurance_claim") == 4
    assert gate.labelled_count(row, "insurance_claim", pred={"extracted_data": {}}) == 4
    assert gate.labelled_count(row, "insurance_claim", pred=core) == 2
    assert gate.labelled_count(row, "insurance_claim", hotfixed=False, pred=core) == 2
    # a core contract labelled on an unrequested entity field and CUAD keeps its CUAD unit
    contract = {"id": "DOC-k", "expected_doc_class": "contract",
                "expected_fields": {"territory": "Worldwide", "cuad_clause_labels": CUAD}}
    asked = {"extracted_data": {}, sh.FIELDS_REQUESTED: ["cuad_clauses", "parties"], sh.CORE_MARKER_KEY: "v1"}
    assert gate.unit_scored(contract, "contract", asked)
    assert gate.labelled_count(contract, "contract", pred=asked) == 2  # the CUAD categories
    assert not gate.unit_scored(contract, "contract", {"extracted_data": {}})


def test_gate_status_agrees_with_the_scorer_on_a_core_row():
    from mailroom_sandbox.job import gate

    row = {"id": "DOC-s", "expected_doc_class": "insurance_claim",
           "expected_fields": {"claim_number": "C-1", "policy_number": "P-9", "insurer": "Acme Mutual"}}
    pred = {"doc_type": "insurance_claim", "stage": "archived",
            "extracted_data": {"claim_number": "C-1", "policy_number": "P-9", "insurer": "Wrong Co"},
            sh.FIELDS_REQUESTED: REQUESTED, sh.CORE_MARKER_KEY: "v1"}
    status = gate._status({"row": row, "item": {"pred": pred}}, gate.Bars(min_labelled=2))
    assert status["labelled"] == 2 and status["score"] == 1.0 and status["outcome"] == "correct_archive"


def test_rescored_earlier_attempt_keeps_requested_record():
    """A re-scored earlier extraction of a core row is still scored on its requested fields."""
    from mailroom_sandbox.job import gate

    record = {sh.EXTENSIONS_REQUESTED: [], sh.FIELDS_REQUESTED: REQUESTED, sh.CORE_MARKER_KEY: "v1"}
    assert gate._request_record({**record, "extracted_data": {}}) == record
    assert gate._request_record({"extracted_data": {}}) == {}
    row = {"id": "DOC-r", "expected_doc_class": "insurance_claim",
           "expected_fields": {"claim_number": "C-1", "policy_number": "P-9", "insurer": "Acme Mutual"}}
    first = {"claim_number": "C-1", "policy_number": "P-9", "insurer": "Wrong Co"}
    pred = {"doc_type": "insurance_claim", "stage": "archived", "extracted_data": dict(first),
            "extraction_attempt_history": [{"extracted_data": first}, {"extracted_data": dict(first)}],
            "judge_rulings": [{"pass": 1, "ruling": "accept", "fixes": []}], "before_judge": first, **record}
    doc = {"row": row, "item": {"pred": pred}}
    out = gate._status(doc, gate.Bars(min_labelled=2))
    gate._retry_fields(out, doc, gate.Bars(min_labelled=2))
    assert out["retry"]["first_score"] == out["retry"]["final_score"] == 1.0
    assert out["judge"]["score_before"] == out["judge"]["score_after"] == 1.0


def test_gate_cause_ignores_unrequested_field():
    """The gate's diagnosis of a core row never names a field its extraction was not asked for."""
    from mailroom_sandbox.job import gate_causes

    row = {"id": "DOC-q", "expected_doc_class": "insurance_claim",
           "expected_fields": {"claim_number": "C-1", "policy_number": "P-9", "insurer": "Acme Mutual"}}
    extracted = {"claim_number": "C-1", "policy_number": "P-9", "insurer": None}
    status = {"outcome": "wrong_archive", "class": "insurance_claim"}
    core = {"doc_type": "insurance_claim", "stage": "archived", "extracted_data": extracted,
            sh.FIELDS_REQUESTED: REQUESTED, sh.CORE_MARKER_KEY: "v1"}
    assert gate_causes._field_scores(row, core) == {"claim_number": 1.0, "policy_number": 1.0}
    assert gate_causes.lowest_field(row, core)[0] != "insurer"
    assert gate_causes.extraction_miss(row, core) != "missing_field"
    assert gate_causes.primary_cause({"row": row, "item": {"pred": core}}, status) == "extraction:wrong_value"
    # a full row's diagnosis is unchanged: the missing insurer is the lowest field and the cause
    full = {k: v for k, v in core.items() if k not in (sh.FIELDS_REQUESTED, sh.CORE_MARKER_KEY)}
    assert gate_causes._field_scores(row, full) == {"claim_number": 1.0, "policy_number": 1.0, "insurer": 0.0}
    assert gate_causes.lowest_field(row, full) == ("insurer", 0.0)
    assert gate_causes.primary_cause({"row": row, "item": {"pred": full}}, status) == "extraction:missing_field"
    # a core contract labelled on CUAD and an unrequested entity field is diagnosed on its CUAD unit
    contract = {"id": "DOC-u", "expected_doc_class": "contract",
                "expected_fields": {"territory": "Worldwide", "cuad_clause_labels": CUAD}}
    asked = {"extracted_data": {"cuad_clauses": []}, sh.FIELDS_REQUESTED: ["cuad_clauses", "parties"],
             sh.CORE_MARKER_KEY: "v1"}
    assert gate_causes.extraction_miss(contract, asked) == "cuad_missed"
    assert gate_causes.extraction_miss(contract, {"extracted_data": {"cuad_clauses": []}}) != "cuad_missed"


EXTRAS_ONLY = {"content_topic": "billing", "sentiment_label": "negative", "sentiment_score": "0.2"}


def test_full_row_labelled_only_on_corpus_extras_keeps_its_scorer_error():
    """The no-requested-truth return is for core rows only: a full row's diagnosis is unchanged."""
    from mailroom_sandbox.gold_audit import specialist_disagreements
    from mailroom_sandbox.job import gate_causes

    row = {"id": "DOC-e", "expected_doc_class": "correspondence", "expected_fields": dict(EXTRAS_ONLY)}
    full = {"doc_type": "correspondence", "stage": "archived", "extracted_data": {"sender": "A. Smith"}}
    status = {"outcome": "wrong_archive", "class": "correspondence"}
    with pytest.raises(gate_causes.ScorerError):
        gate_causes._field_scores(row, full)
    assert gate_causes.primary_cause({"row": row, "item": {"pred": full}}, status) == "mechanism:scorer_error"
    with pytest.raises(gate_causes.ScorerError):  # gold_audit reads the gate's scorer on a full row, as before
        specialist_disagreements(row, {"pred": full}, frozenset({"sender"}))
    # the same labels on a core row: nothing requested is labelled, so nothing is diagnosed
    core = {**full, sh.FIELDS_REQUESTED: ["sender"], sh.CORE_MARKER_KEY: "v1"}
    assert gate_causes._field_scores(row, core) == {}
    assert sh.no_requested_truth("correspondence", EXTRAS_ONLY, ["sender"], "v1")
    assert not sh.no_requested_truth("correspondence", EXTRAS_ONLY, ["sender"], None)
    assert not sh.no_requested_truth("correspondence", {"sender": "A. Smith"}, ["sender"], "v1")


def test_merger_entity_check_ignores_unrequested_fields():
    from mailroom_sandbox.job import merger_entities

    row = {"id": "DOC-m", "doc_text": "Agreement and Plan of Merger governed by Delaware law, Parent Inc."}
    labels = {"governing_law": {"value": "Delaware"}, "acquirer": {"value": "Parent Inc."}}
    extracted = {"governing_law": "New York", "acquirer": "Parent Inc."}
    full = merger_entities._score_doc(row, {"extracted_data": extracted}, labels)
    assert set(full) == {"governing_law", "acquirer"} and full["governing_law"] < 1.0
    core = merger_entities._score_doc(row, {"extracted_data": extracted, sh.FIELDS_REQUESTED: ["acquirer", "target"],
                                            sh.CORE_MARKER_KEY: "v1"}, labels)
    assert core == {"acquirer": 1.0}


# --- a misclassified core row: scored on its true class's core, a zero like a full row, never None -----------

#: The stored class key beside the request record (``schema_extensions.CLASS_KEY``), written literally here so
#: a store that renames it fails these tests.
CLASS_KEY = "schema_fields_class"
LETTER_CORE = ["communication_date", "recipient", "sender"]
CLAIM_TRUTH = {"claim_number": "C-1", "policy_number": "P-9", "date_of_loss": "2020-01-02",
               "insured_party": "Jane Roe"}
READ_AS_LETTER = {"sender": "Acme Mutual", "recipient": "Jane Roe", "communication_date": "2020-02-01"}


def _letter_record(**over):
    return {"extracted_data": dict(READ_AS_LETTER), sh.FIELDS_REQUESTED: list(LETTER_CORE),
            sh.CORE_MARKER_KEY: "v1", CLASS_KEY: "correspondence", **over}


def test_misclassified_core_row_scores_zero_not_none():
    """An insurance claim read as correspondence scores 0.0 on a core row, as on a full row, never None."""
    from mailroom_sandbox.eval.runners import _score_pipeline_extraction

    row = {"id": "DOC-w", "expected_doc_class": "insurance_claim", "expected_fields": dict(CLAIM_TRUTH)}
    full = _score_pipeline_extraction(row, {"extracted_data": dict(READ_AS_LETTER)})
    assert full["overall_extraction_score"] == 0.0 and full["extraction_f1"] == 0.0
    core = _score_pipeline_extraction(row, _letter_record())
    assert core["overall_extraction_score"] == 0.0
    assert core["extraction_f1"] == 0.0
    # scored on the true class's class core: every claim label it carries is a miss, none is not_requested
    assert core["field_scores"] == {name: 0.0 for name in CLAIM_TRUTH}
    assert not (core.get("subclass_unscored") or {})
    assert "SHF-035" in core["scoring_hotfixes"]


def test_misclassified_core_row_with_only_non_core_truth_is_zero_not_none():
    """Truth on the true class's add-on fields only: a wrong-class read is still a zero, never unscored."""
    from mailroom_sandbox.eval.runners import _score_pipeline_extraction

    row = {"id": "DOC-x", "expected_doc_class": "insurance_claim",
           "expected_fields": {"insurer": "Acme Mutual", "claim_type": "Auto"}}
    core = _score_pipeline_extraction(row, _letter_record())
    assert core["overall_extraction_score"] == 0.0


def test_misclassified_core_row_scope_is_the_true_class_core():
    from mailroom_sandbox.core_fields import core_field_names, read_core_fields

    lists, _ = read_core_fields()
    claim_core = core_field_names(lists, "insurance_claim", None, confident=False)
    assert sh.FIELDS_CLASS == schema_extensions.CLASS_KEY == CLASS_KEY
    assert sh.requested_fields("insurance_claim", LETTER_CORE, "v1", "correspondence") == claim_core
    contract_core = core_field_names(lists, "contract", None, confident=False)
    assert sh.requested_fields("contract", ["parties"], "v1", "merger_agreement") == (
        contract_core | sh.CORE_CLAUSE_FIELDS["contract"])
    # the stored class matches, is absent (older core output) or the row is not a core row: as before
    assert sh.requested_fields("insurance_claim", REQUESTED, "v1", "insurance_claim") == frozenset(REQUESTED)
    assert sh.requested_fields("insurance_claim", LETTER_CORE, "v1") == frozenset(LETTER_CORE)
    assert sh.requested_fields("insurance_claim", LETTER_CORE, None, "correspondence") is None


def test_correct_class_core_row_unchanged_by_the_stored_class():
    from mailroom_sandbox.eval.runners import _score_pipeline_extraction

    row = {"id": "DOC-c", "expected_doc_class": "insurance_claim",
           "expected_fields": {"claim_number": "C-1", "insurer": "Acme Mutual"}}
    extracted = {"claim_number": "C-1", "insurer": "Other Insurer"}
    core = {"extracted_data": extracted, sh.FIELDS_REQUESTED: REQUESTED, sh.CORE_MARKER_KEY: "v1"}
    assert _score_pipeline_extraction(row, {**core, CLASS_KEY: "insurance_claim"}) == (
        _score_pipeline_extraction(row, core))
    # an older core row without the stored class keeps today's result, None included
    old = _score_pipeline_extraction({**row, "expected_fields": dict(CLAIM_TRUTH)},
                                     {k: v for k, v in _letter_record().items() if k != CLASS_KEY})
    assert old["overall_extraction_score"] is None


def test_full_row_unchanged_by_a_stored_class():
    """A stored class without the core marker is no core row: the full row scores exactly as before."""
    from mailroom_sandbox.eval.runners import _score_pipeline_extraction

    row = {"id": "DOC-f", "expected_doc_class": "insurance_claim", "expected_fields": dict(CLAIM_TRUTH)}
    plain = _score_pipeline_extraction(row, {"extracted_data": dict(READ_AS_LETTER)})
    assert _score_pipeline_extraction(row, {"extracted_data": dict(READ_AS_LETTER), CLASS_KEY: "correspondence"}) == plain
    assert "SHF-035" not in plain["scoring_hotfixes"]


def test_gate_counts_a_misclassified_core_row_on_its_true_class_core():
    from mailroom_sandbox.job import gate

    row = {"id": "DOC-g2", "expected_doc_class": "insurance_claim",
           "expected_fields": {**CLAIM_TRUTH, "adjuster": "Jane Adjuster"}}
    assert gate.labelled_count(row, "insurance_claim", pred=_letter_record()) == len(CLAIM_TRUTH)
    assert gate._request_record(_letter_record())[CLASS_KEY] == "correspondence"


def test_a_rebuilt_core_list_is_read_again_in_the_same_process(tmp_path, monkeypatch):
    """Hot reload: a misclassified core row is scored on the list as it is now, not on a list an earlier
    run cached in this process (the cache is keyed by the file's bytes, not its name)."""
    import json as _json

    from mailroom_sandbox import core_fields

    lists, _sha = core_fields.read_core_fields(core_fields.list_path("v2"))
    path = tmp_path / "core_fields_v2.json"
    path.write_text(_json.dumps(lists), encoding="utf-8")
    monkeypatch.setattr(sh, "data_path", lambda rel: path if rel == sh.CORE_LISTS["v2"] else None)
    monkeypatch.setattr(sh, "_CORE_LIST_CACHE", {})
    before = sh._class_core("contract", "v2")
    assert "document_name" not in before
    lists["classes"]["contract"]["core"]["document_name"] = {"type": "name", "reason": "rebuilt"}
    path.write_text(_json.dumps(lists), encoding="utf-8")
    assert sh._class_core("contract", "v2") == before | {"document_name"}
