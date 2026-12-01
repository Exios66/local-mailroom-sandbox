"""Attempt table for the offline acceptance-rule calibration (no model call; runs are only read).

One row per dev/calibration document of a finished pipeline run, holding **every** recorded
extraction attempt with its confidence, the judge's verdict and the gate scorer's quality of that
attempt's own extraction (``pair_report._score``, templated fields dropped as the gate drops them),
plus the run's final route and review causes. :func:`pool` keeps one row per document and class:
the one from the most recently created run; the others are kept apart for a sensitivity check.

Design: docs/design/specs/2026-11-30-acceptance-rule-calibration-design.md.
"""

from __future__ import annotations

import hashlib
import json
from collections import Counter
from pathlib import Path
from typing import Any, Mapping, Sequence

from mailroom_sandbox.job.judge_policy import DEFAULT_SETS, FINISHED_STATES, JUDGE_DEFAULT_REASONING_EFFORT


class AcceptanceError(RuntimeError):
    """A run or a pool the calibration refuses to read."""


def routing_digest(confidence_block: Mapping[str, Any], doc_class: str) -> str:
    """A short digest of the routing settings one class ran with (shared keys plus its ``by_class`` block)."""
    from mailroom_sandbox.job.routing_audit import thresholds_for

    text = json.dumps(thresholds_for(confidence_block, doc_class), sort_keys=True, default=str)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:12]


def _class_thresholds(confidence_block: Mapping[str, Any], doc_class: str) -> dict[str, Any]:
    from mailroom_sandbox.job.routing_audit import thresholds_for

    return thresholds_for(confidence_block, doc_class)


def _number(value: Any) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return float(value)


#: Sets never used for tuning, in any committed split.
SEALED_SETS = ("heldout", "pool")


def sealed_ids(root: Path | None = None) -> frozenset[str]:
    """Every id that is heldout or pool in any committed split, or listed in its heldout id files.

    ``*.exclude.ids`` files are complements (everything a draw leaves out) and are never read here.

    A run assigns its documents through the split it drew from; an older split can call dev or
    calibration a document the current split seals, so the union is dropped from every fit.
    """
    from mailroom_sandbox.experiment_splits import split_dirs

    out: set[str] = set()
    for split in split_dirs(root):
        assignments = split / "assignments.jsonl"
        if assignments.is_file():
            for line in assignments.read_text(encoding="utf-8").splitlines():
                if line.strip():
                    row = json.loads(line)
                    if row.get("set") in SEALED_SETS:
                        out.add(str(row.get("id")))
        for ids in (p for p in split.glob("heldout*.ids") if not p.name.endswith(".exclude.ids")):
            out.update(t.split()[0] for t in ids.read_text(encoding="utf-8").splitlines()
                       if t.strip() and not t.lstrip().startswith("#"))
    return frozenset(out)


def rows_from_arm(arm: Mapping[str, Mapping[str, Any]], sets_by_id: Mapping[str, str], *, run_id: str,
                  routing: Mapping[str, Any], text_revision: str | None, pre_hf041: bool,
                  prompts: Mapping[str, Any], sets: Sequence[str] = DEFAULT_SETS,
                  sealed: frozenset[str] = frozenset(),
                  ) -> tuple[list[dict[str, Any]], Counter[str]]:
    """One row per document in ``sets`` and not in ``sealed``; ``arm`` is :func:`pair_report.load_arm`'s mapping."""
    from mailroom_sandbox.job.pair_report import TEMPLATED_FIELDS, _score, without_fields

    skipped: Counter[str] = Counter()
    out: list[dict[str, Any]] = []
    for doc_id, entry in arm.items():
        split = sets_by_id.get(str(doc_id))
        if split not in sets:
            skipped[f"set:{split or 'unassigned'}"] += 1
            continue
        if str(doc_id) in sealed:
            skipped["sealed_in_another_split"] += 1
            continue
        item, row = entry.get("item") or {}, entry.get("row") or {}
        pred = item.get("pred")
        if not isinstance(pred, Mapping):
            skipped["no_pred"] += 1
            continue
        if pred.get("stage") not in ("archived", "review"):
            skipped[f"stage:{pred.get('stage') or 'none'}"] += 1
            continue
        if not pred.get("extraction_attempt_history"):
            skipped["no_attempt_history"] += 1
            continue
        cls = str(row.get("expected_doc_class") or "")
        scored_row = without_fields(row, TEMPLATED_FIELDS.get(cls, ()))
        attempts = []
        for n, attempt in enumerate(pred.get("extraction_attempt_history") or (), start=1):
            if not isinstance(attempt, Mapping):
                continue
            extracted = attempt.get("extracted_data")
            quality = (_score(scored_row, {**pred, "extracted_data": dict(extracted)})
                       if isinstance(extracted, Mapping) else None)
            attempts.append({"attempt_no": attempt.get("attempt_no") or n, "kind": attempt.get("kind"),
                             "confidence": _number(attempt.get("extraction_confidence")),
                             "verdict": attempt.get("judge_verdict"),
                             "schema_valid": attempt.get("schema_valid", True) is not False,
                             "gate_ok": attempt.get("gate_ok", True) is not False,
                             "has_extraction": isinstance(extracted, Mapping),
                             "quality": None if quality is None else float(quality)})
        causes = pred.get("review_causes")
        gt = row.get("gt_fields")
        out.append({
            "id": str(doc_id), "class": cls, "subclass": pred.get("doc_subclass") or row.get("expected_subclass"),
            "set": split, "run_id": run_id, "routing_digest": routing_digest(routing, cls),
            "thresholds": _class_thresholds(routing, cls),
            "prompts": dict(prompts), "text_revision": text_revision, "pre_hf041": pre_hf041,
            "final_route": pred["stage"],
            "final_causes": sorted(map(str, causes)) if isinstance(causes, (list, tuple)) else [],
            "selected_attempt": pred.get("selected_attempt"),
            "labelled_fields": len(gt) if isinstance(gt, Mapping) else None,
            "attempts": attempts,
        })
    return out, skipped


def _collect(run: str | Path, *, runs_root: Path | None, assignments: Path | None, sets: Sequence[str],
             activate: bool) -> dict[str, Any]:
    from mailroom_sandbox import rescore
    from mailroom_sandbox.job.attempt_replay import ReplayError, _verify_dataset
    from mailroom_sandbox.job.judge_policy import JudgePolicyError, _assignments, judge_identity
    from mailroom_sandbox.job.pair_report import load_arm

    try:
        files = rescore.locate(run, runs_root=runs_root)
        lock = rescore._finished_lock(files, force=False)
    except (FileNotFoundError, rescore.RescoreError) as exc:
        raise AcceptanceError(str(exc)) from exc
    if lock.get("task") not in (None, "pipeline"):
        raise AcceptanceError(f"task {lock.get('task')!r} has no routing to calibrate")
    checkpoint = files.get("checkpoint.json")
    state = (json.loads(checkpoint.read_text(encoding="utf-8")) or {}).get("state") if checkpoint else None
    if state not in (None, *FINISHED_STATES):
        raise AcceptanceError(f"{lock.get('run_id') or files.path.name}: its checkpoint says {state!r}")
    try:
        verified = _verify_dataset(files.path, lock)
    except ReplayError as exc:
        raise AcceptanceError(str(exc)) from exc
    if not verified:
        raise AcceptanceError("dataset.jsonl has no verifiable locked digest")
    if activate:
        from mailroom_sandbox import runtime

        if not lock.get("profile"):
            raise AcceptanceError("the run's lock names no profile")
        with runtime.locked_runtime(dict(lock), {}):
            runtime.activate(str(lock["profile"]), load_env_file=False)
    try:
        judge = judge_identity(lock)
        sets_by_id = _assignments(lock, assignments)
    except JudgePolicyError as exc:
        raise AcceptanceError(str(exc)) from exc
    from mailroom_sandbox.job.routing_audit import legacy_thresholds

    routing = lock.get("effective_confidence")
    if routing is None:
        routing = legacy_thresholds(lock.get("confidence"))
    judge["prompt"] = (lock.get("prompt") or {}).get("agents", {}).get("judge") or (lock.get("prompt") or {}).get("default")
    run_id = lock.get("run_id") or files.path.name
    rows, skipped = rows_from_arm(
        load_arm(files.path), sets_by_id, run_id=run_id, routing=routing,
        text_revision=(lock.get("dataset") or {}).get("revision"), pre_hf041=judge.get("field_contract") is not True,
        prompts=(lock.get("prompt") or {}).get("agents") or {}, sets=sets, sealed=sealed_ids())
    return {"run_id": run_id, "created_at": lock.get("created_at"), "judge": judge,
            "confidence": routing, "rows": rows,
            "skipped": dict(sorted(skipped.items())),
            "provenance": {"dataset_revision": (lock.get("dataset") or {}).get("revision"),
                           "dataset_sha256": (lock.get("dataset") or {}).get("sha256"),
                           "staged_overlay": ((lock.get("dataset") or {}).get("metadata") or {}).get("staged_overlay")}}


#: The refusal of a lock whose subclass field list changed since; the list shapes extraction prompts only.
SUBCLASS_LOCK_REFUSAL = "job.subclass_schemas:"


def _in_child(run: str | Path, **kwargs: Any) -> dict[str, Any]:
    import multiprocessing
    from concurrent.futures import ProcessPoolExecutor

    with ProcessPoolExecutor(max_workers=1, mp_context=multiprocessing.get_context("spawn")) as pool_:
        return pool_.submit(_collect, run, **kwargs).result()


def collect(run: str | Path, *, runs_root: Path | None = None, assignments: Path | None = None,
            sets: Sequence[str] = DEFAULT_SETS, activate: bool = True) -> dict[str, Any]:
    """One run's rows. With ``activate`` the lock is activated in a fresh child process.

    Locked activation failures are refused; subclass field lists also affect SHF-018 scoring.
    A compatible derived rescore is required instead of silently bypassing a stale lock.
    """
    kwargs = {"runs_root": runs_root, "assignments": assignments, "sets": tuple(sets)}
    if not activate:
        return {**_collect(run, activate=False, **kwargs), "activation": {"activated": False, "reason": "not asked"}}
    try:
        return {**_in_child(run, activate=True, **kwargs), "activation": {"activated": True, "reason": None}}
    except RuntimeError as exc:
        raise AcceptanceError(f"locked activation refused; use a verified derived rescore: {exc}") from exc


def pool(runs: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    """One row per (document, class), from the run with the latest ``created_at``; one judge only."""
    if not runs:
        raise AcceptanceError("no runs")
    models = {r["judge"]["model"] for r in runs}
    if len(models) != 1:
        raise AcceptanceError(f"runs were judged by different models {sorted(map(str, models))}: never pooled")
    efforts = {r["judge"].get("reasoning_effort", JUDGE_DEFAULT_REASONING_EFFORT) for r in runs}
    if len(efforts) != 1:
        raise AcceptanceError(f"runs were judged at different reasoning efforts {sorted(efforts)}: never pooled")
    prompts = {json.dumps(r["judge"].get("prompt"), sort_keys=True) for r in runs}
    if len(prompts) != 1:
        raise AcceptanceError("runs used different judge prompts: never pooled")
    kept: dict[tuple[str, str], Mapping[str, Any]] = {}
    sensitivity: list[Mapping[str, Any]] = []
    for run in sorted(runs, key=lambda r: str(r.get("created_at") or ""), reverse=True):
        for row in run["rows"]:
            key = (row["id"], row["class"])
            if key in kept:
                sensitivity.append(row)
            else:
                kept[key] = row
    return {"documents": [kept[k] for k in sorted(kept)], "sensitivity": sensitivity,
            "judge": {"model": next(iter(models)), "reasoning_effort": next(iter(efforts)),
                      "prompt": runs[0]["judge"].get("prompt")},
            "runs": [{"run_id": r["run_id"], "created_at": r.get("created_at"), "rows": len(r["rows"]),
                      "skipped": r.get("skipped") or {}, "provenance": r.get("provenance"),
                      "activated": (r.get("activation") or {}).get("activated")} for r in runs]}
