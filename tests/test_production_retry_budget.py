"""The production slices run with no verification retry for every class, mergers included.

One judge pass, no arbiter re-extraction and HF-011 off (owner decision, 2026-12-01; evidence in
reports/pipeline-smoke/9.3.1-rc.17/diagnosis-v1.md). ``get_confidence_thresholds`` lets a class's
``by_class`` entry override the global keys, which is how the rc17 ``-noretry`` arms kept the merger's
retries, so this resolves each class's effective budget rather than reading the global block.
"""

from __future__ import annotations

from pathlib import Path

import pytest
import yaml

from mailroom_sandbox.job.routing_audit import effective_thresholds, thresholds_for
from mailroom_sandbox.job.spec import RunSpec, load_run_spec

ROOT = Path(__file__).resolve().parents[1]
NO_RETRY = {"judge_max_passes": 1, "arbiter_retry_max": 0, "judge_exhausted_to_arbiter": False}
CLASSES = ("contract", "corporate_record", "correspondence", "insurance_claim", "merger_agreement")
SLICES = sorted((ROOT / "config/runs/production").glob("slice-*.yaml"))


def _budget(confidence, doc_class: str) -> dict:
    resolved = thresholds_for(effective_thresholds(confidence), doc_class)
    return {key: resolved.get(key) for key in NO_RETRY}


@pytest.mark.parametrize("path", SLICES, ids=lambda p: p.name)
def test_every_class_of_every_production_slice_resolves_to_no_verification_retry(path):
    confidence = load_run_spec(path).confidence
    assert {cls: _budget(confidence, cls) for cls in CLASSES} == dict.fromkeys(CLASSES, NO_RETRY)


def test_a_class_entry_that_restores_retries_is_caught():
    """The guard resolves overrides: the merger block the -noretry arms ran with brings retries back."""
    spec = RunSpec(confidence={**NO_RETRY, "by_class": {"merger_agreement": {"judge_max_passes": 2,
                                                                             "arbiter_retry_max": 1}}})
    assert _budget(spec.confidence, "contract") == NO_RETRY
    assert _budget(spec.confidence, "merger_agreement") != NO_RETRY


@pytest.mark.parametrize("path", SLICES, ids=lambda p: p.name)
def test_production_slices_take_the_overlay_judge_archive_score_and_no_agreement_routing(path):
    """comparison-v3 rejected HF-055 at 0.8 (two insurance claims archived under target) and reviewer
    agreement routing at 0.6 (a corporate record archived at 0.75). HF-055 at 0.85 was promoted to the
    overlay for mergers and insurance claims on 2026-12-01 (tests/test_judge_archive_default.py); a slice
    sets no cutoff of its own, so it takes exactly that default. Agreement routing stays off."""
    raw = yaml.safe_load(path.read_text())
    confidence = raw.get("confidence") or {}
    blocks = [confidence, *(confidence.get("by_class") or {}).values()]
    assert not [b for b in blocks if "judge_archive_min_score" in b]
    resolved = effective_thresholds(load_run_spec(path).confidence)
    assert {c: thresholds_for(resolved, c).get("judge_archive_min_score") for c in CLASSES} == {
        "contract": None, "corporate_record": None, "correspondence": None,
        "insurance_claim": 0.85, "merger_agreement": 0.85}
    assert "gate_signal" not in (raw.get("reviewer") or {})
