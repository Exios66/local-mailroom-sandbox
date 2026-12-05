"""Preflight lock + drift tests (DMR-027) — network-free."""
from __future__ import annotations
import pytest

import json

from mailroom_sandbox.job import preflight
from mailroom_sandbox.job.spec import (DEFAULT_ENGINE_MODEL, DatasetSpec, JobSpec,
    ReviewerSpec, RunSpec, TraceSpec, run_dir)


def _run_spec(tmp_path, *, rows=2, limit=2, run_id="pf-1") -> RunSpec:
    """Write a tiny local fixture and return an offline sorter RunSpec."""
    path = tmp_path / "f.jsonl"
    with open(path, "w", encoding="utf-8") as fh:
        for i in range(rows):
            cls = "contract" if i % 2 else "insurance_claim"
            fh.write(
                json.dumps(
                    {
                        "id": f"d{i}",
                        "filename": f"{i}.txt",
                        "doc_text": f"t{i}",
                        "expected": cls,
                        "expected_subclass": "service" if i % 2 else "auto",
                    }
                )
                + "\n"
            )
    return RunSpec(
        run_id=run_id,
        task="sorter",
        dataset=DatasetSpec(local_path=f"file://{path}", limit=limit),
        engine={"kind": "vllm-local", "modal": None},
        trace={"sink": "none"},
    )


def test_source_changed_after_preparation_cannot_rewrite_lock_identity(tmp_path, job_data_dir, monkeypatch):
    from mailroom_sandbox.job.checkpoint import RunStore
    spec = _run_spec(tmp_path)
    original_hash = spec.spec_hash()
    original = preflight.prepare_subset
    def changing_source(dataset, destination):
        result = original(dataset, destination)
        dataset.local_file().write_text(dataset.local_file().read_text().replace('t0', 'different text'))
        return result
    monkeypatch.setattr(preflight, "prepare_subset", changing_source)
    report = preflight.preflight(spec, offline=True)
    assert report["status"] == "prepared", report
    lock = RunStore(run_dir(spec.run_id)).read_lock()
    assert lock["spec_hash"] == report["spec_hash"] == original_hash
    assert lock["spec_core"]["dataset"]["sha256"] == lock["dataset"]["metadata"]["sha256"]
    assert spec.spec_hash() != original_hash
    assert preflight.preflight(spec, offline=True)["status"] == "drift_refused"


def test_near_gold_export_after_preparation_cannot_relabel_lock(tmp_path, job_data_dir, monkeypatch):
    """The lock names the near-gold overlay the prepared rows used, not one exported later."""
    from mailroom_sandbox import gold_labels as gl
    from mailroom_sandbox.job.checkpoint import RunStore
    spec = _run_spec(tmp_path, run_id="pf-near-gold")
    spec.dataset.near_gold_labels = True
    monkeypatch.setattr(gl, "near_gold_snapshot", lambda root=None: ({}, "a" * 64, []))
    original = preflight.prepare_subset

    def export_lands(dataset, destination):
        result = original(dataset, destination)
        monkeypatch.setattr(gl, "near_gold_fingerprint", lambda root=None: "b" * 64)
        return result
    monkeypatch.setattr(preflight, "prepare_subset", export_lands)
    report = preflight.preflight(spec, offline=True)
    assert report["status"] == "prepared", report
    lock = RunStore(run_dir(spec.run_id)).read_lock()
    assert lock["dataset"]["metadata"]["near_gold_labels"]["overlay_sha256"] == "a" * 64
    assert lock["spec_core"]["dataset"]["near_gold_labels"] == "a" * 64
    assert preflight.preflight(spec, offline=True)["status"] == "drift_refused"


def test_legacy_filter_identity_is_not_assumed_unfiltered(tmp_path, job_data_dir):
    """Pre-filter hashes cannot certify whether the old subset was filtered."""
    from mailroom_sandbox.job.checkpoint import RunStore
    from mailroom_sandbox.job.spec import spec_hash
    spec = _run_spec(tmp_path)
    assert preflight.preflight(spec, offline=True)["status"] == "prepared"
    store = RunStore(run_dir(spec.run_id))
    lock = store.read_lock()
    lock["dataset"].pop("selection", None)
    lock["spec_core"]["dataset"].pop("require_task_gt", None)
    lock["spec_hash"] = spec_hash(spec)
    store.lock_path.write_text(json.dumps(lock))
    before = store.lock_path.read_bytes()
    assert preflight.preflight(spec, offline=True)["status"] == "drift_refused"
    assert store.lock_path.read_bytes() == before


@pytest.mark.parametrize(("concurrency", "max_inputs", "mock", "ok"),
                         [(6, 0, False, False), (1, 0, False, True), (6, 6, False, True), (6, 0, True, True)])
def test_preflight_refuses_concurrency_modal_would_serialize(tmp_path, job_data_dir, concurrency, max_inputs, mock, ok):
    from mailroom_sandbox.job.spec import EngineSpec, ModalSpec

    spec = _run_spec(tmp_path, run_id=f"pf-serial-{concurrency}-{max_inputs}-{mock}")
    spec.engine = EngineSpec(kind="modal-vllm", modal=ModalSpec(app="sandbox-vllm"))
    spec.engine.vllm.max_inputs = max_inputs
    spec.job.concurrency = concurrency
    spec.job.mock = mock  # a mock run calls no vLLM endpoint, so it is not refused
    report = preflight.preflight(spec, offline=True)
    assert (report["status"] == "prepared") is ok
    assert ok or "max_inputs" in json.dumps(report)


def test_preflight_locks_runbook_identity_without_hashing_it(tmp_path):
    """runbook_id is stored on the lock but excluded from spec_hash."""
    from mailroom_sandbox.job.checkpoint import RunStore

    spec = _run_spec(tmp_path, run_id="report-group-lock")
    expected_hash = spec.spec_hash()
    spec.runbook_id = "grid-1l4"

    assert spec.spec_hash() == expected_hash
    report = preflight.preflight(spec, offline=True)
    assert report["status"] == "prepared", report

    lock = RunStore(run_dir(spec.run_id)).read_lock()
    assert lock["runbook_id"] == "grid-1l4"
    assert lock["report_group"] == "SAND-37"
    assert lock["spec_hash"] == expected_hash


@pytest.mark.parametrize("initial_filter", [False, True])
def test_task_gt_filter_drift_refuses_to_reuse_the_old_subset(tmp_path, job_data_dir, initial_filter):
    """Changing the task-GT filter cannot silently resume with the previous rows."""
    from pathlib import Path

    from mailroom_sandbox.job.checkpoint import RunStore

    source = tmp_path / "contracts.jsonl"
    source.write_text("".join(json.dumps(row) + "\n" for row in [
        {"id": "a", "filename": "a.txt", "expected_doc_class": "contract", "doc_text": "empty GT"},
        {"id": "b", "filename": "b.txt", "expected_doc_class": "contract", "doc_text": "labeled",
         "expected_fields": {"cuad_clause_labels": {"Parties": ["Acme"]}}},
    ]), encoding="utf-8")
    spec = RunSpec(
        run_id="task-gt-filter", task="sorter",
        dataset=DatasetSpec(local_path=str(source), require_task_gt=initial_filter),
        engine={"kind": "vllm-local", "modal": None}, trace={"sink": "none"},
    )
    assert preflight.preflight(spec, offline=True)["status"] == "prepared"
    store = RunStore(run_dir(spec.run_id))
    old_lock = store.lock_path.read_bytes()
    old_subset = store.dataset_path.read_bytes()
    assert [r["id"] for r in store.dataset_rows()] == (["b"] if initial_filter else ["a", "b"])

    spec.dataset.require_task_gt = not initial_filter
    assert preflight.preflight(spec, offline=True)["status"] == "drift_refused"
    assert store.lock_path.read_bytes() == old_lock
    assert store.dataset_path.read_bytes() == old_subset

    report = preflight.preflight(spec, offline=True, force=True)
    assert report["status"] == "prepared", report
    assert [r["id"] for r in store.dataset_rows()] == (["a", "b"] if initial_filter else ["b"])
    assert store.read_lock()["spec_hash"] == spec.spec_hash()
    archived = Path(report["archived"])
    assert (archived / "spec.lock.json").read_bytes() == old_lock
    assert (archived / "dataset.jsonl").read_bytes() == old_subset


def test_preflight_unknown_runbook_id_fails_without_fallback(tmp_path, job_data_dir):
    """An explicit unknown runbook_id fails preflight instead of falling through."""
    spec = _run_spec(tmp_path, run_id="sand40-unknown-runbook")
    spec.runbook_id = "not-a-cataloged-runbook"

    report = preflight.preflight(spec, offline=True)

    assert report["status"] == "failed", report
    check = report["checks"][-1]
    assert check["name"] == "report_group"
    assert check["ok"] is False
    assert "not-a-cataloged-runbook" in check["detail"]


def test_preflight_report_group_drift_refuses_unless_forced(tmp_path, job_data_dir):
    """A changed runbook_id on an existing lock is drift unless --force."""
    spec = _run_spec(tmp_path, run_id="pf-report-group-drift")
    spec.runbook_id = "grid-1l4"
    report = preflight.preflight(spec, offline=True)
    assert report["status"] == "prepared", report
    store = _store(report)
    locked = store.read_lock()
    assert locked["runbook_id"] == "grid-1l4"
    assert locked["report_group"] == "SAND-37"

    drifted = _run_spec(tmp_path, run_id=spec.run_id)
    drifted.dataset = DatasetSpec(local_path=spec.dataset.local_path, limit=spec.dataset.limit)
    drifted.runbook_id = "sand40"
    assert drifted.spec_hash() == spec.spec_hash()

    report2 = preflight.preflight(drifted, offline=True)
    assert report2["status"] == "drift_refused"
    assert store.read_lock()["runbook_id"] == "grid-1l4"
    assert store.read_lock()["report_group"] == "SAND-37"

    report3 = preflight.preflight(drifted, offline=True, force=True)
    assert report3["status"] == "prepared", report3
    relocked = store.read_lock()
    assert relocked["runbook_id"] == "sand40"
    assert relocked["report_group"] == "SAND-40"


def test_preflight_legacy_lock_without_report_identity_resumes(tmp_path, job_data_dir):
    """Locks that omit runbook_id/report_group still resume; --force upgrades."""
    spec = _run_spec(tmp_path, run_id="pf-legacy-report-group")
    report = preflight.preflight(spec, offline=True)
    assert report["status"] == "prepared", report
    store = _store(report)
    lock = store.read_lock()
    assert "runbook_id" not in lock
    assert "report_group" not in lock

    resumed = _run_spec(tmp_path, run_id=spec.run_id)
    resumed.dataset = DatasetSpec(local_path=spec.dataset.local_path, limit=spec.dataset.limit)
    resumed.runbook_id = "grid-1l4"
    assert resumed.spec_hash() == spec.spec_hash()

    report2 = preflight.preflight(resumed, offline=True)
    assert report2["status"] == "prepared", report2
    still = store.read_lock()
    assert "runbook_id" not in still
    assert "report_group" not in still

    report3 = preflight.preflight(resumed, offline=True, force=True)
    assert report3["status"] == "prepared", report3
    relocked = store.read_lock()
    assert relocked["runbook_id"] == "grid-1l4"
    assert relocked["report_group"] == "SAND-37"


def test_run_load_spec_resolves_relative_config(tmp_path, monkeypatch):
    """Relative --config paths resolve against cwd, not the repo root."""
    from argparse import Namespace
    from pathlib import Path

    from mailroom_sandbox.cli import _run_load_spec

    nested = tmp_path / "nested"
    nested.mkdir()
    cfg = nested / "run.yaml"
    cfg.write_text("schema: sandbox.run/v1\n", encoding="utf-8")
    monkeypatch.setattr("mailroom_sandbox.job.spec.load_run_spec", lambda path: object())
    monkeypatch.chdir(nested)

    spec, config_path = _run_load_spec(Namespace(config="run.yaml"))

    assert spec is not None
    assert config_path == Path(cfg).resolve()
    assert config_path.is_absolute()


def test_cli_knob_keeps_a_posture_runs_other_budgets(tmp_path):
    from argparse import Namespace

    from mailroom_sandbox.cli import _run_load_spec

    bare = tmp_path / "bare.yaml"
    bare.write_text(
        "schema: sandbox.run/v1\nrun_id: run-30-correspondence-specialist\n",
        encoding="utf-8",
    )
    spec, _ = _run_load_spec(Namespace(config=str(bare), agent_knobs=["correspondence_specialist.temperature=0.2"]))
    knobs = spec.agent_knobs["correspondence_specialist"]
    assert knobs["temperature"] == 0.2
    assert knobs["max_tokens"] == 2048 and knobs["max_input_chars"] > 0

    explicit = tmp_path / "explicit.yaml"
    explicit.write_text(
        "schema: sandbox.run/v1\nrun_id: run-30-correspondence-specialist\n"
        "agent_knobs:\n  judge:\n    max_tokens: 128\n",
        encoding="utf-8",
    )
    replaced, _ = _run_load_spec(Namespace(config=str(explicit), agent_knobs=["judge.temperature=0.2"]))
    assert set(replaced.agent_knobs) == {"judge"}
    assert replaced.agent_knobs["judge"] == {"max_tokens": 128, "temperature": 0.2}


class _FakeResp:
    def __init__(self, status_code, payload=None):
        """Minimal httpx-like response for engine-probe tests."""
        self.status_code = status_code
        self._payload = payload or {"data": [{"id": DEFAULT_ENGINE_MODEL}]}

    def json(self):
        return self._payload


def test_engine_probe_url_seam_normalizes_v1_suffix(monkeypatch, tmp_path):
    """DMR-062: VLLM_BASE_URL / profile base_url carry the OpenAPI '/v1'
    seam (family contract), so the probe must NOT append '/v1/models' to an
    already-seamed base — that produced .../v1/v1/models and a live 404."""
    seen: list[str] = []

    def fake_get(url, headers=None, timeout=None):
        seen.append(url)
        return _FakeResp(200)

    monkeypatch.setattr("httpx.get", fake_get)
    monkeypatch.setenv("VLLM_API_KEY", "tok")

    # Seamed base (the documented contract: https://…-serve.modal.run/v1)
    monkeypatch.setenv(
        "VLLM_BASE_URL", "https://exios66--sandbox-vllm-serve.modal.run/v1"
    )
    spec = _run_spec(tmp_path)
    result = preflight.probe_engine(spec)
    assert result["ok"] is True
    assert seen == ["https://exios66--sandbox-vllm-serve.modal.run/v1/models"]

    # Un-seamed base (engine_base_url's modal-vllm fallback) still gets /v1
    seen.clear()
    monkeypatch.setenv("VLLM_BASE_URL", "https://exios66--sandbox-vllm-serve.modal.run")
    result = preflight.probe_engine(spec)
    assert result["ok"] is True
    assert seen == ["https://exios66--sandbox-vllm-serve.modal.run/v1/models"]

    # 401 keeps its bearer hint (DMR-048 regression)
    monkeypatch.setattr("httpx.get", lambda *a, **k: _FakeResp(401))
    result = preflight.probe_engine(spec)
    assert result["ok"] is False and "VLLM_API_KEY" in result["reason"]


def test_probe_engine_records_cold_boot_seconds(monkeypatch, tmp_path):
    """SAND-018: the live engine probe times the first successful response so a
    cold app's boot is measured, not assumed."""
    monkeypatch.setattr("httpx.get", lambda *a, **k: _FakeResp(200))
    monkeypatch.setenv("VLLM_API_KEY", "tok")
    spec = _run_spec(tmp_path)
    result = preflight.probe_engine(spec)
    assert result["ok"] is True
    assert isinstance(result["cold_boot_seconds"], float)
    assert result["cold_boot_seconds"] >= 0.0
    # non-modal profiles keep the short CI-safe probe budget
    assert result["probe_timeout_seconds"] == 10.0


def test_probe_engine_retries_empty_2xx_until_ready(monkeypatch, tmp_path):
    """SAND-018: a booting web_server can answer 2xx with an empty body before
    vLLM is ready — the probe must retry, not misreport it as the wrong API."""
    calls = {"n": 0}

    class _Empty:
        status_code = 200
        text = ""

        def json(self):
            raise ValueError("empty")

    def fake_get(url, headers=None, timeout=None):
        calls["n"] += 1
        return _Empty() if calls["n"] == 1 else _FakeResp(200)

    monkeypatch.setattr("httpx.get", fake_get)
    monkeypatch.setenv("VLLM_API_KEY", "tok")
    monkeypatch.setenv("SANDBOX_ENGINE_PROBE_TIMEOUT_SECONDS", "5")
    spec = _run_spec(tmp_path)
    result = preflight.probe_engine(spec)
    assert result["ok"] is True
    assert calls["n"] == 2
    assert result["cold_boot_seconds"] >= 0.0


def test_probe_timeout_modal_uses_boot_budget(monkeypatch, tmp_path):
    """A scale-to-zero Modal app holds the probe open while it boots, so the
    hard 10 s timeout would misreport a booting app as unreachable."""
    monkeypatch.delenv("SANDBOX_ENGINE_PROBE_TIMEOUT_SECONDS", raising=False)
    spec = _run_spec(tmp_path)
    spec.engine.kind = "modal-vllm"
    assert preflight._probe_timeout_seconds(spec) == 1200.0
    monkeypatch.setenv("SANDBOX_ENGINE_PROBE_TIMEOUT_SECONDS", "42")
    assert preflight._probe_timeout_seconds(spec) == 42.0
    # Public wrapper used by route probes reads the same budget.
    assert preflight.probe_timeout_seconds(spec) == 42.0


def test_probe_uses_vllm_credential_when_vllm_base_url_wins(monkeypatch, tmp_path):
    """A profile's key must never travel to the endpoint engine_base_url()
    resolved: VLLM_BASE_URL wins over an openrouter profile base, so the probe
    has to send VLLM_API_KEY, not OPENROUTER_API_KEY."""
    seen: dict[str, str] = {}

    def fake_get(url, headers=None, timeout=None):
        seen.update(headers or {})
        return _FakeResp(200)

    monkeypatch.setattr("httpx.get", fake_get)
    monkeypatch.setenv("VLLM_BASE_URL", "https://vllm.example.test/v1")
    monkeypatch.setenv("OPENROUTER_API_KEY", "or-secret")
    monkeypatch.setenv("VLLM_API_KEY", "vllm-secret")
    spec = _run_spec(tmp_path)
    spec.profile = "openrouter"
    spec.engine.kind = "vllm-local"

    result = preflight.probe_engine(spec)

    assert result["ok"] is True
    assert seen == {"Authorization": "Bearer vllm-secret"}


@pytest.mark.parametrize("probe", [
    {"ok": False, "cold_boot_seconds": 1.0},
    {"ok": True},
])
def test_record_cold_boot_ignores_incomplete_probes(tmp_path, probe, job_data_dir):
    spec = _run_spec(tmp_path, run_id="pf-record-coldboot")
    report = preflight.preflight(spec, offline=True)
    store = _store(report)

    assert preflight.record_cold_boot(store, probe) is None
    assert store.read_cold_boot() is None


def test_record_cold_boot_persists_measurement(tmp_path, job_data_dir):
    spec = _run_spec(tmp_path, run_id="pf-record-coldboot-ok")
    report = preflight.preflight(spec, offline=True)
    store = _store(report)
    probe = {"ok": True, "cold_boot_seconds": 2.5, "base_url": "https://vllm.example.test/v1",
             "served_models": ["Qwen/Qwen3-8B"], "probe_timeout_seconds": 10.0}

    measurement = preflight.record_cold_boot(store, probe)

    assert measurement is not None
    assert measurement["run_id"] == spec.run_id
    assert store.read_cold_boot()["cold_boot_seconds"] == 2.5


def test_model_only_agent_models_are_frozen_in_the_lock(tmp_path, job_data_dir):
    """agent_models without routes/knobs must still freeze agent_assignments;
    otherwise runtime.activate() rebuilds the rest from the live profile."""
    spec = _run_spec(tmp_path, run_id="pf-model-only")
    spec.agent_models = {"sorter": "frozen-sorter-model"}

    report = preflight.preflight(spec, offline=True)

    assert report["status"] == "prepared", report
    assignments = _store(report).read_lock()["agent_assignments"]
    assert assignments["sorter"]["model"] == "frozen-sorter-model"


def test_preflight_live_persists_cold_boot_and_record_carries_it(
    monkeypatch, tmp_path, job_data_dir
):
    """SAND-018: `preflight --live` writes cold_boot.json and the run's
    experiment-log record carries the measured boot."""
    from mailroom_sandbox.job import runner

    monkeypatch.setattr("httpx.get", lambda *a, **k: _FakeResp(200))
    monkeypatch.setenv("VLLM_API_KEY", "tok")
    spec = _run_spec(tmp_path, run_id="pf-coldboot")
    report = preflight.preflight(spec, offline=True, live=True)
    assert report["status"] == "prepared"
    assert report["cold_boot_seconds"] >= 0.0
    store = _store(report)
    boot = store.read_cold_boot()
    assert boot and boot["run_id"] == "pf-coldboot"
    assert isinstance(boot["cold_boot_seconds"], float)

    summary = runner.run_job(store, mock=True)
    assert summary["state"] == "done"
    assert summary["record"]["cold_boot_seconds"] == boot["cold_boot_seconds"]


def _store(report):
    from mailroom_sandbox.job.checkpoint import RunStore

    return RunStore(run_dir(report["run_id"]))


def test_preflight_prepares_and_locks(tmp_path):
    spec = _run_spec(tmp_path)
    report = preflight.preflight(spec, offline=True, live=False)
    assert report["status"] == "prepared"
    store = _store(report)
    lock = store.read_lock()
    assert lock and lock["spec_hash"] == spec.spec_hash()
    assert store.dataset_path.is_file()
    assert len(store.dataset_rows()) == 2
    assert store.spec_hash() == spec.spec_hash()
    store.verify_generation()


def test_checkpoint_is_written_before_the_lock(tmp_path, job_data_dir, monkeypatch):
    """A failed lock publish leaves no commit point for the next preflight."""
    from mailroom_sandbox.job.checkpoint import RunStore

    spec = _run_spec(tmp_path, run_id="pf-commit")
    real_checkpoint = RunStore.write_checkpoint
    real_lock = RunStore.write_lock
    order: list[str] = []

    def checkpoint(self, **kwargs):
        order.append("checkpoint")
        return real_checkpoint(self, **kwargs)

    def lock(self, payload):
        order.append("lock")
        written = self.read_checkpoint()
        assert written["spec_hash"] == payload["spec_hash"]
        assert written["generation_id"] == payload["generation_id"]
        raise OSError("lock publish failed")

    monkeypatch.setattr(RunStore, "write_checkpoint", checkpoint)
    monkeypatch.setattr(RunStore, "write_lock", lock)
    with pytest.raises(OSError, match="lock publish failed"):
        preflight.preflight(spec, offline=True)
    assert order == ["checkpoint", "lock"]
    store = RunStore(run_dir(spec.run_id))
    assert not store.lock_path.is_file()
    assert store.read_checkpoint()["state"] == "prepared"

    monkeypatch.setattr(RunStore, "write_checkpoint", real_checkpoint)
    monkeypatch.setattr(RunStore, "write_lock", real_lock)
    report = preflight.preflight(spec, offline=True)
    assert report["status"] == "prepared"
    store.verify_generation()


def test_preflight_corrupt_lock_refuses_loud(tmp_path, job_data_dir):
    # hub#41: a corrupt spec.lock.json is a loud preflight failure naming
    # the path — never a silent run with spec_hash: null.
    spec = _run_spec(tmp_path, run_id="pf-corrupt")
    report = preflight.preflight(spec, offline=True)
    assert report["status"] == "prepared"
    store = _store(report)
    store.lock_path.write_text("{garbage", encoding="utf-8")
    report2 = preflight.preflight(spec, offline=True)
    assert report2["status"] == "failed"
    assert report2["checks"][0]["name"] == "lock"
    assert not report2["checks"][0]["ok"]
    assert "corrupt JSON" in report2["checks"][0]["detail"]
    assert str(store.lock_path) in report2["checks"][0]["detail"]


def test_preflight_drift_refusal_then_force(tmp_path):
    spec = _run_spec(tmp_path, limit=2)
    report = preflight.preflight(spec, offline=True)
    assert report["status"] == "prepared"
    drifted = _run_spec(tmp_path, limit=2, run_id=spec.run_id)
    drifted.dataset = DatasetSpec(local_path=drifted.dataset.local_path, limit=1)
    assert drifted.spec_hash() != spec.spec_hash()
    report2 = preflight.preflight(drifted, offline=True)
    assert report2["status"] == "drift_refused"
    report3 = preflight.preflight(drifted, offline=True, force=True)
    assert report3["status"] == "prepared"


def test_force_relock_refuses_a_store_another_fleet_owns(tmp_path, monkeypatch):
    """--force must not take over a store locked to a different Modal app.

    SAND-046: two fleets run one cell under different app names, sharing a run_id.
    `engine.modal` is inside spec_hash, so a plain resume is refused. The open door
    was `--force`: archive_generation() moves items.jsonl aside, but the owning
    fleet's LIVE writer reopens it BY PATH (RunStore.append_item opens "a" per
    item) and recreates it — both fleets would then append to one items.jsonl.
    """
    from pathlib import Path

    from mailroom_sandbox.job.checkpoint import RunStore
    from mailroom_sandbox.job.spec import EngineSpec, ModalSpec

    spec = _run_spec(tmp_path, run_id="pf-fleet-a")
    spec.engine = EngineSpec(kind="modal-vllm", modal=ModalSpec(app="sandbox-vllm"))
    spec.job.concurrency = 1
    report = preflight.preflight(spec, offline=True)
    assert report["status"] == "prepared", report
    store = _store(report)
    store.append_item({"item_id": "d0", "index": 0, "ok": True, "ts": "2026-01-01T00:00:00+00:00"})
    assert store.items_path.is_file()

    other = _run_spec(tmp_path, run_id=spec.run_id)
    other.engine = EngineSpec(kind="modal-vllm", modal=ModalSpec(app="sandbox-vllm-b"))
    other.job.concurrency = 1
    assert other.spec_hash() != spec.spec_hash(), "the app must be inside spec_hash"

    # Without --force the drift is refused and the items stay untouched.
    refused = preflight.preflight(other, offline=True)
    assert refused["status"] == "drift_refused"
    assert store.items_path.is_file()

    # WITH --force it is still refused — the archive cannot stop a live writer.
    blocked = preflight.preflight(other, offline=True, force=True)
    assert blocked["status"] == "foreign_store_refused", blocked
    assert blocked["lock_app"] == "sandbox-vllm"
    assert blocked["spec_app"] == "sandbox-vllm-b"
    assert store.items_path.is_file(), "the owning fleet's items must survive"

    # A deliberate takeover still archives the old generation, items included.
    monkeypatch.setenv("SANDBOX_TAKEOVER_FOREIGN_STORE", "1")
    taken = preflight.preflight(other, offline=True, force=True)
    assert taken["status"] == "prepared", taken
    archived = Path(taken["archived"])
    assert (archived / "items.jsonl").is_file()
    assert not store.items_path.exists(), "stale items must not survive a forced re-lock"
    assert RunStore(store.dir).resume_cursor() == 0


def test_force_relock_archives_old_generation(tmp_path, job_data_dir):
    """DMR-049: --force must move the old lock/items aside, not leave them."""
    from pathlib import Path

    spec = _run_spec(tmp_path, limit=2, run_id="pf-archive")
    report = preflight.preflight(spec, offline=True)
    assert report["status"] == "prepared"
    store = _store(report)
    old_hash = store.spec_hash()
    drifted = _run_spec(tmp_path, limit=2, run_id=spec.run_id)
    drifted.dataset = DatasetSpec(local_path=drifted.dataset.local_path, limit=1)
    report2 = preflight.preflight(drifted, offline=True, force=True)
    assert report2["status"] == "prepared"
    archived = Path(report2["archived"])
    assert archived.is_dir()
    archived_lock = (archived / "spec.lock.json").read_text(encoding="utf-8")
    assert old_hash in archived_lock
    assert store.spec_hash() == drifted.spec_hash() != old_hash


def test_run_job_refuses_drifted_dataset(tmp_path, job_data_dir):
    """DMR-049: a dataset that changed under the lock must never be scored."""
    from mailroom_sandbox.job import runner

    spec = _run_spec(tmp_path, limit=2, run_id="pf-drift")
    report = preflight.preflight(spec, offline=True)
    store = _store(report)
    store.dataset_path.write_text('{"id": "x", "doc_text": "mutated"}\n', encoding="utf-8")
    with pytest.raises(RuntimeError, match="changed since the lock"):
        runner.run_job(store, mock=None)


def test_prompt_text_change_triggers_drift(tmp_path, job_data_dir, monkeypatch):
    """DMR-049: a local prompt FILE body change must refuse the stale lock."""
    variant_dir = tmp_path / "prompts"
    variant_dir.mkdir()
    (variant_dir / "sorter_x.txt").write_text("prompt version A", encoding="utf-8")
    monkeypatch.setattr("mailroom_sandbox.prompt_registry.prompts_dir", lambda: variant_dir)

    spec = _run_spec(tmp_path, run_id="pf-promptdrift")
    spec.prompt = {"agents": {"sorter": {"source": "local", "file": "sorter_x"}}}
    report = preflight.preflight(spec, offline=True)
    assert report["status"] == "prepared"
    store = _store(report)
    first_sha = (store.read_lock() or {}).get("prompt_text_sha")

    (variant_dir / "sorter_x.txt").write_text("prompt version B", encoding="utf-8")
    report2 = preflight.preflight(spec, offline=True)
    assert report2["status"] == "drift_refused"

    report3 = preflight.preflight(spec, offline=True, force=True)
    assert report3["status"] == "prepared"
    assert (store.read_lock() or {}).get("prompt_text_sha") != first_sha


def test_hub_gt_absent_refuses_blind_rows(tmp_path, job_data_dir, monkeypatch):
    """DMR-049: a missing ground_truth shard must never become unlabeled rows."""
    from mailroom_sandbox.job.spec import FAMILY_HF_REVISION

    import huggingface_hub
    import pyarrow as pa
    import pyarrow.parquet as pq

    def _fake_list_repo_files(repo, revision=None, repo_type=None):
        return ["parquet/default/test/test-00000-of-00001.parquet"]

    dflt = tmp_path / "default.parquet"
    pq.write_table(
        pa.Table.from_pylist([{"filename": "f.txt", "doc_text": "t"}]),
        dflt,
    )

    monkeypatch.setattr(huggingface_hub, "list_repo_files", _fake_list_repo_files)
    monkeypatch.setattr(
        huggingface_hub,
        "hf_hub_download",
        lambda repo, filename, revision=None, repo_type=None, **kw: str(dflt),
    )

    spec = RunSpec(
        run_id="hub-blind",
        task="sorter",
        dataset=DatasetSpec(
            provider="huggingface",
            repo="Lucius-Morningstar/mailroom-dataset",
            revision=FAMILY_HF_REVISION,
            limit=1,
        ),
        engine={"kind": "vllm-local", "modal": None},
        trace={"sink": "none"},
        job={"mock": True},
    )
    report = preflight.preflight(spec, offline=True)
    assert report["status"] == "failed"
    assert "refusing to prepare blind rows" in str(report["checks"][-1]["detail"])


def test_preflight_unknown_prompt_agent_fails(tmp_path):
    spec = _run_spec(tmp_path)
    spec.prompt = {"agents": {"extract": {"source": "code-default"}}}
    report = preflight.preflight(spec, offline=True)
    assert report["status"] == "failed"
    assert any(c["name"] == "prompt" and not c["ok"] for c in report["checks"])


def test_preflight_hub_spec_locks_pinned_revision(tmp_path, monkeypatch):
    """DMR-042: a Hub-spec preflight must lock the pinned sha, not float."""
    from mailroom_sandbox.job.spec import FAMILY_HF_REVISION

    # Stub the corpus Hub path so preflight's dataset check is network-free.
    import huggingface_hub

    class _FakeInfo:
        sha = FAMILY_HF_REVISION

    def _fake_dataset_info(repo, revision=None):
        return _FakeInfo()

    def _fake_list_repo_files(repo, revision=None, repo_type=None):
        return [
            "parquet/default/test/test-00000-of-00001.parquet",
            "parquet/ground_truth/test/test-00000-of-00001.parquet",
        ]

    dflt = tmp_path / "default.parquet"
    gt = tmp_path / "ground_truth.parquet"
    import pyarrow as pa
    import pyarrow.parquet as pq

    pq.write_table(
        pa.Table.from_pylist(
            [
                {
                    "filename": "f0.txt",
                    "doc_text": "hub text 0",
                    "prompt": "",
                    "metadata": {"source": "test"},
                }
            ]
        ),
        dflt,
    )
    pq.write_table(
        pa.Table.from_pylist(
            [
                {
                    "filename": "f0.txt",
                    "expected": "contract",
                    "expected_subclass": "service",
                }
            ]
        ),
        gt,
    )

    def _fake_hf_hub_download(repo, filename, revision=None, repo_type=None, **kw):
        return str(gt if "ground_truth" in filename else dflt)

    monkeypatch.setattr(huggingface_hub.HfApi, "dataset_info", _fake_dataset_info)
    monkeypatch.setattr(huggingface_hub, "list_repo_files", _fake_list_repo_files)
    monkeypatch.setattr(huggingface_hub, "hf_hub_download", _fake_hf_hub_download)

    spec = RunSpec(
        run_id="hub-lock",
        task="sorter",
        dataset=DatasetSpec(
            provider="huggingface",
            repo="Lucius-Morningstar/mailroom-dataset",
            revision=FAMILY_HF_REVISION,
            limit=1,
        ),
        engine={"kind": "vllm-local", "modal": None},
        trace={"sink": "none"},
        job={"mock": True},
    )
    report = preflight.preflight(spec, offline=True)
    assert report["status"] == "prepared", report
    store = _store(report)
    lock = store.read_lock() or {}
    assert lock["dataset"]["revision"] == FAMILY_HF_REVISION
    assert lock["dataset"]["rows"] == 1


pytestmark = pytest.mark.usefixtures("job_data_dir")


def test_preflight_rejects_jev_reviewer_in_modal_mode(tmp_path, monkeypatch):
    """The Modal worker image has no decision extra, so a jev reviewer there would ImportError."""
    monkeypatch.delenv("TYPESAFE_API_KEY", raising=False)
    path = tmp_path / "d.jsonl"
    path.write_text(json.dumps({"id": "d0", "filename": "0.txt", "doc_text": "t",
                               "expected": "contract", "expected_subclass": "service"}) + "\n",
                   encoding="utf-8")
    spec = RunSpec(
        run_id="pf-jev-modal",
        task="sorter",
        dataset=DatasetSpec(local_path=f"file://{path}", limit=2),
        engine={"kind": "vllm-local", "modal": None},
        trace={"sink": "none"},
        job=JobSpec(mode="modal", mock=False),
        reviewer=ReviewerSpec(backend="jev", model="jev-1.13.0",
                             classes={"contract": 0.85}),
    )
    report = preflight.preflight(spec, offline=True, live=False)
    assert report["status"] == "failed"
    detail = " ".join(c.get("detail", "") for c in report["checks"])
    assert "Modal worker image" in detail


def test_preflight_refuses_langfuse_sink_without_the_sdk(tmp_path, job_data_dir, monkeypatch):
    """SAND-087: the chat client fails on every call without the SDK, so stop before spend."""
    monkeypatch.setenv("LANGFUSE_PUBLIC_KEY", "pk")
    monkeypatch.setenv("LANGFUSE_SECRET_KEY", "sk")
    monkeypatch.setattr(preflight, "find_spec", lambda name: None)
    spec = _run_spec(tmp_path, run_id="pf-no-sdk").model_copy(
        update={"trace": TraceSpec(sink="langfuse")})
    report = preflight.preflight(spec)
    assert report["status"] == "failed"
    check = next(c for c in report["checks"] if c["name"] == "trace_sink")
    assert check["ok"] is False and "observability" in check["detail"]


def test_existing_lock_still_runs_engine_checks(tmp_path, job_data_dir, monkeypatch):
    """A locked run re-checks the engine (credentials) before reuse.

    ``run start`` re-runs preflight against the existing lock. Before this check,
    a lock prepared in a shell that had OPENROUTER_API_KEY reported ``prepared``
    in a shell without it, and every document then failed classification with
    a ValueError while the run still finished as ``done``.
    """
    spec = _run_spec(tmp_path)
    assert preflight.preflight(spec, offline=True, live=False)["status"] == "prepared"
    monkeypatch.setattr(preflight, "_engine_errors", lambda _spec: ["judge: set OPENROUTER_API_KEY"])
    report = preflight.preflight(spec, offline=True, live=False)
    assert report["status"] == "failed"
    check = next(c for c in report["checks"] if c["name"] == "engine_spec")
    assert check["ok"] is False and "OPENROUTER_API_KEY" in check["detail"]


@pytest.mark.parametrize("mock, key, expect_error", [
    (False, "", True), (False, "sk-test", False), (True, "", False),
], ids=["live-keyless", "live-keyed", "mock"])
def test_openrouter_engine_needs_the_key_without_routes(mock, key, expect_error, tmp_path, monkeypatch):
    """A bare openrouter engine (no agent routes, no reviewer) still needs its key."""
    spec = _run_spec(tmp_path)
    spec = spec.model_copy(update={
        "engine": spec.engine.model_copy(update={"kind": "openrouter", "modal": None}),
        "job": spec.job.model_copy(update={"mock": mock}),
        "agent_routes": {}, "reviewer": None,
    })
    monkeypatch.setenv("OPENROUTER_API_KEY", key)
    errors = preflight._engine_errors(spec)
    assert any("OPENROUTER_API_KEY" in e for e in errors) is expect_error


def _pipeline_spec(tmp_path, run_id, *, trace_reads):
    spec = _run_spec(tmp_path, run_id=run_id)
    spec.task = "pipeline"
    spec.job.mock = True
    spec.job.trace_reads = trace_reads
    return spec


def test_toggling_trace_reads_on_a_prepared_run_is_reported_not_silently_ignored(tmp_path, job_data_dir):
    """job.trace_reads is not hashed, so the lock keeps its value; preflight must say so."""
    from mailroom_sandbox.job.checkpoint import RunStore

    first = preflight.preflight(_pipeline_spec(tmp_path, "pf-trace-reads", trace_reads=True), offline=True)
    assert first["status"] == "prepared", first
    assert not [c for c in first["checks"] if c["name"] == "trace_reads"]

    toggled = _pipeline_spec(tmp_path, "pf-trace-reads", trace_reads=False)
    assert toggled.spec_hash() == _pipeline_spec(tmp_path, "pf-trace-reads", trace_reads=True).spec_hash()
    second = preflight.preflight(toggled, offline=True)
    assert second["status"] == "prepared" and second["spec_hash"] == first["spec_hash"]
    notes = [c for c in second["checks"] if c["name"] == "trace_reads"]
    assert len(notes) == 1 and notes[0]["ok"] is True
    assert "keeps true" in notes[0]["detail"] and "--force" in notes[0]["detail"]
    assert RunStore(run_dir("pf-trace-reads")).read_lock()["job"]["trace_reads"] is True  # the lock won

    # An unchanged value stays quiet, and --force really applies the new one.
    same = preflight.preflight(_pipeline_spec(tmp_path, "pf-trace-reads", trace_reads=True), offline=True)
    assert not [c for c in same["checks"] if c["name"] == "trace_reads"]
    forced = preflight.preflight(toggled, offline=True, force=True)
    assert forced["status"] == "prepared" and not [c for c in forced["checks"] if c["name"] == "trace_reads"]
    assert RunStore(run_dir("pf-trace-reads")).read_lock()["job"]["trace_reads"] is False


def test_a_lock_without_the_trace_reads_key_counts_as_recording(tmp_path, job_data_dir):
    """Locks written before the switch existed record by default; only a false spec value differs."""
    from mailroom_sandbox.job.checkpoint import RunStore

    assert preflight.preflight(_pipeline_spec(tmp_path, "pf-trace-old", trace_reads=True), offline=True)["status"] == "prepared"
    store = RunStore(run_dir("pf-trace-old"))
    lock = json.loads(store.lock_path.read_text())
    del lock["job"]["trace_reads"]
    store.lock_path.write_text(json.dumps(lock, indent=2, sort_keys=True))
    on = preflight.preflight(_pipeline_spec(tmp_path, "pf-trace-old", trace_reads=True), offline=True)
    off = preflight.preflight(_pipeline_spec(tmp_path, "pf-trace-old", trace_reads=False), offline=True)
    assert not [c for c in on["checks"] if c["name"] == "trace_reads"]
    assert [c for c in off["checks"] if c["name"] == "trace_reads"]


@pytest.mark.span_mirror_sdk
def test_a_paid_endpoint_run_needs_the_span_mirror_sdk(tmp_path, monkeypatch):
    """The gate audit fails without data/traces/<run_id>.spans.jsonl.gz, so refuse before spend."""
    base = _run_spec(tmp_path)
    paid = base.model_copy(update={"job": base.job.model_copy(update={"mock": False})})
    monkeypatch.setattr(preflight, "find_spec", lambda name: None)
    report = {"status": "prepared", "checks": []}
    assert preflight._span_mirror_failure(paid, report) is report
    assert report["status"] == "failed"
    check = report["checks"][0]
    assert check["name"] == "trace_sink" and not check["ok"] and "observability" in check["detail"]
    # a mock run and a Modal-hosted run do not write the local mirror here
    assert preflight._span_mirror_failure(base, {"status": "prepared", "checks": []}) is None
    modal = paid.model_copy(update={"job": paid.job.model_copy(update={"mode": "modal"})})
    assert preflight._span_mirror_failure(modal, {"status": "prepared", "checks": []}) is None
    # a missing parent package raises from find_spec instead of returning None
    def raising(name):
        raise ModuleNotFoundError(name)
    monkeypatch.setattr(preflight, "find_spec", raising)
    assert preflight._span_mirror_failure(paid, {"status": "prepared", "checks": []}) is not None
    monkeypatch.setattr(preflight, "find_spec", lambda name: object())
    assert preflight._span_mirror_failure(paid, {"status": "prepared", "checks": []}) is None


@pytest.mark.span_mirror_sdk
def test_doctor_reports_the_span_mirror_sdk(monkeypatch):
    from mailroom_sandbox.services import doctor

    monkeypatch.setattr(preflight, "find_spec", lambda name: None)
    row = doctor._span_mirror()
    assert row.state == "warn" and "observability" in row.hint
    monkeypatch.setattr(preflight, "find_spec", lambda name: object())
    assert doctor._span_mirror().state == "ok"


def test_refused_forced_relock_keeps_the_old_generation(tmp_path, job_data_dir, monkeypatch):
    """Regression (#587 review): a spec-only refusal under --force must not archive the old lock first."""
    spec = _run_spec(tmp_path, limit=2, run_id="pf-refused-force")
    assert preflight.preflight(spec, offline=True)["status"] == "prepared"
    from mailroom_sandbox.job.checkpoint import RunStore
    store = RunStore(run_dir(spec.run_id))
    old_lock = store.lock_path.read_bytes()
    monkeypatch.setattr(preflight, "merger_judge_errors", lambda _spec: ["judge_max_passes 0 is not honoured"])
    drifted = _run_spec(tmp_path, limit=1, run_id=spec.run_id)
    report = preflight.preflight(drifted, offline=True, force=True)
    assert report["status"] == "failed" and "archived" not in report, report
    assert any(c["name"] == "merger_reads" and not c["ok"] for c in report["checks"])
    assert store.lock_path.read_bytes() == old_lock
