"""Park root-cause diagnosis: each root, the judge-request grading and the figures."""
from __future__ import annotations

from mailroom_sandbox import park_diagnosis as pd
from mailroom_sandbox import park_diagnosis_figures as pf
from mailroom_sandbox.figure_style import lint_svg


def _item(doc_id, *, stage="review", causes=("judge_partial",), q=0.95, fields=None, findings="",
          flagged=None, class_ok=1.0, extracted=None):
    fields = fields or {"record_type": 1.0, "effective_date": 1.0}
    pred = {"stage": stage, "review_causes": list(causes), "judge_verdict": "partial",
            "extracted_data": extracted or {k: "v" for k in fields} | {"reasoning": {}},
            "judge_flagged_fields": flagged,
            "extraction_attempt_history": [{"judge_verdict": "partial", "judge_findings": [findings]}]}
    return {"item_id": doc_id, "ok": True, "pred": pred,
            "score": {"class_correct": class_ok, "overall_extraction_score": q, "field_scores": fields}}


def _row(doc_id, cls="corporate_record", labels=None):
    return {"id": doc_id, "expected_doc_class": cls, "expected_subclass": "charter_amendment",
            "expected_fields": labels or {}}


def test_each_root_cause():
    low = {"record_type": 1.0, "effective_date": 0.0}
    cases = {
        "P5": _item("a", findings="`record_type` should be other"),
        "P3": _item("b", q=0.6, fields=low, findings="`effective_date` is missing"),
        "P4": _item("c", q=0.6, fields=low, findings="`record_type` should be other"),
        "P2": _item("d", causes=("reviewer_low_confidence",)),
        "P7": _item("e", causes=("below_archive_floor",), q=0.6, fields=low),
        "P1": _item("f", class_ok=0.0),
        "M4": _item("g", stage="archived", q=0.6, fields=low),
        "M1": _item("h", stage="archived", class_ok=0.0),
    }
    for code, item in cases.items():
        assert pd.diagnose_item(item, _row(item["item_id"]))["code"] == code, code
    assert pd.diagnose_item(_item("i", stage="archived"), _row("i")) is None  # archived and right


def test_flags_count_as_requests_and_fields_are_graded():
    item = _item("a", q=0.6, fields={"record_type": 1.0, "effective_date": 0.0, "jurisdiction": 0.5},
                 findings="`record_type` and `intent` are wrong", flagged=["effective_date"],
                 extracted={"record_type": "x", "effective_date": None, "jurisdiction": "y", "intent": "z"})
    d = pd.diagnose_item(item, _row("a"))
    assert d["code"] == "P3"
    assert (d["asked_true"], d["asked_false"], d["asked_unscored"], d["missed"]) == \
        (["effective_date"], ["record_type"], ["intent"], ["jurisdiction"])


def test_label_artifacts_make_a_misarchive_an_artifact():
    fields = {"sender": 0.5, "intent": 0.0}
    item = _item("a", stage="archived", q=0.7, fields=fields,
                 extracted={"sender": "Paul Parrish", "intent": "update"})
    d = pd.diagnose_item(item, _row("a", "correspondence", {"sender": "Paul", "intent": "press_communication"}))
    assert d["code"] == "M2" and d["artifacts"] == {"sender": "label_is_part_of_value", "intent": "content_vs_carrier"}
    assert pd.label_artifact("correspondence", "sender", "Paul", "Paul Parrish") is None  # longer label: real


def _summary():
    low = {"record_type": 1.0, "effective_date": 0.0}
    items = [_item("a", findings="`record_type` should be other"),
             _item("b", q=0.6, fields=low, findings="`effective_date` is missing"),
             _item("c", stage="archived", q=0.6, fields=low)]
    return pd.summarize(pd.diagnose(items, {i["item_id"]: _row(i["item_id"]) for i in items}))


def test_summary_and_titles():
    s = _summary()
    assert (s["parks"], s["misarchives"], s["avoidable_parks"]) == (2, 1, 1)
    assert s["judge_requests"]["corporate_record"] == {"asked_true": 1, "asked_false": 1, "asked_unscored": 0}
    assert pf.roots_title(s) == "1 of 2 parks were avoidable, 1 of them judge false alarms"
    assert pf.requests_title(s) == "Only 1 of 2 fields the judge named were wrong by the labels"
    assert pf.missed_title(s) == "The judge named 1 of 2 fields below 0.9; it misses effective date most"
    assert pf.pooled([s, s])["parks"] == 4


def test_figures_are_lint_clean_and_deterministic():
    s = _summary()
    first, second = pf.build(s, source="Run run-a"), pf.build(s, source="Run run-a")
    assert first == second and set(first) == {"roots.svg", "requests.svg", "missed.svg", "figure-data.csv"}
    for name, content in first.items():
        if name.endswith(".svg"):
            assert lint_svg(content) == [], name
    assert first["figure-data.csv"].splitlines()[0] == "class,field,asked_true,asked_false,asked_unscored,missed"


def _script():
    import importlib.util
    from pathlib import Path

    spec = importlib.util.spec_from_file_location("park_diagnosis_script",
                                                  Path(__file__).parents[1] / "scripts" / "park_diagnosis.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_the_script_refuses_a_run_without_its_records(tmp_path):
    import pytest

    script = _script()
    with pytest.raises(SystemExit, match="items.jsonl"):
        script.main([str(tmp_path)])


def test_the_script_reads_records_with_unicode_line_separators(tmp_path):
    import json

    run = tmp_path / "run-a"
    run.mkdir()
    (run / "items.jsonl").write_text(json.dumps({"item_id": "A"}) + "\n", encoding="utf-8")
    (run / "dataset.jsonl").write_text(json.dumps({"id": "A", "doc_text": "one two"}, ensure_ascii=False) + "\n",
                                       encoding="utf-8")
    items, rows = _script().load(str(run))
    assert rows["A"]["doc_text"] == "one two" and [i["item_id"] for i in items] == ["A"]


def test_the_script_names_runs_apart_and_cites_them_in_full(tmp_path):
    script = _script()
    a, b = tmp_path / "x" / "rescore", tmp_path / "y" / "rescore"
    a.mkdir(parents=True)
    b.mkdir(parents=True)
    assert script._names([str(a), str(b)]) == ["x/rescore", "y/rescore"]
    assert script.source_line(["rb1-at-base", "rb1-at-ff"]) == "Runs rb1-at-{base, ff}"
    # No shared hyphenated stem: every name in full (a first-letter prefix once cut "At-base" to "t-base").
    assert script.source_line(["At-base", "Ab-best"]) == "Runs At-base, Ab-best"
