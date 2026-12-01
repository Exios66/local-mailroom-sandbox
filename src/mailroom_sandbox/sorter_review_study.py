"""Offline preparation of rc.17 smoke25/pipeline100/dev500 and exploratory sorter routing readout."""

from __future__ import annotations

import csv
import hashlib
import io
import json
import math
import os
import tempfile
from collections import Counter
from dataclasses import asdict, replace
from pathlib import Path
from typing import Any, Mapping, Sequence

from mailroom_sandbox import sorter_arms as sa
from mailroom_sandbox import staged_overlay
from mailroom_sandbox import scoring_hotfixes
from mailroom_sandbox.decision_backends import build_handoff, load_question_set, with_gate_signal
from mailroom_sandbox.experiment_splits import load_unit_table
from mailroom_sandbox.experiment_stats import mcnemar
from mailroom_sandbox.job.sand42_cards import wilson
from mailroom_sandbox.job.spec import load_run_spec
from mailroom_sandbox.paths import repo_root, runtime_dir

PREFIX = "rb1-r13b-dev500-rc17"
PIPELINE_RUN = "rb1-r13b-dev100-rc17-pipeline-qwen-jev"
SMOKE_RUN = "rb1-r13b-dev25-rc17-pipeline-qwen-jev-smoke-short-merger"
ARMS = ("llm-qwen", "decision-jev", "review-qwen", "review-jev")
OVERLAY = "9.3.1-rc.17"
CUTOFFS = (0.50, 0.70, 0.80, 0.90, 0.95, 0.98, 0.99, 0.995)


def specs() -> dict[str, Any]:
    loaded = {name: load_run_spec(repo_root() / "config/runs" / f"{PREFIX}-{name}.yaml") for name in ARMS}
    datasets = [spec.dataset.model_dump() for spec in loaded.values()]
    if any(dataset != datasets[0] for dataset in datasets[1:]):
        raise sa.ArmError("study configs must have identical dataset selections")
    return loaded


def _write_once(target: Path, payload: str, conflict: str) -> None:
    """Write ``payload`` to ``target`` unless different bytes are already there."""
    target.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=target.parent, delete=False) as handle:
        temporary = Path(handle.name)
        handle.write(payload)
    try:
        try:
            os.link(temporary, target)  # publish complete bytes only if the destination does not exist
        except FileExistsError:
            if target.read_text(encoding="utf-8") != payload:
                raise sa.ArmError(conflict) from None
    finally:
        temporary.unlink(missing_ok=True)


def _smoke_exclusions(rows: Sequence[Mapping[str, Any]], base: bytes, target: Path) -> dict[str, Any]:
    mergers = [row for row in rows if row.get("expected_doc_class") == "merger_agreement"]
    if not mergers or any(not str(row.get("doc_text") or "").strip() for row in mergers):
        raise sa.ArmError("smoke selection requires nonempty parent merger documents")
    shortest = min(mergers, key=lambda row: (len(row["doc_text"]), str(row["id"])))
    excluded = sorted(str(row["id"]) for row in mergers if row["id"] != shortest["id"])
    payload = base.decode("utf-8").rstrip("\n") + "\n" + "".join(doc_id + "\n" for doc_id in excluded)
    _write_once(target, payload, "smoke exclusions already exist with different bytes; preserve them")
    return {"id": str(shortest["id"]), "chars": len(shortest["doc_text"]),
            "excluded_parent_mergers": excluded, "exclusions_sha256": hashlib.sha256(payload.encode()).hexdigest()}


def _study_target(loaded: Mapping[str, Any], *, pipeline: bool, smoke: bool) -> tuple[str, Any, int]:
    """The study ID, its run spec and its expected document count."""
    if smoke:
        return SMOKE_RUN, load_run_spec(repo_root() / "config/runs" / f"{SMOKE_RUN}.yaml"), 25
    if pipeline:
        return PIPELINE_RUN, load_run_spec(repo_root() / "config/runs" / f"{PIPELINE_RUN}.yaml"), 100
    return PREFIX, loaded[ARMS[0]], 500


def _smoke_shortest(dataset: Any) -> dict[str, Any]:
    """Exclude every parent merger but the shortest from the smoke draw."""
    parent_rows = sa._jsonl(runtime_dir() / "studies" / PIPELINE_RUN / "headers/dataset.jsonl")
    parent_spec = load_run_spec(repo_root() / "config/runs" / f"{PIPELINE_RUN}.yaml")
    return _smoke_exclusions(parent_rows, parent_spec.dataset.exclude_ids_bytes(), dataset.exclude_ids_path())


def _check_draw(rows: Sequence[Mapping[str, Any]], dataset: Any, *, expected_n: int, revision: Any,
                parent: Mapping[str, Any] | None, shortest: Mapping[str, Any] | None) -> dict[str, int]:
    """Refuse a draw that is not the configured dev selection; return its class counts."""
    ids = [str(row["id"]) for row in rows]
    dev = sa.set_ids("dev", repo_root() / "config/splits/runbook-v2")
    wanted = {bucket["doc_class"]: bucket["count"] for bucket in dataset.strata["buckets"]}
    counts = dict(Counter(row.get("expected_doc_class") for row in rows))
    if len(ids) != expected_n or len(set(ids)) != expected_n or set(ids) - dev or counts != wanted:
        raise sa.ArmError(f"draw must contain exactly {expected_n} unique dev documents at the configured class counts")
    if parent and (set(ids) - set(parent["ids"]) or dataset.revision != revision or dataset.staged_overlay != OVERLAY):
        raise sa.ArmError("pipeline draw must nest within its same-source rc.17 parent draw")
    if any(not row.get("expected_subclass") or not str(row.get("doc_text") or "").strip() for row in rows):
        raise sa.ArmError("draw contains missing subclass truth or empty document text")
    if shortest and [row["id"] for row in rows if row["expected_doc_class"] == "merger_agreement"] != [shortest["id"]]:
        raise sa.ArmError("smoke must contain only the shortest parent merger")
    return counts


def prepare(destination: Path | None = None, *, pipeline: bool = False, smoke: bool = False) -> dict[str, Any]:
    """Verify and materialize the shared draw, without preparing or changing any run lock."""
    from mailroom_sandbox.corpus import prepare_subset

    if pipeline and smoke:
        raise sa.ArmError("select only one pipeline preparation size")
    loaded = specs()
    nested = pipeline or smoke
    parent = prepare(pipeline=smoke) if nested else None
    study_id, selected, expected_n = _study_target(loaded, pipeline=pipeline, smoke=smoke)
    dataset = selected.dataset
    shortest = _smoke_shortest(dataset) if smoke else None
    destination = destination or runtime_dir() / "studies" / study_id / "headers"
    if parent and destination.resolve() == (runtime_dir() / "studies" / parent["study"] / "headers").resolve():
        raise sa.ArmError("pipeline preparation must not overwrite its parent study")
    destination.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=destination.parent) as scratch:
        staged = Path(scratch) / "dataset.jsonl"
        provenance = prepare_subset(dataset, staged)
        rows = sa._jsonl(staged)
        counts = _check_draw(rows, dataset, expected_n=expected_n, revision=loaded[ARMS[0]].dataset.revision,
                             parent=parent, shortest=shortest)
        _write_once(destination / "dataset.jsonl", staged.read_text(encoding="utf-8"),
                    "study dataset already exists with different bytes; preserve it and use a new destination")
    report = {"schema": "mailroom.sorter_review_preparation/v1", "study": study_id,
              "status": "prepared-not-executed", "dataset": provenance, "ids": sorted(str(row["id"]) for row in rows),
              "class_counts": counts, "max_document_chars": max(len(row["doc_text"]) for row in rows),
              "run_ids": [selected.run_id] if nested else [loaded[name].run_id for name in ARMS]}
    if shortest:
        report["shortest_merger"] = shortest
    if parent:
        report["parent_dataset_sha256"] = parent["dataset"]["sha256"]
    _write_once(destination / "preparation.json", json.dumps(report, indent=2, sort_keys=True) + "\n",
                "study preparation already exists with different bytes; preserve it")
    return report


def dirty_noncode_exception(path: Path, lock: Mapping[str, Any]) -> dict[str, Any] | None:
    """Evidence that a lock recorded as dirty ran committed code, or None when it cannot be shown.

    ``git.dirty`` covers the whole tree, so uncommitted reports or label files mark a lock dirty too.
    Preflight's launch gate (``job.launch_gate.code_check``) refuses a new paid lock while any code path
    is uncommitted, so a lock that exists after a ``preflight_ok`` event names a commit holding all the
    code it ran. The gate's ``SANDBOX_ALLOW_STALE_CHECKOUT`` override leaves no record, which is why this
    is an explicit, owner-approved exception that the archive records, never a default.
    """
    git, package = lock.get("git") or {}, lock.get("package") or {}
    commit = str(git.get("commit") or "")
    if git.get("dirty") is not True or not commit or not str(package.get("commit") or "").startswith(commit):
        return None
    events = path / "events.jsonl"
    preflight = [row for row in (sa._jsonl(events) if events.is_file() else []) if row.get("event") == "preflight_ok"]
    if not preflight:
        return None
    return {"kind": "dirty_noncode", "commit": package["commit"], "preflight_ok_at": preflight[-1].get("ts"),
            "basis": "the preflight launch gate refuses uncommitted code paths; git.dirty is whole-tree, so only "
                     "non-code files were uncommitted (not recorded: the gate's stale-checkout override)"}


def _lock(path: Path, *, accept_dirty_noncode: bool = False) -> dict[str, Any]:
    lock = json.loads((path / "spec.lock.json").read_text(encoding="utf-8"))
    checkpoint = json.loads((path / "checkpoint.json").read_text(encoding="utf-8"))
    if checkpoint.get("state") != "done":
        raise sa.ArmError(f"{path.name}: run must be done, not {checkpoint.get('state')!r}")
    if (lock.get("job") or {}).get("mock") or lock.get("lock_kind") != "spec.lock":
        raise sa.ArmError(f"{path.name}: require real executed runs, not mock or derived rescores")
    if (lock.get("git") or {}).get("dirty") is not False and not (
            accept_dirty_noncode and dirty_noncode_exception(path, lock)):
        raise sa.ArmError(f"{path.name}: require a clean, committed execution revision")
    actual = hashlib.sha256((path / "dataset.jsonl").read_bytes()).hexdigest()
    if (lock.get("dataset") or {}).get("sha256") != actual:
        raise sa.ArmError(f"{path.name}: dataset bytes do not match the locked sha256")
    return lock


def _identity(lock: Mapping[str, Any]) -> dict[str, Any]:
    dataset = lock.get("dataset") or {}
    overlay = (dataset.get("metadata") or {}).get("staged_overlay") or {}
    return {"dataset_sha256": dataset.get("sha256"),
            "overlay": (overlay.get("version"), overlay.get("manifest_sha256")),
            "code_commit": (lock.get("git") or {}).get("commit"),
            "package_commit": (lock.get("package") or {}).get("commit"),
            "dependency_sources": lock.get("dependency_sources"),
            "effective_confidence": lock.get("effective_confidence"),
            "vendor_hotfixes": lock.get("vendor_hotfixes"),
            "scoring_hotfixes": lock.get("scoring_hotfixes")}


def _load_review(path: Path, lock: Mapping[str, Any], source: sa.Arm) -> sa.Arm:
    reviewer = lock.get("reviewer") or {}
    if (lock.get("task") != "sorter_reviewer" or reviewer.get("backend") != "decisions"
            or not (reviewer.get("question_set") or {}).get("handoff")
            or reviewer.get("handoff_run") != source.run_id):
        raise sa.ArmError(f"{path.name}: require a Decisions reviewer with the matching sorter's frozen handoff")
    frozen = reviewer.get("handoff") or {}
    reviewed = sa._load_artifacts(path, lock, task="sorter_reviewer", model=str(reviewer.get("model") or ""))
    for doc_id, item in source.items.items():
        prediction = item.get("pred") or {}
        if not item.get("ok") or item.get("error") or not prediction.get("doc_type"):
            continue
        expected = {"sorter_doc_type": prediction.get("doc_type"),
                    "sorter_doc_subclass": prediction.get("doc_subclass") or prediction.get("contract_subtype"),
                    "sorter_confidence": prediction.get("confidence")}
        if not _same_handoff(frozen.get(doc_id), expected):
            raise sa.ArmError(f"{path.name}: frozen handoff differs from the sorter for {doc_id}")
        result = reviewed.items.get(doc_id) or {}
        if result.get("ok") and not result.get("error"):
            sent = (result.get("pred") or {}).get("handoff") or {}
            # The pipeline's own builder says what the reviewer was sent (rounded, NaN kept as NaN).
            built = build_handoff(**expected)
            if not sent or not _same_handoff({key: sent.get(key) for key in expected},
                                             {key: built[key] for key in expected}):
                raise sa.ArmError(f"{path.name}: returned answer did not read the locked sorter handoff for {doc_id}")
    return reviewed


AGREEMENT_SUFFIX = "+agreement"


def agreement_arm(arm: sa.Arm) -> sa.Arm:
    """``arm``'s reviewer answers gated on sorter agreement instead of the doc_type probability (offline)."""
    items = {}
    for doc_id, item in arm.items.items():
        pred = item.get("pred")
        if isinstance(pred, Mapping):
            item = {**item, "pred": with_gate_signal(pred, pred.get("handoff"), "sorter_agreement")}
        items[doc_id] = item
    return replace(arm, items=items)


def _same_handoff(left: Any, right: Any) -> bool:
    """Handoff equality where NaN equals NaN: independently parsed JSON NaNs never compare equal."""
    def norm(value: Any) -> Any:
        if isinstance(value, Mapping):
            return {key: norm(item) for key, item in value.items()}
        return "NaN" if isinstance(value, float) and math.isnan(value) else value
    return norm(left) == norm(right)


def _probability(value: Any) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return float(value) if 0 <= value <= 1 and math.isfinite(value) else None


def sorter_low_bands(confidence: Mapping[str, Any]) -> dict[str, float]:
    """Resolve the frozen per-class sorter bands with the HF-037 node override semantics."""
    from mailroom_sandbox.vendor_hotfixes import node_thresholds

    if not confidence:
        raise sa.ArmError("study locks lack frozen effective confidence bands")
    shared = {key: value for key, value in confidence.items() if key != "by_class"}
    by_class = confidence.get("by_class") or {}
    result = {}
    for label in ("__default__", *by_class):
        overrides = {key: value for key, value in (by_class.get(label) or {}).items() if value is not None}
        low = node_thresholds({**shared, **overrides}, "sorter").get("low", 0.70)
        value = _probability(low)
        if value is None:
            raise sa.ArmError(f"invalid frozen sorter low band for {label}")
        result[label] = value
    return result


def _sum_known(first: float | None, second: float | None) -> float | None:
    return first + second if first is not None and second is not None else None


def compose(sorter: Sequence[sa.Outcome], reviewer: Sequence[sa.Outcome], *, cutoff: float,
            has_text: Mapping[str, bool], labels: Sequence[str], low_bands: Mapping[str, float],
            preserve_sorter_abstention: bool = False) -> list[sa.Outcome]:
    """One-pass classification routing replay, not an execution of the full graph or its retries."""
    from pipeline.decision_review import DecisionAnswer, decide_review

    if [row.doc_id for row in sorter] != [row.doc_id for row in reviewer]:
        raise sa.ArmError("sorter and reviewer outcomes must be paired")
    combined = []
    for base, review in zip(sorter, reviewer):
        confidence = _probability(base.confidence)
        low = low_bands.get(base.pred_class, low_bands["__default__"])
        answer = (None if review.failed else
                  DecisionAnswer(review.pred_class, None, review.confidence, "locked-reviewer"))
        route = decide_review(base.pred_class, answer, eligible=labels,
                              cutoffs=dict.fromkeys(labels, cutoff), has_text=has_text[base.doc_id],
                              sorter_unsure=confidence is None or confidence < low)
        failed = base.failed or review.failed
        base_reasons = base.abstain_reasons if preserve_sorter_abstention else ()
        reasons = tuple(dict.fromkeys((*base_reasons, *review.abstain_reasons, *route.causes)))
        combined.append(replace(review, failed=failed, class_ok=review.class_ok and not failed,
                                sub_ok=review.sub_ok and not failed, unit_ok=review.unit_ok and not failed,
                                pred_class=sa.FAILED if failed else review.pred_class,
                                confidence=None if failed else review.confidence,
                                hub_sub_ok=review.hub_sub_ok and not failed,
                                hub_unit_ok=review.hub_unit_ok and not failed,
                                abstained=not failed and ((preserve_sorter_abstention and base.abstained) or review.abstained
                                                         or route.destination == "human_review"),
                                abstain_reasons=reasons, latency_ms=_sum_known(base.latency_ms, review.latency_ms),
                                cost_usd=_sum_known(base.cost_usd, review.cost_usd),
                                reported_cost_usd=_sum_known(base.reported_cost_usd, review.reported_cost_usd),
                                tokens=tuple(left + right for left, right in zip(base.tokens, review.tokens)),
                                started_ts=None, finished_ts=None))
    return combined


def _routing(rows: Sequence[sa.Outcome]) -> dict[str, Any]:
    total = len(rows)
    accepted = [row for row in rows if not row.failed and not row.abstained]
    wrong = sum(not row.class_ok for row in accepted)
    provider_complete = all(row.reported_cost_usd is not None for row in rows)
    costs = [row.reported_cost_usd if provider_complete else row.cost_usd for row in rows]
    total_cost = sum(cost for cost in costs if cost is not None) if all(cost is not None for cost in costs) else None
    return {"n": total, "failed": sum(row.failed for row in rows),
            "human_review": sum(row.abstained for row in rows), "automatic": len(accepted),
            "coverage": len(accepted) / total, "wrong_automatic": wrong,
            "wrong_automatic_over_all": wrong / total,
            "automatic_class_accuracy": (len(accepted) - wrong) / len(accepted) if accepted else None,
            "wrong_automatic_risk_ci95": wilson(wrong, len(accepted)),
            "model_cost_usd": total_cost,
            "cost_basis": ("provider" if provider_complete else "list_price") if total_cost is not None else None,
            "cost_per_correct_automatic_usd": total_cost / (len(accepted) - wrong)
            if total_cost is not None and len(accepted) > wrong else None,
            "per_class": {label: _routing([row for row in rows if row.truth_class == label])
                          for label in sorted({row.truth_class for row in rows})} if len({row.truth_class for row in rows}) > 1
                         else {}}


def _check_cutoffs(cutoffs: Sequence[float]) -> None:
    if not cutoffs or any(_probability(cutoff) is None or cutoff <= 0 for cutoff in cutoffs):
        raise sa.ArmError("reviewer cutoffs must be finite numbers in (0, 1]")
    if 0.95 not in cutoffs:
        raise sa.ArmError("cutoff grid must include the displayed exploratory reference 0.95")


def _study_identity(locks: Mapping[str, Mapping[str, Any]]) -> dict[str, Any]:
    """The identity every study lock shares, refused when incomplete, unpinned or mixed."""
    first = _identity(locks[ARMS[0]])
    if any(not first[key] for key in first):
        raise sa.ArmError("study locks lack code, dependency or hotfix identity")
    if first["overlay"] != (OVERLAY, staged_overlay.fingerprint(OVERLAY)):
        raise sa.ArmError("study requires the pinned rc.17 gold-label overlay")
    if first["scoring_hotfixes"] != scoring_hotfixes.describe():
        raise sa.ArmError("current scoring hotfixes differ from the executed study; use its locked code revision")
    if any(_identity(lock) != first for lock in locks.values()):
        raise sa.ArmError("study locks differ in dataset, overlay, code, dependencies or hotfixes")
    return first


def _check_reviewer_lock(arm: sa.Arm, reviewer: Mapping[str, Any], expected: Any) -> None:
    question_path = repo_root() / "config/decisions" / f"{expected.questions}.yaml"
    if (reviewer.get("backend") != "decisions" or reviewer.get("questions") != expected.questions
            or reviewer.get("questions_sha256") != hashlib.sha256(question_path.read_bytes()).hexdigest()
            or reviewer.get("question_set") != load_question_set(expected.questions)
            or reviewer.get("max_input_chars") != expected.max_input_chars):
        raise sa.ArmError(f"{arm.run_id}: locked questions or input window differ from the study")


def _check_arm_config(name: str, arm: sa.Arm, lock: Mapping[str, Any], spec: Any) -> None:
    """Refuse an arm whose locked dataset, run ID, model or reviewer differs from its study config."""
    requested = (lock.get("spec_core") or {}).get("dataset")
    if (requested != spec.dataset.request_core() or
            lock["dataset"].get("revision_requested") != spec.dataset.revision):
        raise sa.ArmError(f"{name}: locked dataset source or selection differs from the study")
    if arm.run_id != spec.run_id:
        raise sa.ArmError(f"{name}: locked run ID differs from the study")
    wanted = spec.reviewer.model if spec.reviewer else spec.engine.model
    if arm.model != wanted:
        raise sa.ArmError(f"{arm.run_id}: model differs from the study: {arm.model!r} != {wanted!r}")
    if spec.reviewer:
        _check_reviewer_lock(arm, lock["reviewer"], spec.reviewer)


def _paired_dev_ids(arms: Mapping[str, sa.Arm], spec: Any, *, split_dir: Path, expected_n: int) -> list[str]:
    """The paired dev IDs, refused unless every arm covers them with valid class/subclass truth."""
    ids = sa.pair(list(arms.values()), split_dir=split_dir)
    if len(ids) != expected_n or set(ids) - sa.set_ids("dev", split_dir):
        raise sa.ArmError(f"study needs exactly {expected_n} paired dev documents, with no calibration/pool/held-out rows")
    buckets = spec.dataset.strata["buckets"]
    allowed = {bucket["doc_class"] for bucket in buckets}
    for arm in arms.values():
        dataset_rows = sa._jsonl(arm.path / "dataset.jsonl")
        if set(arm.truth) != set(ids) or len(dataset_rows) != len(ids):
            raise sa.ArmError(f"{arm.run_id}: items do not cover every locked document")
        if any(label not in allowed or not subclass for label, subclass in arm.truth.values()):
            raise sa.ArmError(f"{arm.run_id}: missing or invalid class/subclass ground truth")
    if expected_n == 500:
        counts = dict(Counter(label for label, _ in arms[ARMS[0]].truth.values()))
        if counts != {bucket["doc_class"]: bucket["count"] for bucket in buckets}:
            raise sa.ArmError("study class counts differ from the configured 500-document strata")
    return ids


def _cutoff_rows(rows: Sequence[sa.Outcome], *, cutoff: float, labels: Sequence[str],
                 preserve: bool) -> list[sa.Outcome]:
    """A single arm's outcomes routed at ``cutoff``: low, missing or off-label confidence goes to a person."""
    return [replace(row, abstained=not row.failed and ((preserve and row.abstained)
                                                      or _probability(row.confidence) is None
                                                      or row.confidence < cutoff or row.pred_class not in labels))
            for row in rows]


def _curves(arms: Mapping[str, sa.Arm], outcomes: Mapping[str, Sequence[sa.Outcome]],
            agreement: Mapping[str, Sequence[sa.Outcome]], cutoffs: Sequence[float],
            route: Mapping[str, Any]) -> tuple[list[dict[str, Any]], dict[tuple[str, float], list[sa.Outcome]]]:
    """Routing curves for every condition and cutoff, and the rows each one routed."""
    curves = []
    sweeps = {}
    for cutoff in cutoffs:
        for name in ARMS[:2]:
            rows = _cutoff_rows(outcomes[name], cutoff=cutoff, labels=route["labels"],
                                preserve=arms[name].task == "sorter_reviewer")
            sweeps[name, cutoff] = rows
            curves.append({"condition": name, "cutoff": cutoff, **_routing(rows)})
        for name, source in zip(ARMS[2:], ARMS[:2]):
            preserve = arms[source].task == "sorter_reviewer"
            rows = compose(outcomes[source], outcomes[name], cutoff=cutoff, preserve_sorter_abstention=preserve, **route)
            sweeps[name, cutoff] = rows
            curves.append({"condition": name, "cutoff": cutoff, **_routing(rows)})
            rows = compose(outcomes[source], agreement[name], cutoff=cutoff, preserve_sorter_abstention=preserve, **route)
            curves.append({"condition": f"{name}{AGREEMENT_SUFFIX}", "cutoff": cutoff, **_routing(rows)})
    return curves, sweeps


_ENDPOINTS = {"human_review": lambda row: row.abstained,
              "correct_automatic": lambda row: not row.failed and not row.abstained and row.class_ok,
              "wrong_automatic": lambda row: not row.failed and not row.abstained and not row.class_ok}


def _reviewed_conditions(arms: Mapping[str, sa.Arm], outcomes: Mapping[str, Sequence[sa.Outcome]],
                         sweeps: Mapping[tuple[str, float], Sequence[sa.Outcome]],
                         route: Mapping[str, Any]) -> dict[str, Any]:
    """Each sorter + reviewer condition at the exploratory 0.95 cutoff, paired against its sorter alone."""
    joint = {}
    for name, source in zip(ARMS[2:], ARMS[:2]):
        rows = compose(outcomes[source], outcomes[name], cutoff=0.95,
                       preserve_sorter_abstention=arms[source].task == "sorter_reviewer", **route)
        composed_arm = replace(arms[name], run_id=f"{arms[source].run_id}+reviewer", concurrency=None, run_wall_seconds=None)
        joint[name] = {"summary": sa.arm_summary(composed_arm, rows, labels=route["labels"]),
                       "routing_at_0.95": _routing(rows), "latency_basis": "sum of sequential per-document calls",
                       "source_runs": [arms[source].run_id, arms[name].run_id]}
        baseline = sweeps.get((source, 0.95))
        if baseline is not None:
            joint[name]["exploratory_paired_routing_at_0.95"] = {
                endpoint: asdict(mcnemar([event(row) for row in baseline], [event(row) for row in rows]))
                for endpoint, event in _ENDPOINTS.items()}
    return joint


def readout(runs_dir: Path, *, split_dir: Path | None = None, expected_n: int = 500,
            cutoffs: Sequence[float] = CUTOFFS, n_boot: int = sa.N_BOOT, n_perm: int = sa.N_PERM) -> dict[str, Any]:
    _check_cutoffs(cutoffs)
    paths = {name: runs_dir / f"{PREFIX}-{name}" for name in ARMS}
    locks = {name: _lock(path) for name, path in paths.items()}
    first = _study_identity(locks)
    low_bands = sorter_low_bands(first["effective_confidence"])
    arms = {name: sa.load_arm(paths[name]) for name in ARMS[:2]}
    for name, source in zip(ARMS[2:], ARMS[:2]):
        arms[name] = _load_review(paths[name], locks[name], arms[source])
    configured = specs()
    for name, arm in arms.items():
        _check_arm_config(name, arm, locks[name], configured[name])
    split_dir = split_dir or repo_root() / "config/splits/runbook-v2"
    ids = _paired_dev_ids(arms, configured[ARMS[0]], split_dir=split_dir, expected_n=expected_n)
    units = load_unit_table(split_dir)
    labels = sorted({arms[ARMS[0]].truth[doc_id][0] for doc_id in ids})
    outcomes = {name: sa.outcomes(arm, ids, units) for name, arm in arms.items()}
    text = {str(row["id"]): bool(str(row.get("doc_text") or "").strip()) for row in sa._jsonl(paths[ARMS[0]] / "dataset.jsonl")}
    route = {"has_text": text, "labels": labels, "low_bands": low_bands}
    native = {name: sa.arm_summary(arm, outcomes[name], labels=labels) for name, arm in arms.items()}
    # The same reviewer answers gated on sorter agreement (reviewer.gate_signal), no extra call.
    agreement = {}
    for name in ARMS[2:]:
        transformed = agreement_arm(arms[name])
        agreement[name] = [replace(row, confidence=_probability(
            (transformed.items[row.doc_id].get("pred") or {}).get("confidence")))
            for row in sa.outcomes(transformed, ids, units)]
    curves, sweeps = _curves(arms, outcomes, agreement, cutoffs, route)
    joint = _reviewed_conditions(arms, outcomes, sweeps, route)
    direct = sa.compare_pair(outcomes[ARMS[0]], outcomes[ARMS[1]], labels=labels, n_boot=n_boot, n_perm=n_perm)
    return {"schema": "mailroom.sorter_review_study/v1", "study": PREFIX, "status": "exploratory-dev-only",
            "routing_basis": "offline-one-pass-replay-of-real-calls",
            "n": len(ids), "ids": ids, "dataset_sha256": first["dataset_sha256"], "overlay": first["overlay"],
            "code_commit": first["code_commit"], "native_arms": native, "reviewed_conditions": joint,
            "direct_sorter_pair": direct, "routing_curves": curves, "sorter_low_bands": low_bands,
            "cautions": ["Threshold curves are dev-set exploration, not calibrated or confirmatory evidence.",
                         "Reviewer conditions replay one-pass routing, not full graph retries or extraction.",
                         "The same Jev version is invoked twice; its errors need not be independent.",
                         f"'{AGREEMENT_SUFFIX}' curves gate the same reviewer answers on sorter agreement "
                         "(reviewer.gate_signal: sorter_agreement); a cutoff read from them applies only to that signal.",
                         "Combined latency is summed service time, not measured end-to-end throughput."]}


def render(report: Mapping[str, Any]) -> str:
    lines = ["# Sorter / reviewer dev500 readout", "", "Exploratory dev-set evidence; no held-out claim.", "",
             "| Condition | Class accuracy | Human review | Automatic | Wrong automatic | Cost USD | Sequential p50 ms |",
             "| --- | ---: | ---: | ---: | ---: | ---: | ---: |"]
    for name in ARMS:
        summary = (report["reviewed_conditions"][name]["summary"] if name in ARMS[2:] else report["native_arms"][name])
        routing = (report["reviewed_conditions"][name]["routing_at_0.95"] if name in ARMS[2:] else
                   next(row for row in report["routing_curves"] if row["condition"] == name and row["cutoff"] == 0.95))
        cost = summary["cost"]["accurate_total_usd"]
        latency = summary["latency_ms"]["p50"]
        lines.append(f"| {name} | {summary['class_accuracy']:.3f} | {routing['human_review']} | {routing['automatic']} "
                     f"| {routing['wrong_automatic']} | {cost if cost is not None else 'unavailable'} "
                     f"| {latency if latency is not None else 'unavailable'} |")
    lines += ["", "Routing table uses the exploratory 0.95 cutoff; all cutoffs are in JSON/CSV; per-class denominators are in JSON only.",
              "Failures remain in the 500-document denominator and are not counted as automatic routing.", ""]
    lines += [f"- {caution}" for caution in report["cautions"]]
    return "\n".join(lines) + "\n"


def curve_csv(report: Mapping[str, Any]) -> str:
    output = io.StringIO()
    keys = [key for key in report["routing_curves"][0] if key != "per_class"]
    writer = csv.DictWriter(output, fieldnames=keys, extrasaction="ignore")
    writer.writeheader()
    writer.writerows(report["routing_curves"])
    return output.getvalue()
