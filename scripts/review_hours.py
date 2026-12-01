#!/usr/bin/env python3
"""Estimated review hours per run (HF-061 field-level review readout).

Usage: review_hours.py RUN [RUN ...] [--pair BASE ARM] [--json]

A RUN is a run id under data/runtime/runs or a run directory. Per run it prints the documents,
archives, full reviews and field checks, the field-check miss rate (a field check where a scored
field the reviewer was not pointed at scored below 0.9), review hours per 100 documents at x0.5,
x1 and x2 of the minutes model, wrong archives (wrong class or extraction score below 0.9) and the
sha256 of config/review_cost.yaml (an assumed model). A run recorded without HF-061 flags reads as
all full reviews: the offline baseline. ``--pair`` compares two runs on their shared documents.
Read-only; no model calls.
"""
from __future__ import annotations

import argparse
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
    checks = misses = wrong = n = 0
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
            checks += 1
            field_scores = score.get("field_scores") or {}
            misses += any(isinstance(v, (int, float)) and v < BAR and k not in fields for k, v in field_scores.items())
        if scope == "archive" and (score.get("class_correct", 1) < 1 or (score.get("overall_extraction_score") or 0) < BAR):
            wrong += 1
    return {"documents": n, "archive": counts["archive"], "document_reviews": counts["document"],
            "field_checks": counts["fields"], "field_check_miss_rate": round(misses / checks, 3) if checks else None,
            "hours_per_100": {f"{f:g}": round(minutes[f] / 60 / n * 100, 2) if n else 0.0 for f in FACTORS},
            "wrong_archives": wrong, "cost_sha256": cost["sha256"]}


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


def _line(name: str, s: Mapping[str, Any]) -> str:
    h = s["hours_per_100"]
    return (f"{name}: docs {s['documents']} | archive {s['archive']} full {s['document_reviews']} "
            f"field {s['field_checks']} (miss {s['field_check_miss_rate']}) | hours/100 x0.5 {h['0.5']} "
            f"x1 {h['1']} x2 {h['2']} | wrong archives {s['wrong_archives']}")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("runs", nargs="*")
    ap.add_argument("--pair", nargs=2, metavar=("BASE", "ARM"))
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args(argv)
    cost = load_review_cost()
    out: dict[str, Any] = {"cost_sha256": cost["sha256"], "runs": {}}
    for run in args.runs:
        out["runs"][run] = summarize(*load_run(run), cost)
    if args.pair:
        out["pair"] = pair(*args.pair, cost)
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
    return 0


if __name__ == "__main__":
    sys.exit(main())
