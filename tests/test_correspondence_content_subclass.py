"""HF-057: with ``confidence.correspondence_content_subclass`` the sorter types correspondence by content.

The vendored sorter and sorter reviewer render the Dojo sorter guide, whose correspondence block is
the corpus marker precedence: the first form whose marker appears anywhere, so "see the demand
letter" makes an ordinary email a demand. The owner adopted the correspondence specialist's
taxonomy (content, not carrier) as truth; the switch gives the sorter that rule.
"""

from __future__ import annotations

import pytest
from _arbiter_harness import activate_profile

from mailroom_sandbox import vendor_hotfixes as vh


@pytest.fixture
def openrouter(monkeypatch, tmp_path):
    return activate_profile(monkeypatch, tmp_path, "openrouter")


def _switch(monkeypatch, value):
    from graph import routing

    original = routing._thresholds_for
    monkeypatch.setattr(routing, "_thresholds_for",
                        lambda state: {**original(state), "correspondence_content_subclass": value})


def _catalog() -> str:
    from langchain_agents.doc_inventories import format_sorter_subclass_catalogs

    return format_sorter_subclass_catalogs()


def _block(catalog: str, kind: str) -> list[str]:
    lines = catalog.splitlines()
    start = next(i for i, line in enumerate(lines) if line.startswith(f"- {kind} "))
    end = next((i for i in range(start + 1, len(lines)) if lines[i].startswith("- ")), len(lines))
    return lines[start:end]


def test_hf057_is_applied_against_the_vendored_guide(openrouter):
    assert vh.apply_hotfixes()["HF-057"] == "applied"


def test_with_the_switch_the_sorter_catalog_types_the_content(openrouter, monkeypatch):
    vh.apply_hotfixes()
    _switch(monkeypatch, False)
    before = _catalog()
    _switch(monkeypatch, True)
    after = _catalog()
    old, new = _block(before, "correspondence"), _block(after, "correspondence")
    assert "FIRST of these forms whose marker appears" in old[0]
    assert "not the carrier" in new[0] and "mentioned, discussed or attached does not count" in new[0]
    # the same keys in the same order, each with the content meaning
    assert [line.split(":")[0].strip() for line in old[1:]] == [line.split(":")[0].strip() for line in new[1:]]
    assert any(line.strip().startswith("demand: the text itself demands") for line in new)
    # every other class is byte-identical
    assert before.replace("\n".join(old), "") == after.replace("\n".join(new), "")


@pytest.mark.parametrize("value", [False, None])
def test_without_the_switch_the_vendored_precedence_stands(openrouter, monkeypatch, value):
    import llm_dojo_scoring.schemas.sorter_guide as guide

    vh.apply_hotfixes()
    _switch(monkeypatch, value)
    assert "FIRST of these forms" in _block(_catalog(), "correspondence")[0]
    assert guide.format_sorter_subclass_guide("contract") == guide.format_sorter_subclass_guide.__wrapped__("contract")


def test_the_switch_is_a_run_spec_flag_and_on_in_the_overlay():
    from mailroom_sandbox.job import spec as spec_mod
    from mailroom_sandbox.job.routing_audit import effective_thresholds

    assert spec_mod._threshold_error("correspondence_content_subclass", True) is None
    assert spec_mod._threshold_error("correspondence_content_subclass", "true") is not None
    assert effective_thresholds({})["correspondence_content_subclass"] is True  # overlay default since 2026-12-01
    assert effective_thresholds({"correspondence_content_subclass": False})["correspondence_content_subclass"] is False


def test_question_set_330_asks_whether_the_text_is_the_form():
    from mailroom_sandbox.decision_backends import load_question_set

    old = load_question_set("reviewer_decisions_v3.2.0")["subclass"]["correspondence"]
    new = load_question_set("reviewer_decisions_v3.3.0")["subclass"]["correspondence"]
    assert set(new["markers"]) == set(old["markers"]) and new["default"] == old["default"] == "email"
    assert "Mentions in an ordinary email count" in old["markers"]["demand"]
    assert all("does not count" in text for text in new["markers"].values())
    q32, q33 = load_question_set("reviewer_decisions_v3.2.0"), load_question_set("reviewer_decisions_v3.3.0")
    assert {k: v for k, v in q33["subclass"].items() if k != "correspondence"} == \
        {k: v for k, v in q32["subclass"].items() if k != "correspondence"}
    assert {k: v for k, v in q33.items() if k not in ("subclass", "version")} == \
        {k: v for k, v in q32.items() if k not in ("subclass", "version")}


def test_hf058_the_sorter_system_prompt_states_the_content_rule_only_with_the_switch(openrouter, monkeypatch):
    """The code-default system prompt's hard case is the marker rule; it would contradict HF-057's catalog."""
    from agents.sorter import SorterAgent

    assert vh.apply_hotfixes()["HF-058"] == "applied"
    _switch(monkeypatch, False)
    before = SorterAgent().system_prompt()
    assert vh.MARKER_SORTER_RULE in before
    _switch(monkeypatch, True)
    after = SorterAgent().system_prompt()
    assert vh.MARKER_SORTER_RULE not in after and vh.CONTENT_SORTER_RULE in after
    assert after.replace(vh.CONTENT_SORTER_RULE, vh.MARKER_SORTER_RULE) == before


@pytest.mark.parametrize("key", ["correspondence_content_subclass", "judge_reasoning_first"])
def test_run_wide_catalog_and_reasoning_switches_are_refused_under_a_class(key):
    from mailroom_sandbox.job.spec import RunSpec

    with pytest.raises(ValueError, match=key):
        RunSpec(confidence={"by_class": {"correspondence": {key: True}}})


@pytest.mark.parametrize("form", ["letter", "memo"])
def test_candidate_331_competing_markers_follow_the_sorter_catalog(form):
    from mailroom_sandbox.decision_backends import load_question_set, marker_subclass

    block = load_question_set("reviewer_decisions_v3.3.1")["subclass"]["correspondence"]
    answers = {f"marker__correspondence__{form}": {"noul": .9},
               "marker__correspondence__demand": {"noul": .95}}
    assert marker_subclass(block, answers, "correspondence")[0] == form
    assert block["order"] == ["attorney_demand", "letter", "press_release", "memo", "demand", "notice", "meeting_request"]


def test_production_slices_pair_the_switch_with_a_content_typed_reviewer_set():
    """HF-057 replaces reviewer v2's carrier rule; slices pair it with a set that types the content (3.3.0,
    and since 2026-12-01 its descendant 3.5.0, which keeps the rule)."""
    import glob

    from mailroom_sandbox.job.spec import load_run_spec
    from mailroom_sandbox.paths import repo_root

    for path in sorted(glob.glob(str(repo_root() / "config/runs/production/slice-*.yaml"))):
        spec = load_run_spec(path)
        assert spec.reviewer.questions == "reviewer_decisions_v3.5.0", path
        text = (repo_root() / "config/decisions" / f"{spec.reviewer.questions}.yaml").read_text()
        assert "Which form the content itself takes, not the carrier" in text, path
        assert spec.reviewer.model == "typesafe/jev-1.14", path
