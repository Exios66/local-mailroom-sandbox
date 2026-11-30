"""Offline judge-policy evidence: first-verdict tables, recommendations and pooling refusals."""

from __future__ import annotations

import json

import pytest

from mailroom_sandbox.job import judge_policy as jp


def _rec(i, conf, verdict, quality, cls="correspondence"):
    return {"id": f"{cls}-{i}", "class": cls, "set": "dev", "attempt_no": 1,
            "confidence": conf, "verdict": verdict, "quality": quality}


def test_the_first_judged_attempt_is_the_one_the_judge_saw_first():
    history = [{"attempt_no": 1, "judge_verdict": None}, {"attempt_no": 2, "judge_verdict": "partial"},
               {"attempt_no": 3, "judge_verdict": "complete"}]
    assert jp.first_judged_attempt(history)["attempt_no"] == 2
    assert jp.first_judged_attempt([{"judge_verdict": "judge_error"}, {"judge_verdict": "skipped"}]) is None


def test_the_table_separates_catches_disturbs_and_passes():
    records = [_rec(0, 0.99, "partial", 0.5), _rec(1, 0.99, "partial", 0.95), _rec(2, 0.99, "complete", 0.6),
               _rec(3, 0.99, "complete", 1.0)]
    out = jp.evaluate_class(records, min_docs=1)
    assert (out["catches"], out["disturbs"], out["passes"]) == (1, 1, 1)
    assert out["judge_recall"]["k"] == 1 and out["judge_recall"]["n"] == 2
    assert out["flag_precision"]["n"] == 2


def test_a_judge_that_catches_nothing_above_a_band_is_skipped_there():
    # Below 0.95 the judge catches the bad reads; at or above it, it only disturbs good ones.
    records = ([_rec(i, 0.90, "partial", 0.4) for i in range(3)]
               + [_rec(10 + i, 0.97, "partial", 0.95) for i in range(4)]
               + [_rec(20 + i, 0.99, "complete", 1.0) for i in range(8)])
    out = jp.evaluate_class(records, min_docs=10)
    rec = out["recommendation"]
    assert rec["policy"] == "skip_above_band" and rec["judge_band_high"] == 0.97
    assert rec["docs_above"] == 12 and rec["reviews_or_repairs_avoided"] == 4 and rec["below_bar_above_band"] == 0
    snippet = jp.yaml_snippet({"correspondence": out})
    assert "correspondence: {judge_above_band: false, judge_band_high: 0.97}" in snippet


def test_a_band_where_the_judge_still_catches_is_never_recommended():
    records = [_rec(i, 0.99, "partial", 0.4) for i in range(6)] + [_rec(10 + i, 0.99, "complete", 1.0) for i in range(6)]
    out = jp.evaluate_class(records, min_docs=10)
    assert out["recommendation"]["policy"] == "keep_judge"
    assert jp.yaml_snippet({"x": out}) is None


def test_a_judge_that_disturbs_as_much_as_it_catches_is_the_owners_decision():
    records = ([_rec(i, 0.99, "partial", 0.4) for i in range(3)] + [_rec(10 + i, 0.99, "partial", 0.95) for i in range(3)]
               + [_rec(20 + i, 0.99, "complete", 1.0) for i in range(6)])
    assert jp.evaluate_class(records, min_docs=10)["recommendation"]["policy"] == "owner_decision"


def test_a_small_class_gets_no_recommendation():
    out = jp.evaluate_class([_rec(i, 0.99, "complete", 1.0) for i in range(4)], min_docs=10)
    assert out["recommendation"]["policy"] == "insufficient_evidence"


def _run(run_id, model="qwen/qwen3.7-flash", guidance=True, records=()):
    return {"run_id": run_id, "judge": {"model": model, "class_guidance": guidance}, "records": list(records),
            "skipped": {}}


def test_runs_judged_by_different_models_are_never_pooled():
    with pytest.raises(jp.JudgePolicyError, match="different models"):
        jp.report([_run("a"), _run("b", model="other/model")])


def test_mixed_guidance_needs_an_explicit_pool():
    with pytest.raises(jp.JudgePolicyError, match="HF-039"):
        jp.report([_run("a", guidance=True), _run("b", guidance=False)])
    out = jp.report([_run("a", guidance=True), _run("b", guidance=False)], allow_mixed_guidance=True)
    assert out["class_guidance"] == [False, True]


def test_a_document_in_several_runs_counts_once():
    rec = _rec(0, 0.99, "complete", 1.0)
    out = jp.report([_run("a", records=[rec]), _run("b", records=[rec])], min_docs=1)
    assert out["docs"] == 1 and out["duplicates_dropped"] == 1


def test_records_keep_only_the_requested_sets_and_score_the_judged_attempt(monkeypatch):
    from mailroom_sandbox.job import pair_report

    seen = []

    def score(row, pred):
        seen.append(pred["extracted_data"])
        return pred["extracted_data"].get("q")

    monkeypatch.setattr(pair_report, "_score", score)
    history = [{"attempt_no": 1, "extraction_confidence": 0.99, "judge_verdict": "partial",
                "extracted_data": {"q": 0.4}},
               {"attempt_no": 2, "extraction_confidence": 0.99, "judge_verdict": "complete",
                "extracted_data": {"q": 1.0}}]

    def entry(i):
        return {"row": {"id": f"d{i}", "expected_doc_class": "correspondence"},
                "item": {"ok": True, "pred": {"stage": "archived", "extracted_data": {"q": 1.0},
                                              "extraction_attempt_history": history}}}

    arm = {"d0": entry(0), "d1": entry(1), "d2": entry(2)}
    records, skipped = jp.records_from_arm(arm, {"d0": "dev", "d1": "heldout", "d2": "calibration"})
    assert [r["id"] for r in records] == ["d0", "d2"]
    assert all(r["verdict"] == "partial" and r["quality"] == 0.4 for r in records)  # the first look, not the retry
    assert skipped == {"set:heldout": 1}


def test_the_script_refuses_heldout(capsys):
    import importlib.util
    from pathlib import Path

    path = Path(__file__).resolve().parents[1] / "scripts" / "judge_policy.py"
    spec = importlib.util.spec_from_file_location("judge_policy_script", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    assert mod.main(["--run", "x", "--sets", "dev,heldout"]) == 2
    assert "heldout" in capsys.readouterr().err


def test_a_failed_document_keeps_its_earlier_verdict(monkeypatch):
    from mailroom_sandbox.job import pair_report

    monkeypatch.setattr(pair_report, "_score", lambda row, pred: pred["extracted_data"].get("q"))
    history = [{"attempt_no": 1, "extraction_confidence": 0.95, "judge_verdict": "partial",
                "extracted_data": {"q": 0.5}}]
    arm = {"d0": {"row": {"id": "d0", "expected_doc_class": "contract"},
                  "item": {"ok": False, "error": "late failure",
                           "pred": {"stage": "error", "extraction_attempt_history": history}}},
           "d1": {"row": {"id": "d1", "expected_doc_class": "contract"}, "item": {"ok": False, "error": "x"}}}
    records, skipped = jp.records_from_arm(arm, {"d0": "dev", "d1": "dev"})
    assert [(r["id"], r["verdict"], r["quality"]) for r in records] == [("d0", "partial", 0.5)]
    assert skipped == {"no_pred": 1}


def test_the_judge_model_is_the_judges_own_never_the_engines():
    lock = {"engine": {"model": "engine-model"}, "agent_assignments": {"judge": {"model": "judge-model"}}}
    assert jp.judge_identity(lock)["model"] == "judge-model"
    routed = {"engine": {"model": "engine-model"}, "agent_routes": {"judge": {"model": "routed-judge"}}}
    assert jp.judge_identity(routed)["model"] == "routed-judge"
    with pytest.raises(jp.JudgePolicyError, match="no judge model"):
        jp.judge_identity({"engine": {"model": "engine-model"}})


def test_per_class_guidance_is_part_of_the_identity():
    judge = {"agent_assignments": {"judge": {"model": "m"}}}
    uniform = {**judge, "effective_confidence": {"judge_class_guidance": True,
                                                 "by_class": {"contract": {"judge_class_guidance": True},
                                                              "correspondence": {"low": 0.7}}}}
    assert jp.judge_identity(uniform)["class_guidance"] is True
    mixed = {**judge, "effective_confidence": {"judge_class_guidance": True,
                                               "by_class": {"contract": {"judge_class_guidance": False}}}}
    assert jp.judge_identity(mixed)["class_guidance"] == "per-class:default=on,contract=off"
    # Same per-class override, different inherited default: a different identity.
    flipped = {**judge, "effective_confidence": {"judge_class_guidance": False,
                                                 "by_class": {"contract": {"judge_class_guidance": True}}}}
    assert jp.judge_identity(flipped)["class_guidance"] == "per-class:default=off,contract=on"
    runs = [_run("a", guidance=True), _run("b", guidance=jp.judge_identity(mixed)["class_guidance"])]
    with pytest.raises(jp.JudgePolicyError, match="HF-039"):
        jp.report(runs)


def test_the_field_contract_is_part_of_the_identity_and_never_silently_pooled():
    judge = {"agent_assignments": {"judge": {"model": "m"}}}
    assert jp.judge_identity(judge)["field_contract"] is False  # a lock from before HF-041
    on = {**judge, "effective_confidence": {"judge_field_contract": True}}
    assert jp.judge_identity(on)["field_contract"] is True
    with_contract = {**_run("b"), "judge": {**_run("b")["judge"], "field_contract": True}}
    with pytest.raises(jp.JudgePolicyError, match="HF-041"):
        jp.report([_run("a"), with_contract])
    assert jp.report([_run("a"), with_contract], allow_mixed_guidance=True)["field_contract"] == [False, True]


def test_the_judges_reasoning_effort_is_part_of_the_identity_and_never_pooled():
    judge = {"agent_assignments": {"judge": {"model": "m"}}}
    assert jp.judge_identity(judge)["reasoning_effort"] == "none"  # the overlay's judge default
    reasoning = {**judge, "agent_knobs": {"judge": {"reasoning_effort": "medium"}}}
    assert jp.judge_identity(reasoning)["reasoning_effort"] == "medium"
    medium = {**_run("b"), "judge": {**_run("b")["judge"], "reasoning_effort": "medium"}}
    for allow in (False, True):
        with pytest.raises(jp.JudgePolicyError, match="reasoning effort"):
            jp.report([_run("a"), medium], allow_mixed_guidance=allow)
    assert jp.report([medium])["judge_reasoning_effort"] == "medium"


def test_the_identity_default_matches_the_overlays_judge_reasoning_effort():
    """A lock records only knob overrides, so the identity's default must be the overlay's."""
    import yaml

    from mailroom_sandbox.paths import config_dir

    overlay = yaml.safe_load((config_dir() / "taxonomy.overlay.yaml").read_text(encoding="utf-8"))
    assert overlay["agents"]["judge"]["reasoning_effort"] == jp.JUDGE_DEFAULT_REASONING_EFFORT


@pytest.mark.parametrize("state", ["prepared", "running", "paused"])
def test_an_unfinished_run_is_refused(tmp_path, state):
    run = tmp_path / "r1"
    run.mkdir()
    (run / "spec.lock.json").write_text(json.dumps({"run_id": "r1", "task": "pipeline"}), encoding="utf-8")
    (run / "checkpoint.json").write_text(json.dumps({"state": state}), encoding="utf-8")
    (run / "items.jsonl").write_text("", encoding="utf-8")
    with pytest.raises(jp.JudgePolicyError, match=state):
        jp.collect(run, activate=False)


def test_the_script_never_writes_inside_a_source_run(tmp_path, monkeypatch, capsys):
    import importlib.util
    from pathlib import Path

    path = Path(__file__).resolve().parents[1] / "scripts" / "judge_policy.py"
    spec = importlib.util.spec_from_file_location("judge_policy_script", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    run = tmp_path / "r1"
    run.mkdir()
    (run / "items.jsonl").write_text("evidence\n", encoding="utf-8")
    monkeypatch.setattr(mod.judge_policy, "collect", lambda r, **kw: {**_run("r1"), "path": str(run)})
    assert mod.main(["--run", str(run), "--out", str(run / "items.jsonl")]) == 2
    assert "inside source run" in capsys.readouterr().err
    assert (run / "items.jsonl").read_text(encoding="utf-8") == "evidence\n"
