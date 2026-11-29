"""Launch freshness: a new live generation scores against the newest labels and runs current code.

Preflight already refuses a stale or unapplied hotfix and records the code it locks. These two
checks refuse what those allow: a paid run whose extraction scores use an older (or no) staged
label overlay, and a run from a checkout that has uncommitted code or lacks ``origin/main``.
They apply only when preflight writes a new lock for a non-mock run; resuming a lock keeps the
code and labels it locked. Reproducing an older experiment on purpose is an explicit opt-out:
``SANDBOX_ALLOW_OLDER_OVERLAY=1`` or ``SANDBOX_ALLOW_STALE_CHECKOUT=1``, named in the check.
"""
from __future__ import annotations

import os
import subprocess
from pathlib import Path
from typing import Any, Mapping

ALLOW_OLDER_OVERLAY = "SANDBOX_ALLOW_OLDER_OVERLAY"
ALLOW_STALE_CHECKOUT = "SANDBOX_ALLOW_STALE_CHECKOUT"
#: Tracked paths whose uncommitted edits would run code the lock's commit does not name.
CODE_PATHS = ("src", "vendor", "pyproject.toml", "uv.lock")
BASE = ("origin", "main")


def _allowed(name: str) -> bool:
    return os.environ.get(name, "").strip().lower() in {"1", "true", "yes", "on"}


def _rc_key(version: str) -> tuple[int, ...]:
    head, rc = version.split("-rc.")
    return (*(int(x) for x in head.split(".")), int(rc))


def latest_overlay() -> str:
    """The newest version pinned in ``config/staged_overlays.yaml``."""
    from mailroom_sandbox import staged_overlay as so

    return max(so.pins(), key=_rc_key)


def _extracts(spec: Any) -> bool:
    task = str(spec.task)
    return task in ("pipeline", "specialist") or task.endswith("_specialist")


def overlay_check(spec: Any) -> dict[str, Any]:
    """The run scores extraction fields on the newest pinned overlay, and its cut is cached intact."""
    from mailroom_sandbox import staged_overlay as so

    if not _extracts(spec):
        return {"name": "label_overlay", "ok": True, "detail": f"{spec.task} scores no extraction fields"}
    latest = latest_overlay()
    chosen = spec.dataset.staged_overlay
    chosen = str(chosen).removeprefix("v") if chosen else None
    problems = []
    if chosen != latest:
        problems.append(f"dataset.staged_overlay is {chosen or 'unset (Hub, interim or near-gold labels)'}, "
                        f"not the newest pinned cut {latest}; set dataset.staged_overlay: {latest}")
    _, sha, cache = so.snapshot(latest)
    problems += cache
    if not problems:
        return {"name": "label_overlay", "ok": True,
                "detail": f"{latest} (newest pinned), cached and matching its pin (manifest {sha[:12]})"}
    if _allowed(ALLOW_OLDER_OVERLAY) and not cache:
        return {"name": "label_overlay", "ok": True,
                "detail": f"{problems[0]} (accepted: {ALLOW_OLDER_OVERLAY})"}
    return {"name": "label_overlay", "ok": False, "detail": "; ".join(problems)
            + ("" if cache else f" (to reproduce an older experiment on purpose: {ALLOW_OLDER_OVERLAY}=1)")}


def _git(path: Path, *args: str, timeout: float = 15) -> subprocess.CompletedProcess[str] | None:
    try:
        return subprocess.run(["git", "-C", str(path), *args], capture_output=True, text=True,
                              timeout=timeout, check=False)
    except (OSError, subprocess.SubprocessError):
        return None


def _base_commit(path: Path, *, offline: bool) -> tuple[str | None, str]:
    """``(origin/main commit, where it came from)``: the remote, else the local tracking ref."""
    remote, branch = BASE
    if not offline:
        out = _git(path, "ls-remote", remote, f"refs/heads/{branch}")
        if out is not None and out.returncode == 0 and out.stdout.split():
            return out.stdout.split()[0], f"{remote} {branch}"
    out = _git(path, "rev-parse", "--verify", "--quiet", f"refs/remotes/{remote}/{branch}")
    if out is not None and out.returncode == 0 and out.stdout.strip():
        return out.stdout.strip(), f"the local {remote}/{branch} (remote not read)"
    return None, ""


def code_check(package: Mapping[str, Any], *, offline: bool = False) -> dict[str, Any]:
    """The imported checkout has no uncommitted code and contains the current ``origin/main``."""
    path = Path(str(package["path"]))
    status = _git(path, "status", "--porcelain", "--untracked-files=no", "--", *CODE_PATHS)
    if status is None or status.returncode != 0:
        return {"name": "code_freshness", "ok": True, "detail": f"{path} is not a git checkout"}
    problems = []
    dirty = [line[3:] for line in status.stdout.splitlines() if line.strip()]
    if dirty:
        problems.append(f"uncommitted code the lock's commit would not name: {', '.join(dirty[:5])}"
                        + (f" and {len(dirty) - 5} more" if len(dirty) > 5 else ""))
    base, source = _base_commit(path, offline=offline)
    if base is None:
        problems.append("origin/main could not be read; fetch it before a paid run")
    else:
        contained = _git(path, "merge-base", "--is-ancestor", base, "HEAD")
        if contained is None or contained.returncode != 0:
            problems.append(f"the checkout lacks {source} {base[:12]}; run git fetch origin main "
                            "and merge or rebase onto it so the run has every merged fix")
    head = str(package.get("commit") or "")[:12]
    if not problems:
        return {"name": "code_freshness", "ok": True,
                "detail": f"HEAD {head} contains {source} {base[:12]}; no uncommitted code"}
    if _allowed(ALLOW_STALE_CHECKOUT):
        return {"name": "code_freshness", "ok": True,
                "detail": f"{'; '.join(problems)} (accepted: {ALLOW_STALE_CHECKOUT})"}
    return {"name": "code_freshness", "ok": False, "detail": "; ".join(problems)
            + f" (to run a frozen commit on purpose: {ALLOW_STALE_CHECKOUT}=1)"}


def checks(spec: Any, package: Mapping[str, Any], *, offline: bool = False) -> list[dict[str, Any]]:
    """Both checks for a new non-mock generation; none for a mock run."""
    if getattr(spec.job, "mock", False):
        return []
    return [overlay_check(spec), code_check(package, offline=offline)]
