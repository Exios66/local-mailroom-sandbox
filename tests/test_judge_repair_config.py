"""The supported run-spec path enables HF-038/HF-039/HF-041 and preserves their identity."""

from __future__ import annotations

from pathlib import Path

import pytest
import yaml
from _arbiter_harness import Script, activate_profile, run
from _arbiter_harness import arbiter_harness_state as arbiter_harness_state
from pydantic import ValidationError

from mailroom_sandbox import runtime, vendor_hotfixes as vh
from mailroom_sandbox.job.routing_audit import effective_thresholds, legacy_thresholds, thresholds_for
from mailroom_sandbox.job.spec import RunSpec, load_run_spec

FLAGS = ("judge_before_confidence_retry", "judge_class_guidance", "judge_field_contract",
         "specialist_field_definitions")
ROOT = Path(__file__).resolve().parents[1]


def _confidence(key, value, scope):
    block = {key: value}
    return block if scope == "global" else {"by_class": {"corporate_record": block}}


@pytest.mark.parametrize("key", FLAGS)
@pytest.mark.parametrize("scope", ["global", "class"])
@pytest.mark.parametrize("value", [True, False])
def test_run_spec_accepts_boolean_repair_flags_and_hashes_them(key, scope, value):
    spec = RunSpec(confidence=_confidence(key, value, scope))
    assert RunSpec.model_validate_json(spec.model_dump_json()).confidence == spec.confidence
    assert spec.spec_hash() != RunSpec().spec_hash()
    assert spec.spec_hash() != RunSpec(confidence=_confidence(key, not value, scope)).spec_hash()


@pytest.mark.parametrize("key", FLAGS)
@pytest.mark.parametrize("scope", ["global", "class"])
@pytest.mark.parametrize("value", ["true", "false", 0, 1, None])
def test_run_spec_refuses_nonboolean_repair_flags(key, scope, value):
    with pytest.raises(ValidationError, match="must be true or false"):
        RunSpec(confidence=_confidence(key, value, scope))


@pytest.mark.usefixtures("arbiter_harness_state")
@pytest.mark.parametrize("scope", ["default", "global", "class"])
def test_parsed_config_reaches_the_real_graph_and_judge(monkeypatch, tmp_path, scope):
    """No patch of threshold lookup: YAML -> RunSpec -> activation -> compiled graph."""
    raw = yaml.safe_load((ROOT / "config/runs/production/slice-0100.yaml").read_text())
    flags = dict.fromkeys(FLAGS, True)
    if scope == "global":
        raw["confidence"].update(flags)
    elif scope == "class":
        raw["confidence"]["by_class"]["corporate_record"].update(flags)
    # This config is parsed only; the graph runs one scripted document with no provider call.
    raw["run_id"] = "judge-repair-offline"
    path = tmp_path / "repair.yaml"
    path.write_text(yaml.safe_dump(raw))
    spec = load_run_spec(path)
    frozen = effective_thresholds(spec.confidence)
    bg = activate_profile(monkeypatch, tmp_path, "openrouter")
    runtime.activate("openrouter", load_env_file=False, confidence=frozen)
    bg.reset_compiled_graph()

    from agents.judge import CompletenessJudge
    from graph import routing

    for key in FLAGS:
        assert routing._thresholds_for({"doc_type": "corporate_record"})[key] is True
    assert frozen["by_class"]["insurance_claim"]["archive_min_extraction_confidence"] == 0.96
    # The slices run no verification retry (one judge pass, no arbiter): a partial verdict parks.
    result = run(bg, monkeypatch, Script(confs=[0.5, 0.95],
                 judge=[("partial", "accurate"), ("complete", "accurate")], arbiter=["retry_extraction"]))
    assert result["extract_calls"] == 1
    assert result["path"][result["path"].index("extract") + 1] == "judge_verify"
    assert result["arbiter"] == 0 and result["judge_passes"] == 1
    assert result["stage"] == "review"
    # The partial completeness verdict skips accuracy.
    assert result["judge_c"] == 1 and result["judge_a"] == 0
    assert len(result["judge_prompts"]) == 1
    # A complete first verdict still archives, after both judge questions.
    result = run(bg, monkeypatch, Script(confs=[0.95], judge=[("complete", "accurate")]))
    assert result["stage"] == "archived" and result["arbiter"] == 0 and result["judge_passes"] == 1
    assert result["judge_c"] == 1 and result["judge_a"] == 1 and len(result["judge_prompts"]) == 2
    assert all(vh.CLASS_JUDGE_GUIDANCE["corporate_record"] in prompt for prompt in result["judge_prompts"])
    assert all(vh.JUDGE_FIELD_CONTRACT_RULES in prompt for prompt in result["judge_prompts"])
    assert vh._has_layer(CompletenessJudge.judge_extraction_correctness, "HF-013")
    assert vh._has_layer(CompletenessJudge.judge_extraction_correctness, "HF-041")


def test_fresh_runs_enable_repairs_but_legacy_locks_keep_their_recorded_settings():
    fresh = effective_thresholds()
    historical = legacy_thresholds()
    for doc_type in vh.CLASS_JUDGE_GUIDANCE:
        for key in FLAGS:
            assert thresholds_for(fresh, doc_type)[key] is True
            assert thresholds_for(historical, doc_type).get(key) is not True
    # Explicit historical settings survive reconstruction, including class overrides.
    explicit = {FLAGS[0]: True, "by_class": {"corporate_record": {FLAGS[1]: False}}}
    restored = legacy_thresholds(explicit)
    assert restored[FLAGS[0]] is True
    assert restored["by_class"]["corporate_record"][FLAGS[1]] is False


@pytest.mark.usefixtures("arbiter_harness_state")
@pytest.mark.parametrize("frozen", [False, True])
def test_historical_activation_does_not_inherit_new_defaults(monkeypatch, tmp_path, frozen):
    activate_profile(monkeypatch, tmp_path, "openrouter")
    lock = {"profile": "openrouter", "job": {}, "confidence": {}}
    if frozen:
        lock["effective_confidence"] = effective_thresholds(dict.fromkeys(FLAGS, False))
    with runtime.locked_runtime(lock, {}):
        runtime.activate(load_env_file=False)
    from graph import routing

    for key in FLAGS:
        assert routing._thresholds_for({"doc_type": "corporate_record"}).get(key) is not True


@pytest.mark.usefixtures("arbiter_harness_state")
@pytest.mark.parametrize("failing", ["c", "a"])
@pytest.mark.parametrize("recovers", [True, False])
def test_default_guidance_keeps_judge_parse_repair_bounded(monkeypatch, tmp_path, failing, recovers):
    bg = activate_profile(monkeypatch, tmp_path, "openrouter")
    policy = f"parse_{failing}_once" if recovers else f"parse_{failing}"
    out = run(bg, monkeypatch, Script(judge=[policy]))
    assert out[f"judge_{failing}"] + out[f"judge_{failing}_reasks"] == 2
    assert out["judge_passes"] == 1 and out["extract_calls"] == 1
    assert out["arbiter"] == 0
    assert out["stage"] == ("archived" if recovers else "review")
    assert (out["state"]["judge_verdict"] == "judge_error") is not recovers
    assert all(vh.CLASS_JUDGE_GUIDANCE["corporate_record"] in prompt for prompt in out["judge_prompts"])
