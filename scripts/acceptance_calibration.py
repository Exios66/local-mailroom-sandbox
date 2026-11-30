#!/usr/bin/env python3
"""Offline per-class acceptance-rule calibration from finished pipeline runs (no model call; runs are only read).

Usage:
    python scripts/acceptance_calibration.py --run <run_id|run dir> [--run ...] [--runs-root <dir>]
        [--out-dir reports/acceptance-calibration] [--min-check 10]

Every dev/calibration document's recorded extraction attempts are scored against their labels and
replayed under candidate routing settings (extraction low band, archive floor, judge band, keep-best,
retry budgets). A per-class change is recommended only if it removes needless reviews, avoids at
least two reviews per added wrong archive, does not raise the wrong-archive rate, and holds when fitted
on dev and checked on calibration and the reverse. Writes ``acceptance_calibration.json`` and
``README.md`` and prints a digest. The output is evidence: a run's routing changes only through its own
locked ``confidence`` block. Design: docs/design/specs/2026-11-30-acceptance-rule-calibration-design.md.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from mailroom_sandbox.job import acceptance_choose, acceptance_table


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--run", action="append", required=True, help="run id or run directory (repeatable)")
    parser.add_argument("--runs-root", type=Path, help="where run ids are looked up (default: the sandbox runs root)")
    parser.add_argument("--out-dir", type=Path, default=Path("reports/acceptance-calibration"))
    parser.add_argument("--min-check", type=int, default=10, help="smallest check set that can confirm a change")
    parser.add_argument("--today-from-latest-run", action="store_true",
                        help="compare against the latest run's locked confidence block instead of today's "
                             "production defaults (vendored taxonomy, taxonomy overlay, components routing overlay)")
    args = parser.parse_args(argv)

    try:
        runs = [acceptance_table.collect(run, runs_root=args.runs_root) for run in args.run]
        pooled = acceptance_table.pool(runs)
    except acceptance_table.AcceptanceError as exc:
        print(f"acceptance calibration refused: {exc}", file=sys.stderr)
        return 2
    if args.today_from_latest_run:
        latest = max(runs, key=lambda r: str(r.get("created_at") or ""))
        confidence, today_from = latest["confidence"], f"run {latest['run_id']}"
    else:
        from mailroom_sandbox.job.routing_audit import effective_thresholds

        confidence, today_from = effective_thresholds(None), "production defaults"
    result = acceptance_choose.build_result(pooled, confidence, min_check=args.min_check)
    result["today_from"] = today_from

    args.out_dir.mkdir(parents=True, exist_ok=True)
    (args.out_dir / "acceptance_calibration.json").write_text(
        json.dumps(acceptance_choose.jsonable(result), indent=2, sort_keys=True) + "\n", encoding="utf-8")
    (args.out_dir / "README.md").write_text(acceptance_choose.report_markdown(result), encoding="utf-8")

    print(f"{result['documents']} documents from {len(runs)} run(s); today's settings: {today_from}")
    for cls, entry in sorted(result["classes"].items()):
        n = entry["documents"]
        knobs = ", ".join(f"{k}={v}" for k, v in sorted(entry["knobs"].items())) or "-"
        print(f"  {cls:<24} {entry['recommendation']:<12} dev {n['dev']:>4} cal {n['calibration']:>4}  {knobs}")
    print(f"wrote {args.out_dir / 'README.md'} and {args.out_dir / 'acceptance_calibration.json'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
