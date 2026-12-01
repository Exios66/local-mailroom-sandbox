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
    assert sum(spec.job.api_cost_cap_usd for spec in configs.values()) == pytest.approx(8.2)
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
        budget = {key: spec.confidence.get(key) for key in comparison.NO_RETRY}
        parts = set(arm.split("-"))
        assert (budget == comparison.NO_RETRY) is ("noretry" in parts)
        if "-noretry" in arm:  # the gated classes run without retries; the merger's class budget overrides it
            assert all(comparison.retry_budget(spec, cls) == comparison.NO_RETRY for cls in comparison.GATED_CLASSES)
            assert comparison.retry_budget(spec, "merger_agreement") == comparison.NO_RETRY_MERGER
        reasoning = {agent for agent, knobs in (spec.agent_knobs or {}).items()
                     if (knobs or {}).get("reasoning_effort") if hasattr(knobs, "get")}
        assert reasoning == (set(comparison.REASONING_SPECIALISTS) if "sr" in parts else set())
        if arm.startswith("luna-"):
            assert spec.reviewer.classes == {"contract": .78, "corporate_record": .96, "correspondence": .64,
                                             "insurance_claim": .70, "merger_agreement": .99}
        judge_archive = {name: block["judge_archive_min_score"] for name, block in spec.confidence["by_class"].items()
                         if "judge_archive_min_score" in block}
        assert judge_archive == (comparison.JUDGE_ARCHIVE if "js" in parts else {})
        relaxed = "rv" in parts
        assert (spec.reviewer.gate_signal == "sorter_agreement") is relaxed
        assert (set(spec.reviewer.classes.values()) == {comparison.REVIEWER_CUTOFF}) is relaxed
        insurance = spec.prompt["agents"]["insurance_claims_specialist"]["file"]
        assert insurance == (comparison.INSURANCE_V7 if "iv7" in parts else "insurance_claims_specialist_condensed_v3")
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
    from mailroom_sandbox.job.spec import DatasetSpec, spec_core

    # The configs name a generated exclude.ids under data/runtime; a fresh checkout has none.
    monkeypatch.setattr(DatasetSpec, "exclude_ids_bytes", lambda self: b"SYNTH-EXCLUDED\n")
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


@pytest.fixture
def finished_run(tmp_path, monkeypatch):
    from types import SimpleNamespace

    from mailroom_sandbox import report_campaigns

    from mailroom_sandbox import paths

    # As in a real run: the run dir sits under the data dir, three levels below data/archive.
    monkeypatch.setattr(paths, "data_dir", lambda: tmp_path / "data")
    run = tmp_path / "data" / "runtime" / "runs" / comparison.study.SMOKE_RUN
    run.mkdir(parents=True)
    payload = json.dumps({"id": "SYNTH-0"}) + "\n"
    digest = hashlib.sha256(payload.encode()).hexdigest()
    monkeypatch.setattr(comparison, "DATASET_SHA", digest)
    monkeypatch.setattr(comparison, "diagnostics", lambda rows, items: {"n": len(rows)})
    lock = {"run_id": run.name, "lock_kind": "spec.lock", "git": {"dirty": False}, "job": {"mock": False},
            "spec_core": {}, "dataset": {"sha256": digest, "rows": 1, "repo": "synthetic/repo", "revision": "abc"}}
    (run / "spec.lock.json").write_text(json.dumps(lock))
    (run / "checkpoint.json").write_text(json.dumps({"state": "done", "updated_at": "2026-12-01T00:00:00+00:00"}))
    (run / "dataset.jsonl").write_text(payload)
    for name in ("items.jsonl", "nodes.jsonl", "reads.jsonl", "served.jsonl", "prompt.lock.json"):
        (run / name).write_text("{}\n")
    (run / "gate.json").write_text(json.dumps({"verdict": {"pass": False, "reasons": ["review_rate 0.750 > 0.05"]}}))
    (run / "gate.md").write_text("FAIL\n\n# Slice gate\n\n| [DOC-1](../../../archive/DOC-1) | [web](https://example.org) |\n")
    source = tmp_path / "campaign"
    (source / "report").mkdir(parents=True)
    (source / "report" / "x.report.md").write_text("report\n")
    (source / "README.md").write_text("# run\n\n| status | **done** |\n")
    asked: list[int] = []
    monkeypatch.setattr(report_campaigns, "campaign_paths",
                        lambda run_id, i: asked.append(i) or SimpleNamespace(root=source))
    monkeypatch.setattr(comparison, "_ASKED_FOR_TESTS", asked, raising=False)
    return run, tmp_path / "out"


def test_archive_publishes_standalone_gate_pages(finished_run):
    run, out = finished_run
    target = comparison.archive_run(run.parent, run.name, out)
    gate = (target / "gate.md").read_text()
    assert "../../../archive" not in gate and "DOC-1 (`data/archive/DOC-1`)" in gate  # unpublished runtime evidence is plain text
    assert "[web](https://example.org)" in gate  # external links are left alone
    assert "`synthetic/repo` @ `abc`" in gate and "2026-12-01T00:00:00+00:00 UTC" in gate
    readme = (target / "README.md").read_text()
    assert "Production slice gate: **FAIL** (review_rate 0.750 > 0.05)" in readme and "[gate.md](gate.md)" in readme
    comparison.finish_archive(target, run, json.loads((run / "spec.lock.json").read_text()))
    assert (target / "README.md").read_text() == readme  # idempotent
    assert [p.name for p in target.parent.iterdir()] == ["i01"]


def test_a_failed_archive_leaves_nothing_and_can_be_retried(finished_run, monkeypatch):
    run, out = finished_run
    real = comparison.finish_archive

    def broken(*args):
        raise OSError("disk full")

    monkeypatch.setattr(comparison, "finish_archive", broken)
    with pytest.raises(OSError):
        comparison.archive_run(run.parent, run.name, out)
    parent = out / comparison.study.OVERLAY / run.name
    assert list(parent.iterdir()) == []
    monkeypatch.setattr(comparison, "finish_archive", real)
    assert comparison.archive_run(run.parent, run.name, out).is_dir()
    with pytest.raises(sa.ArmError, match="never overwrite"):
        comparison.archive_run(run.parent, run.name, out)


def test_a_re_preflighted_run_archives_the_generation_that_executed(finished_run):
    """A run preflighted again before it ran keeps the unexecuted generation as i01; archive i02.

    The rc17 noretry and rf smoke archives copied campaign i01 (a never-executed preflight) beside the
    executed run's gate and served rows.
    """
    run, out = finished_run
    stale = run / "archive-20261201T062538"
    stale.mkdir()
    (stale / "spec.lock.json").write_text("{}")
    target = comparison.archive_run(run.parent, run.name, out)
    assert target.name == "i02" and comparison._ASKED_FOR_TESTS == [2]
    assert json.loads((target / "performance-log.json").read_text())["iteration"] == "i02"


def test_a_campaign_report_from_another_generation_is_refused(finished_run, tmp_path):
    run, out = finished_run
    lock = json.loads((run / "spec.lock.json").read_text())
    (run / "spec.lock.json").write_text(json.dumps({**lock, "generation_id": "executed"}))
    report = tmp_path / "campaign" / "report" / "x.report.json"
    report.write_text(json.dumps({"generation_id": "never-executed"}))
    with pytest.raises(sa.ArmError, match="not generation executed"):
        comparison.archive_run(run.parent, run.name, out)
    from mailroom_sandbox.job.checkpoint import generation_identity

    current = json.loads((run / "spec.lock.json").read_text())
    report.write_text(json.dumps({"generation_id": "executed", "status": "done",
                                  "lock_sha256": generation_identity(current)["lock_sha256"]}))
    (tmp_path / "campaign/logs").mkdir()
    (tmp_path / "campaign/logs/x.spec-lock.json").write_text(json.dumps(current))
    assert comparison.archive_run(run.parent, run.name, out).name == "i01"


def _identity(**changes):
    identity = {"dataset_sha256": "d", "overlay": ("9.3.1-rc.17", "m"), "dependency_sources": {"dojo": "x"},
                "code_commit": "a", "effective_confidence": {"high": .95},
                "vendor_hotfixes": {"fixes": [{"id": "HF-020", "source_sha256": "s"}]},
                "scoring_hotfixes": {"fixes": [{"id": "SHF-025", "targets": ["t1"]}]}}
    identity.update(changes)
    return comparison.comparable_identity(identity)


def test_arms_compare_on_everything_but_the_declared_treatment():
    treated = _identity(code_commit="b", effective_confidence={"high": .95, "judge_reasoning_first": True},
                        vendor_hotfixes={"fixes": [{"id": "HF-020", "source_sha256": "s"}, {"id": "HF-052"}]},
                        scoring_hotfixes={"fixes": [{"id": "SHF-025", "targets": ["t2"]}]})
    assert treated == _identity()
    # HF-053 registered later is inert; a class that sets its cutoff is confidence drift.
    later = _identity(vendor_hotfixes={"fixes": [{"id": "HF-020", "source_sha256": "s"}, {"id": "HF-053"}]})
    assert later == _identity()
    used = _identity(effective_confidence={"high": .95, "by_class": {"insurance_claim": {"gate_archive_min_accept": .64}}})
    assert used != _identity()
    # HF-055's per-class cutoff is the -js arm's treatment; the rest of that class block still compares.
    base = _identity(effective_confidence={"high": .95, "by_class": {"insurance_claim": {"low": .9}}})
    scored = _identity(effective_confidence={"high": .95, "by_class": {"insurance_claim": {"low": .9,
                                                                                          "judge_archive_min_score": .8}}},
                       vendor_hotfixes={"fixes": [{"id": "HF-020", "source_sha256": "s"}, {"id": "HF-055"}]})
    assert scored == base
    assert _identity(effective_confidence={"high": .95, "by_class": {"insurance_claim": {"low": .85,
                                                                                         "judge_archive_min_score": .8}}}) != base


@pytest.mark.parametrize("drift", [
    {"dataset_sha256": "other"},
    {"effective_confidence": {"high": .90}},
    {"vendor_hotfixes": {"fixes": [{"id": "HF-020", "source_sha256": "changed"}]}},
    {"scoring_hotfixes": {"fixes": []}},
    {"dependency_sources": {"dojo": "y"}},
])
def test_non_treatment_drift_still_refuses(drift):
    assert _identity(**drift) != _identity()


def _dirty(run, *, preflight=True, package="abc123def456"):
    lock = json.loads((run / "spec.lock.json").read_text())
    lock.update(git={"commit": "abc123de", "dirty": True}, package={"commit": package})
    (run / "spec.lock.json").write_text(json.dumps(lock))
    events = [{"event": "preflight_ok", "ts": "2026-12-01T07:09:21+00:00"}] if preflight else []
    events.append({"event": "start"})
    (run / "events.jsonl").write_text("".join(json.dumps(event) + "\n" for event in events))


def test_a_dirty_lock_is_refused_unless_the_owner_accepts_the_noncode_exception(finished_run):
    run, out = finished_run
    _dirty(run)
    with pytest.raises(sa.ArmError, match="clean, committed"):
        comparison.archive_run(run.parent, run.name, out)
    target = comparison.archive_run(run.parent, run.name, out, accept_dirty_noncode=True)
    log = json.loads((target / "performance-log.json").read_text())
    assert log["provenance_exception"]["kind"] == "dirty_noncode"
    assert log["provenance_exception"]["preflight_ok_at"] == "2026-12-01T07:09:21+00:00"
    assert "## Provenance exception" in (target / "README.md").read_text()


@pytest.mark.parametrize("change", [{"preflight": False}, {"package": "fff000"}])
def test_the_noncode_exception_needs_a_passed_preflight_and_the_locked_commit(finished_run, change):
    run, out = finished_run
    _dirty(run, **change)
    with pytest.raises(sa.ArmError, match="clean, committed"):
        comparison.archive_run(run.parent, run.name, out, accept_dirty_noncode=True)


def test_a_prepared_report_of_the_same_generation_is_refused(finished_run, tmp_path):
    run, out = finished_run
    report = tmp_path / "campaign/report/x.report.json"
    report.write_text(json.dumps({"status": "prepared"}))
    with pytest.raises(sa.ArmError, match="not done"):
        comparison.archive_run(run.parent, run.name, out)


def test_archiving_refuses_an_active_run_writer(finished_run):
    from mailroom_sandbox.job.checkpoint import RunStore

    run, out = finished_run
    with RunStore(run).acquire(blocking=False):
        with pytest.raises(BlockingIOError):
            comparison.archive_run(run.parent, run.name, out)
    assert not out.exists()


def test_diagnostics_keep_secondary_cuad_and_judge_errors_distinct(examples):
    rows, items = examples
    items[0]["score"]["cuad_presence_f1"] = .4
    items[0]["pred"].update(stage="review", escalation_reason="judge_error")
    report = comparison.diagnostics(rows, items)
    assert report["errors"] == 1 and report["judge_errors"] == 1
    assert report["by_class"]["corporate_record"]["judge_errors"] == 1
    assert report["documents"][0]["secondary_cuad_presence_f1"] == .4
    assert report["documents"][1]["secondary_cuad_presence_f1"] is None


@pytest.mark.parametrize("defect", ["lock_digest", "exported_lock"])
def test_matching_generation_requires_the_executed_and_exported_lock_bytes(finished_run, tmp_path, defect):
    from mailroom_sandbox.job.checkpoint import generation_identity

    run, _out = finished_run
    lock = {**json.loads((run / "spec.lock.json").read_text()), "generation_id": "executed"}
    source = tmp_path / "campaign"
    (source / "logs").mkdir()
    report = {"generation_id": "executed", "status": "done",
              "lock_sha256": generation_identity(lock)["lock_sha256"]}
    (source / "report/x.report.json").write_text(json.dumps(report))
    exported = source / "logs/x.spec-lock.json"
    exported.write_text(json.dumps(lock))
    comparison._require_same_generation(source, lock)
    if defect == "lock_digest":
        report["lock_sha256"] = "stale"
        (source / "report/x.report.json").write_text(json.dumps(report))
    else:
        exported.write_text(json.dumps({**lock, "spec_hash": "stale"}))
    with pytest.raises(sa.ArmError, match="lock"):
        comparison._require_same_generation(source, lock)
