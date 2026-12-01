"""HF-007 per-class control: confidence.judge_above_band locks whether a class judges above its band."""

from __future__ import annotations

from pathlib import Path

import pytest
import yaml
from _arbiter_harness import Script, activate_profile, run
from _arbiter_harness import arbiter_harness_state as arbiter_harness_state
from pydantic import ValidationError

from mailroom_sandbox import runtime
from mailroom_sandbox.job.routing_audit import effective_thresholds, legacy_thresholds, thresholds_for
from mailroom_sandbox.job.spec import RunSpec, load_run_spec

ROOT = Path(__file__).resolve().parents[1]


def _configure(monkeypatch, **overrides):
    from graph import routing

    original = routing._thresholds_for
    monkeypatch.setattr(routing, "_thresholds_for", lambda state: {**original(state), **overrides})


@pytest.fixture
def openrouter(monkeypatch, tmp_path):
    return activate_profile(monkeypatch, tmp_path, "openrouter")


@pytest.mark.usefixtures("arbiter_harness_state")
@pytest.mark.parametrize("setting", [None, True])
def test_by_default_a_confident_extraction_is_still_judged(openrouter, monkeypatch, setting):
    _configure(monkeypatch, **({} if setting is None else {"judge_above_band": setting}), judge_band_high=0.97)
    out = run(openrouter, monkeypatch, Script(confs=[0.99]))
    assert out["judge_passes"] == 1 and out["judge_c"] == 1 and out["stage"] == "archived"


@pytest.mark.usefixtures("arbiter_harness_state")
def test_off_skips_the_judge_above_the_class_band_and_saves_both_judge_calls(openrouter, monkeypatch):
    _configure(monkeypatch, judge_above_band=False, judge_band_high=0.97)
    out = run(openrouter, monkeypatch, Script(confs=[0.99]))
    assert out["judge_c"] == out["judge_a"] == 0 and out["judge_passes"] == 0
    assert out["stage"] == "archived" and "judge_verify" not in out["path"]


@pytest.mark.usefixtures("arbiter_harness_state")
def test_off_still_judges_inside_the_band(openrouter, monkeypatch):
    _configure(monkeypatch, judge_above_band=False, judge_band_high=0.97)
    out = run(openrouter, monkeypatch, Script(confs=[0.95]))
    assert out["judge_passes"] == 1 and out["judge_c"] == 1


@pytest.mark.usefixtures("arbiter_harness_state")
def test_off_never_clears_an_archive_floor(openrouter, monkeypatch):
    """Skipping the judge never archives an extraction under HF-035's floor (it rereads, then parks)."""
    _configure(monkeypatch, judge_above_band=False, judge_band_high=0.90,
               archive_min_extraction_confidence=0.96, retry_max=1)
    out = run(openrouter, monkeypatch, Script(confs=[0.93, 0.93]))
    assert out["stage"] == "review" and "compile_report" not in out["path"]


@pytest.mark.usefixtures("arbiter_harness_state")
def test_a_per_class_setting_reaches_the_real_graph_for_that_class_only(monkeypatch, tmp_path):
    raw = yaml.safe_load((ROOT / "config/runs/production/slice-0100.yaml").read_text())
    raw["confidence"]["by_class"]["corporate_record"].update(judge_above_band=False, judge_band_high=0.97)
    raw["run_id"] = "judge-band-offline"
    path = tmp_path / "band.yaml"
    path.write_text(yaml.safe_dump(raw))
    frozen = effective_thresholds(load_run_spec(path).confidence)
    bg = activate_profile(monkeypatch, tmp_path, "openrouter")
    runtime.activate("openrouter", load_env_file=False, confidence=frozen)
    bg.reset_compiled_graph()
    from graph import routing

    assert routing._thresholds_for({"doc_type": "corporate_record"})["judge_above_band"] is False
    assert routing._thresholds_for({"doc_type": "contract"})["judge_above_band"] is True
    assert routing._thresholds_for({"doc_type": "insurance_claim"})["judge_above_band"] is True
    out = run(bg, monkeypatch, Script(confs=[0.99]))  # the harness document is a corporate record
    assert out["judge_c"] == 0 and out["stage"] == "archived"


def test_production_slices_still_judge_every_class():
    for path in sorted((ROOT / "config/runs/production").glob("slice-*.yaml")):
        frozen = effective_thresholds(load_run_spec(path).confidence)
        for cls in ("contract", "corporate_record", "correspondence", "insurance_claim", "merger_agreement"):
            assert thresholds_for(frozen, cls).get("judge_above_band", True) is True, (path.name, cls)


@pytest.mark.parametrize("confidence", [
    {"judge_above_band": False},
    {"by_class": {"correspondence": {"judge_above_band": False}}},
])
def test_off_without_an_explicit_band_is_refused(confidence):
    with pytest.raises(ValidationError, match="needs an explicit"):
        RunSpec(confidence=confidence)


@pytest.mark.parametrize("confidence", [
    {"judge_above_band": False, "judge_band_high": 0.97},
    {"by_class": {"correspondence": {"judge_above_band": False, "judge_band_high": 0.97}}},
    {"judge_band_high": 0.97, "by_class": {"correspondence": {"judge_above_band": False}}},
])
def test_off_with_a_band_is_accepted_and_hashed(confidence):
    spec = RunSpec(confidence=confidence)
    assert spec.spec_hash() != RunSpec().spec_hash()


@pytest.mark.parametrize("value", ["false", 0, None])
def test_a_non_boolean_setting_is_refused(value):
    with pytest.raises(ValidationError, match="must be true or false"):
        RunSpec(confidence={"judge_above_band": value, "judge_band_high": 0.97})


def test_a_historical_lock_keeps_judging_above_the_band():
    """A lock that never set the key resumes with today's behavior (judge above the band)."""
    block = legacy_thresholds({})
    for cls in ("contract", "correspondence"):
        assert thresholds_for(block, cls).get("judge_above_band", True) is True


def test_a_global_off_is_accepted_when_every_live_class_has_its_own_band():
    classes = ("contract", "corporate_record", "correspondence", "insurance_claim", "merger_agreement")
    banded = {cls: {"judge_band_high": 0.97} for cls in classes}
    RunSpec(confidence={"judge_above_band": False, "by_class": banded})
    missing = {cls: v for cls, v in banded.items() if cls != "merger_agreement"}
    with pytest.raises(ValidationError, match="every live class"):
        RunSpec(confidence={"judge_above_band": False, "by_class": missing})
