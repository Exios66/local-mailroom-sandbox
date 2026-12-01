"""CI helper scripts: the test-file shard split and the no-session-links guard.

The guard runs against a throwaway git repository with a local bare origin; the
"GitHub API" is a localhost server or a closed port, so nothing leaves the machine.
"""

from __future__ import annotations

import importlib.util
import json
import os
import shutil
import socket
import subprocess
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import pytest

from mailroom_sandbox.paths import repo_root

ROOT = repo_root()
GUARD = ROOT / "scripts" / "ci" / "check_no_session_links.sh"
CIRCLE_SHIM = ROOT / ".circleci" / "check_no_session_links.sh"
# Built by concatenation so this file carries no live trailer or link itself.
FORBIDDEN = "Claude-" + "Session: https://claude" + ".ai/code/session_example"


def _load_shard_module():
    spec = importlib.util.spec_from_file_location("ci_shard_tests", ROOT / "scripts" / "ci" / "shard_tests.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_shards_partition_every_test_file_exactly_once():
    shard = _load_shard_module()
    files = shard.list_test_files()
    assert "tests/test_ci_scripts.py" in files and len(files) > 8
    parts = shard.partition(files, 8)
    flat = [f for part in parts for f in part]
    assert sorted(flat) == files  # union is the whole suite, no file twice
    assert all(parts)  # no empty shard: pytest would fall back to the whole suite
    assert shard.partition(files, 8) == parts  # deterministic on every shard


def test_shard_cli_refuses_out_of_range_and_empty_shards(capsys, tmp_path):
    shard = _load_shard_module()
    with pytest.raises(SystemExit):
        shard.main(["--shard", "0", "--total", "8"])
    (tmp_path / "tests").mkdir()
    (tmp_path / "tests" / "test_only.py").write_text("x = 1\n", encoding="utf-8")
    parts = shard.partition(shard.list_test_files(tmp_path), 2, tmp_path)
    assert parts == [["tests/test_only.py"], []]
    assert shard.main(["--shard", "1", "--total", "8"]) == 0
    assert "tests/" in capsys.readouterr().out


def test_shard_cli_fails_on_an_empty_shard(monkeypatch, capsys):
    shard = _load_shard_module()
    monkeypatch.setattr(shard, "list_test_files", lambda: ["tests/test_ci_scripts.py"])
    assert shard.main(["--shard", "1", "--total", "2"]) == 0
    assert shard.main(["--shard", "2", "--total", "2"]) == 1
    assert "has no test files" in capsys.readouterr().err


# --- no-session-links ------------------------------------------------------

pytestmark_git = pytest.mark.skipif(
    not (shutil.which("git") and shutil.which("bash") and shutil.which("curl")),
    reason="needs git, bash and curl",
)


def _git(cwd: Path, *args: str) -> str:
    env = {**_base_env(), "GIT_AUTHOR_NAME": "ci", "GIT_AUTHOR_EMAIL": "ci@example.invalid",
           "GIT_COMMITTER_NAME": "ci", "GIT_COMMITTER_EMAIL": "ci@example.invalid"}
    return subprocess.run(["git", *args], cwd=cwd, env=env, check=True, capture_output=True, text=True).stdout


def _base_env() -> dict[str, str]:
    # No CI variables, no proxies, no user git config: the guard sees only what a test sets.
    return {"PATH": os.environ["PATH"], "HOME": os.environ.get("HOME", "/"), "GIT_CONFIG_NOSYSTEM": "1",
            "GIT_CONFIG_GLOBAL": os.devnull, "LC_ALL": "C.UTF-8"}


@pytest.fixture
def repo(tmp_path):
    origin = tmp_path / "origin.git"
    work = tmp_path / "work"
    subprocess.run(["git", "init", "-q", "--bare", "-b", "main", str(origin)], check=True, env=_base_env())
    work.mkdir()
    _git(work, "init", "-q", "-b", "main")
    _git(work, "remote", "add", "origin", str(origin))
    _git(work, "commit", "-q", "--allow-empty", "-m", "chore: base")
    _git(work, "push", "-q", "origin", "main")
    _git(work, "switch", "-q", "-c", "feature")
    return work


def _commit(repo: Path, message: str) -> None:
    _git(repo, "commit", "-q", "--allow-empty", "-m", message)


def _run(repo: Path, script: Path = GUARD, **env: str) -> subprocess.CompletedProcess:
    return subprocess.run(["bash", str(script)], cwd=repo, env={**_base_env(), **env},
                          capture_output=True, text=True, timeout=60)


def _closed_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class _PullRequestServer:
    def __init__(self, title: str, body: str):
        payload = json.dumps({"title": title, "body": body}).encode()

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):  # noqa: N802 - http.server API
                self.server.paths.append(self.path)
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                self.wfile.write(payload)

            def log_message(self, *args):
                pass

        self.httpd = HTTPServer(("127.0.0.1", 0), Handler)
        self.httpd.paths = []
        self.url = f"http://127.0.0.1:{self.httpd.server_address[1]}"
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()

    def close(self):
        self.httpd.shutdown()
        self.httpd.server_close()


def _azure_pr(api: str) -> dict[str, str]:
    return {"TF_BUILD": "True", "BUILD_REASON": "PullRequest", "SYSTEM_PULLREQUEST_TARGETBRANCH": "main",
            "SYSTEM_PULLREQUEST_PULLREQUESTNUMBER": "7", "BUILD_REPOSITORY_NAME": "owner/repo",
            "SESSION_LINKS_GITHUB_API": api}


@pytestmark_git
@pytest.mark.parametrize("mode", ["local", "circleci", "azure"])
def test_guard_passes_clean_commits_and_fails_a_session_trailer(repo, mode):
    env = {
        "local": {},
        "circleci": {"CIRCLE_BRANCH": "feature"},
        "azure": _azure_pr(f"http://127.0.0.1:{_closed_port()}"),
    }[mode]
    _commit(repo, "fix(ci): clean change\n\nWhy: a reason.")
    clean = _run(repo, **env)
    assert clean.returncode == 0, clean.stderr
    assert "ok: no session links or footers in commits (origin/main.." in clean.stdout
    if mode == "azure":  # API unreachable: warn and skip the description, do not fail
        assert "warning: could not read" in clean.stderr
    _commit(repo, f"fix(ci): leaky change\n\n{FORBIDDEN}")
    leaky = _run(repo, **env)
    assert leaky.returncode == 1
    assert "1 commit message(s)" in leaky.stderr
    assert "claude.ai/code" not in leaky.stderr + leaky.stdout  # never echo the match


@pytestmark_git
def test_circleci_shim_delegates_to_the_shared_guard(repo):
    _commit(repo, f"docs: leaky\n\n{FORBIDDEN}")
    assert _run(repo, CIRCLE_SHIM, CIRCLE_BRANCH="feature").returncode == 1


@pytestmark_git
@pytest.mark.parametrize("body,expected", [("Plain summary.", 0), ("Summary.\n\n" + FORBIDDEN, 1)])
def test_guard_reads_the_azure_pull_request_description(repo, body, expected):
    _commit(repo, "feat: clean")
    server = _PullRequestServer("feat: clean", body)
    try:
        result = _run(repo, **_azure_pr(server.url))
    finally:
        server.close()
    assert server.httpd.paths == ["/repos/owner/repo/pulls/7"]
    assert result.returncode == expected, result.stderr


@pytestmark_git
def test_guard_checks_only_head_on_an_azure_main_push(repo):
    _commit(repo, f"docs: leaky\n\n{FORBIDDEN}")
    _commit(repo, "docs: clean squash")
    env = {"TF_BUILD": "True", "BUILD_REASON": "IndividualCI", "BUILD_SOURCEBRANCH": "refs/heads/main"}
    result = _run(repo, **env)
    assert result.returncode == 0, result.stderr
    assert "(HEAD -1)" in result.stdout
    assert "no pull request for this build" in result.stdout


@pytestmark_git
@pytest.mark.parametrize("origin_ref", ["missing", "stale"])
@pytest.mark.parametrize("leaky", [False, True])
def test_guard_on_an_azure_pr_merge_ref(repo, tmp_path, origin_ref, leaky):
    """Azure checks out refs/pull/N/merge: a detached --no-ff merge of the PR into the target,
    with refs/remotes/origin/main missing or behind. The guard must still see the PR commit."""
    _commit(repo, f"feat: pr change\n\n{FORBIDDEN}" if leaky else "feat: pr change")
    other = tmp_path / "other"  # main moves on after the PR branched, so the local ref is stale
    subprocess.run(["git", "clone", "-q", str(tmp_path / "origin.git"), str(other)], check=True, env=_base_env())
    _commit(other, "chore: main moves on")
    _git(other, "push", "-q", "origin", "main")
    _git(repo, "fetch", "-q", "origin", "refs/heads/main:refs/pr/base")  # leaves origin/main untouched
    _git(repo, "switch", "-q", "--detach", "refs/pr/base")
    _git(repo, "merge", "-q", "--no-ff", "-m", "Merge pull request 7 from owner/feature", "feature")
    merge_sha = _git(repo, "rev-parse", "HEAD").strip()
    if origin_ref == "missing":
        _git(repo, "update-ref", "-d", "refs/remotes/origin/main")
    env = {**_azure_pr(f"http://127.0.0.1:{_closed_port()}"),
           "SYSTEM_PULLREQUEST_TARGETBRANCH": "refs/heads/main", "BUILD_SOURCEVERSION": merge_sha}
    result = _run(repo, **env)
    assert f"origin/main..{merge_sha}" in result.stdout + result.stderr
    assert result.returncode == (1 if leaky else 0), result.stderr
    if leaky:
        assert "1 commit message(s)" in result.stderr
