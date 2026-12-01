"""SHF-025: a merger ``agreement_date`` (a sandbox schema extension) is scored as a date.

The Dojo pin and the vendored pipeline model do not carry the field. The headline scores it where
the truth labels it and the prediction carries the key; the raw side never does. Network-free.
"""
from __future__ import annotations

import pytest

from mailroom_sandbox import scoring_hotfixes as sh
from mailroom_sandbox.eval.scoring import merger_schema_labelled, score_extraction_row, suite_for_doc_type
from mailroom_sandbox.job.gate_causes import _field_scores, extraction_miss

MAUD = '{"No-Shop":{"answer":"Yes","valid_classes":[]}}'
BASE = {"acquirer": "Alpha Corp", "target": "Beta Inc"}
TRUTH = {**BASE, "agreement_date": "2020-01-01"}


def _score(predicted, expected=TRUTH, sub="all_cash", **kwargs):
    return score_extraction_row("merger_agreement", predicted, expected, doc_text="x", expected_subclass=sub,
                                field_scores=True, **kwargs)


def _stale(monkeypatch, fix_id="SHF-025"):
    fix = next(f for f in sh.HOTFIXES if f.id == fix_id)
    stale = sh.ScoringHotfix(fix.id, fix.layer, tuple((t, "0" * 64) for t, _ in fix.targets), fix.upstream, fix.summary)
    monkeypatch.setattr(sh, "HOTFIXES", tuple(stale if f.id == fix.id else f for f in sh.HOTFIXES))
    monkeypatch.setattr(sh, "_STATUS", {})


def test_shf025_is_registered_current_and_extraction_scoped():
    fix = next(f for f in sh.HOTFIXES if f.id == "SHF-025")
    assert sh.status(refresh=True)["SHF-025"] == "current"
    assert fix.layer == "dojo" and "llm-dojo-scoring" in fix.upstream
    assert "SHF-025" in sh.EXTRACTION_FIXES
    described = next(f for f in sh.describe()["fixes"] if f["id"] == "SHF-025")
    assert {t["target"] for t in described["targets"]} == {t for t, _ in fix.targets}


def test_the_pinned_dojo_suite_has_no_agreement_date_and_is_never_changed():
    before = dict(suite_for_doc_type("merger_agreement").field_types)
    assert "agreement_date" not in before
    _score({**BASE, "agreement_date": "2020-01-01"})
    assert dict(suite_for_doc_type("merger_agreement").field_types) == before


def test_a_correct_date_scores_and_the_raw_side_is_the_score_without_the_field():
    out = _score({**BASE, "agreement_date": "2020-01-01"})
    assert out["field_scores"] == {"acquirer": 1.0, "target": 1.0, "agreement_date": 1.0}
    assert out["overall_extraction_score"] == 1.0
    assert "SHF-025" in out["scoring_hotfixes"]
    assert "agreement_date" not in out["raw_dojo"]["field_scores"]
    assert out["raw_dojo"]["overall_extraction_score"] == 1.0


@pytest.mark.parametrize("value", ["2019-06-30", None])
def test_a_wrong_or_missing_date_lowers_the_headline_only(value):
    out = _score({**BASE, "agreement_date": value})
    without = _score(BASE, BASE)
    assert out["field_scores"]["agreement_date"] == 0.0
    assert out["overall_extraction_score"] < 1.0
    assert "overall_extraction_score" in out["scoring_hotfixes_changed"]
    # the raw Dojo-pin number is what the row scored before the field existed
    assert out["raw_dojo"]["overall_extraction_score"] == without["raw_dojo"]["overall_extraction_score"] == 1.0
    assert "agreement_date" not in out["raw_dojo"]["field_scores"]


def test_the_field_is_scored_as_a_date_not_as_text():
    out = _score({**BASE, "agreement_date": "January 1, 2020"})
    assert out["field_scores"]["agreement_date"] == 1.0


@pytest.mark.parametrize("expected", [
    BASE,                                                                  # no key
    {**BASE, "agreement_date": None},                                      # unlabeled
    {**BASE, "agreement_date": None, "gt_presence": '{"agreement_date": "pending_annotation"}'},
])
def test_a_row_without_the_label_scores_exactly_as_before(expected):
    stated = _score({**BASE, "agreement_date": "2020-01-01"}, expected)
    silent = _score(BASE, BASE)
    assert "agreement_date" not in stated["field_scores"]
    for key in ("overall_extraction_score", "extraction_f1", "field_scores", "n_targeted"):
        assert stated.get(key) == silent.get(key), key
    assert stated["raw_dojo"]["overall_extraction_score"] == silent["raw_dojo"]["overall_extraction_score"]
    assert "agreement_date" not in (stated.get("subclass_unscored") or {})


def test_an_extraction_never_asked_for_the_field_is_unscored_and_named():
    """A fallback extraction keeps the vendored class schema, so its prediction has no such key."""
    out = _score(BASE)
    assert out["field_scores"] == {"acquirer": 1.0, "target": 1.0}
    assert out["overall_extraction_score"] == 1.0
    assert out["subclass_unscored"]["agreement_date"] == sh.EXTENSION_NOT_REQUESTED


def test_a_documented_absence_makes_a_stated_date_a_hallucination():
    expected = {**BASE, "agreement_date": None, "gt_presence": '{"agreement_date": "schema_documented_absence"}'}
    stated = _score({**BASE, "agreement_date": "2020-01-01"}, expected)
    silent = _score({**BASE, "agreement_date": None}, expected)
    assert stated["hallucinated_fields"] == ["agreement_date"]
    assert silent["n_hallucinated"] == 0 and silent["n_documented_absent"] == 1
    assert stated["extraction_precision"] < silent["extraction_precision"]
    assert stated["raw_dojo"]["overall_extraction_score"] == silent["raw_dojo"]["overall_extraction_score"]


def test_a_row_labelled_only_on_the_date_is_schema_labelled_with_maud_beside():
    expected = {"agreement_date": "2020-01-01", "maud_clause_labels": MAUD}
    assert merger_schema_labelled(expected)
    out = _score({"agreement_date": "2020-01-01", "maud_clauses": ["No-Shop: No"]}, expected)
    assert out["merger_schema_headline"] is True and out["scoring_method"].endswith("+merger_schema")
    assert out["overall_extraction_score"] == 1.0 and out["maud_accuracy"] == 0.0
    assert out["raw_dojo"]["overall_extraction_score"] == 0.0  # raw keeps the MAUD headline
    # never asked: nothing on the schema is scored, so the MAUD headline stands
    fallback = _score({"maud_clauses": ["No-Shop: No"]}, expected)
    assert "merger_schema_headline" not in fallback
    assert fallback["overall_extraction_score"] == fallback["maud_accuracy"]


def test_other_classes_are_untouched():
    assert sh.drop_schema_extensions("contract", {"agreement_date": "2020-01-01"}, {"agreement_date": "x"}) == (
        {"agreement_date": "2020-01-01"}, {"agreement_date": "x"})
    suite = suite_for_doc_type("contract")
    same, expected, predicted, notes = sh.score_schema_extensions(
        "contract", suite, {"agreement_date": "2020-01-01"}, {"agreement_date": "2020-01-01"})
    assert same is suite and expected == predicted == {"agreement_date": "2020-01-01"} and notes == {}


def test_the_gate_counts_and_diagnoses_the_label():
    from mailroom_sandbox.job import gate

    row = {"id": "DOC-x", "expected_doc_class": "merger_agreement", "expected_subclass": "all_cash",
           "expected_fields": {"target": "Target Co", "agreement_date": "2020-01-01", "maud_clause_labels": MAUD}}
    assert "agreement_date" in gate.scored_fields("merger_agreement")
    assert "agreement_date" not in gate.scored_fields("correspondence")
    assert gate.labelled_count(row, "merger_agreement") == 2
    wrong = {"extracted_data": {"target": "Target Co", "agreement_date": "the first of January"}}
    assert _field_scores(row, wrong) == {"target": 1.0, "agreement_date": 0.0}
    assert extraction_miss(row, wrong) == "date_format"
    assert extraction_miss(row, {"extracted_data": {"target": "Target Co", "agreement_date": None}}) == "missing_field"
    # never asked: the diagnosis leaves the field out, as the headline does
    assert _field_scores(row, {"extracted_data": {"target": "Target Co"}}) == {"target": 1.0}
    only = {**row, "expected_fields": {"agreement_date": "2020-01-01", "maud_clause_labels": MAUD}}
    assert gate.labelled_count(only, "merger_agreement") == 1 and not gate.unit_scored(only, "merger_agreement")


def test_a_stale_fix_scores_the_row_as_the_pin_does(monkeypatch):
    from mailroom_sandbox.job import gate

    _stale(monkeypatch)
    out = _score({**BASE, "agreement_date": "2019-06-30"})
    assert "SHF-025" not in out["scoring_hotfixes"]
    assert out["field_scores"] == {"acquirer": 1.0, "target": 1.0}
    assert out["overall_extraction_score"] == out["raw_dojo"]["overall_extraction_score"] == 1.0
    assert not merger_schema_labelled({"agreement_date": "2020-01-01", "maud_clause_labels": MAUD})
    assert "agreement_date" not in gate.scored_fields("merger_agreement")
    row = {"id": "DOC-x", "expected_doc_class": "merger_agreement", "expected_subclass": "all_cash",
           "expected_fields": {"target": "Target Co", "agreement_date": "2020-01-01", "maud_clause_labels": MAUD}}
    assert _field_scores(row, {"extracted_data": {"target": "Target Co", "agreement_date": "x"}}) == {"target": 1.0}
    monkeypatch.setattr(sh, "_STATUS", {})


def test_outside_a_hotfixed_block_the_field_is_not_scored():
    from mailroom_sandbox.eval.scoring import _score_extraction_row_once

    out = _score_extraction_row_once("merger_agreement", {**BASE, "agreement_date": "2019-06-30"}, dict(TRUTH),
                                     "x", None, "all_cash", field_scores=True)
    assert out["field_scores"] == {"acquirer": 1.0, "target": 1.0}
    assert out["extra_schema_keys"] == []


# --- the per-row request record (schema_extensions_requested) ---------------------------------------

def test_a_requested_field_whose_key_a_later_stage_dropped_scores_as_a_miss():
    """The record, not the key, says the specialist was asked: a dropped key is a miss, never 'not requested'."""
    out = _score(BASE, extensions_requested=["agreement_date"])
    assert out["field_scores"] == {"acquirer": 1.0, "target": 1.0, "agreement_date": 0.0}
    assert out["overall_extraction_score"] < 1.0
    assert "agreement_date" not in (out.get("subclass_unscored") or {})
    assert out["raw_dojo"]["overall_extraction_score"] == 1.0  # the raw side never scores the field
    nulled = _score({**BASE, "agreement_date": None}, extensions_requested=["agreement_date"])
    assert nulled["field_scores"] == out["field_scores"]


def test_a_recorded_not_requested_field_stays_unscored_whatever_the_prediction_carries():
    for predicted in (BASE, {**BASE, "agreement_date": "2019-06-30"}):
        out = _score(predicted, extensions_requested=[])
        assert out["field_scores"] == {"acquirer": 1.0, "target": 1.0}
        assert out["overall_extraction_score"] == 1.0
        assert out["subclass_unscored"]["agreement_date"] == sh.EXTENSION_NOT_REQUESTED


@pytest.mark.parametrize("predicted", [BASE, {**BASE, "agreement_date": "2019-06-30"}, {**BASE, "agreement_date": None}])
def test_a_legacy_row_without_the_record_rescores_identically(predicted):
    """Rows written before the record existed keep the key-presence inference."""
    legacy = _score(predicted)
    assert _score(predicted, extensions_requested=None) == legacy
    assert ("agreement_date" in legacy["field_scores"]) is ("agreement_date" in predicted)


def test_the_pipeline_scorer_and_the_gate_diagnosis_read_the_record_from_the_stored_row():
    from mailroom_sandbox.eval.runners import _score_pipeline_extraction

    row = {"id": "DOC-x", "expected_doc_class": "merger_agreement", "expected_subclass": "all_cash",
           "expected_fields": dict(TRUTH)}
    asked = {"extracted_data": dict(BASE), sh.EXTENSIONS_REQUESTED: ["agreement_date"]}
    scored = _score_pipeline_extraction(row, asked)
    assert scored["overall_extraction_score"] < 1.0
    assert "agreement_date" not in (scored.get("subclass_unscored") or {})
    assert _field_scores(row, asked) == {"acquirer": 1.0, "target": 1.0, "agreement_date": 0.0}
    assert extraction_miss(row, asked) == "missing_field"
    never = {"extracted_data": {**BASE, "agreement_date": "2019-06-30"}, sh.EXTENSIONS_REQUESTED: []}
    assert _score_pipeline_extraction(row, never)["overall_extraction_score"] == 1.0
    assert _field_scores(row, never) == {"acquirer": 1.0, "target": 1.0}
    legacy = {"extracted_data": dict(BASE)}
    assert _score_pipeline_extraction(row, legacy)["overall_extraction_score"] == 1.0


def test_the_gate_counts_an_extension_label_only_where_the_scorer_scores_it():
    """A row labelled only on agreement_date plus MAUD keeps its MAUD unit when the field is not scored."""
    from mailroom_sandbox.job import gate

    row = {"id": "DOC-y", "expected_doc_class": "merger_agreement", "expected_subclass": "all_cash",
           "expected_fields": {"agreement_date": "2020-01-01", "maud_clause_labels": MAUD}}
    for fallback in ({"extracted_data": {"maud_clauses": ["No-Shop: Yes"]}, sh.EXTENSIONS_REQUESTED: []},
                     {"extracted_data": {"maud_clauses": ["No-Shop: Yes"]}}):  # recorded, and a legacy row
        assert gate.unit_scored(row, "merger_agreement", pred=fallback)
        assert gate.labelled_count(row, "merger_agreement", pred=fallback) == 1  # the MAUD category
        assert gate.labelled_count(row, "merger_agreement", hotfixed=False, pred=fallback) == 1
        assert extraction_miss(row, fallback) == "maud_wrong"
        scored = score_extraction_row("merger_agreement", fallback["extracted_data"], row["expected_fields"],
                                      expected_subclass="all_cash",
                                      extensions_requested=fallback.get(sh.EXTENSIONS_REQUESTED))
        assert "merger_schema_headline" not in scored and scored["overall_extraction_score"] == scored["maud_accuracy"]
    asked = {"extracted_data": {"maud_clauses": ["No-Shop: Yes"]}, sh.EXTENSIONS_REQUESTED: ["agreement_date"]}
    assert not gate.unit_scored(row, "merger_agreement", pred=asked)
    assert gate.labelled_count(row, "merger_agreement", pred=asked) == 1  # the date, scored as a miss
    scored = score_extraction_row("merger_agreement", asked["extracted_data"], row["expected_fields"],
                                  expected_subclass="all_cash", extensions_requested=["agreement_date"])
    assert scored["merger_schema_headline"] is True and scored["overall_extraction_score"] == 0.0
    # without a prediction (corpus selection before a run) the label still counts, as before
    assert gate.labelled_count(row, "merger_agreement") == 1 and not gate.unit_scored(row, "merger_agreement")


def test_the_gate_status_agrees_with_the_scorer_on_a_fallback_extraction():
    from mailroom_sandbox.job import gate

    row = {"id": "DOC-y", "expected_doc_class": "merger_agreement", "expected_subclass": "all_cash",
           "expected_fields": {"agreement_date": "2020-01-01", "maud_clause_labels": MAUD}}
    pred = {"doc_type": "merger_agreement", "stage": "archived", "extracted_data": {"maud_clauses": ["No-Shop: Yes"]},
            sh.EXTENSIONS_REQUESTED: []}
    status = gate._status({"row": row, "item": {"pred": pred}}, gate.Bars(min_labelled=1))
    assert status["labelled"] == 1 and "labelled_raw" not in status
    assert status["score"] == 1.0  # the MAUD headline, as the scorer reports it


def test_items_jsonl_keeps_the_unscored_fields_and_the_false_positives_without_moving_a_score():
    """``pipeline_item_score`` persists ``subclass_unscored`` (the "not requested" note included) and
    ``hallucinated_fields`` beside the numbers; every numeric value is the one it stored before."""
    from mailroom_sandbox.eval.runners import _score_pipeline_extraction, pipeline_item_score

    row = {"id": "DOC-x", "expected_doc_class": "merger_agreement", "expected_subclass": "all_cash",
           "expected_stage": "archived",
           "expected_fields": {**BASE, "agreement_date": "2020-01-01", "merger_sub": None,
                               "gt_presence": '{"merger_sub": "schema_documented_absence"}'}}
    result = {"doc_type": "merger_agreement", "doc_subclass": "all_cash", "stage": "archived",
              "extracted_data": {**BASE, "merger_sub": ["Gamma Sub"]}, sh.EXTENSIONS_REQUESTED: []}
    scored = _score_pipeline_extraction(row, result)
    item = pipeline_item_score(row, result, scored)
    assert item["subclass_unscored"] == scored["subclass_unscored"]
    assert item["subclass_unscored"]["agreement_date"] == sh.EXTENSION_NOT_REQUESTED
    assert item["hallucinated_fields"] == scored["hallucinated_fields"] == ["merger_sub"]
    for key, value in scored.items():
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            assert item[key] == value, key


def test_items_jsonl_stores_the_headline_field_scores_and_nothing_else_moves():
    """The stored item names the fields the headline scored; asking for them moves no number."""
    from mailroom_sandbox.eval.runners import _score_pipeline_extraction, pipeline_item_score

    row = {"id": "DOC-y", "expected_doc_class": "merger_agreement", "expected_subclass": "all_cash",
           "expected_stage": "archived", "expected_fields": {**TRUTH, "keywords": "merger, cash"}}
    result = {"doc_type": "merger_agreement", "doc_subclass": "all_cash", "stage": "archived",
              "extracted_data": {**BASE, "agreement_date": "2020-01-02"}, sh.EXTENSIONS_REQUESTED: ["agreement_date"]}
    scored = _score_pipeline_extraction(row, result)
    item = pipeline_item_score(row, result, scored)
    assert item["field_scores"] == scored["field_scores"]
    assert {"acquirer", "target", "agreement_date"} <= set(item["field_scores"])
    assert "keywords" not in item["field_scores"]
    plain = score_extraction_row("merger_agreement", result["extracted_data"], row["expected_fields"],
                                 expected_subclass="all_cash", doc_id="DOC-y",
                                 extensions_requested=["agreement_date"])
    for key, value in plain.items():
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            assert scored[key] == value, key
    assert scored["raw_dojo"]["overall_extraction_score"] == plain["raw_dojo"]["overall_extraction_score"]
