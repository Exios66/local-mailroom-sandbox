"""Synthetic offline regressions; no model calls or performance evidence."""

from __future__ import annotations

import copy
import hashlib
import json
from dataclasses import replace

import pytest

from mailroom_sandbox import sorter_arms as sa
from mailroom_sandbox import sorter_review_study as study
from mailroom_sandbox.decision_backends import build_handoff, load_question_set
from mailroom_sandbox.job.spec import FAMILY_HF_TEXT_REVISION
from mailroom_sandbox.paths import repo_root


def _write_json(path, payload):
    path.write_text(json.dumps(payload), encoding="utf-8")


def _rewrite(path, change):
    payload = json.loads(path.read_text(encoding="utf-8"))
    change(payload)
    _write_json(path, payload)


@pytest.fixture
def artifacts(tmp_path, monkeypatch):
    configs = study.specs()
    rows = [{"id": f"SYNTH-{index}", "doc_text": f"synthetic document {index}",
             "expected_doc_class": "insurance_claim" if index % 2 else "correspondence",
             "expected_subclass": "property" if index % 2 else "email", "source_revision": FAMILY_HF_TEXT_REVISION}
            for index in range(4)]
    payload = "".join(json.dumps(row) + "\n" for row in rows)
    dataset = {"sha256": hashlib.sha256(payload.encode()).hexdigest(), "revision_requested": FAMILY_HF_TEXT_REVISION,
               "metadata": {"staged_overlay": {"version": study.OVERLAY,
                                                "manifest_sha256": study.staged_overlay.fingerprint(study.OVERLAY)}}}
    fixes = {"fixes": [{"id": "synthetic-test-only"}]}
    monkeypatch.setattr(study.scoring_hotfixes, "describe", lambda: copy.deepcopy(fixes))
    split = tmp_path / "split"
    split.mkdir()
    (split / "dev.ids").write_text("\n".join(row["id"] for row in rows) + "\n")
    (split / "heldout.ids").write_text("")
    assignments = [{"id": row["id"], "doc_class": row["expected_doc_class"],
                    "subclass": row["expected_subclass"], "set": "dev", "hf_split": "train", "tuned": False,
                    "unit": row["expected_doc_class"] + "/" + row["expected_subclass"], "unit_kind": "subclass"}
                   for row in rows]
    (split / "assignments.jsonl").write_text("".join(json.dumps(row) + "\n" for row in assignments))
    base = tmp_path / "runs"
    sources = {}
    for name, spec in configs.items():
        path = base / spec.run_id
        path.mkdir(parents=True)
        lock = {"run_id": spec.run_id, "lock_kind": "spec.lock", "task": spec.task,
                "job": {"mock": False}, "engine": spec.engine.model_dump(), "dataset": copy.deepcopy(dataset),
                "spec_core": {"dataset": spec.dataset.request_core()},
                "effective_confidence": {"low": 0.70, "high": 0.95,
                                         "by_class": {"correspondence": {"low": 0.85},
                                                      "insurance_claim": {"low": 0.90}}},
                "git": {"commit": "test-commit", "dirty": False}, "package": {"commit": "test-commit"},
                "scoring_hotfixes": copy.deepcopy(fixes), "vendor_hotfixes": copy.deepcopy(fixes),
                "dependency_sources": {"dojo": {"commit": "test-commit", "runtime_tree_sha256": "test-digest"}}}
        items = []
        for row in rows:
            prediction = {"doc_type": row["expected_doc_class"], "doc_subclass": row["expected_subclass"],
                          "confidence": 0.99, "usage": {"cost": 0.1}}
            items.append({"item_id": row["id"], "ok": True, "pred": prediction,
                          "latency_ms": 20 if spec.reviewer and spec.reviewer.handoff_run else 10,
                          "prompt_tokens": 100, "completion_tokens": 0, "llm_calls": 1})
        if spec.reviewer:
            stem = spec.reviewer.questions
            question_path = repo_root() / "config/decisions" / f"{stem}.yaml"
            lock["reviewer"] = {**spec.reviewer.model_dump(), "question_set": load_question_set(stem),
                                "questions_sha256": hashlib.sha256(question_path.read_bytes()).hexdigest()}
            if spec.reviewer.handoff_run:
                handoffs = {item["item_id"]: {"sorter_doc_type": item["pred"]["doc_type"],
                                             "sorter_doc_subclass": item["pred"]["doc_subclass"],
                                             "sorter_confidence": item["pred"]["confidence"]}
                            for item in sources[spec.reviewer.handoff_run]}
                lock["reviewer"]["handoff"] = handoffs
                for item in items:
                    item["pred"]["handoff"] = build_handoff(**handoffs[item["item_id"]])
        sources[spec.run_id] = items
        _write_json(path / "spec.lock.json", lock)
        _write_json(path / "checkpoint.json", {"state": "done"})
        (path / "dataset.jsonl").write_text(payload)
        (path / "items.jsonl").write_text("".join(json.dumps(item) + "\n" for item in items))
    return base, split


def _read(artifacts):
    base, split = artifacts
    return study.readout(base, split_dir=split, expected_n=4, n_boot=20, n_perm=30)


def _path(artifacts, arm, filename="spec.lock.json"):
    return artifacts[0] / f"{study.PREFIX}-{arm}" / filename


def test_configs_preserve_pairing_dev_seal_models_and_spend_guards():
    configs = study.specs()
    dataset = configs[study.ARMS[0]].dataset
    assert dataset.staged_overlay == "9.3.1-rc.17"
    assert dataset.revision == FAMILY_HF_TEXT_REVISION
    assert dataset.exclude_ids_file == "config/splits/runbook-v2/dev.exclude.ids"
    assert dataset.draw == "ranked" and dataset.limit == 500 and dataset.require_task_gt
    assert not dataset.interim_labels and not dataset.near_gold_labels
    assert sum(bucket["count"] for bucket in dataset.strata["buckets"]) == 500
    for name, spec in configs.items():
        assert spec.dataset.model_dump() == dataset.model_dump()
        assert spec.run_id == f"{study.PREFIX}-{name}"
        assert spec.job.api_cost_cap_usd > 0 and spec.job.max_wall_seconds > 0
        assert not spec.job.mock and not spec.job.retry_billed_documents
        assert spec.profile == "openrouter" and spec.engine.kind == "openrouter"
        if spec.reviewer:
            assert spec.reviewer.backend == "decisions" and spec.reviewer.model == "typesafe/jev-1.14"
            assert bool(load_question_set(spec.reviewer.questions).get("handoff")) == bool(spec.reviewer.handoff_run)
    assert configs["llm-qwen"].engine.model == "qwen/qwen3.7-flash"
    assert configs["llm-qwen"].job.require_expanded_inputs
    assert configs["review-qwen"].reviewer.handoff_run == configs["llm-qwen"].run_id
    assert configs["review-jev"].reviewer.handoff_run == configs["decision-jev"].run_id


def test_readout_sums_both_stages_and_reports_all_conditions(artifacts):
    report = _read(artifacts)
    assert report["n"] == 4 and report["status"] == "exploratory-dev-only"
    for name in study.ARMS[2:]:
        joint = report["reviewed_conditions"][name]
        assert joint["summary"]["cost"]["accurate_total_usd"] == pytest.approx(0.8)
        assert joint["summary"]["cost"]["accurate_basis"] == "provider"
        assert joint["summary"]["tokens"]["prompt"] == 800
        assert joint["summary"]["latency_ms"]["p50"] == 30
        assert joint["summary"]["runtime"]["active_seconds"] is None
        assert joint["routing_at_0.95"]["automatic"] == 4
    # Four conditions, plus each reviewed condition gated on sorter agreement.
    assert len(report["routing_curves"]) == 6 * len(study.CUTOFFS)
    assert {row["condition"] for row in report["routing_curves"]} >= {
        f"{name}{study.AGREEMENT_SUFFIX}" for name in study.ARMS[2:]}
    assert len(study.curve_csv(report).splitlines()) == 1 + 6 * len(study.CUTOFFS)
    assert "Exploratory" in study.render(report)


@pytest.mark.parametrize(("field", "value", "message"), [
    ("job", {"mock": True}, "real executed"),
    ("lock_kind", "rescore.lock", "real executed"),
    ("git", {"commit": "test-commit", "dirty": True}, "clean, committed"),
    ("dependency_sources", {}, "differ"),
    ("scoring_hotfixes", {"fixes": []}, "differ"),
    ("effective_confidence", {}, "differ"),
])
def test_refuses_invalid_execution_identity(artifacts, field, value, message):
    _rewrite(_path(artifacts, "review-qwen"), lambda lock: lock.update({field: value}))
    with pytest.raises(sa.ArmError, match=message):
        _read(artifacts)


def test_refuses_unfinished_run(artifacts):
    _write_json(_path(artifacts, "review-qwen", "checkpoint.json"), {"state": "running"})
    with pytest.raises(sa.ArmError, match="must be done"):
        _read(artifacts)


def test_refuses_changed_dataset_bytes(artifacts):
    with _path(artifacts, "review-qwen", "dataset.jsonl").open("a") as handle:
        handle.write("\n")
    with pytest.raises(sa.ArmError, match="dataset bytes"):
        _read(artifacts)


def test_refuses_old_overlay_even_when_all_four_match(artifacts):
    for name in study.ARMS:
        _rewrite(_path(artifacts, name), lambda lock: lock["dataset"]["metadata"]["staged_overlay"].update(version="9.3.1-rc.16"))
    with pytest.raises(sa.ArmError, match="rc.17"):
        _read(artifacts)


@pytest.mark.parametrize("field", ["revision", "sample_seed", "exclude_ids_sha256", "require_task_gt"])
def test_refuses_shared_selection_drift_even_when_all_four_match(artifacts, field):
    for name in study.ARMS:
        _rewrite(_path(artifacts, name), lambda lock: lock["spec_core"]["dataset"].update({field: "changed"}))
    with pytest.raises(sa.ArmError, match="source or selection differs"):
        _read(artifacts)


@pytest.mark.parametrize("change", [
    lambda lock: lock["reviewer"].update(handoff_run="another-sorter"),
    lambda lock: lock["reviewer"]["handoff"]["SYNTH-0"].update(sorter_doc_type="contract"),
])
def test_refuses_wrong_handoff_source_or_answers(artifacts, change):
    _rewrite(_path(artifacts, "review-qwen"), change)
    with pytest.raises(sa.ArmError, match="handoff"):
        _read(artifacts)


def test_refuses_answer_without_emitted_handoff(artifacts):
    path = _path(artifacts, "review-qwen", "items.jsonl")
    items = sa._jsonl(path)
    items[0]["pred"].pop("handoff")
    path.write_text("".join(json.dumps(item) + "\n" for item in items))
    with pytest.raises(sa.ArmError, match="did not read"):
        _read(artifacts)


@pytest.mark.parametrize("change", [
    lambda lock: lock["reviewer"].update(questions_sha256="changed"),
    lambda lock: lock["reviewer"].update(max_input_chars=120000),
    lambda lock: lock["reviewer"].update(model="typesafe/jev-1.13"),
])
def test_refuses_model_question_or_window_substitution(artifacts, change):
    _rewrite(_path(artifacts, "review-qwen"), change)
    with pytest.raises(sa.ArmError, match="differ"):
        _read(artifacts)


@pytest.mark.parametrize("sealed", [False, True])
def test_refuses_nondev_and_heldout_documents(artifacts, sealed):
    split = artifacts[1]
    (split / "dev.ids").write_text("SYNTH-1\nSYNTH-2\nSYNTH-3\n")
    assignments = sa._jsonl(split / "assignments.jsonl")
    assignments[0]["set"] = "heldout" if sealed else "calibration"
    (split / "assignments.jsonl").write_text("".join(json.dumps(row) + "\n" for row in assignments))
    if sealed:
        (split / "heldout.ids").write_text("SYNTH-0\n")
    with pytest.raises(sa.ArmError, match="dev documents|sealed held-out"):
        _read(artifacts)


def test_refuses_silently_reduced_paired_denominator(artifacts):
    for name in study.ARMS:
        path = _path(artifacts, name, "items.jsonl")
        items = sa._jsonl(path)[1:]
        path.write_text("".join(json.dumps(item) + "\n" for item in items))
    with pytest.raises(sa.ArmError, match="exactly 4"):
        _read(artifacts)


def _outcome(**changes):
    row = sa.Outcome(doc_id="SYNTH", truth_class="correspondence", pred_class="correspondence", class_ok=True,
                     sub_scored=True, sub_ok=True, unit_scored=True, unit_ok=True, failed=False,
                     confidence=0.99, latency_ms=10, cost_usd=0.1, reported_cost_usd=0.1)
    return replace(row, **changes)


def _compose(base, review, **options):
    return study.compose([base], [review], cutoff=0.95, has_text={"SYNTH": True},
                         low_bands={"__default__": 0.70, "correspondence": 0.85, "insurance_claim": 0.90},
                         labels=["correspondence", "insurance_claim"], **options)[0]


def test_reviewer_can_admit_low_band_llm_without_erasing_decision_form_gates():
    base = _outcome(confidence=0.9, abstained=True, abstain_reasons=("below_high_band:correspondence",))
    assert not _compose(base, _outcome()).abstained
    assert _compose(base, _outcome(), preserve_sorter_abstention=True).abstained


def test_only_a_low_sorter_can_be_corrected_by_disagreement():
    wrong = _outcome(pred_class="insurance_claim", class_ok=False, confidence=0.6)
    assert not _compose(wrong, _outcome()).abstained
    assert _compose(replace(wrong, confidence=0.9), _outcome()).abstained


@pytest.mark.parametrize("confidence", [0.80, None, False, float("nan"), 10 ** 500])
def test_low_band_and_invalid_sorter_scores_can_be_corrected(confidence):
    wrong = _outcome(pred_class="insurance_claim", class_ok=False, confidence=confidence)
    assert not _compose(wrong, _outcome()).abstained


def test_frozen_node_specific_low_overrides_shared_and_class_bands():
    bands = study.sorter_low_bands({"low": 0.70, "sorter_low": 0.75,
                                   "by_class": {"contract": {"low": 0.90, "sorter_low": 0.81},
                                                "correspondence": {"low": 0.85, "sorter_low": None}}})
    assert bands == {"__default__": 0.75, "contract": 0.81, "correspondence": 0.75}
    with pytest.raises(sa.ArmError, match="frozen effective confidence"):
        study.sorter_low_bands({})


def test_failures_zero_confidence_and_missing_usage_remain_visible():
    assert _compose(_outcome(), _outcome(confidence=0.0)).abstained
    failed = _compose(_outcome(failed=True), _outcome())
    assert failed.failed and not failed.class_ok and not failed.abstained
    assert study._routing([failed])["automatic"] == 0
    missing = _compose(_outcome(reported_cost_usd=None), _outcome())
    assert missing.reported_cost_usd is None and missing.cost_usd == pytest.approx(0.2)


def test_standalone_sorter_loader_still_refuses_review_arms(artifacts):
    with pytest.raises(sa.ArmError, match="not a stand-alone sorter"):
        sa.load_arm(_path(artifacts, "review-qwen").parent)


@pytest.mark.parametrize("cutoffs", [(), (float("nan"),), (0.0,), (0.9,)])
def test_refuses_invalid_or_unrenderable_cutoff_grid(tmp_path, cutoffs):
    with pytest.raises(sa.ArmError, match="cutoff"):
        study.readout(tmp_path, cutoffs=cutoffs)


def test_prepare_is_offline_dataset_only_and_refuses_replacing_another_draw(tmp_path, monkeypatch):
    from mailroom_sandbox import corpus

    dataset = study.specs()[study.ARMS[0]].dataset
    rows = []
    for bucket in dataset.strata["buckets"]:
        rows.extend({"id": f"SYNTH-{len(rows)}-{index}", "expected_doc_class": bucket["doc_class"],
                     "expected_subclass": "synthetic", "doc_text": "synthetic text"} for index in range(bucket["count"]))
    payload = "".join(json.dumps(row) + "\n" for row in rows)

    def fake_prepare(spec, destination):
        assert spec.staged_overlay == study.OVERLAY
        destination.write_text(payload)
        return {"rows": 500, "sha256": hashlib.sha256(payload.encode()).hexdigest()}

    monkeypatch.setattr(corpus, "prepare_subset", fake_prepare)
    monkeypatch.setattr(study.sa, "set_ids", lambda *args: {row["id"] for row in rows})
    target = tmp_path / "prepared"
    report = study.prepare(target)
    assert report["status"] == "prepared-not-executed" and len(report["ids"]) == 500
    assert not (target / "spec.lock.json").exists()
    assert study.prepare(target) == report
    (target / "dataset.jsonl").write_text("foreign draw")
    with pytest.raises(sa.ArmError, match="different bytes"):
        study.prepare(target)
    assert (target / "dataset.jsonl").read_text() == "foreign draw"


def test_pipeline_prerequisite_keeps_dev_truth_and_safety_controls():
    spec = study.load_run_spec(repo_root() / "config/runs" / f"{study.PIPELINE_RUN}.yaml")
    parent = study.specs()[study.ARMS[0]]
    assert spec.task == "pipeline" and spec.dataset.limit == 100
    for field in ("revision", "staged_overlay", "exclude_ids_file", "draw", "sample_seed", "require_task_gt"):
        assert getattr(spec.dataset, field) == getattr(parent.dataset, field)
    assert sum(bucket["count"] for bucket in spec.dataset.strata["buckets"]) == 100
    assert spec.engine.model == parent.engine.model == "qwen/qwen3.7-flash"
    assert spec.reviewer.backend == "decisions" and spec.reviewer.model == "typesafe/jev-1.14"
    assert spec.reviewer.questions == "reviewer_decisions_v3.2.0"
    assert spec.reviewer.handoff_run is None
    assert set(spec.reviewer.classes.values()) == {0.95}
    assert len(spec.reviewer.classes) == 5
    assert not spec.job.mock and spec.job.blind_routing and spec.job.schema_guide
    assert spec.job.require_expanded_inputs and spec.job.max_wall_seconds == 7200
    assert spec.job.api_cost_cap_usd == 6 and spec.job.governor.calls == 20
    assert spec.confidence["schema_error_detail"] is True
    assert spec.confidence["judge_length_reask"] is True


@pytest.mark.parametrize("foreign", [False, True])
@pytest.mark.parametrize("smoke", [False, True])
def test_prepare_pipeline_requires_nested_draw_without_writing_execution_locks(tmp_path, monkeypatch, foreign, smoke):
    from mailroom_sandbox import corpus
    from mailroom_sandbox.job.spec import DatasetSpec

    parent = study.specs()[study.ARMS[0]].dataset
    rows = {bucket["doc_class"]: [
        {"id": f"SYNTH-{bucket['doc_class']}-{index}", "expected_doc_class": bucket["doc_class"],
         "expected_subclass": "synthetic", "doc_text": "synthetic text"}
        for index in range(bucket["count"])] for bucket in parent.strata["buckets"]}
    dev_ids = {row["id"] for group in rows.values() for row in group} | {"SYNTH-foreign"}
    original_path = DatasetSpec.exclude_ids_path
    monkeypatch.setattr(DatasetSpec, "exclude_ids_path", lambda spec:
                        tmp_path / "exclude.ids" if study.SMOKE_RUN in (spec.exclude_ids_file or "") else original_path(spec))

    def fake_prepare(spec, destination):
        selected = [copy.deepcopy(row) for bucket in spec.strata["buckets"]
                    for row in rows[bucket["doc_class"]][:bucket["count"]]]
        if foreign and spec.limit == (25 if smoke else 100):
            selected[0]["id"] = "SYNTH-foreign"
        payload = "".join(json.dumps(row) + "\n" for row in selected)
        destination.write_text(payload)
        return {"rows": len(selected), "sha256": hashlib.sha256(payload.encode()).hexdigest()}

    monkeypatch.setattr(corpus, "prepare_subset", fake_prepare)
    monkeypatch.setattr(study, "runtime_dir", lambda: tmp_path)
    monkeypatch.setattr(study.sa, "set_ids", lambda *args: dev_ids)
    target = tmp_path / "pipeline"
    if foreign:
        with pytest.raises(sa.ArmError, match="nest within"):
            study.prepare(target, pipeline=not smoke, smoke=smoke)
        assert not target.exists()
    else:
        report = study.prepare(target, pipeline=not smoke, smoke=smoke)
        assert len(report["ids"]) == report["dataset"]["rows"] == (25 if smoke else 100)
        assert report["run_ids"] == [study.SMOKE_RUN if smoke else study.PIPELINE_RUN]
        parent_id = study.PIPELINE_RUN if smoke else study.PREFIX
        parent_report = json.loads((tmp_path / "studies" / parent_id / "headers" / "preparation.json").read_text())
        assert set(report["ids"]) <= set(parent_report["ids"])
        assert report["parent_dataset_sha256"] == parent_report["dataset"]["sha256"]
        assert not list(tmp_path.rglob("spec.lock.json"))
        assert study.prepare(target, pipeline=not smoke, smoke=smoke) == report


def test_smoke25_preserves_pipeline_conditions_and_caps():
    smoke = study.load_run_spec(repo_root() / "config/runs" / f"{study.SMOKE_RUN}.yaml")
    parent = study.load_run_spec(repo_root() / "config/runs" / f"{study.PIPELINE_RUN}.yaml")
    assert smoke.dataset.limit == 25
    assert len(smoke.dataset.strata["buckets"]) == 5
    assert {bucket["doc_class"]: bucket["count"] for bucket in smoke.dataset.strata["buckets"]} == {
        "contract": 6, "corporate_record": 6, "correspondence": 6, "insurance_claim": 6, "merger_agreement": 1}
    assert smoke.job.api_cost_cap_usd == 6 and smoke.job.max_wall_seconds == 3600
    for field in ("task", "profile", "engine", "prompt", "reviewer", "agent_routes", "agent_knobs"):
        assert getattr(smoke, field) == getattr(parent, field)
    # The measured smoke predates the repair flags, HF-052 and whole-document API reads (pipeline100 adds them).
    repair_flags = {"schema_error_detail", "judge_length_reask", "judge_reasoning_first"}
    assert smoke.confidence == {key: value for key, value in parent.confidence.items() if key not in repair_flags}
    assert smoke.job.long_document_head is True and parent.job.long_document_head is False
    unchanged = {"max_wall_seconds", "long_document_head"}
    assert smoke.job.model_dump(exclude=unchanged) == parent.job.model_dump(exclude=unchanged)
    assert smoke.dataset.model_dump(exclude={"limit", "strata", "exclude_ids_file"}) == parent.dataset.model_dump(
        exclude={"limit", "strata", "exclude_ids_file"})


def test_smoke_exclusions_preserve_dev_boundary_and_choose_shortest_merger(tmp_path):
    rows = [{"id": doc_id, "expected_doc_class": "merger_agreement", "doc_text": text}
            for doc_id, text in (("long", "long text"), ("short-b", "a"), ("short-a", "b"))]
    target = tmp_path / "exclude.ids"
    result = study._smoke_exclusions(rows, b"nondev\n", target)
    assert result["id"] == "short-a" and result["chars"] == 1
    assert target.read_text() == "nondev\nlong\nshort-b\n"
    assert study._smoke_exclusions(rows, b"nondev\n", target) == result
    target.write_text("foreign bytes\n")
    with pytest.raises(sa.ArmError, match="different bytes"):
        study._smoke_exclusions(rows, b"nondev\n", target)
    assert target.read_text() == "foreign bytes\n"


def test_nan_sorter_confidence_still_matches_its_frozen_handoff(artifacts):
    # JSON NaN parses to distinct floats that never compare equal; the handoff check must not refuse them.
    source = _path(artifacts, "llm-qwen", "items.jsonl")
    items = sa._jsonl(source)
    items[0]["pred"]["confidence"] = float("nan")
    source.write_text("".join(json.dumps(item) + "\n" for item in items))
    doc_id = items[0]["item_id"]
    _rewrite(_path(artifacts, "review-qwen"),
             lambda lock: lock["reviewer"]["handoff"][doc_id].update(sorter_confidence=float("nan")))
    reviewed_path = _path(artifacts, "review-qwen", "items.jsonl")
    reviewed = sa._jsonl(reviewed_path)
    frozen = json.loads(_path(artifacts, "review-qwen").read_text())["reviewer"]["handoff"][doc_id]
    reviewed[0]["pred"]["handoff"] = build_handoff(**frozen)
    reviewed_path.write_text("".join(json.dumps(item) + "\n" for item in reviewed))
    assert _read(artifacts)["n"] == 4


def test_agreement_readout_uses_the_replaced_confidence_and_preserves_the_class_probability(artifacts):
    for name in study.ARMS[2:]:
        path = _path(artifacts, name, "items.jsonl")
        items = sa._jsonl(path)
        for item in items:
            item["pred"].update(confidence=.66, doc_type_probability=.66,
                                verdict_probabilities={"continue_sorter_correct": .89,
                                                       "continue_with_subclass_correction": .01})
        path.write_text("".join(json.dumps(item) + "\n" for item in items))
    result = _read(artifacts)
    rows = {row["condition"]: row for row in result["routing_curves"] if row["cutoff"] == .8}
    assert rows[study.ARMS[2]]["automatic"] == 0
    assert rows[study.ARMS[2] + study.AGREEMENT_SUFFIX]["automatic"] == 4
    assert sa._jsonl(_path(artifacts, study.ARMS[2], "items.jsonl"))[0]["pred"]["doc_type_probability"] == .66


def test_concurrent_draw_publication_preserves_one_complete_payload(tmp_path):
    from concurrent.futures import ThreadPoolExecutor

    path = tmp_path / "dataset.jsonl"
    payloads = ["A" * 10000, "B" * 10000]

    def publish(payload):
        try:
            study._write_once(path, payload, "conflicting draw")
            return payload
        except sa.ArmError:
            return None

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(publish, payloads))
    winners = [result for result in results if result is not None]
    assert len(winners) == 1 and path.read_text() == winners[0]
    study._write_once(path, winners[0], "conflicting draw")
    assert list(tmp_path.iterdir()) == [path]
