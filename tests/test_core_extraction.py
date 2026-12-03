"""Core-only extraction: the run-spec switch, its lock hash and its activation (design section 2)."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from mailroom_sandbox import core_fields
from mailroom_sandbox import runtime
from mailroom_sandbox import subclass_extraction as sx
from mailroom_sandbox import subclass_fields as sf
from mailroom_sandbox.job.spec import DatasetSpec, RunSpec, spec_core, spec_hash


def _spec(task="pipeline", **fields):
    job = {"mock": True, **fields.pop("job", {})}
    return RunSpec(run_id="r-core", task=task, dataset=DatasetSpec(local_path="file:///x.jsonl"),
                   engine={"kind": "vllm-local", "modal": None}, job=job, **fields)


@pytest.fixture
def switch_off():
    sx.deactivate()
    yield
    sx.deactivate()


def test_core_fields_only_for_pipeline():
    with pytest.raises(ValidationError, match=r"job\.core_fields narrows pipeline extraction"):
        _spec(task="sorter", job={"core_fields": "v1"})


def test_core_fields_accepts_only_v1():
    with pytest.raises(ValidationError):
        _spec(job={"core_fields": "v2"})
    assert _spec(job={"core_fields": "v1"}).job.core_fields == "v1"
    assert _spec().job.core_fields is None


def test_core_fields_refused_with_merger_subclass_fields():
    with pytest.raises(ValidationError, match=r"job\.core_fields.*job\.merger\.subclass_fields"):
        _spec(job={"core_fields": "v1", "merger": {"subclass_fields": True}})
    # A merger block that does not narrow its schema composes.
    assert _spec(job={"core_fields": "v1", "merger": {"gap_retry": False}}).job.core_fields == "v1"


GATE = {"model": "openai/gpt-6-luna-decisions", "questions": "extraction_gate_v1.3.0"}
RESOLVER = {"model": "openai/gpt-6-luna-decisions", "questions": "closed_field_resolver_v1.0.0"}
UNTRACED = {
    "archive_gate": {"decision_slots": {"archive_gate": {"mode": "enforce"}}, "extraction_gate": GATE},
    "field_review": {"decision_slots": {"field_review": {"mode": "enforce"}}},
    "closed_field_resolver": {"decision_slots": {"closed_field_resolver": {"mode": "resolve"}, "resolver": RESOLVER}},
}


@pytest.mark.parametrize("slot", sorted(UNTRACED))
def test_core_fields_refuses_untraced_slots(slot):
    kwargs = UNTRACED[slot]
    assert _spec(**kwargs).job.core_fields is None  # the same block is valid without the switch
    with pytest.raises(ValidationError, match=rf"job\.core_fields.*{slot}"):
        _spec(job={"core_fields": "v1"}, **kwargs)


def test_core_fields_refuses_gate_key_fields():
    slots = {"gate_key_fields": ["vendor"]}
    assert _spec(decision_slots=slots).job.core_fields is None
    with pytest.raises(ValidationError, match=r"job\.core_fields.*gate_key_fields"):
        _spec(job={"core_fields": "v1"}, decision_slots=slots)


def test_core_fields_allows_baseline_slots():
    spec = _spec(job={"core_fields": "v1"},
                 decision_slots={"archive_gate": {"mode": "baseline"}, "sorter_reviewer": {"mode": "baseline"}})
    assert spec.job.core_fields == "v1"


def test_core_fields_hashed_only_when_set():
    plain = spec_core(_spec())["job"]
    assert "core_fields" not in plain and "core_fields_sha256" not in plain
    on = spec_core(_spec(job={"core_fields": "v1"}))["job"]
    assert on["core_fields"] == "v1"
    assert on["core_fields_sha256"] == core_fields.read_core_fields()[1]
    # Everything else in the lock core is unchanged by the switch.
    assert {k: v for k, v in on.items() if k not in ("core_fields", "core_fields_sha256")} == plain
    assert spec_hash(_spec()) != spec_hash(_spec(job={"core_fields": "v1"}))


def _lock(core_sha):
    return {"profile": "modal-vllm", "task": "pipeline",
            "job": {"subclass_schemas": True, "core_fields": "v1"},
            "spec_core": {"job": {"subclass_fields_sha256": sf.field_lists_sha256(),
                                  "core_fields_sha256": core_sha}}}


def test_activation_refuses_sha_mismatch(monkeypatch, switch_off):
    monkeypatch.setenv("VLLM_BASE_URL", "https://example.invalid/v1")
    with pytest.raises(RuntimeError, match="core field list"):
        with runtime.locked_runtime(_lock("0" * 64), {}):
            runtime.activate("modal-vllm", load_env_file=False)
    assert not sx.active()


def test_activation_passes_the_core_lists(monkeypatch, switch_off):
    monkeypatch.setenv("VLLM_BASE_URL", "https://example.invalid/v1")
    lists, sha = core_fields.read_core_fields()
    with runtime.locked_runtime(_lock(sha), {}):
        runtime.activate("modal-vllm", load_env_file=False)
    assert sx.active() and sx.core_lists() == lists
    # A lock without the switch clears it again, and so does deactivation.
    lock = _lock(sha)
    lock["job"].pop("core_fields")
    with runtime.locked_runtime(lock, {}):
        runtime.activate("modal-vllm", load_env_file=False)
    assert sx.active() and sx.core_lists() is None
    sx.deactivate()
    assert sx.core_lists() is None
