"""Build a text-lineage table: which label hashes still name a document after a revision changed its text.

A corpus revision that only puts new text in front of a document's old text (the
``correspondence-headers-v9.3`` branch puts each email's header lines above the v9.3 text) leaves
every label read from the old text true of the new one. This script compares the
``ground_truth_hardened.jsonl`` of the two revisions and writes one line per changed document:
its old and new ``content_sha256`` and the length and sha256 of the added prefix. It refuses a
change that is not a pure prefix, a row set or ``document_id`` change, and any other column that
moved. ``mailroom_sandbox.text_lineage`` reads the table.

  python scripts/build_text_lineage.py --old <v9.3 gt.jsonl> --new <restored gt.jsonl> \\
      --from-revision ff4ca546... --to-revision cb1e8c98... \\
      --out src/mailroom_sandbox/lineage/correspondence-headers-v9.3.jsonl

Then update the table's sha256 in ``text_lineage.LINEAGES``.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path
from typing import Any

#: columns a prefix-only text change is allowed to move (the text and what is computed from it)
DERIVED = frozenset({"doc_text", "content_sha256", "normalized_text_sha256"})
#: ``gt_fields`` keys computed from the text length
DERIVED_GT = frozenset({"token_estimate", "context_window_band"})


def _sha(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _rows(path: Path) -> dict[str, dict[str, Any]]:
    out: dict[str, dict[str, Any]] = {}
    with path.open(encoding="utf-8") as fh:
        for line in fh:
            if line.strip():
                row = json.loads(line)
                if row["document_id"] in out:
                    raise SystemExit(f"{path}: duplicate document_id {row['document_id']}")
                out[row["document_id"]] = row
    return out


def lineage(old: dict[str, dict[str, Any]], new: dict[str, dict[str, Any]], *,
            from_revision: str, to_revision: str) -> list[dict[str, Any]]:
    """One entry per document whose text changed; raises ``SystemExit`` on any other change."""
    if set(old) != set(new):
        raise SystemExit(f"row sets differ: {len(set(old) ^ set(new))} document_ids")
    out = []
    for doc_id in sorted(old):
        a, b = old[doc_id], new[doc_id]
        moved = sorted(k for k in set(a) | set(b) if k not in DERIVED and k != "gt_fields" and a.get(k) != b.get(k))
        ga, gb = a.get("gt_fields") or {}, b.get("gt_fields") or {}
        moved += sorted(f"gt_fields.{k}" for k in set(ga) | set(gb) if k not in DERIVED_GT and ga.get(k) != gb.get(k))
        if moved:
            raise SystemExit(f"{doc_id}: {', '.join(moved)} changed; not a text-only revision")
        old_text, new_text = str(a["doc_text"]), str(b["doc_text"])
        if old_text == new_text:
            continue
        if not new_text.endswith(old_text) or not old_text:
            raise SystemExit(f"{doc_id}: the new text does not end with the old text")
        for row, text in ((a, old_text), (b, new_text)):
            if row.get("content_sha256") != _sha(text):
                raise SystemExit(f"{doc_id}: content_sha256 does not match its doc_text")
        prefix = new_text[: len(new_text) - len(old_text)]
        out.append({"document_id": doc_id, "from_revision": from_revision, "to_revision": to_revision,
                    "from_content_sha256": a["content_sha256"], "to_content_sha256": b["content_sha256"],
                    "prefix_chars": len(prefix), "prefix_sha256": _sha(prefix)})
    return out


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--old", type=Path, required=True, help="ground_truth_hardened.jsonl at --from-revision")
    ap.add_argument("--new", type=Path, required=True, help="ground_truth_hardened.jsonl at --to-revision")
    ap.add_argument("--from-revision", required=True)
    ap.add_argument("--to-revision", required=True)
    ap.add_argument("--out", type=Path, required=True)
    args = ap.parse_args(argv)
    entries = lineage(_rows(args.old), _rows(args.new), from_revision=args.from_revision,
                      to_revision=args.to_revision)
    body = "".join(json.dumps(e, sort_keys=True) + "\n" for e in entries)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(body, encoding="utf-8")
    print(f"{len(entries)} documents; sha256 {_sha(body)}  {args.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
