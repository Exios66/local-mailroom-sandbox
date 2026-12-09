#!/usr/bin/env python3
"""Export a pinned staged overlay cut's dev-set labels for mailroom-dojo's ``import-staged``.

    .venv/bin/python scripts/export_staged_dev.py --check [--version 9.3.1-rc.19] [--root DIR]
    .venv/bin/python scripts/export_staged_dev.py --out DIR [--version 9.3.1-rc.19] [--root DIR]

Alignment plan step S3 (ADR-0003). The cut is read only after
``mailroom_sandbox.staged_overlay.snapshot`` has checked its ``MANIFEST.json`` against the pin in
``config/staged_overlays.yaml`` and every file the manifest lists against the manifest; the
manifest and the files this script reads are hashed again as they are read. The script never
fetches: pull or import the cut first with ``scripts/pull_staged_overlay.py``. The cache root is
``--root``, else ``$SANDBOX_LABEL_CACHE``, else ``data/cache/mailroom_cache``.

What is exported, from the cut's merged master (``master/*_labels.csv`` for each document's class,
subclass and text hash, ``master/*_label_provenance.csv`` for each cell's value and presence):

- only the documents in the dev set of ``--split-dir`` (default ``config/splits/runbook-v2``), whose
  ``dev.ids`` must be the bytes the split's ``manifest.json`` lists and whose dataset revision
  must be the pin's ``base_tag_commit``;
- the subclass as the cut has it (canonical token), replaced by the reviewed subclass correction
  of ``data/labels/review/subclass_corrections.jsonl`` where SHF-013 would apply one (keyed on the
  Hub subclass; the file must exist and be SHF-013's pinned bytes);
- only the bare-bones fields of that subclass (``config/extraction/core_fields_v1.json``: class
  core, plus the subclass add-on, minus its excludes; a subclass with no entry there gets the
  class core alone, counted);
- a populated cell as ``populated`` and a documented absence as ``schema_documented_absence``; a
  number the Hub holds keeps the Hub's JSON type when the cut's text is that number;
- a cell listed in the cut's ``queues/needs_human.csv`` is exported with a ``disputed`` flag, the
  fixed reason token of its queue entry (never the stager's free text): a populated cell or a
  documented absence keeps its value and presence (a silver candidate, flagged), and a cell the
  cut holds as ``disputed_unresolved`` (no settled value) is exported as ``{"value": null,
  "presence": "disputed_unresolved", "disputed": <token>}``, never as an absence. Flagged cells are
  counted per reason, class and field.
  Unlabeled, unqueued disputed, empty and missing cells are left out and counted.
  An unknown presence word or a ``content_sha256`` that is not 64 lowercase hex is refused.

Writes to ``--out`` (outside the repository; it must not exist or be empty), deterministic bytes:

- ``staged_dev.jsonl``: one row per document, ``{document_id, doc_class, subclass,
  content_sha256, fields: {name: {value, presence[, disputed]}}}`` (row shape ``ROW_SCHEMA``, 2:
  mailroom-dojo's staged importer must accept it);
- ``MANIFEST.json``: the cut's own manifest, byte for byte (its sha256 is the pinned fingerprint);
- ``EXPORT.json``: cut version, pin and source, sandbox commit, split, schema file, correction
  file, needs-human queue and its flagged-cell counts, the row shape version, the rows file's
  sha256 and the cell counts per class, subclass and field.

``--check`` builds the same export in memory and prints only the digest (counts, never values).
Label values are document-derived: never commit an export. No network, no spend.
"""
from __future__ import annotations

import argparse
import collections
import csv
import hashlib
import io
import json
import math
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

# Runs from an uninstalled checkout too: put src/ on the path before importing the package.
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from mailroom_sandbox import core_fields  # noqa: E402
from mailroom_sandbox import scoring_hotfixes as sh  # noqa: E402
from mailroom_sandbox import staged_overlay as so  # noqa: E402
from mailroom_sandbox.experiment_splits import _subclass_token  # noqa: E402
from mailroom_sandbox.paths import logical_path, repo_root  # noqa: E402

DEFAULT_VERSION = "9.3.1-rc.19"
DEFAULT_SPLIT = Path("config/splits/runbook-v2")
SPLIT_SET = "dev"
SPLIT_MANIFEST = "manifest.json"
EXPORT_SCHEMA = "mailroom-sandbox/staged-dev-export/v2"
#: the row shape: 1 was ``{value, presence}``; 2 adds the optional ``disputed`` reason token and the
#: ``disputed_unresolved`` presence (value always null) for a queued cell with no settled value
ROW_SCHEMA = 2
#: the mailroom-dojo layer these rows are read as (``_read_staged`` in mailroom_labels.layers)
DOJO_LAYER = "mailroom-labels/staged/v2"
ROWS_FILE = "staged_dev.jsonl"
CUT_MANIFEST = "MANIFEST.json"
EXPORT_MANIFEST = "EXPORT.json"
#: the stager's queue of cells that still need a person (``stage_label_overlay``)
QUEUE_FILE = "queues/needs_human.csv"
#: the keys of a row, exactly as the dojo staged reader requires them
ROW_KEYS = ("content_sha256", "doc_class", "document_id", "fields", "subclass")
#: cut presence -> mailroom-dojo presence code
PRESENCE = dict(so.PRESENCE)
#: the cut's presence for a cell with no settled value (``stage_label_overlay.DISPUTED``)
DISPUTED = "disputed_unresolved"
#: cut presences without a settled value (any other word is refused); a queued ``disputed_unresolved``
#: cell is exported as a flagged placeholder, an unqueued one and every ``unlabeled`` cell are not
NOT_EXPORTED = ("unlabeled", DISPUTED)
#: outcomes counted per cell (exported ones carry the dojo presence code), then the flag tally
OUTCOMES = ("populated", "schema_documented_absence", DISPUTED, "unlabeled", "disputed_unqueued",
            "populated_empty", "missing", "flagged")
#: the provenance ``votes`` key of the Hub v9.3 label (``stage_label_overlay.HUB``)
HUB_VOTE = "hub_v9.3"
#: the stager's queue reasons (free text that can quote values or ids) -> a fixed token; the
#: reason is matched on its start, anything else counts as ``other``
REASONS = (
    ("disputed_unresolved", "disputed_unresolved"),
    ("assist value differs", "assist_value_differs"),
    ("partly joined", "notice_partly_joined"),
    ("cut-off magnitude not in document text", "magnitude_not_in_text"),
    ("interim audit awaits the owner", "owner_decision_pending"),
    ("the value is the signing date", "signing_date_pending_owner"),
    ("not a whole calendar date", "partial_date"),
    ("governing-law clause names no jurisdiction", "governing_law_unresolved"),
    ("capture is only a corporate suffix", "name_capture"),
    ("every parties element is a defined-term clause", "parties_defined_terms"),
    ("a name reads garbled", "garbled_header_name"),
    ("effective date equals the expiration date", "effective_is_expiration"),
    ("documents with the same text disagree", "same_text_conflict"),
)
_SHA256 = re.compile(r"[0-9a-f]{64}")
_DOC_COLUMNS = ("document_id", "doc_class", "subclass", "content_sha256")
_CELL_COLUMNS = ("document_id", "doc_class", "field", "value", "presence", "votes")
_QUEUE_COLUMNS = ("document_id", "doc_class", "field", "reason")


class ExportError(ValueError):
    """The cut is not the pinned bytes, or the export cannot be built or written safely."""


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _jsonish(value: str) -> Any:
    """A provenance cell's value: JSON lists and objects parsed, anything else kept as written
    (the stager's own rule, ``stage_label_overlay._jsonish``)."""
    if value[:1] in "[{":
        try:
            return json.loads(value)
        except json.JSONDecodeError:
            return value
    return value


def _empty(value: Any) -> bool:
    return value is None or (isinstance(value, (str, list, dict)) and not value)


def _hub_number(cell: dict[str, str], text: str) -> tuple[Any, str | None]:
    """``(value, note)``: the Hub's own number when the cut's text is that number, else ``text``.

    mailroom-dojo's Hub importer keeps a ``gt_fields`` value as its JSON type, so a Hub float stays
    a float there, and its equality check compares canonical JSON (a float never equals its text).
    The Hub holds the same field as a number in some rows and as text in others, so the type comes
    from the cell's own Hub vote, never from the field name.
    """
    try:
        votes = json.loads(cell["votes"] or "{}")
    except json.JSONDecodeError:
        raise ExportError(f"refusing: a {cell['doc_class']}.{cell['field']} cell's votes are not JSON") from None
    hub = votes.get(HUB_VOTE) if isinstance(votes, dict) else None
    if isinstance(hub, bool) or not isinstance(hub, (int, float)) or not math.isfinite(hub):
        return text, None
    if text in (str(hub), json.dumps(hub)):
        return hub, "hub_numbers_typed"
    return text, "hub_number_differs_kept_as_text"


def _reason_token(reason: str) -> str:
    return next((token for prefix, token in REASONS if reason.startswith(prefix)), "other")


_TOKEN_ORDER = {token: i for i, (_prefix, token) in enumerate(REASONS)}


def _flag(tokens: set[str]) -> str:
    """The one ``disputed`` token of a cell queued for one or more reasons: the first in
    ``REASONS`` order (``other`` last), so the flag is deterministic and from the fixed set."""
    return min(tokens, key=lambda t: (_TOKEN_ORDER.get(t, len(REASONS)), t))


def _pinned_bytes(cut: Path, manifest: dict[str, Any], rel: str) -> bytes:
    """``rel``'s bytes, refused unless they are the sha256 the verified manifest lists."""
    entry = (manifest.get("files") or {}).get(rel)
    if not entry:
        raise ExportError(f"{rel} is not listed in the cut's {CUT_MANIFEST}")
    data = (cut / rel).read_bytes()
    if _sha(data) != entry.get("sha256"):
        raise ExportError(f"{rel} changed after the cut was verified (not the sha256 its manifest lists)")
    return data


def _master_file(manifest: dict[str, Any], suffix: str) -> str:
    found = sorted(rel for rel in manifest.get("files") or {}
                   if rel.startswith("master/") and rel.endswith(suffix))
    if len(found) != 1:
        raise ExportError(f"the cut must list exactly one master/*{suffix}, found {len(found)}")
    return found[0]


def _csv_rows(data: bytes, rel: str, columns: tuple[str, ...]) -> list[dict[str, str]]:
    csv.field_size_limit(sys.maxsize)
    reader = csv.DictReader(io.StringIO(data.decode("utf-8"), newline=""))
    missing = set(columns) - set(reader.fieldnames or ())
    if missing:
        raise ExportError(f"{rel} lacks columns {sorted(missing)}")
    return list(reader)


def verified_cut(version: str, root: Path | None) -> tuple[Path, bytes, dict[str, Any], dict[str, Any]]:
    """``(cut dir, MANIFEST.json bytes, manifest, pin)`` once the cut is the pinned bytes."""
    pin = so.pin(version)
    _overlay, sha, problems = so.snapshot(version, root)
    if problems:
        raise ExportError(f"refusing: staged overlay {so._version(version)} is not the pinned cut: {problems[0]}")
    cut = so.cut_dir(version, root)
    raw = (cut / CUT_MANIFEST).read_bytes()
    if _sha(raw) != pin["manifest_sha256"] or sha != pin["manifest_sha256"]:
        raise ExportError(f"refusing: {CUT_MANIFEST} changed after it was verified against its pin")
    return cut, raw, json.loads(raw), pin


def needs_human(cut: Path, manifest: dict[str, Any]) -> tuple[dict[tuple[str, str], set[str]], dict[str, Any]]:
    """``({(document_id, field): reason tokens}, record)`` from the cut's needs-human queue.

    The stager writes ``queues/needs_human.csv`` into every cut and records its row count in the
    manifest's ``queues.needs_human``. The file must be listed and hash-verified like the master
    files, and hold that many rows. The one cut read without it is one whose manifest records zero
    queued cells and lists no queue file (nothing waits for a person).
    """
    recorded = (manifest.get("queues") or {}).get("needs_human")
    if QUEUE_FILE not in (manifest.get("files") or {}):
        if recorded == 0:
            return {}, {"file": None, "built_without_queue": True, "entries": 0}
        raise ExportError(f"refusing: the cut lists no {QUEUE_FILE} (its manifest records "
                          f"{recorded!r} queued cells); its disputed cells cannot be flagged")
    data = _pinned_bytes(cut, manifest, QUEUE_FILE)
    entries = _csv_rows(data, QUEUE_FILE, _QUEUE_COLUMNS)
    if recorded is not None and recorded != len(entries):
        raise ExportError(f"refusing: {QUEUE_FILE} holds {len(entries)} rows, its manifest's "
                          f"queues.needs_human records {recorded}")
    queued: dict[tuple[str, str], set[str]] = collections.defaultdict(set)
    for e in entries:
        queued[(e["document_id"], e["field"])].add(_reason_token(e["reason"]))
    return dict(queued), {"file": QUEUE_FILE, "built_without_queue": False, "sha256": _sha(data),
                        "entries": len(entries), "cells": len(queued)}


def read_split(split_dir: Path, pin: dict[str, Any]) -> tuple[set[str], dict[str, Any]]:
    """The dev ids, once ``dev.ids`` is the file the split's manifest lists and the split was drawn
    from the dataset revision the cut is a delta against (``base_tag_commit``)."""
    ids_path, man_path = split_dir / f"{SPLIT_SET}.ids", split_dir / SPLIT_MANIFEST
    for path in (ids_path, man_path):
        if not path.is_file():
            raise ExportError(f"split file {logical_path(path)} does not exist")
    ids_bytes, man_bytes = ids_path.read_bytes(), man_path.read_bytes()
    man = json.loads(man_bytes)
    listed = (man.get("files") or {}).get(ids_path.name)
    if listed != _sha(ids_bytes):
        raise ExportError(f"refusing: {logical_path(ids_path)} is not the file its split's {SPLIT_MANIFEST} lists")
    revision = (man.get("dataset") or {}).get("revision")
    if revision != pin["base_tag_commit"]:
        raise ExportError(f"refusing: the split's dataset revision {str(revision)[:12]} is not the cut's "
                          f"base_tag_commit {pin['base_tag_commit'][:12]}")
    # read_id_file's rule (``#`` comments, blank lines), applied to the bytes just hashed
    dev = {line.split("#", 1)[0].strip() for line in ids_bytes.decode("utf-8").splitlines()} - {""}
    return dev, {"dir": logical_path(split_dir), "set": SPLIT_SET, "ids_sha256": _sha(ids_bytes),
                 "manifest_sha256": _sha(man_bytes), "dataset_revision": revision}


def _parse_corrections(raw: bytes) -> dict[str, dict[str, Any]]:
    """SHF-013's table from the file's bytes (``scoring_hotfixes.subclass_corrections``' rule)."""
    entries: dict[str, dict[str, Any]] = {}
    for line in raw.decode("utf-8").splitlines():
        if not line.strip():
            continue
        entry = json.loads(line)
        if entry.get("verdict") != "correct":
            continue
        if str(entry["doc_id"]) in entries:
            raise ExportError(f"refusing: {sh.SUBCLASS_CORRECTIONS} corrects one document twice")
        entries[str(entry["doc_id"])] = entry
    return entries


def read_corrections() -> tuple[dict[str, dict[str, Any]], str]:
    """The reviewed corrections and the sha256 of the very bytes parsed (read once)."""
    path = sh.data_path(sh.SUBCLASS_CORRECTIONS)
    if path is None or not path.is_file():
        raise ExportError(f"refusing: {sh.SUBCLASS_CORRECTIONS} is missing, so SHF-013's reviewed "
                          f"subclasses cannot be applied")
    raw = path.read_bytes()
    digest, pinned = _sha(raw), sh._pinned_corrections_sha()
    if pinned is not None and digest != pinned:
        raise ExportError(f"refusing: {sh.SUBCLASS_CORRECTIONS} is not the file SHF-013 pins "
                          f"(sha256 {digest[:12]}, pinned {pinned[:12]})")
    return _parse_corrections(raw), digest


def _corrected(table: dict[str, dict[str, Any]], doc_id: str, cls: str, hub_subclass: str) -> str | None:
    """``scoring_hotfixes.corrected_subclass`` over ``table``: the class and the Hub subclass the
    correction was reviewed against must both match."""
    entry = table.get(doc_id)
    if not entry or str(entry.get("doc_class")) != cls:
        return None
    if _subclass_token(cls, entry.get("hub_subclass")) != _subclass_token(cls, hub_subclass):
        return None
    return str(entry["subclass"])


def _git(*args: str) -> str | None:
    try:
        done = subprocess.run(["git", "-C", str(repo_root()), *args], capture_output=True, text=True, check=True)
    except (OSError, subprocess.CalledProcessError):
        return None
    return done.stdout.strip()


def sandbox_state() -> dict[str, Any]:
    """The sandbox commit the export ran on, and whether its tracked files were unchanged."""
    commit = _git("rev-parse", "HEAD")
    status = _git("status", "--porcelain", "--untracked-files=no")
    return {"commit": commit or "unknown", "tracked_tree_clean": None if status is None else status == ""}


def build(version: str = DEFAULT_VERSION, *, root: Path | None = None, split_dir: Path | None = None,
          core_path: Path | None = None) -> dict[str, Any]:
    """The export in memory: ``rows`` (sorted by document), the cut's manifest bytes, the export
    manifest and the digest counts. Raises :class:`ExportError` on any refusal."""
    split_dir = Path(split_dir or repo_root() / DEFAULT_SPLIT)
    core_path = Path(core_path or core_fields.DEFAULT_OUT)
    cut, cut_raw, manifest, pin = verified_cut(version, root)
    dev, split = read_split(split_dir, pin)
    lists, core_sha = core_fields.read_core_fields(core_path)
    corrections, corrections_sha = read_corrections()

    labels_rel = _master_file(manifest, "_labels.csv")
    prov_rel = _master_file(manifest, "_label_provenance.csv")
    docs: dict[str, dict[str, str]] = {}
    for rec in _csv_rows(_pinned_bytes(cut, manifest, labels_rel), labels_rel, _DOC_COLUMNS):
        if rec["document_id"] in docs:
            raise ExportError(f"{labels_rel}: a document appears twice")
        docs[rec["document_id"]] = rec
    cells: dict[tuple[str, str], dict[str, str]] = {}
    for cell in _csv_rows(_pinned_bytes(cut, manifest, prov_rel), prov_rel, _CELL_COLUMNS):
        key = (cell["document_id"], cell["field"])
        if key in cells:
            raise ExportError(f"{prov_rel}: a document and field appear twice")
        cells[key] = cell
    queued, queue = needs_human(cut, manifest)

    built = _rows(docs, cells, dev, lists, corrections, queued)
    rows = built["rows"]
    body = "".join(json.dumps(r, sort_keys=True, ensure_ascii=False) + "\n" for r in rows).encode("utf-8")
    exported = sum(len(r["fields"]) for r in rows)
    read = [labels_rel, prov_rel] + ([QUEUE_FILE] if queue["file"] else [])
    export = {
        "schema": EXPORT_SCHEMA,
        "for_layer": DOJO_LAYER,
        "row_schema": ROW_SCHEMA,
        "cut": {"version": so._version(version), "manifest_sha256": pin["manifest_sha256"],
                "repo": pin["repo"], "commit": pin["commit"], "path": pin["path"],
                "base_tag_commit": pin["base_tag_commit"], "pins_file": so.PINS_FILE,
                "source": {k: (manifest.get("source") or {}).get(k) for k in ("labels_commit", "builder_commit")},
                "read": read},
        "sandbox": sandbox_state(),
        "split": {**split, "documents": len(dev), "in_cut": len(dev & set(docs)),
                  "missing_from_cut": len(dev - set(docs))},
        "schema_fields": {"file": logical_path(core_path), "schema": lists.get("schema"), "sha256": core_sha,
                          "rule": "class core, plus the subclass add-on, minus its excludes",
                          "class_core_only": built["class_core_only"]},
        "subclass_corrections": {"file": sh.SUBCLASS_CORRECTIONS, "sha256": corrections_sha,
                                 "changed_from_cut": built["corrected"]},
        "needs_human": {**queue, **built["flagged"]},
        "values": built["values"],
        "rows": {"file": ROWS_FILE, "sha256": _sha(body), "bytes": len(body), "documents": len(rows),
                 "cells": exported},
        "excluded": built["excluded"],
        "counts": built["counts"],
    }
    return {"rows": rows, "body": body, "cut_manifest": cut_raw, "export": export}


def _rows(docs: dict[str, dict[str, str]], cells: dict[tuple[str, str], dict[str, str]], dev: set[str],
          lists: dict[str, Any], corrections: dict[str, dict[str, Any]],
          queued: dict[tuple[str, str], set[str]]) -> dict[str, Any]:
    rows: list[dict[str, Any]] = []
    tally: dict[tuple[str, str, str], collections.Counter[str]] = collections.defaultdict(collections.Counter)
    doc_tally: collections.Counter[tuple[str, str]] = collections.Counter()
    excluded = {"non_dev_documents": len(set(docs) - dev), "dev_documents_of_unlisted_class": 0,
                "non_schema_cells": 0}
    values: collections.Counter[str] = collections.Counter()
    core_only: dict[str, collections.Counter[str]] = collections.defaultdict(collections.Counter)
    by_reason: collections.Counter[str] = collections.Counter()
    by_class_field: dict[str, dict[str, collections.Counter[str]]] = collections.defaultdict(
        lambda: collections.defaultdict(collections.Counter))
    flagged_cells = several_reasons = queued_left_out = 0
    bad_sha: collections.Counter[str] = collections.Counter()
    corrected = 0
    by_doc: dict[str, set[str]] = collections.defaultdict(set)
    for doc_id, field in cells:
        by_doc[doc_id].add(field)
    for doc_id in sorted(dev & set(docs)):
        rec = docs[doc_id]
        cls = rec["doc_class"]
        if cls not in lists["classes"]:
            excluded["dev_documents_of_unlisted_class"] += 1
            continue
        if not _SHA256.fullmatch(rec["content_sha256"] or ""):
            bad_sha[cls] += 1
            continue
        cut_sub = _subclass_token(cls, rec["subclass"])
        reviewed = _corrected(corrections, doc_id, cls, rec.get("subclass_hub_v9_3") or rec["subclass"])
        sub = _subclass_token(cls, reviewed) if reviewed else cut_sub
        corrected += bool(reviewed) and sub != cut_sub
        if (sub or None) not in lists["classes"][cls]["subclasses"]:
            core_only[cls][sub or "-"] += 1
        schema = core_fields.core_field_names(lists, cls, sub or None, confident=True)
        excluded["non_schema_cells"] += len(by_doc[doc_id] - schema)
        fields: dict[str, dict[str, Any]] = {}
        for name in sorted(schema):
            cell = cells.get((doc_id, name))
            outcome = cell["presence"] if cell else "missing"
            if cell and outcome not in PRESENCE and outcome not in NOT_EXPORTED:
                raise ExportError(f"refusing: unknown presence word {outcome!r} for {cls}.{name}")
            tokens = queued.get((doc_id, name))
            if outcome == "populated":
                value, note = _hub_number(cell, cell["value"]) if cell["value"] else (cell["value"], None)
                value = _jsonish(value) if isinstance(value, str) else value
                if note:
                    values[note] += 1
                if _empty(value):
                    outcome = "populated_empty"
                else:
                    fields[name] = {"value": value, "presence": PRESENCE[outcome]}
            elif outcome in PRESENCE:
                outcome = PRESENCE[outcome]
                fields[name] = {"value": None, "presence": outcome}
            elif outcome == DISPUTED and tokens:
                # no settled value: a placeholder the consumer can never read as an absence
                fields[name] = {"value": None, "presence": DISPUTED}
            elif outcome == DISPUTED:
                outcome = "disputed_unqueued"
            tally[(cls, sub or "-", name)][outcome] += 1
            if tokens and name in fields:
                flag = _flag(tokens)
                fields[name]["disputed"] = flag
                flagged_cells += 1
                several_reasons += len(tokens) > 1
                by_reason[flag] += 1
                by_class_field[cls][name][flag] += 1
                tally[(cls, sub or "-", name)]["flagged"] += 1
            elif tokens:
                queued_left_out += 1
        doc_tally[(cls, sub or "-")] += 1
        rows.append({"document_id": doc_id, "doc_class": cls, "subclass": sub or None,
                     "content_sha256": rec["content_sha256"], "fields": fields})
    if bad_sha:
        raise ExportError("refusing: dev documents whose content_sha256 is not 64 lowercase hex characters: "
                          + ", ".join(f"{cls} {n}" for cls, n in sorted(bad_sha.items())))
    counts: dict[str, Any] = {}
    for (cls, sub), n in sorted(doc_tally.items()):
        entry = counts.setdefault(cls, {"documents": 0, "subclasses": {}})
        entry["documents"] += n
        entry["subclasses"][sub] = {"documents": n, "fields": {
            f: {o: c[o] for o in OUTCOMES if c[o]} for (k, s, f), c in sorted(tally.items()) if (k, s) == (cls, sub)}}
    return {
        "rows": rows, "counts": counts, "excluded": excluded, "corrected": corrected,
        "values": {k: values[k] for k in ("hub_numbers_typed", "hub_number_differs_kept_as_text")},
        "class_core_only": {"documents": sum(sum(c.values()) for c in core_only.values()),
                            "by_class_subclass": {cls: dict(sorted(c.items())) for cls, c in sorted(core_only.items())}},
        "flagged": {"flagged_cells": flagged_cells, "several_reasons": several_reasons,
                    "queued_left_out": queued_left_out,
                    "outside_export": len(queued) - flagged_cells - queued_left_out,
                    "by_reason": dict(sorted(by_reason.items())),
                    "by_class_field": {cls: {f: dict(sorted(c.items())) for f, c in sorted(fs.items())}
                                       for cls, fs in sorted(by_class_field.items())}},
    }


def digest(export: dict[str, Any]) -> list[str]:
    """Counts only: never a value, a document id or a path outside the repository."""
    cut, split, rows, flagged = export["cut"], export["split"], export["rows"], export["needs_human"]
    total: collections.Counter[str] = collections.Counter()
    table = []
    for cls, entry in export["counts"].items():
        for sub, s in entry["subclasses"].items():
            for field, c in s["fields"].items():
                total.update(c)
                table.append(f"  {cls:<17} {sub:<26} {field:<24} " + " ".join(f"{o}={c[o]}" for o in OUTCOMES if c.get(o)))
    flag_table = [f"  {cls:<17} {field:<24} " + " ".join(f"{r}={n}" for r, n in reasons.items())
                  for cls, fields in flagged["by_class_field"].items() for field, reasons in fields.items()]
    core_only = export["schema_fields"]["class_core_only"]
    lines = [
        f"cut {cut['version']} manifest {cut['manifest_sha256'][:12]} matches its pin in {cut['pins_file']}",
        f"split {split['dir']} {split['set']}: {split['documents']} documents, {split['in_cut']} in the cut, "
        f"{split['missing_from_cut']} missing from it; dataset revision {str(split['dataset_revision'])[:12]} "
        f"is the cut's base",
        f"rows (row_schema {export['row_schema']}): {rows['documents']} documents, {rows['cells']} cells "
        f"(populated {total['populated']}, documented absence {total['schema_documented_absence']}, "
        f"disputed placeholder {total[DISPUTED]}); "
        f"not exported: unlabeled {total['unlabeled']}, disputed but not queued {total['disputed_unqueued']}, "
        f"populated but empty {total['populated_empty']}, missing {total['missing']}",
        f"flagged disputed (needs-human queue): {flagged['flagged_cells']} cells; "
        + (" ".join(f"{r}={n}" for r, n in flagged["by_reason"].items()) or "none")
        + f"; {flagged.get('several_reasons', 0)} with several reasons"
        + f"; {flagged.get('queued_left_out', 0)} queued cells left out (unlabeled, empty or missing)"
        + f"; {flagged.get('outside_export', 0)} queued cells outside the export"
        + ("; the cut was built with nothing queued" if flagged.get("built_without_queue") else ""),
        f"excluded: {export['excluded']['non_dev_documents']} non-dev documents, "
        f"{export['excluded']['non_schema_cells']} dev cells outside the schema, "
        f"{export['excluded']['dev_documents_of_unlisted_class']} dev documents of a class with no schema",
        f"class core only (subclass has no add-on list): {core_only['documents']} documents",
        f"Hub numbers kept as numbers: {export['values']['hub_numbers_typed']}; "
        f"differing from a Hub number, kept as text: {export['values']['hub_number_differs_kept_as_text']}",
        f"subclass corrections changing the cut's subclass: {export['subclass_corrections']['changed_from_cut']}",
        f"rows sha256 {rows['sha256'][:12]}; sandbox {str(export['sandbox']['commit'])[:12]}",
        "cells per class, subclass and field:",
        *table,
        "flagged cells per class, field and reason:",
        *flag_table,
    ]
    return lines


def _redact(message: str, root: Path | None) -> str:
    """``message`` with no absolute path: the cache root as ``<cache root>``, the repository as a
    relative path, and any other absolute path as ``<path>``."""
    roots = []
    for base, label in ((root, "<cache root>"), (os.environ.get(so.ENV_ROOT), "<cache root>"),
                        (so.cache_root(), "<cache root>"), (repo_root(), ".")):
        if base:
            for spelling in {str(Path(base)), str(Path(base).resolve())}:
                roots.append((spelling, label))
    for spelling, label in sorted(roots, key=lambda r: -len(r[0])):
        message = message.replace(spelling + os.sep, "" if label == "." else label + "/")
        message = message.replace(spelling, label)
    return re.sub(r"(?<![\w.<>-])/[^\s'\":,;()]+", "<path>", message)


def write(result: dict[str, Any], out: Path) -> Path:
    """Write the export to ``out`` (new or empty, outside the repository); return it."""
    out = Path(out)
    resolved = out.resolve()
    if resolved == repo_root().resolve() or repo_root().resolve() in resolved.parents:
        raise ExportError("--out must be outside the repository: label values are document-derived "
                          "and are never committed here")
    if out.exists() and (not out.is_dir() or any(out.iterdir())):
        raise ExportError(f"--out {logical_path(out)} exists and is not an empty directory")
    out.parent.mkdir(parents=True, exist_ok=True)
    # Written beside its final place and renamed only when complete, so a failure leaves no half export.
    stage = Path(tempfile.mkdtemp(dir=out.parent, prefix=f".{out.name}."))
    try:
        (stage / ROWS_FILE).write_bytes(result["body"])
        (stage / CUT_MANIFEST).write_bytes(result["cut_manifest"])
        (stage / EXPORT_MANIFEST).write_text(json.dumps(result["export"], indent=2, sort_keys=True) + "\n",
                                             encoding="utf-8")
        if out.exists():
            out.rmdir()
        stage.rename(out)
    except BaseException:
        shutil.rmtree(stage, ignore_errors=True)
        raise
    return out


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--version", default=DEFAULT_VERSION, help=f"a version pinned in {so.PINS_FILE} "
                    f"(default {DEFAULT_VERSION})")
    ap.add_argument("--root", type=Path, default=None, help="label cache root (default: $SANDBOX_LABEL_CACHE)")
    ap.add_argument("--split-dir", type=Path, default=None, help=f"frozen split (default {DEFAULT_SPLIT})")
    ap.add_argument("--core-fields", type=Path, default=None,
                    help="bare-bones field lists (default config/extraction/core_fields_v1.json)")
    mode = ap.add_mutually_exclusive_group(required=True)
    mode.add_argument("--out", type=Path, help="new or empty directory outside the repository")
    mode.add_argument("--check", action="store_true", help="print the digest only; write nothing")
    args = ap.parse_args(argv)
    try:
        result = build(args.version, root=args.root, split_dir=args.split_dir, core_path=args.core_fields)
        print("\n".join(digest(result["export"])))
        if args.out is not None:
            write(result, args.out)
            print(f"ok: wrote {ROWS_FILE}, {CUT_MANIFEST} and {EXPORT_MANIFEST} to {logical_path(args.out)}")
    except (ExportError, so.StagedOverlayError, OSError, ValueError) as exc:
        print(f"error: {_redact(str(exc), args.root)}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
