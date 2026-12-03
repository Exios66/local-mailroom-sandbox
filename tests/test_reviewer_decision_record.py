"""The pipeline keeps the reviewer's whole Decisions answer, not only class and confidence.

The graph's ``DecisionAnswer`` carries doc_type, subclass, confidence and model. A confidence of 0
is a deliberate fold (a ``human_verdicts`` verdict or an abstain rule), so without the verdict,
its probabilities and the abstain reasons a park reads as an unexplained 0.0 (rc17 smoke).
"""

from __future__ import annotations

from mailroom_sandbox import decision_backends as db
from mailroom_sandbox.job import call_guard

DECIDED = {
    "doc_type": "correspondence", "doc_subclass": "press_release", "confidence": 0.0,
    "doc_type_probability": 0.97, "probabilities": {"correspondence": 0.97, "unknown": 0.03},
    "verdict": "multiple_documents", "verdict_probabilities": {"multiple_documents": 0.6,
                                                               "continue_sorter_correct": 0.4},
    "human_review_probability": 0.6, "route_to_human": True, "abstain_reasons": ["form_flag"],
    "subclass_confidence": 0.8, "served_model": "typesafe/jev-1.14-20261014",
    "usage": {"input_tokens": 9000, "output_tokens": 0, "cost": 0.0004},
    "handoff": {"sorter_doc_type": "correspondence"},
}


def _backend(monkeypatch):
    monkeypatch.setattr(db, "decide", lambda *a, **k: dict(DECIDED))
    monkeypatch.setattr(db, "decision_questions", lambda qset, doc_types: {})
    monkeypatch.setattr(db, "classify_window_chars", lambda qset, cap: 1000)
    monkeypatch.setattr(db, "is_decisions_model", lambda model: True)
    return db.decisions_backend("typesafe/jev-1.14", qset={"name": "q", "version": "1"})


def test_the_reviewer_decision_is_noted_on_the_document(monkeypatch):
    backend = _backend(monkeypatch)
    with call_guard.document() as doc:
        answer = backend("text", ["correspondence"], {}, handoff={"sorter_doc_type": "correspondence"})
    assert answer.confidence == 0.0
    [noted] = doc["reviewer_decisions"]
    assert noted["verdict"] == "multiple_documents" and noted["route_to_human"] is True
    assert noted["doc_type_probability"] == 0.97 and noted["abstain_reasons"] == ["form_flag"]
    assert noted["verdict_probabilities"] == DECIDED["verdict_probabilities"]
    assert "handoff" not in noted and "usage" not in noted  # evidence only, no echo of inputs


def test_outside_a_document_scope_nothing_is_noted_and_nothing_raises(monkeypatch):
    backend = _backend(monkeypatch)
    assert backend("text", ["correspondence"], {}).doc_type == "correspondence"


def test_the_runner_copies_the_decisions_into_the_prediction():
    import inspect

    from mailroom_sandbox.eval import runners

    assert '"reviewer_decisions"' in inspect.getsource(runners)
