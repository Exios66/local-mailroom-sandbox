#!/usr/bin/env python3
"""rb1-cmp1000 reviewer round: a decision model reviews another arm's answers (never its own).

    simulate   offline, no model calls: replay every arm's answers with the opposite decision model's own
               4.4.1 reads as reviewer, at its staging cutoffs and at 4.4.1 cutoffs refit on the 1,000
               documents (out of fold); writes the report, changed-row CSV and figures
    prepare    write the handoff reviewer round's id lists, exclusions and run configs (full and smoke)
               for the paid round, which goes through `sandbox run preflight` / `sandbox run start`

See src/mailroom_sandbox/review_round.py.
"""
from __future__ import annotations

import argparse
import sys

from mailroom_sandbox import review_round as rr


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("command", choices=("simulate", "prepare"))
    args = parser.parse_args(argv)
    if args.command == "simulate":
        for path in rr.write(rr.simulate()):
            print(path.relative_to(rr.cmp.root()))
        return 0
    for source, s in rr.prepare().items():
        print(f"{s['run']}: {s['rows']} documents, reviewer {s['reviewer']}, strata {s['strata']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
