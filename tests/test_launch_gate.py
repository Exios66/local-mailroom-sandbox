"""Launch freshness gate: newest label overlay and current origin/main before a new live lock."""
from __future__ import annotations

import subprocess
from types import SimpleNamespace

import pytest

from mailroom_sandbox import staged_overlay as so
from mailroom_sandbox.job import launch_gate, preflight
from mailroom_sandbox.job.checkpoint import RunStore
from mailroom_sandbox.job.spec import run_dir

from test_job_preflight import _run_spec

pytestmark = pytest.mark.launch_gate

PINS = {v: {} for v in ("9.3.1-rc.9", "9.3.1-rc.13", "9.3.1-rc.12")}


def _spec(task="contracts_specialist", overlay=None, mock=False):
    return SimpleNamespace(task=task, dataset=SimpleNamespace(staged_overlay=overlay),
                           job=SimpleNamespace(mock=mock))


@pytest.fixture
def pinned(monkeypatch):
    monkeypatch.setattr(so, "pins", lambda path=None: PINS)
    monkeypatch.setattr(so, "snapshot", lambda v, root=None: ({}, "ab" * 32, []))
    monkeypatch.delenv(launch_gate.ALLOW_OLDER_OVERLAY, raising=False)
    monkeypatch.delenv(launch_gate.ALLOW_STALE_CHECKOUT, raising=False)


def test_latest_overlay_orders_release_candidates_numerically(pinned):
    assert launch_gate.latest_overlay() == "9.3.1-rc.13"  # not rc.9, which sorts last as text


@pytest.mark.parametrize("overlay", ["9.3.1-rc.13", "v9.3.1-rc.13"])
def test_the_newest_cached_overlay_passes(pinned, overlay):
    check = launch_gate.overlay_check(_spec(overlay=overlay))
    assert check["ok"] and "9.3.1-rc.13 (newest pinned)" in check["detail"]


@pytest.mark.parametrize("overlay", ["9.3.1-rc.12", None])
def test_an_older_or_missing_overlay_is_refused(pinned, overlay):
    check = launch_gate.overlay_check(_spec(overlay=overlay))
    assert not check["ok"]
    assert "set dataset.staged_overlay: 9.3.1-rc.13" in check["detail"]
    assert launch_gate.ALLOW_OLDER_OVERLAY in check["detail"]


def test_an_older_overlay_can_be_accepted_on_purpose(pinned, monkeypatch):
    monkeypatch.setenv(launch_gate.ALLOW_OLDER_OVERLAY, "1")
    check = launch_gate.overlay_check(_spec(overlay="9.3.1-rc.12"))
    assert check["ok"] and "accepted" in check["detail"]


def test_an_uncached_newest_overlay_is_refused_even_with_the_opt_out(pinned, monkeypatch):
    monkeypatch.setattr(so, "snapshot", lambda v, root=None: ({}, "", [f"staged overlay {v} is not pulled"]))
    monkeypatch.setenv(launch_gate.ALLOW_OLDER_OVERLAY, "1")
    check = launch_gate.overlay_check(_spec(overlay="9.3.1-rc.13"))
    assert not check["ok"] and "not pulled" in check["detail"]


def test_a_run_that_scores_no_fields_needs_no_overlay(pinned):
    assert launch_gate.overlay_check(_spec(task="sorter"))["ok"]


def test_a_mock_run_is_not_gated(pinned):
    assert launch_gate.checks(_spec(mock=True), {"path": "."}) == []


def _git(path, *args):
    subprocess.run(["git", "-C", str(path), *args], check=True, capture_output=True,
                   env={"GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t", "GIT_COMMITTER_NAME": "t",
                        "GIT_COMMITTER_EMAIL": "t@t", "HOME": str(path), "PATH": "/usr/bin:/bin:/usr/local/bin"})


@pytest.fixture
def checkout(tmp_path, monkeypatch):
    """A clone of a bare origin with one commit on main; returns (clone, origin)."""
    monkeypatch.delenv(launch_gate.ALLOW_STALE_CHECKOUT, raising=False)
    origin, clone = tmp_path / "origin.git", tmp_path / "clone"
    subprocess.run(["git", "init", "-q", "--bare", "-b", "main", str(origin)], check=True)
    subprocess.run(["git", "clone", "-q", str(origin), str(clone)], check=True, capture_output=True)
    (clone / "src").mkdir()
    (clone / "src" / "m.py").write_text("x = 1\n")
    _git(clone, "checkout", "-q", "-b", "main")
    _git(clone, "add", ".")
    _git(clone, "commit", "-q", "-m", "one")
    _git(clone, "push", "-q", "origin", "main")
    return clone, origin


def _package(clone):
    return {"path": str(clone), "commit": None}


def test_a_checkout_at_origin_main_passes(checkout):
    clone, _ = checkout
    check = launch_gate.code_check(_package(clone))
    assert check["ok"], check
    assert "origin main" in check["detail"]


def test_uncommitted_code_is_refused(checkout):
    clone, _ = checkout
    (clone / "src" / "m.py").write_text("x = 2\n")
    check = launch_gate.code_check(_package(clone))
    assert not check["ok"] and "src/m.py" in check["detail"]


def test_the_lock_names_dirty_code_but_not_run_outputs(checkout):
    clone, _ = checkout
    (clone / "reports").mkdir(exist_ok=True)
    (clone / "reports" / "run-ledger.md").write_text("| a row an earlier run wrote |\n")
    assert launch_gate.dirty_code(clone, untracked=True) == []
    lock_git = preflight._git_lock({"path": str(clone)})
    assert lock_git["code_dirty"] == [] and set(lock_git) >= {"commit", "dirty"}
    (clone / "src" / "new.py").write_text("y = 1\n")
    assert launch_gate.dirty_code(clone, untracked=True) == ["src/new.py"]
    assert launch_gate.dirty_code(clone) == []  # the launch check itself ignores untracked files


def test_a_checkout_behind_origin_main_is_refused(checkout, tmp_path):
    clone, origin = checkout
    other = tmp_path / "other"
    subprocess.run(["git", "clone", "-q", str(origin), str(other)], check=True, capture_output=True)
    (other / "src" / "m.py").write_text("x = 3\n")
    _git(other, "commit", "-q", "-am", "merged fix")
    _git(other, "push", "-q", "origin", "main")
    check = launch_gate.code_check(_package(clone))  # the clone has not fetched the fix
    assert not check["ok"] and "git fetch origin main" in check["detail"]
    assert launch_gate.ALLOW_STALE_CHECKOUT in check["detail"]


def test_offline_compares_with_the_local_tracking_ref(checkout):
    clone, origin = checkout
    origin.rename(origin.with_name("gone.git"))  # remote unreachable
    check = launch_gate.code_check(_package(clone), offline=True)
    assert check["ok"] and "the local origin/main" in check["detail"]


def test_a_stale_checkout_can_be_accepted_on_purpose(checkout, monkeypatch):
    clone, _ = checkout
    (clone / "src" / "m.py").write_text("x = 2\n")
    monkeypatch.setenv(launch_gate.ALLOW_STALE_CHECKOUT, "1")
    check = launch_gate.code_check(_package(clone))
    assert check["ok"] and "accepted" in check["detail"]


def test_preflight_refuses_a_new_lock_before_preparing_it(tmp_path, job_data_dir, monkeypatch):
    refused = {"name": "label_overlay", "ok": False, "detail": "older overlay"}
    monkeypatch.setattr(launch_gate, "checks", lambda spec, package, *, offline=False: [refused])
    spec = _run_spec(tmp_path, run_id="gate-1")
    report = preflight.preflight(spec, offline=True)
    assert report["status"] == "failed" and refused in report["checks"]
    assert RunStore(run_dir("gate-1")).read_lock() is None


def test_preflight_does_not_gate_a_resumed_lock(tmp_path, job_data_dir, monkeypatch):
    spec = _run_spec(tmp_path, run_id="gate-2")
    monkeypatch.setattr(launch_gate, "checks", lambda spec, package, *, offline=False: [])
    assert preflight.preflight(spec, offline=True)["status"] == "prepared"
    refused = {"name": "code_freshness", "ok": False, "detail": "main moved"}
    monkeypatch.setattr(launch_gate, "checks", lambda spec, package, *, offline=False: [refused])
    assert preflight.preflight(spec, offline=True)["status"] == "prepared"  # keeps its locked code


@pytest.mark.parametrize("name", ["pipeline-openrouter", "pipeline-modal", "pipeline-hybrid"])
def test_the_paid_pipeline_examples_pick_the_newest_pinned_overlay(monkeypatch, name):
    """A shipped paid example passes the label_overlay version check as written (cache presence aside)."""
    from pathlib import Path

    from mailroom_sandbox.job.spec import load_run_spec

    monkeypatch.setenv("MODAL_WORKSPACE", "demo-ws")
    monkeypatch.setattr(so, "snapshot", lambda v, root=None: ({}, "ab" * 32, []))
    monkeypatch.delenv(launch_gate.ALLOW_OLDER_OVERLAY, raising=False)
    path = Path(__file__).resolve().parents[1] / "config" / "runs" / "examples" / f"{name}.yaml"
    spec = load_run_spec(path)
    assert spec.dataset.staged_overlay == launch_gate.latest_overlay()
    assert launch_gate.overlay_check(spec)["ok"]
    assert "13-node" not in path.read_text(encoding="utf-8")
