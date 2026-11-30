"""Class rubrics reach actual judge requests, not the source or a simulated score."""

from __future__ import annotations

import hashlib
from pathlib import Path
from unittest.mock import MagicMock

import pytest
from _arbiter_harness import activate_profile
from _arbiter_harness import arbiter_harness_state as arbiter_harness_state

from mailroom_sandbox import vendor_hotfixes as vh

pytestmark = pytest.mark.usefixtures("arbiter_harness_state")


@pytest.fixture
def requests(monkeypatch, tmp_path):
    activate_profile(monkeypatch, tmp_path, "openrouter")
    monkeypatch.setattr("agents.base.get_llm", lambda *args, **kwargs: (MagicMock(), "harness-model"))
    monkeypatch.setattr("agents.judge.get_managed_prompt", lambda name, default: (f"managed:{name}", None))
    from agents.judge import CompletenessJudge

    captured = []

    def call(self, user_message, *args, **kwargs):
        system = kwargs.get("system_prompt")
        captured.append({"user": user_message, **kwargs, "system_prompt": self.system_prompt() if system is None else system})
        if user_message.startswith("Evaluate extraction completeness"):
            return {"completeness": 0.8, "completeness_label": "partial", "reasoning": "unsupported date"}
        return {"extraction_correctness": 0.8, "extraction_correctness_label": "partial", "reasoning": "wrong date"}

    monkeypatch.setattr(CompletenessJudge, "_call_structured", call)
    return CompletenessJudge(), captured


def _enable(monkeypatch, setting=True):
    from graph import routing

    original = routing._thresholds_for
    # HF-041 is a separate layer with its own tests; off here so only HF-039 changes the prompt.
    monkeypatch.setattr(routing, "_thresholds_for", lambda state: {
        **original(state), "judge_class_guidance": setting, "judge_field_contract": False})


@pytest.mark.parametrize("doc_type", sorted(vh.CLASS_JUDGE_GUIDANCE))
@pytest.mark.parametrize("method", ["judge_completeness", "judge_extraction_correctness"])
def test_each_class_rubric_reaches_both_judges_without_changing_the_answer(requests, monkeypatch, doc_type, method):
    judge, captured = requests
    _enable(monkeypatch)
    result = getattr(judge, method)(doc_type=doc_type, extracted={}, doc_text="VISIBLE SOURCE ONLY")
    assert len(captured) == 1
    request = captured[0]
    assert request["system_prompt"].startswith("managed:judge")
    assert vh.CLASS_JUDGE_GUIDANCE[doc_type] in request["system_prompt"]
    assert vh.CLASS_JUDGE_GUIDANCE[doc_type] not in request["user"]
    assert "VISIBLE SOURCE ONLY" in request["user"]
    assert "partial" in result.values()


@pytest.mark.parametrize("setting", [False, None, "true", 1])
def test_existing_judge_prompts_are_unchanged_without_the_boolean_switch(requests, monkeypatch, setting):
    judge, captured = requests
    _enable(monkeypatch, setting)
    judge.judge_completeness("correspondence", {}, "SOURCE")
    assert captured[0]["system_prompt"] == "managed:judge"


def test_an_unknown_class_receives_no_foreign_class_rubric(requests, monkeypatch):
    judge, captured = requests
    _enable(monkeypatch)
    judge.judge_extraction_correctness("unknown", {}, "SOURCE")
    assert captured[0]["system_prompt"] == "managed:judge-correctness"


def test_reinstallation_does_not_duplicate_the_class_rubric(requests, monkeypatch):
    judge, captured = requests
    _enable(monkeypatch)
    for _attempt in range(2):
        assert vh.apply_hotfixes()["HF-039"] == "applied"
    judge.judge_extraction_correctness("correspondence", {}, "SOURCE")
    assert captured[0]["system_prompt"].count(vh.CLASS_JUDGE_GUIDANCE["correspondence"]) == 1


def test_existing_correspondence_stems_already_cover_the_top_message_rule():
    root = Path(__file__).resolve().parents[1] / "config" / "prompts"
    assert hashlib.sha256((root / "correspondence_specialist_condensed_v3.txt").read_bytes()).hexdigest() == (
        "cfb6b858d17567eb73bc21e6d43e2ec8f5c55a711e07ab1714745815f86ec96a"
    )
    candidate = (root / "correspondence_specialist_condensed_v6.txt").read_text()
    for phrase in ("TOP message, never quoted mail", "date null unless the reply states one", "content, not the carrier"):
        assert phrase in candidate
