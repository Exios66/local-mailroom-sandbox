"""Check that every truth label in the gold catalog and the overlay is derived from its document text.

Usage: ``.venv/bin/python data/labels/repair-artifacts/v93-20261128-rc13-source-audit/source_audit.py
<pinned corpus dir>``. Paths are resolved from this file's place in the repository. Read-only.

For each ``near_gold`` record:

- the corpus holds the text for its filename, and that text hashes to the record's ``doc_sha``;
- each evidence span equals ``text[start:end]``;
- the record re-passes the admission gate (``validate_submission``) from its stored value, quotes and
  absence reason alone. A label with no quote (a "routine" urgency, a documented absence) carries
  its reason, which the gate requires instead of a quote.

It also checks that every overlay label equals the catalog record it was exported from.
"""

from __future__ import annotations

import collections
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "src"))

import gold_labels as cli  # noqa: E402  (scripts/gold_labels.py: the corpus loader)

from mailroom_sandbox import gold_labels as gl  # noqa: E402


def check_record(rec: dict, text: str | None, subclass: str | None) -> str | None:
    """Why ``rec`` is not derived from ``text`` (None: it is)."""
    if text is None:
        return "no corpus text"
    if gl.doc_sha(text) != rec.get("doc_sha"):
        return "doc_sha differs"
    spans = rec.get("evidence") or []
    if any(text[s["start"]:s["end"]] != s["text"] for s in spans):
        return "span offsets do not match text"
    entry = {"value": rec.get("value"), "evidence": [s["text"] for s in spans]}
    if rec.get("presence") != "populated" or (not spans and rec.get("absent_reason")):
        entry["absent"] = rec.get("absent_reason") or "not found in full read"
    result = gl.validate_submission({"doc_id": rec["doc_id"], "fields": {rec["field"]: entry}}, text,
                                    rec["doc_class"], rec.get("subclass") or subclass)
    field = result.fields[rec["field"]]
    return None if field.ok else f"gate: {field.reason}"


def main(corpus: Path) -> int:
    rows, texts = cli._load_corpus(corpus)
    by_doc = {r["document_id"]: r for r in rows}
    counts: collections.Counter = collections.Counter()
    problems: list[tuple[str, str, str]] = []
    truth: dict[tuple[str, str], dict] = {}
    for path in sorted((ROOT / "data" / "labels" / "gold").glob("*.jsonl")):
        for rec in gl.read_jsonl(path):
            if rec.get("status") != "near_gold":
                counts["not_truth"] += 1
                continue
            counts["truth"] += 1
            truth[(rec["doc_id"], rec["field"])] = rec
            why = check_record(rec, texts.get(rec.get("filename")),
                               by_doc.get(rec["doc_id"], {}).get("expected_subclass"))
            if why:
                problems.append((rec["doc_id"], rec["field"], why))
            else:
                counts["ok"] += 1
    overlay = mismatched = 0
    for path in sorted((ROOT / "data" / "labels" / "gold-overlay").glob("*.jsonl")):
        for doc in gl.read_jsonl(path):
            for field, label in doc.get("labels", {}).items():
                overlay += 1
                rec = truth.get((doc["doc_id"], field))
                got = [(s.get("start"), s.get("end"), s.get("text")) for s in label.get("evidence") or []]
                want = [(s["start"], s["end"], s["text"]) for s in (rec or {}).get("evidence") or []]
                if rec is None or label.get("value") != rec.get("value") or got != want:
                    mismatched += 1
    print(dict(counts), "problems", len(problems))
    for doc_id, field, why in problems[:25]:
        print(f"  {doc_id}.{field}: {why}")
    print(f"overlay labels {overlay}, not matching a near_gold catalog record: {mismatched}")
    return 1 if problems or mismatched else 0


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    sys.exit(main(Path(sys.argv[1])))
