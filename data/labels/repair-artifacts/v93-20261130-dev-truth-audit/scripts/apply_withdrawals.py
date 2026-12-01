"""Withdraw reviewed-and-rejected single-pass labels from the gold catalog.

``scripts/gold_labels.py review`` takes only accept and correct lines, so a reject is applied
here, the way the rc.13 pre-promotion audit did: each record leaves ``data/labels/gold/`` through
``gold_labels.apply_review`` and becomes a ``review_rejected`` row in the supplementary store,
which is the shape ``build`` gives a rejected record. Both manifests get new file hashes and
counts, the withdrawal file joins ``sources.review``, and the gold manifest lists the cells under
``withdrawals``. Both stores must pass ``verify_catalog`` before and after, or nothing is written.

    .venv/bin/python data/labels/repair-artifacts/v93-20261130-dev-truth-audit/scripts/apply_withdrawals.py \
        data/labels/repair-artifacts/v93-20261130-dev-truth-audit/submissions/devq-contract-candidate-withdrawals.jsonl
"""
from __future__ import annotations

import collections
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[5]
sys.path.insert(0, str(ROOT / "src"))

from mailroom_sandbox import gold_labels as gl  # noqa: E402

ARCHIVE = Path(__file__).resolve().parents[1]


def _counts(data: dict[str, list[dict]]) -> dict:
    out: dict = {}
    for cls, recs in data.items():
        c: dict = collections.defaultdict(collections.Counter)
        for r in recs:
            c[r.get("field", "-")][r.get("status") or r.get("kind")] += 1
        out[cls] = {f: dict(v) for f, v in sorted(c.items())}
    return out


def main(path: str) -> int:
    gold, supp = gl.gold_dir(ROOT), gl.supplementary_dir(ROOT)
    before = gl.verify_catalog(gold) + gl.verify_catalog(supp)
    if before:
        print("refused: a store fails its check\n  " + "\n  ".join(before), file=sys.stderr)
        return 1
    lines = [json.loads(line) for line in Path(path).read_text(encoding="utf-8").splitlines() if line.strip()]
    gman = json.loads((gold / "MANIFEST.json").read_text(encoding="utf-8"))
    sman = json.loads((supp / "MANIFEST.json").read_text(encoding="utf-8"))
    gdata = {Path(n).stem: gl.read_jsonl(gold / n) for n in sorted(gman["files"])}
    sdata = {Path(n).stem: gl.read_jsonl(supp / n) for n in sorted(sman["files"])}
    withdrawn: list[dict] = []
    for line in lines:
        if line.get("verdict") != "reject":
            print(f"refused: {line.get('doc_id')}.{line.get('field')} is not a reject line", file=sys.stderr)
            return 1
        hits = [(cls, i) for cls, recs in gdata.items() for i, r in enumerate(recs)
                if r["doc_id"] == line["doc_id"] and r["field"] == line["field"]]
        if len(hits) != 1:
            print(f"refused: {line['doc_id']}.{line['field']} has {len(hits)} catalog records", file=sys.stderr)
            return 1
        cls, i = hits[0]
        rec = gdata[cls][i]
        if rec.get("review"):
            print(f"refused: {line['doc_id']}.{line['field']} already carries a review", file=sys.stderr)
            return 1
        withdrawn.append(rec)
        sdata[cls].append({"kind": "review_rejected", **gl.apply_review(rec, line)})
        del gdata[cls][i]
    now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    name = Path(path).name
    for directory, man, data in ((gold, gman, gdata), (supp, sman, sdata)):
        man["files"] = {f"{cls}.jsonl": gl.write_jsonl(directory / f"{cls}.jsonl", recs) for cls, recs in data.items()}
        man["counts"] = _counts(data)
        man["sources"]["review"] = sorted({*man["sources"].get("review", []), name})
        man["reviewed_at"] = now
    gman.setdefault("withdrawals", []).append({
        "archive": str(ARCHIVE.relative_to(ROOT)),
        "cells": sorted(f"{r['doc_id']}.{r['field']}" for r in withdrawn),
        "reason": "dev truth audit: single-pass label not clean truth (review reject)",
        "review": name,
        "scope": f"{len(withdrawn)} contract cells that held an unreviewed single-pass label",
        "withdrawn_at": now,
    })
    for directory, man in ((gold, gman), (supp, sman)):
        (directory / "MANIFEST.json").write_text(json.dumps(man, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    gl.write_jsonl(ARCHIVE / "withdrawn-gold-contract.jsonl", withdrawn)
    after = gl.verify_catalog(gold) + gl.verify_catalog(supp)
    if after:
        print("the stores fail their check after the withdrawal; restore them with git\n  " + "\n  ".join(after),
              file=sys.stderr)
        return 1
    print(f"withdrew {len(withdrawn)} labels; gold MANIFEST sha256 {gl.manifest_sha(gold)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1]))
