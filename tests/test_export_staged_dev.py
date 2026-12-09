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
#: the head the export records in tests: never the checkout's own commit
FAKE_HEAD = "3" * 40

DOCS = [  # document_id, doc_class, subclass (as the cut has it), Hub subclass, content_sha256
    ("DOC-A", "contract", "License_Agreements", "License_Agreements", SHA_A),
    ("DOC-B", "corporate_record", "board_resolution", "board_resolution", SHA_B),
    ("DOC-C", "contract", "Service", "Service", SHA_C),          # not in dev
    ("DOC-D", "corporate_record", "subsidiary_list", "subsidiary_list", SHA_D),
]
CELLS = [  # document_id, doc_class, field, value, presence (votes default to {})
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
    ("DOC-D", "corporate_record", "entity_name", "Synthetic Holdings", "populated"),   # queued: flagged
    ("DOC-D", "corporate_record", "jurisdiction", "Synthetic State", "populated"),  # excluded there
    ("DOC-D", "corporate_record", "subsidiaries", json.dumps(["Synthetic Sub"]), "populated"),
]
QUEUE = [  # document_id, doc_class, field, reason (the stager's queues/needs_human.csv)
    ("DOC-B", "corporate_record", "effective_date", "disputed_unresolved"),
    ("DOC-D", "corporate_record", "entity_name", "documents with the same text disagree on this field (DOC-D, DOC-Q)"),
    ("DOC-C", "contract", "agreement_date", "not a whole calendar date (the text states only part of it); left unlabeled"),
]
CORRECTIONS = [
    {"doc_id": "DOC-B", "doc_class": "corporate_record", "hub_subclass": "board_resolution",
     "subclass": "indenture", "verdict": "correct"},
    {"doc_id": "DOC-D", "doc_class": "corporate_record", "hub_subclass": "subsidiary_list",
     "subclass": "bylaws", "verdict": "held"},   # recorded, never applied
]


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


def _write_cut(cache: Path, docs=DOCS, cells=CELLS, queue=QUEUE, *, with_queue: bool = True,
               queued: int | None = None) -> str:
    """A synthetic cut in the stager's layout; returns its MANIFEST.json sha256."""
    d = cache / CUT
    files = {
        f"master/{NAME}_labels.csv": _csv(
            ("document_id", "split", "doc_class", "subclass", "subclass_hub_v9_3", "content_sha256",
             "doc_text_preview"), [(i, "train", c, s, h, sha, "synthetic preview") for i, c, s, h, sha in docs]),
        f"master/{NAME}_label_provenance.csv": _csv(
            ("document_id", "doc_class", "field", "value", "presence", "chosen_source", "votes"),
            [(*c[:5], "synthetic", c[5] if len(c) > 5 else "{}") for c in cells]),
        "overlay/contract.jsonl": b'{"doc_id": "DOC-A", "labels": {}}\n',
    }
    if with_queue:
        files["queues/needs_human.csv"] = _csv(
            ("document_id", "doc_class", "field", "reason", "builder_value", "assist_value"),
            [(*q, "", "") for q in queue])
    for rel, data in files.items():
        (d / rel).parent.mkdir(parents=True, exist_ok=True)
        (d / rel).write_bytes(data)
    manifest = {"kind": so.KIND, "version": VERSION, "base_hf": {"tag_commit": BASE},
                "source": {"labels_commit": "1" * 40, "builder_commit": "2" * 40},
                "queues": {"needs_human": len(queue) if queued is None else queued},
                "files": {rel: {"sha256": _sha(data), "bytes": len(data)} for rel, data in files.items()}}
    raw = (json.dumps(manifest, indent=1, sort_keys=True) + "\n").encode()
    (d / "MANIFEST.json").write_bytes(raw)
    return _sha(raw)


def _pin(root: Path, manifest_sha: str) -> None:
    (root / "config").mkdir(exist_ok=True)
    (root / so.PINS_FILE).write_text(json.dumps({"overlays": {VERSION: {
        "repo": "owner/issues", "commit": "a" * 40, "path": CUT,
        "manifest_sha256": manifest_sha, "base_tag_commit": BASE}}}))


def _recut(env, **kw) -> None:
    _pin(env["pins"], _write_cut(env["cache"], **kw))


def _write_split(split: Path, ids: str = "# dev: synthetic\nDOC-A\nDOC-B\nDOC-D\nDOC-Z\n", *,
                 revision: str = BASE, listed: str | None = None) -> None:
    (split / "dev.ids").write_text(ids)
    (split / "manifest.json").write_text(json.dumps({
        "dataset": {"revision": revision, "rows": 4},
        "files": {"dev.ids": listed or _sha(ids.encode())}}))


def _core_lists(path: Path) -> Path:
    """A fixed core list the tests own, never read from the committed one, so a change to the committed
    fields cannot move these assertions: the contract core with ``document_name``, the corporate core with
    its governing-records fields on ``board_resolution`` and ``indenture``, the indenture add-on
    ``trustee``, the subsidiary-list add-on ``subsidiaries``, and small insurance and merger cores: the
    fields the synthetic cut exercises."""
    from mailroom_sandbox import core_fields

    def entry(kind: str) -> dict:
        return {"type": kind, "reason": "test fixture"}

    family = {"jurisdiction": entry("name"), "effective_date": entry("date"),
              "signatories": entry("entity_list:name")}
    lists = {"schema": core_fields.SCHEMA, "classes": {
        "contract": {"core": {"parties": entry("entity_list:name"), "agreement_date": entry("date"),
                              "signatories": entry("entity_list:name"), "document_name": entry("name")},
                     "subclasses": {"license": {"add": {}, "exclude": []}}},
        "corporate_record": {"core": {"entity_name": entry("name")}, "subclasses": {
            "board_resolution": {"add": dict(family), "exclude": []},
            "bylaws": {"add": dict(family), "exclude": []},
            "indenture": {"add": {**family, "trustee": entry("name")}, "exclude": []},
            "subsidiary_list": {"add": {"subsidiaries": entry("entity_list:name")}, "exclude": []}}},
        "insurance_claim": {"core": {"claim_number": entry("id"), "policy_number": entry("id"),
                                     "claimed_amount": entry("money")},
                            "subclasses": {"auto": {"add": {}, "exclude": []}}},
        "merger_agreement": {"core": {"parties": entry("entity_list:name")},
                             "subclasses": {"all_cash": {"add": {}, "exclude": []}}},
    }}
    path.write_text(json.dumps(lists, sort_keys=True), encoding="utf-8")
    return path


@pytest.fixture
def env(tmp_path, monkeypatch, mod):
    pins_root, cache, split = tmp_path / "pins", tmp_path / "cache", tmp_path / "runbook-v2"
    pins_root.mkdir()
    split.mkdir()
    _write_split(split)
    corrections = tmp_path / "subclass_corrections.jsonl"
    corrections.write_bytes("".join(json.dumps(c) + "\n" for c in CORRECTIONS).encode())
    monkeypatch.setattr(so, "repo_root", lambda: pins_root)
    monkeypatch.setenv(so.ENV_ROOT, str(cache))
    real_data_path = sh.data_path
    monkeypatch.setattr(sh, "data_path", lambda rel: corrections if rel == sh.SUBCLASS_CORRECTIONS
                        else real_data_path(rel))
    monkeypatch.setattr(sh, "_pinned_corrections_sha", lambda: _sha(corrections.read_bytes()))
    monkeypatch.setattr(mod, "_git", lambda *a: {"rev-parse": FAKE_HEAD, "status": ""}[a[0]])
    _pin(pins_root, _write_cut(cache))
    core = _core_lists(tmp_path / "core_fields.json")
    return {"pins": pins_root, "cache": cache, "split": split, "tmp": tmp_path, "corrections": corrections,
            "core": core}


def _run(mod, env, *extra):
    return mod.main(["--split-dir", str(env["split"]), "--core-fields", str(env["core"]), *extra])


def _rows(out: Path) -> dict[str, dict]:
    return {r["document_id"]: r for r in map(json.loads, (out / "staged_dev.jsonl").read_text().splitlines())}


def _export(mod, env, name: str = "export") -> tuple[dict[str, dict], dict]:
    out = env["tmp"] / name
    assert _run(mod, env, "--out", str(out)) == 0
    return _rows(out), json.loads((out / "EXPORT.json").read_text())


def _machine_path(text: str) -> re.Match | None:
    # Built from parts so this file names no machine path itself (tests/test_portable_paths.py).
    roots = ("home", "Users", "tmp", "private", "var" + "/" + "folders", "root")
    return re.search("|".join(f"/{root}/" for root in roots), text)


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
    rows, export = _export(mod, env)
    assert sorted(rows) == ["DOC-A", "DOC-B", "DOC-D"]          # DOC-C is not dev; DOC-Z is not in the cut
    a = rows["DOC-A"]
    assert a["subclass"] == "license" and a["content_sha256"] == SHA_A
    assert a["fields"] == {"agreement_date": {"value": "2001-02-03", "presence": "populated"},
                           "parties": {"value": [SECRET, "Synthetic Party Beta"], "presence": "populated"},
                           "signatories": {"value": None, "presence": "schema_documented_absence"}}
    assert "jurisdiction" not in rows["DOC-D"]["fields"]          # subsidiary_list excludes it
    assert export["excluded"] == {"non_dev_documents": 1, "dev_documents_of_unlisted_class": 0,
                                  "non_schema_cells": 2}         # DOC-A governing_law, DOC-D jurisdiction
    assert export["split"] | {"dir": None} == {
        "dir": None, "set": "dev", "documents": 4, "in_cut": 3, "missing_from_cut": 1,
        "ids_sha256": _sha((env["split"] / "dev.ids").read_bytes()),
        "manifest_sha256": _sha((env["split"] / "manifest.json").read_bytes()), "dataset_revision": BASE}


def test_reviewed_subclass_correction_sets_the_subclass_and_its_schema(mod, env):
    rows, export = _export(mod, env)
    b = rows["DOC-B"]
    assert b["subclass"] == "indenture"
    assert set(b["fields"]) == {"effective_date", "entity_name", "jurisdiction", "trustee"}
    assert rows["DOC-D"]["subclass"] == "subsidiary_list"                   # a held correction is not applied
    assert export["subclass_corrections"]["changed_from_cut"] == 1


def _queued(*extra):
    return [*QUEUE, *extra]


def test_a_queued_populated_cell_keeps_its_value_and_is_flagged(mod, env):
    rows, _export_ = _export(mod, env)
    assert rows["DOC-D"]["fields"]["entity_name"] == {
        "value": "Synthetic Holdings", "presence": "populated", "disputed": "same_text_conflict"}


def test_a_queued_disputed_cell_is_a_flagged_placeholder_never_an_absence(mod, env):
    rows, export = _export(mod, env)
    assert rows["DOC-B"]["fields"]["effective_date"] == {
        "value": None, "presence": "disputed_unresolved", "disputed": "disputed_unresolved"}
    subs = export["counts"]["corporate_record"]["subclasses"]
    assert subs["indenture"]["fields"]["effective_date"] == {"disputed_unresolved": 1, "flagged": 1}


def test_a_queued_documented_absence_keeps_its_presence_and_is_flagged(mod, env):
    _recut(env, queue=_queued(("DOC-A", "contract", "signatories", "assist value differs; builder kept")))
    rows, _export_ = _export(mod, env)
    assert rows["DOC-A"]["fields"]["signatories"] == {
        "value": None, "presence": "schema_documented_absence", "disputed": "assist_value_differs"}


def test_a_queued_unlabeled_cell_stays_out(mod, env):
    _recut(env, queue=_queued(("DOC-A", "contract", "document_name",
                               "not a whole calendar date (the text states only part of it); left unlabeled")))
    rows, export = _export(mod, env)
    assert "document_name" not in rows["DOC-A"]["fields"]
    assert export["needs_human"]["queued_left_out"] == 1
    assert export["needs_human"]["by_reason"] == {"disputed_unresolved": 1, "same_text_conflict": 1}


def test_an_unqueued_disputed_cell_stays_out_and_is_counted(mod, env):
    _recut(env, queue=[q for q in QUEUE if q[2] != "effective_date"])
    rows, export = _export(mod, env)
    assert "effective_date" not in rows["DOC-B"]["fields"]
    subs = export["counts"]["corporate_record"]["subclasses"]
    assert subs["indenture"]["fields"]["effective_date"] == {"disputed_unqueued": 1}


def test_the_flag_is_only_on_queued_cells(mod, env):
    rows, _export_ = _export(mod, env)
    queued = {(q[0], q[2]) for q in QUEUE}
    flagged = {(d, f) for d, r in rows.items() for f, lab in r["fields"].items() if "disputed" in lab}
    assert flagged == {("DOC-B", "effective_date"), ("DOC-D", "entity_name")}
    assert flagged <= queued
    assert all(set(lab) == {"value", "presence"} for d, r in rows.items() for f, lab in r["fields"].items()
               if (d, f) not in queued)


def test_an_unknown_reason_maps_to_other_and_its_text_never_leaks(mod, env, capsys):
    _recut(env, queue=_queued(("DOC-B", "corporate_record", "jurisdiction", f"a brand new reason: {SECRET}")))
    rows, export = _export(mod, env)
    assert rows["DOC-B"]["fields"]["jurisdiction"]["disputed"] == "other"
    assert export["needs_human"]["by_reason"]["other"] == 1
    assert SECRET not in capsys.readouterr().out
    assert "brand new" not in json.dumps(export) and "brand new" not in json.dumps(rows)


def test_a_cell_queued_for_several_reasons_gets_one_deterministic_token(mod, env):
    reason = "documents with the same text disagree on this field (DOC-B, DOC-Q)"
    _recut(env, queue=_queued(("DOC-B", "corporate_record", "effective_date", reason)))
    rows, export = _export(mod, env)
    assert rows["DOC-B"]["fields"]["effective_date"]["disputed"] == "disputed_unresolved"
    assert export["needs_human"]["several_reasons"] == 1
    assert mod._flag({"other", "same_text_conflict", "disputed_unresolved"}) == "disputed_unresolved"
    assert mod._flag({"other"}) == "other"


def test_flagged_cells_are_counted_per_reason_class_and_field(mod, env, capsys):
    rows, export = _export(mod, env)
    flagged = export["needs_human"]
    assert export["row_schema"] == 2
    assert flagged["file"] == "queues/needs_human.csv" and flagged["entries"] == 3
    assert flagged["sha256"] == _sha((env["cache"] / CUT / "queues" / "needs_human.csv").read_bytes())
    assert flagged["flagged_cells"] == 2 and flagged["outside_export"] == 1   # DOC-C is not dev
    assert flagged["queued_left_out"] == 0 and flagged["several_reasons"] == 0
    assert flagged["by_reason"] == {"disputed_unresolved": 1, "same_text_conflict": 1}
    assert flagged["by_class_field"] == {"corporate_record": {
        "effective_date": {"disputed_unresolved": 1}, "entity_name": {"same_text_conflict": 1}}}
    assert "held_cells" not in flagged
    subs = export["counts"]["corporate_record"]["subclasses"]
    assert subs["subsidiary_list"]["fields"]["entity_name"] == {"populated": 1, "flagged": 1}
    out = capsys.readouterr().out
    assert "flagged disputed (needs-human queue): 2 cells" in out and "row_schema 2" in out
    assert "same_text_conflict=1" in out and "DOC-" not in out and "Synthetic" not in out


def test_refuses_a_cut_without_its_needs_human_queue(mod, env, capsys):
    _recut(env, with_queue=False)                     # the manifest still records 3 queued cells
    assert _run(mod, env, "--check") == 2
    assert "needs_human.csv" in capsys.readouterr().err


def test_reads_a_cut_built_with_nothing_queued_and_no_queue_file(mod, env):
    _recut(env, queue=[], with_queue=False, queued=0)
    rows, export = _export(mod, env)
    assert export["needs_human"]["file"] is None and export["needs_human"]["built_without_queue"] is True
    assert "entity_name" in rows["DOC-D"]["fields"]


def test_refuses_a_queue_that_disagrees_with_its_manifest_count(mod, env, capsys):
    _recut(env, queued=5)
    assert _run(mod, env, "--check") == 2
    assert "needs_human" in capsys.readouterr().err


def test_a_hub_number_keeps_the_type_the_dojo_hub_importer_gives_it(mod, env):
    docs = [*DOCS, ("DOC-E", "insurance_claim", "auto", "auto", "e" * 64)]
    cells = [*CELLS,
             ("DOC-E", "insurance_claim", "claimed_amount", "1234.5", "populated", json.dumps({"hub_v9.3": 1234.5})),
             ("DOC-E", "insurance_claim", "claim_number", "1000", "populated", json.dumps({"hub_v9.3": "1000"})),
             ("DOC-E", "insurance_claim", "policy_number", "77", "populated", json.dumps({"hub_v9.3": 76}))]
    _recut(env, docs=docs, cells=cells)
    _write_split(env["split"], "DOC-A\nDOC-B\nDOC-D\nDOC-E\n")
    rows, export = _export(mod, env)
    e = rows["DOC-E"]["fields"]
    hub = json.loads('{"claimed_amount": 1234.5}')["claimed_amount"]   # the Hub's gt_fields, JSON-decoded
    assert e["claimed_amount"]["value"] == hub and type(e["claimed_amount"]["value"]) is float
    assert json.dumps(e["claimed_amount"]["value"]) == json.dumps(hub)   # the dojo's _value_key agrees
    assert e["claim_number"]["value"] == "1000"                          # the Hub holds text there
    assert e["policy_number"]["value"] == "77"                           # differs from the Hub: kept as text
    assert export["values"] == {"hub_numbers_typed": 1, "hub_number_differs_kept_as_text": 1}


def test_refuses_an_unknown_presence_word(mod, env, capsys):
    cells = [c if c[:3] != ("DOC-A", "contract", "agreement_date") else (*c[:4], "probably") for c in CELLS]
    _recut(env, cells=cells)
    assert _run(mod, env, "--check") == 2
    err = capsys.readouterr().err
    assert "contract" in err and "agreement_date" in err and "probably" in err and "2001-02-03" not in err


@pytest.mark.parametrize("bad", ["a" * 16, "", "A" * 64, "g" * 64])
def test_refuses_a_content_sha256_that_is_not_64_lowercase_hex(mod, env, capsys, bad):
    docs = [d if d[0] != "DOC-A" else (*d[:4], bad) for d in DOCS]
    _recut(env, docs=docs)
    assert _run(mod, env, "--check") == 2
    assert "content_sha256" in capsys.readouterr().err


def test_refuses_when_the_subclass_corrections_file_is_missing(mod, env, monkeypatch, capsys):
    monkeypatch.setattr(sh, "data_path", lambda rel: None)
    assert _run(mod, env, "--check") == 2
    assert sh.SUBCLASS_CORRECTIONS in capsys.readouterr().err


def test_hashes_the_correction_bytes_it_applies_and_reads_them_once(mod, env, monkeypatch):
    monkeypatch.setattr(sh, "subclass_corrections", lambda: pytest.fail("the export reads the file itself, once"))
    rows, export = _export(mod, env)
    assert export["subclass_corrections"]["sha256"] == _sha(env["corrections"].read_bytes())
    assert rows["DOC-B"]["subclass"] == "indenture"


def test_refuses_corrections_that_are_not_shf013s_pinned_file(mod, env, monkeypatch, capsys):
    monkeypatch.setattr(sh, "_pinned_corrections_sha", lambda: "0" * 64)
    assert _run(mod, env, "--check") == 2
    assert "SHF-013" in capsys.readouterr().err


def test_correction_parsing_matches_shf013_on_the_committed_file(mod, monkeypatch):
    path = ROOT / sh.SUBCLASS_CORRECTIONS
    if not path.is_file():
        pytest.skip(f"{sh.SUBCLASS_CORRECTIONS} is not in this checkout")
    assert mod._parse_corrections(path.read_bytes()) == sh.subclass_corrections()


def test_refuses_dev_ids_that_differ_from_the_split_manifest(mod, env, capsys):
    _write_split(env["split"], listed="0" * 64)
    assert _run(mod, env, "--check") == 2
    assert "manifest.json" in capsys.readouterr().err


def test_refuses_a_split_drawn_from_another_dataset_revision(mod, env, capsys):
    _write_split(env["split"], revision="e" * 40)
    assert _run(mod, env, "--check") == 2
    err = capsys.readouterr().err
    assert "revision" in err and "base_tag_commit" in err


def test_counts_documents_that_fell_back_to_the_class_core(mod, env):
    docs = [*DOCS, ("DOC-F", "merger_agreement", "other", "other", "f" * 64)]
    _recut(env, docs=docs)
    _write_split(env["split"], "DOC-A\nDOC-B\nDOC-D\nDOC-F\n")
    _rows_, export = _export(mod, env)
    assert export["schema_fields"]["class_core_only"] == {"documents": 1, "by_class_subclass": {
        "merger_agreement": {"other": 1}}}


def test_refusal_messages_name_no_absolute_path(mod, env, monkeypatch, capsys):
    prov = env["cache"] / CUT / "master" / f"{NAME}_label_provenance.csv"
    prov.write_bytes(prov.read_bytes() + b"\n")
    assert _run(mod, env, "--check") == 2                                    # a snapshot problem
    monkeypatch.setenv(so.ENV_ROOT, str(env["tmp"] / "empty-cache"))
    assert _run(mod, env, "--check") == 2                                    # not pulled
    assert mod.main(["--split-dir", str(env["tmp"] / "no-split"), "--check"]) == 2
    err = capsys.readouterr().err
    assert err.count("error:") == 3
    assert str(env["tmp"]) not in err and str(ROOT) not in err and not _machine_path(err)


def test_reads_the_bytes_it_verified(mod, env, monkeypatch, capsys):
    """M1: a master file changed after ``snapshot`` verified it is refused, not read."""
    real = so.snapshot
    prov = env["cache"] / CUT / "master" / f"{NAME}_label_provenance.csv"

    def snapshot_then_edit(*a, **k):
        result = real(*a, **k)
        prov.write_bytes(prov.read_bytes().replace(b"2001-02-03", b"2001-02-04"))
        return result

    monkeypatch.setattr(so, "snapshot", snapshot_then_edit)
    assert _run(mod, env, "--check") == 2
    assert "changed after the cut was verified" in capsys.readouterr().err


def test_refuses_a_manifest_changed_after_it_was_verified(mod, env, monkeypatch, capsys):
    """M7: MANIFEST.json is re-read and re-checked against the pin, not trusted from ``snapshot``."""
    real = so.snapshot
    manifest = env["cache"] / CUT / "MANIFEST.json"

    def snapshot_then_edit(*a, **k):
        result = real(*a, **k)
        manifest.write_bytes(manifest.read_bytes() + b"\n")
        return result

    monkeypatch.setattr(so, "snapshot", snapshot_then_edit)
    assert _run(mod, env, "--check") == 2
    assert "changed after it was verified" in capsys.readouterr().err


def test_correction_is_keyed_on_the_hub_subclass_not_the_cuts(mod, env):
    """M2: SHF-013 reviewed the Hub's subclass; the cut may already spell another one."""
    docs = [d if d[0] != "DOC-B" else ("DOC-B", "corporate_record", "bylaws", "board_resolution", SHA_B)
            for d in DOCS]
    _recut(env, docs=docs)
    rows, _export_ = _export(mod, env)
    assert rows["DOC-B"]["subclass"] == "indenture"


def test_a_populated_cell_with_an_empty_value_is_not_exported(mod, env):
    """M5: the dojo refuses a populated null, and an empty list or text is no label either."""
    cells = [c if c[:3] != ("DOC-D", "corporate_record", "subsidiaries") else (*c[:3], "[]", "populated")
             for c in CELLS]
    _recut(env, cells=cells)
    rows, export = _export(mod, env)
    assert "subsidiaries" not in rows["DOC-D"]["fields"]
    assert export["counts"]["corporate_record"]["subclasses"]["subsidiary_list"]["fields"]["subsidiaries"] == {
        "populated_empty": 1}


def test_rows_have_exactly_the_row_schema_2_shape(mod, env):
    rows, export = _export(mod, env)
    assert export["row_schema"] == mod.ROW_SCHEMA == 2
    tokens = {token for _prefix, token in mod.REASONS} | {"other"}
    for row in rows.values():  # mailroom_labels.layers._read_staged, plus the row_schema 2 flag
        assert set(row) == {"document_id", "doc_class", "subclass", "content_sha256", "fields"}
        assert row["content_sha256"] is None or re.fullmatch(r"[0-9a-f]{16,64}", row["content_sha256"])
        for lab in row["fields"].values():
            assert set(lab) in ({"value", "presence"}, {"value", "presence", "disputed"})
            assert lab["presence"] in ("populated", "schema_documented_absence", "not_applicable",
                                       "disputed_unresolved")
            assert lab["presence"] != "populated" or lab["value"] is not None
            assert lab["presence"] != "disputed_unresolved" or (lab["value"] is None and "disputed" in lab)
            assert lab.get("disputed", "other") in tokens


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
    assert export["sandbox"] == {"commit": FAKE_HEAD, "tracked_tree_clean": True}
    assert export["rows"]["sha256"] == _sha((one / "staged_dev.jsonl").read_bytes())
    assert export["rows"] | {"sha256": None, "bytes": None} == {
        "file": "staged_dev.jsonl", "sha256": None, "bytes": None, "documents": 3, "cells": 9}
    assert export["counts"]["contract"]["subclasses"]["license"]["fields"]["document_name"] == {"unlabeled": 1}
    assert export["counts"]["corporate_record"]["documents"] == 2


def test_records_an_unknown_commit_outside_a_git_checkout(mod, env, monkeypatch):
    monkeypatch.setattr(mod, "_git", lambda *a: None)
    _rows_, export = _export(mod, env)
    assert export["sandbox"] == {"commit": "unknown", "tracked_tree_clean": None}


def test_no_absolute_path_reaches_the_output(mod, env, capsys):
    out = env["tmp"] / "export"
    assert _run(mod, env, "--out", str(out)) == 0
    text = capsys.readouterr().out + "".join((out / n).read_text() for n in ("EXPORT.json", "staged_dev.jsonl"))
    assert str(env["tmp"]) not in text and str(ROOT) not in text
    assert not _machine_path(text)


def test_check_prints_counts_only_and_writes_nothing(mod, env, capsys):
    before = sorted(p.name for p in env["tmp"].iterdir())
    assert _run(mod, env, "--check") == 0
    out = capsys.readouterr().out
    assert sorted(p.name for p in env["tmp"].iterdir()) == before
    assert f"cut {VERSION}" in out and "3 documents, 9 cells" in out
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


def test_queue_reasons_map_to_fixed_tokens(mod):
    assert mod._reason_token("disputed_unresolved") == "disputed_unresolved"
    assert mod._reason_token("cut-off magnitude not in document text: 5 million") == "magnitude_not_in_text"
    assert mod._reason_token("something new with a value in it") == "other"


def test_the_export_names_a_layer_a_row_schema_1_reader_cannot_claim(mod):
    # row schema 2 cells can carry `disputed`; a reader of staged/v1 would take a flagged cell as settled
    assert mod.ROW_SCHEMA == 2 and mod.DOJO_LAYER.endswith("/staged/v2")
