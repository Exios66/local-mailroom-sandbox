"""Label gaps, tied confidences and split isolation never authorize weaker archive rules."""
from __future__ import annotations

import copy
import hashlib
import json
import socket
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path

import pytest

from mailroom_sandbox.job import archive_calibration as calibration
from mailroom_sandbox.job import routing_audit
from mailroom_sandbox.job.gate import Bars


def _row(identifier, split="dev", *, confidence=0.95, quality=1.0, complete=True):
    return {"id": identifier, "set": split, "confidence": confidence, "quality": quality,
            "truth_complete": complete}


def test_tied_confidences_are_indivisible():
    docs = [{"extraction_confidence": [0.95], "quality": quality} for quality in [0.2, 1, 1, 1, 1]]
    assert routing_audit.suggest_judge_band_high(docs)["suggestion"] is None
    docs.append({"extraction_confidence": [0.98], "quality": 1.0})
    result = routing_audit.suggest_judge_band_high(docs)
    assert result["suggestion"] == 0.98
    assert result["would_judge"] == 5
    assert result["status"] == "diagnostic_only"


def test_cutoff_keeps_its_exact_precision():
    docs = [{"extraction_confidence": [0.90004], "quality": 1.0}] * 5
    docs.append({"extraction_confidence": [0.90002], "quality": 0.1})
    assert routing_audit.suggest_judge_band_high(docs)["suggestion"] == 0.90004


@pytest.mark.parametrize("value", [float("nan"), float("inf"), -0.1, 1.1, True, "0.95"])
def test_invalid_confidence_does_not_count(value):
    docs = [{"extraction_confidence": [value], "quality": 1.0}] * 5
    assert routing_audit.suggest_judge_band_high(docs)["suggestion"] is None


def test_default_quality_target_matches_production_bar():
    assert routing_audit.DEFAULT_TARGET == Bars().quality == 0.9
    docs = [{"extraction_confidence": [0.95], "quality": 0.8}] * 5
    assert routing_audit.suggest_judge_band_high(docs)["suggestion"] is None


@pytest.mark.parametrize("value", [float("nan"), float("inf"), -1, 2, True, "0.9"])
def test_invalid_quality_target_is_refused(value):
    with pytest.raises(ValueError, match="target must"):
        routing_audit.suggest_judge_band_high([], target=value)


def test_absence_is_truth_and_unlabelled_is_not_absence():
    expected = {"sender": "Someone", "recipient": None, "communication_date": None,
                "gt_presence": json.dumps({"sender": "populated", "recipient": "schema_documented_absence",
                                           "communication_date": "pending_annotation"})}
    result = calibration.label_coverage(expected, {"sender", "recipient", "communication_date"}, {})
    assert result == {"targets": 3, "populated": 1, "documented_absent": 1,
                      "unknown_fields": ["communication_date"], "complete": False}


def test_stale_or_invisible_label_cannot_certify_safety():
    expected = {"sender": "Someone", "gt_presence": {"sender": "populated"}}
    for score in ({"stale_hub_labels": {"sender": "stale"}}, {"header_unseen": ["sender"]}):
        assert calibration.label_coverage(expected, {"sender"}, score)["unknown_fields"] == ["sender"]


def test_zero_is_a_label_and_a_real_confidence():
    expected = {"claimed_amount": 0, "gt_presence": {"claimed_amount": "populated"}}
    assert calibration.label_coverage(expected, {"claimed_amount"}, {})["complete"]
    docs = [{"extraction_confidence": [0.0], "quality": 1.0}] * 5
    assert routing_audit.suggest_judge_band_high(docs)["suggestion"] == 0.0


def test_corporate_targets_use_observed_subclass_not_union(run_files):
    from mailroom_sandbox.corporate_extraction import registry_fingerprints

    run, _assignments, registry, _fields = run_files
    lock = json.loads((run / "spec.lock.json").read_text())
    lock["vendor_hotfixes"] = {"corporate_registry_sha256": registry_fingerprints()}
    reg = json.loads(registry.read_text())
    reg["classes"]["corporate_record"] = {"output_schema_fields": ["entity_name", "subsidiaries"]}
    row = {"expected_doc_class": "corporate_record", "expected_subclass": "subsidiary_list"}
    targets = calibration._targets(row, {"doc_subclass": "powers_of_attorney"}, lock, reg, {})
    assert "attorneys_in_fact" in targets and "subsidiaries" not in targets
    lock["vendor_hotfixes"]["corporate_registry_sha256"] = {}
    with pytest.raises(ValueError, match="corporate request registry"):
        calibration._targets(row, {"doc_subclass": "powers_of_attorney"}, lock, reg, {})


def test_targets_exclude_unscored_output_fields(run_files):
    run, _assignments, registry, _fields = run_files
    lock = json.loads((run / "spec.lock.json").read_text())
    reg = json.loads(registry.read_text())
    reg["classes"]["insurance_claim"] = {"output_schema_fields": ["claim_number", "claim_checklist"],
                                          "fields": {"claim_checklist": {"effective_status": "no_truth"}}}
    targets = calibration._targets({"expected_doc_class": "insurance_claim"}, {}, lock, reg, {"classes": {}})
    assert targets == {"claim_number"}


def test_unknown_labels_are_not_automatic_errors_or_successes():
    rows = [_row("complete"), _row("partial", complete=False, quality=0.1)]
    counts = calibration.threshold_counts(rows, 0.9, 0.9)
    assert counts["known_below_target"] == 0
    assert counts["observed_below_target"] == 1
    assert counts["unknown"] == 1
    assert counts["worst_case_failure_rate"] == 0.5
    assert calibration.calibrate(rows, bars=Bars())["candidate"] is None


def test_calibration_does_not_choose_a_cutoff_using_validation_answers():
    rows = [_row("dev")] + [_row(f"cal-{index}", "calibration", quality=0.1) for index in range(200)]
    result = calibration.calibrate(rows, bars=Bars())
    assert result["candidate"] == 0.95
    assert result["validation"]["known_below_target"] == 200
    assert result["status"] == "insufficient_evidence"
    assert result["promotable"] is False


def test_small_perfect_samples_do_not_prove_two_percent_risk():
    rows = [_row("dev")] + [_row(f"cal-{index}", "calibration") for index in range(5)]
    result = calibration.calibrate(rows, bars=Bars())
    assert result["validation"]["known_failure_upper95"] > 0.02
    assert result["status"] == "insufficient_evidence"


def test_even_supported_retrospective_evidence_needs_prospective_validation():
    rows = [_row("dev")] + [_row(f"cal-{index}", "calibration") for index in range(200)]
    result = calibration.calibrate(rows, bars=Bars())
    assert result["validation"]["known_failure_upper95"] < 0.02
    assert result["status"] == "prospective_validation_required"
    assert result["promotable"] is False


@pytest.fixture
def run_files(tmp_path):
    run = tmp_path / "run"
    run.mkdir()
    registry = {"classes": {"correspondence": {"output_schema_fields": ["sender", "communication_date", "confidence"]}}}
    registry_sha = hashlib.sha256(json.dumps(registry, sort_keys=True, separators=(",", ":"),
                                            ensure_ascii=False).encode()).hexdigest()
    lists = {"registry_sha256": registry_sha, "classes": {}}
    registry_path = tmp_path / "registry.json"
    registry_path.write_text(json.dumps(registry))
    fields_path = tmp_path / "fields.json"
    fields_path.write_text(json.dumps(lists))
    assignments = tmp_path / "assignments.jsonl"
    dataset, items, split_rows = [], [], []
    for identifier, split in [("dev", "dev"), ("cal", "calibration"), ("secret", "heldout"), ("pool", "pool")]:
        dataset.append({"id": identifier, "expected_doc_class": "correspondence",
                        "expected_fields": {"sender": "Someone", "communication_date": None,
                                            "gt_presence": {"sender": "populated",
                                                            "communication_date": "schema_documented_absence"}}})
        items.append({"item_id": identifier, "ok": True, "score": {"overall_extraction_score": 1.0},
                      "pred": {"doc_type": "correspondence", "extraction_confidence": 0.95,
                               "judge_verdict": "complete", "stage": "archived",
                               "extraction_attempt_history": [{"attempt_no": 1}]}})
        split_rows.append({"id": identifier, "set": split})
    for path, rows in [(run / "dataset.jsonl", dataset), (run / "items.jsonl", items), (assignments, split_rows)]:
        path.write_text("".join(json.dumps(row) + "\n" for row in rows))
    identity = {"run_id": "test", "generation_id": "generation", "spec_hash": "a" * 64}
    lock = {**identity, "task": "pipeline", "engine": {"kind": "openrouter"},
            "job": {"mock": False, "subclass_schemas": True}, "effective_confidence": {"low": 0.7},
            "dataset": {"sha256": calibration._sha(run / "dataset.jsonl")},
            "spec_core": {"job": {"subclass_fields_sha256": calibration._sha(fields_path)}}}
    (run / "spec.lock.json").write_text(json.dumps(lock))
    (run / "checkpoint.json").write_text(json.dumps({**identity, "state": "done", "cursor": 4, "total": 4}))
    return run, assignments, registry_path, fields_path


def test_report_is_offline_and_never_reads_heldout_answers(run_files, monkeypatch):
    monkeypatch.setattr(socket, "socket", lambda *args, **kwargs: pytest.fail("network access"))
    run, assignments, registry, fields = run_files
    baseline = calibration.report(*run_files)
    items = [json.loads(line) for line in (run / "items.jsonl").read_text().splitlines()]
    for item in items:
        if item["item_id"] in {"secret", "pool"}:
            item["pred"] = "DO NOT INSPECT"
            item["score"] = "DO NOT INSPECT"
    (run / "items.jsonl").write_text("".join(json.dumps(item) + "\n" for item in items))
    result = calibration.report(run, assignments, registry, fields)
    assert result["classes"] == baseline["classes"]
    assert result["eligible"] == 2 and result["excluded_heldout_pool"] == 2
    assert {row["id"] for row in result["evidence"]} == {"dev", "cal"}


def test_disputed_source_remains_unknown(run_files):
    result = calibration.report(*run_files, disputed_ids=frozenset({"dev"}))
    assert result["classes"]["correspondence"]["threshold_evidence"]["candidate"] is None
    assert result["classes"]["correspondence"]["fully_labelled_undisputed"] == 1


@pytest.mark.parametrize("change", ["dataset", "fields", "registry", "assignments", "duplicate", "incomplete", "mock", "correcting"])
def test_report_refuses_drift_and_invalid_evidence(run_files, change):
    run, assignments, registry, fields = run_files
    if change in {"dataset", "fields", "registry"}:
        path = {"dataset": run / "dataset.jsonl", "fields": fields, "registry": registry}[change]
        if change == "registry":
            content = json.loads(path.read_text())
            content["changed"] = True
            path.write_text(json.dumps(content))
        else:
            path.write_text(path.read_text() + "\n")
    elif change == "assignments":
        assignments.write_text('{"id": "dev", "set": "dev"}\n')
    elif change == "duplicate":
        path = run / "items.jsonl"
        path.write_text(path.read_text() + path.read_text().splitlines()[0] + "\n")
    elif change == "incomplete":
        (run / "checkpoint.json").write_text('{"state": "running", "cursor": 3, "total": 4}')
    else:
        path = run / "spec.lock.json"
        content = copy.deepcopy(json.loads(path.read_text()))
        if change == "mock":
            content["job"]["mock"] = True
        else:
            content["judge"] = {"mode": "correct"}
        path.write_text(json.dumps(content))
    with pytest.raises(ValueError):
        calibration.report(*run_files)


def test_audit_requires_explicit_dev_assignments_before_suggesting(tmp_path):
    run = tmp_path / "audit"
    run.mkdir()
    dataset = [{"id": str(index), "expected_doc_class": "correspondence"} for index in range(6)]
    items = [{"item_id": row["id"], "pred": {}, "score": {"overall_extraction_score": 1.0}}
             for row in dataset]
    nodes = [{"doc": row["id"], "node": "extract", "status": "done", "ts": 1,
              "decisions": [{"question": "extraction_confidence", "p": 0.95}]} for row in dataset]
    for name, rows in [("dataset.jsonl", dataset), ("items.jsonl", items), ("nodes.jsonl", nodes)]:
        (run / name).write_text("".join(json.dumps(row) + "\n" for row in rows))
    assignments = tmp_path / "splits.jsonl"
    assignments.write_text("".join(json.dumps({"id": row["id"], "set": "dev" if row["id"] != "5" else "heldout"})
                                   + "\n" for row in dataset))
    missing = routing_audit.audit(run)["classes"]["correspondence"]["judge_band_high"]
    assert missing["suggestion"] is None and "explicit split" in missing["basis"]
    items[-1]["score"]["overall_extraction_score"] = 0.0
    (run / "items.jsonl").write_text("".join(json.dumps(item) + "\n" for item in items))
    explicit = routing_audit.audit(run, assignments=assignments)["classes"]["correspondence"]["judge_band_high"]
    assert explicit["suggestion"] == 0.95 and explicit["of"] == 5


def test_cli_never_overwrites_inputs_or_existing_outputs(run_files, monkeypatch, tmp_path):
    script_path = Path(__file__).resolve().parents[1] / "scripts/calibrate_archive_thresholds.py"
    spec = spec_from_file_location("calibrate_archive_thresholds", script_path)
    module = module_from_spec(spec)
    spec.loader.exec_module(module)
    run, assignments, registry, fields = run_files
    prefix = [str(script_path), "--run", str(run), "--assignments", str(assignments),
              "--registry", str(registry), "--fields", str(fields)]
    output = tmp_path / "report.json"
    monkeypatch.setattr("sys.argv", [*prefix, "--out", str(output)])
    assert module.main() == 0
    original = output.read_bytes()
    with pytest.raises(SystemExit) as error:
        module.main()
    assert error.value.code == 2 and output.read_bytes() == original
    dataset_before = (run / "dataset.jsonl").read_bytes()
    monkeypatch.setattr("sys.argv", [*prefix, "--out", str(run / "dataset.jsonl")])
    with pytest.raises(SystemExit) as error:
        module.main()
    assert error.value.code == 2 and (run / "dataset.jsonl").read_bytes() == dataset_before
