#!/usr/bin/env python3
"""Export a pinned staged overlay cut's dev-set labels for mailroom-dojo's ``import-staged``.

    python scripts/export_staged_dev.py --check [--version 9.3.1-rc.19] [--root DIR]
    python scripts/export_staged_dev.py --out DIR [--version 9.3.1-rc.19] [--root DIR]

Alignment plan step S3 (ADR-0003). The cut is read only after
``mailroom_sandbox.staged_overlay.snapshot`` has checked its ``MANIFEST.json`` against the pin in
``config/staged_overlays.yaml`` and every file the manifest lists against the manifest; the files
this script reads are hashed again as they are read. The script never fetches: pull or import the
cut first with ``scripts/pull_staged_overlay.py``. The cache root is ``--root``, else
``$SANDBOX_LABEL_CACHE``, else ``data/cache/mailroom_cache``.

What is exported, from the cut's merged master (``master/*_labels.csv`` for each document's class,
subclass and text hash, ``master/*_label_provenance.csv`` for each cell's value and presence):

- only the documents in the dev set of ``--split-dir`` (default ``config/splits/runbook-v2``);
- the subclass as the cut has it (canonical token), replaced by the reviewed subclass correction
  of ``data/labels/review/subclass_corrections.jsonl`` where SHF-013 would apply one;
- only the bare-bones fields of that subclass (``config/extraction/core_fields_v1.json``: class
  core, plus the subclass add-on, minus its excludes);
- a populated cell as ``populated`` and a documented absence as ``schema_documented_absence``.
  Unlabeled, disputed and missing cells are left out and counted.

Writes to ``--out`` (outside the repository; it must not exist or be empty), deterministic bytes:

- ``staged_dev.jsonl``: one row per document, ``{document_id, doc_class, subclass,
  content_sha256, fields: {name: {value, presence}}}``, the row mailroom-dojo's staged layer reads;
- ``MANIFEST.json``: the cut's own manifest, byte for byte (its sha256 is the pinned fingerprint);
- ``EXPORT.json``: cut version, pin and source, sandbox commit, split, schema file, correction
  file, the rows file's sha256 and the cell counts per class, subclass and field.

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
from mailroom_sandbox.experiment_splits import _subclass_token, read_id_file  # noqa: E402
from mailroom_sandbox.paths import logical_path, repo_root  # noqa: E402

DEFAULT_VERSION = "9.3.1-rc.19"
DEFAULT_SPLIT = Path("config/splits/runbook-v2")
SPLIT_SET = "dev"
EXPORT_SCHEMA = "mailroom-sandbox/staged-dev-export/v1"
#: the mailroom-dojo layer these rows are read as (``_read_staged`` in mailroom_labels.layers)
DOJO_LAYER = "mailroom-labels/staged/v1"
ROWS_FILE = "staged_dev.jsonl"
CUT_MANIFEST = "MANIFEST.json"
EXPORT_MANIFEST = "EXPORT.json"
#: the keys of a row, exactly as the dojo staged reader requires them
ROW_KEYS = ("content_sha256", "doc_class", "document_id", "fields", "subclass")
#: cut presence -> mailroom-dojo presence code; any other cut presence is not exported
PRESENCE = dict(so.PRESENCE)
#: outcomes counted per cell (exported ones carry the dojo presence code)
OUTCOMES = ("populated", "schema_documented_absence", "unlabeled", "disputed_unresolved",
            "populated_empty", "missing")
_HASH = re.compile(r"[0-9a-f]{16,64}")
_DOC_COLUMNS = ("document_id", "doc_class", "subclass", "content_sha256")
_CELL_COLUMNS = ("document_id", "doc_class", "field", "value", "presence")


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


def _corrections_sha() -> str | None:
    path = sh.data_path(sh.SUBCLASS_CORRECTIONS)
    return _sha(path.read_bytes()) if path is not None else None


def build(version: str = DEFAULT_VERSION, *, root: Path | None = None, split_dir: Path | None = None,
          core_path: Path | None = None) -> dict[str, Any]:
    """The export in memory: ``rows`` (sorted by document), the cut's manifest bytes, the export
    manifest and the digest counts. Raises :class:`ExportError` on any refusal."""
    split_dir = Path(split_dir or repo_root() / DEFAULT_SPLIT)
    core_path = Path(core_path or core_fields.DEFAULT_OUT)
    cut, cut_raw, manifest, pin = verified_cut(version, root)
    ids_path = split_dir / f"{SPLIT_SET}.ids"
    if not ids_path.is_file():
        raise ExportError(f"split set {logical_path(ids_path)} does not exist")
    ids_bytes = ids_path.read_bytes()
    dev = read_id_file(ids_path, required=True)
    lists, core_sha = core_fields.read_core_fields(core_path)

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

    try:
        corrections_sha = _corrections_sha()
        rows, counts, excluded, corrected = _rows(docs, cells, dev, lists)
    except RuntimeError as exc:  # SHF-013's corrections file is not the one its fingerprint pins
        raise ExportError(f"refusing: {exc}") from exc
    body = "".join(json.dumps(r, sort_keys=True, ensure_ascii=False) + "\n" for r in rows).encode("utf-8")
    exported = sum(len(r["fields"]) for r in rows)
    export = {
        "schema": EXPORT_SCHEMA,
        "for_layer": DOJO_LAYER,
        "cut": {"version": so._version(version), "manifest_sha256": pin["manifest_sha256"],
                "repo": pin["repo"], "commit": pin["commit"], "path": pin["path"],
                "base_tag_commit": pin["base_tag_commit"], "pins_file": so.PINS_FILE,
                "source": {k: (manifest.get("source") or {}).get(k) for k in ("labels_commit", "builder_commit")},
                "read": [labels_rel, prov_rel]},
        "sandbox": sandbox_state(),
        "split": {"dir": logical_path(split_dir), "set": SPLIT_SET, "ids_sha256": _sha(ids_bytes),
                  "documents": len(dev), "in_cut": len(dev & set(docs)),
                  "missing_from_cut": len(dev - set(docs))},
        "schema_fields": {"file": logical_path(core_path), "schema": lists.get("schema"), "sha256": core_sha,
                          "rule": "class core, plus the subclass add-on, minus its excludes"},
        "subclass_corrections": {"file": sh.SUBCLASS_CORRECTIONS, "sha256": corrections_sha,
                                 "changed_from_cut": corrected},
        "rows": {"file": ROWS_FILE, "sha256": _sha(body), "bytes": len(body), "documents": len(rows),
                 "cells": exported},
        "excluded": excluded,
        "counts": counts,
    }
    return {"rows": rows, "body": body, "cut_manifest": cut_raw, "export": export}


def _rows(docs: dict[str, dict[str, str]], cells: dict[tuple[str, str], dict[str, str]], dev: set[str],
          lists: dict[str, Any]) -> tuple[list[dict[str, Any]], dict[str, Any], dict[str, int], int]:
    rows: list[dict[str, Any]] = []
    tally: dict[tuple[str, str, str], collections.Counter[str]] = collections.defaultdict(collections.Counter)
    doc_tally: collections.Counter[tuple[str, str]] = collections.Counter()
    excluded = {"non_dev_documents": len(set(docs) - dev), "dev_documents_of_unlisted_class": 0,
                "non_schema_cells": 0}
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
        cut_sub = _subclass_token(cls, rec["subclass"])
        reviewed = sh.corrected_subclass(doc_id, cls, rec.get("subclass_hub_v9_3") or rec["subclass"])
        sub = _subclass_token(cls, reviewed) if reviewed else cut_sub
        corrected += bool(reviewed) and sub != cut_sub
        schema = core_fields.core_field_names(lists, cls, sub or None, confident=True)
        excluded["non_schema_cells"] += len(by_doc[doc_id] - schema)
        fields: dict[str, dict[str, Any]] = {}
        for name in sorted(schema):
            cell = cells.get((doc_id, name))
            outcome = cell["presence"] if cell else "missing"
            if outcome == "populated":
                value = _jsonish(cell["value"])
                if _empty(value):
                    outcome = "populated_empty"
                else:
                    fields[name] = {"value": value, "presence": PRESENCE[outcome]}
            elif outcome in PRESENCE:
                outcome = PRESENCE[outcome]
                fields[name] = {"value": None, "presence": outcome}
            tally[(cls, sub or "-", name)][outcome if outcome in OUTCOMES else "unlabeled"] += 1
        doc_tally[(cls, sub or "-")] += 1
        sha = rec["content_sha256"]
        rows.append({"document_id": doc_id, "doc_class": cls, "subclass": sub or None,
                     "content_sha256": sha if _HASH.fullmatch(sha or "") else None, "fields": fields})
    counts: dict[str, Any] = {}
    for (cls, sub), n in sorted(doc_tally.items()):
        entry = counts.setdefault(cls, {"documents": 0, "subclasses": {}})
        entry["documents"] += n
        entry["subclasses"][sub] = {"documents": n, "fields": {
            f: {o: c[o] for o in OUTCOMES if c[o]} for (k, s, f), c in sorted(tally.items()) if (k, s) == (cls, sub)}}
    return rows, counts, excluded, corrected


def digest(export: dict[str, Any]) -> list[str]:
    """Counts only: never a value, a document id or a path outside the repository."""
    cut, split, rows = export["cut"], export["split"], export["rows"]
    total: collections.Counter[str] = collections.Counter()
    table = []
    for cls, entry in export["counts"].items():
        for sub, s in entry["subclasses"].items():
            for field, c in s["fields"].items():
                total.update(c)
                table.append(f"  {cls:<17} {sub:<26} {field:<24} " + " ".join(f"{o}={c[o]}" for o in OUTCOMES if c.get(o)))
    lines = [
        f"cut {cut['version']} manifest {cut['manifest_sha256'][:12]} matches its pin in {cut['pins_file']}",
        f"split {split['dir']} {split['set']}: {split['documents']} documents, {split['in_cut']} in the cut, "
        f"{split['missing_from_cut']} missing from it",
        f"rows: {rows['documents']} documents, {rows['cells']} cells "
        f"(populated {total['populated']}, documented absence {total['schema_documented_absence']}); "
        f"not exported: unlabeled {total['unlabeled']}, disputed {total['disputed_unresolved']}, "
        f"populated but empty {total['populated_empty']}, missing {total['missing']}",
        f"excluded: {export['excluded']['non_dev_documents']} non-dev documents, "
        f"{export['excluded']['non_schema_cells']} dev cells outside the schema, "
        f"{export['excluded']['dev_documents_of_unlisted_class']} dev documents of a class with no schema",
        f"subclass corrections changing the cut's subclass: {export['subclass_corrections']['changed_from_cut']}",
        f"rows sha256 {rows['sha256'][:12]}; sandbox {str(export['sandbox']['commit'])[:12]}",
        "cells per class, subclass and field:",
        *table,
    ]
    return lines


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
        print(f"error: {exc}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
