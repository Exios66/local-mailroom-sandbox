#!/usr/bin/env python3
"""Offline per-class judge-policy evidence from finished pipeline runs (no model call; runs are only read).

Usage:
    python scripts/judge_policy.py --run <run_id|run dir> [--run ...] [--sets dev,calibration]
        [--quality 0.90] [--min-docs 10] [--assignments <assignments.jsonl>] [--out <json>]

For every dev/calibration document the judge ruled on, it scores the attempt the judge saw and
compares the judge's first verdict with that score. Per class it prints catches, disturbs and passes,
and a recommendation for ``confidence.by_class.<class>.judge_above_band`` / ``judge_band_high``,
with the run-config lines for any ``skip_above_band``. The output is evidence: a run's routing changes
only through its own locked ``confidence`` block (docs/vendor-hotfixes.md, HF-007).
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from mailroom_sandbox.job import judge_policy


def _default_out(run_ids: list[str]) -> Path:
    from mailroom_sandbox.job.spec import runs_root

    stem = "+".join(run_ids)[:120]
    return Path(runs_root()).parent / "replays" / f"{stem}.judge_policy.json"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--run", action="append", required=True, help="run id or run directory (repeatable)")
    parser.add_argument("--sets", default=",".join(judge_policy.DEFAULT_SETS),
                        help="split sets to use (default dev,calibration; never heldout for tuning)")
    parser.add_argument("--quality", type=float, default=judge_policy.QUALITY_BAR, help="quality bar (default 0.90)")
    parser.add_argument("--min-docs", type=int, default=judge_policy.MIN_DOCS)
    parser.add_argument("--assignments", type=Path, help="split assignments.jsonl (default: the run's committed split)")
    parser.add_argument("--allow-mixed-guidance", action="store_true",
                        help="pool runs with and without HF-039 class judge guidance or the HF-041 field contract")
    parser.add_argument("--out", type=Path, help="full JSON result (default: data/runtime/replays/<runs>.judge_policy.json)")
    args = parser.parse_args(argv)
    sets = tuple(s.strip() for s in args.sets.split(",") if s.strip())
    if "heldout" in sets:
        print("refused: heldout documents are never used to choose a routing setting", file=sys.stderr)
        return 2
    try:
        runs = [judge_policy.collect(run, assignments=args.assignments, sets=sets) for run in args.run]
        result = judge_policy.report(runs, bar=args.quality, min_docs=args.min_docs,
                                     allow_mixed_guidance=args.allow_mixed_guidance)
    except (judge_policy.JudgePolicyError, RuntimeError) as exc:
        print(f"judge policy failed: {exc}", file=sys.stderr)
        return 2
    out = args.out or _default_out([r["run_id"] for r in runs])
    target = out.resolve()
    source = next((r["path"] for r in runs if r.get("path") and target.is_relative_to(Path(r["path"]).resolve())), None)
    if source is not None:
        print(f"refused: --out {out} is inside source run {source}; its stored evidence is never written",
              file=sys.stderr)
        return 2
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(result, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(judge_policy.digest(result))
    print(f"full result: {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
