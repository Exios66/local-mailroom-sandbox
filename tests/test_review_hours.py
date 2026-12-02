"""Review-hours readout (HF-061 Task 3). Network-free; fixture runs only."""
from __future__ import annotations

import importlib.util
import json
from pathlib import Path

from mailroom_sandbox import review_scope as rs

_SPEC = importlib.util.spec_from_file_location("review_hours", Path(__file__).parents[1] / "scripts" / "review_hours.py")
review_hours = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(review_hours)
COST = rs.load_review_cost()


def _item(doc, stage, *, scope=None, fields=(), field_scores=None, q=1.0, cls_ok=1.0, flags=None):
    pred = {"stage": stage, "doc_type": "contract", "judge_verdict": "partial", "review_causes": ["judge_partial"]}
    if scope is not None:
        pred.update(review_scope=scope, review_fields=list(fields))
    if flags is not None:
        pred["judge_flagged_fields"] = flags
    return {"item_id": doc, "pred": pred,
            "score": {"class_correct": cls_ok, "overall_extraction_score": q, "field_scores": field_scores or {}}}


def test_summary_counts_and_hours_on_a_fixture_run():
    items = [_item("A", "archived"), _item("B", "review", scope="document"),
             _item("C", "review", scope="fields", fields=["parties", "term_length"], field_scores={"parties": 0.5})]
    out = review_hours.summarize(items, {"A": 3000, "B": 15000, "C": 15000}, COST)
    fields = rs.schema_field_count("contract", None)
    full = 3 + 10 + fields
    assert (out["documents"], out["archive"], out["document_reviews"], out["field_checks"]) == (3, 1, 1, 1)
    assert out["hours_per_100"]["1"] == round((full + 4) / 60 / 3 * 100, 2)
    assert out["field_check_miss_rate"] == 0.0
    assert out["wrong_archives"] == 0 and out["cost_sha256"] == COST["sha256"]


def test_miss_rate_counts_an_unflagged_wrong_field():
    items = [_item("C", "review", scope="fields", fields=["parties"], field_scores={"parties": 0.5, "term_length": 0.5})]
    assert review_hours.summarize(items, {"C": 100}, COST)["field_check_miss_rate"] == 1.0


def test_a_recorded_run_without_flags_is_all_full_reviews():
    items = [_item("A", "review"), _item("B", "review"), _item("C", "archived", q=0.5)]
    out = review_hours.summarize(items, {}, COST)
    assert (out["document_reviews"], out["field_checks"], out["wrong_archives"]) == (2, 0, 1)
    assert out["field_check_miss_rate"] is None



def test_unscored_field_checks_and_archives_are_counted_apart():
    items = [_item("C", "review", scope="fields", fields=["parties"]),
             _item("D", "review", scope="fields", fields=["parties"], field_scores={"term_length": 0.5}),
             _item("E", "archived", q=None), _item("F", "archived", q=0.0)]
    out = review_hours.summarize(items, {}, COST)
    assert (out["field_checks"], out["field_checks_unscored"], out["field_check_miss_rate"]) == (2, 1, 1.0)
    assert (out["wrong_archives"], out["archives_unscored"], out["archived_correct"]) == (1, 1, 0)
    only_unscored = review_hours.summarize([items[0]], {}, COST)
    assert only_unscored["field_check_miss_rate"] is None

def test_pair_reports_only_shared_documents(tmp_path):
    def run(name, items):
        d = tmp_path / name
        d.mkdir()
        (d / "items.jsonl").write_text("".join(json.dumps(i) + "\n" for i in items))
        (d / "dataset.jsonl").write_text("".join(json.dumps({"id": i["item_id"], "doc_text": "x" * 1500}) + "\n"
                                                 for i in items))
        return d

    base = run("base", [_item("A", "review"), _item("B", "review"), _item("Z", "review")])
    arm = run("arm", [_item("A", "archived"), _item("B", "review", scope="fields", fields=["parties"])])
    out = review_hours.pair(base, arm, COST)
    assert out["shared_documents"] == 2
    assert out["base"]["documents"] == out["arm"]["documents"] == 2
    assert out["change"]["document_reviews"] == -2 and out["change"]["field_checks"] == 1


def test_parked_documents_are_scored_post_hoc_by_cause(tmp_path):
    ok = _item("A", "review", q=0.95)
    ok["pred"]["extracted_data"] = {"parties": ["X"]}
    bad = _item("B", "review", q=0.5, field_scores={"parties": 0.5, "term_length": 1.0})
    bad["pred"].update(extracted_data={"parties": ["Y"]}, judge_flagged_fields=["parties"])
    early = _item("C", "review", cls_ok=0.0)
    early["pred"].update(review_causes=["reviewer_low_confidence"], reviewer_doc_type="corporate_record",
                         reviewer_confidence=0.66)
    blank = _item("D", "review")
    blank["pred"]["review_causes"] = ["reviewer_low_confidence"]
    out = review_hours.parked_posthoc([ok, bad, early, blank, _item("E", "archived")],
                                      {"C": "corporate_record", "D": "contract"})
    assert (out["parked"], out["needed"], out["avoidable"], out["unscored"]) == (4, 2, 1, 1)
    assert out["by_cause"]["judge_partial"] == {"needed": 1, "avoidable": 1, "unscored": 0}
    assert out["by_cause"]["reviewer_low_confidence"] == {"needed": 1, "avoidable": 0, "unscored": 1}
    assert out["reviewer_low_confidence"] == {"scored": 1, "reviewer_correct": 1, "confidences": [0.66]}
    row = next(r for r in out["rows"] if r["id"] == "B")
    assert row["fields_below_bar"] == ["parties"] and row["flagged_fields"] == ["parties"]


def test_the_cli_writes_one_line_per_parked_document(tmp_path, capsys):
    d = tmp_path / "run"
    d.mkdir()
    items = [_item("A", "review"), _item("B", "archived")]
    (d / "items.jsonl").write_text("".join(json.dumps(i) + "\n" for i in items))
    (d / "dataset.jsonl").write_text("".join(json.dumps({"id": i["item_id"], "expected_doc_class": "contract",
                                                         "doc_text": "x"}) + "\n" for i in items))
    out = tmp_path / "parked.jsonl"
    assert review_hours.main([str(d), "--parked", "--parked-out", str(out)]) == 0
    lines = [json.loads(x) for x in out.read_text().splitlines()]
    assert [(r["run"], r["id"], r["outcome"]) for r in lines] == [(str(d), "A", "unscored")]
    assert "parked " in capsys.readouterr().out


def test_the_source_line_names_runs_with_and_without_a_shared_stem():
    sha = "400a4b5b5716" + "0" * 52
    assert review_hours.source_line(["rb1-r13b-at-base", "rb1-r13b-best"], sha) == (
        "Runs rb1-r13b-{at-base, best}; minutes model 400a4b5b5716")
    # No shared hyphenated stem: every id in full (a first-letter prefix once cut "At-base" to "t-base").
    assert review_hours.source_line(["At-base", "Rc18-best"], sha) == "Runs At-base, Rc18-best; minutes model 400a4b5b5716"
    assert review_hours.source_line(["at-base", "at-best"], sha) == "Runs at-{base, best}; minutes model 400a4b5b5716"
    assert review_hours.source_line(["solo-run"], sha) == "Runs solo-run; minutes model 400a4b5b5716"
