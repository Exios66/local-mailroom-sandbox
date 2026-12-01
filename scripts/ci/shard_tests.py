"""Print one CI shard's share of the test files, one path per line.

Azure Pipelines has no timing-based test splitter like ``circleci tests split``,
so the ``test`` job's ``parallel: 8`` strategy calls this script with the
predefined ``System.JobPositionInPhase`` (1-based) and ``System.TotalJobsInPhase``.

Every ``tests/test_*.py`` file goes to exactly one shard, so the union of the
shards is the whole suite and no file is split between shards (``--dist
loadfile`` relies on that). Files are assigned greedily, largest first, to the
shard with the smallest byte total: file size stands in for run time. The
assignment depends only on the file names and sizes, so every shard computes
the same partition. Exit 1 when the requested shard would be empty (pytest
given no paths would run the whole suite).

    python scripts/ci/shard_tests.py --shard 3 --total 8
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PATTERN = "test_*.py"


def list_test_files(root: Path = ROOT) -> list[str]:
    """Every top-level test module, as sorted repo-relative POSIX paths."""
    return sorted(p.relative_to(root).as_posix() for p in (root / "tests").glob(PATTERN) if p.is_file())


def partition(files: list[str], total: int, root: Path = ROOT) -> list[list[str]]:
    """Split ``files`` into ``total`` disjoint shards balanced by byte size."""
    if total < 1:
        raise ValueError("total must be at least 1")
    sizes = {f: (root / f).stat().st_size for f in files}
    shards: list[list[str]] = [[] for _ in range(total)]
    loads = [0] * total
    for f in sorted(files, key=lambda name: (-sizes[name], name)):
        i = min(range(total), key=lambda k: (loads[k], k))
        shards[i].append(f)
        loads[i] += sizes[f]
    return [sorted(s) for s in shards]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--shard", type=int, required=True, help="1-based shard index")
    parser.add_argument("--total", type=int, required=True, help="number of shards")
    args = parser.parse_args(argv)
    if not 1 <= args.shard <= args.total:
        parser.error("--shard must be between 1 and --total")
    share = partition(list_test_files(), args.total)[args.shard - 1]
    if not share:
        print(f"error: shard {args.shard}/{args.total} has no test files", file=sys.stderr)
        return 1
    print("\n".join(share))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
