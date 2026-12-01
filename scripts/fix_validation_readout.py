#!/usr/bin/env python3
"""Pre-registered paired readout of the fix-validation pair (offline; no model call, runs are only read).

Usage:
    python scripts/fix_validation_readout.py [--control fix-validation-0300-off] [--treatment fix-validation-0300-on]
        [--runs-dir DIR] [--out report.json] [--json]

Pairs the two finished arms by document over the gated classes and prints the primary metrics
(correct-archive, review and wrong-archive rates, mean final score), their paired tests, the
Holm-adjusted verdict, judge catches and disturbs, and the SHF-024 sensitivity. Refuses arms that
differ in dataset bytes, text revision, label overlay, exclusion list or scoring hotfixes, or that
read a document outside dev/calibration. Design: docs/design/specs/2026-11-30-fix-validation-design.md.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--control", default="fix-validation-0300-off")
    ap.add_argument("--treatment", default="fix-validation-0300-on")
    ap.add_argument("--runs-dir", type=Path, default=None, help="default: the sandbox run store")
    ap.add_argument("--out", type=Path, default=None, help="also write the JSON report here")
    ap.add_argument("--json", action="store_true", help="print the JSON report instead of markdown")
    args = ap.parse_args(argv)

    from mailroom_sandbox import runtime
    from mailroom_sandbox.job.fix_validation import FixValidationError, readout, render_markdown
    from mailroom_sandbox.job.spec import run_dir

    runtime.activate("ollama", load_env_file=False)  # puts the vendored Dojo on the import path; no model call
    base = args.runs_dir
    control = base / args.control if base else run_dir(args.control)
    treatment = base / args.treatment if base else run_dir(args.treatment)
    try:
        report = readout(control, treatment)
    except (FixValidationError, FileNotFoundError) as exc:
        print(f"refused: {exc}", file=sys.stderr)
        return 2
    if args.out:
        args.out.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps(report, indent=2, sort_keys=True) if args.json else render_markdown(report), end="")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
