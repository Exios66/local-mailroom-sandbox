"""Offline safeguards and diagnostics for the paired rc17 pipeline smoke."""

from __future__ import annotations

import copy
import hashlib
import json
import math
import os
import re
import shutil
import statistics
import tempfile
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping

import yaml

from mailroom_sandbox import sorter_arms as sa
from mailroom_sandbox import sorter_review_study as study
from mailroom_sandbox.job.sand42_cards import wilson
from mailroom_sandbox.job.spec import JUDGE_ARCHIVE_KEY, load_run_spec, spec_core
from mailroom_sandbox.paths import _MACHINE_PREFIXES, repo_root

PREFIX = "rb1-r13b-dev25-rc17-cmp"
ARMS = ("jev-qwen", "jev-qwen-rf", "luna-qwen", "jev-sonnet", "luna-sonnet", "jev-qwen-noretry", "jev-qwen-noretry-sr",
        "jev-qwen-noretry-sr-js", "jev-qwen-noretry-sr-rv", "jev-qwen-noretry-sr-iv7")
#: Arms locked before HF-052 and whole-document API reads; ``jev-qwen`` ran that way and is the control.
PRE_FIX_ARMS = frozenset({"jev-qwen"})
DATASET_SHA = "46f13e207bf9f1311e294708be1ce6036d5e07b231616ae9acf23ca30c4d109c"
CALIBRATION = "reports/reviewer-calibration/reviewer-calibration-luna-decisions-v2.json"
CALIBRATION_SHA = "7e4f66555072045c07f4f97ff538dd8de044f4e4b116a8936c8a4ee3464573ca"
QUALITY_TARGET = 0.90
#: Verification budget of the ``-noretry`` arms (reports/pipeline-smoke/9.3.1-rc.17/diagnosis-v1.md).
NO_RETRY = {"judge_max_passes": 1, "arbiter_retry_max": 0, "judge_exhausted_to_arbiter": False}
#: The budget the ``-noretry`` arms actually gave the one (ungated) merger. Its ``by_class`` entry overrides the
#: global keys in ``get_confidence_thresholds``, so it kept two judge passes and one arbiter retry. Every
#: no-retry arm ran this way; making it no-retry now would no longer match their locks.
NO_RETRY_MERGER = {"judge_max_passes": 2, "arbiter_retry_max": 1, "judge_exhausted_to_arbiter": False}
#: The classes the production slice gate scores; the merger is outside it.
GATED_CLASSES = ("contract", "corporate_record", "correspondence", "insurance_claim")
#: The gated classes' specialists that the ``-sr`` arm gives low reasoning effort.
REASONING_SPECIALISTS = ("contracts_specialist", "corporate_records_specialist", "correspondence_specialist",
                         "insurance_claims_specialist")
#: HF-055 cutoff of the ``-js`` arm: a first-pass partial insurance verdict scoring this or more archives
#: (routing replay: good 14 of 18 at the 0.90 bar, 18 of 18 at 0.80, above the 0.96 archive floor).
JUDGE_ARCHIVE = {"insurance_claim": 0.8}
#: Reviewer cutoff of the ``-rv`` arm, routed on the reviewer's agreement with the sorter: class accuracy
#: is about 1.0 at any reviewer or sorter confidence of 0.5 or more in the routing replay.
REVIEWER_CUTOFF = 0.6
#: Insurance prompt of the ``-iv7`` arm: candidate v7 names the FNOL claim bundle's parts in
#: supporting_documents (specialist_condensed_lineage.yaml); written from dev documents, so in-sample here.
INSURANCE_V7 = "insurance_claims_specialist_condensed_v7"


def configs() -> dict[str, Any]:
    root = repo_root()
    calibration = root / CALIBRATION
    if hashlib.sha256(calibration.read_bytes()).hexdigest() != CALIBRATION_SHA:
        raise sa.ArmError("historical Luna calibration artifact changed")
    cutoffs = {name: row["cutoff"] for name, row in json.loads(calibration.read_text())["classes"].items()}
    baseline = yaml.safe_load((root / "config/runs" / f"{study.SMOKE_RUN}.yaml").read_text())
    loaded = {}
    for arm in ARMS:
        parts = set(arm.split("-"))  # the treatment suffixes stack: jev-qwen-noretry-sr-js is -noretry, -sr and -js
        expected = copy.deepcopy(baseline)
        expected["run_id"] = f"{PREFIX}-{arm}"
        expected["confidence"].update(schema_error_detail=True, judge_length_reask=True)
        if arm not in PRE_FIX_ARMS:
            expected["confidence"]["judge_reasoning_first"] = True
            expected["job"]["long_document_head"] = False  # API models read whole documents (1M-token context)
        if arm.startswith("luna-"):
            expected["reviewer"].update(model="openai/gpt-6-luna-decisions", questions="reviewer_decisions_v2",
                                        classes=cutoffs)
        if arm.endswith("-sonnet"):
            expected["agent_routes"]["judge"]["model"] = "anthropic/claude-sonnet-5.5"
        if "noretry" in parts:  # diagnosis-v1: a partial verdict parks; no arbiter, re-extraction or second judge
            expected["confidence"].update(NO_RETRY)
        if "sr" in parts:  # diagnosis-v1: specialist recall limits the review rate
            expected["agent_knobs"].update({agent: {"reasoning_effort": "low"} for agent in REASONING_SPECIALISTS})
        if "js" in parts:  # routing replay: a first-pass partial insurance verdict scoring 0.8+ was good
            for name, cutoff in JUDGE_ARCHIVE.items():
                expected["confidence"]["by_class"][name][JUDGE_ARCHIVE_KEY] = cutoff
        if "rv" in parts:  # routing replay: 0.95 reviewer cutoffs park correctly classified documents
            expected["reviewer"].update(classes={name: REVIEWER_CUTOFF for name in expected["reviewer"]["classes"]},
                                        gate_signal="sorter_agreement")
        if "iv7" in parts:  # field-lift trace: FNOL supporting_documents keeps two dev25 claims under 0.90
            expected["prompt"]["agents"]["insurance_claims_specialist"]["file"] = INSURANCE_V7
        expected["job"]["api_cost_cap_usd"] = 2.50 if arm.endswith("-sonnet") else 0.40
        expected["trace"]["tags"] = ["sandbox", "rb1-r13b", "dev25", "rc17", "pipeline", "comparison", arm]
        path = root / "config/runs" / f"{PREFIX}-{arm}.yaml"
        if yaml.safe_load(path.read_text()) != expected:
            raise sa.ArmError(f"{arm}: unapproved differences from the frozen smoke protocol")
        loaded[arm] = load_run_spec(path)
    return loaded


def retry_budget(spec: Any, doc_class: str) -> dict[str, Any]:
    """The verification budget ``doc_class`` runs with: the run's ``by_class`` entry over its global keys."""
    from mailroom_sandbox.job.routing_audit import effective_thresholds, thresholds_for

    resolved = thresholds_for(effective_thresholds(spec.confidence), doc_class)
    return {key: resolved.get(key) for key in NO_RETRY}


def verify_lock(path: Path, spec: Any, *, accept_dirty_noncode: bool = False) -> dict[str, Any]:
    lock = study._lock(path, accept_dirty_noncode=accept_dirty_noncode)
    if lock.get("run_id") != spec.run_id or lock.get("spec_core") != spec_core(spec):
        raise sa.ArmError(f"{path.name}: settings differ from the named comparison configuration")
    if lock["dataset"]["sha256"] != DATASET_SHA or lock["dataset"].get("rows") != 25:
        raise sa.ArmError(f"{path.name}: comparison must use the exact original 25-document bytes")
    reviewer = lock.get("reviewer") or {}
    questions = repo_root() / "config/decisions" / f"{spec.reviewer.questions}.yaml"
    if reviewer.get("questions_sha256") != hashlib.sha256(questions.read_bytes()).hexdigest():
        raise sa.ArmError(f"{path.name}: question bytes differ from the frozen reviewer")
    return lock


def diagnostics(rows: list[dict[str, Any]], items: list[dict[str, Any]]) -> dict[str, Any]:
    truth = {str(row["id"]): row for row in rows}
    observed = [str(item["item_id"]) for item in items]
    if len(observed) != len(set(observed)) or set(observed) != set(truth):
        raise sa.ArmError("diagnostics require one terminal item for every selected document")
    if not truth or len(truth) != len(rows):
        raise sa.ArmError("diagnostics require nonempty, unique truth rows")
    documents = []
    for item in items:
        expected = truth[str(item["item_id"])]
        pred = item.get("pred") or {}
        score = item.get("score") or {}
        headline = score.get("overall_extraction_score")
        scored = isinstance(headline, (int, float)) and math.isfinite(headline)
        quality = (bool(item.get("ok")) and pred.get("doc_type") == expected["expected_doc_class"]
                   and scored and headline >= QUALITY_TARGET)
        history = pred.get("extraction_attempt_history") or []
        judged = [attempt for attempt in history if attempt.get("judge_verdict") is not None]
        latest = judged[-1] if judged else {}
        documents.append({"id": item["item_id"], "doc_class": expected["expected_doc_class"],
                          "subclass": expected.get("expected_subclass"), "ok": bool(item.get("ok")),
                          "error": item.get("error"), "predicted_class": pred.get("doc_type"),
                          "archived": pred.get("stage") == "archived", "stage": pred.get("stage"),
                          "headline": headline if scored else None, "quality_at_090": bool(quality),
                          "extracted": bool(pred.get("extracted_data")),
                          "reviewer_class": pred.get("reviewer_doc_type"),
                          "reviewer_confidence": pred.get("reviewer_confidence"),
                          "extraction_confidence": pred.get("extraction_confidence"),
                          "judge_verdict": pred.get("judge_verdict"), "last_judged_score": latest.get("judge_score"),
                          "judge_source_verified": pred.get("judge_source_verified"),
                          "conflict_detected": pred.get("conflict_detected"),
                          "review_causes": pred.get("review_causes") or [],
                          "escalation_reason": pred.get("escalation_reason"),
                          "attempts": history, "field_scores": score.get("field_scores"),
                          "secondary_maud_accuracy": score.get("maud_accuracy"),
                          "secondary_cuad_presence_f1": score.get("cuad_presence_f1"),
                          "judge_error": bool(pred.get("judge_error") or pred.get("escalation_reason") == "judge_error"
                                              or any(ruling.get("error") for ruling in pred.get("judge_rulings") or [])),
                          "latency_ms": item.get("latency_ms"),
                          "reported_cost_usd": item.get("reported_cost_usd")})
    by_class = {}
    curves = []
    for doc_class in sorted({row["doc_class"] for row in documents}):
        selected = [row for row in documents if row["doc_class"] == doc_class]
        archived = [row for row in selected if row["archived"]]
        by_class[doc_class] = {
            "n": len(selected), "archived": len(archived), "review": sum(row["stage"] == "review" for row in selected),
            "errors": sum(not row["ok"] for row in selected),
            "judge_errors": sum(row["judge_error"] for row in selected),
            "quality_archived": sum(row["quality_at_090"] for row in archived),
            "below_target_archived": sum(not row["quality_at_090"] for row in archived),
            "unscored": sum(row["headline"] is None for row in selected),
            "mean_headline_all_documents": sum(row["headline"] or 0 for row in selected) / len(selected),
        }
        for cutoff in (0.50, 0.60, 0.70, 0.75, 0.80, 0.85, 0.90, 0.95, 0.98, 0.99):
            for signal in ("reviewer_confidence", "extraction_confidence", "last_judged_score"):
                candidates = [row for row in selected if row["ok"] and row["extracted"]
                              and isinstance(row[signal], (int, float)) and math.isfinite(row[signal])
                              and row[signal] >= cutoff]
                good = sum(row["quality_at_090"] for row in candidates)
                curves.append({"doc_class": doc_class, "signal": signal, "cutoff": cutoff,
                               "n": len(selected), "candidate_count": len(candidates), "quality_count": good,
                               "below_target_count": len(candidates) - good,
                               "coverage": len(candidates) / len(selected),
                               "quality_rate_ci": list(wilson(good, len(candidates))) if candidates else None})
    archived = [row for row in documents if row["archived"]]
    latencies = [row["latency_ms"] for row in documents if isinstance(row["latency_ms"], (int, float))]
    return {"n": len(documents), "archived": len(archived),
            "review": sum(row["stage"] == "review" for row in documents),
            "errors": sum(not row["ok"] for row in documents),
            "judge_errors": sum(row["judge_error"] for row in documents),
            "quality_archived": sum(row["quality_at_090"] for row in archived),
            "below_target_archived": sum(not row["quality_at_090"] for row in archived),
            "median_latency_ms": statistics.median(latencies) if latencies else None,
            "mean_headline_all_documents": sum(row["headline"] or 0 for row in documents) / len(documents),
            "by_class": by_class, "documents": documents,
            "exploratory_signal_curves_not_pipeline_replay": curves}


# The declared treatment: the control ran before these; every later arm carries them. The no-retry
# arms also change the verification budget; their specialist knobs are checked through spec_core.
# HF-053 was registered after rf ran. It is inert unless a class sets gate_archive_min_accept, and
# that key is still compared through the effective confidence, so an arm that used it is refused.
# HF-054 (a truncated provider body is retried) changes only transport failures; it is reported per arm.
# HF-055 is inert unless a class sets judge_archive_min_score, the ``-sr-js`` arm's per-class treatment.
TREATMENT_HOTFIXES = frozenset({"HF-052", "HF-053", "HF-054", "HF-055"})
TREATMENT_CONFIDENCE = frozenset({"judge_reasoning_first", *NO_RETRY})
TREATMENT_CLASS_CONFIDENCE = frozenset({JUDGE_ARCHIVE_KEY})


def comparable_identity(identity: dict[str, Any]) -> dict[str, Any]:
    """What every arm must share: data, overlay, dependencies, scoring fixes and the non-treatment pipeline fixes.

    Commits differ between launches, and a scoring fix's fingerprint can move when unrelated code in its
    target file changes (a stale fingerprint refuses to apply), so scoring fixes compare by id. Pipeline
    fixes outside the treatment compare in full; the treatment's fixes and switches are reported per arm.
    """
    vendor = (identity.get("vendor_hotfixes") or {}).get("fixes") or []
    confidence = identity.get("effective_confidence") or {}
    return {"dataset_sha256": identity.get("dataset_sha256"), "overlay": identity.get("overlay"),
            "dependency_sources": identity.get("dependency_sources"),
            "scoring_hotfix_ids": sorted(f.get("id") for f in (identity.get("scoring_hotfixes") or {}).get("fixes") or []),
            "vendor_hotfixes": sorted((json.dumps(f, sort_keys=True) for f in vendor
                                       if f.get("id") not in TREATMENT_HOTFIXES)),
            "confidence": _without_treatment(confidence)}


def _without_treatment(confidence: dict[str, Any]) -> dict[str, Any]:
    """The effective confidence less the treatment switches, top level and per class."""
    kept = {key: value for key, value in confidence.items() if key not in TREATMENT_CONFIDENCE}
    if isinstance(kept.get("by_class"), dict):
        kept["by_class"] = {name: ({key: value for key, value in block.items() if key not in TREATMENT_CLASS_CONFIDENCE}
                                   if isinstance(block, dict) else block)
                            for name, block in kept["by_class"].items()}
    return kept


def readout(base: Path, *, accept_dirty_noncode: bool = False) -> dict[str, Any]:
    loaded = configs()
    results = {}
    identity = None
    not_run = []
    executed: dict[str, Any] = {}
    exceptions: dict[str, Any] = {}
    for arm, spec in loaded.items():
        path = base / spec.run_id
        checkpoint = path / "checkpoint.json"
        if not checkpoint.is_file() or json.loads(checkpoint.read_text()).get("state") != "done":
            not_run.append(arm)
            continue
        lock = verify_lock(path, spec, accept_dirty_noncode=accept_dirty_noncode)
        exception = study.dirty_noncode_exception(path, lock)
        if exception:
            exceptions[arm] = exception
        current = comparable_identity(study._identity(lock))
        if identity is not None and current != identity:
            raise sa.ArmError(f"{arm}: code, dependency, dataset, hotfix or confidence identity drift")
        identity = current
        executed[arm] = {"code_commit": (lock.get("git") or {}).get("commit"),
                         "vendor_hotfixes": sorted(f.get("id") for f in (lock.get("vendor_hotfixes") or {}).get("fixes") or []),
                         "treatment_confidence": {key: (lock.get("effective_confidence") or {}).get(key)
                                                  for key in sorted(TREATMENT_CONFIDENCE)},
                         "treatment_class_confidence": {
                             name: {key: block[key] for key in sorted(TREATMENT_CLASS_CONFIDENCE) if key in block}
                             for name, block in ((lock.get("effective_confidence") or {}).get("by_class") or {}).items()
                             if isinstance(block, dict) and TREATMENT_CLASS_CONFIDENCE & set(block)},
                         "reviewer_cutoffs": spec.reviewer.classes, "reviewer_gate_signal": spec.reviewer.gate_signal}
        ledger = sa._jsonl(path / "served.jsonl")
        allowed = {spec.engine.model, spec.reviewer.model, spec.agent_routes["judge"].model}
        if not ledger or any(row.get("status") != "verified" or row.get("requested_model") not in allowed
                             or row.get("run_id") != spec.run_id for row in ledger):
            raise sa.ArmError(f"{arm}: every served call must verify the intended identity")
        call_ids = [row.get("call_id") for row in ledger]
        if None in call_ids or len(set(call_ids)) != len(call_ids):
            raise sa.ArmError(f"{arm}: missing or duplicate served call identity")
        result = diagnostics(sa._jsonl(path / "dataset.jsonl"), sa._jsonl(path / "items.jsonl"))
        prices = [row.get("reported_cost_usd") for row in ledger]
        complete_cost = all(isinstance(price, (int, float)) and math.isfinite(price) and price >= 0
                            for price in prices)
        result.update(run_id=spec.run_id, served_calls=len(ledger),
                      reported_cost_usd=sum(prices) if complete_cost else None,
                      reported_cost_missing_calls=sum(price is None for price in prices),
                      served_models=dict(Counter(row["served_model"] for row in ledger)))
        results[arm] = result
    return {"schema": "sandbox.pipeline-smoke-comparison/v1", "status": "exploratory-dev-only",
            "overlay": study.OVERLAY, "dataset_sha256": DATASET_SHA, "identity": identity,
            "quality_target": QUALITY_TARGET, "calibration_sha256": CALIBRATION_SHA, "arms": results,
            "executed": executed, "not_run": not_run,
            **({"provenance_exceptions": exceptions} if exceptions else {}),
            "limitations": ["25 reused dev documents; six per type and only one merger cannot certify thresholds.",
                            "Reviewer treatment changes model, question set and historical cutoff together.",
                            "Signal curves are exploratory selection diagnostics, not graph or source-verification replay.",
                            "Headline quality is not complete production correctness; secondary scores remain relevant.",
                            "No threshold or production safeguard is relaxed by this report."]}


def _require_same_generation(source: Path, lock: dict[str, Any]) -> None:
    """Refuse a campaign report built from another generation than the locked run being archived.

    A mixed archive would pair one generation's report, outputs and logs with the executed run's gate
    and served rows (the rc17 noretry and rf smoke archives were built that way).
    """
    from mailroom_sandbox.job.checkpoint import generation_identity
    from mailroom_sandbox.report_campaigns import _portable_log

    generation = lock.get("generation_id")
    reports = [json.loads(path.read_text()) for path in source.glob("report/*.report.json")]
    if generation and {report.get("generation_id") for report in reports} != {generation}:
        raise sa.ArmError(f"campaign report {source.name} is not generation {generation}; rebuild it from the run")
    if any(report.get("status") != "done" for report in reports):
        raise sa.ArmError("campaign report is not done; rebuild it after execution")
    if generation:
        digest = generation_identity(lock)["lock_sha256"]
        if any(report.get("lock_sha256") != digest for report in reports):
            raise sa.ArmError("campaign report lock digest does not match the executed run")
        exported = list(source.glob("logs/*.spec-lock.json"))
        expected = json.loads(_portable_log(json.dumps(lock), "json"))
        if len(exported) != 1 or json.loads(exported[0].read_text()) != expected:
            raise sa.ArmError("exported spec lock does not match the executed run")


def archive_run(base: Path, run_id: str, destination: Path, *, accept_dirty_noncode: bool = False) -> Path:
    """Copy a completed generation while holding the same writer lock as forced preflight."""
    from mailroom_sandbox.job.checkpoint import RunStore

    if run_id not in {study.SMOKE_RUN, *(f"{PREFIX}-{arm}" for arm in ARMS)}:
        raise sa.ArmError("archive only named rc17 smoke runs")
    if not (base / run_id).is_dir():
        raise sa.ArmError("archive requires an existing run directory")
    with RunStore(base / run_id).acquire(blocking=False):
        return _archive_run(base, run_id, destination, accept_dirty_noncode=accept_dirty_noncode)


def _archive_run(base: Path, run_id: str, destination: Path, *, accept_dirty_noncode: bool = False) -> Path:
    from mailroom_sandbox.report_campaigns import campaign_paths, discover_iterations

    allowed = {study.SMOKE_RUN, *(f"{PREFIX}-{arm}" for arm in ARMS)}
    if run_id not in allowed:
        raise sa.ArmError("archive only named rc17 smoke runs")
    path = base / run_id
    lock = study._lock(path, accept_dirty_noncode=accept_dirty_noncode)
    exception = study.dirty_noncode_exception(path, lock)
    if lock["dataset"]["sha256"] != DATASET_SHA:
        raise sa.ArmError("archive dataset does not match the original smoke")
    report = diagnostics(sa._jsonl(path / "dataset.jsonl"), sa._jsonl(path / "items.jsonl"))
    # The live store is the run's newest generation; a run preflighted again before it executed keeps the
    # earlier, never-executed generations archived beside it as i01, i02, ... Archive the one that ran.
    iteration = len(discover_iterations(path, run_id)) or 1
    label = f"i{iteration:02d}"
    source = campaign_paths(run_id, iteration).root
    if not source.is_dir() or not (path / "gate.json").is_file():
        raise sa.ArmError("build the campaign report and production gate before archiving")
    _require_same_generation(source, lock)
    target = destination / study.OVERLAY / run_id / label
    if target.exists():
        raise sa.ArmError("versioned report already exists; never overwrite measured evidence")
    metadata = {"schema": "sandbox.pipeline-smoke-log/v1", "overlay": study.OVERLAY, "run_id": run_id,
                "iteration": label, "generation_id": lock.get("generation_id"), "recorded_at": datetime.now(timezone.utc).isoformat(),
                "execution_git": lock.get("git"), "dataset": lock["dataset"],
                "dependency_sources": lock.get("dependency_sources"),
                "runtime_settings": lock["spec_core"], "effective_confidence": lock.get("effective_confidence"),
                "vendor_hotfixes": lock.get("vendor_hotfixes"), "scoring_hotfixes": lock.get("scoring_hotfixes"),
                "gate": json.loads((path / "gate.json").read_text()),
                "source_artifacts": {name: {"sha256": hashlib.sha256((path / name).read_bytes()).hexdigest(),
                                             "bytes": (path / name).stat().st_size}
                                     for name in ("dataset.jsonl", "items.jsonl", "nodes.jsonl", "reads.jsonl",
                                                  "served.jsonl", "prompt.lock.json", "spec.lock.json")},
                "diagnostics": report}
    if exception:
        metadata["provenance_exception"] = exception
    exported = list(source.glob("logs/*.spec-lock.json"))
    if exported:
        payload = exported[0].read_bytes()
        metadata["exported_spec_lock"] = {"path": exported[0].relative_to(source).as_posix(),
                                          "sha256": hashlib.sha256(payload).hexdigest(), "bytes": len(payload)}
    target.parent.mkdir(parents=True, exist_ok=True)
    # Build beside the target and publish only a complete, leak-free archive: a failed write leaves
    # nothing behind that would block the retry, and an existing archive is never replaced.
    staging = Path(tempfile.mkdtemp(prefix=f".{label}-", dir=target.parent))
    try:
        built = staging / label
        shutil.copytree(source, built)
        (built / "served.jsonl").write_text(portable_text((path / "served.jsonl").read_text()))
        (built / "performance-log.json").write_text(
            portable_text(json.dumps(metadata, indent=2, sort_keys=True) + "\n"))
        finish_archive(built, path, lock)
        if exception:
            readme = built / "README.md"
            readme.write_text(readme.read_text().rstrip("\n") + "\n\n" + _exception_note(exception))
        leaks = machine_path_files(built)
        if leaks:
            raise sa.ArmError(f"archived evidence still holds machine paths: {leaks}")
        if target.exists():
            raise sa.ArmError("versioned report already exists; never overwrite measured evidence")
        built.rename(target)
    finally:
        shutil.rmtree(staging, ignore_errors=True)
    return target


def _exception_note(exception: Mapping[str, Any]) -> str:
    return ("## Provenance exception\n\n"
            f"The lock records a dirty checkout. It was archived under the owner-approved `dirty_noncode` "
            f"exception: preflight passed the launch gate at {exception['preflight_ok_at']}, and that gate "
            f"refuses uncommitted code paths, so commit `{exception['commit'][:12]}` holds all the code the run "
            "executed. Only non-code files (reports, label artifacts) can have been uncommitted. The gate's "
            "stale-checkout override leaves no record; it was not used. See `performance-log.json` "
            "(`provenance_exception`).\n")


_LINK = re.compile(r"\[([^\]]*)\]\(([^)\s]+)\)")
_GATE_SECTION = "## Production gate"


def _unlink_runtime_paths(text: str, written_in: Path) -> str:
    """Name gate.md's run-dir-relative evidence as repo-relative paths in code spans, not links.

    The gate renderer links evidence relative to the run directory (``../../../archive/...``); after the
    copy those links would resolve under ``reports/``. That runtime evidence is never published, so a
    link to it could only be dead.
    """
    def swap(match: re.Match[str]) -> str:
        label, href = match.groups()
        if "://" in href or href.startswith(("#", "/")):
            return match.group(0)
        return f"{label} (`{portable_text(os.path.normpath(written_in / href))}`)"
    return _LINK.sub(swap, text)


def finish_archive(target: Path, run_dir: Path, lock: dict[str, Any]) -> None:
    """Write the gate pages into an archive so they stand alone: provenance, resolvable links, verdict.

    Idempotent, so an archive written before these pages existed can be finished in place.
    """
    gate = json.loads((run_dir / "gate.json").read_text())
    (target / "gate.json").write_text(portable_text((run_dir / "gate.json").read_text()))
    dataset = lock["dataset"]
    overlay = ((dataset.get("metadata") or {}).get("staged_overlay") or {}).get("version") or study.OVERLAY
    checkpoint = json.loads((run_dir / "checkpoint.json").read_text())
    report = next(iter(sorted((target / "report").glob("*.report.md"))), None)
    provenance = (f"Run `{lock['run_id']}`, dataset `{dataset.get('repo')}` @ `{dataset.get('revision')}` "
                  f"(sha256 `{dataset.get('sha256')}`), overlay `{overlay}`, finished "
                  f"{checkpoint.get('updated_at')} UTC"
                  + (f"; full report: [{report.name}](report/{report.name})." if report else "."))
    gate_md = _unlink_runtime_paths(portable_text((run_dir / "gate.md").read_text()), run_dir)
    lines = gate_md.splitlines()
    heading = next((i for i, line in enumerate(lines) if line.startswith("# ")), None)
    if heading is not None and provenance not in gate_md:
        lines[heading + 1:heading + 1] = ["", provenance]
    (target / "gate.md").write_text("\n".join(lines) + "\n")
    readme = target / "README.md"
    if readme.is_file() and _GATE_SECTION not in readme.read_text():
        verdict = gate.get("verdict") or {}
        result = "PASS" if verdict.get("pass") else "FAIL"
        reasons = "; ".join(verdict.get("reasons") or []) or "none"
        readme.write_text(readme.read_text().rstrip("\n") + "\n\n" + "\n".join([
            _GATE_SECTION, "",
            f"Production slice gate: **{result}** ({reasons}). `status: done` above records that the run "
            "finished executing; it is not the gate verdict.", "",
            "- [gate.md](gate.md): verdict, per-class rates, audit trail and per-document routing.",
            "- [gate.json](gate.json): the same gate as data.",
            "- [performance-log.json](performance-log.json): runtime settings, hotfixes, source hashes and "
            "exploratory diagnostics.", ""]))


_MACHINE_MARKERS = _MACHINE_PREFIXES


def portable_text(text: str) -> str:
    """Spell absolute repo and data-dir paths as repo-relative ``data/...`` paths (no machine paths)."""
    from mailroom_sandbox.paths import data_dir

    for base, prefix in ((data_dir(), "data/"), (repo_root(), "")):
        for spelling in {str(Path(base)), str(Path(base).resolve())}:
            text = text.replace(spelling.rstrip("/") + "/", prefix)
    return text


def machine_path_files(root: Path) -> list[str]:
    return sorted(path.relative_to(root).as_posix() for path in root.rglob("*") if path.is_file()
                  and any(marker in path.read_text(errors="ignore") for marker in _MACHINE_MARKERS))
