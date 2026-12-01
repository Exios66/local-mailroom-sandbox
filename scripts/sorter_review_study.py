#!/usr/bin/env python3
"""Prepare rc.17 smoke25/pipeline100/dev500 or read finished sorter/reviewer runs; no model calls."""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("prepare", "prepare-pipeline", "prepare-smoke", "readout"))
    parser.add_argument("--out-dir", type=Path)
    parser.add_argument("--runs-dir", type=Path)
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    os.environ["SANDBOX_SKIP_DOTENV"] = "1"
    os.environ["HF_HUB_OFFLINE"] = "1"
    os.environ["OBSERVABILITY_PROVIDER"] = "none"
    from mailroom_sandbox import sorter_review_study as study
    from mailroom_sandbox.job.spec import runs_root

    try:
        if args.action in ("prepare", "prepare-pipeline", "prepare-smoke"):
            report = study.prepare(args.out_dir, pipeline=args.action == "prepare-pipeline",
                                   smoke=args.action == "prepare-smoke")
            print(json.dumps(report, indent=2, sort_keys=True) if args.json else
                  f"Prepared {report['dataset']['rows']} dev documents, overlay {study.OVERLAY}, "
                  f"dataset sha256 {report['dataset']['sha256']}. No run executed.")
        else:
            base = args.runs_dir or runs_root()
            if args.out_dir and any(args.out_dir.resolve().is_relative_to((base / f"{study.PREFIX}-{name}").resolve())
                                    for name in study.ARMS):
                raise ValueError("readout output must not be written inside a source run")
            report = study.readout(base)
            text = json.dumps(report, indent=2, sort_keys=True) + "\n"
            if args.out_dir:
                args.out_dir.mkdir(parents=True, exist_ok=True)
                (args.out_dir / "readout.json").write_text(text, encoding="utf-8")
                (args.out_dir / "readout.md").write_text(study.render(report), encoding="utf-8")
                (args.out_dir / "routing-curves.csv").write_text(study.curve_csv(report), encoding="utf-8")
            print(text if args.json else study.render(report), end="")
    except (ValueError, OSError, RuntimeError) as exc:
        print(f"refused: {exc}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
