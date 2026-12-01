#!/usr/bin/env python3
"""Root-cause the parked and misarchived documents of finished pipeline runs from the judge's requests.

Usage: park_diagnosis.py RUN [RUN ...] [--out FILE] [--figures DIR] [--json]

RUN is a run id under data/runtime/runs or a run directory (a ``sandbox rescore --out`` directory
works, so runs can be diagnosed under the current scorer). Prints the root-cause counts per run and
pooled, the judge's request precision per class, and the fields it misses most. ``--out`` writes one
JSON line per diagnosed document, and ``--figures`` writes the pooled figures and their CSV. Offline;
no model call.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from mailroom_sandbox import park_diagnosis as pd  # noqa: E402
from mailroom_sandbox import park_diagnosis_figures as pf  # noqa: E402
from mailroom_sandbox.paths import repo_root  # noqa: E402


def _run_dir(run: str) -> Path:
    path = Path(run)
    return path if path.is_dir() else repo_root() / "data" / "runtime" / "runs" / run


def _jsonl(path: Path) -> list[dict[str, Any]]:
    if not path.is_file():
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def load(run: str) -> tuple[list[dict[str, Any]], dict[str, dict[str, Any]]]:
    """A run's last item per document and its dataset rows by id."""
    d = _run_dir(run)
    items = {str(i.get("item_id")): i for i in _jsonl(d / "items.jsonl")}
    rows = {str(r.get("id")): r for r in _jsonl(d / "dataset.jsonl")}
    return list(items.values()), rows


def _print(name: str, s: dict[str, Any]) -> None:
    print(f"\n== {name}: {s['parks']} parks ({s['avoidable_parks']} avoidable), {s['misarchives']} misarchives")
    for code, n in s["by_root"].items():
        print(f"  {n:4d}  {code} {pd.ROOTS[code]}")
    for cls, parts in s["judge_requests"].items():
        print(f"  judge requests {cls:18} wrong {parts.get('asked_true', 0):3d}  right {parts.get('asked_false', 0):3d}"
              f"  unscored {parts.get('asked_unscored', 0):3d}")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("runs", nargs="+")
    ap.add_argument("--out", type=Path, help="write one JSON line per diagnosed document")
    ap.add_argument("--figures", type=Path, metavar="DIR", help="write the pooled figures and CSV here")
    ap.add_argument("--json", action="store_true", help="print the summaries as JSON")
    args = ap.parse_args(argv)
    summaries, lines = [], []
    for run in args.runs:
        items, rows = load(run)
        diagnosed = pd.diagnose(items, rows)
        name = _run_dir(run).name
        lines.extend(json.dumps({"run": name, **d}, default=str) for d in diagnosed)
        summaries.append((name, pd.summarize(diagnosed)))
    pooled = pf.pooled([s for _, s in summaries])
    if args.json:
        print(json.dumps({"runs": dict(summaries), "pooled": pooled}, indent=2, default=str))
    else:
        for name, s in summaries:
            _print(name, s)
        if len(summaries) > 1:
            _print("pooled", pooled)
        print("\n== fields below 0.9 most often (judge named / missed)")
        for r in pf.missed_rows(pooled, top=15):
            print(f"  {r['class']:18} {r['field']:28} named {r.get('asked_true', 0):3d}  missed {r.get('missed', 0):3d}")
    if args.out:
        args.out.write_text("\n".join(lines) + ("\n" if lines else ""), encoding="utf-8")
    if args.figures:
        args.figures.mkdir(parents=True, exist_ok=True)
        names = [n for n, _ in summaries]
        prefix = os.path.commonprefix(names)
        rest = ", ".join(n[len(prefix):] for n in names)
        source = f"Runs {prefix}{{{rest}}}" if len(names) > 1 else f"Run {names[0]}"
        for suffix, content in pf.build(pooled, source=source).items():
            (args.figures / f"park-diagnosis.{suffix}").write_text(content, encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
