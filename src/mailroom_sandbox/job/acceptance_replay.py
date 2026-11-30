"""Replay one document's recorded extraction attempts under a candidate acceptance policy (offline).

The routing model follows the vendored extraction router as patched here: the ``low`` band
(HF-037's ``extraction_low`` when set), HF-035's archive floor, HF-007's judge gate, the judge
pass bound (HF-011 sends a spent last ``partial`` pass to the arbiter), HF-038's judge-first
reading of a valid low first read, the arbiter's repair bound and its recorded decisions
(:func:`_arbiter_decision`), HF-034's caveat park and ``graph/attempts.py``'s keep-best ranking. Routes the
model cannot see (a boss ruling, a hollow or lost-window read) are caught by :func:`replay_all`: a document whose replay under its recorded policy disagrees
with its recorded route is ``unverifiable`` under every policy.

Design: docs/design/specs/2026-11-30-acceptance-rule-calibration-design.md.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, fields
from typing import Any, Iterable, Mapping

from mailroom_sandbox.job.judge_policy import QUALITY_BAR

#: Vendored defaults (graph/routing.py).
_JUDGE_BAND_HIGH = 0.85
_VERDICT_RANK = {"complete": 2, "partial": 1, "incomplete": 0}

#: Review causes no acceptance policy reaches: classification, reviewer, boss and transport.
FIXED_CAUSES = frozenset({
    "class_miss", "subclass_miss", "sorter_low_confidence", "unknown_class", "empty_document",
    "unsupported_extraction", "boss_conflict", "transient_exhausted", "classification_arbiter_escalated",
})
FIXED_CAUSE_PREFIXES = ("reviewer_", "sorter_", "classification_")

#: Policy field -> its key in a ``confidence`` block (``low`` moves the extraction band only).
_YAML_KEYS = {"low": "extraction_low", "archive_floor": "archive_min_extraction_confidence"}


def _finite(value: Any) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        return None
    return float(value)


@dataclass(frozen=True)
class Policy:
    high: float
    low: float
    archive_floor: float | None = None
    archive_floor_model: str | None = None
    judge_band_high: float | None = None
    judge_above_band: bool = True
    keep_best_attempt: bool = False
    retry_max: int = 2
    arbiter_retry_max: int = 2
    judge_max_passes: int = 3
    judge_exhausted_to_arbiter: bool = False
    caveat_acceptance_parks: bool = False
    judge_before_confidence_retry: bool = False

    @classmethod
    def from_thresholds(cls, block: Mapping[str, Any]) -> Policy:
        """From one class's merged thresholds (``routing_audit.thresholds_for``)."""
        from mailroom_sandbox.vendor_hotfixes import node_thresholds

        t = node_thresholds(block, "extraction")

        def whole(key: str, default: int) -> int:
            return int(t[key]) if t.get(key) is not None else default

        return cls(high=float(t.get("high", 0.95)), low=float(t.get("low", 0.70)),
                   archive_floor=_finite(t.get("archive_min_extraction_confidence")),
                   archive_floor_model=t.get("archive_floor_model"),
                   judge_band_high=_finite(t.get("judge_band_high")),
                   judge_above_band=t.get("judge_above_band", True) is not False,
                   keep_best_attempt=bool(t.get("keep_best_attempt", False)),
                   retry_max=whole("retry_max", 2), arbiter_retry_max=whole("arbiter_retry_max", 2),
                   judge_max_passes=whole("judge_max_passes", 3),
                   judge_exhausted_to_arbiter=t.get("judge_exhausted_to_arbiter") is True,
                   caveat_acceptance_parks=t.get("caveat_acceptance_parks") is True,
                   judge_before_confidence_retry=t.get("judge_before_confidence_retry") is True)

    def knobs(self, today: Policy) -> dict[str, Any]:
        """The settings that differ from ``today``, under their ``confidence`` block keys."""
        return {_YAML_KEYS.get(f.name, f.name): getattr(self, f.name) for f in fields(self)
                if getattr(self, f.name) != getattr(today, f.name)}

    def judged(self, confidence: float) -> bool:
        if self.judge_above_band:
            return True
        band = self.judge_band_high if self.judge_band_high is not None else _JUDGE_BAND_HIGH
        return confidence < band


def selected_attempt(history: list[Mapping[str, Any]], *, judged: set[int]) -> Mapping[str, Any]:
    """``graph/attempts.py``'s keep-best choice, counting only the verdicts this policy asked for."""
    def verdict(entry: Mapping[str, Any]) -> str | None:
        return entry.get("verdict") if entry.get("attempt_no") in judged else None

    latest = history[-1]
    if len(history) == 1 or (verdict(latest) not in _VERDICT_RANK and latest.get("gate_ok", True)):
        return latest
    candidates = [e for e in history if verdict(e) in _VERDICT_RANK and e.get("gate_ok", True)]
    if not candidates:
        return latest
    return max(candidates, key=lambda e: (_VERDICT_RANK[verdict(e)], -1.0 if _finite(e.get("confidence")) is None else _finite(e.get("confidence")),
                                          int(e.get("attempt_no") or 0)))


def _arbiter_decision(doc: Mapping[str, Any], attempt_no: int, recorded: int) -> str:
    """What the run's arbiter did with a flagged verdict, read off the record.

    A flagged attempt followed by another was sent back (``retry``); on the last attempt the final
    route says whether the arbiter accepted it (archived) or not (review). Exact for the recorded
    path; on a path the run did not take, a last-attempt review may hide an acceptance a park
    (floor, caveat park) overrode, so the replay never archives more than the record allows.
    """
    if attempt_no < recorded:
        return "retry"
    return "accept" if doc.get("final_route") == "archived" else "escalate"


def _fixed(causes: Iterable[str]) -> bool:
    return any(c in FIXED_CAUSES or c.startswith(FIXED_CAUSE_PREFIXES) for c in causes)


def replay_document(doc: Mapping[str, Any], policy: Policy, *, bar: float = QUALITY_BAR) -> dict[str, Any]:
    """Where ``policy`` sends ``doc``, from its recorded attempts only (see the module docstring)."""
    def out(route: str, reason: str, attempt: Mapping[str, Any] | None = None,
            reached: Iterable[Mapping[str, Any]] = ()) -> dict[str, Any]:
        quality = None if attempt is None else _finite(attempt.get("quality"))
        return {"route": route, "reason": reason,
                "attempt_no": None if attempt is None else attempt.get("attempt_no"), "quality": quality,
                "correct": (quality is not None and quality >= bar) if route == "archived" else None,
                "needless_review": route == "review" and reason != "fixed_review"
                and any((_finite(a.get("quality")) or 0.0) >= bar
                        and a.get("has_extraction", True) and a.get("gate_ok", True)
                        and a.get("schema_valid", True) and _finite(a.get("confidence")) is not None
                        and _finite(a.get("confidence")) >= policy.low
                        and (policy.archive_floor is None or _finite(a.get("confidence")) >= policy.archive_floor)
                        for a in reached)}

    if _fixed(doc.get("final_causes") or ()):
        return out("review", "fixed_review")
    attempts = list(doc.get("attempts") or ())
    judged: set[int] = set()
    arbiter_retries = passes = 0
    for i, attempt in enumerate(attempts, start=1):
        reached = attempts[:i]
        confidence = _finite(attempt.get("confidence"))
        failed = (confidence is None or not attempt.get("has_extraction", True)
                  or attempt.get("gate_ok", True) is False or attempt.get("schema_valid", True) is False)
        retry_kind = reason = None
        below_floor = policy.archive_floor is not None and confidence is not None and confidence < policy.archive_floor
        # HF-038: a valid first read below ``low`` (and not below the floor) is judged before any retry.
        judge_first = (i == 1 and policy.judge_before_confidence_retry and not failed and confidence < policy.low
                       and not below_floor and policy.retry_max >= 1 and policy.judge_max_passes >= 1
                       and policy.judged(confidence))
        if not judge_first and (failed or confidence < policy.low):
            retry_kind, reason = "confidence", "failed_read" if failed else "low_confidence"
        elif below_floor:
            retry_kind, reason = "confidence", "below_archive_floor"
        elif judge_first or policy.judged(confidence):
            verdict = attempt.get("verdict")
            if verdict is None:
                return out("unverifiable", "unjudged_step", attempt)
            judged.add(attempt.get("attempt_no"))
            passes += 1
            if verdict == "judge_error":
                return out("review", "judge_error", attempt, reached)
            if judge_first and verdict in ("complete", "skipped"):
                # Still below ``low``: only a source-verified judge clears it, which the record shows
                # only on the path the run took (an archived last attempt).
                if i < len(attempts):
                    return out("unverifiable", "unrecorded_judge_clearance", attempt, reached)
                if doc.get("final_route") != "archived":
                    return out("review", "judge_complete_unsure", attempt, reached)
            elif verdict not in ("complete", "skipped"):
                if passes >= policy.judge_max_passes and not (policy.judge_exhausted_to_arbiter
                                                               and verdict == "partial"):
                    return out("review", "judge_passes_spent", attempt, reached)
                decision = _arbiter_decision(doc, i, len(attempts))
                if decision == "escalate":
                    return out("review", "arbiter_escalated", attempt, reached)
                if decision == "accept":
                    if policy.caveat_acceptance_parks:
                        return out("review", "caveat_parked", attempt, reached)
                    chosen = selected_attempt(reached, judged=judged) if policy.keep_best_attempt else attempt
                    return out("archived", "arbiter_accepted", chosen, reached)
                retry_kind, reason = "arbiter", f"judge_{verdict}"
        if retry_kind is None:
            chosen = selected_attempt(reached, judged=judged) if policy.keep_best_attempt else attempt
            return out("archived", "accepted", chosen, reached)
        budget_left = (i <= policy.retry_max if retry_kind == "confidence"
                       else arbiter_retries < policy.arbiter_retry_max)
        if not budget_left:
            return out("review", reason, attempt, reached)
        if i == len(attempts):
            return out("unverifiable", "unrecorded_retry", attempt, reached)
        arbiter_retries += retry_kind == "arbiter"
    return out("unverifiable", "no_attempt")


def replay_all(docs: Iterable[Mapping[str, Any]], policy: Policy, *, today: Policy,
               bar: float = QUALITY_BAR) -> list[dict[str, Any]]:
    """Each document under ``policy``; one the model cannot reproduce is ``model_mismatch`` for all.

    Reproduction is checked under the settings the document's own run had (``doc["thresholds"]``,
    the run's merged block for its class), else under ``today``. ``today`` and ``policy`` are then
    both counterfactual replays of the same recorded attempts.
    """
    results = []
    for doc in docs:
        own = Policy.from_thresholds(doc["thresholds"]) if doc.get("thresholds") is not None else today
        recorded = replay_document(doc, own, bar=bar)
        selected = doc.get("selected_attempt")
        mismatch = recorded["route"] != doc.get("final_route") or (
            recorded["route"] == "archived" and selected is not None and recorded["attempt_no"] != selected)
        if mismatch:
            result = {"route": "unverifiable", "reason": "model_mismatch", "attempt_no": None, "quality": None,
                      "correct": None, "needless_review": False}
        else:
            result = recorded if policy == own else replay_document(doc, policy, bar=bar)
        results.append({"id": doc.get("id"), "class": doc.get("class"), **result})
    return results
