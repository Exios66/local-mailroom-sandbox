"""Per-class acceptance-rule choice: candidate policies, the paired comparison and the bounded trade.

A candidate qualifies only when it routes fewer documents to needless review, avoids at least two
reviews for every wrong archive it adds, and does not raise the wrong-archive rate. Among those, the
one with the most correct archives wins; ties go to fewer changed settings, then fewer wrong archives,
then fewer unverifiable documents. No model call; the replay reads recorded attempts only.

Design: docs/design/specs/2026-11-30-acceptance-rule-calibration-design.md.
"""

from __future__ import annotations

from dataclasses import replace
from typing import Any, Mapping, Sequence

from mailroom_sandbox.job.acceptance_replay import Policy, replay_all

#: Targets the absolute rates are read against (review share, wrong-archive share).
REVIEW_RATE_TARGET = 0.05
WRONG_ARCHIVE_RATE_TARGET = 0.02
#: Recorded confidences considered as thresholds.
GRID_RANGE = (0.50, 1.00)


def _confidences(docs: Sequence[Mapping[str, Any]]) -> list[float]:
    values = set()
    for doc in docs:
        attempts = doc.get("attempts") or ()
        c = attempts[0].get("confidence") if attempts else None
        if isinstance(c, (int, float)) and not isinstance(c, bool) and GRID_RANGE[0] <= c <= GRID_RANGE[1]:
            values.add(round(float(c), 4))
    return sorted(values)


def candidate_grid(today: Policy, docs: Sequence[Mapping[str, Any]]) -> list[Policy]:
    """One- and two-setting changes of ``today``; budgets only go down (a larger one is never replayable)."""
    values = _confidences(docs)
    bands = [replace(today, judge_above_band=False, judge_band_high=v) for v in values]
    floors = [replace(today, archive_floor=v) for v in values]
    grid = [*(replace(today, low=v) for v in values), *floors, *bands,
            replace(today, keep_best_attempt=not today.keep_best_attempt),
            *(replace(today, retry_max=n) for n in range(today.retry_max)),
            *(replace(today, arbiter_retry_max=n) for n in range(today.arbiter_retry_max)),
            *(replace(band, archive_floor=f.archive_floor) for band in bands for f in floors)]
    seen: set[Policy] = {today}
    out = []
    for p in grid:
        if p not in seen:
            seen.add(p)
            out.append(p)
    return out


def _side(r: Mapping[str, Any]) -> str:
    if r["route"] == "archived":
        return "correct" if r.get("correct") else "wrong"
    return r["route"]


def paired(today_out: Sequence[Mapping[str, Any]], cand_out: Sequence[Mapping[str, Any]]) -> dict[str, int]:
    """Transition counts between two replays of the same documents; unverifiable on either side is set apart."""
    keys = ("review_to_correct", "review_to_wrong", "wrong_to_review", "wrong_to_correct", "correct_to_wrong",
            "correct_to_review", "unverifiable", "needless_reviews_today", "needless_reviews_candidate",
            "archives_today", "wrong_archives_today", "reviews_today", "archives_candidate",
            "wrong_archives_candidate", "reviews_candidate", "documents")
    p = dict.fromkeys(keys, 0)
    cand_by_id = {r["id"]: r for r in cand_out}
    for t in today_out:
        c = cand_by_id[t["id"]]
        a, b = _side(t), _side(c)
        if "unverifiable" in (a, b):
            p["unverifiable"] += 1
            continue
        p["documents"] += 1
        if a != b and f"{a}_to_{b}" in p:
            p[f"{a}_to_{b}"] += 1
        for name, side, r in (("today", a, t), ("candidate", b, c)):
            p[f"needless_reviews_{name}"] += bool(r.get("needless_review"))
            p[f"archives_{name}"] += side != "review"
            p[f"wrong_archives_{name}"] += side == "wrong"
            p[f"reviews_{name}"] += side == "review"
    return p


def _rate(k: int, n: int) -> float:
    return k / n if n else 0.0


def qualifies(p: Mapping[str, int]) -> tuple[bool, list[str]]:
    """The bounded trade: fewer needless reviews, two avoided reviews per added wrong archive, no rate rise."""
    reasons = []
    if not p["needless_reviews_candidate"] < p["needless_reviews_today"]:
        reasons.append("needless_reviews")
    if not p["review_to_correct"] >= 2 * (p["review_to_wrong"] + p["correct_to_wrong"]):
        reasons.append("bounded_trade")
    if _rate(p["wrong_archives_candidate"], p["archives_candidate"]) > _rate(p["wrong_archives_today"],
                                                                             p["archives_today"]):
        reasons.append("wrong_archive_rate")
    return not reasons, reasons


def _intervals(p: Mapping[str, int] | None, today_counts: Mapping[str, int]) -> dict[str, Any]:
    from mailroom_sandbox.job.judge_policy import _interval
    from mailroom_sandbox.job.sand42_cards import wilson

    def rates(name: str, counts: Mapping[str, int]) -> dict[str, Any]:
        n = counts["documents"]
        review, wrong = wilson(counts[f"reviews_{name}"], n), wilson(counts[f"wrong_archives_{name}"], n)
        return {"review_rate": counts[f"reviews_{name}"] / n if n else None, "review_rate_wilson": review,
                "review_rate_meets_target": review is not None and review[1] <= REVIEW_RATE_TARGET,
                "wrong_archive_rate": counts[f"wrong_archives_{name}"] / n if n else None,
                "wrong_archive_rate_wilson": wrong,
                "wrong_archive_rate_meets_target": wrong is not None and wrong[1] <= WRONG_ARCHIVE_RATE_TARGET}

    out: dict[str, Any] = {"targets": {"review_rate": REVIEW_RATE_TARGET,
                                       "wrong_archive_rate": WRONG_ARCHIVE_RATE_TARGET},
                           "today": rates("today", today_counts)}
    if p is not None:
        out["candidate"] = rates("candidate", p)
        out["discordant"] = {k: _interval(p[k], p["documents"]) for k in
                             ("review_to_correct", "review_to_wrong", "correct_to_wrong", "correct_to_review",
                              "wrong_to_review", "wrong_to_correct")}
    return out


def choose_class(docs: Sequence[Mapping[str, Any]], today: Policy) -> dict[str, Any]:
    """The recommended policy for one class's documents, or ``keep`` when no candidate qualifies."""
    today_out = replay_all(docs, today, today=today)
    n = len(today_out)
    mismatch = sum(r["reason"] == "model_mismatch" for r in today_out)
    best: tuple[tuple, Policy, dict[str, int]] | None = None
    tried = qualifying = 0
    for cand in candidate_grid(today, docs):
        tried += 1
        p = paired(today_out, replay_all(docs, cand, today=today))
        if not qualifies(p)[0]:
            continue
        qualifying += 1
        key = (-(p["archives_candidate"] - p["wrong_archives_candidate"]), len(cand.knobs(today)),
               p["wrong_archives_candidate"], p["unverifiable"])
        if best is None or key < best[0]:
            best = (key, cand, p)
    today_counts = paired(today_out, today_out)
    common = {"candidates": tried, "qualifying": qualifying, "documents": n,
              "mismatch_share": mismatch / n if n else None}
    if best is None:
        return {"recommendation": "keep", "policy": today, "knobs": {}, "paired": None,
                "intervals": _intervals(None, today_counts),
                "unverifiable_share": today_counts["unverifiable"] / n if n else None, **common}
    _, policy, p = best
    return {"recommendation": "change", "policy": policy, "knobs": policy.knobs(today), "paired": p,
            "intervals": _intervals(p, today_counts),
            "unverifiable_share": p["unverifiable"] / n if n else None, **common}


#: Settings whose effect rests on the judge's verdicts (HF-041 changed what the judge is shown).
JUDGE_SETTINGS = ("judge_above_band", "judge_band_high")
_DIRECTIONS = (("dev", "calibration"), ("calibration", "dev"))


def _header_unseen(doc: Mapping[str, Any]) -> bool:
    """Correspondence read without its restored headers (any text revision but the corpus_text one)."""
    from mailroom_sandbox.job.spec import FAMILY_HF_TEXT_REVISION

    revision = str(doc.get("text_revision") or "")
    return doc.get("class") == "correspondence" and not (
        len(revision) >= 8 and FAMILY_HF_TEXT_REVISION.startswith(revision))


def _holds_on(check: Sequence[Mapping[str, Any]], policy: Policy, today: Policy) -> tuple[dict[str, int], bool]:
    p = paired(replay_all(check, today, today=today), replay_all(check, policy, today=today))
    ok = (p["needless_reviews_candidate"] <= p["needless_reviews_today"]
          and _rate(p["wrong_archives_candidate"], p["archives_candidate"])
          <= _rate(p["wrong_archives_today"], p["archives_today"]))
    return p, ok


def calibrate(docs: Sequence[Mapping[str, Any]], today_by_class: Mapping[str, Policy], *,
              min_check: int = 10) -> dict[str, dict[str, Any]]:
    """Per class: fit on dev and check on calibration, then the reverse; a change must survive both.

    ``header_unseen`` correspondence is dropped before fitting. Verdicts recorded before HF-041 are
    kept and counted; a pick that moves a judge setting is ``judge_dependent`` and, while any of its
    documents predate HF-041, ``waits_on_hf041``.
    """
    out: dict[str, dict[str, Any]] = {}
    for cls, today in sorted(today_by_class.items()):
        mine = [d for d in docs if d.get("class") == cls]
        kept = [d for d in mine if not _header_unseen(d)]
        excluded = {"header_unseen": len(mine) - len(kept), "pre_hf041": sum(bool(d.get("pre_hf041")) for d in kept)}
        by_set = {s: [d for d in kept if d.get("set") == s] for s in ("dev", "calibration")}
        result: dict[str, Any] = {"recommendation": "keep", "policy": today, "knobs": {}, "judge_dependent": False,
                                  "waits_on_hf041": False, "failed_direction": None, "excluded": excluded,
                                  "documents": {s: len(v) for s, v in by_set.items()}, "directions": {}}
        out[cls] = result
        if min(len(v) for v in by_set.values()) < min_check:
            result["recommendation"] = "inconclusive"
            continue
        picks = []
        for fit, check in _DIRECTIONS:
            name = f"{fit}->{check}"
            chosen = choose_class(by_set[fit], today)
            entry: dict[str, Any] = {"fit": chosen, "check": None, "holds": None}
            if chosen["recommendation"] == "change":
                entry["check"], entry["holds"] = _holds_on(by_set[check], chosen["policy"], today)
            result["directions"][name] = entry
            picks.append((name, chosen, entry))
        changed = [p for p in picks if p[1]["recommendation"] == "change"]
        if not changed:
            continue
        failed = next((name for name, chosen, entry in picks
                       if chosen["recommendation"] != "change" or not entry["holds"]), None)
        if failed is not None:
            result.update(recommendation="withdrawn", failed_direction=failed)
            continue
        policy = picks[0][1]["policy"]
        knobs = policy.knobs(today)
        dependent = any(k in knobs for k in JUDGE_SETTINGS)
        result.update(recommendation="change", policy=policy, knobs=knobs, judge_dependent=dependent,
                      waits_on_hf041=dependent and excluded["pre_hf041"] > 0)
    return out
