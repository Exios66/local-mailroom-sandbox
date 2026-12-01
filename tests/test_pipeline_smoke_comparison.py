"""Synthetic offline safeguards, not model performance evidence."""

from __future__ import annotations

import copy
import hashlib
import json

import pytest

from mailroom_sandbox import pipeline_smoke_comparison as comparison
from mailroom_sandbox import sorter_arms as sa
from mailroom_sandbox.paths import repo_root


def test_configs_only_change_reviewer_judge_repairs_and_caps():
    configs = comparison.configs()
    assert tuple(configs) == comparison.ARMS
    assert sum(spec.job.api_cost_cap_usd for spec in configs.values()) == pytest.approx(6.2)
    dataset = configs["jev-qwen"].dataset.model_dump()
    for arm, spec in configs.items():
        assert spec.dataset.model_dump() == dataset
        assert spec.confidence["schema_error_detail"] and spec.confidence["judge_length_reask"]
        assert spec.job.blind_routing and spec.job.require_expanded_inputs
        assert spec.job.governor.calls_by_class == {"merger_agreement": 24}
        assert spec.reviewer.backend == "decisions"
        # The control ran before HF-052 and whole-document reads; every later arm carries both.
        fixed = arm not in comparison.PRE_FIX_ARMS
        assert spec.confidence.get("judge_reasoning_first", False) is fixed
        assert spec.job.long_document_head is not fixed
        if arm.startswith("luna-"):
            assert spec.reviewer.classes == {"contract": .78, "corporate_record": .96, "correspondence": .64,
                                             "insurance_claim": .70, "merger_agreement": .99}
    assert dataset["limit"] == 25
    assert dataset["staged_overlay"] == "9.3.1-rc.17"
    assert dataset["strata"]["buckets"][-1] == {"doc_class": "merger_agreement", "count": 1}


@pytest.fixture
def examples():
    rows = [{"id": f"SYNTH-{index}", "expected_doc_class": "corporate_record", "expected_subclass": "bylaws"}
            for index in range(3)]
    items = [{"item_id": row["id"], "ok": True,
              "pred": {"doc_type": "corporate_record", "stage": "archived", "extracted_data": {"field": "value"},
                       "extraction_confidence": .95, "reviewer_confidence": .99},
              "score": {"overall_extraction_score": 1.0}, "latency_ms": 100} for row in rows]
    items[1]["score"]["overall_extraction_score"] = .6
    items[2].update(ok=False, pred={}, score={})
    return rows, items


def test_failed_and_unscored_items_remain_in_denominators(examples):
    result = comparison.diagnostics(*examples)
    assert result["n"] == 3 and result["errors"] == 1 and result["archived"] == 2
    assert result["quality_archived"] == 1 and result["below_target_archived"] == 1
    assert result["mean_headline_all_documents"] == pytest.approx(1.6 / 3)
    assert result["by_class"]["corporate_record"]["unscored"] == 1
    curve = next(row for row in result["exploratory_signal_curves_not_pipeline_replay"]
                 if row["signal"] == "extraction_confidence" and row["cutoff"] == .95)
    assert curve["candidate_count"] == 2 and curve["below_target_count"] == 1
    assert curve["coverage"] == pytest.approx(2 / 3)


@pytest.mark.parametrize("change", ["missing", "duplicate", "extra"])
def test_refuses_unpaired_terminal_items(examples, change):
    rows, items = examples
    if change == "missing":
        items.pop()
    elif change == "duplicate":
        items.append(copy.deepcopy(items[0]))
    else:
        items[0]["item_id"] = "OTHER"
    with pytest.raises(sa.ArmError, match="terminal item"):
        comparison.diagnostics(rows, items)


@pytest.mark.parametrize("signal", ["extraction_confidence", "reviewer_confidence"])
def test_missing_and_nonfinite_signals_do_not_auto_accept(examples, signal):
    rows, items = examples
    items[0]["pred"][signal] = None
    items[1]["pred"][signal] = float("nan")
    result = comparison.diagnostics(rows, items)
    assert all(row["candidate_count"] == 0 for row in result["exploratory_signal_curves_not_pipeline_replay"]
               if row["signal"] == signal)


def test_archive_refuses_foreign_runs_before_reading(tmp_path):
    with pytest.raises(sa.ArmError, match="named rc17"):
        comparison.archive_run(tmp_path, "../foreign", tmp_path / "out")


def test_calibration_hash_is_bound_to_committed_artifact():
    payload = (repo_root() / comparison.CALIBRATION).read_bytes()
    assert hashlib.sha256(payload).hexdigest() == comparison.CALIBRATION_SHA
    assert json.loads(payload)["classes"]["insurance_claim"]["cutoff"] == .70


@pytest.fixture
def locked_comparison(tmp_path, monkeypatch):
    from mailroom_sandbox.job.spec import spec_core

    spec = comparison.configs()["jev-qwen"]
    payload = "".join(json.dumps({"id": f"SYNTH-{index}"}) + "\n" for index in range(25))
    digest = hashlib.sha256(payload.encode()).hexdigest()
    monkeypatch.setattr(comparison, "DATASET_SHA", digest)
    lock = {"run_id": spec.run_id, "lock_kind": "spec.lock", "git": {"dirty": False}, "job": {"mock": False},
            "spec_core": spec_core(spec), "dataset": {"sha256": digest, "rows": 25},
            "reviewer": {"questions_sha256": hashlib.sha256((repo_root() / "config/decisions" /
                          f"{spec.reviewer.questions}.yaml").read_bytes()).hexdigest()}}
    (tmp_path / "spec.lock.json").write_text(json.dumps(lock))
    (tmp_path / "checkpoint.json").write_text(json.dumps({"state": "done"}))
    (tmp_path / "dataset.jsonl").write_text(payload)
    return tmp_path, spec, lock


def test_verifies_the_executed_named_spec_and_dataset(locked_comparison):
    path, spec, _lock = locked_comparison
    assert comparison.verify_lock(path, spec)["run_id"] == spec.run_id


@pytest.mark.parametrize("drift", ["judge", "questions", "rows", "run_id"])
def test_rejects_frozen_treatment_drift(locked_comparison, drift):
    path, spec, lock = locked_comparison
    if drift == "judge":
        lock["spec_core"]["agent_routes"]["judge"]["model"] = "OTHER"
    elif drift == "questions":
        lock["reviewer"]["questions_sha256"] = "changed"
    elif drift == "rows":
        lock["dataset"]["rows"] = 24
    else:
        lock["run_id"] = "OTHER"
    (path / "spec.lock.json").write_text(json.dumps(lock))
    with pytest.raises(sa.ArmError):
        comparison.verify_lock(path, spec)


def test_archived_text_never_keeps_machine_paths(tmp_path):
    absolute = str(repo_root().resolve() / "data" / "archive" / "DOC-1")
    text = comparison.portable_text(json.dumps({"path": absolute}))
    assert json.loads(text)["path"].endswith("archive/DOC-1")
    assert not any(marker in text for marker in comparison._MACHINE_MARKERS)
    (tmp_path / "leak.json").write_text(absolute)
    (tmp_path / "clean.json").write_text(text)
    assert comparison.machine_path_files(tmp_path) == (["leak.json"] if any(
        marker in absolute for marker in comparison._MACHINE_MARKERS) else [])


def test_readout_lists_unrun_arms_instead_of_failing(tmp_path):
    result = comparison.readout(tmp_path)
    assert result["arms"] == {} and result["not_run"] == list(comparison.ARMS)
