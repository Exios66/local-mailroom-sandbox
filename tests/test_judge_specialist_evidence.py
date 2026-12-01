"""HF-059: with ``confidence.judge_specialist_evidence`` the judge sees the specialist's cited evidence.

The vendored graph strips the specialist's per-field ``reasoning`` (quote and section) and the judge
strips its ``confidence`` before verification, so the judge re-reads the source blind. With the switch
on, both verification methods receive them as claims to check. Network-free; no model call.
"""

from __future__ import annotations

from unittest.mock import MagicMock

import pytest
from _arbiter_harness import Script, activate_profile, run
from _arbiter_harness import arbiter_harness_state as arbiter_harness_state

from mailroom_sandbox import vendor_hotfixes as vh

EXTRACTED = {"entity_name": "Acme Corp", "confidence": 0.93,
             "reasoning": {"summary": "s", "entries": [
                 {"field": "entity_name", "evidence": "ACME CORP, a Delaware corporation", "section_ref": "Preamble"},
                 {"field": "filing_date", "evidence": "  ", "section_ref": "x"}]}}


@pytest.fixture
def openrouter(monkeypatch, tmp_path):
    return activate_profile(monkeypatch, tmp_path, "openrouter")


def _switch(monkeypatch, value):
    from graph import routing

    original = routing._thresholds_for
    monkeypatch.setattr(routing, "_thresholds_for",
                        lambda state: {**original(state), vh.SPECIALIST_EVIDENCE_KEY: value})


def _judge(monkeypatch):
    from agents.judge import CompletenessJudge

    monkeypatch.setattr("agents.base.get_llm", lambda *a, **k: (MagicMock(), "spy-model"))
    seen: list[tuple[str, str]] = []

    def spy(self, user_message, *a, **k):
        seen.append((user_message, k.get("system_prompt") or ""))
        if user_message.startswith("Evaluate extraction completeness"):
            return {"completeness": 1.0, "completeness_label": "complete", "reasoning": "spy"}
        return {"extraction_correctness": 1.0, "extraction_correctness_label": "accurate", "reasoning": "spy"}

    monkeypatch.setattr(CompletenessJudge, "_call_structured", spy)
    return CompletenessJudge(), seen


def test_hf059_is_applied(openrouter):
    assert vh.apply_hotfixes()["HF-059"] == "applied"


def test_the_block_quotes_each_cited_field_and_the_confidence():
    block = vh.specialist_evidence(EXTRACTED)
    assert block.startswith("Specialist self-reported confidence: 0.93")
    assert '- entity_name: "ACME CORP, a Delaware corporation" [Preamble]' in block
    assert "filing_date" not in block  # an empty quote is not evidence
    assert vh.specialist_evidence({"entity_name": "x"}) is None
    assert vh.specialist_evidence({"confidence": True}) is None


def test_with_the_switch_both_judges_receive_the_evidence_as_claims_to_check(openrouter, monkeypatch):
    from graph import build_graph

    vh.apply_hotfixes()
    _switch(monkeypatch, True)
    judge, seen = _judge(monkeypatch)
    cleaned = build_graph._clean_fields_for_judge(EXTRACTED)
    assert "reasoning" not in cleaned  # the vendored strip still happens
    judge.judge_completeness("corporate_record", cleaned, "ACME CORP, a Delaware corporation")
    judge.judge_extraction_correctness("corporate_record", cleaned, "ACME CORP, a Delaware corporation")
    assert len(seen) == 2
    for message, system in seen:
        assert "<SPECIALIST_EVIDENCE>" in message and "ACME CORP, a Delaware corporation" in message
        assert vh.SPECIALIST_EVIDENCE_RULES in system


def test_without_the_switch_or_for_another_extraction_nothing_is_added(openrouter, monkeypatch):
    from graph import build_graph

    vh.apply_hotfixes()
    judge, seen = _judge(monkeypatch)
    cleaned = build_graph._clean_fields_for_judge(EXTRACTED)
    _switch(monkeypatch, False)
    judge.judge_completeness("corporate_record", cleaned, "text")
    _switch(monkeypatch, True)
    judge.judge_completeness("corporate_record", {"entity_name": "Other Inc"}, "text")  # not the stashed one
    assert [m for m, _ in seen if "SPECIALIST_EVIDENCE" in m] == []
    assert not [s for _, s in seen if vh.SPECIALIST_EVIDENCE_RULES in s]


@pytest.mark.usefixtures("arbiter_harness_state")
def test_in_the_graph_the_judge_pass_gets_the_rules_and_routes_are_unchanged(openrouter, monkeypatch):
    vh.apply_hotfixes()
    reasoning = {"reasoning": {"summary": "s", "entries": [{"field": "entity_name", "evidence": "ACME"}]}}
    _switch(monkeypatch, True)
    on = run(openrouter, monkeypatch, Script(confs=[0.95], extract_extra=reasoning))
    _switch(monkeypatch, False)
    off = run(openrouter, monkeypatch, Script(confs=[0.95], extract_extra=reasoning))
    assert all(vh.SPECIALIST_EVIDENCE_RULES in p for p in on["judge_prompts"]) and on["judge_prompts"]
    assert not any(vh.SPECIALIST_EVIDENCE_RULES in (p or "") for p in off["judge_prompts"])
    assert (on["stage"], on["judge_c"], on["judge_a"]) == (off["stage"], off["judge_c"], off["judge_a"])


def test_the_switch_is_a_run_spec_flag_and_defaults_off():
    from mailroom_sandbox.job import spec as spec_mod
    from mailroom_sandbox.job.routing_audit import effective_thresholds

    assert spec_mod._threshold_error(vh.SPECIALIST_EVIDENCE_KEY, True) is None
    assert spec_mod._threshold_error(vh.SPECIALIST_EVIDENCE_KEY, "true") is not None
    assert vh.SPECIALIST_EVIDENCE_KEY not in effective_thresholds({})


def test_the_dev50_arms_differ_only_in_the_two_evidence_switches_and_run_no_verification_retry():
    from pathlib import Path

    from mailroom_sandbox.job.routing_audit import effective_thresholds, thresholds_for
    from mailroom_sandbox.job.spec import load_run_spec

    root = Path(__file__).resolve().parents[1] / "config/runs"
    arms = {arm: load_run_spec(root / f"rb1-r13b-dev50-rc17-jev-qwen-nr-{arm}.yaml") for arm in ("evoff", "evspec", "evon")}
    switches = (vh.SPECIALIST_TRACE_KEY, vh.SPECIALIST_EVIDENCE_KEY)
    assert {arm: tuple(spec.confidence[k] for k in switches) for arm, spec in arms.items()} == \
        {"evoff": (False, False), "evspec": (True, False), "evon": (True, True)}
    base = arms["evoff"].model_dump()
    for spec in arms.values():
        other = spec.model_dump()
        assert {k for k in base if base[k] != other[k]} <= {"run_id", "confidence", "trace"}
        assert {k: v for k, v in other["confidence"].items() if k not in switches} == \
            {k: v for k, v in base["confidence"].items() if k not in switches}
        for cls in ("contract", "corporate_record", "correspondence", "insurance_claim", "merger_agreement"):
            budget = thresholds_for(effective_thresholds(spec.confidence), cls)
            assert (budget["judge_max_passes"], budget["arbiter_retry_max"], budget["judge_exhausted_to_arbiter"]) == \
                (1, 0, False), (spec.run_id, cls)


def test_the_all_fixes_arms_turn_every_fix_on_and_differ_only_in_the_switch_they_test():
    from pathlib import Path

    from mailroom_sandbox.job.routing_audit import effective_thresholds, thresholds_for
    from mailroom_sandbox.job.spec import load_run_spec

    root = Path(__file__).resolve().parents[1] / "config/runs"
    load = lambda name: load_run_spec(root / f"{name}.yaml")  # noqa: E731
    dev = {arm: load(f"rb1-r13b-dev50-rc17-af-{arm}") for arm in ("base", "evspec", "evon")}
    merger = {arm: load(f"rb1-r13b-devm30-rc17-af-{arm}") for arm in ("base", "mj85")}
    switches = (vh.SPECIALIST_TRACE_KEY, vh.SPECIALIST_EVIDENCE_KEY)
    assert {arm: tuple(spec.confidence[k] for k in switches) for arm, spec in dev.items()} == \
        {"base": (False, False), "evspec": (True, False), "evon": (True, True)}
    for spec in (*dev.values(), *merger.values()):
        assert spec.confidence["correspondence_content_subclass"] is True, spec.run_id
        assert spec.reviewer.questions == "reviewer_decisions_v3.3.0", spec.run_id
        for cls in ("contract", "corporate_record", "correspondence", "insurance_claim", "merger_agreement"):
            budget = thresholds_for(effective_thresholds(spec.confidence), cls)
            assert (budget["judge_max_passes"], budget["arbiter_retry_max"], budget["judge_exhausted_to_arbiter"]) == \
                (1, 0, False), (spec.run_id, cls)
    base = dev["base"].model_dump()
    for spec in dev.values():
        other = spec.model_dump()
        assert {k for k in base if base[k] != other[k]} <= {"run_id", "confidence", "trace"}
        assert {k: v for k, v in other["confidence"].items() if k not in switches} == \
            {k: v for k, v in base["confidence"].items() if k not in switches}
    # The merger pair: one draw of 30 dev mergers, differing only in the HF-055 merger cutoff.
    mb, mj = merger["base"].model_dump(), merger["mj85"].model_dump()
    assert {k for k in mb if mb[k] != mj[k]} <= {"run_id", "confidence", "trace"}
    assert mb["dataset"]["strata"] == mj["dataset"]["strata"] and mb["dataset"]["limit"] == 30
    assert mj["confidence"]["by_class"]["merger_agreement"].pop("judge_archive_min_score") == 0.85
    assert "judge_archive_min_score" not in mb["confidence"]["by_class"]["merger_agreement"]
    assert mj["confidence"] == mb["confidence"]


def test_the_specialist_capacity_arms_differ_from_the_all_fixes_base_only_in_the_specialists():
    from pathlib import Path

    from mailroom_sandbox.job.spec import load_run_spec

    root = Path(__file__).resolve().parents[1] / "config/runs"
    base = load_run_spec(root / "rb1-r13b-dev50-rc17-af-base.yaml").model_dump()
    med = load_run_spec(root / "rb1-r13b-dev50-rc17-af-xmed.yaml").model_dump()
    plus = load_run_spec(root / "rb1-r13b-dev50-rc17-af-xplus.yaml").model_dump()
    specialists = ("contracts_specialist", "corporate_records_specialist", "correspondence_specialist",
                   "insurance_claims_specialist")
    assert {k for k in base if base[k] != med[k]} <= {"run_id", "agent_knobs", "trace"}
    assert all(med["agent_knobs"][a]["reasoning_effort"] == "medium" for a in specialists)
    assert {a: k for a, k in med["agent_knobs"].items() if a not in specialists} == \
        {a: k for a, k in base["agent_knobs"].items() if a not in specialists}
    assert {k for k in base if base[k] != plus[k]} <= {"run_id", "agent_models", "job", "trace"}
    assert plus["agent_models"] == {a: "qwen/qwen3.7-plus" for a in specialists[:3]}
    assert {k for k in base["job"] if base["job"][k] != plus["job"][k]} == {"api_cost_cap_usd", "governor"}


def test_the_sparse_escalation_arm_moves_only_the_corporate_and_correspondence_specialists():
    from pathlib import Path

    from mailroom_sandbox.job.spec import load_run_spec

    root = Path(__file__).resolve().parents[1] / "config/runs"
    plus = load_run_spec(root / "rb1-r13b-dev50-rc17-af-xplus.yaml").model_dump()
    sparse = load_run_spec(root / "rb1-r13b-dev50-rc17-af-xplus-cc.yaml").model_dump()
    assert {k for k in plus if plus[k] != sparse[k]} <= {"run_id", "agent_models", "trace"}
    assert sparse["agent_models"] == {"corporate_records_specialist": "qwen/qwen3.7-plus",
                                      "correspondence_specialist": "qwen/qwen3.7-plus"}


def test_the_definitions_arm_is_the_all_fixes_base_under_another_run_id():
    from pathlib import Path

    from mailroom_sandbox.job.spec import load_run_spec

    root = Path(__file__).resolve().parents[1] / "config/runs"
    base = load_run_spec(root / "rb1-r13b-dev50-rc17-af-base.yaml").model_dump()
    defs = load_run_spec(root / "rb1-r13b-dev50-rc17-af-defs.yaml").model_dump()
    assert {k for k in base if base[k] != defs[k]} <= {"run_id", "trace"}


def test_the_all_toggles_arms_add_every_helpful_switch_to_their_all_fixes_arm():
    from pathlib import Path

    from mailroom_sandbox.job.spec import load_run_spec

    root = Path(__file__).resolve().parents[1] / "config/runs"
    for af, at in (("af-base", "at-base"), ("af-xplus-cc", "at-xplus-cc"), ("af-xmed", "at-xmed")):
        old = load_run_spec(root / f"rb1-r13b-dev50-rc17-{af}.yaml").model_dump()
        new = load_run_spec(root / f"rb1-r13b-dev50-rc17-{at}.yaml").model_dump()
        assert {k for k in old if old[k] != new[k]} == {"run_id", "confidence", "job", "trace"}
        assert {k for k in old["job"] if old["job"][k] != new["job"][k]} == {"evidence_check", "subclass_field_note"}
        assert new["job"]["evidence_check"] and new["job"]["subclass_field_note"]
        assert new["confidence"]["specialist_evidence"] and new["confidence"]["judge_specialist_evidence"]
        assert new["confidence"]["by_class"]["merger_agreement"]["judge_archive_min_score"] == 0.85
        # Retries stay off: a partial or incomplete verdict parks for review.
        assert (new["confidence"]["judge_max_passes"], new["confidence"]["arbiter_retry_max"]) == (1, 0)
        assert new["confidence"]["judge_exhausted_to_arbiter"] is False


def test_the_contract_capacity_arm_moves_only_the_contracts_specialist_from_the_all_toggles_base():
    from pathlib import Path

    from mailroom_sandbox.job.spec import load_run_spec

    root = Path(__file__).resolve().parents[1] / "config/runs"
    base = load_run_spec(root / "rb1-r13b-dev50-rc17-at-base.yaml").model_dump()
    arm = load_run_spec(root / "rb1-r13b-dev50-rc17-at-xplus-c.yaml").model_dump()
    assert {k for k in base if base[k] != arm[k]} == {"run_id", "agent_models", "job", "trace"}
    assert arm["agent_models"] == {"contracts_specialist": "qwen/qwen3.7-plus"}
    assert {k for k in base["job"] if base["job"][k] != arm["job"][k]} == {"api_cost_cap_usd", "governor"}
