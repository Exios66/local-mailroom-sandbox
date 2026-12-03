"""scripts/export_staged_dev.py: the pinned cut's dev-set bare-bones labels for mailroom-dojo (plan S3)."""
from __future__ import annotations

import csv
import hashlib
import importlib.util
import io
import json
import re
from pathlib import Path

import pytest

from mailroom_sandbox import scoring_hotfixes as sh
from mailroom_sandbox import staged_overlay as so

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "export_staged_dev.py"
VERSION = "9.3.1-rc.19"
BASE = "f" * 40
CUT = f"v9.3.0/pre-release/v{VERSION}"
NAME = f"mailroom_dataset_v{VERSION}"
SHA_A, SHA_B, SHA_C, SHA_D = ("a" * 64, "b" * 64, "c" * 64, "d" * 64)
#: synthetic marker values: none of them may reach the digest
SECRET = "Synthetic Party Alpha"

DOCS = [  # document_id, doc_class, subclass (as the cut has it), Hub subclass, content_sha256
    ("DOC-A", "contract", "License_Agreements", "License_Agreements", SHA_A),
    ("DOC-B", "corporate_record", "board_resolution", "board_resolution", SHA_B),
    ("DOC-C", "contract", "Service", "Service", SHA_C),          # not in dev
    ("DOC-D", "corporate_record", "subsidiary_list", "subsidiary_list", SHA_D),
]
CELLS = [  # document_id, doc_class, field, value, presence
    ("DOC-A", "contract", "agreement_date", "2001-02-03", "populated"),
    ("DOC-A", "contract", "parties", json.dumps([SECRET, "Synthetic Party Beta"]), "populated"),
    ("DOC-A", "contract", "signatories", "", "documented_absence"),
    ("DOC-A", "contract", "document_name", "", "unlabeled"),
    ("DOC-A", "contract", "governing_law", "Synthetic State", "populated"),   # outside the schema
    ("DOC-B", "corporate_record", "entity_name", "Synthetic Corp", "populated"),
    ("DOC-B", "corporate_record", "effective_date", "", "disputed_unresolved"),
    ("DOC-B", "corporate_record", "jurisdiction", "Synthetic State", "populated"),
    ("DOC-B", "corporate_record", "trustee", "Synthetic Trust Co", "populated"),  # indenture add-on
    ("DOC-C", "contract", "agreement_date", "2002-03-04", "populated"),
    ("DOC-D", "corporate_record", "entity_name", "Synthetic Holdings", "populated"),
    ("DOC-D", "corporate_record", "jurisdiction", "Synthetic State", "populated"),  # excluded there
    ("DOC-D", "corporate_record", "subsidiaries", json.dumps(["Synthetic Sub"]), "populated"),
]
CORRECTION = {"DOC-B": {"doc_id": "DOC-B", "doc_class": "corporate_record", "hub_subclass": "board_resolution",
                        "subclass": "indenture", "verdict": "correct"}}


@pytest.fixture(scope="module")
def mod():
    spec = importlib.util.spec_from_file_location("export_staged_dev", SCRIPT)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _csv(columns, rows) -> bytes:
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\n")
    w.writerow(columns)
    w.writerows(rows)
    return buf.getvalue().encode()


def _write_cut(cache: Path) -> str:
    """A synthetic cut in the stager's layout; returns its MANIFEST.json sha256."""
    d = cache / CUT
    files = {
        f"master/{NAME}_labels.csv": _csv(
            ("document_id", "split", "doc_class", "subclass", "subclass_hub_v9_3", "content_sha256",
             "doc_text_preview"), [(i, "train", c, s, h, sha, "synthetic preview") for i, c, s, h, sha in DOCS]),
        f"master/{NAME}_label_provenance.csv": _csv(
            ("document_id", "doc_class", "field", "value", "presence", "chosen_source"),
            [(*c, "synthetic") for c in CELLS]),
        "overlay/contract.jsonl": b'{"doc_id": "DOC-A", "labels": {}}\n',
        "queues/needs_human.csv": b"document_id,field\n",
    }
    for rel, data in files.items():
        (d / rel).parent.mkdir(parents=True, exist_ok=True)
        (d / rel).write_bytes(data)
    manifest = {"kind": so.KIND, "version": VERSION, "base_hf": {"tag_commit": BASE},
                "source": {"labels_commit": "1" * 40, "builder_commit": "2" * 40},
                "files": {rel: {"sha256": _sha(data), "bytes": len(data)} for rel, data in files.items()}}
    raw = (json.dumps(manifest, indent=1, sort_keys=True) + "\n").encode()
    (d / "MANIFEST.json").write_bytes(raw)
    return _sha(raw)


def _pin(root: Path, manifest_sha: str) -> None:
    (root / "config").mkdir(exist_ok=True)
    (root / so.PINS_FILE).write_text(json.dumps({"overlays": {VERSION: {
        "repo": "owner/issues", "commit": "a" * 40, "path": CUT,
        "manifest_sha256": manifest_sha, "base_tag_commit": BASE}}}))


@pytest.fixture
def env(tmp_path, monkeypatch):
    pins_root, cache, split = tmp_path / "pins", tmp_path / "cache", tmp_path / "runbook-v2"
    pins_root.mkdir()
    split.mkdir()
    (split / "dev.ids").write_text("# dev: synthetic\nDOC-A\nDOC-B\nDOC-D\nDOC-Z\n")
    monkeypatch.setattr(so, "repo_root", lambda: pins_root)
    monkeypatch.setenv(so.ENV_ROOT, str(cache))
    monkeypatch.setattr(sh, "subclass_corrections", lambda: CORRECTION)
    _pin(pins_root, _write_cut(cache))
    return {"pins": pins_root, "cache": cache, "split": split, "tmp": tmp_path}


def _run(mod, env, *extra):
    return mod.main(["--split-dir", str(env["split"]), *extra])


def _rows(out: Path) -> dict[str, dict]:
    return {r["document_id"]: r for r in map(json.loads, (out / "staged_dev.jsonl").read_text().splitlines())}


def test_refuses_a_cut_whose_manifest_is_not_the_pin(mod, env, capsys):
    _pin(env["pins"], "e" * 64)
    out = env["tmp"] / "export"
    assert _run(mod, env, "--out", str(out)) == 2
    assert "refusing" in capsys.readouterr().err and not out.exists()


def test_refuses_a_master_file_whose_bytes_differ_from_the_manifest(mod, env, capsys):
    prov = env["cache"] / CUT / "master" / f"{NAME}_label_provenance.csv"
    prov.write_bytes(prov.read_bytes().replace(b"2001-02-03", b"2001-02-04"))
    assert _run(mod, env, "--check") == 2
    assert "not the pinned cut" in capsys.readouterr().err


def test_refuses_an_unpulled_cut_and_never_fetches(mod, env, monkeypatch, capsys):
    monkeypatch.setattr(so, "pull", lambda *a, **k: pytest.fail("the export must never fetch"))
    monkeypatch.setenv(so.ENV_ROOT, str(env["tmp"] / "empty-cache"))
    assert _run(mod, env, "--check") == 2
    assert "not pulled" in capsys.readouterr().err


def test_keeps_only_dev_documents_and_schema_fields(mod, env):
    out = env["tmp"] / "export"
    assert _run(mod, env, "--out", str(out)) == 0
    rows = _rows(out)
    assert sorted(rows) == ["DOC-A", "DOC-B", "DOC-D"]          # DOC-C is not dev; DOC-Z is not in the cut
    a = rows["DOC-A"]
    assert a["subclass"] == "license" and a["content_sha256"] == SHA_A
    assert a["fields"] == {"agreement_date": {"value": "2001-02-03", "presence": "populated"},
                           "parties": {"value": [SECRET, "Synthetic Party Beta"], "presence": "populated"},
                           "signatories": {"value": None, "presence": "schema_documented_absence"}}
    assert "jurisdiction" not in rows["DOC-D"]["fields"]          # subsidiary_list excludes it
    assert set(rows["DOC-D"]["fields"]) == {"entity_name", "subsidiaries"}
    export = json.loads((out / "EXPORT.json").read_text())
    assert export["excluded"] == {"non_dev_documents": 1, "dev_documents_of_unlisted_class": 0,
                                  "non_schema_cells": 2}         # DOC-A governing_law, DOC-D jurisdiction
    assert export["split"] | {"dir": None} == {"dir": None, "set": "dev", "documents": 4, "in_cut": 3,
                                               "missing_from_cut": 1,
                                               "ids_sha256": _sha((env["split"] / "dev.ids").read_bytes())}


def test_reviewed_subclass_correction_sets_the_subclass_and_its_schema(mod, env):
    out = env["tmp"] / "export"
    assert _run(mod, env, "--out", str(out)) == 0
    b = _rows(out)["DOC-B"]
    assert b["subclass"] == "indenture"
    assert set(b["fields"]) == {"entity_name", "jurisdiction", "trustee"}   # effective_date is disputed
    assert json.loads((out / "EXPORT.json").read_text())["subclass_corrections"]["changed_from_cut"] == 1


def test_rows_have_exactly_the_shape_the_dojo_staged_reader_takes(mod, env):
    out = env["tmp"] / "export"
    assert _run(mod, env, "--out", str(out)) == 0
    for row in _rows(out).values():  # mirrors mailroom_labels.layers._read_staged
        assert set(row) == {"document_id", "doc_class", "subclass", "content_sha256", "fields"}
        assert row["content_sha256"] is None or re.fullmatch(r"[0-9a-f]{16,64}", row["content_sha256"])
        for lab in row["fields"].values():
            assert set(lab) == {"value", "presence"}
            assert lab["presence"] in ("populated", "schema_documented_absence", "not_applicable")
            assert lab["presence"] != "populated" or lab["value"] is not None


def test_export_is_deterministic_and_its_manifest_names_the_cut(mod, env):
    one, two = env["tmp"] / "one", env["tmp"] / "two"
    assert _run(mod, env, "--out", str(one)) == 0
    assert _run(mod, env, "--out", str(two)) == 0
    names = sorted(p.name for p in one.iterdir())
    assert names == ["EXPORT.json", "MANIFEST.json", "staged_dev.jsonl"]
    assert all((one / n).read_bytes() == (two / n).read_bytes() for n in names)
    cut_manifest = (one / "MANIFEST.json").read_bytes()
    export = json.loads((one / "EXPORT.json").read_text())
    assert _sha(cut_manifest) == export["cut"]["manifest_sha256"] == so.fingerprint(VERSION)
    assert export["cut"]["version"] == VERSION and export["cut"]["source"]["builder_commit"] == "2" * 40
    assert re.fullmatch(r"[0-9a-f]{40}", export["sandbox"]["commit"])
    assert export["rows"]["sha256"] == _sha((one / "staged_dev.jsonl").read_bytes())
    assert export["rows"] | {"sha256": None, "bytes": None} == {
        "file": "staged_dev.jsonl", "sha256": None, "bytes": None, "documents": 3, "cells": 8}
    assert export["counts"]["contract"]["subclasses"]["license"]["fields"]["document_name"] == {"unlabeled": 1}
    assert export["counts"]["corporate_record"]["subclasses"]["indenture"]["fields"]["effective_date"] == {
        "disputed_unresolved": 1}
    assert export["counts"]["corporate_record"]["documents"] == 2


def test_no_absolute_path_reaches_the_output(mod, env, capsys):
    out = env["tmp"] / "export"
    assert _run(mod, env, "--out", str(out)) == 0
    text = capsys.readouterr().out + "".join((out / n).read_text() for n in ("EXPORT.json", "staged_dev.jsonl"))
    assert str(env["tmp"]) not in text and str(ROOT) not in text
    # Built from parts so this file names no machine path itself (tests/test_portable_paths.py).
    roots = ("home", "Users", "tmp", "private", "var" + "/" + "folders", "root")
    assert not re.search("|".join(f"/{root}/" for root in roots), text)


def test_check_prints_counts_only_and_writes_nothing(mod, env, capsys):
    before = sorted(p.name for p in env["tmp"].iterdir())
    assert _run(mod, env, "--check") == 0
    out = capsys.readouterr().out
    assert sorted(p.name for p in env["tmp"].iterdir()) == before
    assert f"cut {VERSION}" in out and "3 documents, 8 cells" in out
    assert "corporate_record  indenture" in out
    assert SECRET not in out and "Synthetic" not in out and "2001-02-03" not in out and "DOC-" not in out


def test_out_inside_the_repository_or_not_empty_is_refused(mod, env, capsys):
    assert _run(mod, env, "--out", str(ROOT / "data" / "runtime" / "staged-dev-export")) == 2
    assert "outside the repository" in capsys.readouterr().err
    full = env["tmp"] / "full"
    full.mkdir()
    (full / "keep.txt").write_text("x")
    assert _run(mod, env, "--out", str(full)) == 2
    assert (full / "keep.txt").read_text() == "x" and len(list(full.iterdir())) == 1


def test_value_parsing_matches_the_stager(mod):
    spec = importlib.util.spec_from_file_location("stage_label_overlay", ROOT / "scripts" / "stage_label_overlay.py")
    stager = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(stager)
    for raw in ("2001-02-03", '["A", "B"]', '{"k": 1}', "[not json", "", "{"):
        assert mod._jsonish(raw) == stager._jsonish(raw)
