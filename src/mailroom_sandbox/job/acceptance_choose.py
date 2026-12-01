"""Per-class acceptance-rule choice: candidate policies, the paired comparison and the bounded trade.

A candidate qualifies only when it routes fewer documents to needless review, avoids at least two
reviews for every wrong archive it adds, and does not raise the wrong-archive rate. Among those, the
one with the most correct archives wins; ties go to fewer changed settings, then fewer wrong archives,
then fewer unverifiable documents. No model call; the replay reads recorded attempts only.

Design: docs/design/specs/2026-11-30-acceptance-rule-calibration-design.md.
"""

from __future__ import annotations

from dataclasses import asdict, is_dataclass, replace
from pathlib import Path
from typing import Any, Mapping, Sequence

from mailroom_sandbox.job.acceptance_replay import Policy, replay_all

#: Targets the absolute rates are read against (review share, wrong-archive share).
REVIEW_RATE_TARGET = 0.05
WRONG_ARCHIVE_RATE_TARGET = 0.02
#: Recorded confidences considered as thresholds.
GRID_RANGE = (0.50, 1.00)
#: Above this share of documents today's replay cannot reproduce, a class's recommendation says so.
MISMATCH_WARNING = 0.20
#: The production slice whose locked ``confidence`` block is "today" (every slice shares it).
PRODUCTION_SLICE = Path("config/runs/production/slice-0100.yaml")


def today_confidence(config: Path | str = PRODUCTION_SLICE) -> dict[str, Any]:
    """The merged ``confidence`` block a run of ``config`` would lock (defaults, overlays, its own block)."""
    from mailroom_sandbox.job.routing_audit import effective_thresholds
    from mailroom_sandbox.job.spec import load_run_spec

    return effective_thresholds(load_run_spec(config).confidence)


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
    floors = [replace(today, archive_floor=v) for v in values] if today.archive_floor_model else []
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
        n, archives = counts["documents"], counts[f"archives_{name}"]
        review, wrong = wilson(counts[f"reviews_{name}"], n), wilson(counts[f"wrong_archives_{name}"], archives)
        return {"review_rate": counts[f"reviews_{name}"] / n if n else None, "review_rate_wilson": review,
                "review_rate_meets_target": review is not None and review[1] <= REVIEW_RATE_TARGET,
                "wrong_archive_rate": counts[f"wrong_archives_{name}"] / archives if archives else None,
                "wrong_archive_rate_wilson": wrong,
                "wrong_archive_rate_meets_target": wrong is not None and wrong[1] <= WRONG_ARCHIVE_RATE_TARGET}

    out: dict[str, Any] = {"targets": {"review_rate": REVIEW_RATE_TARGET,
                                       "wrong_archive_rate": WRONG_ARCHIVE_RATE_TARGET},
                           "today": rates("today", p if p is not None else today_counts)}
    if p is not None:
        out["candidate"] = rates("candidate", p)
        out["discordant"] = {k: _interval(p[k], p["documents"]) for k in
                             ("review_to_correct", "review_to_wrong", "correct_to_wrong", "correct_to_review",
                              "wrong_to_review", "wrong_to_correct")}
    return out


def choose_class(docs: Sequence[Mapping[str, Any]], today: Policy, *, bar: float = 0.90) -> dict[str, Any]:
    """The recommended policy for one class's documents, or ``keep`` when no candidate qualifies."""
    today_out = replay_all(docs, today, today=today, bar=bar)
    n = len(today_out)
    mismatch = sum(r["reason"] == "model_mismatch" for r in today_out)
    best: tuple[tuple, Policy, dict[str, int]] | None = None
    tried = qualifying = 0
    for cand in candidate_grid(today, docs):
        tried += 1
        p = paired(today_out, replay_all(docs, cand, today=today, bar=bar))
        if not qualifies(p)[0]:
            continue
        qualifying += 1
        key = (-(p["archives_candidate"] - p["wrong_archives_candidate"]), len(cand.knobs(today)),
               p["wrong_archives_candidate"], p["unverifiable"])
        if best is None or key < best[0]:
            best = (key, cand, p)
    today_counts = paired(today_out, today_out)
    common = {"candidates": tried, "qualifying": qualifying, "documents": n, "today_counts": today_counts,
              "mismatch_share": mismatch / n if n else None}
    if best is None:
        return {"recommendation": "keep", "policy": today, "knobs": {}, "paired": None,
                "intervals": _intervals(None, today_counts),
                "unverifiable_share": today_counts["unverifiable"] / n if n else None, **common}
    _, policy, p = best
    return {"recommendation": "change", "policy": policy, "knobs": policy.knobs(today), "paired": p,
            "intervals": _intervals(p, today_counts),
            "unverifiable_share": p["unverifiable"] / n if n else None, **common}


#: Settings whose effect rests on the judge's verdicts (HF-041 changed what the judge is shown);
#: keep-best ranks attempts by verdict.
JUDGE_SETTINGS = ("judge_above_band", "judge_band_high", "keep_best_attempt")
_DIRECTIONS = (("dev", "calibration"), ("calibration", "dev"))


def _header_unseen(doc: Mapping[str, Any]) -> bool:
    """Correspondence read without its restored headers (any text revision but the corpus_text one)."""
    from mailroom_sandbox.job.spec import FAMILY_HF_TEXT_REVISION

    revision = str(doc.get("text_revision") or "")
    return doc.get("class") == "correspondence" and not (
        len(revision) >= 8 and FAMILY_HF_TEXT_REVISION.startswith(revision))


def _holds_on(check: Sequence[Mapping[str, Any]], policy: Policy, today: Policy, *, bar: float = 0.90) -> tuple[dict[str, int], bool]:
    """The fit pick on the check set: the bounded trade, with no rise (not a strict fall) in needless reviews."""
    p = paired(replay_all(check, today, today=today, bar=bar), replay_all(check, policy, today=today, bar=bar))
    _, reasons = qualifies(p)
    ok = (p["needless_reviews_candidate"] <= p["needless_reviews_today"]
          and not {"bounded_trade", "wrong_archive_rate"} & set(reasons))
    return p, ok


def calibrate(docs: Sequence[Mapping[str, Any]], today_by_class: Mapping[str, Policy], *,
              min_check: int = 10, bar: float = 0.90) -> dict[str, dict[str, Any]]:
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
            chosen = choose_class(by_set[fit], today, bar=bar)
            entry: dict[str, Any] = {"fit": chosen, "check": None, "holds": None}
            if chosen["recommendation"] == "change":
                entry["check"], entry["holds"] = _holds_on(by_set[check], chosen["policy"], today, bar=bar)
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


def build_result(pooled: Mapping[str, Any], confidence: Mapping[str, Any], *, min_check: int = 10,
                 bar: float | None = None) -> dict[str, Any]:
    """The whole calibration from :func:`acceptance_table.pool` output and today's ``confidence`` block.

    Today's policy per class comes from ``confidence`` (:func:`today_confidence` of the production slice). A document
    its run routed under other settings is checked under its own and replayed under today's and each
    candidate's; ``routing_differs`` counts them.
    """
    from mailroom_sandbox.job.acceptance_table import routing_digest
    from mailroom_sandbox.job.judge_policy import QUALITY_BAR
    from mailroom_sandbox.job.routing_audit import thresholds_for

    bar = QUALITY_BAR if bar is None else bar
    docs = list(pooled["documents"])
    classes = sorted({str(d.get("class")) for d in docs})
    digests = {cls: routing_digest(confidence, cls) for cls in classes}
    kept = docs
    today = {cls: Policy.from_thresholds(thresholds_for(confidence, cls)) for cls in classes}
    per_class = calibrate(kept, today, min_check=min_check, bar=bar)
    for cls, entry in per_class.items():
        mine = [d for d in kept if d.get("class") == cls and d.get("set") in ("dev", "calibration")]
        replayed = replay_all(mine, today[cls], today=today[cls], bar=bar)
        share = sum(r["reason"] == "model_mismatch" for r in replayed) / len(replayed) if replayed else None
        entry["excluded"]["routing_differs"] = sum(d.get("class") == cls and d.get("routing_digest") != digests[cls]
                                                   for d in docs)
        entry.update(today=today[cls], mismatch_share=share,
                     mismatch_warning=share is not None and share > MISMATCH_WARNING)
    return {"bar": QUALITY_BAR if bar is None else bar, "judge": dict(pooled.get("judge") or {}),
            "runs": [{k: r.get(k) for k in ("run_id", "created_at", "rows", "skipped", "activated", "provenance")}
                     for r in pooled.get("runs") or ()],
            "documents": len(docs), "sensitivity_rows": len(pooled.get("sensitivity") or ()),
            "classes": per_class}


def jsonable(value: Any) -> Any:
    """``value`` with policies as plain dicts and tuples as lists (for ``json.dumps``)."""
    if is_dataclass(value) and not isinstance(value, type):
        return asdict(value)
    if isinstance(value, Mapping):
        return {str(k): jsonable(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [jsonable(v) for v in value]
    return value


def _yaml_value(v: Any) -> str:
    if isinstance(v, bool):
        return "true" if v else "false"
    return "null" if v is None else str(v)


def yaml_snippet(result: Mapping[str, Any]) -> str:
    """The ``confidence.by_class`` lines of every class whose change survived both directions."""
    changed = {cls: e for cls, e in result["classes"].items() if e["recommendation"] == "change"}
    if not changed:
        return "# evidence, not a setting: no class changes\n"
    lines = ["# evidence, not a setting: a run changes only through its own locked confidence block",
             "confidence:", "  by_class:"]
    for cls, entry in sorted(changed.items()):
        knobs = entry["knobs"]
        if entry.get("waits_on_hf041"):
            lines.append(f"    # {cls} waits on HF-041 verdicts: not to be set before the paired HF-041 run confirms it")
        lines.append(f"    {cls}:")
        if knobs.get("archive_min_extraction_confidence") is not None:
            model = entry["policy"].archive_floor_model
            if not model:
                raise ValueError("an archive floor recommendation needs its calibrated archive_floor_model")
            knobs = {**knobs, "archive_floor_model": model}
        lines += [f"      {k}: {_yaml_value(v)}" for k, v in sorted(knobs.items())]
    return "\n".join(lines) + "\n"


def _fmt_interval(iv: Any) -> str:
    return "n/a" if not iv else f"[{iv[0]:.3f}, {iv[1]:.3f}]"


def _why(entry: Mapping[str, Any]) -> tuple[str, str]:
    rec = entry["recommendation"]
    if rec == "inconclusive":
        n = entry["documents"]
        return (f"a set is thinner than the check minimum (dev {n['dev']}, calibration {n['calibration']})",
                "more dev and calibration documents for this class")
    fit = entry["directions"].get("dev->calibration", {}).get("fit") or {}
    if rec == "keep":
        return (f"no candidate met the bounded trade ({fit.get('candidates', 0)} tried)",
                "a candidate avoiding at least two reviews per added wrong archive, with no rise in the "
                "wrong-archive rate")
    if rec == "withdrawn":
        direction = entry["failed_direction"]
        d = entry["directions"][direction]
        if d["fit"]["recommendation"] != "change":
            other = next((name for name in entry["directions"] if name != direction), None)
            o = entry["directions"].get(other) or {}
            held = ""
            if (o.get("fit") or {}).get("recommendation") == "change":
                knobs = ", ".join(f"{k}: {_yaml_value(v)}" for k, v in sorted(o["fit"]["knobs"].items()))
                held = f"; {other} picked {knobs} and it {'held' if o.get('holds') else 'did not hold'} on its check set"
            return (f"{direction}: no candidate qualified on the fit set{held}",
                    "the same pick qualifying on both sets")
        c = d["check"]
        return (f"{direction}: the pick did not hold on the check set",
                f"check set: needless reviews {c['needless_reviews_today']} -> {c['needless_reviews_candidate']}, "
                f"wrong archives {c['wrong_archives_today']}/{c['archives_today']} -> "
                f"{c['wrong_archives_candidate']}/{c['archives_candidate']}")
    p = fit["paired"]
    note = " (judge-dependent; waits on HF-041 verdicts)" if entry.get("waits_on_hf041") else (
        " (judge-dependent)" if entry.get("judge_dependent") else "")
    return (f"held in both directions{note}",
            f"reviews avoided {p['review_to_correct']}, wrong archives added "
            f"{p['review_to_wrong'] + p['correct_to_wrong']}, wrong archives removed "
            f"{p['wrong_to_review'] + p['wrong_to_correct']}")


def report_markdown(result: Mapping[str, Any]) -> str:
    """The README for one calibration result (run ids only; no paths)."""
    judge = result.get("judge") or {}
    out = ["# Acceptance-rule calibration", "",
           f"Offline replay of recorded attempts (dev and calibration only), quality bar {result['bar']:.2f}, "
           f"judge `{judge.get('model')}` at reasoning effort `{judge.get('reasoning_effort')}`. "
           f"{result['documents']} pooled documents; {result['sensitivity_rows']} older duplicate rows kept "
           f"for sensitivity. Today's settings: {result.get('today_from') or 'the given confidence block'}. "
           "Nothing here moves a setting.", "",
           "| run | rows used | set aside |", "|---|---|---|"]
    out += [f"Generated at: {result.get('generated_at') or 'unrecorded (historical; regeneration required)'}. "
            "Scores use each run's recorded dataset labels; no automatic overlay upgrade is applied.", ""]
    for r in sorted(result["runs"], key=lambda r: str(r["run_id"])):
        skipped = ", ".join(f"{k} {v}" for k, v in sorted((r.get("skipped") or {}).items())) or "-"
        note = " (read unactivated)" if r.get("activated") is False else ""
        out.append(f"| `{r['run_id']}`{note} | {r['rows']} | {skipped} |")
        provenance = r.get("provenance") or {}
        out.append(f"<!-- {r['run_id']}: dataset/label provenance {provenance} -->")
    out += ["", "Explicitly unactivated reads are not locked-runtime evidence. A refused subclass-field lock "
            "must be resolved through a verified derived rescore because that list affects scoring. `sealed_in_another_split` drops "
            "a document that any committed split holds as heldout or pool.", "",
            "Limits of the replay. The arbiter's decision is read off the record (a flagged attempt followed "
            "by another was sent back; on the last one the final route says accept or escalate), so the "
            "model-mismatch check cannot catch an arbiter the replay models wrongly. HF-040's settled-verification "
            "skip, a source-verified judge clearance (HF-014) and hollow or coverage-floor reads are not modelled; "
            "a document they routed shows up as a mismatch or as unverifiable.", ""]
    for cls, e in sorted(result["classes"].items()):
        why, what = _why(e)
        out += [f"## {cls}", "", f"**{e['recommendation']}**: {why}.", ""]
        if e.get("mismatch_warning"):
            out += [f"Model mismatch {_share(e['mismatch_share'])} (above {MISMATCH_WARNING:.0%}): the replay "
                    "cannot reproduce today's route for these documents, so this rests on the rest only.", ""]
        fit = (e["directions"].get("dev->calibration") or {}).get("fit")
        if fit:
            t, p = fit["paired"] or fit["today_counts"], fit["paired"]
            iv = fit["intervals"]
            out += ["Dev fit, today vs candidate (verifiable documents; Wilson 95% on rates):", "",
                    "| | today | candidate |", "|---|---|---|"]

            rows = [("correct archives", t["archives_today"] - t["wrong_archives_today"],
                     None if p is None else p["archives_candidate"] - p["wrong_archives_candidate"])]
            rows += [(label, t[f"{key}_today"], None if p is None else p[f"{key}_candidate"])
                     for label, key in (("wrong archives", "wrong_archives"), ("reviews", "reviews"),
                                        ("needless reviews", "needless_reviews"))]
            out += [f"| {label} | {now} | {'—' if cand is None else cand} |" for label, now, cand in rows]
            for label, key in (("review rate", "review_rate_wilson"), ("wrong-archive rate", "wrong_archive_rate_wilson")):
                cand = iv.get("candidate")
                out.append(f"| {label} | {_fmt_interval(iv['today'][key])} | "
                           f"{_fmt_interval(cand[key]) if cand else '—'} |")
            out += ["", f"Unverifiable share {_share(fit.get('unverifiable_share'))}, "
                        f"model-mismatch share {_share(fit.get('mismatch_share'))}.", ""]
        ex = e["excluded"]
        out += [f"Excluded: header_unseen {ex.get('header_unseen', 0)}. Marked: routed under other settings "
                f"{ex.get('routing_differs', 0)} (checked under their own, replayed under today's), "
                f"pre-HF-041 verdicts {ex.get('pre_hf041', 0)}.", "",
                f"What would change it: {what}.", ""]
    out += ["## Snippet", "", "```yaml", yaml_snippet(result).rstrip(), "```", ""]
    return "\n".join(out)


def _share(v: Any) -> str:
    return "n/a" if v is None else f"{v:.1%}"
