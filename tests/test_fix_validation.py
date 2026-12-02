"""The fix-validation pair: two arms that differ only in the fixes under test, and their readout."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
import yaml

from mailroom_sandbox.job import fix_validation as fv
from mailroom_sandbox.job.spec import load_run_spec

ROOT = Path(__file__).resolve().parents[1]
RUNS = ROOT / "config" / "runs"
SLICE = RUNS / "production" / "slice-0100.yaml"
EXCLUDE = RUNS / "fix-validation-0300.exclude.txt"
SPLIT = ROOT / "config" / "splits" / "runbook-v2"
ARMS = {"off": False, "on": True}
SWITCHES = ("judge_before_confidence_retry", "judge_class_guidance", "judge_field_contract",
            "specialist_field_definitions")
#: Governor keys the cost audit added to the production slices after this pair was built.
COST_AUDIT_KEYS = {"sorter_ceiling", "spend_usd"}
COUNTS = {"contract": 57, "corporate_record": 44, "correspondence": 95, "insurance_claim": 104}


# The retry keys the slices dropped after these pairs were built (no verification retry, 2026-12-01).
RETRY_KEYS = ("judge_max_passes", "arbiter_retry_max", "judge_exhausted_to_arbiter")


def _without_retry_budget(confidence: dict) -> dict:
    out = {k: v for k, v in confidence.items() if k not in RETRY_KEYS}
    out["by_class"] = {c: {k: v for k, v in (e or {}).items() if k not in RETRY_KEYS}
                       for c, e in (confidence.get("by_class") or {}).items()}
    return out


def _raw(path: Path) -> dict:
    return yaml.safe_load(path.read_text(encoding="utf-8"))


def _arm(arm: str) -> Path:
    return RUNS / f"fix-validation-0300-{arm}.yaml"


def _ids(path: Path) -> set[str]:
    return {line.strip() for line in path.read_text(encoding="utf-8").splitlines() if line.startswith("DOC-")}


def _without_switches(raw: dict) -> dict:
    out = json.loads(json.dumps(raw))
    out.pop("run_id")
    out["trace"].pop("tags")
    out["job"].pop("schema_guide")
    for key in SWITCHES:
        out["confidence"].pop(key)
    return out


@pytest.mark.parametrize("arm", sorted(ARMS))
def test_arm_validates_with_its_switches_and_caps(arm):
    spec = load_run_spec(_arm(arm))
    assert spec.run_id == f"fix-validation-0300-{arm}"
    for key in SWITCHES:
        assert spec.confidence[key] is ARMS[arm]
    assert spec.job.schema_guide is ARMS[arm]
    assert spec.profile == "openrouter" and spec.engine.model == "qwen/qwen3.7-flash"
    assert spec.job.api_cost_cap_usd == 3.5 and spec.job.max_wall_seconds == 10800
    assert spec.dataset.staged_overlay == "9.3.1-rc.14"
    assert spec.dataset.revision == "cb1e8c988bfd14bd2c6b425d0250a29ab391e8ea"
    assert {b["doc_class"]: b["count"] for b in spec.dataset.strata["buckets"]} == COUNTS


def test_arms_differ_only_in_the_switches():
    off, on = (_raw(_arm(a)) for a in ("off", "on"))
    assert _without_switches(off) == _without_switches(on)


_PROMOTED_2026_12_01 = {  # agent: (prompt the frozen arm ran, slice prompt since the 2026-12-01 promotion)
    "corporate_records_specialist": ("corporate_records_specialist_condensed_v1", "corporate_records_specialist_condensed_v2"),
    "correspondence_specialist": ("correspondence_specialist_condensed_v3", "correspondence_specialist_condensed_v6"),
    "insurance_claims_specialist": ("insurance_claims_specialist_condensed_v3", "insurance_claims_specialist_condensed_v5"),
}


def test_arms_keep_production_slice_settings_outside_draw_and_caps():
    """Models, routes, prompts, reviewer, confidence bands and the governor are slice-0100's."""
    on, prod = _raw(_arm("on")), _raw(SLICE)
    for key in ("profile", "engine", "agent_routes"):
        assert on[key] == prod[key], key
    # The pair ran with the 600,000-character sorter/intake pin; the slices dropped it on 2026-12-01.
    assert on["agent_knobs"] == {"sorter": {"max_input_chars": 600000}, "intake": {"max_input_chars": 600000}}
    assert "agent_knobs" not in prod
    # The pair ran reviewer v2 on Luna; the slices moved to 3.3.0 on jev-1.14 afterwards (2026-12-01).
    assert on["reviewer"]["questions"] == "reviewer_decisions_v2"
    assert prod["reviewer"]["questions"] == "reviewer_decisions_v3.5.0"  # 3.3.0, then 3.5.0 (2026-12-01)
    # The pair ran with contracts v3; the slices name v4 from rc.17 on. Every other prompt is the slice's.
    on_agents, prod_agents = dict(on["prompt"]["agents"]), dict(prod["prompt"]["agents"])
    assert on_agents.pop("contracts_specialist")["file"] == "contracts_specialist_condensed_v3"
    for agent, (ran, now) in _PROMOTED_2026_12_01.items():  # the 2026-12-01 best-candidate promotion
        assert on_agents.pop(agent)["file"] == ran and prod_agents.pop(agent)["file"] == now
    prod_agents.pop("contracts_specialist")
    assert on_agents == prod_agents and on["prompt"]["default"] == prod["prompt"]["default"]
    # The slices dropped the verification retry afterwards (2026-12-01); the arms keep their budgets.
    assert _without_retry_budget(on["confidence"])["by_class"] == _without_retry_budget(prod["confidence"])["by_class"]
    for key in ("blind_routing", "long_document_head", "require_expanded_inputs", "schema_guide"):
        assert on["job"][key] == prod["job"][key], key
    # The cost audit (2026-12-01) added the sorter ceiling and spend tripwire to the unrun slices after
    # this pair was built; the arms keep the call budgets they were built with and never carry the two.
    assert on["job"]["governor"] == {k: v for k, v in prod["job"]["governor"].items() if k not in COST_AUDIT_KEYS}
    assert not COST_AUDIT_KEYS & set(on["job"]["governor"])
    for key in ("revision", "require_task_gt", "task_gt_min_field_labels", "draw"):
        assert on["dataset"][key] == prod["dataset"][key], key
    # The pair ran on rc.14 and keeps that cut when the production slices move to a later one.
    assert on["dataset"]["staged_overlay"] == "9.3.1-rc.14"


def test_exclusion_keeps_the_draw_in_dev_and_calibration():
    excluded = _ids(EXCLUDE)
    assignments = [json.loads(line) for line in (SPLIT / "assignments.jsonl").read_text().splitlines() if line.strip()]
    outside = {r["id"] for r in assignments if r["set"] not in ("dev", "calibration")}
    assert outside and outside <= excluded
    assert _ids(SPLIT / "dev.exclude.ids") & _ids(SPLIT / "calibration.exclude.ids") <= excluded
    assert _ids(ROOT / "config" / "production" / "excluded-ids.txt") <= excluded
    lines = [line for line in EXCLUDE.read_text().splitlines() if line.startswith("DOC-")]
    assert lines == sorted(set(lines))
    assert all(_raw(_arm(a))["dataset"]["exclude_ids_file"] == "config/runs/fix-validation-0300.exclude.txt"
               for a in ARMS)


# --- readout --------------------------------------------------------------------------------------


def _lock(**over) -> dict:
    lock = {"dataset": {"sha256": "d", "revision": "r", "metadata": {"staged_overlay": {"version": "v", "manifest_sha256": "m"}}},
            "spec_core": {"dataset": {"exclude_ids_sha256": "x"}},
            "scoring_hotfixes": {"fixes": [{"id": "SHF-001"}, {"id": "SHF-024"}]}}
    for key, value in over.items():
        if key == "exclude":
            lock["spec_core"]["dataset"]["exclude_ids_sha256"] = value
        else:
            lock["dataset"][key] = value
    return lock


def test_pair_refusals_name_each_difference():
    assert fv.pair_refusals(_lock(), _lock()) == []
    refusals = fv.pair_refusals(_lock(), _lock(sha256="other", exclude="y"))
    assert any("dataset_sha256" in r for r in refusals) and any("excluded_sha256" in r for r in refusals)


def _primary(**diffs_p) -> dict:
    out = {k: {"diff": 0.0, "p": 1.0} for k in fv.PRIMARY}
    for key, (diff, p) in diffs_p.items():
        out[key] = {"diff": diff, "p": p}
    return out


@pytest.mark.parametrize(("primary", "call"), [
    (_primary(), "no_measurable_change"),
    (_primary(review=(-0.12, 0.001)), "improves"),
    (_primary(correct_archive=(0.1, 0.001)), "improves"),
    (_primary(wrong_archive=(0.08, 0.001)), "regresses"),
    (_primary(mean_score=(-0.03, 0.001), review=(-0.1, 0.001)), "mixed"),
    (_primary(review=(-0.1, 0.03), mean_score=(0.02, 0.04)), "no_measurable_change"),  # not past Holm
])
def test_verdict_follows_the_preregistered_rule(primary, call):
    assert fv.verdict(primary)["call"] == call


def test_scoring_fix_mask_restores_status():
    from mailroom_sandbox import scoring_hotfixes as sh

    before = sh.current_ids()
    with fv.scoring_fix_masked("SHF-024"):
        assert "SHF-024" not in sh.current_ids()
    assert sh.current_ids() == before


def _docs(outcomes: list[str], scores: list[float | None]) -> dict:
    return {f"DOC-{i:03d}": {"class": "contract" if i % 2 else "insurance_claim", "outcome": o, "score": s,
                             "header_unseen": 0, "cost": 0.001}
            for i, (o, s) in enumerate(zip(outcomes, scores))}


def test_readout_pairs_by_document_and_refuses_heldout(tmp_path, monkeypatch):
    control, treatment = tmp_path / "off", tmp_path / "on"
    for d in (control, treatment):
        d.mkdir()
        (d / "spec.lock.json").write_text(json.dumps(_lock()))
    n = 40
    a = _docs(["review"] * 20 + ["correct_archive"] * 10 + ["wrong_archive"] * 10, [0.7] * 20 + [0.95] * 10 + [0.6] * 10)
    b = _docs(["correct_archive"] * 15 + ["review"] * 5 + ["correct_archive"] * 10 + ["wrong_archive"] * 10,
              [0.95] * 15 + [0.7] * 5 + [0.95] * 10 + [0.6] * 10)
    monkeypatch.setattr(fv, "doc_outcomes", lambda run_dir, bars: a if run_dir == control else b)
    monkeypatch.setattr(fv, "_judge_side", lambda *args: {"judged": 0, "total": {}, "by_class": {}, "skipped": {}})
    sets = {f"DOC-{i:03d}": "dev" for i in range(n)}
    report = fv.readout(control, treatment, assignments=sets, n_perm=2000)
    assert report["paired_docs"] == n
    review = report["primary"]["review"]
    assert (review["control_only"], review["treatment_only"]) == (15, 0)
    assert report["primary"]["correct_archive"]["diff"] == pytest.approx(15 / n)
    assert report["verdict"]["call"] == "improves"
    assert "Verdict: **improves**" in fv.render_markdown(report)
    sets["DOC-003"] = "heldout"
    with pytest.raises(fv.FixValidationError, match="outside dev/calibration"):
        fv.readout(control, treatment, assignments=sets, n_perm=200)


def test_missing_identity_cannot_make_two_arms_match():
    reasons = fv.pair_refusals({}, {})
    assert any("dataset_sha256" in r for r in reasons)
    assert any("staged_overlay" in r for r in reasons)


def test_readout_verifies_dataset_bytes_and_finished_state(tmp_path):
    import hashlib

    from mailroom_sandbox.job import gate

    data = tmp_path / "dataset.jsonl"
    data.write_text("{}\n")
    lock = _lock(sha256=hashlib.sha256(data.read_bytes()).hexdigest())
    (tmp_path / "spec.lock.json").write_text(json.dumps(lock))
    with pytest.raises(fv.FixValidationError, match="checkpoint"):
        fv.doc_outcomes(tmp_path, gate.load_bars())
    (tmp_path / "checkpoint.json").write_text(json.dumps({"state": "done"}))
    data.write_text('{"changed": true}\n')
    with pytest.raises(fv.FixValidationError, match="changed since the lock"):
        fv.doc_outcomes(tmp_path, gate.load_bars())
