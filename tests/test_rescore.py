"""``sandbox rescore``: re-score a finished run's stored answers against other truth (offline)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from mailroom_sandbox import rescore as rs


def _row(doc_id: str, doc_class: str, subclass: str = "") -> dict:
    return {"id": doc_id, "doc_text": f"text of {doc_id}", "expected_doc_class": doc_class,
            "expected_subclass": subclass, "expected_fields": {}, "source_revision": "rev-a"}


def _run(tmp_path: Path, *, task: str = "isolated", truth: list[dict] | None = None,
         items: list[dict] | None = None, name: str = "run-a", state: str = "done") -> Path:
    run = tmp_path / "runs" / name
    run.mkdir(parents=True)
    truth = truth if truth is not None else [_row("DOC-1", "contract"), _row("DOC-2", "correspondence")]
    items = items if items is not None else [
        {"item_id": "DOC-1", "ok": True, "pred": {"doc_type": "contract"}, "score": {"match": 1.0}},
        {"item_id": "DOC-2", "ok": True, "pred": {"doc_type": "contract"}, "score": {"match": 0.0}},
    ]
    lock = {"run_id": name, "task": task, "lock_kind": "spec.lock", "spec_hash": "h1",
            "job": {"task": "sorter" if task == "isolated" else task},
            "spec_core": {"task": task, "dataset": {"repo": "o/r", "config": "ground_truth",
                                                    "revision": "rev-a", "interim_labels": None,
                                                    "near_gold_labels": None}},
            "dataset": {"repo": "o/r", "revision": "rev-a", "revision_resolved": "rev-a", "rows": len(truth),
                        "sha256": "old", "metadata": {"source": "huggingface"}},
            "scoring_hotfixes": {"fixes": [{"id": "SHF-007"}]}}
    (run / "spec.lock.json").write_text(json.dumps(lock), encoding="utf-8")
    (run / "dataset.jsonl").write_text("".join(json.dumps(r) + "\n" for r in truth), encoding="utf-8")
    (run / "items.jsonl").write_text("".join(json.dumps(i) + "\n" for i in items), encoding="utf-8")
    (run / "checkpoint.json").write_text(json.dumps({"state": state}), encoding="utf-8")
    (run / "events.jsonl").write_text(json.dumps({"event": "start", "ts": "2026-11-19T00:00:00Z"}) + "\n",
                                      encoding="utf-8")
    return run


def _truth_file(tmp_path: Path, rows: list[dict]) -> Path:
    path = tmp_path / "truth.jsonl"
    path.write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")
    return path


def test_a_moved_label_rescores_the_stored_answer_into_a_derived_run(tmp_path):
    run = _run(tmp_path)
    before = {p.name: p.read_bytes() for p in run.iterdir()}
    # The new truth says DOC-2 is a contract: the stored answer "contract" is now right.
    truth = _truth_file(tmp_path, [_row("DOC-1", "contract"), _row("DOC-2", "contract")])
    report = rs.rescore(run, dataset_file=truth, out=tmp_path / "out")

    out = Path(report["out"])
    assert {p.name: p.read_bytes() for p in run.iterdir()} == before  # the source is never written
    items = [json.loads(line) for line in (out / "items.jsonl").read_text().splitlines()]
    assert [i["score"]["match"] for i in items] == [1.0, 1.0]
    assert [i["score_original"]["match"] for i in items] == [1.0, 0.0]
    assert all(i["rescored"] for i in items)
    m = report["digest"]["metrics"]["match"]
    assert (m["before"], m["after"], m["paired_delta"], m["changed"]) == (0.5, 1.0, 0.5, 1)
    assert report["digest"]["truth_changes"]["label_moves"] == {"class correspondence -> contract": 1}

    lock = json.loads((out / "spec.lock.json").read_text())
    assert lock["lock_kind"] == "rescore.lock" and lock["run_id"] == "out"
    assert lock["rescore"]["source_run"] == "run-a" and lock["rescore"]["source_dataset"]["sha256"] == "old"
    assert lock["dataset"]["rows"] == 2 and lock["dataset"]["sha256"] != "old"
    assert [json.loads(line)["id"] for line in (out / "dataset.jsonl").read_text().splitlines()] == ["DOC-1", "DOC-2"]
    assert (out / "events.jsonl").is_file() and (out / "rescore.json").is_file()


def test_a_rescore_of_a_rescore_keeps_the_first_score(tmp_path):
    run = _run(tmp_path)
    first = rs.rescore(run, dataset_file=_truth_file(tmp_path, [_row("DOC-1", "contract"), _row("DOC-2", "contract")]),
                       out=tmp_path / "one")
    second = rs.rescore(first["out"], dataset_file=tmp_path / "truth.jsonl", out=tmp_path / "two")
    items = [json.loads(line) for line in (Path(second["out"]) / "items.jsonl").read_text().splitlines()]
    assert [i["score_original"]["match"] for i in items] == [1.0, 0.0]


def test_duplicate_replacement_truth_is_refused_without_writing_a_derived_run(tmp_path):
    run = _run(tmp_path)
    truth = _truth_file(tmp_path, [_row("DOC-1", "contract"), _row("DOC-1", "correspondence")])
    before = {p.name: p.read_bytes() for p in run.iterdir()}
    out = tmp_path / "out"
    with pytest.raises(ValueError, match="duplicate document id"):
        rs.rescore(run, dataset_file=truth, out=out)
    assert not out.exists()
    assert {p.name: p.read_bytes() for p in run.iterdir()} == before


def test_errored_items_are_carried_not_scored(tmp_path):
    run = _run(tmp_path, items=[
        {"item_id": "DOC-1", "ok": True, "pred": {"doc_type": "contract"}, "score": {"match": 1.0}},
        {"item_id": "DOC-2", "ok": False, "error": "timeout", "pred": None, "score": None},
    ])
    report = rs.rescore(run, dataset_file=_truth_file(tmp_path, [_row("DOC-1", "contract"), _row("DOC-2", "contract")]),
                        out=tmp_path / "out")
    assert (report["digest"]["rescored"], report["digest"]["carried"]) == (1, 1)
    errored = json.loads((Path(report["out"]) / "items.jsonl").read_text().splitlines()[1])
    assert errored["score"] is None and "score_original" not in errored and "rescored" not in errored


def test_a_document_the_new_truth_lacks_stops_the_rescore_unless_allowed(tmp_path):
    run = _run(tmp_path)
    truth = _truth_file(tmp_path, [_row("DOC-1", "contract")])
    with pytest.raises(rs.RescoreError, match="1 of 2 documents are not in the new truth"):
        rs.rescore(run, dataset_file=truth, out=tmp_path / "out")
    assert not (tmp_path / "out").exists()
    report = rs.rescore(run, dataset_file=truth, out=tmp_path / "out", allow_missing=True)
    assert report["missing"] == ["DOC-2"]
    assert [json.loads(line)["item_id"] for line in (Path(report["out"]) / "items.jsonl").read_text().splitlines()] == ["DOC-1"]


def test_dry_run_writes_nothing_and_existing_out_needs_force(tmp_path):
    run = _run(tmp_path)
    truth = _truth_file(tmp_path, [_row("DOC-1", "contract"), _row("DOC-2", "contract")])
    report = rs.rescore(run, dataset_file=truth, out=tmp_path / "out", dry_run=True)
    assert report["dry_run"] and not (tmp_path / "out").exists()
    rs.rescore(run, dataset_file=truth, out=tmp_path / "out")
    with pytest.raises(rs.RescoreError, match="exists; --force replaces it"):
        rs.rescore(run, dataset_file=truth, out=tmp_path / "out")
    rs.rescore(run, dataset_file=truth, out=tmp_path / "out", force=True)


def test_refusals(tmp_path):
    truth = _truth_file(tmp_path, [_row("DOC-1", "contract"), _row("DOC-2", "contract")])
    run = _run(tmp_path)
    with pytest.raises(rs.RescoreError, match="never rewrites its source"):
        rs.rescore(run, dataset_file=truth, out=run)
    with pytest.raises(rs.RescoreError, match="not both"):
        rs.rescore(run, dataset_file=truth, revision="v9.3", out=tmp_path / "x")
    live = _run(tmp_path, name="live", state="running")
    with pytest.raises(rs.RescoreError, match="'running'"):
        rs.rescore(live, dataset_file=truth, out=tmp_path / "y")
    odd = _run(tmp_path, name="odd", task="local_vs_api")
    with pytest.raises(rs.RescoreError, match="no per-document scorer"):
        rs.rescore(odd, dataset_file=truth, out=tmp_path / "z")
    with pytest.raises(rs.RescoreError, match="no items to re-score in the given ids"):
        rs.rescore(run, dataset_file=truth, ids={"DOC-9"}, out=tmp_path / "w")


def test_revision_reads_the_runs_documents_from_that_revisions_full_corpus(tmp_path):
    run = _run(tmp_path)
    seen = {}

    def loader(spec, ids):
        seen.update(revision=spec.revision, split=spec.split, ids=list(ids))
        return [_row("DOC-1", "contract"), _row("DOC-2", "contract")], {"source": "huggingface",
                                                                         "revision": spec.revision}

    report = rs.rescore(run, revision="v9.3", out=tmp_path / "out", truth_loader=loader)
    from mailroom_sandbox.job.spec import FAMILY_HF_REVISION

    # The tag maps to its commit with no Hub call; documents come from the whole corpus, not a draw.
    assert seen == {"revision": FAMILY_HF_REVISION, "split": "all", "ids": ["DOC-1", "DOC-2"]}
    assert report["digest"]["metrics"]["match"]["after"] == 1.0
    assert rs.render(report).splitlines()[0] == "rescore run-a -> out"


def test_ids_restrict_the_rescore(tmp_path):
    run = _run(tmp_path)
    report = rs.rescore(run, dataset_file=_truth_file(tmp_path, [_row("DOC-1", "contract"), _row("DOC-2", "contract")]),
                        ids={"DOC-2"}, out=tmp_path / "out")
    assert report["ids_restricted"] and report["digest"]["items"] == 1


def test_a_report_bundle_is_read_in_place(tmp_path):
    bundle = tmp_path / "bundle" / "i01"
    for sub in ("logs", "traces"):
        (bundle / sub).mkdir(parents=True)
    run = _run(tmp_path)
    (bundle / "logs" / "r.spec-lock.json").write_bytes((run / "spec.lock.json").read_bytes())
    (bundle / "traces" / "r.items.jsonl").write_bytes((run / "items.jsonl").read_bytes())
    files = rs.locate(bundle)
    assert set(files.files) == {"spec.lock.json", "items.jsonl"}
    report = rs.rescore(bundle, dataset_file=_truth_file(tmp_path, [_row("DOC-1", "contract"),
                                                                   _row("DOC-2", "contract")]),
                        out=tmp_path / "out")
    assert report["digest"]["rescored"] == 2
    with pytest.raises(rs.RescoreError, match="no spec.lock.json"):
        rs.locate(tmp_path / "bundle")


def test_the_derived_run_loads_as_a_sorter_arm_on_the_new_truth(tmp_path):
    from mailroom_sandbox import sorter_arms

    run = _run(tmp_path)
    lock = json.loads((run / "spec.lock.json").read_text())
    lock["agent_assignments"] = {"sorter": {"model": "m"}}
    (run / "spec.lock.json").write_text(json.dumps(lock))

    def loader(spec, ids):
        rows = [{**_row("DOC-1", "contract"), "source_revision": "rev-b"},
                {**_row("DOC-2", "contract"), "source_revision": "rev-b"}]
        return rows, {"source": "huggingface", "revision": "rev-b", "revision_resolved": "rev-b"}

    report = rs.rescore(run, revision="rev-b", out=tmp_path / "out", truth_loader=loader)
    arm = sorter_arms.load_arm(report["out"])
    assert arm.revision == "rev-b" and arm.truth["DOC-2"] == ("contract", None)


def test_the_cli_prints_the_digest(tmp_path, capsys):
    from mailroom_sandbox import cli

    run = _run(tmp_path)
    truth = _truth_file(tmp_path, [_row("DOC-1", "contract"), _row("DOC-2", "contract")])
    assert cli.main(["rescore", str(run), "--dataset-file", str(truth), "--out", str(tmp_path / "out")]) == 0
    out = capsys.readouterr().out
    assert "match" in out and "wrote" in out
    assert cli.main(["rescore", str(run), "--dataset-file", str(truth), "--out", str(tmp_path / "out")]) == 2
    assert "exists" in capsys.readouterr().err


def _repo_split(name: str) -> tuple[Path, str]:
    from mailroom_sandbox.paths import repo_root

    split = repo_root() / "config" / "splits" / name
    return split, json.loads((split / "manifest.json").read_text())["dataset"]["revision"]


def _drawn_from(tmp_path: Path, split: str, **kw) -> Path:
    """A run on ``split``'s revision whose lock names that split's dev exclude file."""
    _, rev = _repo_split(split)
    truth = [{**_row("DOC-1", "contract"), "source_revision": rev},
             {**_row("DOC-2", "correspondence"), "source_revision": rev}]
    run = _run(tmp_path, truth=truth, **kw)
    lock = json.loads((run / "spec.lock.json").read_text())
    lock["dataset"].update(revision=rev, revision_resolved=rev,
                           exclude_ids_file=f"config/splits/{split}/dev.exclude.ids")
    lock["agent_assignments"] = {"sorter": {"model": "m"}}
    (run / "spec.lock.json").write_text(json.dumps(lock))
    return run


def _loader_on(split: str):
    _, rev = _repo_split(split)

    def loader(spec, ids):
        rows = [{**_row("DOC-1", "contract"), "source_revision": rev},
                {**_row("DOC-2", "contract"), "source_revision": rev}]
        return [r for r in rows if r["id"] in set(ids)], {"source": "huggingface", "revision": rev,
                                                          "revision_resolved": rev}
    return loader


def test_a_rescore_to_another_revision_drops_the_old_split_and_the_gold_audit_follows(tmp_path):
    """runbook-v1 (v9.1) and runbook-v2 (v9.3) assign sets differently (a v1 dev document can be
    v2 held-out), so a v9.3 rescore must not keep the v1 split file: the audit then resolves the
    split and registry of the new revision, and its set checks are v2's."""
    from mailroom_sandbox import gold_audit as ga
    from mailroom_sandbox.paths import repo_root

    run = _drawn_from(tmp_path, "runbook-v1")
    moved = rs.rescore(run, revision="v9.3", out=tmp_path / "v93", truth_loader=_loader_on("runbook-v2"))
    lock = json.loads((Path(moved["out"]) / "spec.lock.json").read_text())
    assert "exclude_ids_file" not in lock["dataset"]
    assert lock["rescore"]["source_dataset"]["exclude_ids_file"] == "config/splits/runbook-v1/dev.exclude.ids"
    rows = [json.loads(line) for line in (Path(moved["out"]) / "dataset.jsonl").read_text().splitlines()]
    root = repo_root()
    assert ga.resolve_inputs(Path(moved["out"]), rows) == (root / "config/splits/runbook-v2",
                                                           root / "config/extraction/subclass_schemas.json")

    same = rs.rescore(run, out=tmp_path / "same", truth_loader=_loader_on("runbook-v1"))
    lock = json.loads((Path(same["out"]) / "spec.lock.json").read_text())
    assert lock["dataset"]["exclude_ids_file"] == "config/splits/runbook-v1/dev.exclude.ids"
    rows = [json.loads(line) for line in (Path(same["out"]) / "dataset.jsonl").read_text().splitlines()]
    assert ga.resolve_inputs(Path(same["out"]), rows)[0] == root / "config/splits/runbook-v1"


def test_a_gold_audit_sheet_builds_from_a_rescored_run(tmp_path):
    from mailroom_sandbox import gold_audit as ga

    split, _ = _repo_split("runbook-v2")
    dev = sorted(json.loads(line)["id"] for line in (split / "assignments.jsonl").read_text().splitlines()
                 if json.loads(line)["set"] == "dev")[:2]
    rev = _repo_split("runbook-v2")[1]
    truth = [{**_row(dev[0], "contract"), "source_revision": rev},
             {**_row(dev[1], "correspondence"), "source_revision": rev}]
    run = _run(tmp_path, truth=truth, items=[
        {"item_id": dev[0], "ok": True, "pred": {"doc_type": "contract"}, "score": {"match": 1.0}},
        {"item_id": dev[1], "ok": True, "pred": {"doc_type": "contract"}, "score": {"match": 0.0}}])
    out = rs.rescore(run, dataset_file=_truth_file(tmp_path, truth), out=tmp_path / "out")["out"]
    sheet = ga.build_sheet(Path(out), "sorter", seed=1)
    assert sheet.digest["documents"] == 2 and [r["doc_id"] for r in sheet.rows] == [dev[1]]


def test_an_original_run_pairs_with_a_rescore_only_on_the_same_revision(tmp_path):
    """Original vs. its own rescore pairs while the revision and labels are the same (a scorer-drift
    check); moved labels or another revision are other truth and are refused; two arms rescored to
    the same revision pair."""
    from mailroom_sandbox import sorter_arms

    a = _drawn_from(tmp_path, "runbook-v1", name="arm-a")
    b = _drawn_from(tmp_path, "runbook-v1", name="arm-b")
    original = [json.loads(line) for line in (a / "dataset.jsonl").read_text().splitlines()]
    meta = {k: json.loads((a / "spec.lock.json").read_text())["dataset"][k] for k in ("revision", "revision_resolved")}
    drift = rs.rescore(a, out=tmp_path / "a-drift", truth_loader=lambda spec, ids: (original, meta))["out"]
    assert sorter_arms.pair([sorter_arms.load_arm(a), sorter_arms.load_arm(drift)]) == ["DOC-1", "DOC-2"]
    moved = rs.rescore(a, out=tmp_path / "a-moved", truth_loader=_loader_on("runbook-v1"))["out"]
    with pytest.raises(sorter_arms.ArmError, match="the truth differs between runs"):
        sorter_arms.pair([sorter_arms.load_arm(a), sorter_arms.load_arm(moved)])

    a93 = rs.rescore(a, revision="v9.3", out=tmp_path / "a93", truth_loader=_loader_on("runbook-v2"))["out"]
    b93 = rs.rescore(b, revision="v9.3", out=tmp_path / "b93", truth_loader=_loader_on("runbook-v2"))["out"]
    with pytest.raises(sorter_arms.ArmError, match="dataset revisions differ"):
        sorter_arms.pair([sorter_arms.load_arm(a), sorter_arms.load_arm(a93)])
    arms = [sorter_arms.load_arm(a93), sorter_arms.load_arm(b93)]
    assert sorter_arms.pair(arms) == ["DOC-1", "DOC-2"]
    assert all(arm.split_dir is None for arm in arms)  # resolved from v9.3, not the v1 file


def test_the_derived_run_carries_run_level_scores(tmp_path):
    run = _run(tmp_path, items=[
        {"item_id": "DOC-1", "ok": True, "pred": {"doc_type": "contract"}, "score": {"match": 1.0}},
        {"item_id": "DOC-2", "ok": False, "error": "timeout", "pred": None, "score": None}])
    report = rs.rescore(run, dataset_file=_truth_file(tmp_path, [_row("DOC-1", "contract"), _row("DOC-2", "contract")]),
                        out=tmp_path / "out")
    scores = json.loads((Path(report["out"]) / "scores.json").read_text())
    assert scores == report["scores"]
    assert (scores["items"], scores["scored"], scores["unscored"]) == (2, 1, 1)
    assert scores["raw_dojo"]["means"]["match"] == {"n": 1, "mean": 1.0}
    assert scores["raw_dojo"]["by_class"]["contract"]["match"]["n"] == 1
    # SHF-005: the timed-out item stays in the headline denominator as a 0.
    assert scores["means"]["match"] == {"n": 2, "mean": 0.5}
    assert scores["by_class"]["contract"]["match"]["n"] == 2
    assert (scores["failed"], scores["failed_scored_zero"], scores["scoring_hotfixes"]) == (1, 1, ["SHF-005"])
    assert scores["scoring_hotfixes_changed"] == ["match"] and scores["headline_basis"]["raw_key"] == "raw_dojo"


def test_run_scores_scores_a_failed_item_zero_on_its_class_keys_only(monkeypatch):
    from mailroom_sandbox import scoring_hotfixes as sh

    truth = {"A": _row("A", "contract"), "B": _row("B", "contract"), "C": _row("C", "correspondence"),
             "D": _row("D", "correspondence")}
    items = [{"item_id": "A", "ok": True, "score": {"match": 1.0, "overall_extraction_score": 0.8, "n_fields": 5}},
             {"item_id": "B", "ok": False, "error": "timeout", "score": None},
             {"item_id": "C", "ok": True, "score": {"match": 1.0}},
             {"item_id": "D", "ok": False, "error": "parse", "score": {"match": 0.0}, "score_original": {"match": 0.0}}]
    scores = rs.run_scores(items, truth)
    assert scores["means"]["match"] == {"n": 4, "mean": 0.5}
    assert scores["means"]["overall_extraction_score"] == {"n": 2, "mean": 0.4}
    assert scores["means"]["n_fields"] == {"n": 1, "mean": 5.0}  # not a headline key: never zero-filled
    assert scores["by_class"]["correspondence"] == {"match": {"n": 2, "mean": 0.5}}
    assert scores["raw_dojo"]["means"]["match"] == {"n": 2, "mean": 1.0}
    # A stale SHF-005 (its target changed) leaves the headline on the raw means.
    monkeypatch.setattr(sh, "current_ids", lambda: frozenset())
    assert rs.run_scores(items, truth)["means"] == scores["raw_dojo"]["means"]


def test_run_scores_without_failures_names_no_fix():
    scores = rs.run_scores([{"item_id": "A", "ok": True, "score": {"match": 1.0}}], {"A": _row("A", "contract")})
    assert scores["means"] == scores["raw_dojo"]["means"]
    assert (scores["scoring_hotfixes"], scores["scoring_hotfixes_changed"], scores["failed"]) == ([], [], 0)


def test_agent_truth_keys_survive_into_the_rescore(tmp_path):
    """pdf_transcriber scores against ``expected_snippet``; a truth file normalized to the corpus
    shape would drop it and match any non-empty transcription."""
    truth = [{"id": "pdf_hello", "doc_text": "", "expected_snippet": "SANDBOX PDF"},
             {"id": "pdf_other", "doc_text": "", "expected_snippet": "INVOICE 42"}]
    run = _run(tmp_path, task="pdf_transcriber", truth=truth, items=[
        {"item_id": "pdf_hello", "ok": True, "pred": {"markdown": "# SANDBOX PDF"}, "score": {"match": 1.0}},
        {"item_id": "pdf_other", "ok": True, "pred": {"markdown": "something else"}, "score": {"match": 0.0}}])
    report = rs.rescore(run, dataset_file=_truth_file(tmp_path, truth), out=tmp_path / "out")
    items = [json.loads(line) for line in (Path(report["out"]) / "items.jsonl").read_text().splitlines()]
    assert [i["score"]["match"] for i in items] == [1.0, 0.0]
    rows = [json.loads(line) for line in (Path(report["out"]) / "dataset.jsonl").read_text().splitlines()]
    assert [r["expected_snippet"] for r in rows] == ["SANDBOX PDF", "INVOICE 42"]


def test_out_may_not_contain_or_sit_inside_the_source_even_with_force(tmp_path):
    run = _run(tmp_path)
    truth = _truth_file(tmp_path, [_row("DOC-1", "contract"), _row("DOC-2", "contract")])
    before = sorted(p.name for p in run.parent.iterdir())
    for out in (run.parent, tmp_path, run / "nested"):
        with pytest.raises(rs.RescoreError, match="never rewrites its source"):
            rs.rescore(run, dataset_file=truth, out=out, force=True)
    assert sorted(p.name for p in run.parent.iterdir()) == before and (run / "items.jsonl").is_file()
    assert rs.rescore(run, dataset_file=truth, out=tmp_path / "sibling")["digest"]["rescored"] == 2


def test_a_derived_run_remembers_the_overlays_its_truth_was_built_with(tmp_path):
    run = _run(tmp_path)
    lock = json.loads((run / "spec.lock.json").read_text())
    lock["spec_core"]["dataset"]["interim_labels"] = "sha-of-interim"
    (run / "spec.lock.json").write_text(json.dumps(lock))
    assert rs.truth_spec(lock, dataset_file="x.jsonl").interim_labels
    truth = _truth_file(tmp_path, [_row("DOC-1", "contract"), _row("DOC-2", "contract")])
    out = rs.rescore(run, dataset_file=truth, overlays="none", out=tmp_path / "out")["out"]
    derived = json.loads((Path(out) / "spec.lock.json").read_text())
    assert derived["rescore"]["overlays_effective"] == {"interim_labels": False, "near_gold_labels": False}
    assert derived["spec_core"]["dataset"]["interim_labels"] == "sha-of-interim"  # provenance kept
    # Re-scoring the derived run "as it was" applies no overlay, not the source's interim labels.
    assert not rs.truth_spec(derived, dataset_file="x.jsonl").interim_labels


def test_a_local_truth_file_takes_the_revision_its_rows_carry(tmp_path):
    from mailroom_sandbox import sorter_arms

    run = _run(tmp_path)
    lock = json.loads((run / "spec.lock.json").read_text())
    lock["agent_assignments"] = {"sorter": {"model": "m"}}
    (run / "spec.lock.json").write_text(json.dumps(lock))
    rows = [{**_row("DOC-1", "contract"), "source_revision": "rev-b"},
            {**_row("DOC-2", "contract"), "source_revision": "rev-b"}]
    out = rs.rescore(run, dataset_file=_truth_file(tmp_path, rows), out=tmp_path / "out")["out"]
    derived = json.loads((Path(out) / "spec.lock.json").read_text())
    assert (derived["dataset"]["revision"], derived["dataset"]["revision_resolved"]) == ("rev-b", "rev-b")
    assert sorter_arms.load_arm(out).revision == "rev-b"  # was refused: rows rev-b, lock "offline"


# --------------------------------------------------------------------------- core field sets (SHF-035)


def _insurance_truth(doc_id: str) -> dict:
    return {**_row(doc_id, "insurance_claim", "auto"),
            "expected_fields": {"claim_number": "C-1", "policy_number": "P-1", "adjuster": "Jane Adjuster",
                                "claim_type": "Auto"}}


_FULL_ANSWER = {"claim_number": "C-1", "policy_number": "P-1", "adjuster": "Wrong Person", "claim_type": "Property"}


def _pipeline_item(doc_id: str, *, subclass: str = "auto", confidence: float = 0.99,
                   requested: list[str] | None = None, ok: bool = True) -> dict:
    pred = {"doc_type": "insurance_claim", "doc_subclass": subclass, "classification_confidence": confidence,
            "stage": "archived", "extracted_data": dict(_FULL_ANSWER)}
    if requested is not None:
        pred.update(schema_fields_requested=requested, core_fields="v1")
    return {"item_id": doc_id, "ok": ok, "pred": pred if ok else None, "score": {"match": 1.0}}


def _pipeline_run(tmp_path: Path, items: list[dict], name: str) -> Path:
    return _run(tmp_path, task="pipeline", name=name, items=items,
                truth=[_insurance_truth(i["item_id"]) for i in items])


def _score_of(report: dict, doc_id: str) -> dict:
    lines = (Path(report["out"]) / "items.jsonl").read_text().splitlines()
    return next(json.loads(line) for line in lines if json.loads(line)["item_id"] == doc_id)


def _truth_for(tmp_path: Path, ids: list[str]) -> Path:
    return _truth_file(tmp_path, [_insurance_truth(i) for i in ids])


def test_rescore_fields_core_v1(tmp_path):
    run = _pipeline_run(tmp_path, [_pipeline_item("DOC-1")], "full")
    truth = _truth_for(tmp_path, ["DOC-1"])
    full = rs.rescore(run, dataset_file=truth, out=tmp_path / "full-out")
    core = rs.rescore(run, dataset_file=truth, fields="core_v1", out=tmp_path / "core-out")

    # The wrong non-core answers (adjuster, back-filled claim_type) are scored on the full schema, not on core.
    assert _score_of(full, "DOC-1")["score"]["overall_extraction_score"] < 1.0
    item = _score_of(core, "DOC-1")
    assert item["score"]["overall_extraction_score"] == 1.0
    assert item["pred"]["schema_fields_requested"] == ["claim_number", "claimed_amount", "date_filed", "date_of_loss",
                                                       "insured_party", "insurer", "policy_number"]
    assert item["pred"]["core_fields"] == "v1"
    assert item["pred"]["schema_fields_class"] == "insurance_claim"  # the class the record was set up for
    assert item["score_original"] == {"match": 1.0}
    # The option and the core list it read are recorded in rescore.json and the derived lock.
    used = core["fields"]
    assert used["option"] == "fields" and used["fields"] == "core_v1" and used["core_marker"] == "v1"
    assert len(used["core_list_sha256"]) == 64
    assert json.loads((Path(core["out"]) / "rescore.json").read_text())["fields"] == used
    assert json.loads((Path(core["out"]) / "spec.lock.json").read_text())["rescore"]["fields"] == used
    assert "fields" not in full and "fields" not in json.loads((Path(full["out"]) / "spec.lock.json").read_text())["rescore"]
    # The source answer is never rewritten.
    assert "core_fields" not in json.loads((run / "items.jsonl").read_text().splitlines()[0])["pred"]


def test_rescore_fields_from_run(tmp_path):
    # In the other run DOC-2 was a fallback (no add-on) and DOC-1 confident (one extra field recorded).
    other = _pipeline_run(tmp_path, [
        _pipeline_item("DOC-1", requested=["claim_number", "adjuster"]),
        _pipeline_item("DOC-2", requested=["claim_number"])], "other")
    run = _pipeline_run(tmp_path, [_pipeline_item("DOC-1"), _pipeline_item("DOC-2")], "full")
    report = rs.rescore(run, dataset_file=_truth_for(tmp_path, ["DOC-1", "DOC-2"]), fields_from=other,
                        out=tmp_path / "out")
    one, two = _score_of(report, "DOC-1"), _score_of(report, "DOC-2")
    assert one["pred"]["schema_fields_requested"] == ["claim_number", "adjuster"]
    assert two["pred"]["schema_fields_requested"] == ["claim_number"] and two["pred"]["core_fields"] == "v1"
    # DOC-2 keeps only claim_number (right); DOC-1's extra adjuster is wrong here, so it scores lower.
    assert two["score"]["overall_extraction_score"] == 1.0
    assert one["score"]["overall_extraction_score"] < 1.0
    assert report["fields"]["option"] == "fields_from" and report["fields"]["from_run"] == "other"


def test_fields_from_refuses_unshared_documents(tmp_path, capsys):
    from mailroom_sandbox import cli

    other = _pipeline_run(tmp_path, [_pipeline_item("DOC-1", requested=["claim_number"]),
                                     _pipeline_item("DOC-3")], "other")  # DOC-3: no record; DOC-2: absent
    run = _pipeline_run(tmp_path, [_pipeline_item(i) for i in ("DOC-1", "DOC-2", "DOC-3")], "full")
    truth = _truth_for(tmp_path, ["DOC-1", "DOC-2", "DOC-3"])
    with pytest.raises(rs.RescoreError, match=r"2 documents.*unshared.*DOC-2, DOC-3"):
        rs.rescore(run, dataset_file=truth, fields_from=other, out=tmp_path / "out")
    assert not (tmp_path / "out").exists()
    argv = ["rescore", str(run), "--dataset-file", str(truth), "--fields-from", str(other), "--out", str(tmp_path / "out")]
    assert cli.main(argv) == 2
    assert "DOC-2, DOC-3" in capsys.readouterr().err
    assert not (tmp_path / "out").exists()


def test_fields_from_checks_records_only_for_documents_in_the_new_truth(tmp_path):
    # DOC-2 leaves the new truth under --allow-missing, so its missing record in the other run is no refusal;
    # a retained document without a record still stops the rescore.
    other = _pipeline_run(tmp_path, [_pipeline_item("DOC-1", requested=["claim_number"])], "other")
    run = _pipeline_run(tmp_path, [_pipeline_item("DOC-1"), _pipeline_item("DOC-2")], "full")
    report = rs.rescore(run, dataset_file=_truth_for(tmp_path, ["DOC-1"]), fields_from=other, allow_missing=True,
                        out=tmp_path / "out")
    assert _score_of(report, "DOC-1")["pred"]["schema_fields_requested"] == ["claim_number"]
    with pytest.raises(rs.RescoreError, match=r"1 documents.*unshared.*DOC-2"):
        rs.rescore(run, dataset_file=_truth_for(tmp_path, ["DOC-1", "DOC-2"]), fields_from=other,
                   allow_missing=True, out=tmp_path / "out2")
    assert not (tmp_path / "out2").exists()


def test_fields_options_are_refused(tmp_path, capsys):
    from mailroom_sandbox import cli

    run = _pipeline_run(tmp_path, [_pipeline_item("DOC-1")], "full")
    truth = _truth_for(tmp_path, ["DOC-1"])
    with pytest.raises(rs.RescoreError, match="--fields or --fields-from, not both"):
        rs.rescore(run, dataset_file=truth, fields="core_v1", fields_from=run, out=tmp_path / "a")
    with pytest.raises(rs.RescoreError, match=r"--fields 'core_v3': expected one of \['core_v1', 'core_v2'\]"):
        rs.rescore(run, dataset_file=truth, fields="core_v3", out=tmp_path / "b")
    # Only a pipeline run is scored on a requested set.
    sorter = _run(tmp_path, name="sorter")
    with pytest.raises(rs.RescoreError, match="pipeline run's extraction"):
        rs.rescore(sorter, dataset_file=_truth_file(tmp_path, [_row("DOC-1", "contract"), _row("DOC-2", "contract")]),
                   fields="core_v1", out=tmp_path / "c")
    base = ["rescore", str(run), "--dataset-file", str(truth)]
    assert cli.main([*base, "--fields", "core_v1", "--fields-from", str(run), "--out", str(tmp_path / "d")]) == 2
    assert "not both" in capsys.readouterr().err
    with pytest.raises(SystemExit):
        cli.main([*base, "--fields", "core_v3", "--out", str(tmp_path / "e")])
    assert not any((tmp_path / n).exists() for n in "abcde")


def test_failed_items_are_carried_under_a_field_set(tmp_path):
    run = _pipeline_run(tmp_path, [_pipeline_item("DOC-1"), _pipeline_item("DOC-2", ok=False)], "full")
    other = _pipeline_run(tmp_path, [_pipeline_item("DOC-1", requested=["claim_number"])], "other")
    for options in ({"fields": "core_v1"}, {"fields_from": other}):
        report = rs.rescore(run, dataset_file=_truth_for(tmp_path, ["DOC-1", "DOC-2"]), out=tmp_path / "out",
                            force=True, **options)
        assert (report["digest"]["rescored"], report["digest"]["carried"]) == (1, 1)  # DOC-2 needs no record


def _live_record(sx, state):
    from mailroom_sandbox import schema_extensions as ext
    from mailroom_sandbox.job import call_guard

    with call_guard.document() as scope:
        sx.record_choice(state)
        return scope.get(ext.REQUESTED_KEY), scope.get(ext.CORE_KEY), scope.get(ext.CLASS_KEY)


@pytest.mark.parametrize(("doc_type", "sub", "confidence", "unlisted"), [
    ("corporate_record", "articles_of_incorporation", 0.99, False),    # confident: core plus the add-on
    ("corporate_record", "articles_of_incorporation", 0.2, False),     # low confidence: class core alone
    ("corporate_record", "articles_of_incorporation", None, False),    # missing confidence
    ("corporate_record", "not_a_subclass", 0.99, False),               # unlisted subclass
    ("insurance_claim", "auto", 0.99, False),
    ("insurance_claim", "other", 0.99, False),                         # fallback subclass
    ("insurance_claim", "", 0.99, False),
    ("insurance_claim", None, 0.99, False),
    ("insurance_claim", "auto", 0.99, True),                           # a class the core list lacks: base schema
    ("contract", "license", 0.99, False),                              # cuad_clauses track, not maud
    ("contract", "unknown", 0.99, False),
    ("merger_agreement", "all_cash", 0.99, False),                     # maud_clauses track, not cuad
    ("merger_agreement", "unknown", 0.99, False),
    ("merger_agreement", "all_cash", 0.1, False),
    ("merger_agreement", "all_stock", 0.99, False),                    # the all_stock exclude applies
    ("merger_agreement", "all_stock", 0.1, False),                     # a fallback keeps the class core
    ("not_a_class", "x", 0.99, False),                                 # no specialist schema: no record at all
])
@pytest.mark.parametrize("version", ["v1", "v2"])
def test_rescore_core_v1_matches_live_record(doc_type, sub, confidence, unlisted, version):
    """--fields core_v1 (core_v2) gives each document the set and marker record_choice writes for the same
    state under that list version."""
    from mailroom_sandbox import core_fields, runtime
    from mailroom_sandbox import subclass_extraction as sx
    from mailroom_sandbox import subclass_fields as sf

    runtime.activate(load_env_file=False)
    lists = core_fields.read_core_fields(core_fields.list_path(version))[0]
    if unlisted:
        lists = {**lists, "classes": {k: v for k, v in lists["classes"].items() if k != doc_type}}
    key = "contract_subtype" if doc_type == "contract" else "doc_subclass"
    state = {"doc_id": "d1", "doc_type": doc_type, key: sub, "classification_confidence": confidence}
    sx.deactivate()
    try:
        sx.activate(sf.load_field_lists(), sha256=sf.field_lists_sha256(), guide=False, core=lists)
        live, marker, live_class = _live_record(sx, state)
    finally:
        sx.deactivate()
    rescored = rs._with_record(state, sx.core_requested_for(state, lists), sx.state_class(state)[0],
                               marker=version)
    from mailroom_sandbox import schema_extensions as ext

    assert rescored.get(ext.REQUESTED_KEY) == live
    assert rescored.get(ext.CORE_KEY) == marker
    assert marker in (None, version)
    assert rescored.get(ext.CLASS_KEY) == live_class
    assert (live is None) == (doc_type == "not_a_class")


def test_rescore_fields_from_carries_the_stored_class(tmp_path):
    """A document the other run misread as correspondence is scored on its true class's core: a zero, not None."""
    misread = _pipeline_item("DOC-1", requested=["communication_date", "recipient", "sender"])
    misread["pred"]["schema_fields_class"] = "correspondence"
    other = _pipeline_run(tmp_path, [misread], "other")
    run = _pipeline_run(tmp_path, [_pipeline_item("DOC-1")], "full")
    report = rs.rescore(run, dataset_file=_truth_for(tmp_path, ["DOC-1"]), fields_from=other, out=tmp_path / "out")
    item = _score_of(report, "DOC-1")
    assert item["pred"]["schema_fields_class"] == "correspondence"
    # scored on the claim's class core: claim_number and policy_number are right, adjuster is not requested
    assert item["score"]["overall_extraction_score"] == 1.0
    assert item["score"]["subclass_unscored"] == {"claim_type": "not_requested", "adjuster": "not_requested"}


def test_rescore_fields_core_v1_scores_a_merger_fallback_rows_agreement_date(tmp_path):
    """A full run's merger fallback recorded no extension request; the core set asks for agreement_date.

    The rescore scores what its record says was requested, so the extension record must follow the
    installed field set: otherwise SHF-025 drops the date before SHF-035 scores the core fields.
    """
    truth = {**_row("DOC-M", "merger_agreement", "unknown"),
             "expected_fields": {"parties": ["Alpha Corp", "Beta Inc"], "agreement_date": "2020-01-02"}}
    pred = {"doc_type": "merger_agreement", "doc_subclass": "unknown", "classification_confidence": 0.99,
            "stage": "archived", "schema_extensions_requested": [],
            "extracted_data": {"parties": ["Alpha Corp", "Beta Inc"], "agreement_date": "2020-01-02"}}
    run = _run(tmp_path, task="pipeline", name="full-merger", truth=[truth],
               items=[{"item_id": "DOC-M", "ok": True, "pred": pred, "score": {"match": 1.0}}])
    core = rs.rescore(run, dataset_file=_truth_file(tmp_path, [truth]), fields="core_v1", out=tmp_path / "out")

    item = _score_of(core, "DOC-M")
    assert "agreement_date" in item["pred"]["schema_fields_requested"]
    assert item["pred"]["schema_extensions_requested"] == ["agreement_date"]
    assert item["score"]["field_scores"]["agreement_date"] == 1.0
    # The source answer keeps its own record.
    stored = json.loads((run / "items.jsonl").read_text().splitlines()[0])["pred"]
    assert stored["schema_extensions_requested"] == []


def test_fields_core_v1_uses_the_source_runs_locked_confidence_band():
    """The add-on follows the band the run was locked with, not the confidence config of the rescoring process."""
    pred = {"doc_type": "corporate_record", "doc_subclass": "indenture", "classification_confidence": 0.8}

    def requested(block):
        lock = {"task": "pipeline", "effective_confidence": block}
        fn, _ = rs.field_set_for(lock, fields="core_v1", fields_from=None, items=[])
        return fn("DOC-1", dict(pred))["schema_fields_requested"]

    assert "signatories" not in requested({"low": 0.9})  # live, 0.8 was below the locked band: a fallback (a family field)
    assert "signatories" in requested({"low": 0.7})
    # A per-class band overrides the global one, as in the taxonomy.
    assert "signatories" not in requested({"low": 0.5, "by_class": {"corporate_record": {"low": 0.85}}})


def test_a_null_class_band_falls_back_to_the_locked_global_band():
    low_for = rs._locked_low_band({"effective_confidence": {
        "low": 0.4, "by_class": {"contract": {"low": None}, "merger": {"low": 0.2}, "corporate": {"high": 0.9}}}})
    assert low_for("contract") == 0.4  # as the pipeline's get_confidence_thresholds skips a null override
    assert low_for("merger") == 0.2
    assert low_for("corporate") == 0.4
