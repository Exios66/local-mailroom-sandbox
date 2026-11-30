"""Text lineage: labels read from the v9.3 text still apply once the email header is restored above it."""
from __future__ import annotations

import hashlib
import importlib.util
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from mailroom_sandbox import interim_labels as il
from mailroom_sandbox import staged_overlay as so
from mailroom_sandbox import text_lineage as tl
from mailroom_sandbox.job import launch_gate
from mailroom_sandbox.job.spec import (
    FAMILY_HF_REVISION,
    FAMILY_HF_TEXT_BRANCH,
    FAMILY_HF_TEXT_REVISION,
    KNOWN_FAMILY_HF_REVISIONS,
    family_label_commit,
    family_tag_commit,
)

ROOT = Path(__file__).resolve().parents[1]
OLD = "See you at 5."
HEADER = "Date: Wed, 19 Dec 2001 10:47:23 -0800 (PST)\nFrom: carole.frank@enron.com\n\n"
NEW = HEADER + OLD


def _sha(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _load_builder():
    spec = importlib.util.spec_from_file_location("build_text_lineage", ROOT / "scripts/build_text_lineage.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


@pytest.fixture
def table(tmp_path, monkeypatch):
    """A one-document lineage table OLD -> NEW in place of the committed one."""
    entry = {"document_id": "DOC-1", "from_revision": "a" * 40, "to_revision": "b" * 40,
             "from_content_sha256": _sha(OLD), "to_content_sha256": _sha(NEW),
             "prefix_chars": len(HEADER), "prefix_sha256": _sha(HEADER)}
    body = json.dumps(entry, sort_keys=True) + "\n"
    (tmp_path / "t.jsonl").write_text(body, encoding="utf-8")
    monkeypatch.setattr(tl, "_DIR", tmp_path)
    monkeypatch.setattr(tl, "LINEAGES", {"t": ("t.jsonl", _sha(body))})
    tl._entries.cache_clear()
    yield entry
    tl._entries.cache_clear()


def test_the_committed_table_is_pinned_and_covers_the_restored_correspondence():
    tl._entries.cache_clear()
    entries = {id(e): e for e in tl._entries().values()}.values()
    assert len(entries) == 1000
    assert {e["to_revision"] for e in entries} == {FAMILY_HF_TEXT_REVISION}
    assert {e["from_revision"] for e in entries} == {FAMILY_HF_REVISION}
    assert all(e["prefix_chars"] > 0 for e in entries)


def test_an_old_label_matches_the_new_text_in_both_hash_lengths(table):
    assert tl.same_text(_sha(OLD), _sha(NEW))
    assert tl.same_text(_sha(OLD)[:16], _sha(NEW)[:16])
    assert tl.same_text(_sha(NEW), _sha(NEW))  # unchanged text still matches itself


@pytest.mark.parametrize(("label", "text"), [
    (_sha(NEW), _sha(OLD)),              # a label read from the restored text may rest on the header
    (_sha(OLD), _sha(NEW)[:16]),         # lengths must agree
    (_sha("other"), _sha(NEW)),          # no lineage
    (_sha(OLD), _sha(NEW + " amended")),  # a later edit is not the restored text
    (None, _sha(NEW)),
])
def test_anything_else_does_not_match(table, label, text):
    assert not tl.same_text(label, text)


def test_linked_and_prefix_chars(table):
    assert tl.linked(_sha(NEW)[:16], _sha(OLD)[:16]) and tl.linked(_sha(OLD)[:16], _sha(NEW)[:16])
    assert tl.prefix_chars(_sha(OLD), _sha(NEW)) == len(HEADER)
    assert tl.prefix_chars(_sha(OLD), _sha(OLD)) == 0


def test_an_edited_table_is_refused(table, tmp_path):
    (tmp_path / "t.jsonl").write_text("{}\n", encoding="utf-8")
    tl._entries.cache_clear()
    with pytest.raises(RuntimeError, match="differs from the pinned"):
        tl.same_text(_sha(OLD), _sha(NEW))


def test_interim_and_staged_labels_on_the_old_text_apply_to_the_restored_text(table):
    rec = {"doc_id": "DOC-1", "doc_sha256": il.doc_sha(OLD), "labels": {
        "sender": {"value": "Carole Frank", "status": "gap_fill", "use_as_truth": True}}}
    row = {"id": "DOC-1", "doc_text": NEW, "expected_fields": json.dumps({"gt_presence": "{}"})}
    out = il.apply_overlay(row, {"DOC-1": rec}, overlay_sha="abc")
    assert json.loads(out["expected_fields"])["sender"] == "Carole Frank"
    assert il.superseded([row], {"DOC-1": rec}) == []

    staged = {"doc_id": "DOC-1", "doc_class": "correspondence", "content_sha256": _sha(OLD),
              "labels": {"sender": {"value": "Carole Frank", "presence": "populated"}}}
    hub_row = {"document_id": "DOC-1", "content_sha256": _sha(NEW), "gt_fields": "{}"}
    out = so.apply_staged(hub_row, {"DOC-1": staged}, version="9.3.1-rc.13", manifest_sha="ab" * 32)
    assert out["staged_overlay"]["fields"] == ["sender"] and not out["staged_overlay"].get("stale")


def test_builder_writes_prefix_entries_and_refuses_other_changes():
    b = _load_builder()

    def row(text, **kw):
        return {"document_id": "DOC-1", "doc_text": text, "content_sha256": _sha(text), "filename": "f",
                "gt_fields": {"sender": "x", "token_estimate": str(len(text) // 4)}, **kw}

    out = b.lineage({"DOC-1": row(OLD)}, {"DOC-1": row(NEW)}, from_revision="a", to_revision="b")
    assert out == [{"document_id": "DOC-1", "from_revision": "a", "to_revision": "b",
                    "from_content_sha256": _sha(OLD), "to_content_sha256": _sha(NEW),
                    "prefix_chars": len(HEADER), "prefix_sha256": _sha(HEADER)}]
    with pytest.raises(SystemExit, match="does not end with"):
        b.lineage({"DOC-1": row(OLD)}, {"DOC-1": row(OLD + "!")}, from_revision="a", to_revision="b")
    with pytest.raises(SystemExit, match="filename"):
        b.lineage({"DOC-1": row(OLD)}, {"DOC-1": row(NEW, filename="g")}, from_revision="a", to_revision="b")
    moved = row(NEW)
    moved["gt_fields"]["sender"] = "y"
    with pytest.raises(SystemExit, match="gt_fields.sender"):
        b.lineage({"DOC-1": row(OLD)}, {"DOC-1": moved}, from_revision="a", to_revision="b")


def test_the_text_amendment_keeps_its_own_identity_but_finds_v93_label_artifacts():
    assert FAMILY_HF_TEXT_REVISION in KNOWN_FAMILY_HF_REVISIONS
    assert family_tag_commit(FAMILY_HF_TEXT_BRANCH) == FAMILY_HF_TEXT_REVISION
    assert family_tag_commit(FAMILY_HF_TEXT_REVISION) == FAMILY_HF_TEXT_REVISION != FAMILY_HF_REVISION
    assert family_label_commit(FAMILY_HF_TEXT_REVISION) == FAMILY_HF_REVISION
    assert family_label_commit("v9.3") == FAMILY_HF_REVISION


def _spec(revision="", task="pipeline", provider="huggingface", repo="Lucius-Morningstar/mailroom-dataset"):
    return SimpleNamespace(task=task, dataset=SimpleNamespace(revision=revision, provider=provider, repo=repo))


@pytest.mark.parametrize("revision", [FAMILY_HF_TEXT_REVISION, FAMILY_HF_TEXT_BRANCH])
def test_launch_gate_accepts_the_restored_text(revision, monkeypatch):
    monkeypatch.delenv(launch_gate.ALLOW_OLDER_TEXT, raising=False)
    assert launch_gate.text_check(_spec(revision))["ok"]


@pytest.mark.parametrize("revision", ["", FAMILY_HF_REVISION, "v9.3"])
def test_launch_gate_refuses_the_v93_text_unless_asked(revision, monkeypatch):
    monkeypatch.delenv(launch_gate.ALLOW_OLDER_TEXT, raising=False)
    check = launch_gate.text_check(_spec(revision))
    assert not check["ok"] and f"set dataset.revision: {FAMILY_HF_TEXT_REVISION}" in check["detail"]
    monkeypatch.setenv(launch_gate.ALLOW_OLDER_TEXT, "1")
    assert launch_gate.text_check(_spec(revision))["ok"]


@pytest.mark.parametrize("spec", [_spec(task="sorter"), _spec(provider="file"), _spec(repo="someone/else")])
def test_launch_gate_text_check_skips_runs_it_does_not_cover(spec, monkeypatch):
    monkeypatch.delenv(launch_gate.ALLOW_OLDER_TEXT, raising=False)
    assert launch_gate.text_check(spec)["ok"]
