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
