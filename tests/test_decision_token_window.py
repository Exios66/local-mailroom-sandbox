"""2.1.0 and 4.3.0 size the reviewer window from Luna's token context; nothing else changes."""

from __future__ import annotations

import pytest

from mailroom_sandbox import decision_backends as db

LUNA = "openai/gpt-6-luna-decisions"
# (new set, the parent it copies)
PAIRS = [("reviewer_decisions_v2.1.0", "reviewer_decisions_v2"),
         ("reviewer_decisions_v4.3.0", "reviewer_decisions_v4.2.0")]
LONGEST_CORPUS_DOCUMENT = 1_008_540  # a merger, characters (v9.3 text)


@pytest.mark.parametrize(("stem", "parent"), PAIRS)
def test_only_the_window_and_version_change(stem, parent):
    new, old = db.load_question_set(stem), db.load_question_set(parent)
    assert new["max_input_chars"] == 4_000_000
    assert old["max_input_chars"] < LONGEST_CORPUS_DOCUMENT
    skip = {"max_input_chars", "name", "version"}
    assert {k: v for k, v in new.items() if k not in skip} == {k: v for k, v in old.items() if k not in skip}
    assert db.decision_questions(new) == db.decision_questions(old)


@pytest.mark.parametrize(("stem", "_parent"), PAIRS)
def test_luna_reads_the_whole_longest_document(stem, _parent):
    qset = db.load_question_set(stem)
    question_chars = db.lane_question_chars("reviewer", qset)
    cap = db.decision_input_cap(LUNA, db.classify_window_chars(qset), question_chars=question_chars)
    assert cap == qset["max_input_chars"] >= LONGEST_CORPUS_DOCUMENT
    # The cap fits Luna's 1.05M-token context with the questions, at the code's token estimate.
    assert cap <= db.decision_window_chars(LUNA, question_chars=question_chars)


@pytest.mark.parametrize(("stem", "_parent"), PAIRS)
def test_a_smaller_window_model_is_still_clamped(stem, _parent):
    qset = db.load_question_set(stem)
    question_chars = db.lane_question_chars("reviewer", qset)
    room = db.decision_window_chars("typesafe/jev-1.14", question_chars=question_chars)
    assert room < qset["max_input_chars"]
    assert db.decision_input_cap("typesafe/jev-1.14", db.classify_window_chars(qset),
                                 question_chars=question_chars) == room


def test_wider_window_remains_a_candidate_until_calibrated():
    from pathlib import Path

    import yaml

    root = Path(__file__).resolve().parents[1]
    lineage = yaml.safe_load((root / "config/decisions/LINEAGE.yaml").read_text())
    entries = {v["version"]: v for v in lineage["versions"]}
    active = entries[lineage["production"]]
    assert lineage["production"] == "3.5.0"
    assert entries["2.0.0"]["status"] == "superseded"
    assert active["status"] in ("production", "frontrunner")
    assert entries["2.1.0"]["status"] == "candidate"
    assert entries["4.3.0"]["status"] == "draft"
    active_stem = Path(active["file"]).stem
    slices = list((root / "config/runs/production").glob("slice-*.yaml"))
    assert slices
    for path in slices:
        assert yaml.safe_load(path.read_text())["reviewer"]["questions"] == active_stem
    header = (root / "config/decisions" / entries["2.1.0"]["file"]).read_text().split("schema:")[0]
    assert "uncalibrated candidate" in header and "Production remains on" in header
    assert "the production set" not in header


def test_luna_runtime_window_tracks_authoritative_catalog_metadata(monkeypatch):
    from pathlib import Path

    import yaml

    root = Path(__file__).resolve().parents[1]
    catalog = yaml.safe_load((root / "config/decision_models.yaml").read_text())
    assert catalog["source"] == "https://openrouter.ai/api/v1/models?output_modalities=decisions"
    row = catalog["models"][LUNA]
    assert db.decision_model(LUNA)["context_length"] == row["context_length"]
    question_set = db.load_question_set("reviewer_decisions_v2.1.0")
    question_chars = db.lane_question_chars("reviewer", question_set)
    original = db.decision_input_cap(LUNA, question_set["max_input_chars"], question_chars=question_chars)
    # A catalog reduction must shrink the runtime cap; a hard-coded Luna window would fail.
    smaller = {**row, "context_length": row["context_length"] // 2}
    monkeypatch.setattr(db, "decision_catalog", lambda: {LUNA: smaller})
    assert db.decision_input_cap(LUNA, question_set["max_input_chars"], question_chars=question_chars) < original
