"""config/.env.example names every environment variable the sandbox code reads, so none is guessed."""
from __future__ import annotations

import ast
import re

from mailroom_sandbox.paths import config_dir, repo_root

#: Prefixes of the variables this repo and its family read (system and CI variables are out of scope).
NAME = re.compile(
    r"^(SANDBOX|MAILROOM|MODAL|OPENROUTER|LANGFUSE|HF|HUGGING_FACE_HUB|HUGGINGFACE_HUB|TYPESAFE|VLLM|OLLAMA|"
    r"GENERIC|OBSERVABILITY|PHOENIX|BRAINTRUST|OTEL_EXPORTER|DOJO|ML_MODEL|MODERNBERT|DEFAULT_PROVIDER|LOG_LEVEL|"
    r"LOG_FORMAT|DIGITAL_MAILROOM|MONOREPO|SUBAGENT|EVAL_ENVIRONMENT|CHUNK_USD|A100_MANIFEST|CHROMIUM|NO_BROWSER|"
    r"COMPOSE_PROFILES|OPENAI|ANTHROPIC)(_[A-Z0-9]+)*$")
#: Matching string literals that are not environment variables.
NOT_VARIABLES = {
    "MAILROOM": "a log-source label (tui/pretty_log.py)",
    "MODERNBERT_MODEL_ID": "a module constant naming the published Hub id (modernbert.py)",
    "SANDBOX_TUNNEL": "the prefix of the SANDBOX_TUNNEL_* variables, which are listed",
}


def _code_files():
    root = repo_root()
    yield from (root / "src" / "mailroom_sandbox").rglob("*.py")
    yield from (root / "deploy").glob("*.py")
    yield from (p for p in (root / "scripts").rglob("*.py") if "archive" not in p.parts)


def _read_by_code() -> dict[str, set[str]]:
    found: dict[str, set[str]] = {}
    root = repo_root()
    for path in _code_files():
        source = path.read_text(encoding="utf-8", errors="ignore")
        if not re.search(r"os\.environ|getenv|environ\b|\.env\(", source):
            continue
        for node in ast.walk(ast.parse(source)):
            if isinstance(node, ast.Constant) and isinstance(node.value, str) and len(node.value) > 6 \
                    and NAME.match(node.value):
                found.setdefault(node.value, set()).add(str(path.relative_to(root)))
    return found


def _named_in_example() -> set[str]:
    text = (config_dir() / ".env.example").read_text(encoding="utf-8")
    return set(re.findall(r"^#?\s*([A-Z][A-Z0-9_]+)=", text, re.M))


def test_every_variable_the_code_reads_is_in_the_example():
    named = _named_in_example()
    missing = {k: sorted(v) for k, v in _read_by_code().items() if k not in named and k not in NOT_VARIABLES}
    assert not missing, ("add these to config/.env.example with a one-line purpose: "
                         + "; ".join(f"{k} ({', '.join(v[:2])})" for k, v in sorted(missing.items())))


def test_the_not_a_variable_list_stays_true():
    read = _read_by_code()
    assert set(NOT_VARIABLES) <= set(read), "drop entries the code no longer contains"
    assert not set(NOT_VARIABLES) & _named_in_example()


def test_the_example_sets_no_credential():
    text = (config_dir() / ".env.example").read_text(encoding="utf-8")
    live = [line for line in text.splitlines() if re.match(r"^[A-Z0-9_]*(API_KEY|TOKEN|SECRET_KEY)[A-Z0-9_]*=\S", line)
            and not re.match(r"^(LANGFUSE_(SECRET|PUBLIC)_KEY|LANGFUSE_INIT_PROJECT_(SECRET|PUBLIC)_KEY)=", line)]
    assert not live, live  # only the local Langfuse stack's fixed sandbox keys are set
