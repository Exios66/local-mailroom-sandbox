"""HF-055 at 0.85 is the default for merger agreements and insurance claims, and only for them.

The overlay sets ``judge_archive_min_score: 0.85`` on both classes (promoted 2026-12-01). These tests
resolve the thresholds a production slice actually runs with (vendored, overlay, components, run
block) and feed them to the real vendored ``judge_verify`` route with HF-055 applied: a first-pass
partial verdict at 0.85 archives on those two classes and parks on every other class, and the usual
guards (later pass, lower score, HF-035's insurance floor) still park it. Network-free; no LLM calls.
"""
from __future__ import annotations

from pathlib import Path

import pytest

import mailroom_sandbox.dojo_source  # noqa: F401 — puts the vendored pipeline on the path
from mailroom_sandbox import vendor_hotfixes as vh
from mailroom_sandbox.job.routing_audit import effective_thresholds, thresholds_for
from mailroom_sandbox.job.spec import load_run_spec

ROOT = Path(__file__).resolve().parents[1]
SLICE = ROOT / "config/runs/production/slice-0100.yaml"
PROMOTED = ("insurance_claim", "merger_agreement")
FIELDS = {"insurance_claim": {"claim_number": "CLM-1"}, "merger_agreement": {"target_company": "Acme"},
          "contract": {"document_name": "Supply Agreement"}, "corporate_record": {"entity_name": "Acme Inc."},
          "correspondence": {"sender": "A. Smith"}}


@pytest.fixture
def route(monkeypatch):
    """Route a ``judge_verify`` state on slice-0100's resolved per-class thresholds."""
    from graph import route_spec, routing

    assert vh.apply_hotfixes()["HF-055"] == "applied"
    resolved = effective_thresholds(load_run_spec(SLICE).confidence)
    monkeypatch.setattr(routing, "_thresholds_for", lambda state: thresholds_for(resolved, state["doc_type"]))
    spec = {s.node: s for s in route_spec.ROUTE_SPECS}["judge_verify"]
    return lambda state: route_spec.decide_route(spec, state)


def _partial(doc_type: str, score: float = 0.85, **extra) -> dict:
    return {"doc_id": "DOC-1", "doc_type": doc_type, "extraction_confidence": 0.98, "judge_pass_count": 1,
            "judge_verdict": "partial", "judge_score": score, "extracted_data": dict(FIELDS[doc_type]), **extra}


def test_the_overlay_default_is_0_85_on_mergers_and_insurance_only():
    resolved = effective_thresholds({})
    assert {c: thresholds_for(resolved, c).get(vh.JUDGE_ARCHIVE_KEY) for c in FIELDS} == {
        "insurance_claim": 0.85, "merger_agreement": 0.85,
        "contract": None, "corporate_record": None, "correspondence": None}


@pytest.mark.parametrize("doc_type", PROMOTED)
def test_a_first_pass_partial_at_0_85_archives_and_below_it_parks(route, doc_type):
    assert route(_partial(doc_type)) == "compile_report"
    assert route(_partial(doc_type, 0.849)) == "human_review"
    assert route(_partial(doc_type, judge_pass_count=2)) == "human_review"
    assert route(_partial(doc_type, judge_verdict="incomplete")) == "human_review"


@pytest.mark.parametrize("doc_type", ["contract", "corporate_record", "correspondence"])
def test_other_classes_park_a_partial_whatever_its_score(route, doc_type):
    assert route(_partial(doc_type, 0.99)) == "human_review"


def test_the_insurance_extraction_floor_still_parks_a_high_judge_score(route):
    # HF-035: the slices archive an insurance claim only at extraction confidence 0.96 or above.
    assert route(_partial("insurance_claim", 0.95, extraction_confidence=0.95)) == "human_review"


def test_a_run_may_turn_the_default_off_for_a_class():
    off = effective_thresholds({"by_class": {"insurance_claim": {vh.JUDGE_ARCHIVE_KEY: None}}})
    assert vh.judge_archive_cutoff(type("R", (), {"_thresholds_for": lambda self, s: thresholds_for(off, s["doc_type"])})(),
                                   {"doc_type": "insurance_claim"}) is None
