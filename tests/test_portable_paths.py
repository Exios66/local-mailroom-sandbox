"""No tracked file carries a machine-specific absolute path (offline, reads git ls-files)."""
from __future__ import annotations

import json
import re
import subprocess

import pytest

from mailroom_sandbox import paths
from mailroom_sandbox.paths import logical_path, portable_json_text, repo_root

# A home directory, macOS/Linux temp dir or Windows profile path names one machine and one user.
MACHINE_PATH = re.compile(
    r"/Users/[A-Za-z][A-Za-z0-9._-]*/|/home/[a-z][a-z0-9_-]*/|/private/(?:tmp|var)/|/var/folders/"
    r"|/tmp/claude-|[A-Za-z]:\\{1,2}Users\\{1,2}")
# Files whose matches are synthetic fixtures or the patterns themselves, not real paths.
ALLOWED = {
    "src/mailroom_sandbox/paths.py",           # the prefixes portable_strings rewrites
    "scripts/render_notebook_demos.py",        # explains the /var/folders/ paths it sanitizes
    "tests/test_portable_paths.py",            # this guard's patterns and fixtures
    "tests/test_floor_app.py",                 # asserts no /home/ or C:\Users\ leaks
    "tests/test_notebooks.py",                 # synthetic /Users/someone fixture
    "tests/test_render_notebook_demos.py",     # synthetic /Users/example fixtures
    "tests/test_tunnel.py",                    # synthetic /home/jdoe key path
}


def _tracked() -> list[str]:
    try:
        out = subprocess.run(["git", "ls-files", "-z"], cwd=repo_root(), capture_output=True, check=True)
    except (OSError, subprocess.CalledProcessError):
        pytest.skip("not a git checkout")
    return [f for f in out.stdout.decode().split("\0") if f and not f.startswith("vendor/")]


def test_no_tracked_file_names_a_machine_path():
    hits = []
    for name in _tracked():
        if name in ALLOWED:
            continue
        path = repo_root() / name
        if not path.is_file() or path.stat().st_size > 50_000_000:
            continue
        text = path.read_bytes().decode("utf-8", errors="ignore")
        match = MACHINE_PATH.search(text)
        if match:
            line = text.count("\n", 0, match.start()) + 1
            hits.append(f"{name}:{line}: {text[match.start():match.start() + 60]!r}")
    assert not hits, ("machine-specific absolute paths in tracked files; use a repo-relative path, an "
                      "environment variable or a <placeholder>:\n" + "\n".join(hits[:40]))


def test_the_allowlist_names_only_files_that_exist():
    assert {f for f in ALLOWED if not (repo_root() / f).is_file()} == set()


def test_logical_path_is_repo_relative_data_relative_or_external(tmp_path, monkeypatch):
    root, data = tmp_path / "checkout", tmp_path / "elsewhere-data"
    (root / "src").mkdir(parents=True)
    data.mkdir()
    monkeypatch.setattr(paths, "repo_root", lambda: root)
    monkeypatch.setattr(paths, "data_dir", lambda: data)
    assert logical_path(root) == "."
    assert logical_path(root / "src" / "x.py") == "src/x.py"
    assert logical_path(data / "runtime" / "runs" / "r1") == "data/runtime/runs/r1"
    assert logical_path(data) == "data"
    assert logical_path("/Users/someone/scratch/out.json") == "<external>/out.json"


def test_portable_json_text_keeps_layout_and_rewrites_only_machine_paths(tmp_path, monkeypatch):
    monkeypatch.setattr(paths, "repo_root", lambda: tmp_path)
    monkeypatch.setattr(paths, "data_dir", lambda: tmp_path / "data")
    lock = {"package": {"path": str(tmp_path), "commit": "abc"}, "url": "https://openrouter.ai/api/v1",
            "dataset": {"path": "data/cache/x.jsonl"}, "note": "/v1/chat stays"}
    text = json.dumps(lock, indent=2, sort_keys=True) + "\n"
    out = portable_json_text(text)
    assert json.loads(out) == {**lock, "package": {"path": ".", "commit": "abc"}}
    assert out.count("\n") == text.count("\n")  # same layout, one value changed
    clean = json.dumps({"a": "relative/path"}, indent=2)
    assert portable_json_text(clean) == clean  # nothing to change: byte-identical
    rows = "".join(json.dumps({"run_dir": str(tmp_path / "data" / "runtime" / "runs" / f"r{i}")}) + "\n" for i in range(2))
    assert [json.loads(r)["run_dir"] for r in portable_json_text(rows).splitlines()] == [
        "data/runtime/runs/r0", "data/runtime/runs/r1"]


def test_campaign_bundles_copy_locks_without_the_checkout_path(tmp_path, monkeypatch):
    from mailroom_sandbox import report_campaigns as rc

    monkeypatch.setattr(paths, "repo_root", lambda: tmp_path)
    monkeypatch.setattr(paths, "data_dir", lambda: tmp_path / "data")
    text = json.dumps({"package": {"path": str(tmp_path)}}, indent=2)
    assert json.loads(rc._portable_log(text, "json")) == {"package": {"path": "."}}


def test_a_checkout_under_an_unlisted_prefix_is_still_made_logical(monkeypatch):
    root = "/workspace/checkout"  # not a home, temp or private dir
    monkeypatch.setattr(paths, "repo_root", lambda: paths.Path(root))
    monkeypatch.setattr(paths, "data_dir", lambda: paths.Path("/srv/sandbox-data"))
    monkeypatch.setattr(paths, "logical_path", lambda p: {root: ".", "/srv/sandbox-data/runtime": "data/runtime"}[str(p)])
    assert paths.portable_strings({"path": root, "run": "/srv/sandbox-data/runtime", "route": "/v1/chat",
                                   "near": "/workspace/checkout-other"}) == {
        "path": ".", "run": "data/runtime", "route": "/v1/chat", "near": "/workspace/checkout-other"}


def test_a_torn_last_row_is_copied_unchanged_not_raised(tmp_path, monkeypatch):
    monkeypatch.setattr(paths, "repo_root", lambda: tmp_path)
    monkeypatch.setattr(paths, "data_dir", lambda: tmp_path / "data")
    whole = json.dumps({"run_dir": str(tmp_path / "data" / "runs" / "r1")}) + "\n"
    torn = '{"event": "node_done", "doc": "d1", "pa'
    out = portable_json_text(whole + torn)
    assert out.endswith(torn) and json.loads(out.splitlines()[0]) == {"run_dir": "data/runs/r1"}
    assert portable_json_text("not json at all") == "not json at all"


def test_a_pipeline_item_records_the_pipeline_source_as_a_logical_path(tmp_path):
    """``items.jsonl`` is copied into other repositories: its ``mailroom_src`` is never a machine path."""
    from mailroom_sandbox.eval.runners import _pipeline_item

    row = {"id": "d1"}
    vendored = repo_root() / "vendor" / "llm-mailroom" / "src"
    assert _pipeline_item(row, {}, {}, vendored)["mailroom_src"] == "vendor/llm-mailroom/src"
    assert _pipeline_item(row, {}, {}, tmp_path / "llm-mailroom" / "src")["mailroom_src"] == "<external>/src"
    assert _pipeline_item(row, {}, {}, None)["mailroom_src"] is None


def test_paths_inside_error_messages_are_made_logical():
    """Report CSVs carry item errors verbatim; a FileNotFoundError names the checkout's inbox."""
    from mailroom_sandbox.paths import portable_text, repo_root

    message = f"run aborted [io_error]: FileNotFoundError: File not found: {repo_root()}/data/pipeline/inbox/a.htm"
    assert portable_text(message) == "run aborted [io_error]: FileNotFoundError: File not found: data/pipeline/inbox/a.htm"
    assert portable_text("POST /v1/chat failed") == "POST /v1/chat failed"
    assert portable_text(None) is None
