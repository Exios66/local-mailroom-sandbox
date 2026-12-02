"""Reviewer question set 3.5.0 and HF-062: the reviewer is built on the sorter handoff.

The handoff carries the sorter's reasoning (only to sets that list it), the class and subclass
definitions match the sorter's, and a continue_sorter_correct verdict keeps the sorter's subclass.
Network-free: the Decisions transport is stubbed.
"""
from __future__ import annotations

import pytest
import yaml

import mailroom_sandbox.dojo_source  # noqa: F401 — puts the vendored pipeline on the path
from mailroom_sandbox import decision_backends as db
from mailroom_sandbox import vendor_hotfixes as vh
from mailroom_sandbox.job.preflight import _sorter_answer, handoff_fields
from mailroom_sandbox.paths import config_dir

MODEL = "typesafe/jev-1.14"
REASONING = "Title reads 'Supply Agreement'; the operative terms are purchase orders and delivery."


def _raw(version: str) -> dict:
    return yaml.safe_load((config_dir() / "decisions" / f"reviewer_decisions_v{version}.yaml").read_text())


def _handoff(subclass: str = "supply", reasoning: str | None = REASONING) -> dict:
    return db.build_handoff("contract", subclass, 0.91, sorter_reasoning=reasoning)


@pytest.fixture
def transport(monkeypatch):
    """Stub the Decisions call: record each request body and answer with the scripted answers."""
    sent: list[dict] = []
    answers: dict = {}

    def post(body, **_kw):
        sent.append(body)
        return {"model": MODEL, "answers": dict(answers), "usage": {}}

    monkeypatch.setattr(db, "_post_decision", post)
    monkeypatch.setattr(db, "_record_usage", lambda *a, **k: None)
    monkeypatch.setattr(db, "_record_served", lambda *a, **k: None)
    return sent, answers


def _decide(version: str, handoff: dict | None):
    qset = db.load_question_set(f"reviewer_decisions_v{version}")
    return db.decide("Supply Agreement between A and B.", model=MODEL, questions=db.decision_questions(qset),
                     qset=qset, handoff=handoff)


def _answers(answers: dict, *, verdict: str, subclass: str, doc_type: str = "contract") -> None:
    answers.clear()
    answers.update({
        "doc_type": {"choice": doc_type, "probabilities": {doc_type: 0.9, "corporate_record": 0.1}},
        f"subclass__{doc_type}": {"choice": subclass, "probabilities": {subclass: 0.6, "supply": 0.3, "service": 0.1}},
        "verdict": {"choice": verdict, "probabilities": {verdict: 0.8, "route_to_human_review": 0.2}},
    })


def test_it_loads_lists_the_reasoning_and_is_in_the_lineage():
    qset = db.load_question_set("reviewer_decisions_v3.5.0")
    assert qset["version"] == "3.5.0" and qset["verdict_subclass"] == "keep_sorter"
    assert qset["handoff"]["fields"][-1] == "sorter_reasoning"
    lineage = yaml.safe_load((config_dir() / "decisions" / "LINEAGE.yaml").read_text())
    rows = [r for v in lineage.values() if isinstance(v, list) for r in v if isinstance(r, dict)]
    row = next(r for r in rows if r.get("version") == "3.5.0")
    assert row["parent"] == "3.4.0" and row["status"] == "frontrunner"


def test_definitions_match_the_sorter_alignment_and_keep_the_3_4_0_fixes():
    new, aligned, prior = _raw("3.5.0"), _raw("4.1.0"), _raw("3.4.0")
    for cls, keys in (("contract", ("consulting", "supply")),
                      ("corporate_record", ("articles_of_incorporation", "officer_certificate", "rights_instrument"))):
        for key in keys:
            if key != "articles_of_incorporation":
                assert new["subclass"][cls]["criteria"][key] == aligned["subclass"][cls]["criteria"][key], key
    assert "unit purchase option" in new["doc_type"]["criteria"]["corporate_record"]
    assert "power of attorney is corporate_record" in new["doc_type"]["criteria"]["contract"]
    assert "never board_resolution" in new["subclass"]["corporate_record"]["instructions"]
    for cls in ("insurance_claim", "correspondence", "merger_agreement"):
        assert new["subclass"][cls] == prior["subclass"][cls], cls
    assert new["verdict"]["criteria"] == prior["verdict"]["criteria"]
    assert new["human_verdicts"] == prior["human_verdicts"]


def test_validation_refuses_unknown_handoff_fields_and_rules():
    with pytest.raises(ValueError, match="handoff.fields"):
        db._check_handoff_keys("x", {"handoff": {"fields": ["sorter_doc_type", "sorter_secret"]}})
    with pytest.raises(ValueError, match="keep_sorter"):
        db._check_handoff_keys("x", {"verdict_subclass": "reviewer", "handoff": {"fields": ["sorter_doc_type"]}})
    with pytest.raises(ValueError, match="needs a handoff"):
        db._check_handoff_keys("x", {"verdict_subclass": "keep_sorter"})
    # The rule reads the filtered handoff, so it must list what the rule keeps.
    with pytest.raises(ValueError, match="sorter_doc_subclass"):
        db._check_handoff_keys("x", {"verdict_subclass": "keep_sorter",
                                     "verdict": {"criteria": {"continue_sorter_correct": "x"}},
                                     "handoff": {"fields": ["sorter_doc_type", "sorter_confidence"]}})


def test_earlier_sets_never_receive_the_reasoning(transport):
    sent, answers = transport
    _answers(answers, verdict="continue_sorter_correct", subclass="supply")
    _decide("3.3.0", _handoff())
    _decide("3.5.0", _handoff())
    old, new = sent[0]["state"]["sorter_handoff"], sent[1]["state"]["sorter_handoff"]
    assert old == {k: v for k, v in _handoff().items() if k != "sorter_reasoning"}
    assert list(old) == ["sorter_doc_type", "sorter_doc_subclass", "sorter_confidence", "review_trigger"]
    assert new["sorter_reasoning"] == REASONING
    # The 3.3.0 request is byte-identical with or without reasoning on the handoff.
    _decide("3.3.0", _handoff(reasoning=None))
    assert sent[2]["state"] == sent[0]["state"]


def test_the_reasoning_is_capped():
    assert len(_handoff(reasoning="x" * 5000)["sorter_reasoning"]) == db.SORTER_REASONING_CHARS
    assert "sorter_reasoning" not in _handoff(reasoning="  ")


@pytest.mark.parametrize("verdict, sorter_class, expected", [
    ("continue_sorter_correct", "contract", "supply"),             # the verdict says the sorter is right
    ("continue_with_subclass_correction", "contract", "service"),  # the reviewer corrects the subclass
    ("continue_sorter_correct", "corporate_record", "service"),    # another class: the sorter's subclass never applies
])
def test_continue_sorter_correct_keeps_the_sorters_subclass(transport, verdict, sorter_class, expected):
    _, answers = transport
    _answers(answers, verdict=verdict, subclass="service")
    handoff = db.build_handoff(sorter_class, "supply", 0.91, sorter_reasoning=REASONING)
    out = _decide("3.5.0", handoff)
    assert out["doc_subclass"] == expected and out["contract_subtype"] == expected
    if expected == "supply":
        assert out["subclass_source"] == "sorter" and out["reviewer_subclass"] == "service"
        assert out["subclass_confidence"] == 0.3


def test_earlier_sets_keep_the_reviewers_subclass(transport):
    _, answers = transport
    _answers(answers, verdict="continue_sorter_correct", subclass="service")
    assert _decide("3.4.0", _handoff())["doc_subclass"] == "service"


def test_calibration_freezes_the_reasoning_only_for_a_set_that_lists_it():
    listed = handoff_fields(db.load_question_set("reviewer_decisions_v3.5.0"))
    unlisted = handoff_fields(db.load_question_set("reviewer_decisions_v3.3.0"))
    assert "sorter_reasoning" in _sorter_answer("contract", "supply", 0.9, REASONING, listed)
    assert "sorter_reasoning" not in _sorter_answer("contract", "supply", 0.9, REASONING, unlisted)
    frozen = _sorter_answer("contract", "supply", 0.9, REASONING, listed)
    assert db.calibration_handoff(frozen)["sorter_reasoning"] == REASONING


def test_hf062_records_the_sorters_reasoning_for_the_handoff():
    assert vh.apply_hotfixes()["HF-062"] == "applied"
    import agents.sorter as sorter_mod
    import graph.build_graph as build_graph

    for fn in (build_graph.classify_node, build_graph.retry_classify_node, sorter_mod.SorterAgent.classify_json,
               build_graph._decision_handoff):
        assert vh._has_layer(fn, "HF-062")

    sorter = vh._reasoning_sorter(lambda self, text: {"doc_type": "contract", "reasoning": REASONING})
    node = vh._reasoning_node(lambda state: {"doc_type": sorter(None, state["doc_text"])["doc_type"]})
    node({"doc_id": "DOC-hf062", "doc_text": "Supply Agreement"})
    assert vh.sorter_reasoning_for("DOC-hf062") == REASONING

    state = {"doc_id": "DOC-hf062", "doc_type": "contract", "doc_subclass": "supply",
             "classification_confidence": 0.91}
    handoff = build_graph._decision_handoff(state)
    assert handoff["sorter_reasoning"] == REASONING
    assert {k: v for k, v in handoff.items() if k != "sorter_reasoning"} == \
        build_graph._decision_handoff.__wrapped__(state)
    assert "sorter_reasoning" not in build_graph._decision_handoff({**state, "doc_id": "DOC-none"})


def test_a_failed_classification_records_no_reasoning():
    sorter = vh._reasoning_sorter(lambda self, text: {"doc_type": "", "reasoning": "garbled"})
    node = vh._reasoning_node(lambda state: {"doc_type": sorter(None, "")["doc_type"]})
    node({"doc_id": "DOC-empty"})
    assert vh.sorter_reasoning_for("DOC-empty") is None


def test_a_retry_without_reasoning_forgets_the_earlier_attempts():
    first = vh._reasoning_sorter(lambda self, text: {"doc_type": "contract", "reasoning": REASONING})
    vh._reasoning_node(lambda state: {"doc_type": first(None, "")["doc_type"]})({"doc_id": "DOC-retry"})
    assert vh.sorter_reasoning_for("DOC-retry") == REASONING
    retry = vh._reasoning_sorter(lambda self, text: {"doc_type": "corporate_record", "reasoning": ""})
    vh._reasoning_node(lambda state: {"doc_type": retry(None, "")["doc_type"]})({"doc_id": "DOC-retry"})
    assert vh.sorter_reasoning_for("DOC-retry") is None


def test_the_reasoning_memory_is_bounded(monkeypatch):
    monkeypatch.setattr(vh, "_REASONING_BY_DOC", {})
    monkeypatch.setattr(vh, "_REASONING_KEEP", 2)
    for i in range(3):
        vh.remember_sorter_reasoning(f"D{i}", f"r{i}")
    assert vh.sorter_reasoning_for("D0") is None and vh.sorter_reasoning_for("D2") == "r2"
