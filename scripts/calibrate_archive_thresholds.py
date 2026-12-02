"""Read stored OpenRouter answers and report label-aware threshold evidence without inference."""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from mailroom_sandbox.job.archive_calibration import report
from mailroom_sandbox.paths import repo_root


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run", type=Path, required=True)
    parser.add_argument("--assignments", type=Path, default=repo_root() / "config/splits/runbook-v2/assignments.jsonl")
    parser.add_argument("--registry", type=Path, default=repo_root() / "config/extraction/subclass_schemas.json")
    parser.add_argument("--fields", type=Path, default=repo_root() / "config/extraction/subclass_extraction_fields.json")
    parser.add_argument("--disputed-id", action="append", default=[])
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    try:
        result = report(args.run, args.assignments, args.registry, args.fields,
                        disputed_ids=frozenset(args.disputed_id))
    except (ValueError, KeyError, OSError, TypeError) as error:
        parser.exit(2, f"calibrate_archive_thresholds: {error}\n")
    protected = {path.resolve() for path in args.run.iterdir() if path.is_file()}
    protected |= {path.resolve() for path in (args.assignments, args.registry, args.fields)}
    if args.out.resolve() in protected:
        parser.exit(2, "calibrate_archive_thresholds: output must not overwrite an input\n")
    try:
        with args.out.open("x", encoding="utf-8") as stream:
            json.dump(result, stream, indent=2, sort_keys=True, allow_nan=False)
            stream.write("\n")
    except OSError as error:
        parser.exit(2, f"calibrate_archive_thresholds: cannot create output: {error}\n")
    print(json.dumps({"run_id": result["run_id"], "eligible": result["eligible"],
                      "excluded": result["excluded_heldout_pool"], "runtime_changes": False,
                      "classes": {name: values["threshold_evidence"]["status"]
                                  for name, values in result["classes"].items()}}, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
