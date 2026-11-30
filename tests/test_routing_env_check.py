"""Preflight refuses vendored routing switches that a run lock would not record."""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from mailroom_sandbox.job import preflight
from mailroom_sandbox.job.checkpoint import RunStore
from mailroom_sandbox.job.spec import DatasetSpec, RunSpec, run_dir

REPO = Path(__file__).resolve().parents[1]
_REAL_PIPELINE_DOTENV = preflight._pipeline_dotenv


@pytest.fixture(autouse=True)
def _clean_switches(monkeypatch):
    for name in preflight.ROUTING_ENV_SWITCHES:
        monkeypatch.delenv(name, raising=False)


def _spec(tmp_path, run_id) -> RunSpec:
    path = tmp_path / "f.jsonl"
    path.write_text(json.dumps({"id": "d0", "filename": "0.txt", "doc_text": "t0", "expected": "contract",
                                "expected_subclass": "service"}) + "\n", encoding="utf-8")
    return RunSpec(run_id=run_id, task="sorter", dataset=DatasetSpec(local_path=f"file://{path}", limit=1),
                   engine={"kind": "vllm-local", "modal": None}, trace={"sink": "none"})


def _check(report):
    return next(c for c in report["checks"] if c["name"] == "routing_env")


@pytest.fixture(autouse=True)
def _no_pipeline_dotenv(monkeypatch):
    monkeypatch.setattr(preflight, "_pipeline_dotenv", lambda: None)


def test_no_switch_set_passes():
    check = preflight._routing_env_check()
    assert check["ok"] is True


@pytest.mark.parametrize("name", sorted(preflight.ROUTING_ENV_SWITCHES))
def test_each_switch_set_even_to_its_default_is_refused(monkeypatch, name):
    # Even the default value is refused: the lock cannot tell a deliberate value from a stray export.
    monkeypatch.setenv(name, preflight.ROUTING_ENV_SWITCHES[name] or "1")
    check = preflight._routing_env_check()
    assert check["ok"] is False and name in check["detail"]


def test_preflight_fails_before_locking_when_the_judge_band_is_switched(tmp_path, job_data_dir, monkeypatch):
    monkeypatch.setattr(preflight, "package_checkout", lambda: {"path": str(REPO), "commit": "a" * 40})
    monkeypatch.setattr(preflight, "_cwd_checkout", lambda: REPO)
    monkeypatch.setenv("MAILROOM_JUDGE_HIGH_BAND", "off")
    spec = _spec(tmp_path, "routing-env-1")
    report = preflight.preflight(spec, offline=True)
    assert report["status"] == "failed"
    assert _check(report)["ok"] is False and "MAILROOM_JUDGE_HIGH_BAND='off'" in _check(report)["detail"]
    assert RunStore(run_dir(spec.run_id)).read_lock() is None  # nothing was locked


def test_preflight_prepares_with_no_switch_set(tmp_path, job_data_dir, monkeypatch):
    monkeypatch.setattr(preflight, "package_checkout", lambda: {"path": str(REPO), "commit": "a" * 40})
    monkeypatch.setattr(preflight, "_cwd_checkout", lambda: REPO)
    report = preflight.preflight(_spec(tmp_path, "routing-env-2"), offline=True)
    assert report["status"] == "prepared", report
    assert _check(report)["ok"] is True


def test_every_listed_switch_is_read_by_the_vendored_code():
    """A switch listed here that the vendored tree no longer reads should be dropped from the list."""
    src = "\n".join(p.read_text(encoding="utf-8", errors="replace")
                    for p in (REPO / "vendor/llm-mailroom/src").rglob("*.py"))
    src += (REPO / "src/mailroom_sandbox/vendor_hotfixes.py").read_text(encoding="utf-8")
    for name in preflight.ROUTING_ENV_SWITCHES:
        assert name in src, name


def test_a_switch_in_the_pipeline_dotenv_is_refused(tmp_path, monkeypatch):
    # The vendored pipeline loads its .env at import and fills unset switches from it.
    env = tmp_path / ".env"
    env.write_text("MAILROOM_RELATIONS_LLM=0\nOPENROUTER_API_KEY=unrelated\n", encoding="utf-8")
    monkeypatch.setattr(preflight, "_pipeline_dotenv", lambda: env)
    check = preflight._routing_env_check()
    assert check["ok"] is False and "MAILROOM_RELATIONS_LLM='0'" in check["detail"] and str(env) in check["detail"]
    assert "OPENROUTER" not in check["detail"]


def test_the_pipeline_dotenv_is_found_next_to_its_src(tmp_path, monkeypatch):
    src = tmp_path / "src" / "pipeline"
    src.mkdir(parents=True)
    (src / "env.py").write_text("", encoding="utf-8")
    monkeypatch.setattr(preflight, "find_spec", lambda name: type("S", (), {"origin": str(src / "env.py")})())
    assert _REAL_PIPELINE_DOTENV() is None
    (tmp_path / ".env").write_text("X=1\n", encoding="utf-8")
    assert _REAL_PIPELINE_DOTENV() == (tmp_path / ".env").resolve()
