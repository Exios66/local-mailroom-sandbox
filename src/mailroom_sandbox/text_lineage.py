"""Text lineage: label hashes that still name a document after a corpus revision changed its text.

A label records the hash of the text it was read from (``doc_sha256``: 16 hex, ``content_sha256``:
64 hex) and applies only to that text. The Hub branch ``correspondence-headers-v9.3`` changed the
text of the 1,000 Enron correspondence documents in exactly one way: each email's own header lines
now stand above the unchanged v9.3 text (``scripts/build_text_lineage.py`` refuses anything else).
A label read from the v9.3 text is therefore still true of the restored text, and
:func:`same_text` lets its hash match it, so the interim, near-gold and staged overlays apply on
both revisions without re-keying.

The mapping runs one way, from the old text to the new: a label read from the restored text may
rest on a header line the v9.3 text does not have. Evidence character offsets of a label read
from the old text sit :func:`prefix_chars` further on in the new text.

Each table is pinned by sha256 in :data:`LINEAGES`; an edited table raises instead of matching
labels to text they were not read from.
"""
from __future__ import annotations

import functools
import hashlib
import json
from pathlib import Path
from typing import Any

_DIR = Path(__file__).resolve().parent / "lineage"
#: name -> (table file under ``lineage/``, its sha256). ``scripts/build_text_lineage.py`` writes a table.
LINEAGES: dict[str, tuple[str, str]] = {
    "correspondence-headers-v9.3": (
        "correspondence-headers-v9.3.jsonl",
        "85c2cc3ee4164c5cf6bc8d49f586e1a03459c2e4e18a20f9ef87d10704a00d97",
    ),
}


@functools.cache
def _entries() -> dict[str, dict[str, Any]]:
    """``{old hash: entry}`` keyed by both the full and the 16-hex old ``content_sha256``."""
    out: dict[str, dict[str, Any]] = {}
    for name, (file, pinned) in LINEAGES.items():
        raw = (_DIR / file).read_bytes()
        digest = hashlib.sha256(raw).hexdigest()
        if digest != pinned:
            raise RuntimeError(f"text lineage {name}: {file} sha256 {digest[:12]} differs from the pinned "
                               f"{pinned[:12]}; rebuild it with scripts/build_text_lineage.py")
        for line in raw.decode("utf-8").splitlines():
            entry = json.loads(line)
            old = str(entry["from_content_sha256"])
            for key in (old, old[:16]):
                if key in out and out[key] is not entry:
                    raise RuntimeError(f"text lineage {name}: {key} has two successors")
                out[key] = entry
    return out


def successor(label_sha: str | None) -> dict[str, Any] | None:
    """The lineage entry whose old text has ``label_sha`` (16 or 64 hex), or None."""
    return _entries().get(str(label_sha or "")) if label_sha else None


def successor_revisions(revision: str | None) -> frozenset[str]:
    """Hub revisions whose text is ``revision``'s with a lineage applied (labels read there still hold)."""
    if not revision:
        return frozenset()
    return frozenset(str(e["to_revision"]) for e in _entries().values() if e.get("from_revision") == revision)


def same_text(label_sha: str | None, text_sha: str | None) -> bool:
    """True when a label recorded on ``label_sha`` applies to the text whose hash is ``text_sha``.

    Equal hashes match (as before). Otherwise the label's text must be the old side of a lineage
    entry and ``text_sha`` its new side, in the same length (16 or 64 hex).
    """
    if label_sha == text_sha:
        return True
    entry = successor(label_sha)
    if not entry or not text_sha or len(str(label_sha)) != len(text_sha):
        return False
    return str(entry["to_content_sha256"])[: len(text_sha)] == text_sha


def linked(a: str | None, b: str | None) -> bool:
    """True when two label hashes name one document text lineage (either may be the older)."""
    return same_text(a, b) or same_text(b, a)


def prefix_chars(label_sha: str | None, text_sha: str | None) -> int:
    """How far the label's evidence offsets move in the text ``text_sha`` (0 when it is the same text)."""
    if label_sha == text_sha or not same_text(label_sha, text_sha):
        return 0
    entry = successor(label_sha)
    return int(entry["prefix_chars"]) if entry else 0
