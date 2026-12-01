"""Filesystem roots for the local-mailroom-sandbox checkout."""

from __future__ import annotations

import os
import re
import sys
from contextlib import contextmanager
from contextvars import ContextVar
from pathlib import Path


OFFLINE_SHARED_VALUE_OPTIONS = frozenset({"--profile", "--model", "--prompt", "--agent-model"})
OFFLINE_AGENT_COMMANDS = frozenset({"preflight", "dispatch-check", "checkpoint"})

_DOTENV_DISABLED: ContextVar[bool] = ContextVar("mailroom_dotenv_disabled", default=False)


def offline_agent_invocation(argv: list[str]) -> bool:
    """Recognize offline agent entry points before package/CLI bootstrap.

    Consume shared option values so a prompt/model named ``subagents`` does
    not accidentally disable normal configuration loading.
    """
    shared = OFFLINE_SHARED_VALUE_OPTIONS
    words = []
    index = 0
    while index < len(argv) and len(words) < 2:
        token = argv[index]
        if token in shared:
            index += 2
            continue
        if token.split("=", 1)[0] not in shared and not token.startswith("-"):
            words.append(token)
        index += 1
    return len(words) == 2 and words[0] == "subagents" and words[1] in OFFLINE_AGENT_COMMANDS


@contextmanager
def without_dotenv():
    """Suppress dotenv discovery in this context without changing environment variables."""
    token = _DOTENV_DISABLED.set(True)
    try:
        yield
    finally:
        _DOTENV_DISABLED.reset(token)


def repo_root() -> Path:
    """Resolve the sandbox checkout root.

    Walks up from this file looking for ``pyproject.toml``. ``SANDBOX_ROOT``
    wins when set (tests, relocated installs).
    """
    env = os.environ.get("SANDBOX_ROOT")
    if env:
        return Path(env).expanduser().resolve()
    here = Path(__file__).resolve()
    for candidate in (here.parent, *here.parents):
        if (candidate / "pyproject.toml").is_file() and (candidate / "config").is_dir():
            return candidate
    return Path.cwd()


def dotenv_files() -> list[Path]:
    """Existing dotenv files by precedence, unless offline bootstrap suppresses discovery."""
    if _DOTENV_DISABLED.get() or offline_agent_invocation(sys.argv[1:]):
        return []
    root = repo_root()
    return [p for p in (root / ".env", root / "config" / ".env") if p.is_file()]


def config_dir() -> Path:
    return repo_root() / "config"


def profiles_dir() -> Path:
    return config_dir() / "profiles"


def prompts_dir() -> Path:
    return config_dir() / "prompts"


def runbooks_dir() -> Path:
    return config_dir() / "runbooks"


def deploy_dir() -> Path:
    return repo_root() / "deploy"


def data_dir() -> Path:
    return Path(os.environ.get("MAILROOM_BASE_DIR") or (repo_root() / "data")).resolve()


def fixtures_dir() -> Path:
    return repo_root() / "data" / "fixtures"


def runtime_dir() -> Path:
    path = data_dir() / "runtime"
    path.mkdir(parents=True, exist_ok=True)
    return path


def reports_dir() -> Path:
    path = repo_root() / "reports"
    path.mkdir(parents=True, exist_ok=True)
    return path


def vendor_dir() -> Path:
    return repo_root() / "vendor"


def vendored_mailroom_src() -> Path | None:
    """Tracked llm-mailroom snapshot (DMR-057) or None when pruned."""
    cand = vendor_dir() / "llm-mailroom" / "src"
    return cand if (cand / "pipeline" / "config.py").is_file() else None


def vendored_dojo_src() -> Path | None:
    """Tracked llm-dojo-scoring snapshot (DMR-057) or None when pruned."""
    cand = vendor_dir() / "llm-dojo-scoring" / "src"
    return cand if (cand / "llm_dojo_scoring" / "__init__.py").is_file() else None


def logical_path(path: str | Path) -> str:
    """A machine-independent spelling of ``path`` for anything committed or shared.

    Under the data dir it is ``data/...``; under the repo, repo-relative (``.`` for the root);
    anywhere else ``<external>/<name>``, so no home directory, user name or temp dir leaks.
    """
    path = Path(path)
    for base, prefix in ((data_dir(), "data"), (repo_root(), "")):
        try:
            rel = path.resolve().relative_to(Path(base).resolve()).as_posix()
        except (OSError, ValueError):
            continue
        if prefix:
            return prefix if rel == "." else f"{prefix}/{rel}"
        return rel or "."
    return f"<external>/{path.name}"


# Matched as string prefixes to rewrite, never opened or written: not temp-file use.
_MACHINE_PREFIXES = ("/Users/", "/home/", "/private/", "/tmp/", "/var/folders/", "/root/")  # nosec B108


def portable_strings(value: object) -> object:
    """``value`` with every absolute machine path in its strings rewritten by :func:`logical_path`.

    Only strings that are themselves an absolute path change: one under the checkout or the data
    dir (wherever they live), or under a home, temp or private directory. URLs, ids, route
    strings such as ``/v1/chat`` and relative paths are kept.
    """
    if isinstance(value, dict):
        return {k: portable_strings(v) for k, v in value.items()}
    if isinstance(value, list):
        return [portable_strings(v) for v in value]
    if isinstance(value, str) and "\n" not in value and (
            value.startswith(_MACHINE_PREFIXES) or _under_checkout_or_data(value)):
        return logical_path(value)
    return value


_EMBEDDED_PATH = re.compile(r"(?<![\w.])/(?:Users|home|private|tmp|var/folders|root)/[^\s'\",;:)\]]+")


def portable_text(text: object) -> object:
    """Free ``text`` (an error message) with each machine path inside it made logical.

    :func:`portable_strings` rewrites a string that is a path; a message such as ``File not found:
    /Users/x/checkout/data/inbox/a.htm`` only contains one. Non-strings pass through.
    """
    if not isinstance(text, str):
        return text
    return _EMBEDDED_PATH.sub(lambda m: logical_path(m.group(0)), text)


def _under_checkout_or_data(value: str) -> bool:
    if not value.startswith("/"):
        return False
    for base in (repo_root(), data_dir()):
        root = str(Path(base).resolve())
        if value == root or value.startswith(root.rstrip("/") + "/"):
            return True
    return False


def portable_json_text(text: str) -> str:
    """JSON or JSON-lines ``text`` with its absolute machine paths made logical, layout kept.

    Each changed string is replaced as its JSON literal, so an unchanged log stays byte-identical.
    Never raises on malformed input: a torn last row (a run still writing) is copied unchanged.
    """
    import json

    found: set[str] = set()

    def collect(value: object) -> None:
        if isinstance(value, dict):
            for v in value.values():
                collect(v)
        elif isinstance(value, list):
            for v in value:
                collect(v)
        elif isinstance(value, str) and portable_strings(value) != value:
            found.add(value)

    try:
        collect(json.loads(text))
    except ValueError:  # JSON lines; a torn or non-JSON row is left as it is
        for line in text.split("\n"):
            try:
                collect(json.loads(line))
            except ValueError:
                continue
    for old in sorted(found, key=len, reverse=True):
        new = str(portable_strings(old))
        for literal in {json.dumps(old), json.dumps(old, ensure_ascii=False)}:
            text = text.replace(literal, json.dumps(new, ensure_ascii=False))
    return text
