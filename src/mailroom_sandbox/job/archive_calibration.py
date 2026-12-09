"""Offline archive-threshold evidence; partial or disputed truth cannot certify safety."""
from __future__ import annotations

import hashlib
import json
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any, Mapping

from mailroom_sandbox.eval.extraction_scope import is_empty_gt
from mailroom_sandbox.job.gate import Bars, _wilson_upper, scored_fields
from mailroom_sandbox.job.pair_report import TEMPLATED_FIELDS
from mailroom_sandbox.job.routing_audit import _number, thresholds_for
from mailroom_sandbox.subclass_extraction import choose_schema

_SETS = {"dev", "calibration", "heldout", "pool"}
_META = {"confidence", "reasoning", "cuad_clauses", "cuad_family", "maud_answers", "maud_clause_labels"}


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _records(path: Path, key: str) -> dict[str, dict[str, Any]]:
    records = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        row = json.loads(line)
        identifier = row[key]
        if not isinstance(identifier, str) or not identifier or identifier in records:
            raise ValueError(f"invalid or duplicate {key} in {path.name}")
        records[identifier] = row
    return records


def label_coverage(expected: Mapping[str, Any], targets: set[str], score: Mapping[str, Any]) -> dict[str, Any]:
    presence = expected.get("gt_presence") or {}
    if isinstance(presence, str):
        presence = json.loads(presence)
    if not isinstance(presence, dict):
        raise ValueError("gt_presence must be an object")
    degraded = set(score.get("stale_hub_labels") or ()) | set(score.get("header_unseen") or ())
    known = set()
    absent = set()
    for name in targets - degraded:
        code = presence.get(name)
        if code == "populated" and not is_empty_gt(expected.get(name)):
            known.add(name)
        elif code == "schema_documented_absence" and is_empty_gt(expected.get(name)):
            absent.add(name)
    return {"targets": len(targets), "populated": len(known), "documented_absent": len(absent),
            "unknown_fields": sorted(targets - known - absent),
            "complete": bool(targets) and len(known | absent) == len(targets)}


def threshold_counts(rows: list[dict[str, Any]], cutoff: float, quality: float) -> dict[str, Any]:
    accepted = [row for row in rows if row["confidence"] >= cutoff]
    known = [row for row in accepted if row["truth_complete"]]
    failed = sum(row["quality"] < quality for row in known)
    unknown = len(accepted) - len(known)
    return {"accepted": len(accepted), "known": len(known), "known_below_target": failed,
            "unknown": unknown, "observed_below_target": sum(row["quality"] < quality for row in accepted),
            "worst_case_failure_rate": (failed + unknown) / len(accepted) if accepted else None,
            "known_failure_upper95": _wilson_upper(failed, len(known))}


def calibrate(rows: list[dict[str, Any]], *, bars: Bars) -> dict[str, Any]:
    dev = [row for row in rows if row["set"] == "dev"]
    validation = [row for row in rows if row["set"] == "calibration"]
    curve = [{"cutoff": cutoff, **threshold_counts(dev, cutoff, bars.quality)}
             for cutoff in sorted({row["confidence"] for row in dev})]
    candidate = next((point["cutoff"] for point in curve if point["known"] and not point["unknown"]
                      and point["known_below_target"] == 0), None)
    checked = threshold_counts(validation, candidate, bars.quality) if candidate is not None else None
    supported = (checked is not None and checked["known"] >= bars.min_scorable_per_class
                 and checked["unknown"] == 0 and checked["known_failure_upper95"] <= bars.wrong_archive_max)
    return {"dev_documents": len(dev), "calibration_documents": len(validation), "dev_curve": curve,
            "candidate": candidate, "validation": checked,
            "status": "prospective_validation_required" if supported else "insufficient_evidence",
            "promotable": False,
            "reason": "Retrospective, routing-selected evidence never changes runtime settings automatically."}


def _targets(row: Mapping[str, Any], pred: Mapping[str, Any], lock: Mapping[str, Any],
             registry: Mapping[str, Any], lists: Mapping[str, Any]) -> set[str]:
    cls = row["expected_doc_class"]
    entry = registry["classes"][cls]
    fields = entry["output_schema_fields"]
    unscored = {name for name, metadata in entry.get("fields", {}).items()
                if metadata.get("effective_status") in {"no_truth", "not_applicable"}}
    base = {"properties": {name: {} for name in fields}}
    if cls == "corporate_record":
        from mailroom_sandbox.corporate_extraction import registry_fingerprints, request_schema

        if registry_fingerprints() != lock.get("vendor_hotfixes", {}).get("corporate_registry_sha256"):
            raise ValueError("corporate request registry differs from lock")
        schema = request_schema(pred.get("doc_subclass"), base)
        return set(schema["properties"]) - set(TEMPLATED_FIELDS.get(cls, ())) - unscored
    schema, _reason = choose_schema(cls, pred.get("doc_subclass"), pred.get("classification_confidence"),
                                    base, lists, low=thresholds_for(lock["effective_confidence"], cls).get("low"),
                                    guide=False)
    return ((set(schema["properties"]) & set(scored_fields(cls) or ()))
            - set(TEMPLATED_FIELDS.get(cls, ())) - _META - unscored)


def report(run_dir: Path, assignments: Path, registry_path: Path, lists_path: Path, *,
           disputed_ids: frozenset[str] = frozenset(), bars: Bars | None = None) -> dict[str, Any]:
    bars = bars or Bars()
    checkpoint = json.loads((run_dir / "checkpoint.json").read_text())
    lock = json.loads((run_dir / "spec.lock.json").read_text())
    if checkpoint.get("state") != "done" or checkpoint.get("cursor") != checkpoint.get("total"):
        raise ValueError("completed run required")
    for key in ("run_id", "generation_id", "spec_hash"):
        if not lock.get(key) or checkpoint.get(key) != lock[key]:
            raise ValueError(f"checkpoint/lock identity mismatch: {key}")
    if lock.get("job", {}).get("mock") is not False or lock.get("task") != "pipeline":
        raise ValueError("live-origin pipeline run required")
    if lock.get("engine", {}).get("kind") != "openrouter":
        raise ValueError("this diagnostic requires the OpenRouter experiment path")
    if lock.get("judge"):
        raise ValueError("correcting-judge scores cannot establish first-extraction quality")
    if not lock.get("job", {}).get("subclass_schemas") or not lock.get("effective_confidence"):
        raise ValueError("frozen subclass schemas and effective confidence required")
    if _sha(run_dir / "dataset.jsonl") != lock["dataset"]["sha256"]:
        raise ValueError("prepared dataset differs from lock")
    if _sha(lists_path) != lock["spec_core"]["job"].get("subclass_fields_sha256"):
        raise ValueError("subclass field lists differ from lock")
    registry = json.loads(registry_path.read_text())
    lists = json.loads(lists_path.read_text())
    registry_sha = hashlib.sha256(json.dumps(registry, sort_keys=True, separators=(",", ":"),
                                            ensure_ascii=False).encode()).hexdigest()
    if lists.get("registry_sha256") != registry_sha:
        raise ValueError("registry differs from frozen field-list source")
    dataset = _records(run_dir / "dataset.jsonl", "id")
    items = _records(run_dir / "items.jsonl", "item_id")
    splits = _records(assignments, "id")
    if set(dataset) != set(items) or len(dataset) != checkpoint["total"]:
        raise ValueError("selection/completion mismatch")
    if set(dataset) - set(splits) or any(splits[identifier].get("set") not in _SETS for identifier in dataset):
        raise ValueError("missing or invalid split assignment")
    eligible = {identifier for identifier in dataset if splits[identifier]["set"] in {"dev", "calibration"}}
    if disputed_ids - eligible:
        raise ValueError("disputes must name eligible dev/calibration documents")
    groups: dict[str, list[dict[str, Any]]] = defaultdict(list)
    exclusions: Counter[str] = Counter()
    evidence = []
    for identifier in sorted(eligible):
        row, item = dataset[identifier], items[identifier]
        pred, score = item.get("pred") or {}, item.get("score") or {}
        quality = _number(score.get("overall_extraction_score"))
        confidence = _number(pred.get("extraction_confidence"))
        if not item.get("ok") or pred.get("error") or pred.get("offline_fallback"):
            exclusions["failed_or_fallback"] += 1
            continue
        if quality is None or not 0 <= quality <= 1:
            exclusions["missing_or_invalid_measurement"] += 1
            continue
        coverage = label_coverage(row["expected_fields"], _targets(row, pred, lock, registry, lists), score)
        complete = coverage["complete"] and identifier not in disputed_ids
        history = pred.get("extraction_attempt_history") or []
        record = {"id": identifier, "class": row["expected_doc_class"], "set": splits[identifier]["set"],
                  "stage": pred.get("stage"), "quality": quality, "confidence": confidence,
                  "truth_complete": complete, "label_coverage": coverage,
                  "source_disputed": identifier in disputed_ids, "judge_verdict": pred.get("judge_verdict"),
                  "judge_source_verified": pred.get("judge_source_verified"),
                  "review_causes": pred.get("review_causes") or []}
        evidence.append(record)
        if confidence is None or not 0 <= confidence <= 1:
            exclusions["missing_or_invalid_confidence"] += 1
            continue
        if len(history) != 1 or history[0].get("attempt_no") != 1:
            exclusions["not_verified_first_attempt"] += 1
            continue
        if pred.get("doc_type") != row["expected_doc_class"] or pred.get("conflict_detected"):
            exclusions["wrong_class_or_conflict"] += 1
            continue
        groups[row["expected_doc_class"]].append(record)
    classes = {}
    for cls in sorted({dataset[identifier]["expected_doc_class"] for identifier in eligible}):
        class_evidence = [record for record in evidence if record["class"] == cls]
        accepted = [record for record in class_evidence if record["judge_verdict"] == "complete"]
        classes[cls] = {"eligible": sum(dataset[identifier]["expected_doc_class"] == cls for identifier in eligible),
                        "measured": len(class_evidence),
                        "fully_labelled_undisputed": sum(record["truth_complete"] for record in class_evidence),
                        "judge_complete": len(accepted),
                        "judge_complete_observed_below_target": sum(record["quality"] < bars.quality for record in accepted),
                        "review_at_target_fully_labelled": sum(record["stage"] == "review" and record["truth_complete"]
                                                                and record["quality"] >= bars.quality for record in class_evidence),
                        "review_at_target_partial_truth": sum(record["stage"] == "review" and not record["truth_complete"]
                                                               and record["quality"] >= bars.quality for record in class_evidence),
                        "locked_thresholds": thresholds_for(lock["effective_confidence"], cls),
                        "unknown_fields": dict(sorted(Counter(name for record in class_evidence
                                                               for name in record["label_coverage"]["unknown_fields"]).items())),
                        "threshold_evidence": calibrate(groups[cls], bars=bars)}
    return {"schema": "mailroom.archive_calibration/v1", "run_id": lock["run_id"],
            "source_git": lock.get("git"), "quality_target": bars.quality,
            "wrong_archive_max": bars.wrong_archive_max, "eligible": len(eligible),
            "excluded_heldout_pool": len(dataset) - len(eligible), "exclusions": dict(sorted(exclusions.items())),
            "classes": classes, "evidence": evidence, "runtime_changes": False,
            "limits": ["Recorded labels are not independent source adjudication.",
                       "Unknown or disputed fields are neither correct nor incorrect truth.",
                       "Only a single recorded first attempt can inform a judge-bypass cutoff.",
                       "The calibration split has already been inspected: fresh prospective validation is required.",
                       "No source, schema, coverage, conflict or archive-floor guard is relaxed."],
            "sha256": {**{name: _sha(run_dir / name) for name in
                          ["spec.lock.json", "dataset.jsonl", "items.jsonl", "checkpoint.json"]},
                       "assignments": _sha(assignments), "registry": _sha(registry_path),
                       "subclass_fields": _sha(lists_path)}}
