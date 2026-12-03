#!/usr/bin/env python3
"""Estimated review hours per run (HF-061 field-level review readout).

Usage: review_hours.py RUN [RUN ...] [--pair BASE ARM] [--parked] [--parked-out FILE] [--json]

A RUN is a run id under data/runtime/runs or a run directory. Per run it prints the documents,
archives, full reviews and field checks, the field-check miss rate (a field check where a scored
field the reviewer was not pointed at scored below 0.9), review hours per 100 documents at x0.5,
x1 and x2 of the minutes model, wrong archives (wrong class or extraction score below 0.9) and the
sha256 of config/review_cost.yaml (an assumed model). A run recorded without HF-061 flags reads as
all full reviews: the offline baseline. ``--pair`` compares two runs on their shared documents.
``--parked`` scores every parked document post hoc against its labels: ``needed`` (wrong class or an
extraction score below 0.9), ``avoidable`` (archiving it would have been right) or ``unscored`` (no
extraction or no field truth), by review cause, plus whether the reviewer's own answer was right on
the documents it parked. ``--parked-out`` writes one JSON line per parked document (its causes, score,
fields below 0.9, flagged fields and reviewer answer) for failure analysis. Read-only; no model calls.
"""
from __future__ import annotations

import argparse
import os
import json
import sys
from pathlib import Path
from typing import Any, Iterable, Mapping

from mailroom_sandbox.paths import repo_root
from mailroom_sandbox.review_scope import load_review_cost, review_minutes, review_scope, schema_field_count

FACTORS = (0.5, 1.0, 2.0)
BAR = 0.9


def _scope(pred: Mapping[str, Any]) -> tuple[str, list[str]]:
    if pred.get("review_scope") in ("archive", "fields", "document"):
        return pred["review_scope"], list(pred.get("review_fields") or [])
    return review_scope(pred)


def _score(item: Mapping[str, Any]) -> dict[str, Any]:
    score = item.get("score")
    return score if isinstance(score, dict) else {}


def summarize(items: Iterable[Mapping[str, Any]], texts: Mapping[str, int], cost: Mapping[str, Any]) -> dict[str, Any]:
    """Counts, miss rate, hours per 100 documents and wrong archives for one run's items."""
    counts = {"archive": 0, "document": 0, "fields": 0}
    minutes = dict.fromkeys(FACTORS, 0.0)
    checks = misses = wrong = n = unscored_checks = unscored_archives = 0
    flags = {"flagged": 0, "missed_requested": 0, "missed_unrequested": 0}
    for item in items:
        n += 1
        pred, score = item.get("pred") or {}, _score(item)
        scope, fields = _scope(pred)
        counts[scope] += 1
        chars = int(texts.get(item.get("item_id"), 0))
        size = schema_field_count(pred.get("doc_type"), pred.get("doc_subclass"), cost=cost)
        for factor in FACTORS:
            minutes[factor] += review_minutes(scope, chars=chars, schema_fields=size, flagged=len(fields),
                                              cost=cost, factor=factor)
        if scope == "fields":
            field_scores = score.get("field_scores") or {}
            # A check with no numeric field score has no evidence either way: it stays out of the rate.
            if not any(isinstance(v, (int, float)) for v in field_scores.values()):
                unscored_checks += 1
                continue
            checks += 1
            misses += any(isinstance(v, (int, float)) and v < BAR and k not in fields for k, v in field_scores.items())
            asked = _requested(pred.get("doc_type"))
            for k, v in field_scores.items():
                if isinstance(v, (int, float)) and v < BAR:
                    part = "flagged" if k in fields else ("missed_requested" if asked is None or k in asked
                                                          else "missed_unrequested")
                    flags[part] += 1
        if scope == "archive":
            quality = score.get("overall_extraction_score")
            if score.get("class_correct", 1) < 1 or (isinstance(quality, (int, float)) and quality < BAR):
                wrong += 1
            elif not isinstance(quality, (int, float)):
                unscored_archives += 1  # a right class with no extraction score: neither good nor bad
    return {"documents": n, "archive": counts["archive"], "document_reviews": counts["document"],
            "field_checks": counts["fields"], "field_checks_unscored": unscored_checks,
            "field_check_miss_rate": round(misses / checks, 3) if checks else None,
            "hours_per_100": {f"{f:g}": round(minutes[f] / 60 / n * 100, 2) if n else 0.0 for f in FACTORS},
            "wrong_archives": wrong, "archived_correct": counts["archive"] - wrong - unscored_archives,
            "archives_unscored": unscored_archives, "misarchived": wrong,
            "flags": flags, "cost_sha256": cost["sha256"]}


def _requested(doc_type: Any) -> set[str] | None:
    """The judge's requested field list for a class (HF-061), or None when it cannot be read."""
    try:
        import mailroom_sandbox.dojo_source  # noqa: F401 — puts the vendored pipeline on the path
        from mailroom_sandbox.vendor_hotfixes import requested_judge_fields

        return set(requested_judge_fields(doc_type)) if doc_type else None
    except Exception:  # noqa: BLE001 - the split is diagnostic; without it every miss counts as requested
        return None


def _parked_row(item: Mapping[str, Any], truth: str | None) -> dict[str, Any]:
    pred, score = item.get("pred") or {}, _score(item)
    q = score.get("overall_extraction_score")
    class_ok = score.get("class_correct", 1) >= 1
    if not class_ok:
        outcome = "needed"
    elif not pred.get("extracted_data") or not isinstance(q, (int, float)):
        outcome = "unscored"
    else:
        outcome = "needed" if q < BAR else "avoidable"
    reviewer = pred.get("reviewer_doc_type")
    return {"id": item.get("item_id"), "expected_doc_class": truth, "doc_type": pred.get("doc_type"),
            "causes": list(pred.get("review_causes") or []), "outcome": outcome,
            "score": q if isinstance(q, (int, float)) else None,
            "fields_below_bar": sorted(k for k, v in (score.get("field_scores") or {}).items()
                                       if isinstance(v, (int, float)) and v < BAR),
            "flagged_fields": list(pred.get("judge_flagged_fields") or []),
            "reviewer_doc_type": reviewer, "reviewer_confidence": pred.get("reviewer_confidence"),
            "reviewer_correct": None if reviewer is None or truth is None else reviewer == truth}


def parked_posthoc(items: Iterable[Mapping[str, Any]], classes: Mapping[str, str]) -> dict[str, Any]:
    """Every parked document scored post hoc: was the review needed, by cause, and was the reviewer right."""
    rows = [_parked_row(item, classes.get(item.get("item_id")))
            for item in items if (item.get("pred") or {}).get("stage") == "review"]
    blank = {"needed": 0, "avoidable": 0, "unscored": 0}
    totals, by_cause = dict(blank), {}
    for row in rows:
        totals[row["outcome"]] += 1
        for cause in row["causes"] or ["(none recorded)"]:
            by_cause.setdefault(cause, dict(blank))[row["outcome"]] += 1
    low = [r for r in rows if "reviewer_low_confidence" in r["causes"] and r["reviewer_correct"] is not None]
    return {"parked": len(rows), **totals, "by_cause": dict(sorted(by_cause.items())),
            "reviewer_low_confidence": {"scored": len(low), "reviewer_correct": sum(r["reviewer_correct"] for r in low),
                                        "confidences": sorted(r["reviewer_confidence"] for r in low
                                                              if isinstance(r["reviewer_confidence"], (int, float)))},
            "rows": rows}


def load_classes(run: str | Path) -> dict[str, str]:
    """Each document's labelled class from the run's dataset.jsonl (empty when it has none)."""
    dataset = _run_dir(run) / "dataset.jsonl"
    if not dataset.is_file():
        return {}
    rows = (json.loads(line) for line in dataset.read_text(encoding="utf-8").splitlines() if line.strip())
    return {r.get("id"): r.get("expected_doc_class") for r in rows if r.get("expected_doc_class")}


def _run_dir(run: str | Path) -> Path:
    path = Path(run)
    return path if path.is_dir() else repo_root() / "data" / "runtime" / "runs" / str(run)


def load_run(run: str | Path) -> tuple[list[dict[str, Any]], dict[str, int]]:
    """A run's last item per document and each document's text length."""
    d = _run_dir(run)
    items: dict[str, dict[str, Any]] = {}
    for line in (d / "items.jsonl").read_text(encoding="utf-8").splitlines():
        if line.strip():
            item = json.loads(line)
            items[item.get("item_id")] = item
    texts: dict[str, int] = {}
    dataset = d / "dataset.jsonl"
    if dataset.is_file():
        for line in dataset.read_text(encoding="utf-8").splitlines():
            if line.strip():
                row = json.loads(line)
                texts[row.get("id")] = len(row.get("doc_text") or "")
    return list(items.values()), texts


def pair(base: str | Path, arm: str | Path, cost: Mapping[str, Any]) -> dict[str, Any]:
    """Both runs summarized on their shared documents, and the change (arm minus base)."""
    (b_items, b_texts), (a_items, a_texts) = load_run(base), load_run(arm)
    shared = {i["item_id"] for i in b_items} & {i["item_id"] for i in a_items}
    b = summarize([i for i in b_items if i["item_id"] in shared], b_texts, cost)
    a = summarize([i for i in a_items if i["item_id"] in shared], a_texts or b_texts, cost)
    change = {k: a[k] - b[k] for k in ("archive", "document_reviews", "field_checks", "wrong_archives")}
    change["hours_per_100"] = {f: round(a["hours_per_100"][f] - b["hours_per_100"][f], 2) for f in b["hours_per_100"]}
    change["hours_per_100_pct"] = {f: (round(100 * change["hours_per_100"][f] / b["hours_per_100"][f], 1)
                                       if b["hours_per_100"][f] else None) for f in b["hours_per_100"]}
    return {"shared_documents": len(shared), "base": b, "arm": a, "change": change}


def clean_arms(runs: list[str], cost: Mapping[str, Any], labels: list[str] | None = None) -> list[dict[str, Any]]:
    """Each run summarized on the documents every run finished without an error (paired, like for like)."""
    loaded = [load_run(r) for r in runs]
    ok = set.intersection(*({i["item_id"] for i in items if not i.get("error")} for items, _ in loaded))
    texts = {k: v for _, t in loaded for k, v in t.items()}
    arms = []
    for i, (run, (items, own)) in enumerate(zip(runs, loaded)):
        s = summarize([it for it in items if it["item_id"] in ok], own or texts, cost)
        arms.append({**s, "run": Path(run).name, "label": (labels[i] if labels else Path(run).name)})
    return arms


def source_line(names: list[str], cost_sha: str) -> str:
    """The figures' source line: ``Runs <shared stem>-{a, b}`` when the run ids share a hyphenated stem,
    else every id in full."""
    prefix = os.path.commonprefix(names) if len(names) > 1 else ""
    stem = prefix.rsplit("-", 1)[0] + "-" if "-" in prefix else ""
    runs = f"{stem}{{{', '.join(n[len(stem):] for n in names)}}}" if stem else ", ".join(names)
    return f"Runs {runs}; minutes model {cost_sha[:12]}"


def write_figures(runs: list[str], out_dir: Path, cost: Mapping[str, Any],
                  labels: list[str] | None = None) -> list[Path]:
    """The review_hours_figures set for ``runs`` (first is the reference) into ``out_dir``."""
    from mailroom_sandbox.review_hours_figures import build

    arms = clean_arms(runs, cost, labels)
    source = source_line([a["run"] for a in arms], cost["sha256"])
    out_dir.mkdir(parents=True, exist_ok=True)
    written = []
    for suffix, content in build(arms, source=source).items():
        path = out_dir / f"review-load.{suffix}"
        path.write_text(content, encoding="utf-8")
        written.append(path)
    return written


def _line(name: str, s: Mapping[str, Any]) -> str:
    h = s["hours_per_100"]
    return (f"{name}: docs {s['documents']} | archive {s['archive']} full {s['document_reviews']} "
            f"field {s['field_checks']} (miss {s['field_check_miss_rate']}) | hours/100 x0.5 {h['0.5']} "
            f"x1 {h['1']} x2 {h['2']} | wrong archives {s['wrong_archives']}")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("runs", nargs="*")
    ap.add_argument("--pair", nargs=2, metavar=("BASE", "ARM"))
    ap.add_argument("--parked", action="store_true", help="score parked documents post hoc")
    ap.add_argument("--parked-out", type=Path, help="write one JSON line per parked document")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--figures", type=Path, metavar="DIR",
                    help="write paired outcome, hours and flag figures for RUNS (the first is the reference) "
                         "on the documents every run finished without an error")
    ap.add_argument("--labels", help="comma-separated short arm labels for --figures, in RUNS order")
    args = ap.parse_args(argv)
    cost = load_review_cost()
    out: dict[str, Any] = {"cost_sha256": cost["sha256"], "runs": {}}
    parked: dict[str, dict[str, Any]] = {}
    for run in args.runs:
        items, texts = load_run(run)
        out["runs"][run] = summarize(items, texts, cost)
        if args.parked or args.parked_out:
            parked[run] = parked_posthoc(items, load_classes(run))
    if args.parked_out:
        args.parked_out.write_text("".join(json.dumps({"run": run, **row}) + "\n"
                                           for run, p in parked.items() for row in p["rows"]), encoding="utf-8")
    if args.parked:
        out["parked"] = {run: {k: v for k, v in p.items() if k != "rows"} for run, p in parked.items()}
    if args.pair:
        out["pair"] = pair(*args.pair, cost)
    if args.figures:
        written = write_figures(args.runs, args.figures, cost,
                                labels=args.labels.split(",") if args.labels else None)
        out["figures"] = [str(p) for p in written]
    if args.json:
        print(json.dumps(out, indent=2))
        return 0
    print(f"review_cost.yaml sha256 {cost['sha256'][:12]} (assumed minutes model)")
    for run, s in out["runs"].items():
        print(_line(run, s))
    if args.pair:
        p = out["pair"]
        print(f"pair on {p['shared_documents']} shared documents")
        print(_line("  base", p["base"]))
        print(_line("  arm ", p["arm"]))
        print(f"  change: {json.dumps(p['change'])}")
    for run, p in out.get("parked", {}).items():
        low = p["reviewer_low_confidence"]
        print(f"parked {run}: {p['parked']} | needed {p['needed']} avoidable {p['avoidable']} "
              f"unscored {p['unscored']} | reviewer_low_confidence right {low['reviewer_correct']}/{low['scored']}")
        for cause, c in p["by_cause"].items():
            print(f"  {cause}: needed {c['needed']} avoidable {c['avoidable']} unscored {c['unscored']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
