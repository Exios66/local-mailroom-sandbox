"""Acceptance-rule attempt table: one row per document with every recorded attempt scored."""

from __future__ import annotations

import pytest

from mailroom_sandbox.job import acceptance_table as at
from mailroom_sandbox.job import pair_report


def _entry(doc_id, cls="insurance_claim", stage="archived", attempts=((1.0, "complete", 0.95),), causes=None):
    history = [{"attempt_no": i + 1, "kind": "extract" if i == 0 else "retry_extract",
                "extraction_confidence": conf, "judge_verdict": verdict, "extracted_data": {"q": q}}
               for i, (conf, verdict, q) in enumerate(attempts)]
    return {"row": {"id": doc_id, "expected_doc_class": cls, "expected_subclass": "property",
                    "gt_fields": {"a": 1, "b": 2}},
            "item": {"ok": True, "pred": {"stage": stage, "doc_subclass": "property", "review_causes": causes,
                                          "extracted_data": {"q": attempts[-1][2]},
                                          "extraction_attempt_history": history}}}


@pytest.fixture(autouse=True)
def _scorer(monkeypatch):
    monkeypatch.setattr(pair_report, "_score", lambda row, pred: pred["extracted_data"].get("q"))


def _rows(arm, sets_by_id, **kw):
    return at.rows_from_arm(arm, sets_by_id, run_id=kw.get("run_id", "r1"), routing={}, text_revision="cb1e8c98",
                            pre_hf041=False, prompts={})


def test_rows_keep_every_recorded_attempt_in_order():
    arm = {"d0": _entry("d0", stage="review", attempts=((None, None, 0.2), (0.96, "partial", 0.7),
                                                         (0.97, "complete", 0.93)))}
    rows, skipped = _rows(arm, {"d0": "dev"})
    assert not skipped
    (row,) = rows
    assert [a["attempt_no"] for a in row["attempts"]] == [1, 2, 3]
    assert [a["quality"] for a in row["attempts"]] == [0.2, 0.7, 0.93]
    assert all(isinstance(a["quality"], float) and a["gate_ok"] is True for a in row["attempts"])
    assert row["final_route"] == "review" and row["labelled_fields"] == 2 and row["subclass"] == "property"
    assert row["thresholds"] == {}


def test_heldout_and_pool_are_dropped():
    arm = {d: _entry(d) for d in ("d0", "d1", "d2")}
    rows, skipped = _rows(arm, {"d0": "dev", "d1": "heldout", "d2": "pool"})
    assert [r["id"] for r in rows] == ["d0"]
    assert skipped == {"set:heldout": 1, "set:pool": 1}


def test_review_causes_outside_extraction_are_kept():
    arm = {"d0": _entry("d0", stage="review", causes=["judge_partial", "reviewer_disagreement"])}
    (row,), _ = _rows(arm, {"d0": "calibration"})
    assert row["final_causes"] == ["judge_partial", "reviewer_disagreement"]


def _run(run_id, created, docs, model="qwen/qwen3.7-flash", effort="none"):
    return {"run_id": run_id, "created_at": created, "judge": {"model": model, "reasoning_effort": effort},
            "rows": [{"id": d, "class": "insurance_claim", "run_id": run_id} for d in docs], "skipped": {}}


def test_pool_keeps_the_latest_run_per_document():
    out = at.pool([_run("early", "2026-11-20T00:00:00Z", ["d0", "d1"]), _run("late", "2026-11-28T00:00:00Z", ["d0"])])
    by_id = {r["id"]: r["run_id"] for r in out["documents"]}
    assert by_id == {"d0": "late", "d1": "early"}
    assert len(out["sensitivity"]) == 1 and out["sensitivity"][0]["run_id"] == "early"


def test_pool_refuses_mixed_judge_models():
    with pytest.raises(at.AcceptanceError):
        at.pool([_run("a", "2026-11-20", ["d0"]), _run("b", "2026-11-21", ["d1"], model="other/model")])
    with pytest.raises(at.AcceptanceError):
        at.pool([_run("a", "2026-11-20", ["d0"]), _run("b", "2026-11-21", ["d1"], effort="high")])


def test_routing_digest_is_per_class():
    one = {"high": 0.95, "by_class": {"contract": {"high": 0.95}}}
    two = {"high": 0.95, "by_class": {"contract": {"high": 0.99}}}
    assert at.routing_digest(one, "contract") != at.routing_digest(two, "contract")
    assert at.routing_digest(one, "insurance_claim") == at.routing_digest(two, "insurance_claim")


def test_a_stale_subclass_lock_is_never_silently_read_unactivated(monkeypatch):
    calls = []

    def child(run, **kw):
        raise RuntimeError("job.subclass_schemas: the subclass field list changed after the run was locked")

    def plain(run, **kw):
        calls.append(kw["activate"])
        return {"run_id": run, "rows": []}

    monkeypatch.setattr(at, "_in_child", child)
    monkeypatch.setattr(at, "_collect", plain)
    with pytest.raises(at.AcceptanceError, match="locked activation refused"):
        at.collect("r1")
    assert calls == []


def test_any_other_activation_refusal_still_raises(monkeypatch):
    def child(run, **kw):
        raise RuntimeError("the run's lock names no profile")

    monkeypatch.setattr(at, "_in_child", child)
    with pytest.raises(at.AcceptanceError):
        at.collect("r1")


def test_a_document_sealed_in_another_split_is_dropped():
    arm = {d: _entry(d) for d in ("d0", "d1")}
    rows, skipped = at.rows_from_arm(arm, {"d0": "dev", "d1": "dev"}, run_id="r1", routing={},
                                     text_revision="cb1e8c98", pre_hf041=False, prompts={}, sealed=frozenset({"d1"}))
    assert [r["id"] for r in rows] == ["d0"] and skipped == {"sealed_in_another_split": 1}


def test_sealed_ids_unions_heldout_and_pool_of_every_split(tmp_path):
    import json

    for name, rows, held in (("v1", [("a", "dev"), ("b", "heldout")], ""), ("v2", [("a", "pool"), ("c", "dev")], "z\n")):
        d = tmp_path / name
        d.mkdir()
        (d / "manifest.json").write_text("{}")
        (d / "assignments.jsonl").write_text("".join(json.dumps({"id": i, "set": s}) + "\n" for i, s in rows))
        (d / "heldout-retired.ids").write_text("# header\n" + held)
        (d / "heldout.exclude.ids").write_text("a\nc\nq\n")  # a complement, never sealed by itself
    assert at.sealed_ids(tmp_path) == {"a", "b", "z"}


def test_a_document_without_attempt_history_cannot_be_replayed():
    entry = _entry("d0")
    entry["item"]["pred"]["extraction_attempt_history"] = []
    rows, skipped = _rows({"d0": entry}, {"d0": "dev"})
    assert rows == [] and skipped == {"no_attempt_history": 1}


def test_only_an_archived_stage_counts_as_archived():
    arm = {"d0": _entry("d0", stage="error"), "d1": _entry("d1", stage="archived")}
    rows, skipped = _rows(arm, {"d0": "dev", "d1": "dev"})
    assert [r["id"] for r in rows] == ["d1"] and skipped == {"stage:error": 1}


def test_pool_refuses_different_judge_prompt_identities():
    a, b = _run("a", "2026-11-20", ["d0"]), _run("b", "2026-11-21", ["d1"])
    a["judge"]["prompt"], b["judge"]["prompt"] = {"sha256": "a"}, {"sha256": "b"}
    with pytest.raises(at.AcceptanceError, match="different judge prompts"):
        at.pool([a, b])


def test_collect_refuses_missing_digest_and_preserves_legacy_routing(tmp_path, monkeypatch):
    from types import SimpleNamespace

    from mailroom_sandbox import rescore
    from mailroom_sandbox.job import attempt_replay, judge_policy, routing_audit

    files = SimpleNamespace(path=tmp_path, get=lambda key: None)
    lock = {"task": "pipeline", "run_id": "legacy", "confidence": {"low": 0.42},
            "agent_routes": {"judge": {"model": "qwen/qwen3.7-flash"}}}
    monkeypatch.setattr(rescore, "locate", lambda *a, **kw: files)
    monkeypatch.setattr(rescore, "_finished_lock", lambda *a, **kw: lock)
    monkeypatch.setattr(attempt_replay, "_verify_dataset", lambda *a: False)
    with pytest.raises(at.AcceptanceError, match="verifiable locked digest"):
        at._collect("legacy", runs_root=None, assignments=None, sets=("dev",), activate=False)
    monkeypatch.setattr(attempt_replay, "_verify_dataset", lambda *a: True)
    monkeypatch.setattr(judge_policy, "_assignments", lambda *a: {})
    monkeypatch.setattr(pair_report, "load_arm", lambda *a: {})
    result = at._collect("legacy", runs_root=None, assignments=None, sets=("dev",), activate=False)
    assert result["confidence"] == routing_audit.legacy_thresholds(lock["confidence"])
    assert result["confidence"]["low"] == 0.42
