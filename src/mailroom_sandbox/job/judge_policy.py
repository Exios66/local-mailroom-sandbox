"""Offline evidence for the per-class judge policy (HF-007's ``confidence.judge_above_band``).

No model call and nothing written to a run. For each finished pipeline run it reads every stored
document's ``extraction_attempt_history`` and takes the judge's **first** verdict on the document:
the decision ``judge_above_band`` controls. It scores that judged attempt with the gate's own scorer
(``pair_report._score``, templated fields dropped as the gate drops them), so a verdict is compared
with the quality of the extraction the judge actually saw, not with a later retry's.

Only documents whose committed split assignment is in ``sets`` (default dev and calibration) are
used: held-out and pool documents are dropped before anything is counted (critical regression 3).

Per class it reports, against the 0.90 quality bar:

* the 2x2 table: the judge's verdict (``complete`` vs ``partial``/``incomplete``) by met / missed;
* **catches** (a flagged extraction that missed the bar), **disturbs** (a flagged one that met it,
  sent to repair or review for nothing) and **passes** (a ``complete`` one that missed: the judge
  did not catch it either way);
* for each candidate band, what skipping the judge at or above it would lose (catches) and save
  (judged documents, disturbs);
* a recommendation, which is evidence and not a setting:

  - ``skip_above_band``: the lowest band with at least ``min_docs`` documents at or above it where
    the judge caught nothing. Skipping there loses no catch this sample shows, saves the judge's
    calls on those documents and removes the reviews it caused. A YAML snippet is printed.
  - ``keep_judge``: the judge's flags catch more below-bar extractions than they disturb.
  - ``owner_decision``: the judge catches some, but disturbs as many or more; skipping trades
    those catches for fewer reviews and calls, which the bars decide, not this report.
  - ``insufficient_evidence``: fewer than ``min_docs`` judged, scored documents.

Runs judged by different judge models, or at different judge reasoning efforts, are never pooled.
Runs with and without class judge guidance
(HF-039), or with and without the field contract (HF-041), are pooled only with
``allow_mixed_guidance``, and the report says which ran.
"""

from __future__ import annotations

import json
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any, Iterable, Mapping, Sequence

QUALITY_BAR = 0.90
MIN_DOCS = 10
DEFAULT_SETS = ("dev", "calibration")
FLAGGED = ("partial", "incomplete")
VERDICTS = ("complete", *FLAGGED)
LABEL = "offline judge-policy evidence (dev/calibration only)"
# Checkpoint states whose stored items are final; prepared, running and paused runs are refused.
FINISHED_STATES = ("done", "failed")


class JudgePolicyError(RuntimeError):
    """A run or set of runs that cannot give trustworthy judge evidence."""


def _assignments(lock: Mapping[str, Any], path: Path | None) -> dict[str, str]:
    from mailroom_sandbox.experiment_splits import split_dir_of_spec

    if path is None:
        split = split_dir_of_spec(lock.get("dataset") if isinstance(lock.get("dataset"), dict) else None)
        if split is None:
            raise JudgePolicyError("no committed split identifies this run's documents; pass --assignments")
        path = split / "assignments.jsonl"
    out: dict[str, str] = {}
    for line in Path(path).read_text(encoding="utf-8").splitlines():
        if line.strip():
            row = json.loads(line)
            out[str(row.get("id"))] = str(row.get("set") or "")
    return out


# The judge's reasoning effort in config/taxonomy.overlay.yaml. A lock records only a run's own
# agent_knobs, so a lock without a judge knob ran at this effort (tests pin it to the overlay).
JUDGE_DEFAULT_REASONING_EFFORT = "none"


def judge_identity(lock: Mapping[str, Any]) -> dict[str, Any]:
    """The judge that produced a run's verdicts: its model, its reasoning effort and whether HF-039
    guidance and the HF-041 field contract were on.

    The model comes from the judge's own locked assignment or route, never ``engine.model``: a
    profile can give the judge another model than the engine's. ``class_guidance`` and
    ``field_contract`` are each a bool when every class ran with the same setting, else
    ``per-class:default=on|off,<class>=on|off,...``.
    """
    assignments = lock.get("agent_assignments") or {}
    model = ((assignments.get("judge") or {}).get("model")
             or ((lock.get("agent_routes") or {}).get("judge") or {}).get("model"))
    if not model:
        raise JudgePolicyError("the run's lock records no judge model (agent_assignments or agent_routes)")
    confidence = lock.get("effective_confidence") or {}
    effort = ((lock.get("agent_knobs") or {}).get("judge") or {}).get("reasoning_effort")
    return {"model": model, "reasoning_effort": str(effort or JUDGE_DEFAULT_REASONING_EFFORT),
            "class_guidance": _switch(confidence, "judge_class_guidance"),
            "field_contract": _switch(confidence, "judge_field_contract")}


def _switch(confidence: Mapping[str, Any], key: str) -> bool | str:
    """A judge prompt switch as one value: a bool, or ``per-class:default=on|off,<class>=on|off,...``.

    The per-class form leads with the global default, which every class without its own value
    inherits, so two runs that differ only in that default never share an identity.
    """
    default = bool(confidence.get(key, False))
    by_class = {str(cls): bool(block.get(key, default))
                for cls, block in (confidence.get("by_class") or {}).items()
                if isinstance(block, Mapping) and block.get(key) is not None}
    if any(v != default for v in by_class.values()):
        return "per-class:" + ",".join(f"{c}={'on' if v else 'off'}"
                                       for c, v in [("default", default), *sorted(by_class.items())])
    return default


def first_judged_attempt(history: Iterable[Mapping[str, Any]]) -> Mapping[str, Any] | None:
    """The first attempt in the history the judge ruled on (``complete``/``partial``/``incomplete``)."""
    for entry in history or ():
        if isinstance(entry, Mapping) and entry.get("judge_verdict") in VERDICTS:
            return entry
    return None


def _number(value: Any) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return float(value)


def records_from_arm(arm: Mapping[str, Mapping[str, Any]], sets_by_id: Mapping[str, str], *,
                     sets: Sequence[str] = DEFAULT_SETS) -> tuple[list[dict[str, Any]], Counter[str]]:
    """One record per document the judge ruled on: class, set, confidence, verdict, attempt quality.

    ``arm`` is :func:`pair_report.load_arm`'s mapping. The quality is the gate scorer's score of the
    judged attempt's own extraction.
    """
    from mailroom_sandbox.job.pair_report import TEMPLATED_FIELDS, _score, without_fields

    skipped: Counter[str] = Counter()
    out: list[dict[str, Any]] = []
    for doc_id, entry in arm.items():
        split = sets_by_id.get(str(doc_id))
        if split not in sets:
            skipped[f"set:{split or 'unassigned'}"] += 1
            continue
        item, row = entry.get("item") or {}, entry.get("row") or {}
        pred = item.get("pred")
        # A document that failed later still keeps the verdict the judge gave on an earlier attempt;
        # dropping it would bias the evidence toward documents that finished.
        if not isinstance(pred, Mapping):
            skipped["no_pred"] += 1
            continue
        attempt = first_judged_attempt(pred.get("extraction_attempt_history") or ())
        if attempt is None:
            skipped["never_judged"] += 1
            continue
        confidence = _number(attempt.get("extraction_confidence"))
        extracted = attempt.get("extracted_data")
        if confidence is None or not isinstance(extracted, Mapping):
            skipped["no_confidence_or_extraction"] += 1
            continue
        cls = str(row.get("expected_doc_class") or "")
        quality = _score(without_fields(row, TEMPLATED_FIELDS.get(cls, ())), {**pred, "extracted_data": dict(extracted)})
        if quality is None:
            skipped["unscorable"] += 1
            continue
        out.append({"id": str(doc_id), "class": cls, "set": split, "attempt_no": attempt.get("attempt_no"),
                    "confidence": confidence, "verdict": attempt["judge_verdict"], "quality": float(quality)})
    return out, skipped


def _interval(k: int, n: int) -> list[float] | None:
    from mailroom_sandbox.gold_audit import clopper_pearson_interval

    if n <= 0:
        return None
    lower, upper = clopper_pearson_interval(k, n)
    return [round(lower, 4), round(upper, 4)]


def _tally(records: Sequence[Mapping[str, Any]], bar: float) -> dict[str, int]:
    t = {"complete_met": 0, "complete_missed": 0, "flagged_met": 0, "flagged_missed": 0}
    for r in records:
        side = "complete" if r["verdict"] == "complete" else "flagged"
        t[f"{side}_{'met' if r['quality'] >= bar else 'missed'}"] += 1
    return t


def evaluate_class(records: Sequence[Mapping[str, Any]], *, bar: float = QUALITY_BAR,
                   min_docs: int = MIN_DOCS) -> dict[str, Any]:
    """The judge's value on one class's records, and the recommended policy."""
    n = len(records)
    t = _tally(records, bar)
    catches, disturbs, passes = t["flagged_missed"], t["flagged_met"], t["complete_missed"]
    missed = catches + passes
    flagged = catches + disturbs
    bands = []
    for band in sorted({r["confidence"] for r in records}):
        above = [r for r in records if r["confidence"] >= band]
        ta = _tally(above, bar)
        bands.append({"band": band, "docs": len(above), "catches": ta["flagged_missed"],
                      "disturbs": ta["flagged_met"], "missed": ta["flagged_missed"] + ta["complete_missed"],
                      "missed_rate_ci95": _interval(ta["flagged_missed"] + ta["complete_missed"], len(above))})
    out: dict[str, Any] = {
        "docs": n, "table": t, "catches": catches, "disturbs": disturbs, "passes": passes,
        "judge_recall": {"k": catches, "n": missed, "ci95": _interval(catches, missed)},
        "flag_precision": {"k": catches, "n": flagged, "ci95": _interval(catches, flagged)},
        "bands": bands,
    }
    if n < min_docs:
        out["recommendation"] = {"policy": "insufficient_evidence",
                                 "why": f"{n} judged, scored document(s); need {min_docs}"}
        return out
    skip = next((b for b in bands if b["docs"] >= min_docs and b["catches"] == 0), None)
    if skip is not None:
        out["recommendation"] = {
            "policy": "skip_above_band", "judge_band_high": skip["band"],
            "docs_above": skip["docs"], "reviews_or_repairs_avoided": skip["disturbs"],
            "below_bar_above_band": skip["missed"], "missed_rate_ci95": skip["missed_rate_ci95"],
            "why": (f"at or above confidence {skip['band']:g} the judge caught none of the {skip['missed']} "
                    f"below-bar extraction(s) among {skip['docs']} judged documents and flagged {skip['disturbs']} "
                    "that met the bar; skipping it there loses no catch in this sample"),
        }
    elif catches > disturbs:
        out["recommendation"] = {"policy": "keep_judge",
                                 "why": f"its flags caught {catches} below-bar extraction(s) and disturbed {disturbs}"}
    else:
        out["recommendation"] = {"policy": "owner_decision",
                                 "why": (f"its flags caught {catches} below-bar extraction(s) but disturbed {disturbs} "
                                         "that met the bar; skipping trades those catches for fewer reviews and calls")}
    return out


def evaluate(records: Sequence[Mapping[str, Any]], *, bar: float = QUALITY_BAR,
             min_docs: int = MIN_DOCS) -> dict[str, dict[str, Any]]:
    by_class: dict[str, list[Mapping[str, Any]]] = defaultdict(list)
    for r in records:
        by_class[r["class"]].append(r)
    return {cls: evaluate_class(group, bar=bar, min_docs=min_docs) for cls, group in sorted(by_class.items())}


def yaml_snippet(classes: Mapping[str, Mapping[str, Any]]) -> str | None:
    """The run-config lines a ``skip_above_band`` recommendation corresponds to (None when there is none)."""
    lines = [f"    {cls}: {{judge_above_band: false, judge_band_high: {r['recommendation']['judge_band_high']:g}}}"
             for cls, r in classes.items() if r["recommendation"]["policy"] == "skip_above_band"]
    return "confidence:\n  by_class:\n" + "\n".join(lines) + "\n" if lines else None


def _collect(run: str | Path, *, runs_root: Path | None, assignments: Path | None, sets: Sequence[str],
             activate: bool) -> dict[str, Any]:
    from mailroom_sandbox import rescore
    from mailroom_sandbox.job.attempt_replay import _verify_dataset
    from mailroom_sandbox.job.pair_report import load_arm

    try:
        files = rescore.locate(run, runs_root=runs_root)
        lock = rescore._finished_lock(files, force=False)
    except (FileNotFoundError, rescore.RescoreError) as exc:
        raise JudgePolicyError(str(exc)) from exc
    if lock.get("task") not in (None, "pipeline"):
        raise JudgePolicyError(f"task {lock.get('task')!r} runs no judge")
    checkpoint = files.get("checkpoint.json")
    state = (json.loads(checkpoint.read_text(encoding="utf-8")) or {}).get("state") if checkpoint else None
    if state not in (None, *FINISHED_STATES):
        raise JudgePolicyError(f"{lock.get('run_id') or files.path.name}: its checkpoint says {state!r}; "
                               f"only a finished run ({', '.join(FINISHED_STATES)}) gives judge evidence")
    _verify_dataset(files.path, lock)
    if activate:
        from mailroom_sandbox import runtime

        if not lock.get("profile"):
            raise JudgePolicyError("the run's lock names no profile")
        with runtime.locked_runtime(dict(lock), {}):
            runtime.activate(str(lock["profile"]), load_env_file=False)
    records, skipped = records_from_arm(load_arm(files.path), _assignments(lock, assignments), sets=sets)
    return {"run_id": lock.get("run_id") or files.path.name, "path": str(files.path), "state": state,
            "judge": judge_identity(lock), "records": records, "skipped": dict(sorted(skipped.items()))}


def collect(run: str | Path, *, runs_root: Path | None = None, assignments: Path | None = None,
            sets: Sequence[str] = DEFAULT_SETS, activate: bool = True) -> dict[str, Any]:
    """One run's judged records. With ``activate`` the lock is activated in a fresh child process."""
    if not activate:
        return _collect(run, runs_root=runs_root, assignments=assignments, sets=sets, activate=False)
    import multiprocessing
    from concurrent.futures import ProcessPoolExecutor

    with ProcessPoolExecutor(max_workers=1, mp_context=multiprocessing.get_context("spawn")) as pool:
        return pool.submit(_collect, run, runs_root=runs_root, assignments=assignments, sets=tuple(sets),
                           activate=True).result()


def report(runs: Sequence[Mapping[str, Any]], *, bar: float = QUALITY_BAR, min_docs: int = MIN_DOCS,
           allow_mixed_guidance: bool = False) -> dict[str, Any]:
    """Pool collected runs (one judge model) and evaluate every class."""
    if not runs:
        raise JudgePolicyError("no runs")
    models = {r["judge"]["model"] for r in runs}
    if len(models) != 1:
        raise JudgePolicyError(f"runs were judged by different models {sorted(map(str, models))}: never pooled")
    # A run collected before the identity carried the effort ran at the overlay's default.
    efforts = {r["judge"].get("reasoning_effort", JUDGE_DEFAULT_REASONING_EFFORT) for r in runs}
    if len(efforts) != 1:
        raise JudgePolicyError(f"runs were judged at different judge reasoning efforts {sorted(efforts)}: never pooled")
    guidance = {r["judge"]["class_guidance"] for r in runs}
    if len(guidance) != 1 and not allow_mixed_guidance:
        raise JudgePolicyError("runs differ in HF-039 class judge guidance; pass allow_mixed_guidance to pool them")
    # A lock from before HF-041 records no switch: it ran without the contract.
    contract = {r["judge"].get("field_contract", False) for r in runs}
    if len(contract) != 1 and not allow_mixed_guidance:
        raise JudgePolicyError("runs differ in the HF-041 judge field contract; pass allow_mixed_guidance to pool them")
    seen: set[str] = set()
    records: list[dict[str, Any]] = []
    duplicates = 0
    for run in runs:  # a document judged in several runs counts once: the first run listed
        for r in run["records"]:
            if r["id"] in seen:
                duplicates += 1
                continue
            seen.add(r["id"])
            records.append(r)
    classes = evaluate(records, bar=bar, min_docs=min_docs)
    return {"label": LABEL, "quality_bar": bar, "min_docs": min_docs, "judge_model": next(iter(models)),
            "judge_reasoning_effort": next(iter(efforts)),
            "class_guidance": sorted(guidance, key=str), "field_contract": sorted(contract, key=str),
            "runs": [{"run_id": r["run_id"], "state": r.get("state"), "records": len(r["records"]),
                      "skipped": r["skipped"]} for r in runs],
            "docs": len(records), "duplicates_dropped": duplicates, "classes": classes,
            "yaml": yaml_snippet(classes)}


def digest(result: Mapping[str, Any]) -> str:
    """A short human summary of :func:`report`."""
    effort = result.get("judge_reasoning_effort", JUDGE_DEFAULT_REASONING_EFFORT)
    lines = [f"{result['label']}: judge {result['judge_model']} (reasoning {effort}), bar {result['quality_bar']:g}, "
             f"{result['docs']} documents from {len(result['runs'])} run(s)", "",
             "| Class | Docs | Catches | Disturbs | Passes | Recommendation |", "|---|---:|---:|---:|---:|---|"]
    for cls, r in result["classes"].items():
        rec = r["recommendation"]
        policy = rec["policy"] + (f" ({rec['judge_band_high']:g})" if "judge_band_high" in rec else "")
        lines.append(f"| {cls} | {r['docs']} | {r['catches']} | {r['disturbs']} | {r['passes']} | {policy} |")
    lines += ["", *[f"- {cls}: {r['recommendation']['why']}" for cls, r in result["classes"].items()]]
    if result.get("yaml"):
        lines += ["", "Run-config lines for the skip recommendations (evidence, not a setting):", "",
                  "```yaml", result["yaml"].rstrip(), "```"]
    return "\n".join(lines) + "\n"
