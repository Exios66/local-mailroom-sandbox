"""The HF-038/HF-039 paired comparison: two arms that differ only in the two judge switches."""

from __future__ import annotations

import json
import os
from pathlib import Path

import pytest
import yaml

from mailroom_sandbox.corpus import prepare_subset
from mailroom_sandbox.job.spec import load_run_spec

ROOT = Path(__file__).resolve().parents[1]
RUNS = ROOT / "config" / "runs"
SLICE = RUNS / "production" / "slice-0100.yaml"
ARMS = {"off": False, "on": True}
SWITCHES = ("judge_before_confidence_retry", "judge_class_guidance")
#: Governor keys the cost audit added to the production slices after this pair was built.
COST_AUDIT_KEYS = {"sorter_ceiling", "spend_usd"}
# The v9.3 cache: the ranked draw keys on filename and id, so it is the same on the header-restored text.
CACHE_REL = "data/cache/Lucius-Morningstar__mailroom-dataset__ff4ca546d434/ground_truth_all.jsonl"
COUNTS = {"contract": 9, "corporate_record": 7, "correspondence": 15, "insurance_claim": 16,
          "merger_agreement": 3}


# The retry keys the slices dropped after these pairs were built (no verification retry, 2026-12-01).
RETRY_KEYS = ("judge_max_passes", "arbiter_retry_max", "judge_exhausted_to_arbiter")


_PROMOTED_2026_12_01 = {  # agent: (prompt the frozen arm ran, slice prompt since the 2026-12-01 promotion)
    "corporate_records_specialist": ("corporate_records_specialist_condensed_v1", "corporate_records_specialist_condensed_v2"),
    "correspondence_specialist": ("correspondence_specialist_condensed_v3", "correspondence_specialist_condensed_v6"),
    "insurance_claims_specialist": ("insurance_claims_specialist_condensed_v3", "insurance_claims_specialist_condensed_v5"),
}


def _without_retry_budget(confidence: dict) -> dict:
    out = {k: v for k, v in confidence.items() if k not in RETRY_KEYS}
    out["by_class"] = {c: {k: v for k, v in (e or {}).items() if k not in RETRY_KEYS}
                       for c, e in (confidence.get("by_class") or {}).items()}
    return out


def _raw(path: Path) -> dict:
    return yaml.safe_load(path.read_text(encoding="utf-8"))


def _arm(arm: str) -> Path:
    return RUNS / f"ab-judge-patches-rc14-{arm}.yaml"


def _without_arm(raw: dict) -> dict:
    """The arm's spec with its id, tags, draw size, caps and the two switches removed."""
    out = json.loads(json.dumps(raw))
    out.pop("run_id")
    out["trace"].pop("tags")
    out["dataset"]["strata"].pop("buckets")
    for key in ("max_wall_seconds", "api_cost_cap_usd"):
        out["job"].pop(key)
    for key in SWITCHES:
        out["confidence"].pop(key, None)
    return out


@pytest.mark.parametrize("arm", sorted(ARMS))
def test_arm_validates_and_sets_both_switches(arm):
    spec = load_run_spec(_arm(arm))
    assert spec.run_id == f"ab-judge-patches-rc14-{arm}"
    for key in SWITCHES:
        assert spec.confidence[key] is ARMS[arm]
    assert spec.dataset.staged_overlay == "9.3.1-rc.14"
    assert spec.job.api_cost_cap_usd == 1.5
    assert spec.job.max_wall_seconds == 5400


def test_arms_differ_only_in_the_switches():
    off, on = (_raw(_arm(a)) for a in ("off", "on"))
    assert _without_arm(off) == _without_arm(on)
    assert off["dataset"]["strata"] == on["dataset"]["strata"]


@pytest.mark.parametrize("arm", sorted(ARMS))
def test_arm_is_slice_0100_at_half_the_draw(arm):
    raw, base = _raw(_arm(arm)), _raw(SLICE)
    # The pair keeps the rc.14 cut it was built on (test_arm_validates_and_sets_both_switches) when
    # the slices move to a later cut, and the contracts prompt it ran with (v3) when the slices move to
    # v4 with rc.17; everything else is slice-0100's.
    # The same holds for the governor keys the cost audit (2026-12-01) added to the slices afterwards:
    # the arms keep the call budgets they were built with and never carry the two.
    arm_spec, slice_spec = _without_arm(raw), _without_arm(base)
    for spec in (arm_spec, slice_spec):
        spec["dataset"].pop("staged_overlay")
    assert arm_spec["prompt"]["agents"].pop("contracts_specialist")["file"] == "contracts_specialist_condensed_v3"
    slice_spec["prompt"]["agents"].pop("contracts_specialist")
    assert not COST_AUDIT_KEYS & set(arm_spec["job"]["governor"])
    for key in COST_AUDIT_KEYS:
        slice_spec["job"]["governor"].pop(key)
    # The slices dropped the verification retry afterwards (2026-12-01); the arms keep their budgets.
    for spec in (arm_spec, slice_spec):
        spec["confidence"] = _without_retry_budget(spec["confidence"])
    # The slices run the proven toggles by default since 2026-12-01; the arms keep the extraction they ran.
    for key in ("evidence_check", "subclass_field_note"):
        assert key not in arm_spec["job"] and slice_spec["job"].pop(key) is True
    # ...and moved the reviewer to question set 3.3.0 on jev-1.14; the arms keep the v2 reviewer they ran.
    assert arm_spec.pop("reviewer")["questions"] == "reviewer_decisions_v2"
    assert slice_spec.pop("reviewer")["questions"] == "reviewer_decisions_v3.5.0"
    # ...and promoted the best-candidate prompts (2026-12-01); the arms keep the prompts they ran.
    for agent, (ran, now) in _PROMOTED_2026_12_01.items():
        assert arm_spec["prompt"]["agents"].pop(agent)["file"] == ran
        assert slice_spec["prompt"]["agents"].pop(agent)["file"] == now
    assert arm_spec == slice_spec
    counts = {row["doc_class"]: row["count"] for row in raw["dataset"]["strata"]["buckets"]}
    assert counts == COUNTS


def test_arms_draw_the_same_documents_inside_slice_0100(tmp_path):
    env = os.environ.get("SANDBOX_DATASET_CACHE")
    cache = Path(env).expanduser() if env else ROOT / CACHE_REL
    if not cache.is_file():
        pytest.skip("cached ground_truth_all.jsonl not present (set SANDBOX_DATASET_CACHE)")
    update = {"provider": "file", "local_path": str(cache), "interim_labels": False, "staged_overlay": None}

    def ids(path: Path) -> list[str]:
        dest = tmp_path / f"{path.stem}.jsonl"
        prepare_subset(load_run_spec(path).dataset.model_copy(update=update), dest)
        with dest.open(encoding="utf-8") as fh:  # not splitlines(): doc_text may hold U+2028
            return [json.loads(line)["id"] for line in fh if line.strip()]

    off, on = ids(_arm("off")), ids(_arm("on"))
    assert off == on
    assert len(off) == sum(COUNTS.values())
    assert set(off) < set(ids(SLICE))
