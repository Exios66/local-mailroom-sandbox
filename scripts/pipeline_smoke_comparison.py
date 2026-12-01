#!/usr/bin/env python3
"""Offline rc17 comparison preparation and readout; never starts paid inference."""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("prepare", "readout", "archive"))
    parser.add_argument("--out", type=Path)
    parser.add_argument("--run")
    parser.add_argument("--accept-dirty-noncode", action="store_true",
                        help="owner-approved: accept a lock recorded dirty when preflight passed the launch gate "
                             "(only non-code files can have been uncommitted); recorded in the output")
    args = parser.parse_args()
    os.environ.update(SANDBOX_SKIP_DOTENV="1", HF_HUB_OFFLINE="1", OBSERVABILITY_PROVIDER="none")
    from mailroom_sandbox import pipeline_smoke_comparison as comparison
    from mailroom_sandbox import sorter_review_study as study
    from mailroom_sandbox.job.spec import runs_root

    try:
        if args.action == "prepare":
            configs = comparison.configs()
            result = study.prepare(smoke=True)
            if result["dataset"]["sha256"] != comparison.DATASET_SHA:
                raise ValueError("prepared bytes differ from the measured original smoke")
            result["comparison_run_ids"] = [spec.run_id for spec in configs.values()]
            result["comparison_api_caps_sum_usd"] = sum(spec.job.api_cost_cap_usd for spec in configs.values())
        elif args.action == "archive":
            if not args.run or not args.out:
                raise ValueError("archive requires --run and --out (dedicated report root)")
            print(comparison.archive_run(runs_root(), args.run, args.out, accept_dirty_noncode=args.accept_dirty_noncode))
            return 0
        else:
            result = comparison.readout(runs_root(), accept_dirty_noncode=args.accept_dirty_noncode)
        text = json.dumps(result, indent=2, sort_keys=True) + "\n"
        if args.out:
            if args.out.exists():
                raise ValueError("preserve existing report; select a new versioned output path")
            args.out.parent.mkdir(parents=True, exist_ok=True)
            args.out.write_text(text, encoding="utf-8")
        print(text if args.action == "readout" else
              f"Prepared {len(result['ids'])} paired documents; added API caps ${result['comparison_api_caps_sum_usd']:.2f}.")
    except (ValueError, OSError, RuntimeError) as exc:
        print(f"refused: {exc}")
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
