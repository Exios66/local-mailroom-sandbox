"""CLI: sandbox up/down/health/pilot/eval/matrix/..."""

from __future__ import annotations

import argparse
import errno
import json
import math
import os
import socket
import subprocess
import sys
import time
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import yaml

from mailroom_sandbox.compose import VALID_PROFILES as COMPOSE_PROFILES
from mailroom_sandbox.overlay import UnknownNameError, load_profile
from mailroom_sandbox.paths import repo_root, vendor_dir
from mailroom_sandbox.runtime import activate, resolve_dojo_src, resolve_mailroom_src
from mailroom_sandbox.services._exec import ServiceError
from mailroom_sandbox.services._redact import redact_urls


class CLIUsageError(ValueError):
    """An invalid operator choice, distinct from unexpected implementation errors."""


class _AccumulatingSubparsers(argparse._SubParsersAction):
    """Keep repeatable model overrides across root, group and leaf parsers."""

    def __call__(self, parser, namespace, values, option_string=None):
        before = getattr(namespace, "agent_models", None)
        super().__call__(parser, namespace, values, option_string)
        after = getattr(namespace, "agent_models", None)
        if before and after is not before:
            namespace.agent_models = [*before, *(after or [])]


class _SandboxParser(argparse.ArgumentParser):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.register("action", "parsers", _AccumulatingSubparsers)


def _positive_int(value: str) -> int:
    number = int(value)
    if number <= 0:
        raise argparse.ArgumentTypeError("must be a positive integer")
    return number


def _nonnegative_int(value: str) -> int:
    number = int(value)
    if number < 0:
        raise argparse.ArgumentTypeError("must be a nonnegative integer")
    return number


def _nonnegative_float(value: str) -> float:
    number = _finite_float(value)
    if number < 0:
        raise argparse.ArgumentTypeError("must be finite and nonnegative")
    return number


def _finite_float(value: str) -> float:
    number = float(value)
    if not math.isfinite(number):
        raise argparse.ArgumentTypeError("must be finite")
    return number


def _port(value: str) -> int:
    number = int(value)
    if not 0 <= number <= 65535:
        raise argparse.ArgumentTypeError("port must be between 0 and 65535")
    return number


def _positive_float(value: str) -> float:
    number = _nonnegative_float(value)
    if number == 0:
        raise argparse.ArgumentTypeError("must be finite and positive")
    return number



def _activation_model(spec, cli_model):
    """SAND-032: graph tasks (sorter) must call the model the run YAML serves.

    Activating with only the profile default sent `Qwen/Qwen3-8B` to an AWQ
    fleet (vLLM 404 on every request). An explicit --model still wins.
    """
    return cli_model or (spec.engine.model if getattr(spec, "engine", None) else None)


def _activation_knobs(spec):
    """Apply posture decode budget (grid cells: 8192, above the 4096 JSON cap)."""
    import json

    from mailroom_sandbox.job.specialist_posture import agent_knobs_for_run

    knobs = agent_knobs_for_run(getattr(spec, "run_id", None))
    if knobs:
        os.environ["SANDBOX_AGENT_KNOBS"] = json.dumps(knobs)
    return knobs

def main(argv: list[str] | None = None, *, injected: Sequence[str] = ()) -> int:
    """Dispatch a command and translate expected operator failures to exit codes.

    ``injected`` is argv a host prepends on the operator's behalf (the TUI shell's session defaults). It is parsed
    before ``argv`` but kept out of ``args.raw_argv``, so a handler can tell a flag the operator typed from one the
    shell supplied.

    Offline agent inspection suppresses dotenv discovery through parser setup;
    other commands load normal environment defaults before their final parse.
    Only a console invocation adjusts PATH to prefer its own virtualenv tools.
    """
    from mailroom_sandbox import prefer_own_venv_tools
    from mailroom_sandbox.runtime import load_env_file

    if argv is None:  # the console script's own process; an importing host keeps its PATH
        prefer_own_venv_tools()
    # Offline agent diagnostics must inspect the supplied environment, without
    # importing credentials from .env. Keep existing dotenv-first defaults for
    # all other commands; only preparse the subagent command family.
    raw = list(sys.argv[1:] if argv is None else argv)
    full = [*injected, *raw]
    from mailroom_sandbox.paths import without_dotenv

    with without_dotenv():
        candidate = build_parser().parse_args(full) if "subagents" in full else None
    if candidate is not None and getattr(candidate, "offline_inspection", False):
        with without_dotenv():
            parser = build_parser()
        args = candidate
    else:
        load_env_file()
        parser = build_parser()
        args = parser.parse_args(full if injected else argv)
    args.raw_argv = tuple(raw)   # lets a handler tell an explicit flag from its argparse default
    from mailroom_sandbox import console_log

    verbosity = console_log.resolve_verbosity(full, args)
    console_log.configure(verbosity)
    if argv is None:  # the console process: child `sandbox` runs (autoresearch, gates) inherit it
        os.environ[console_log.VERBOSITY_ENV] = str(verbosity)
    if not hasattr(args, "handler"):
        parser.print_help()
        return 0
    try:
        return int(args.handler(args) or 0)
    except CLIUsageError as exc:
        print(f"error: {_one_line(exc)}", file=sys.stderr)
        return 2
    except subprocess.CalledProcessError as exc:
        # Docker/ollama/ssh failures surface the tool's own message; don't
        # dump a Python traceback for a missing daemon/container (DMR-058).
        cmd = exc.cmd if isinstance(exc.cmd, str) else " ".join(map(str, exc.cmd[:3]))
        print(f"command failed ({exc.returncode}): {redact_urls(cmd)} …", file=sys.stderr)
        if exc.stderr:
            stderr = exc.stderr.decode(errors="replace") if isinstance(exc.stderr, bytes) else exc.stderr
            print(redact_urls(stderr), end="", file=sys.stderr)
        return 1
    except UnknownNameError as exc:
        print(f"error: {_one_line(exc)}", file=sys.stderr)
        return 1
    except FileNotFoundError as exc:
        # A path the operator typed (--config, --run, ...) vs a tool missing from PATH.
        if exc.filename and os.sep in str(exc.filename):
            print(f"error: file not found: {exc.filename}", file=sys.stderr)
            return 1
        print(f"command unavailable: {exc}", file=sys.stderr)
        return 1
    except ServiceError as exc:
        # A missing/failed/hung external tool, a tunnel problem, an unresolved Modal
        # endpoint: one actionable line. Plain ValueError/KeyError still propagate.
        print(f"error: {_one_line(exc)}", file=sys.stderr)
        return 1
    except subprocess.TimeoutExpired as exc:
        cmd = " ".join(map(str, exc.cmd)) if isinstance(exc.cmd, (list, tuple)) else str(exc.cmd)
        print(f"error: `{redact_urls(' '.join(cmd.split()))}` timed out after {exc.timeout:g}s", file=sys.stderr)
        return 1
    except _InvalidRunIdError() as exc:
        print(f"error: {_one_line(exc)}", file=sys.stderr)
        return 2
    except IsADirectoryError as exc:
        print(f"error: expected a file, got a directory: {exc.filename}", file=sys.stderr)
        return 1
    except socket.gaierror:
        print(f"error: cannot resolve host {getattr(args, 'host', None)!r}", file=sys.stderr)
        return 1
    except OSError as exc:
        if exc.errno != errno.EADDRINUSE:
            raise
        print(f"error: address already in use: {_one_line(exc)}", file=sys.stderr)
        return 1
    except yaml.YAMLError as exc:
        where = getattr(getattr(exc, "problem_mark", None), "name", None)
        print(f"error: not valid YAML{f' ({where})' if where else ''}: {_one_line(exc)}", file=sys.stderr)
        return 1
    except _prompt_selection_error() as exc:
        print(f"error: prompt version: {_one_line(exc)}", file=sys.stderr)
        return 1
    except _provenance_errors() as exc:
        # A scorecard that cannot carry honest provenance is a hard failure,
        # never a skipped/"refused" entry: one clear line, exit 1.
        print(f"error: scorecard not emitted: {_one_line(exc)}", file=sys.stderr)
        return 1


def _provenance_errors() -> tuple[type[BaseException], ...]:
    """The dojo's provenance error, imported lazily (the dojo path is resolved at runtime)."""
    try:
        from llm_dojo_scoring.scorecard_honesty import ProvenanceExportError
    except ImportError:  # dojo not importable: nothing to translate
        return ()
    return (ProvenanceExportError,)


def _prompt_selection_error() -> type[BaseException]:
    from mailroom_sandbox.prompt_versions import PromptSelectionError

    return PromptSelectionError


def _InvalidRunIdError() -> type[BaseException]:  # noqa: N802 - used as an except clause
    from mailroom_sandbox.job.spec import InvalidRunIdError

    return InvalidRunIdError


def _one_line(exc: BaseException) -> str:
    return redact_urls(" ".join(str(exc).split()))


def build_parser() -> argparse.ArgumentParser:
    """Build the sandbox CLI parser with subcommands and handler defaults."""
    from mailroom_sandbox.providers import default_profile

    def positive_seconds(value: str) -> float:
        seconds = float(value)
        if not math.isfinite(seconds) or seconds <= 0:
            raise argparse.ArgumentTypeError("seconds must be finite and positive")
        return seconds

    def nonempty(value: str) -> str:
        # `--profile "$UNSET"` must fail loudly, not fall back to the default.
        if not value.strip():
            raise argparse.ArgumentTypeError("value is empty; omit the flag to use the default")
        return value.strip()

    def profile_name(value: str) -> str:
        from mailroom_sandbox.providers import resolve_profile_name

        return resolve_profile_name(nonempty(value))

    def known_package(value: str) -> str:
        from mailroom_sandbox.subagents import list_packages

        value, known = nonempty(value), list_packages()
        if value not in known:
            raise argparse.ArgumentTypeError(f"unknown package {value!r}; known: {', '.join(known)}")
        return value

    def _shared_flags(*, root: bool) -> argparse.ArgumentParser:
        """The cross-command flags. The root copy carries the real defaults; the copy
        every subparser inherits uses ``default=SUPPRESS`` so a value parsed at the
        root (`sandbox --profile ollama health`) is not clobbered by the leaf, while
        a flag placed after the subcommand still wins."""
        none = None if root else argparse.SUPPRESS
        flags = argparse.ArgumentParser(add_help=False)
        flags.add_argument(
            "--profile",
            type=profile_name,
            default=default_profile() if root else argparse.SUPPRESS,
            help=("Provider profile name, or 'default' for the active default "
                  "(SANDBOX_PROFILE, then .env, then openrouter)"),
        )
        flags.add_argument("--model", type=nonempty, default=none, help="Override every agent's model tag")
        flags.add_argument("--prompt", type=nonempty, default=none, help="Local prompt variant stem (e.g. sorter_local_v0)")
        flags.add_argument(
            "--agent-model",
            action="append",
            default=[] if root else argparse.SUPPRESS,
            dest="agent_models",
            metavar="NAME=TAG",
            help="Surgical per-agent model override (repeatable)",
        )
        flags.add_argument(
            "-v",
            "--verbose",
            action="count",
            default=0 if root else argparse.SUPPRESS,
            help="More console log detail: -v adds routine INFO (per-call pipeline events), -vv adds DEBUG",
        )
        flags.add_argument(
            "-q",
            "--quiet",
            action="store_true",
            default=False if root else argparse.SUPPRESS,
            help="Console shows only warnings, errors and the final result",
        )
        return flags

    shared = _shared_flags(root=True)
    leaf = _shared_flags(root=False)

    parser = _SandboxParser(
        prog="sandbox",
        description="Local-first LLM-Mailroom experiment sandbox.",
        parents=[shared],
    )
    sub = parser.add_subparsers(dest="command")

    p = sub.add_parser("tui", help="interactive local Mailroom CLI: nested menus, completion and session history", parents=[leaf])
    p.set_defaults(handler=_cmd_tui)

    p = sub.add_parser("up", help="Start compose profiles (langfuse + provider)", parents=[leaf])
    p.add_argument(
        "--compose-profile",
        action="append",
        dest="compose_profiles",
        choices=COMPOSE_PROFILES,
        help=(
            "Compose profile to start. Repeat for more than one. "
            "When omitted, up uses the active provider profile's compose profiles"
        ),
    )
    # hub#56: -d opts in to detached mode; the default is foreground (the old
    # action='store_true', default=True made -d a permanent no-op and `sandbox
    # up` could NEVER run in the foreground).
    p.add_argument("-d", "--detach", action="store_true", default=False)
    p.set_defaults(handler=_cmd_up)

    p = sub.add_parser("down", help="Stop compose stack", parents=[leaf])
    p.add_argument(
        "--compose-profile",
        action="append",
        dest="compose_profiles",
        choices=COMPOSE_PROFILES,
        help=(
            "Compose profile to stop. Repeat for more than one. "
            "When omitted, down uses the active provider profile's compose profiles"
        ),
    )
    p.set_defaults(handler=_cmd_down)

    p = sub.add_parser("health", help="Probe the active provider + Langfuse", parents=[leaf])
    p.set_defaults(handler=_cmd_health)

    p = sub.add_parser("pull-models", help="Pull Ollama (or listed) weights", parents=[leaf])
    p.add_argument("models", nargs="*")
    p.set_defaults(handler=_cmd_pull_models)

    p = sub.add_parser(
        "fetch-deps",
        help=(
            "Refresh tracked vendor snapshots from the monorepo workspace when "
            "present, otherwise reviewed, SHA-frozen standalone source refs"
        ),
        parents=[leaf],
    )
    p.add_argument("--visualizer", action="store_true", help="Also clone The-Mailroom (Langfuse observer)")
    p.set_defaults(handler=_cmd_fetch_deps)

    p = sub.add_parser("cutover", help="Show effective agent→provider/model assignments", parents=[leaf])
    p.set_defaults(handler=_cmd_cutover)

    agents_p = sub.add_parser("agents", help="List or show pipeline agents", parents=[leaf])
    agents_sub = agents_p.add_subparsers(dest="agents_cmd")
    al = agents_sub.add_parser("list", parents=[leaf], help="list pipeline agents and their prompts")
    al.set_defaults(handler=_cmd_agents_list)
    ash = agents_sub.add_parser("show", parents=[leaf], help="show one pipeline agent")
    ash.add_argument("name")
    ash.set_defaults(handler=_cmd_agents_show)
    agents_p.set_defaults(handler=_cmd_agents_list)

    subagents_p = sub.add_parser(
        "subagents",
        help="Central coding subagent roster (Cursor + OpenCode adapters)",
        parents=[leaf],
    )
    subagents_sub = subagents_p.add_subparsers(dest="subagents_cmd")
    from mailroom_sandbox.subagents.environment import register as register_agent_preflight

    register_agent_preflight(subagents_sub, leaf)
    from mailroom_sandbox.subagents.dispatch import register as register_agent_dispatch

    register_agent_dispatch(subagents_sub, leaf)
    sa_list = subagents_sub.add_parser("list", parents=[leaf], help="list coding subagents for a family package")
    sa_list.add_argument("--json", action="store_true")
    sa_list.add_argument(
        "--package",
        type=known_package,
        default=None,
        help="Family package filter (default: local-mailroom-sandbox or SUBAGENT_PACKAGE)",
    )
    sa_list.set_defaults(handler=_cmd_subagents_list)
    sa_pkgs = subagents_sub.add_parser("packages", parents=[leaf], help="list family packages in the roster")
    sa_pkgs.add_argument("--json", action="store_true")
    sa_pkgs.set_defaults(handler=_cmd_subagents_packages)
    sa_show = subagents_sub.add_parser("show", parents=[leaf], help="show one subagent's roster entry and prompt")
    sa_show.add_argument("id")
    sa_show.add_argument("--json", action="store_true")
    sa_show.add_argument("--package", type=known_package, default=None)
    sa_show.set_defaults(handler=_cmd_subagents_show)
    sa_sync = subagents_sub.add_parser("sync", parents=[leaf], help="write OpenCode frontmatter and Cursor agent stubs")
    sa_sync.add_argument(
        "--harness",
        default="project",
        choices=("cursor", "opencode", "opencode-global", "project", "all"),
        help="Default project writes OpenCode + Cursor only; all explicitly includes global profiles",
    )
    sa_sync.add_argument(
        "--package",
        type=known_package,
        default=None,
        help="Family package filter for roster entries",
    )
    sa_sync.add_argument(
        "--root",
        type=nonempty,
        default=None,
        help="Checkout root to write into (default: this repo)",
    )
    sa_sync.add_argument("--dry-run", action="store_true")
    sa_sync.add_argument("--check", action="store_true", help="read-only drift check; exit 1 if rendered files differ")
    sa_sync.set_defaults(handler=_cmd_subagents_sync)
    sa_doc = subagents_sub.add_parser(
        "doctor",
        help="Audit harness health (OpenCode global, roster sync, framework v2)",
        parents=[leaf],
    )
    sa_doc.add_argument(
        "--root",
        type=nonempty,
        default=None,
        help="Family checkout root (default: this repo)",
    )
    sa_doc.add_argument("--json", action="store_true")
    sa_doc.add_argument(
        "--no-global",
        action="store_true",
        help="Skip ~/.config/opencode checks",
    )
    sa_doc.add_argument("--package", default=None, help="Filter roster entries by package id")
    sa_doc.add_argument(
        "--also-root",
        action="append",
        default=None,
        metavar="PATH",
        help="Additional checkout to audit (repeatable)",
    )
    sa_doc.add_argument(
        "--apply-framework",
        action="store_true",
        help="Append shared framework to project agents missing it",
    )
    sa_doc.add_argument("--refresh-framework", action="store_true", help="replace the managed framework tail; preserves the agent body above its marker")
    sa_doc.add_argument("--include-global", action="store_true", help="also repair global profiles when applying/refreshing framework")
    sa_doc.add_argument("--dry-run", action="store_true")
    sa_doc.set_defaults(handler=_cmd_subagents_doctor)
    sa_mat = subagents_sub.add_parser(
        "materialize",
        help="Copy family-roster.yaml + missing prompts into another package checkout",
        parents=[leaf],
    )
    sa_mat.add_argument(
        "--package",
        type=known_package,
        required=True,
        help="Target package id (llm-mailroom, digital-mailroom, …)",
    )
    sa_mat.add_argument(
        "--root",
        type=nonempty,
        required=True,
        help="Destination checkout root (e.g. monorepo packages/llm-mailroom)",
    )
    sa_mat.add_argument(
        "--source-root",
        type=nonempty,
        default=None,
        help="Prompt source checkout (default: this sandbox repo)",
    )
    sa_mat.add_argument("--dry-run", action="store_true")
    sa_mat.set_defaults(handler=_cmd_subagents_materialize)
    sa_prop = subagents_sub.add_parser(
        "propagate",
        help="Materialize + sync all mapped family checkouts",
        parents=[leaf],
    )
    sa_prop.add_argument(
        "--monorepo-root",
        type=nonempty,
        default=None,
        help="Digital-Mailroom root (DIGITAL_MAILROOM_ROOT / MONOREPO_ROOT)",
    )
    sa_prop.add_argument("--package", action="append", dest="packages", type=known_package, default=None)
    sa_prop.add_argument("--dry-run", action="store_true")
    sa_prop.add_argument("--include-global", action="store_true", help="explicitly also update machine-global profiles")
    sa_prop.add_argument("--json", action="store_true")
    sa_prop.set_defaults(handler=_cmd_subagents_propagate)
    subagents_p.set_defaults(handler=_cmd_subagents_list)

    pipe = sub.add_parser("pipeline", help="Run mailroom inbox watcher or API (not the Tray TUI watch)", parents=[leaf])
    pipe_sub = pipe.add_subparsers(dest="pipeline_cmd")
    w = pipe_sub.add_parser("watcher", parents=[leaf], help="run the vendored mailroom inbox watcher")
    w.set_defaults(handler=_cmd_watcher)
    a = pipe_sub.add_parser("api", parents=[leaf], help="run the vendored mailroom HTTP API")
    a.set_defaults(handler=_cmd_api)

    p = sub.add_parser("pilot", help="Run the fixture pilot (--mock or --local)", parents=[leaf])
    g = p.add_mutually_exclusive_group()
    g.add_argument("--mock", action="store_true", default=False)
    g.add_argument("--local", action="store_true", default=False)
    p.add_argument("--sample", type=_positive_int, default=None)
    p.add_argument("--dry-run", action="store_true")
    p.set_defaults(handler=_cmd_pilot)

    p = sub.add_parser("hf-pilot", help="HF docclass mini-pilot", parents=[leaf])
    g = p.add_mutually_exclusive_group()
    g.add_argument("--check", action="store_true")
    g.add_argument("--mock", action="store_true")
    g.add_argument("--local", action="store_true")
    p.add_argument("--dry-run", action="store_true")
    p.set_defaults(handler=_cmd_hf_pilot)

    from mailroom_sandbox.eval.agents import EVAL_TASKS
    from mailroom_sandbox.eval import primary

    p = sub.add_parser(
        "eval",
        help="score the specialists or the full mailroom pipeline",
        parents=[leaf],
        description=(
            "Primary tasks: `specialist [TARGET]` (all five live-class specialists, or one) and "
            "`pipeline [--class CLASS]` (the full connected graph over every class, or one). "
            "Other eval tasks still run for existing configs; `sandbox eval --all-tasks` lists them."
        ),
    )
    p.add_argument("--all-tasks", action="store_true", help="list every eval task, including the non-primary ones")
    p.set_defaults(handler=_cmd_eval, task=None)
    ec = argparse.ArgumentParser(add_help=False)
    connected = argparse.ArgumentParser(add_help=False)  # pipeline only
    compare = argparse.ArgumentParser(add_help=False)  # local_vs_api / sorter_vs_modernbert only
    g = ec.add_mutually_exclusive_group()
    g.add_argument("--mock", action="store_true", default=False)
    g.add_argument("--local", action="store_true", default=False)
    ec.add_argument("--sample", type=_positive_int, default=None)
    ec.add_argument("--dry-run", action="store_true")
    ec.add_argument("--name", dest="experiment_name")
    connected.add_argument(
        "--connected",
        action="store_true",
        default=False,
        help="Score class + stage + extraction + routing (pipeline default; flag is accepted on pipeline)",
    )
    compare.add_argument(
        "--from-log",
        action="store_true",
        dest="from_log",
        help="For local_vs_api / sorter_vs_modernbert: compare experiment_log.jsonl instead of fixtures",
    )
    compare.add_argument(
        "--group",
        default=None,
        help=(
            "local_vs_api --from-log: the log is grouped by full identity (model / prompt / task / "
            "dataset) and each comparable local-vs-API group is compared and emitted separately; "
            "with several groups pick the headline one by 1-based index or unique label substring"
        ),
    )
    ec.add_argument(
        "--prompt-version",
        action="append",
        default=[],
        dest="prompt_versions",
        metavar="[ROLE=]KEY",
        help=(
            "Run with an eval-environment prompt version (archived _v0, frozen _v1 or any "
            "GEPA/manual mutation), role=key e.g. correspondence_specialist=correspondence_specialist_v3, "
            "or a bare key whose role is inferred (sorter_v3). Repeatable, one per role. Texts come "
            "from the dojo lineage only; an unknown key, a key/role mismatch or a role the pipeline "
            "lacks is an error. Default (no flag) is unchanged."
        ),
    )
    compare.add_argument(
        "--dataset-revision",
        default=None,
        dest="dataset_revision",
        metavar="SHA",
        help=(
            "local_vs_api: the full 40-hex Hub commit sha the scored rows came from, for log/fixture "
            "rows that carry no dataset_revision. A scorecard without a real revision is a hard error "
            "(exit 1); this fills the gap, it never overrides a revision a record already has"
        ),
    )

    def eval_target(value: str) -> str:
        nonempty(value)  # an empty TARGET/--class must not mean "every class"
        try:
            return primary.resolve_class(value) or value
        except ValueError as exc:
            raise argparse.ArgumentTypeError(str(exc)) from exc

    targets = ", ".join(primary.DOC_CLASSES)
    ev = p.add_subparsers(dest="task", metavar="{specialist,pipeline}")
    t = ev.add_parser("specialist", parents=[leaf, ec], help="isolated specialist eval: all five, or one TARGET",
                      description=f"Score the live-class specialists in isolation. TARGET: {targets} (or the specialist name, e.g. contracts_specialist).")
    t.add_argument("target", nargs="?", type=eval_target, default=None, metavar="TARGET", help=f"one specialist: {targets}")
    t._sandbox_targets = [["all five specialists", "eval specialist"], *[[c, f"eval specialist {c}"] for c in primary.DOC_CLASSES]]
    t = ev.add_parser("pipeline", parents=[leaf, ec, connected], help="full connected mailroom pipeline: every class, or one --class",
                      description="Run documents through the full 13-node graph and score class, stage, extraction and routing.")
    t.add_argument("--class", dest="doc_class", type=eval_target, default=None, metavar="CLASS", help=f"only this document class: {targets}")
    t._sandbox_targets = [["every class", "eval pipeline"], *[[c, f"eval pipeline --class {c}"] for c in primary.DOC_CLASSES]]
    for name in EVAL_TASKS:
        if name not in primary.PRIMARY_TASKS:
            # Kept parseable for existing run configs and scripts; hidden from help and menus.
            # Legacy tasks keep their full original flag set (and its usage errors).
            hidden = ev.add_parser(name, parents=[leaf, ec, connected, compare])
            hidden._sandbox_hidden = True
    for child in ev.choices.values():
        child.set_defaults(handler=_cmd_eval)

    p = sub.add_parser("matrix", help="provider × model × prompt grid", parents=[leaf])
    from mailroom_sandbox.eval.matrix import matrix_tasks

    p.add_argument("--task", default="sorter", choices=matrix_tasks())
    p.add_argument("--providers", default="ollama")
    p.add_argument("--models", default="qwen3:8b")
    p.add_argument("--prompts", default="mailroom-default")
    p.add_argument("--sample", type=_positive_int, default=10)
    p.add_argument("--seed", type=int, default=42, help="deterministic dataset draw shared by all cells")
    g = p.add_mutually_exclusive_group()
    g.add_argument("--mock", action="store_true")
    g.add_argument("--local", action="store_true")
    p.add_argument("--dry-run", action="store_true")
    p.set_defaults(handler=_cmd_matrix)

    p = sub.add_parser("datasets", help="Dataset helpers", parents=[leaf])
    ds = p.add_subparsers(dest="datasets_cmd")
    pull = ds.add_parser("pull", parents=[leaf], help="Live pinned Hub pull of the FULL ground_truth corpus into data/cache (network)")
    pull.add_argument("--dataset", default="Lucius-Morningstar/mailroom-dataset")
    pull.add_argument(
        "--max-rows",
        type=_nonnegative_int,
        default=0,
        help="Cap rows after the draw (0 = full corpus; default). Legacy tiny slices used 50.",
    )
    pull.add_argument(
        "--revision",
        default="",
        help="Hub revision (default: the pinned FAMILY_HF_REVISION snapshot)",
    )
    pull.add_argument(
        "--config",
        default="ground_truth",
        choices=("ground_truth", "default", ""),
        help="parquet config: ground_truth (labels merged with blind text, the default) or 'default'/'' (blind)",
    )
    pull.add_argument(
        "--split",
        default="all",
        help="parquet split: all (train+test, default — required for 40/100-per-class) | train | test",
    )
    pull.add_argument(
        "--per-class",
        type=_nonnegative_int,
        default=0,
        help="Also draw N rows per live doc type (20/40/100…) from the pulled corpus",
    )
    pull.add_argument(
        "--seed",
        type=int,
        default=42,
        dest="sample_seed",
        help="sample_seed for --per-class draws (default 42)",
    )
    pull.set_defaults(handler=_cmd_datasets_pull)
    sample = ds.add_parser(
        "sample",
        parents=[leaf],
        help="Offline per-class draw from the cached full corpus (no network)",
    )
    sample.add_argument("--per-class", type=_positive_int, required=True, help="rows per live doc type (20/40/100…)")
    sample.add_argument("--seed", type=int, default=42, dest="sample_seed")
    sample.add_argument(
        "--classes",
        default="",
        help="comma-separated live classes (default: all five)",
    )
    sample.add_argument("--from", dest="source", default="", help="source JSONL (default: cached full pull)")
    sample.add_argument("--out", default="", help="destination JSONL")
    sample.set_defaults(handler=_cmd_datasets_sample)
    prep = ds.add_parser(
        "prepare",
        help="Load/clean fixtures into data/runtime/prepared/ (offline, no network)",
        parents=[leaf],
    )
    prep.set_defaults(handler=_cmd_datasets_prepare)
    p.set_defaults(handler=_cmd_datasets_help)

    p = sub.add_parser("traces", help="Trace helpers", parents=[leaf])
    tr = p.add_subparsers(dest="traces_cmd")
    exp = tr.add_parser("export", parents=[leaf], help="write a trace bookmark (Langfuse host + last session/trace ids)")
    exp.set_defaults(handler=_cmd_traces_export)
    pk = tr.add_parser(
        "pack",
        help="Zip a run's local span mirror (Parquet), copy it to --dest and verify; --prune deletes local copies",
        parents=[leaf],
    )
    pk.add_argument("run_id")
    pk.add_argument("--experiment", help="experiment label for the zip name (default: run_id prefix)")
    pk.add_argument("--runner", help="who ran it: claude | axios (default: claude inside Claude Code, else axios)")
    pk.add_argument(
        "--dest",
        default=os.environ.get("SANDBOX_TRACE_UPLOAD_DIR"),
        help="synced upload folder, e.g. the Drive LOGS folder (env SANDBOX_TRACE_UPLOAD_DIR); a <date>/ subfolder is added",
    )
    pk.add_argument("--date", help="date subfolder YYYY-MM-DD (default: today UTC)")
    pk.add_argument("--prune", action="store_true", help="after a verified copy, delete the local mirror and local zip")
    pk.set_defaults(handler=_cmd_traces_pack)
    p.set_defaults(handler=_cmd_traces_help)

    p = sub.add_parser("profiles", help="List provider profiles, or show one profile's full definition", parents=[leaf])
    p.add_argument("name", nargs="?", default=None,
                   help="profile to show in full (a name, or 'default' for the active default); omit to list")
    p.add_argument("--json", action="store_true", help="print the shown profile as JSON")
    p.set_defaults(handler=_cmd_profiles)

    tun = sub.add_parser(
        "tunnel",
        help="SSH local port forward for remote-serving profiles (plan/up/status/down)",
        parents=[leaf],
    )
    tun_sub = tun.add_subparsers(dest="tunnel_cmd")
    tp = tun_sub.add_parser("plan", help="Print the exact ssh forward command", parents=[leaf])
    tp.set_defaults(handler=_cmd_tunnel_plan)
    tu = tun_sub.add_parser("up", help="Start the detached forward (pidfile under data/runtime/)", parents=[leaf])
    tu.set_defaults(handler=_cmd_tunnel_up)
    ts = tun_sub.add_parser("status", help="Is the forward port answering / pid recorded?", parents=[leaf])
    ts.set_defaults(handler=_cmd_tunnel_status)
    td = tun_sub.add_parser("down", help="Stop the recorded forward", parents=[leaf])
    td.set_defaults(handler=_cmd_tunnel_down)
    tun.set_defaults(handler=_cmd_tunnel_help)

    rev = sub.add_parser(
        "review",
        help="Terminal human review: list parked documents, inspect the reviewer's opinion, resolve (needs a running API)",
        parents=[leaf],
    )
    rev_sub = rev.add_subparsers(dest="review_cmd")
    rl = rev_sub.add_parser("list", help="Parked documents with sorter and reviewer labels and causes", parents=[leaf])
    rl.set_defaults(handler=_cmd_review_list)
    rs = rev_sub.add_parser("show", help="One parked document: both opinions, causes and the class cutoff", parents=[leaf])
    rs.add_argument("doc_id")
    rs.set_defaults(handler=_cmd_review_show)
    rr = rev_sub.add_parser("resolve", help="Approve or reject a parked document", parents=[leaf])
    rr.add_argument("doc_id")
    rr.add_argument("--decision", required=True, choices=("approved", "rejected"))
    rr.add_argument("--doc-type", default=None, help="Class to route an approved document to (required to approve a reviewer_disagreement; the API validates the class)")
    rr.add_argument("--notes", default="", help="Free-text note recorded in the audit trail")
    rr.set_defaults(handler=_cmd_review_resolve)
    rev.set_defaults(handler=_cmd_review_help)

    fam = sub.add_parser(
        "api",
        help="Client for a running mailroom API plus the selected Dojo: status, and API-driven evals "
             "(start the API with `sandbox pipeline api`, or set MAILROOM_API_URL for a deployment)",
        parents=[leaf],
    )
    fam_sub = fam.add_subparsers(dest="api_cmd")
    fs = fam_sub.add_parser("status", parents=[leaf],
                            help="pinned vs selected mailroom and Dojo, and the API's /health (read-only)")
    fs.add_argument("--offline", action="store_true", help="skip the API probe; report the family sources only")
    fs.set_defaults(handler=_cmd_api_status)
    fe = fam_sub.add_parser("eval", parents=[leaf],
                            help="upload fixture documents to the API, wait for results, score them with the Dojo "
                                 "(plans only unless --submit)")
    fe.add_argument("--sample", type=int, default=None, help="first N rows (after --class)")
    fe.add_argument("--dataset-config", default=None, metavar="YAML",
                    help="score corpus documents instead of the bundled fixtures: a YAML file holding a "
                         "`dataset:` block (a run spec works as is) or the dataset mapping itself; the draw, "
                         "content-hash check and interim / near-gold overlays are the same as a run's")
    fe.add_argument("--class", dest="doc_class", default=None, help="only rows whose expected class is this")
    fe.add_argument("--matter-id", default=None, help="matter id the uploads are filed under")
    fe.add_argument("--timeout", type=float, default=None,
                    help="seconds to wait for the documents after the last upload (default 600)")
    fe.add_argument("--poll", type=float, default=None, help="seconds between lookups (default 2)")
    fe.add_argument("--out", default=None, help="also write the JSON report to this path")
    fe.add_argument("--submit", action="store_true",
                    help="upload for real; the API process runs its models and spends with its own settings")
    fe.add_argument("--mock", action="store_true",
                    help="run the vendored API in process with the mock LLM and a temporary data dir "
                         "(no server, no network, no spend); checks the wiring, not model quality")
    fe.add_argument("--floor-run", nargs="?", const="", default=None, metavar="ID",
                    help="also record the result as a run `sandbox floor` can open (default id: the run tag); "
                         "node paths come from each document's stage audit")
    fe.add_argument("--base", default=None,
                    help="run-store base for --floor-run (default $MAILROOM_BASE_DIR, else the repo's ./data)")
    fe.set_defaults(handler=_cmd_api_eval)
    fam.set_defaults(handler=_cmd_api_help)

    _run_parser(sub, leaf)

    watch_p = sub.add_parser(
        "watch",
        help="Tray TUI: live in-tray + spend + Modal dispatch log for any locked run",
        parents=[leaf],
    )
    _TARGET_HELP = ("what to watch: run ID, run YAML, run name (config/runs/<name>), experiment.yaml or its folder, "
                    "or a run directory. Omit to follow data/runtime/sand032/current when it exists, else the most recently active run (switches live when a new run starts)")
    watch_p.add_argument("target", nargs="?", default=None, help=_TARGET_HELP)
    watch_p.add_argument("--config", default=None, help="run YAML to watch (same as passing it as TARGET)")
    watch_p.add_argument(
        "--follow", default=None,
        help="file holding the CURRENT run YAML path or run ID; re-read every frame",
    )
    watch_p.add_argument("--app", default=None, help="Modal serve app override (default: engine.modal.app; modal job mode also tails sandbox-job)")
    watch_p.add_argument("--ledger", default=None, help="spend ledger JSON ({spent_usd})")
    watch_p.add_argument("--cap-usd", type=_positive_float, default=5.0)
    watch_p.add_argument("--interval", type=_positive_float, default=1.0, help="max seconds between redraws (logs and run-store changes redraw immediately)")
    watch_p.add_argument("--no-bell", action="store_true", help="do not ring the terminal bell on a new critical watchdog alert")
    watch_p.add_argument("--once", action="store_true", help="render one frame and exit")
    watch_p.add_argument("--no-logs", action="store_true", help="do not follow Modal dispatch logs (serve + worker); job events still shown")
    watch_p.add_argument(
        "--web",
        action="store_true",
        help="Tray TUI in the browser on localhost (SSE); frees the terminal tab",
    )
    watch_p.add_argument(
        "--host",
        default=None,
        help="web UI bind host (default 127.0.0.1; only with --web)",
    )
    watch_p.add_argument(
        "--port",
        type=_port,
        default=None,
        help="web UI port (default 8765; 0 = ephemeral; only with --web)",
    )
    watch_p.add_argument(
        "--no-browser",
        action="store_true",
        help="do not open a browser tab (only with --web; also NO_BROWSER=1)",
    )
    watch_p.add_argument(
        "--demo",
        action="store_true",
        help="with --web: serve a synthetic looping run (dev server; no Modal, no spend)",
    )
    watch_p.set_defaults(handler=_cmd_watch)

    web_p = sub.add_parser(
        "web",
        help="themed browser watcher (= watch --web): sandbox web [TARGET] · sandbox web --demo",
        parents=[leaf],
    )
    web_p.add_argument("target", nargs="?", default=None, help=_TARGET_HELP)
    web_p.add_argument("--port", type=_port, default=None, help="port (default 8765; 0 = ephemeral)")
    web_p.add_argument("--host", default=None, help="bind host (default 127.0.0.1)")
    web_p.add_argument("--no-browser", action="store_true", help="do not open a browser tab (also NO_BROWSER=1)")
    web_p.add_argument("--demo", action="store_true", help="synthetic looping run (no Modal, no spend)")
    web_p.add_argument("--pipeline", action="store_true", help="with --demo: synthetic full-pipeline run")
    web_p.add_argument("--app", default=None, help="Modal serve app override (default: from the run lock)")
    web_p.add_argument("--ledger", default=None, help="spend ledger JSON ({spent_usd})")
    web_p.add_argument("--cap-usd", type=_positive_float, default=5.0)
    web_p.add_argument("--interval", type=_positive_float, default=1.0, help="seconds between refreshes")
    web_p.add_argument("--no-logs", action="store_true", help="do not follow Modal dispatch logs")
    web_p.set_defaults(handler=_cmd_web)

    dev_p = sub.add_parser(
        "dev",
        help="Tray TUI dev server: themed browser UI on a synthetic run (= watch --web --demo)",
        parents=[leaf],
    )
    dev_p.add_argument("--host", default=None, help="bind host (default 127.0.0.1)")
    dev_p.add_argument("--port", type=_port, default=None, help="port (default 8765; 0 = ephemeral)")
    dev_p.add_argument("--interval", type=_positive_float, default=1.0, help="seconds per demo tick")
    dev_p.add_argument("--no-browser", action="store_true", help="do not open a browser tab")
    dev_p.add_argument("--pipeline", action="store_true",
                       help="synthetic full-pipeline run: live per-node route and decisions")
    dev_p.set_defaults(handler=_cmd_dev)

    board_p = sub.add_parser(
        "board",
        help="persistent mailroom job board: every beacon job in the package family (browser; --tui for terminal)",
        parents=[leaf],
    )
    board_p.add_argument("--root", default=None, help="beacon dir (default $MAILROOM_BEACON_DIR or ~/.mailroom/jobs)")
    board_p.add_argument("--tui", action="store_true", help="terminal TUI instead of the browser page")
    board_p.add_argument("--once", action="store_true", help="with --tui: render one frame and exit")
    board_p.add_argument("--host", default=None, help="bind host (default 127.0.0.1)")
    board_p.add_argument("--port", type=_port, default=None, help="port (default 8767; 0 = ephemeral)")
    board_p.add_argument("--no-browser", action="store_true", help="do not open a browser tab")
    board_p.add_argument("--stale-s", type=_positive_float, default=120.0, help="heartbeat age that marks a running job stalled")
    board_p.add_argument("--interval", type=_finite_float, default=1.0, help="refresh seconds (minimum 0.1; smaller values are raised to it)")
    board_p.add_argument("--probe-interval", type=positive_seconds, default=0, metavar="SECS", help="opt in to periodic doctor snapshots (offline checks by default)")
    board_p.add_argument("--live", action="store_true", help="with --probe-interval: probe endpoints too (can wake a billed Modal GPU)")
    board_p.add_argument("--demo", action="store_true", help="also run synthetic demo jobs (dev server; no Modal)")
    board_p.set_defaults(handler=_cmd_board)

    from mailroom_sandbox.ports import DEFAULT_VIEWER_PORT as _FLOOR_PORT

    floor_p = sub.add_parser(
        "floor",
        help="pipeline floor viewer as a resident app: live digest rebuild + loopback server (sandbox floor [RUN])",
        parents=[leaf],
    )
    floor_p.add_argument("target", nargs="?", default=None, metavar="TARGET", help="run ID to preselect in the viewer (same as --run)")
    floor_p.add_argument("--run", default=None, metavar="ID", help="run ID to preselect (opens floor.template.html?run=ID)")
    floor_p.add_argument("--base", default=None, help="run-store base dir (default $MAILROOM_BASE_DIR, else the repo's ./data)")
    floor_p.add_argument("--register-run", action="append", default=[], metavar="DIR",
                         help="register a previous run directory in this base without modifying its logs (repeatable)")
    replay_group = floor_p.add_mutually_exclusive_group()
    replay_group.add_argument("--replay", action="store_true",
                              help="replay the bundled pinned sample into the base (runs selectable in the RUNS rail); "
                                   "only the replay run dir resets each time")
    replay_group.add_argument("--replay-run", metavar="PATH_OR_RUN", default=None,
                              help="replay a recorded run directory (or a run id in the base) from any provider; "
                                   "copies it under an app-owned replay id and plays its items/nodes timeline")
    floor_p.add_argument("--replay-speed", type=_positive_float, default=None,
                         help="timeline speed for --replay/--replay-run (default: 1x bundled, 10x recorded)")
    floor_p.add_argument("--port", type=_port, default=None, help=f"port (default {_FLOOR_PORT}; 0 = ephemeral); always bound to 127.0.0.1")
    floor_p.add_argument("--interval", type=_positive_float, default=5.0, help="seconds between change checks; the digest is rebuilt only when a run artifact changed (default 5)")
    floor_p.set_defaults(handler=_cmd_floor)

    beacon_p = sub.add_parser("beacon", help="publish a mailroom.beacon/v1 heartbeat (shell jobs)", parents=[leaf])
    beacon_sub = beacon_p.add_subparsers(dest="beacon_cmd", required=True)
    bu = beacon_sub.add_parser("update", help="create/update a job heartbeat", parents=[leaf])
    bu.add_argument("--job", required=True)
    bu.add_argument("--package", required=True)
    bu.add_argument("--title", default="")
    bu.add_argument("--phase", default=None)
    bu.add_argument("--done", type=_nonnegative_int, default=None)
    bu.add_argument("--total", type=_nonnegative_int, default=None)
    bu.add_argument("--ok", type=_nonnegative_int, default=None)
    bu.add_argument("--errors", type=_nonnegative_int, default=None)
    bu.add_argument("--metric", action="append", default=[], help="key=value (repeatable)")
    bu.add_argument("--log", default=None, help="append one log line")
    bu.add_argument("--finish", choices=("done", "failed"), default=None)
    bu.add_argument("--root", default=None)
    bu.set_defaults(handler=_cmd_beacon_update)

    score_p = sub.add_parser(
        "scorecard",
        help="mailroom TUI scorecard for a finished run (SAND-032)",
        parents=[leaf],
    )
    score_p.add_argument("--run", dest="run_id", required=True, help="run id (e.g. sand032-l0-baseline)")
    score_p.add_argument("--serving-dir", default=None, help="default: reports/serving (nested SAND trees and legacy flat exports)")
    score_p.set_defaults(handler=_cmd_scorecard)

    rep = sub.add_parser(
        "report",
        help="campaign report tree under reports/campaigns/ (built from run logs)",
        parents=[leaf],
    )
    rep_sub = rep.add_subparsers(dest="report_cmd")
    rep_build = rep_sub.add_parser(
        "build",
        parents=[leaf],
        help="build one run's tree (--run) or a campaign's indexes (--campaign); --check fails on stale output",
    )
    rep_build.add_argument("--run", dest="run_id", default=None,
                           help="run id in the campaign grammar (rb1-r03-...); one of --run / --campaign")
    rep_build.add_argument("--campaign", default=None, help="campaign id (rb1): rebuild README + index.jsonl only")
    rep_build.add_argument("--iteration", default=None, help="only this iteration (1 or i01); default: every one")
    rep_build.add_argument("--check", action="store_true", help="write nothing; exit 1 when any output is stale")
    rep_build.add_argument("--runs-dir", default=None, help="read run stores here (default: data/runtime/runs)")
    rep_build.add_argument("--experiment-log", default=None, help="default: reports/experiment_log.jsonl")
    rep_build.add_argument("--served-log", action="append", default=[],
                           help="served-provider ledger (repeatable; default: each run store's served.jsonl,"
                                " data/runtime/<key>/served-*.jsonl and SANDBOX_SERVED_LOG; a call_id counts once)")
    rep_build.add_argument("--max-copy-bytes", type=_positive_int, default=None,
                           help="copy logs/traces up to this size; larger ones are referenced by sha256")
    rep_build.add_argument("--json", action="store_true")
    rep_build.set_defaults(handler=_cmd_report_build)
    rep.set_defaults(handler=_cmd_report_help)

    rb = sub.add_parser(
        "runbook",
        help="Operator runbooks (catalog → show / check / write)",
        parents=[leaf],
    )
    rb_sub = rb.add_subparsers(dest="runbook_cmd")
    rb_list = rb_sub.add_parser("list", parents=[leaf], help="list catalog ids")
    rb_list.add_argument("--family", choices=["baseline", "improved"], default=None)
    rb_list.add_argument("--json", action="store_true")
    rb_list.set_defaults(handler=_cmd_runbook_list)
    rb_show = rb_sub.add_parser("show", parents=[leaf], help="print one operator card")
    rb_show.add_argument("name", help="runbook id or alias (l4-qwen3-8b, awq-c8, granite…)")
    rb_show.add_argument("--shell", action="store_true", help="print the bash script only")
    rb_show.add_argument("--json", action="store_true")
    rb_show.set_defaults(handler=_cmd_runbook_show)
    rb_check = rb_sub.add_parser(
        "check",
        parents=[leaf],
        help="catalog vs live pins + generated docs freshness",
    )
    rb_check.add_argument("--json", action="store_true")
    rb_check.set_defaults(handler=_cmd_runbook_check)
    rb_write = rb_sub.add_parser(
        "write",
        parents=[leaf],
        help="regenerate docs/runbooks/ from the catalog",
    )
    rb_write.set_defaults(handler=_cmd_runbook_write)
    rb.set_defaults(handler=_cmd_runbook_help)

    prom = sub.add_parser("prompts", help="Pipeline-agent prompt surface (local + Langfuse)", parents=[leaf])
    prom_sub = prom.add_subparsers(dest="prompts_cmd")
    plug_list = prom_sub.add_parser("list", parents=[leaf], help="list every pipeline agent prompt (local + Langfuse)")
    plug_list.set_defaults(handler=_cmd_prompts_list)
    plug_show = prom_sub.add_parser("show", parents=[leaf], help="print one agent prompt or prompt version")
    plug_show.add_argument("name", help="agent name, or an eval-environment prompt version key (sorter_v3)")
    plug_show.add_argument("--variant", default=None, help="agent: local variant stem")
    plug_show.add_argument("--json", action="store_true")
    plug_show.add_argument("--diff", default=None, metavar="OTHER_KEY", help="version key: unified diff from <key> to OTHER_KEY")
    plug_show.add_argument("--memo", action="store_true", help="version key: memo + what changed, no text")
    plug_show.set_defaults(handler=_cmd_prompts_show)
    plug_lv = prom_sub.add_parser(
        "list-versions", parents=[leaf], help="every eval-environment prompt version (archived / frozen / mutation)"
    )
    plug_lv.add_argument("--role", default=None, help="only this role (e.g. sorter)")
    plug_lv.add_argument("--lineage", default=None, choices=["archived", "frozen", "mutation"])
    plug_lv.add_argument("--json", action="store_true")
    plug_lv.set_defaults(handler=_cmd_prompts_list_versions)
    prom.set_defaults(handler=_cmd_prompts_help)

    mp = sub.add_parser("metrics", help="serving metrics compare (local vs Modal vs API)", parents=[leaf])
    metrics_sub = mp.add_subparsers(dest="metrics_cmd")
    mcomp = metrics_sub.add_parser("compare", parents=[leaf], help="compare serving metrics across runs")
    mcomp.add_argument("--runs", default="", help="comma-separated run-ids")
    mcomp.add_argument("--log", action="store_true", help="read experiments from the log instead")
    mcomp.add_argument(
        "--fixture",
        action="store_true",
        help="offline Grant-style local/Modal/API cost-compare fixture (no GPU)",
    )
    mcomp.add_argument(
        "--sorter-vs-modernbert",
        action="store_true",
        help="compare LLM sorter vs ModernBERT (fixtures, or --runs sorter,modernbert)",
    )
    mcomp.add_argument("--json", action="store_true")
    mcomp.set_defaults(handler=_cmd_metrics_compare)
    mext = metrics_sub.add_parser(
        "extrapolate",
        parents=[leaf],
        help="extrapolate run cost/doc to full corpus / docs-per-day",
    )
    mext.add_argument("--run", dest="run_id", required=True, help="run-id with a lock + items")
    mext.add_argument(
        "--corpus-size",
        type=_positive_int,
        default=None,
        help="target N (default: FAMILY_CORPUS_SIZE=3302)",
    )
    mext.add_argument("--docs-per-day", type=_nonnegative_float, default=None)
    mext.add_argument("--docs-per-month", type=_nonnegative_float, default=None)
    mext.add_argument("--cold-start-seconds", type=_nonnegative_float, default=120.0)
    mext.add_argument("--scaledown-seconds", type=_nonnegative_float, default=120.0)
    mext.add_argument("--concurrency", type=_positive_int, default=4)
    mext.add_argument("--json", action="store_true")
    mext.set_defaults(handler=_cmd_metrics_extrapolate)
    mserv = metrics_sub.add_parser(
        "serving-record",
        parents=[leaf],
        help="write a serving export under the canonical reports/serving tree",
    )
    mserv.add_argument("--run", dest="run_id", required=True, help="run-id with lock + items")
    mserv.add_argument(
        "--wall-seconds",
        type=_positive_float,
        default=None,
        help="override wall clock when item timestamps are absent",
    )
    mserv.add_argument(
        "--out",
        default="",
        help="output path (default: canonical nested reports/serving path for this run)",
    )
    mserv.add_argument("--json", action="store_true", help="print the record to stdout")
    mserv.set_defaults(handler=_cmd_metrics_serving_record)
    mest = metrics_sub.add_parser(
        "estimate-suite",
        parents=[leaf],
        help="pre-flight GPU $/wall estimate from run YAML(s) (no Modal spend)",
    )
    mest.add_argument(
        "--configs",
        default="",
        help="comma-separated run YAML paths (default: five run-30-*-specialist.yaml)",
    )
    mest.add_argument(
        "--suite",
        default="",
        help="suite id/alias (track-a|track-b|full) — overrides default five; "
        "see config/runs/suites/",
    )
    mest.add_argument(
        "config_paths",
        nargs="*",
        help="optional run YAML paths (positional); overrides default suite when set",
    )
    mest.add_argument(
        "--sec-per-doc",
        type=_positive_float,
        default=None,
        help="override busy seconds/doc for every run (skips class defaults)",
    )
    mest.add_argument(
        "--gen-tok-per-s",
        type=_positive_float,
        default=None,
        help="derive sec/doc from assumed completion tokens ÷ gen rate",
    )
    mest.add_argument(
        "--gpu-usd-per-hour",
        type=_nonnegative_float,
        default=None,
        help="override L4 rate (default $0.80 or MODAL_GPU_USD_PER_HOUR)",
    )
    mest.add_argument("--cold-start-seconds", type=_nonnegative_float, default=120.0)
    mest.add_argument(
        "--scaledown-seconds",
        type=_nonnegative_float,
        default=None,
        help="suite teardown scaledown (default: max from YAMLs, usually 120 attended)",
    )
    mest.add_argument(
        "--inter-run-gap-seconds",
        type=_nonnegative_float,
        default=60.0,
        help="warm idle between classes (preflight) while app stays up",
    )
    mest.add_argument(
        "--corpus-size",
        type=_positive_int,
        default=None,
        help="also print linear extrapolation (default: FAMILY_CORPUS_SIZE)",
    )
    mest.add_argument(
        "--no-corpus",
        action="store_true",
        help="skip full-corpus extrapolation block",
    )
    mest.add_argument("--json", action="store_true")
    mest.set_defaults(handler=_cmd_metrics_estimate_suite)
    mp.set_defaults(handler=_cmd_metrics_help)

    mb = sub.add_parser(
        "modernbert",
        help="mailroom-ml ModernBERT feeder (path status + live eval)",
        parents=[leaf],
    )
    mb_sub = mb.add_subparsers(dest="modernbert_cmd")
    mb_status = mb_sub.add_parser("status", parents=[leaf], help="resolve MAILROOM_ML_SRC + checkpoint")
    mb_status.set_defaults(handler=_cmd_modernbert_status)
    mb_eval = mb_sub.add_parser("eval", parents=[leaf], help="run mailroom-ml eval_modernbert.py")
    mb_eval.add_argument("--sample", type=_positive_int, default=50)
    mb_eval.add_argument("--seed", type=int, default=42)
    mb_eval.add_argument(
        "--subset",
        default="test",
        choices=["test", "train", "all", "heldout-plus"],
        help="eval pool (test=323 held-out; all=finetune corpus for large "
        "samples; heldout-plus=1323 extended set, mailroom-ml "
        "training/build_heldout_plus.py)",
    )
    mb_eval.add_argument("--checkpoint", default=None, help="override MODERNBERT_MODEL_PATH")
    mb_eval.add_argument(
        "--append-log",
        action="store_true",
        help="append serving record to reports/experiment_log.jsonl",
    )
    mb_eval.add_argument("--json", action="store_true")
    mb_eval.set_defaults(handler=_cmd_modernbert_eval)
    mb.set_defaults(handler=_cmd_modernbert_help)

    mm = sub.add_parser(
        "modal-matrix",
        help="list/apply Modal+vLLM model/GPU rows from config/models.yaml",
        parents=[leaf],
    )
    mm_sub = mm.add_subparsers(dest="modal_matrix_cmd")
    mm_list = mm_sub.add_parser("list", parents=[leaf], help="catalog rows (default marked)")
    mm_list.add_argument("--json", action="store_true")
    mm_list.set_defaults(handler=_cmd_modal_matrix_list)
    mm_show = mm_sub.add_parser("show", parents=[leaf], help="one row + cutover hints")
    mm_show.add_argument("model", help="HF id (e.g. Qwen/Qwen3-8B or Qwen/Qwen3-8B-AWQ)")
    mm_show.add_argument("--gpu", default=None, help="override matrix GPU (e.g. A100-40GB:2)")
    mm_show.add_argument("--json", action="store_true")
    mm_show.set_defaults(handler=_cmd_modal_matrix_show)
    mm_env = mm_sub.add_parser(
        "env",
        parents=[leaf],
        help='print export lines for eval "$(sandbox modal-matrix env …)"',
    )
    mm_env.add_argument("model", nargs="?", default=None, help="HF id (default: Qwen/Qwen3.5-9B)")
    mm_env.add_argument("--gpu", default=None, help="override matrix GPU")
    mm_env.set_defaults(handler=_cmd_modal_matrix_env)
    mm.set_defaults(handler=_cmd_modal_matrix_help)

    from mailroom_sandbox.services import circleci, doctor, hf_cli, modal_cli, vllm_cli
    from mailroom_sandbox import experiments

    from mailroom_sandbox import snapshots

    snapshots.register(sub, leaf)
    circleci.register(sub, leaf)
    doctor.register(sub, leaf)
    modal_cli.register(sub, leaf)
    vllm_cli.register(sub, leaf)
    hf_cli.register(sub, leaf)
    experiments.register(sub, leaf)
    from mailroom_sandbox import splits_cli

    splits_cli.register(sub, leaf)
    from mailroom_sandbox import schemas_cli

    schemas_cli.register(sub, leaf)
    from mailroom_sandbox import rescore

    rescore.register(sub, leaf)
    from mailroom_sandbox import pain_points_report

    pain_points_report.register(sub, leaf)
    from mailroom_sandbox.autoresearch import cli as autoresearch_cli

    autoresearch_cli.register(sub, leaf)

    return parser


def _expanded_input_parser() -> argparse.ArgumentParser:
    """Flags only preflight, start, and resume read. Resume applies them with ``--config``."""
    parser = argparse.ArgumentParser(add_help=False)
    parser.add_argument(
        "--agent-knob",
        action="append",
        dest="agent_knobs",
        default=[],
        metavar="NAME.key=value",
        help=(
            "per-agent generation parameter for preflight, start, and resume --config "
            "(repeatable): max_input_chars, max_tokens, temperature, reasoning_effort, "
            "chunk_chars, overlap_chars, top_p, top_k, presence_penalty, length_retries. "
            "Wins over the YAML for that key and keeps a posture run's other budgets. "
            "Example: judge.max_input_chars=800000"
        ),
    )
    parser.add_argument(
        "--require-expanded-inputs",
        action="store_true",
        help=(
            "preflight and start fail unless every long-context reader has its expanded "
            "input length swapped on. Resume applies this only with --config. "
            "job.require_expanded_inputs in the run YAML does the same"
        ),
    )
    return parser


def _run_parser(sub, shared):
    common = argparse.ArgumentParser(add_help=False, parents=[shared])
    common.add_argument("--config", default=None)
    common.add_argument("--run-id", default=None)
    common.add_argument("--offline", action="store_true", help="skip network during preflight only; start/resume still execute the locked job")
    common.add_argument("--force", action="store_true")
    common.add_argument("--live", action="store_true")
    common.add_argument("--json", action="store_true")
    common.add_argument("--watch", action="store_true")
    common.add_argument("--initials", default=None, help="sign the reviewed settings to authorize Modal/OpenRouter spend (2–6 letters)")
    common.add_argument("--target", default=None, metavar="TARGET", help="level 2 of task specialist/pipeline: one specialist or document class (contract, merger_agreement, corporate_record, correspondence, insurance_claim)")
    common.add_argument("--agent-route", action="append", dest="agent_routes", default=[], metavar="NAME=PROVIDER:MODEL", help="per-agent transport, or NAME=@route.yaml for endpoint/GPU/vLLM settings")
    expanded = _expanded_input_parser()
    common.add_argument("--job-mode", dest="mode", choices=["endpoint", "modal"], default=None)
    common.add_argument("--max-items", type=_positive_int, default=None)
    common.add_argument(
        "--prompt-version",
        action="append",
        default=[],
        dest="prompt_versions",
        metavar="[ROLE=]KEY",
        help=(
            "Run with an eval-environment prompt version (archived _v0, frozen _v1 or any "
            "GEPA/manual mutation), role=key e.g. correspondence_specialist=correspondence_specialist_v3, "
            "or a bare key whose role is inferred (sorter_v3). Repeatable, one per role. Texts come "
            "from the dojo lineage only; an unknown key, a key/role mismatch or a role the pipeline "
            "lacks is an error. Default (no flag) is unchanged."
        ),
    )
    common.add_argument(
        "--suite",
        default=None,
        help="suite id/alias (track-a|track-b|full) for suite / benchmark-check",
    )
    common.add_argument(
        "--require-hermes",
        action="store_true",
        default=True,
        help="benchmark-check: require Hermes Modal profile (default on)",
    )
    common.add_argument(
        "--modal-profile",
        default=None,
        help="benchmark-check: required active Modal profile (e.g. exios66); overrides Hermes",
    )
    common.add_argument(
        "--allow-non-hermes",
        action="store_true",
        help="benchmark-check: skip Hermes profile requirement",
    )
    g = common.add_mutually_exclusive_group()
    g.add_argument("--mock", action="store_true", default=None)
    g.add_argument("--local", action="store_true", default=None)

    run = sub.add_parser("run", help="Spec-driven job lifecycle (DMR-027)", parents=[shared])
    run_sub = run.add_subparsers(dest="run_cmd")
    pre = run_sub.add_parser("preflight", parents=[common, expanded], help="validate a run config and print its lock report; no inference")
    pre.add_argument("--dry-run", action="store_true")
    pre.set_defaults(handler=_cmd_run_preflight)
    start = run_sub.add_parser(
        "start", parents=[common, expanded],
        help=("start a locked run (spend gates and initials apply); a pipeline run then opens the "
              "watcher and prints its stored results when it ends"),
    )
    start.add_argument("--dry-run", action="store_true")
    start.add_argument("--no-watch", action="store_true",
                       help="pipeline runs: do not open the watcher. An endpoint run runs in this terminal and prints its "
                            "results; a --job-mode modal run returns once submitted (follow it with "
                            "`sandbox run results RUN --wait`)")
    start.add_argument("--no-results", action="store_true",
                       help="pipeline runs: skip storing and printing the results when the run ends")
    start.set_defaults(handler=_cmd_run_start)
    results_p = run_sub.add_parser(
        "results", parents=[common],
        help="store, interpret and print a run's results (results.json/.md in the run, report tree refreshed)",
    )
    results_p.add_argument("run", nargs="?", default=None, help="run ID (same as --run-id)")
    results_p.add_argument("--wait", action="store_true", help="wait for the run to end first")
    results_p.add_argument("--no-report", action="store_true", help="do not refresh the campaign report tree")
    results_p.set_defaults(handler=_cmd_run_results)
    exec_p = run_sub.add_parser("_exec", parents=[common], help=argparse.SUPPRESS)
    exec_p._sandbox_hidden = True  # the detached half of `run start`; not an operator command
    exec_p.add_argument("--no-results", action="store_true")
    exec_p.set_defaults(handler=_cmd_run_exec)
    status = run_sub.add_parser("status", parents=[common], help="progress, errors and spend for a run")
    status.set_defaults(handler=_cmd_run_status)
    routing_p = run_sub.add_parser(
        "routing", parents=[common],
        help="routing audit of a finished run: escalation fire rates, retry yield, escalation cost, threshold evidence",
    )
    routing_p.add_argument("--quality-target", type=float, default=0.7,
                           help="score a skipped-judge document must reach (judge_band_high suggestions)")
    routing_p.set_defaults(handler=_cmd_run_routing)
    gate_p = run_sub.add_parser(
        "gate", parents=[common],
        help="production slice gate of a finished run: bars verdict, cause buckets, audit trail; writes gate.json/gate.md (offline)",
    )
    gate_p.add_argument("--prev-run-id", default=None,
                        help="earlier run: the same documents get the paired re-run check (not worse), a nested smaller slice the step-up verdict on the new documents only")
    gate_p.add_argument("--bars", default=None, help="bars YAML (default config/production/bars.yaml)")
    gate_p.add_argument("--thresholds", action="store_true",
                        help="add the offline judge-threshold evidence table (an upper bound)")
    gate_p.set_defaults(handler=_cmd_run_gate)
    resume = run_sub.add_parser("resume", parents=[common, expanded], help="continue an interrupted run from its checkpoint")
    resume.set_defaults(handler=_cmd_run_resume)
    cancel = run_sub.add_parser("cancel", parents=[common], help="request cancellation of a running job")
    cancel.set_defaults(handler=_cmd_run_cancel)
    runlist = run_sub.add_parser("list", parents=[common], help="list local run stores and their states")
    runlist.set_defaults(handler=_cmd_run_list)
    bcheck = run_sub.add_parser(
        "benchmark-check",
        parents=[common],
        help="loud Modal L4 Qwen reproducibility gate (Hermes profile, pins)",
    )
    bcheck.set_defaults(handler=_cmd_run_benchmark_check)
    denv = run_sub.add_parser(
        "deploy-env",
        parents=[common],
        help="print the MODAL_VLLM_* exports a run YAML implies (SAND-032)",
    )
    denv.set_defaults(handler=_cmd_run_deploy_env)
    scrape_p = run_sub.add_parser(
        "scrape-metrics",
        parents=[common],
        help="sample vLLM /metrics per replica into the run dir (SAND-032)",
    )
    scrape_p.add_argument(
        "--label",
        choices=["before", "after", "mid"],
        required=True,
        help=(
            "before|after bracket the run (they fire at its drained edges, where the KV "
            "gauge is 0 by construction); mid is a point sample taken WHILE the run is "
            "working — the only label that can see KV/queue pressure"
        ),
    )
    scrape_p.set_defaults(handler=_cmd_run_scrape_metrics)
    card_p = run_sub.add_parser(
        "card",
        parents=[common],
        help=(
            "score & cost card: --config (one run) or --runbook "
            "grid-1l4|grid-2l4|sand42-<cell>|sand42|sand42-noise-floor"
        ),
    )
    card_p.add_argument(
        "--runbook",
        default=None,
        choices=[
            "grid-1l4",
            "grid-2l4",
            "sand42-1l4-c8",
            "sand42-1l4-c16",
            "sand42-2l4-c8",
            "sand42-2l4-c16",
            "sand42-2l4-c32",
            "sand42",
            "sand42-noise-floor",
        ],
        help=(
            "grid-1l4|grid-2l4: the finalized L4x1 / L4x2 suite card. "
            "sand42-<cell>: one SAND-042 condition card. "
            "sand42: all five conditions + comparison + master cost card + master report. "
            "sand42-noise-floor: the noise-floor memo."
        ),
    )
    card_p.add_argument(
        "--master",
        action="store_true",
        help="write reports/SAND-37/SAND-37-MASTER-SCORE-COST-CARD.md (two-page executive) + SAND-37-MASTER-APPENDIX.md across SAND-37 / SAND-39 / SAND-40 postures",
    )
    card_p.add_argument(
        "--gate",
        action="store_true",
        help="SAND-040 chunked cell: exit 1 unless every document is ok and every expected chunk reached vLLM",
    )
    card_p.add_argument(
        "--record-metered",
        nargs=3,
        metavar=("STUDY", "METERED_USD", "BILLED_USD"),
        default=None,
        help="record a study's session Modal spend (teardown spend check) for the master card, e.g. SAND-39 0.62 0.00",
    )
    card_p.set_defaults(handler=_cmd_run_card)
    export_bt = run_sub.add_parser(
        "export-bt",
        parents=[common],
        help="write offline Braintrust-Experiment-shaped rows (gitignored; SAND-032)",
    )
    export_bt.set_defaults(handler=_cmd_run_export_bt)
    dispose_p = run_sub.add_parser(
        "dispose",
        parents=[common],
        help="delete a run's offline BT rows once its report is tracked in git",
    )
    dispose_p.add_argument("--report", required=True)
    dispose_p.set_defaults(handler=_cmd_run_dispose)
    suite_p = run_sub.add_parser(
        "suite",
        parents=[common],
        help="two-operator / full specialist suite runbook (DMR-077)",
    )
    suite_p.add_argument("--dry-run", action="store_true")
    suite_p.add_argument(
        "--list",
        action="store_true",
        help="list suite ids under config/runs/suites/",
    )
    suite_p.add_argument(
        "--check",
        action="store_true",
        help="run benchmark-check on every config in the suite",
    )
    suite_p.add_argument(
        "--print-loop",
        action="store_true",
        help="print bash preflight+start loop only",
    )
    suite_p.add_argument(
        "--execute",
        action="store_true",
        help="chain preflight+start --watch for each config (no teardown unless --teardown)",
    )
    suite_p.add_argument(
        "--teardown",
        action="store_true",
        help="with --execute: stop and verify every distinct Modal app referenced by the suite's "
             "effective non-mock configs, including --local overrides (deploy/teardown_vllm.sh) "
             "when the chain ends: finished, failed or interrupted (Ctrl+C), so no container "
             "idles out its scaledown window or a min_containers floor. A killed process "
             "(SIGKILL) cannot clean up; run the script by hand then. Ignored with --mock, "
             "--offline or --dry-run. Use only when no other run shares any targeted app",
    )
    suite_p.set_defaults(handler=_cmd_run_suite)
    run.set_defaults(handler=_cmd_run_help)
    return common


def _suite_teardown(suite: Any, *, local: bool = False) -> int:
    """Stop and verify every Modal app the suite's configs serve from (deploy/teardown_vllm.sh)."""
    from mailroom_sandbox.job.spec import load_run_spec
    from mailroom_sandbox.paths import repo_root

    apps = sorted({spec.engine.modal.app for spec in map(load_run_spec, suite.configs)
                   if spec.engine.modal is not None and (local or not spec.job.mock)})
    if not apps:
        print("no live Modal apps targeted; no teardown performed")
    rc = 0
    for app in apps:
        proc = subprocess.run(["bash", str(repo_root() / "deploy" / "teardown_vllm.sh"), app],
                              cwd=repo_root(), check=False)
        if proc.returncode != 0:
            print(f"error: teardown of {app} failed (rc={proc.returncode}); stop it by hand",
                  file=sys.stderr)
            rc = proc.returncode
    return rc


def _agent_models(args: argparse.Namespace) -> dict[str, str]:
    from mailroom_sandbox.overlay import parse_agent_models

    try:
        models = parse_agent_models(getattr(args, "agent_models", None) or [])
        if models:
            from mailroom_sandbox.agent_routes import known_agents

            unknown = set(models) - known_agents()
            if unknown:
                raise ValueError(f"unknown or retired agents in --agent-model: {sorted(unknown)}")
        return models
    except ValueError as exc:
        raise CLIUsageError(str(exc)) from exc


def _print(obj: object) -> None:
    if isinstance(obj, (dict, list)):
        print(redact_urls(json.dumps(obj, indent=2, default=str)))
    else:
        print(redact_urls(str(obj)))


def _cmd_up(args: argparse.Namespace) -> int:
    """Start the compose stack for the profile, or for the explicit ``--compose-profile`` list.

    On ``modal-vllm`` compose only brings up Langfuse (the GPU endpoint lives on Modal), and the command says so.
    """
    from mailroom_sandbox.compose import default_profiles_for, run_compose
    from mailroom_sandbox.services.beacon import service_job

    profiles = args.compose_profiles or default_profiles_for(args.profile)
    if not args.compose_profiles and args.profile == "openrouter":
        print("openrouter: compose starts Langfuse only — configure OPENROUTER_API_KEY for live calls")
    if not args.compose_profiles and args.profile == "modal-vllm":
        # Compose has no GPU service for the Modal profile: Langfuse comes up,
        # the endpoint does not. Say so instead of leaving the operator to infer it.
        print(
            "modal-vllm: compose starts Langfuse only — deploy the GPU endpoint with "
            "`sandbox runbook show serve`"
        )
    extra = ["up", "-d"] if args.detach else ["up"]
    with service_job("up", title="compose up · " + ", ".join(profiles)) as job:
        job.update(phase="STARTING")
        run_compose(profiles, *extra)
    return 0


def _cmd_down(args: argparse.Namespace) -> int:
    from mailroom_sandbox.compose import default_profiles_for, run_compose

    profiles = args.compose_profiles or default_profiles_for(args.profile)
    run_compose(profiles, "down")
    return 0


def _cmd_health(args: argparse.Namespace) -> int:
    """Probe the provider, Langfuse and Phoenix and print the JSON report.

    The exit code is 0 only when the provider endpoint is healthy; Langfuse and Phoenix are reported but never change it. A deploy hint goes to stderr when ``modal-vllm`` has no endpoint to probe.
    """
    from mailroom_sandbox.health import health_check, missing_modal_endpoint, probe_models
    from mailroom_sandbox.overlay import load_profile as _lp
    from mailroom_sandbox.runtime import load_env_file

    # `.env` may carry VLLM_BASE_URL/VLLM_API_KEY for a deployed Modal endpoint
    # — without it the probe reports on localhost (DMR-048).
    load_env_file()
    profile = _lp(args.profile)
    if missing_modal_endpoint(profile):
        # Loud, actionable hint instead of a silent localhost:8000 probe: the
        # Modal profile was explicitly selected, and its base URL only exists after a
        # deploy. health_check reports the same condition as a hard failure.
        print(
            "hint: modal-vllm has no VLLM_BASE_URL — after `modal deploy`, export the "
            "printed URL plus /v1 (see `sandbox runbook show serve`)",
            file=sys.stderr,
        )
    result = health_check(args.profile)
    host = (
        os.environ.get("LANGFUSE_HOST")
        or os.environ.get("LANGFUSE_BASE_URL")
        or "http://localhost:3000"
    )
    langfuse = probe_models(
        {
            "name": "langfuse",
            "base_url": host,
            "health": {"models_url": f"{host.rstrip('/')}/api/public/health"},
        },
        expect_json=False,
    )
    result["langfuse"] = langfuse.as_dict()
    phoenix = probe_models(
        {
            "name": "phoenix",
            "base_url": os.environ.get("PHOENIX_ENDPOINT", "http://localhost:6006/v1/traces").rsplit("/v1", 1)[0],
            # hub#56: derive the healthz URL from the resolved Phoenix base —
            # the old hardcoded localhost:6006/healthz probed the wrong server
            # whenever PHOENIX_ENDPOINT pointed at a remote Phoenix.
            "health": {"models_url": (os.environ.get("PHOENIX_ENDPOINT", "http://localhost:6006/v1/traces").rsplit("/v1", 1)[0]) + "/healthz"},
        },
        expect_json=False,
    )
    result["phoenix"] = phoenix.as_dict()
    _print(result)
    return 0 if result.get("ok") else 1


def _cmd_pull_models(args: argparse.Namespace) -> int:
    from mailroom_sandbox.compose import pull_ollama_models
    from mailroom_sandbox.overlay import serving_family
    from mailroom_sandbox.services.beacon import service_job

    profile = load_profile(args.profile)
    models = list(args.models) or list(profile.get("pull_models") or [])
    family = serving_family(profile)
    if family == "vllm":
        # vLLM weights live in the HF cache — `ollama pull` would be wrong.
        # Modal: pre-warm the HF Volume; local compose: first serve downloads.
        name = str(profile.get("name") or "")
        model = models[0] if models else str(profile.get("default_model") or "Qwen/Qwen3.5-9B")
        if "modal" in name:
            print(
                "vLLM profile is Modal-backed — weights are cached on the Modal Volume.\n"
                f"Pre-warm:  MODAL_VLLM_MODEL={model} modal run deploy/modal_vllm.py::download_model\n"
                "(requires the [deploy] extra + `modal token new`; run from the package root)"
            )
        else:
            print(
                "vLLM profile serves weights from the HF cache — no pull step.\n"
                f"First boot downloads {model} into the compose hf_cache volume; "
                "pre-warm with `docker compose --profile vllm up vllm`."
            )
        return 0
    with service_job("pull-models", title="pull models · " + ", ".join(models)) as job:
        job.update(phase="DOWNLOADING")
        rc = pull_ollama_models(models)
        job.finish("failed" if rc else "done", metrics={"returncode": rc})
        return rc


def _cmd_fetch_deps(args: argparse.Namespace) -> int:
    """Refresh the TRACKED vendor snapshots (DMR-057/DMR-070).

    The family code ships in-repo (DMR-057), so a fresh checkout needs no
    network. When present, the Digital-Mailroom monorepo workspace packages
    are mirrored into vendor, carrying both content updates and deletions.
    Otherwise, refresh uses reviewed standalone refs frozen to the
    SHAs in _VENDOR_PINS. A moved-ref check rejects a SHA mismatch before
    any tracked vendor files are replaced.
    """
    print(
        "vendor trees are tracked snapshots (self-contained); fetch-deps "
        "refreshes them — workspace mirror first (offline, carries "
        "deletions), otherwise reviewed standalone refs frozen to SHAs; "
        "moved refs are rejected before tracked vendor files are replaced"
    )
    rc = 0
    for name, pin, url, sha in _VENDOR_PINS:
        ws = _monorepo_workspace_pkg(name)
        if ws is not None:
            refresh_rc = _refresh_vendor_from_workspace(name, ws)
            rc = rc or refresh_rc
        else:
            print(
                f"== {name}: no monorepo workspace detected — falling back to the "
                f"reviewed standalone source refresh ({pin}" + (f" @ sha {sha[:12]})" if sha else ")") +
                "; moved refs fail the SHA check before tracked vendor files "
                "are replaced",
                file=sys.stderr,
            )
            refresh_rc = _refresh_vendor(name, pin, url, sha)
            rc = rc or refresh_rc
    if getattr(args, "visualizer", False):
        visualizer_rc = _refresh_visualizer(*_VISUALIZER_PIN)
        rc = rc or visualizer_rc
    return rc


# Reviewed standalone refs frozen to exact source SHAs. Mirror monorepo
# workspace packages when available, after importing those reviewed revisions.
# The fallback rejects moved refs before replacing any tracked vendor file.
# llm-mailroom: main at 8cebcd8 (llm-mailroom #287, the v0.30.0 release line squashed into main; package 0.9.3)
# until the next llm-mailroom release tag is cut; untagged, so its ref is its exact commit.
# llm-dojo-scoring: main at 7d69bbd (llm-dojo-scoring #185, the pain-point composites, on top of the
# #181 0.30.2 scoring fixes; package 0.30.1; untagged, so its ref is its exact commit). llm-mailroom
# 8cebcd8 still declares Dojo 025400f; the sandbox scores with the newer Dojo.
_VENDOR_PINS: tuple[tuple[str, str, str, str | None], ...] = (
    ("llm-mailroom", "8cebcd86521755a8b77502f7c1e22609ef19ae21",
     "https://github.com/Exios66/llm-mailroom.git", "8cebcd86521755a8b77502f7c1e22609ef19ae21"),
    ("llm-dojo-scoring", "7d69bbda9d1f2bfee1e3d78b5bca0a97dcb8df1e",
     "https://github.com/Exios66/llm-dojo-scoring.git", "7d69bbda9d1f2bfee1e3d78b5bca0a97dcb8df1e"),
)


# Optional visualizer source is frozen independently of the two managed
# runtime snapshots. Update only after reviewing its committed source.
_VISUALIZER_PIN: tuple[str, str, str] = (
    "cab7a41636b8092b434ffe9e478a8ebfd05d4ca3",
    "https://github.com/Exios66/The-Mailroom.git",
    "cab7a41636b8092b434ffe9e478a8ebfd05d4ca3",
)


def _monorepo_workspace_pkg(name: str):
    """Locate the monorepo workspace package for a vendored family member.

    Returns the package dir to mirror (llm-mailroom: its ``src/``;
    llm-dojo-scoring: its root-level ``llm_dojo_scoring/`` package dir), or
    ``None`` when the sandbox checkout is standalone (no monorepo sibling).
    """
    mono = repo_root().parents[1]  # packages/<sandbox> -> monorepo root
    pkg = mono / "packages" / name
    if (pkg / "llm_dojo_scoring").is_dir():
        return pkg / "llm_dojo_scoring"
    if (pkg / "src").is_dir():
        return pkg / "src"
    return None


# Mirror exclusions — keep in sync with scripts/sync_vendor.py (monorepo)
# and tests/test_vendor_drift.py.
_VENDOR_EXCLUDE_NAMES = {"__pycache__"}
_VENDOR_EXCLUDE_SUFFIXES = {".pyc"}
_VENDOR_EXCLUDE_REL_PREFIXES = {"legalbench/reports"}
_VENDOR_EXCLUDE_TOP_LEVEL_DIRS = {"tests", "test"}


def _vendor_rel_excluded(rel: Path) -> bool:
    if any(part in _VENDOR_EXCLUDE_NAMES for part in rel.parts):
        return True
    if rel.parts and rel.parts[0] in _VENDOR_EXCLUDE_TOP_LEVEL_DIRS:
        return True
    if any(part.endswith(".egg-info") for part in rel.parts):
        return True
    if rel.suffix in _VENDOR_EXCLUDE_SUFFIXES:
        return True
    if any(rel == Path(p) or Path(p) in rel.parents for p in _VENDOR_EXCLUDE_REL_PREFIXES):
        return True
    return False


def _install_vendor_tree(staged: Path, dest: Path, refresh_root: Path, name: str) -> bool:
    """Promote a staged tree during a quiescent maintenance window.

    The two renames leave a brief gap at dest; running imports are not
    synchronized. All sandbox processes using these trees must be stopped.
    Recovery bytes survive a failed rollback; this is failure safety, not
    an atomic source switch for live readers.
    """
    import shutil
    import tempfile

    dest.parent.mkdir(parents=True, exist_ok=True)
    recovery = None
    if dest.exists():
        recovery = Path(tempfile.mkdtemp(prefix=f"{name}-recovery-", dir=refresh_root))
        backup = recovery / "src"
        dest.rename(backup)
    try:
        staged.rename(dest)
    except OSError as install_error:
        if recovery is not None:
            try:
                backup.rename(dest)
            except OSError as restore_error:
                print(
                    f"!! install failed ({install_error}); rollback failed "
                    f"({restore_error}). Original snapshot preserved at {backup}",
                    file=sys.stderr,
                )
                return False
            recovery.rmdir()
        raise
    if recovery is not None:
        shutil.rmtree(recovery)
    return True


def _refresh_vendor_from_workspace(name: str, ws_root: Path) -> int:
    """Stage an exact workspace mirror before replacing any tracked vendor bytes."""
    import shutil
    import tempfile

    dest_root = vendor_dir() / name / "src"
    if ws_root.name != "src":
        dest_root = dest_root / ws_root.name
    refresh_root = vendor_dir() / ".refresh"
    try:
        refresh_root.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(prefix=f"{name}-workspace-", dir=refresh_root) as tmp:
            staged = Path(tmp) / "src"
            staged.mkdir()
            wanted: set[str] = set()
            for path in sorted(ws_root.rglob("*")):
                if not path.is_file():
                    continue
                rel = path.relative_to(ws_root)
                if _vendor_rel_excluded(rel):
                    continue
                target = staged / rel
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(path, target)
                wanted.add(str(rel))
            if not wanted:
                print(
                    f"!! workspace package for {name} resolved to {ws_root} but contains no "
                    "mirrorable files — tracked vendor tree left untouched",
                    file=sys.stderr,
                )
                return 1
            removed = sum(1 for p in dest_root.rglob("*")
                          if p.is_file() and str(p.relative_to(dest_root)) not in wanted)
            if not _install_vendor_tree(staged, dest_root, refresh_root, name):
                return 1
        print(
            f"== mirrored vendor/{name} from the monorepo workspace "
            f"({ws_root}) — {len(wanted)} file(s), {removed} deleted; commit the diff"
        )
        return 0
    except OSError as exc:
        print(f"!! workspace refresh {name} failed: {exc}", file=sys.stderr)
        return 1


def _package_src_dir(clone_root: Path) -> Path | None:
    """Locate the package dir in a vendored-family clone (DMR-058).

    llm-mailroom keeps ``src/``; llm-dojo-scoring ships the package at the
    repo root (``llm_dojo_scoring/``) and the snapshot normalizes it under
    ``src/``. Returns None when the layout is unrecognized — the caller must
    NOT touch the tracked tree in that case.
    """
    for candidate in ("src", "llm_dojo_scoring", "llm_mailroom"):
        p = clone_root / candidate
        if p.is_dir():
            return p
    return None


def _fetch_reviewed_checkout(work: Path, pin: str, url: str, sha: str | None) -> str | None:
    """Fetch a ref or full commit and verify its peeled commit BEFORE checkout.

    An annotated tag names a tag object; compare its commit, not that object.
    A full commit ref remains usable after main advances. Mutable refs still
    fail closed if moved. LFS pointers remain pointers during this source-only
    refresh; fetching a visualizer never downloads its large assets.
    """
    if not sha or len(sha) != 40 or any(c not in "0123456789abcdef" for c in sha):
        print(f"!! {pin}: an exact reviewed 40-character commit SHA is required", file=sys.stderr)
        return None
    env = dict(os.environ, GIT_LFS_SKIP_SMUDGE="1")
    reviewed_ref = "refs/vendor/reviewed"
    commands = (
        ["git", "init", "--quiet", str(work)],
        ["git", "-C", str(work), "fetch", "--quiet", "--no-tags", "--depth", "1",
         "--no-write-fetch-head", url, f"{pin}:{reviewed_ref}"],
    )
    for command in commands:
        result = subprocess.run(command, capture_output=True, text=True, check=False, env=env)
        if result.returncode:
            print(f"!! could not fetch {pin} from {url}: {result.stderr.strip()}", file=sys.stderr)
            return None
    resolved = subprocess.run(
        ["git", "-C", str(work), "rev-parse", "--verify", f"{reviewed_ref}^{{commit}}"],
        capture_output=True, text=True, check=False, env=env,
    )
    head = resolved.stdout.strip() if resolved.returncode == 0 else "unknown"
    if head != sha:
        print(
            f"!! pin mismatch: {pin} resolved to commit {head[:12]} but the "
            f"reviewed snapshot is frozen at {sha[:12]} — tracked files left untouched. "
            "Review and update the source pin first.", file=sys.stderr,
        )
        return None
    checkout = subprocess.run(
        ["git", "-c", "filter.lfs.required=false", "-c", "filter.lfs.process=",
         "-c", "filter.lfs.smudge=", "-C", str(work), "checkout", "--quiet", "--detach", reviewed_ref],
        capture_output=True, text=True, check=False, env=env,
    )
    if checkout.returncode:
        print(f"!! checkout {pin} failed: {checkout.stderr.strip()}", file=sys.stderr)
        return None
    return head


def _refresh_vendor(name: str, pin: str, url: str, sha: str | None = None) -> int:
    import shutil
    import tempfile

    refresh_root = vendor_dir() / ".refresh"
    try:
        refresh_root.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(prefix=f"{name}-", dir=refresh_root) as tmp:
            work = Path(tmp) / "checkout"
            head = _fetch_reviewed_checkout(work, pin, url, sha)
            if head is None:
                return 1
            package_src = _package_src_dir(work)
            if package_src is None:
                print(f"!! unexpected layout in {name}@{pin} — vendor/{name} left untouched", file=sys.stderr)
                return 1
            # Build the complete normalized replacement before moving existing
            # tracked bytes. The same predicate governs workspace and Git copies.
            staged = Path(tmp) / "src"
            staged_package = staged if package_src.name == "src" else staged / package_src.name

            def ignore(directory, names):
                return [entry for entry in names
                        if _vendor_rel_excluded((Path(directory) / entry).relative_to(package_src))]

            shutil.copytree(package_src, staged_package, ignore=ignore)
            if not any(path.is_file() for path in staged_package.rglob("*")):
                print(
                    f"!! {name}@{pin} produced no mirrorable files — tracked snapshot left untouched",
                    file=sys.stderr,
                )
                return 1
            dest = vendor_dir() / name / "src"
            if not _install_vendor_tree(staged, dest, refresh_root, name):
                return 1
        print(f"== refreshed vendor/{name} @ {pin} (commit {head[:12]}) — commit the diff")
        return 0
    except OSError as exc:
        print(f"!! refresh {name}@{pin} failed: {exc}", file=sys.stderr)
        return 1


def _visualizer_clean_head(dest: Path, *, announce: bool = True) -> str | None:
    """HEAD when the checkout is clean. None leaves a dirty checkout untouched."""
    status = subprocess.run(
        ["git", "--no-optional-locks", "-c", "filter.lfs.required=false",
         "-c", "filter.lfs.process=", "-c", "filter.lfs.clean=", "-C", str(dest),
         "status", "--porcelain=v1", "--untracked-files=all", "--ignored"],
        capture_output=True, text=True, check=False,
    )
    current = subprocess.run(
        ["git", "-C", str(dest), "rev-parse", "--verify", "HEAD^{commit}"],
        capture_output=True, text=True, check=False,
    )
    if status.returncode or status.stdout or current.returncode:
        if announce:
            print("!! visualizer has local files; left untouched", file=sys.stderr)
        return None
    return current.stdout.strip()


def _visualizer_still_replaceable(dest: Path, existing_head: str | None) -> bool:
    """The tree is still the clean snapshot observed before the fetch.

    The fetch is slow enough for edits, a new commit, or a newly created
    checkout to land. Those must not be moved into recovery and deleted.
    """
    if existing_head is None:
        return False
    return _visualizer_clean_head(dest, announce=False) == existing_head


def _visualizer_existing_head(dest: Path, sha: str) -> tuple[int | None, str | None]:
    """``(stop code, HEAD)``. A stop code means the checkout was left untouched."""
    if not dest.exists() and not dest.is_symlink():
        return None, None
    if dest.is_symlink() or not (dest / ".git").exists():
        print(f"!! visualizer path already exists; left untouched: {dest}", file=sys.stderr)
        return 1, None
    existing_head = _visualizer_clean_head(dest)
    if existing_head is None:
        return 1, None
    marker = dest / ".git" / "mailroom-reviewed-head"
    try:
        reviewed_head = marker.read_text(encoding="utf-8").strip()
    except OSError:
        reviewed_head = None
    if existing_head != sha and reviewed_head != existing_head:
        print("!! visualizer HEAD is not a previously reviewed snapshot; left untouched", file=sys.stderr)
        return 1, None
    return None, existing_head


def _restore_visualizer(backup: Path, dest: Path, recovery: Path) -> int:
    """Put a moved checkout back. The recovery copy stays if the restore fails."""
    import shutil

    try:
        backup.rename(dest)
    except OSError as restore_error:
        print(
            "!! visualizer changed during refresh; original snapshot preserved "
            f"at {backup} ({restore_error})",
            file=sys.stderr,
        )
        return 1
    shutil.rmtree(recovery)
    print("!! visualizer changed during refresh; left untouched", file=sys.stderr)
    return 1


def _restore_installed_visualizer(backup: Path, dest: Path, recovery: Path) -> int:
    """The aside copy changed after install. Put it back and drop the new tree."""
    installed = recovery / "installed"
    try:
        dest.rename(installed)
    except OSError as hold_error:
        print(
            "!! visualizer changed during refresh; original snapshot preserved "
            f"at {backup} ({hold_error})",
            file=sys.stderr,
        )
        return 1
    return _restore_visualizer(backup, dest, recovery)


def _commit_visualizer_install(backup: Path, dest: Path, recovery: Path, existing_head: str) -> int | None:
    """Retain the aside copy: an editor can still write through an open descriptor after this check."""
    if not _visualizer_still_replaceable(backup, existing_head):
        return _restore_installed_visualizer(backup, dest, recovery)
    print(f"== previous visualizer retained at {backup}; inspect and remove only after all old writers close",
          file=sys.stderr)
    return None


def _replace_clean_visualizer(dest: Path, work: Path, existing_head: str, refresh_root: Path) -> int | None:
    """Install ``work`` over a clean reviewed checkout. None means it is in place.

    The live tree is moved aside and checked again. An edit that lands after the
    fetch, including one that lands after the first clean check, is put back.
    The aside copy is checked once more and retained for late writes through
    already-open file descriptors. Cleanup is an explicit operator action.
    """
    import shutil
    import tempfile

    if not _visualizer_still_replaceable(dest, existing_head):
        print("!! visualizer changed during refresh; left untouched", file=sys.stderr)
        return 1
    recovery = Path(tempfile.mkdtemp(prefix="visualizer-recovery-", dir=refresh_root))
    backup = recovery / "The-Mailroom"
    dest.rename(backup)
    if not _visualizer_still_replaceable(backup, existing_head):
        return _restore_visualizer(backup, dest, recovery)
    try:
        work.rename(dest)
    except OSError as install_error:
        try:
            backup.rename(dest)
        except OSError as restore_error:
            print(
                f"!! visualizer install failed ({install_error}); rollback failed "
                f"({restore_error}). Original snapshot preserved at {backup}",
                file=sys.stderr,
            )
            return 1
        shutil.rmtree(recovery)
        raise
    return _commit_visualizer_install(backup, dest, recovery, existing_head)


def _refresh_visualizer(pin: str, url: str, sha: str) -> int:
    """Retrieve the reviewed visualizer without discarding local work.

    Dirty or divergent checkouts are preserved, including edits that land while
    the reviewed snapshot is fetched, after that check, or after the moved
    checkout is judged clean. A clean checkout whose
    HEAD matches the reviewed-head marker written by an earlier refresh is an
    older reviewed snapshot and is replaced atomically; local commits and
    unrelated HEADs are never reset.
    """
    import tempfile

    dest = vendor_dir() / "The-Mailroom"
    stopped, existing_head = _visualizer_existing_head(dest, sha)
    if stopped:
        return stopped
    refresh_root = vendor_dir() / ".refresh"
    try:
        refresh_root.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(prefix="visualizer-", dir=refresh_root) as tmp:
            work = Path(tmp) / "checkout"
            if _fetch_reviewed_checkout(work, pin, url, sha) is None:
                return 1
            if not dest.exists():
                work.rename(dest)
            elif existing_head != sha:
                replaced = _replace_clean_visualizer(dest, work, existing_head or "", refresh_root)
                if replaced:
                    return replaced
            marker = dest / ".git" / "mailroom-reviewed-head"
            try:
                marker.write_text(f"{sha}\n", encoding="utf-8")
            except OSError as marker_error:
                print(
                    f"!! visualizer updated but could not record the reviewed HEAD: {marker_error}",
                    file=sys.stderr,
                )
        print(f"== visualizer pinned @ {sha[:12]}")
        return 0
    except OSError as exc:
        print(f"!! visualizer refresh failed: {exc}", file=sys.stderr)
        return 1


def _cmd_cutover(args: argparse.Namespace) -> int:
    activation = activate(
        args.profile,
        model=args.model,
        prompt_variant=args.prompt,
        agent_models=_agent_models(args),
    )
    print(f"profile={activation.profile_name} taxonomy={activation.taxonomy_path}")
    print(f"{'Agent':<35} {'Provider':<15} {'Model'}")
    print("-" * 80)
    for name, provider, model in activation.assignments:
        print(f"{name:<35} {provider:<15} {model}")
    return 0


def _cmd_agents_list(args: argparse.Namespace) -> int:
    from mailroom_sandbox.eval.agents import RETIRED_AGENTS, SPECS
    from mailroom_sandbox.overlay import agent_roster, load_yaml

    activation = activate(
        args.profile,
        model=args.model,
        prompt_variant=args.prompt,
        agent_models=_agent_models(args),
    )
    roster = agent_roster(load_yaml(activation.taxonomy_path))
    evals = sorted(SPECS)
    _print(
        {
            "profile": activation.profile_name,
            "agents": roster,
            "eval_tasks": evals,
            "retired": list(RETIRED_AGENTS),
        }
    )
    return 0


def _cmd_subagents_packages(args: argparse.Namespace) -> int:
    from mailroom_sandbox.subagents import list_packages
    from mailroom_sandbox.subagents.family import load_family_document

    doc = load_family_document()
    payload = {"packages": doc.get("packages") or {}}
    if getattr(args, "json", False):
        _print(payload)
    else:
        for name in list_packages():
            role = (payload["packages"].get(name) or {}).get("role") or ""
            print(f"{name:28} {role}")
    return 0


def _cmd_subagents_list(args: argparse.Namespace) -> int:
    from mailroom_sandbox.subagents import load_roster

    package = getattr(args, "package", None)
    rows = []
    for entry in load_roster(package=package):
        rows.append(
            {
                "id": entry.id,
                "title": entry.title,
                "tags": list(entry.tags),
                "harnesses": list(entry.harnesses),
                "home_package": entry.home_package,
                "family_source": entry.family_source,
                "opencode": str(entry.opencode_path()),
                "cursor": str(entry.cursor_path()),
            }
        )
    if getattr(args, "json", False):
        _print({"subagents": rows})
    else:
        for row in rows:
            tags = ",".join(row["tags"]) or "-"
            print(f"{row['id']:24} {row['title']:32} [{tags}]")
    return 0


def _cmd_subagents_show(args: argparse.Namespace) -> int:
    from mailroom_sandbox.subagents.parse_opencode import parse_opencode_markdown
    from mailroom_sandbox.subagents.roster import get_subagent

    entry = get_subagent(args.id, package=getattr(args, "package", None))
    if entry is None:
        print(f"unknown subagent: {args.id}", file=sys.stderr)
        return 1
    doc = parse_opencode_markdown(entry.opencode_path().read_text(encoding="utf-8"))
    payload = {
        "id": entry.id,
        "title": entry.title,
        "tags": list(entry.tags),
        "harnesses": list(entry.harnesses),
        "home_package": entry.home_package,
        "family_source": entry.family_source,
        "cursor_invoke_hint": entry.cursor_invoke_hint,
        "opencode_frontmatter": doc.frontmatter,
        "opencode_path": str(entry.opencode_path()),
        "cursor_path": str(entry.cursor_path()),
    }
    if getattr(args, "json", False):
        _print(payload)
    else:
        _print(payload)
        print("\n--- prompt preview (first 40 lines) ---")
        lines = doc.body.splitlines()
        for line in lines[:40]:
            print(line)
        if len(lines) > 40:
            print(f"... ({len(lines) - 40} more lines)")
    return 0


def _cmd_subagents_doctor(args: argparse.Namespace) -> int:
    from mailroom_sandbox.subagents.doctor import (
        apply_framework_to_agents,
        apply_framework_to_global_profiles,
        findings_to_dict,
        run_doctor,
    )

    root = Path(args.root).expanduser().resolve() if args.root else None
    include_global = bool(getattr(args, "include_global", False))
    if include_global and args.no_global:
        raise CLIUsageError("Choose --include-global or --no-global")
    if args.apply_framework or getattr(args, "refresh_framework", False):
        roster_written = apply_framework_to_agents(
            root=root,
            package=getattr(args, "package", None),
            dry_run=bool(args.dry_run),
            targets=("opencode", "opencode-global") if include_global else ("opencode",),
            refresh=bool(getattr(args, "refresh_framework", False)),
        )
        global_written = apply_framework_to_global_profiles(
            dry_run=bool(args.dry_run), refresh=bool(getattr(args, "refresh_framework", False)),
        ) if include_global else []
        payload = {
            "apply_framework": True,
            "dry_run": bool(args.dry_run),
            "roster_paths": [str(p) for p in roster_written],
            "global_profile_paths": [str(p) for p in global_written],
        }
        if args.json:
            _print(payload)
        else:
            for p in roster_written + global_written:
                print(p)
        return 0

    extra = tuple(
        Path(p).expanduser().resolve() for p in (args.also_root or []) if p
    )
    report = run_doctor(
        root=root,
        package=getattr(args, "package", None),
        include_global=not args.no_global,
        extra_roots=extra,
    )
    payload = findings_to_dict(report)
    if args.json:
        _print(payload)
    else:
        for f in report.findings:
            loc = f" ({f.path})" if f.path else ""
            hint = f" — {f.hint}" if f.hint else ""
            print(f"[{f.severity}] {f.code}: {f.message}{loc}{hint}")
        s = payload["summary"]
        print(f"\nSummary: {s['fail']} fail, {s['warn']} warn")
    return 1 if payload["summary"]["fail"] else 0


def _cmd_subagents_sync(args: argparse.Namespace) -> int:
    check = bool(getattr(args, "check", False))
    if check and args.dry_run:
        raise CLIUsageError("Choose --check or --dry-run, not both")
    from mailroom_sandbox.subagents import sync_harness

    root = Path(args.root).expanduser().resolve() if args.root else None
    result = sync_harness(
        args.harness,
        root=root,
        package=getattr(args, "package", None),
        dry_run=bool(args.dry_run),
        check=check,
    )
    if isinstance(result, list):
        _print(
            {
                "harness": args.harness,
                "dry_run": bool(args.dry_run),
                "check": check,
                "results": [
                    {
                        "harness": r.harness,
                        "written": [str(p) for p in r.written],
                        "skipped": r.skipped,
                    }
                    for r in result
                ],
            }
        )
    else:
        _print(
            {
                "harness": result.harness,
                "dry_run": bool(args.dry_run),
                "check": check,
                "written": [str(p) for p in result.written],
                "skipped": result.skipped,
            }
        )
    blocks = result if isinstance(result, list) else [result]
    return 1 if check and any(r.written for r in blocks) else 0


def _cmd_subagents_materialize(args: argparse.Namespace) -> int:
    from mailroom_sandbox.subagents import materialize_package

    dest = Path(args.root).expanduser().resolve()
    source = Path(args.source_root).expanduser().resolve() if args.source_root else None
    result = materialize_package(
        args.package,
        dest_root=dest,
        source_root=source,
        dry_run=bool(args.dry_run),
    )
    _print(
        {
            "package": result.package,
            "dry_run": bool(args.dry_run),
            "family_roster": str(result.family_roster_written) if result.family_roster_written else None,
            "prompts_copied": [str(p) for p in result.prompts_copied],
        }
    )
    return 0


def _cmd_subagents_propagate(args: argparse.Namespace) -> int:
    """Materialize and sync coding subagents into mapped family checkouts.

    ``args.packages`` optionally limits the targets; ``args.dry_run`` previews
    writes. Prints per-package results as JSON and returns 1 for any package
    error (including a missing checkout), otherwise 0. Discovery and config
    loading errors propagate; individual package failures appear in the results.
    """
    from mailroom_sandbox.subagents import propagate_family_checkouts

    mono = Path(args.monorepo_root).expanduser().resolve() if args.monorepo_root else None
    result = propagate_family_checkouts(
        monorepo_root=mono,
        packages=getattr(args, "packages", None),
        dry_run=bool(args.dry_run),
        include_global=bool(getattr(args, "include_global", False)),
    )
    payload = {
        "source_root": str(result.source_root),
        "monorepo_root": str(result.monorepo_root) if result.monorepo_root else None,
        "dry_run": bool(args.dry_run),
        "packages": [
            {
                "package": row.package,
                "dest_root": str(row.dest_root),
                "materialized": row.materialized,
                "sync_written": row.sync_written,
                "skipped": row.skipped,
                "error": row.error,
            }
            for row in result.packages
        ],
    }
    # Text and --json both emit this payload; propagate has no prose view.
    _print(payload)
    return 1 if any(row.error for row in result.packages) else 0


def _cmd_agents_show(args: argparse.Namespace) -> int:
    from mailroom_sandbox.eval.agents import SPECS
    from mailroom_sandbox.overlay import agent_roster, load_yaml

    activation = activate(
        args.profile,
        model=args.model,
        prompt_variant=args.prompt,
        agent_models=_agent_models(args),
    )
    roster = {row["agent"]: row for row in agent_roster(load_yaml(activation.taxonomy_path))}
    spec = SPECS.get(args.name)
    if args.name not in roster and spec is None:
        raise CLIUsageError(f"unknown agent {args.name!r}; known: {', '.join(sorted(roster))}")
    payload = roster.get(args.name, {"agent": args.name, "enabled": False})
    if spec:
        payload["observation"] = spec.observation
        payload["eval_task"] = spec.name
        payload["dojo_profile"] = spec.dojo_profile
    _print(payload)
    return 0


def _mailroom_env() -> dict[str, str]:
    env = os.environ.copy()
    parts = [str(repo_root() / "src")]
    for src in (resolve_mailroom_src(), resolve_dojo_src()):
        if src is not None:
            parts.insert(0, str(src))
    existing = env.get("PYTHONPATH", "")
    env["PYTHONPATH"] = os.pathsep.join(parts + ([existing] if existing else []))
    env.setdefault("OBSERVABILITY_ENVIRONMENT", os.environ.get("OBSERVABILITY_ENVIRONMENT") or "pilot")
    return env


# Third-party modules the vendored service imports at startup, with the install
# that provides each. Checked up front so a missing extra is one line, not the
# child interpreter's ModuleNotFoundError traceback.
_SERVICE_DEPS = {
    "watcher": (("structlog", "pip install structlog"), ("watchdog", "pip install -e '.[pipeline]'"),
                ("langgraph", "pip install -e '.[pipeline]'"), ("langfuse", "pip install -e '.[observability]'")),
    "api": (("fastapi", "pip install fastapi"), ("structlog", "pip install structlog"),
            ("langgraph", "pip install -e '.[pipeline]'"), ("langfuse", "pip install -e '.[observability]'")),
}


def _require_service_deps(service: str) -> None:
    import importlib.util

    for module, install in _SERVICE_DEPS[service]:
        if importlib.util.find_spec(module) is None:
            raise ServiceError(f"pipeline {service} needs {module}, which is not installed: {install}")


def _cmd_watcher(args: argparse.Namespace) -> int:
    _require_service_deps("watcher")
    activate(args.profile, model=args.model, prompt_variant=args.prompt, agent_models=_agent_models(args))
    return subprocess.call([sys.executable, "-m", "pipeline.watcher"], env=_mailroom_env())


def _cmd_api(args: argparse.Namespace) -> int:
    _require_service_deps("api")
    activate(args.profile, model=args.model, prompt_variant=args.prompt, agent_models=_agent_models(args))
    return subprocess.call([sys.executable, "-m", "api.main"], env=_mailroom_env())


def _mock_for(args: argparse.Namespace, *, subcommand: str) -> bool:
    """Resolve the mock flag; warn when a vLLM/Modal profile would silently mock.

    Live-or-loud (DMR-048): a vLLM/Modal profile without --local (and without
    an explicit --mock) used to run a mock that looks like a real eval. The
    warning keeps smoke runs working while surfacing the hazard.
    """
    from mailroom_sandbox.overlay import serving_family

    explicit_mock = bool(getattr(args, "mock", False))
    mock = explicit_mock or not bool(getattr(args, "local", False))
    if mock and not explicit_mock and serving_family(load_profile(args.profile)) == "vllm":
        print(
            f"warning: {subcommand} would run MOCK against the vLLM profile "
            f"{args.profile!r} — pass --local for a live run, or --mock to make "
            "the mock explicit (DMR-048 live-or-loud)"
        )
    return mock


def _cmd_pilot(args: argparse.Namespace) -> int:
    from mailroom_sandbox.eval.runners import run_pipeline_eval

    mock = _mock_for(args, subcommand="pilot")
    os.environ["SANDBOX_RUN_MODE"] = "mock" if mock else "local"
    result = run_pipeline_eval(
        mock=mock,
        sample=args.sample,
        dry_run=args.dry_run,
        experiment_name="sandbox_pilot",
        profile=args.profile,
        model=args.model,
        prompt_version=args.prompt,
        agent_models=_agent_models(args),
    )
    _print(result)
    return 0


def _cmd_hf_pilot(args: argparse.Namespace) -> int:
    from mailroom_sandbox.datasets import load_hf_fixtures

    rows = load_hf_fixtures()
    rows = [{**row, "expected_doc_class": row.get("expected_doc_class") or row.get("doc_type")} for row in rows]
    models = _agent_models(args)
    if not rows or any(not row.get("expected_doc_class") or not (row.get("doc_text") or row.get("text")) for row in rows):
        raise CLIUsageError("HF fixtures must contain labeled document text")
    if args.check or args.dry_run:
        _print({"ok": True, "n": len(rows), "classes": sorted({r.get("doc_type") for r in rows})})
        return 0 if rows else 1
    from mailroom_sandbox.eval.runners import run_sorter_eval

    mock = _mock_for(args, subcommand="eval")
    result = run_sorter_eval(
        mock=mock,
        sample=len(rows) or None,
        experiment_name="sandbox_hf_pilot",
        profile=args.profile,
        model=args.model,
        prompt_version=args.prompt,
        agent_models=models,
        rows=rows,
    )
    _print(result)
    return 0


def _eval_overview(all_tasks: bool) -> str:
    from mailroom_sandbox.eval import primary
    from mailroom_sandbox.eval.agents import EVAL_TASKS

    classes = " | ".join(primary.DOC_CLASSES)
    lines = [
        "sandbox eval: two primary tasks, each with two levels",
        "  specialist             isolated eval of all five live-class specialists",
        f"  specialist TARGET      one specialist; TARGET = {classes}",
        "  pipeline               full connected mailroom pipeline over every class",
        f"  pipeline --class C     full pipeline over one class; C = {classes}",
        "add --mock for an offline run, --dry-run to see the plan; `sandbox eval <task> --help` for options",
    ]
    if all_tasks:
        others = [name for name in EVAL_TASKS if name not in primary.PRIMARY_TASKS]
        lines += ["", "other tasks (kept for existing run configs; not primary operations):", "  " + ", ".join(others)]
    else:
        lines.append("other tasks: `sandbox eval --all-tasks`")
    return "\n".join(lines)


def _cmd_eval(args: argparse.Namespace) -> int:
    from mailroom_sandbox.eval import primary, runners
    from mailroom_sandbox.eval.agents import SPECS
    from mailroom_sandbox.tui.session import MailroomConsole

    if args.task is None:
        print(_eval_overview(bool(getattr(args, "all_tasks", False))))
        return 0
    if getattr(args, "from_log", False) and args.task not in {"local_vs_api", "sorter_vs_modernbert"}:
        raise CLIUsageError("--from-log only applies to comparison tasks")
    if getattr(args, "group", None) and not (args.task == "local_vs_api" and getattr(args, "from_log", False)):
        raise CLIUsageError("--group requires `eval local_vs_api --from-log`")
    if getattr(args, "connected", False) and args.task != "pipeline":
        raise CLIUsageError("--connected only applies to `eval pipeline`")
    mock = _mock_for(args, subcommand="eval")
    os.environ["SANDBOX_RUN_MODE"] = "mock" if mock else "local"
    console = MailroomConsole()
    if args.task == "specialist" and getattr(args, "target", None):
        default_exp = f"sandbox_{primary.specialists_for(args.target)[0]}"  # same log identity as `eval <agent>`
    elif args.task == "pipeline" and getattr(args, "doc_class", None):
        default_exp = f"sandbox_pipeline_{args.doc_class}"
    else:
        default_exp = f"sandbox_{args.task}"
    exp = args.experiment_name or default_exp
    console.run_banner(run_id=exp, task=args.task, subtitle="sandbox eval")
    console.phase("EVAL", "mock" if mock else args.profile or "local")
    if getattr(args, "dataset_revision", None) and args.task != "local_vs_api":
        raise SystemExit("error: --dataset-revision only applies to `eval local_vs_api`")
    _select_prompt_versions(args)
    kwargs = {
        "mock": mock,
        "sample": args.sample,
        "dry_run": args.dry_run,
        "experiment_name": exp,
        "profile": args.profile,
        "model": args.model,
        "agent_models": _agent_models(args),
    }
    def _eval_progress(done: int, total: int, ok: int, errors: int) -> None:
        console.progress(done, total, ok=ok, errors=errors)

    if args.task == "specialist":
        result = primary.run_specialist_eval(
            getattr(args, "target", None), prompt_version=args.prompt, progress_cb=_eval_progress, **kwargs
        )
    elif args.task in SPECS:
        result = runners.run_isolated_eval(
            args.task, prompt_version=args.prompt, progress_cb=_eval_progress, **kwargs
        )
    elif args.task == "pipeline":
        doc_class = getattr(args, "doc_class", None)
        rows = primary.rows_for_class(runners.load_manifest(), doc_class) if doc_class else None
        result = runners.run_pipeline_eval(
            prompt_version=args.prompt, connected=True, rows=rows, **kwargs
        )
    elif args.task == "extract":
        result = runners.run_extract_eval(prompt_version=args.prompt, **kwargs)
    elif args.task == "chained":
        result = runners.run_chained_eval(prompt_version=args.prompt, **kwargs)
    elif args.task == "local_vs_api":
        result = runners.run_local_vs_api_eval(
            prompt_version=args.prompt,
            from_log=bool(getattr(args, "from_log", False)),
            group=getattr(args, "group", None),
            dataset_revision=getattr(args, "dataset_revision", None),
            **kwargs,
        )
    elif args.task == "sorter_vs_modernbert":
        result = runners.run_sorter_vs_modernbert_eval(
            prompt_version=args.prompt,
            from_log=bool(getattr(args, "from_log", False)),
            **kwargs,
        )
    else:
        # DMR-056: an unknown task never falls through to another runner — a
        # future composite registered without its own arm would have been
        # silently misrouted (scorecard pollution).
        raise SystemExit(f"error: task {args.task!r} has no dispatch arm in _cmd_eval")
    scores = result.get("scores") if isinstance(result, dict) else None
    summary = ""
    if isinstance(scores, dict) and scores.get("accuracy") is not None:
        summary = f"accuracy {scores['accuracy']}"
    elif isinstance(result, dict) and result.get("n") is not None:
        summary = f"n={result['n']}"
    console.complete(state="done", summary=summary or exp)
    _print(result)
    return 0


def _select_prompt_versions(args) -> None:
    """Resolve ``--prompt-version`` for an eval and make it the process's active selection."""
    from mailroom_sandbox import prompt_versions as pv

    items = getattr(args, "prompt_versions", None)
    if not items:
        pv.clear_active_selection()
        return
    selection = pv.resolve_selection(items)
    pv.check_no_stem_conflict(selection.keys, getattr(args, "prompt", None))
    from mailroom_sandbox.eval.agents import SPECS

    task = args.task
    if task == "specialist":
        from mailroom_sandbox.eval import primary

        # The sweep runs every specialist; a target runs only its own.
        unused = sorted(set(selection.keys) - set(primary.specialists_for(getattr(args, "target", None))))
    elif task in SPECS:
        unused = sorted(set(selection.keys) - {task})
    elif task in {"pipeline", "extract", "chained"}:
        unused = []
    elif task == "sorter_vs_modernbert":
        unused = sorted(set(selection.keys) - {"sorter"})
    else:
        unused = sorted(selection.keys)
    if unused:
        raise pv.PromptSelectionError(
            f"task {task!r} does not use the prompt(s) for {unused}; a selection that would "
            "not run is refused"
        )
    pv.set_active_selection(selection)


def _cmd_matrix(args: argparse.Namespace) -> int:
    from mailroom_sandbox.eval.matrix import run_matrix
    from mailroom_sandbox.tui.session import MailroomConsole

    mock = _mock_for(args, subcommand="matrix")
    console = MailroomConsole()
    providers = [p.strip() for p in args.providers.split(",") if p.strip()]
    models = [m.strip() for m in args.models.split(",") if m.strip()]
    prompts = [x.strip() for x in args.prompts.split(",") if x.strip()]
    from mailroom_sandbox.eval.matrix import plan_matrix

    try:
        plan_matrix(task=args.task, providers=providers, models=models, prompts=prompts, sample=args.sample, seed=args.seed)
    except ValueError as exc:
        raise CLIUsageError(str(exc)) from exc
    console.run_banner(
        run_id=f"matrix_{args.task}",
        task=args.task,
        subtitle=f"{len(providers)} providers × {len(models)} models",
    )
    result = run_matrix(
        task=args.task,
        providers=providers,
        models=models,
        prompts=prompts,
        sample=args.sample,
        seed=args.seed,
        mock=mock,
        dry_run=args.dry_run,
        console=console,
        agent_models=_agent_models(args),
    )
    if args.dry_run:
        console.complete(state="prepared", summary=f"{result.get('n', 0)} cells planned")
    else:
        console.complete(state="done", summary=f"{len(result.get('results') or [])} cells")
    _print(result)
    return 0


def _cmd_datasets_help(args: argparse.Namespace) -> int:
    print("Use: sandbox datasets pull | sandbox datasets sample | sandbox datasets prepare")
    return 0


def _cmd_datasets_pull(args: argparse.Namespace) -> int:
    from mailroom_sandbox.datasets import pull_hf_dataset
    from mailroom_sandbox.services.beacon import service_job

    try:
        with service_job("datasets-pull", title=f"datasets pull · {args.dataset}") as job:
            job.update(phase="PULLING")
            pull_hf_dataset(
                args.dataset,
                split=args.split,
                max_rows=args.max_rows,
                revision=args.revision,
                config=args.config,
                per_class=getattr(args, "per_class", 0) or None,
                sample_seed=getattr(args, "sample_seed", 42),
            )
    except ModuleNotFoundError as exc:
        # The Hub client lives in the [hf]/[dev] extras (offline-first base
        # install) — say how to get it instead of a bare traceback (DMR-058).
        print(f"error: {type(exc).__name__}: {exc}\n(hint: pip install -e \".[hf]\" — or -e \".[dev]\")")
        return 1
    except Exception as exc:  # live-or-loud (DMR-056): a failed pull is exit 1
        print(f"error: {type(exc).__name__}: {exc}")
        return 1
    return 0


def _cmd_datasets_sample(args: argparse.Namespace) -> int:
    from pathlib import Path

    from mailroom_sandbox.datasets import sample_cached_corpus

    classes = [c.strip() for c in (args.classes or "").split(",") if c.strip()]
    source = Path(args.source) if args.source else None
    dest = Path(args.out) if args.out else None
    try:
        sample_cached_corpus(
            args.per_class,
            sample_seed=args.sample_seed,
            source=source,
            dest=dest,
            classes=classes or None,
        )
    except Exception as exc:
        print(f"error: {type(exc).__name__}: {exc}")
        return 1
    return 0


def _cmd_datasets_prepare(args: argparse.Namespace) -> int:
    from mailroom_sandbox.prep import prepare_offline_datasets

    activate(args.profile, model=args.model, prompt_variant=args.prompt, agent_models=_agent_models(args))
    summary = prepare_offline_datasets()
    _print(summary)
    return 0 if summary.get("counts", {}).get("fixtures", 0) else 1


def _cmd_traces_help(args: argparse.Namespace) -> int:
    print("Use: sandbox traces export | sandbox traces pack RUN_ID [--dest DIR] [--prune]")
    return 0


def _cmd_traces_pack(args: argparse.Namespace) -> int:
    from mailroom_sandbox.job import trace_pack

    if args.prune and not args.dest:
        print("error: --prune needs --dest (or SANDBOX_TRACE_UPLOAD_DIR): local copies go only after a verified upload")
        return 2
    try:
        result = trace_pack.pack(
            args.run_id,
            experiment=args.experiment,
            runner=args.runner,
            dest=Path(args.dest).expanduser() if args.dest else None,
            date=args.date,
        )
    except FileNotFoundError as exc:
        print(f"error: {exc}")
        return 1
    if args.dest and not result["verified"]:
        _print(result)
        print("error: uploaded copy did not verify; nothing pruned")
        return 1
    if args.prune:
        result["pruned"] = trace_pack.prune(result)
    _print(result)
    return 0


def _cmd_traces_export(args: argparse.Namespace) -> int:
    from mailroom_sandbox.eval.tracing import export_traces

    print(export_traces())
    return 0


def _cmd_profiles(args: argparse.Namespace) -> int:
    """List the available profiles and mark the active default, or show one profile in full.

    The default is ``SANDBOX_PROFILE`` from the environment or ``.env``, else ``openrouter``;
    the listing says which of those set it.
    """
    from mailroom_sandbox.providers import DEFAULT_PROFILE, available_profiles, default_profile_source

    if getattr(args, "name", None):
        from mailroom_sandbox.profile_view import describe, render

        view = describe(args.name)
        if getattr(args, "json", False):
            _print(view)
        else:
            print(render(view))
        return 0 if view.get("complete") else 1
    active, source = default_profile_source()
    for name in available_profiles():
        print(f"{name}  (default)" if name == active else name)
    note = f"default: {active} (from {source})"
    if active != DEFAULT_PROFILE:
        note += f"; the package default is {DEFAULT_PROFILE}"
    print(note, file=sys.stderr)
    return 0


def _cmd_review_help(args: argparse.Namespace) -> int:
    print("Use: sandbox review list | show DOC_ID | resolve DOC_ID --decision approved|rejected")
    return 0


def _cmd_review_list(args: argparse.Namespace) -> int:
    from mailroom_sandbox.review_cli import cmd_list

    return cmd_list(args)


def _cmd_review_show(args: argparse.Namespace) -> int:
    from mailroom_sandbox.review_cli import cmd_show

    return cmd_show(args)


def _cmd_review_resolve(args: argparse.Namespace) -> int:
    from mailroom_sandbox.review_cli import cmd_resolve

    return cmd_resolve(args)


def _cmd_api_help(args: argparse.Namespace) -> int:
    print("Use: sandbox api status [--offline] | eval [--sample N] [--class C] [--submit]")
    return 0


def _cmd_api_status(args: argparse.Namespace) -> int:
    from mailroom_sandbox.family_api import MailroomAPI, family_status

    _print(family_status(None if args.offline else MailroomAPI()))
    return 0


def _cmd_api_eval(args: argparse.Namespace) -> int:
    from mailroom_sandbox import family_api

    rows, dataset_meta = _api_eval_rows(args.dataset_config)
    if args.doc_class:
        rows = [r for r in rows if (r.get("expected_doc_class") or r.get("doc_type")) == args.doc_class]
    if args.sample is not None:
        if args.sample <= 0:
            raise CLIUsageError("--sample must be positive")
        rows = rows[: args.sample]
    if dataset_meta is not None:
        # What was actually sent: the prepared draw may be filtered further here, and a
        # --sample prefix is not a stratified draw (use the YAML's limit/strata for that).
        dataset_meta["selected"] = {"rows": len(rows), "class": args.doc_class, "sample": args.sample,
                                    "ids": [str(r.get("id")) for r in rows],
                                    "classes": sorted({str(r.get("expected_doc_class")) for r in rows})}
    if not rows:
        raise CLIUsageError("no fixture rows match the selection" if dataset_meta is None
                            else "no dataset rows match the selection")
    if args.poll is not None and not (math.isfinite(args.poll) and args.poll > 0):
        raise CLIUsageError("--poll must be a positive number")
    if args.timeout is not None and not (math.isfinite(args.timeout) and args.timeout >= 0):
        raise CLIUsageError("--timeout must be a finite number, zero or more")
    if args.mock and args.submit:
        raise CLIUsageError("--mock and --submit are exclusive: --mock never reaches a server")
    floor_base = None
    if args.floor_run is not None:
        if not (args.mock or args.submit):
            raise CLIUsageError("--floor-run records a result: add --mock or --submit")
        from mailroom_sandbox.tui import floor_app

        floor_base = floor_app.resolve_base(args.base)  # resolved before --mock swaps the environment
        if args.floor_run and (set(args.floor_run) & {"/", "\\"} or args.floor_run in (".", "..")):
            raise CLIUsageError(f"--floor-run {args.floor_run!r} is not a plain run id")
        if args.floor_run and (floor_base / "runtime" / "runs" / args.floor_run).exists():
            raise CLIUsageError(f"floor run {args.floor_run!r} already exists under {floor_base}")
    elif args.base is not None:
        raise CLIUsageError("--base only applies with --floor-run")

    if not args.mock and not args.submit:
        plan = family_api.plan_api_eval(rows, base_url=family_api.MailroomAPI().base_url)
        if dataset_meta is not None:
            plan["dataset"] = dataset_meta
        _write_json_out(args.out, plan)
        _print(plan)
        return 0
    kwargs: dict[str, object] = {}
    if args.matter_id:
        kwargs["matter_id"] = args.matter_id
    if args.timeout is not None:
        kwargs["doc_timeout"] = args.timeout
    if args.poll is not None:
        kwargs["poll_seconds"] = args.poll

    def _record(api: family_api.MailroomAPI) -> None:
        if dataset_meta is not None:
            report["dataset"] = dataset_meta  # before the floor copy, so its spec.lock carries it
        if floor_base is None:
            return
        from mailroom_sandbox import api_floor

        try:
            run_dir = api_floor.record_floor_run(report, rows, base=floor_base,
                                                 run_id=args.floor_run or str(report["run_tag"]), audit=api.audit)
        except Exception as exc:  # noqa: BLE001 — the eval result still prints; only the floor copy is missing
            report["floor_run_error"] = f"{type(exc).__name__}: {exc}"
            print(f"floor run not recorded: {exc}", file=sys.stderr)
            return
        report["floor_run"] = str(run_dir)
        print(f"floor run -> {run_dir}  (open: sandbox floor {run_dir.name} --base {floor_base})", file=sys.stderr)

    if args.mock:
        import contextlib

        # The in-process API and pipeline log to stdout; keep stdout for the JSON report.
        with contextlib.redirect_stdout(sys.stderr), family_api.offline_mock_api(rows) as api:
            report = family_api.run_api_eval(rows, api, **kwargs)
            report["mode"] = "mock"
            _record(api)
    else:
        api = family_api.MailroomAPI()
        report = family_api.run_api_eval(rows, api, **kwargs)
        _record(api)
    _write_json_out(args.out, report)
    _print(report)
    return 0 if report["ok"] else 1


def _api_eval_rows(dataset_config: str | None) -> tuple[list[dict[str, Any]], dict[str, Any] | None]:
    """Rows for ``sandbox api eval``: the bundled fixtures, or a prepared corpus draw.

    With ``--dataset-config`` the YAML's ``dataset:`` block (or the whole file, when it is
    the mapping itself) is validated as a :class:`DatasetSpec` and prepared exactly as a run
    prepares it (``corpus.prepare_subset``): the pinned revision, the seeded draw, the
    ``content_sha256`` check, and the interim / near-gold overlays when the spec turns them
    on. The returned provenance (row count, file sha256, revision, overlay fingerprints)
    goes into the report so an API score is never mistaken for one on other ground truth.
    """
    if dataset_config is None:
        from mailroom_sandbox.datasets import load_manifest

        return load_manifest(), None
    import tempfile

    from mailroom_sandbox.corpus import CorpusRefusal, prepare_subset
    from mailroom_sandbox.job.spec import DatasetSpec

    if not dataset_config.strip():
        raise CLIUsageError("--dataset-config is empty; omit it to score the bundled fixtures")
    path = Path(dataset_config)
    if not path.is_file():
        raise CLIUsageError(f"--dataset-config {dataset_config!r} is not a file")
    try:
        data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    except yaml.YAMLError as exc:
        raise CLIUsageError(f"--dataset-config {dataset_config!r} is not valid YAML: {exc}") from exc
    block = data.get("dataset", data) if isinstance(data, dict) else None
    if not isinstance(block, dict) or not block:  # an empty mapping would silently draw the whole Hub corpus
        raise CLIUsageError(f"--dataset-config {dataset_config!r} holds no dataset mapping")
    try:
        spec = DatasetSpec.model_validate(block)
    except ValueError as exc:
        raise CLIUsageError(f"--dataset-config {dataset_config!r}: {exc}") from exc
    with tempfile.TemporaryDirectory(prefix="sandbox-api-eval-data-") as tmp:
        dest = Path(tmp) / "dataset.jsonl"
        try:
            provenance = prepare_subset(spec, dest)
        except (FileNotFoundError, ValueError, CorpusRefusal) as exc:
            raise CLIUsageError(f"--dataset-config {dataset_config!r}: {exc}") from exc
        rows = [json.loads(line) for line in dest.read_text(encoding="utf-8").split("\n") if line.strip()]  # not splitlines(): U+2028 in text
    for row in rows:
        if not (row.get("doc_text") or row.get("text")):
            raise CLIUsageError(f"--dataset-config {dataset_config!r}: row {row.get('id')!r} has no document text")
    return rows, {"config": str(path), **provenance}


def _write_json_out(path: str | None, payload: object) -> None:
    if path:
        out = Path(path)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(payload, indent=2, default=str) + "\n", encoding="utf-8")


def _tunnel_spec(args: argparse.Namespace):
    from mailroom_sandbox.overlay import load_profile
    from mailroom_sandbox.tunnel import TunnelError, tunnel_spec

    try:
        return tunnel_spec(load_profile(args.profile))
    except TunnelError as exc:
        print(f"ERROR {exc}")
        raise SystemExit(1) from exc


def _cmd_tunnel_help(args: argparse.Namespace) -> int:
    print("Use: sandbox tunnel plan | up | status | down")
    return 0


def _cmd_tunnel_plan(args: argparse.Namespace) -> int:
    from mailroom_sandbox.tunnel import build_ssh_argv

    spec = _tunnel_spec(args)
    print(" ".join(build_ssh_argv(spec)))
    print(f"# sandbox side: SANDBOX_PROFILE={spec.profile} (base_url {spec.base_url})")
    return 0


def _cmd_tunnel_up(args: argparse.Namespace) -> int:
    from mailroom_sandbox.tunnel import spawn

    from mailroom_sandbox.services.beacon import service_job

    spec = _tunnel_spec(args)
    with service_job("tunnel-up", title=f"tunnel up · {spec.profile}") as job:
        job.update(phase="CONNECTING")
        pid = spawn(spec)
        job.log(f"pid {pid} localhost:{spec.local_port} -> {spec.destination}:{spec.remote_port}")
    print(f"tunnel up: pid {pid} forwarding localhost:{spec.local_port} -> {spec.destination}:{spec.remote_port}")
    print(f"stop with: sandbox tunnel --profile {spec.profile} down")
    return 0


def _cmd_tunnel_status(args: argparse.Namespace) -> int:
    from mailroom_sandbox.tunnel import is_alive, is_ssh_process, is_up, read_pid

    spec = _tunnel_spec(args)
    pid = read_pid(spec.profile)
    _print(
        {
            "profile": spec.profile,
            "local_port": spec.local_port,
            "destination": spec.destination,
            "port_answering": is_up(spec.local_port),
            "pid": pid,
            "pid_alive": pid is not None and is_alive(pid) and is_ssh_process(pid),
        }
    )
    return 0


def _cmd_tunnel_down(args: argparse.Namespace) -> int:
    """Terminate the recorded SSH tunnel for the profile, or report that none is recorded."""
    from mailroom_sandbox.tunnel import read_pid, terminate

    spec = _tunnel_spec(args)
    recorded = read_pid(spec.profile)
    pid = terminate(spec)
    if pid is not None:
        print(f"tunnel down: killed pid {pid}")
    elif recorded is not None:
        print(f"cleared stale pidfile for profile '{spec.profile}' (pid {recorded} is not a running ssh forward)")
    else:
        print(f"no recorded tunnel for profile '{spec.profile}'")
    return 0


def _cmd_run_help(args):
    print(
        "Use: sandbox run preflight | start | status | resume | cancel | list | "
        "benchmark-check | suite  --config <run.yaml> | --suite track-a|track-b|full"
    )
    return 0


def _cmd_run_benchmark_check(args) -> int:
    """Loud Modal L4 Qwen + Modal profile gate before specialist suite."""
    from mailroom_sandbox.job.benchmark_check import (
        check_benchmark_posture,
        check_suite_benchmark_posture,
    )
    from mailroom_sandbox.job.spec import load_run_spec

    suite_name = (getattr(args, "suite", None) or "").strip()
    modal_profile = (getattr(args, "modal_profile", None) or "").strip() or None
    require_hermes = not bool(getattr(args, "allow_non_hermes", False)) and modal_profile is None
    if suite_name:
        report = check_suite_benchmark_posture(
            suite_name,
            require_hermes=require_hermes,
            require_modernbert=False,
            expected_modal_profile=modal_profile,
        )  # suite YAML carries its own Modal profile (sand032-sweep → exios66)
    else:
        spec = None
        if getattr(args, "config", None):
            spec = load_run_spec(args.config)
        report = check_benchmark_posture(
            spec=spec,
            require_hermes=require_hermes,
            require_modernbert=False,
            expected_modal_profile=modal_profile,
        )
    if getattr(args, "json", False):
        _print(report)
    else:
        print(report.get("markdown", ""))
        for err in report.get("errors") or []:
            print(f"ERROR: {err}", file=sys.stderr)
    return 0 if report.get("ok") else 1


def _cmd_run_deploy_env(args) -> int:
    """SAND-032: YAML is the source of truth for deploy knobs — render it."""
    from mailroom_sandbox.job.deploy_env import render_exports
    from mailroom_sandbox.job.spec import load_run_spec

    if not getattr(args, "config", None):
        print("ERROR: --config required", file=sys.stderr)
        return 2
    sys.stdout.write(render_exports(load_run_spec(args.config)))
    return 0


def _cmd_run_scrape_metrics(args) -> int:
    """SAND-032/042: per-replica vLLM /metrics snapshot + container GPU telemetry.

    ``--label before`` also records the window start so the ``after``/``mid`` passes can
    slice the cell's nvidia-smi series to this run alone. ``mid`` is the same scrape while
    the run is in flight: the before/after pair brackets the run and therefore reads
    ``kv_cache_usage_perc`` as 0 (a pre-allocated cache with no live sequences), so mid is
    the only label that can see KV/queue pressure at all.
    """
    from mailroom_sandbox.job import container_telemetry
    from mailroom_sandbox.job import spec as spec_mod
    from mailroom_sandbox.job import vllm_metrics
    from mailroom_sandbox.job.specialist_posture import sand42_cell_label

    if not getattr(args, "config", None):
        print("ERROR: --config required", file=sys.stderr)
        return 2
    spec = spec_mod.load_run_spec(args.config)
    run_id = spec_mod.resolve_run_id(spec)
    dest = spec_mod.runs_root() / run_id
    expected = spec.engine.modal.max_containers if spec.engine.modal else 1
    result = vllm_metrics.scrape(
        spec_mod.engine_base_url(spec),
        os.environ.get("VLLM_API_KEY", "").strip(),
        expected=expected,
    )
    dest.mkdir(parents=True, exist_ok=True)
    # Preserve the exporter output verbatim (every family), one section per replica;
    # the JSON keeps only the summarized fields the cards render.
    raws = result.pop("raw", None) or {}
    target = dest / f"vllm_metrics_{args.label}.json"
    target.write_text(json.dumps(result, indent=2, sort_keys=True), encoding="utf-8")
    if args.label == "mid":
        # A mid sample is a POINT reading of instantaneous gauges (kv_cache_usage_perc,
        # num_requests_running/waiting), so the run's interesting value is the maximum
        # across the series. Append each one; the card collapses them.
        reps = result.get("replicas") if isinstance(result.get("replicas"), dict) else {}
        series = {
            str(rid): {k: v for k, v in (rep if isinstance(rep, dict) else {}).items()
                       if k in ("kv_cache_usage_perc", "num_requests_running",
                                "num_requests_waiting", "preemptions")}
            for rid, rep in reps.items()
        }
        with (dest / "vllm_metrics_mid.series.jsonl").open("a", encoding="utf-8") as fh:
            fh.write(json.dumps({"at": result.get("at"), "replicas": series}) + "\n")
    if raws:
        blob = "\n".join(
            f"# replica process_start_time_seconds={key}\n{text.rstrip()}\n"
            for key, text in sorted(raws.items())
        )
        (dest / f"vllm_metrics_{args.label}.txt").write_text(blob, encoding="utf-8")
    print(f"{result['coverage']} → {target}")
    for err in result.get("errors") or []:
        print(f"WARN: scrape error: {err}", file=sys.stderr)

    _capture_container_telemetry(
        container_telemetry, dest, label=args.label, cell=sand42_cell_label(run_id)
    )
    return 0


def _capture_container_telemetry(module, dest: Path, *, label: str, cell: str) -> None:
    """SAND-042: mark the window on ``before``; pull and slice the series on ``after``."""
    if not cell:
        return  # not a SAND-042 run: no container series to claim
    if label == "before":
        (dest / "container_telemetry_window.json").write_text(
            json.dumps({"cell": cell, "start": time.time()}, indent=2), encoding="utf-8"
        )
        return
    window = {}
    window_path = dest / "container_telemetry_window.json"
    if window_path.is_file():
        try:
            window = json.loads(window_path.read_text(encoding="utf-8"))
        except ValueError:
            window = {}
    doc = module.pull(cell, start=window.get("start"), end=time.time())
    out = dest / f"container_telemetry_{label}.json"
    out.write_text(json.dumps(doc, indent=2, sort_keys=True), encoding="utf-8")
    summary = module.summarize_samples(doc)
    if summary.get("captured"):
        util = summary.get("util_mean_perc")
        print(
            f"gpu telemetry ({cell}): {summary['samples']} samples, "
            f"util mean {util:.1f}% max {summary['util_max_perc']:.1f}% → {out}"
            if util is not None
            else f"gpu telemetry ({cell}): {summary['samples']} samples → {out}"
        )
    else:
        print(
            f"WARN: gpu telemetry not captured for {cell}: {summary.get('reason')}",
            file=sys.stderr,
        )



def _cmd_run_card(args) -> int:
    """SAND-037: per-run card under reports/SAND-37/<shape>/<specialist>/, or the suite card."""
    from mailroom_sandbox.job import grid_cards

    if getattr(args, "record_metered", None):
        study, metered, billed = args.record_metered
        if study.replace("-", "").upper().startswith("SAND42"):
            from mailroom_sandbox.job import sand42_cards

            print(f"metered spend → {sand42_cards.write_metered(study, float(metered), float(billed))}")
        else:
            from mailroom_sandbox.job.grid_master import record_metered

            print(f"metered spend → {record_metered(study, float(metered), float(billed))}")
        if not getattr(args, "master", False):
            return 0
    if getattr(args, "master", False):
        from mailroom_sandbox.job.grid_master import write_master

        from mailroom_sandbox.job.grid_reader import write_reader

        paths = write_master()
        print(f"master card → {paths['md']} (+ appendix {paths['appendix']})")
        reader = write_reader()
        print(f"reader report → {reader['md']} (+ notebook {reader['ipynb']})")
        if reader["pdf"]:
            print(f"reader PDF → {reader['pdf']}")
        else:
            print("reader PDF skipped: Chrome not found (set SANDBOX_CHROME); READER-REPORT.pdf is now stale")
        return 0
    if getattr(args, "runbook", None):
        runbook = str(args.runbook)
        if runbook.startswith("sand42"):
            from mailroom_sandbox.job import sand42_cards

            # Two parallel fleets, the sequential driver and the handoff all rebuild
            # these files from one tree; serialize them or the master/comparison
            # (and figures/) can be torn mid-write.
            with sand42_cards.report_lock():
                if runbook == "sand42":
                    for label, path in sand42_cards.write_all().items():
                        print(f"{label} → {path}")
                    return 0
                if runbook == "sand42-noise-floor":
                    print(f"noise floor → {sand42_cards.write_noise_floor()['md']}")
                    return 0
                cell = runbook.removeprefix("sand42-")
                if cell not in sand42_cards.CELLS:
                    print(
                        f"ERROR: unknown SAND-042 cell {cell!r} "
                        f"(want one of {sorted(sand42_cards.CELLS)}, sand42, sand42-noise-floor)",
                        file=sys.stderr,
                    )
                    return 2
                print(f"suite card → {sand42_cards.write_cell(cell)['md']}")
                return 0
        replicas = 1 if runbook == "grid-1l4" else 2
        paths = grid_cards.write_suite(replicas)
        print(f"suite card → {paths['md']}")
        return 0
    if not getattr(args, "config", None):
        print("ERROR: --config or --runbook required", file=sys.stderr)
        return 2
    from mailroom_sandbox.job import spec as spec_mod
    from mailroom_sandbox.job.checkpoint import RunStore

    spec = spec_mod.load_run_spec(args.config)
    store = RunStore(spec_mod.runs_root() / spec_mod.resolve_run_id(spec))
    if not store.load_items():
        print(f"ERROR: no items for {store.run_id} — run it first", file=sys.stderr)
        return 2
    paths = grid_cards.write_card(store)
    print(f"run card → {paths['md']}")
    if getattr(args, "gate", False):
        problems = grid_cards.chunk_gate(store)
        for line in problems:
            print(f"GATE FAIL: {line}", file=sys.stderr)
        if problems:
            return 1
        print(f"gate passed: every chunk of {store.run_id} reached vLLM")
    return 0


def _bt_run_context(args):
    from mailroom_sandbox import paths
    from mailroom_sandbox.job import spec as spec_mod

    spec = spec_mod.load_run_spec(args.config)
    run_id = spec_mod.resolve_run_id(spec)
    return run_id, spec_mod.runs_root() / run_id, paths.runtime_dir() / "bt_experiments"


def _cmd_run_export_bt(args) -> int:
    """SAND-032: offline evidence rows for one run (never uploaded)."""
    from mailroom_sandbox.job import bt_offline
    from mailroom_sandbox.job.checkpoint import RunStore

    if not getattr(args, "config", None):
        print("ERROR: --config required", file=sys.stderr)
        return 2
    run_id, store_dir, out_root = _bt_run_context(args)
    if not (store_dir / "items.jsonl").is_file():
        print(f"ERROR: run {run_id} has no items.jsonl at {store_dir}", file=sys.stderr)
        return 1
    commit = subprocess.run(
        ["git", "rev-parse", "HEAD"], capture_output=True, text=True
    ).stdout.strip()
    out = bt_offline.write_experiment(RunStore(store_dir), out_root=out_root, git_commit=commit)
    print(f"offline BT rows → {out}")
    return 0


def _cmd_run_dispose(args) -> int:
    """SAND-032: remove offline rows only after the run's report is committed."""
    from mailroom_sandbox.job import bt_offline

    if not getattr(args, "config", None):
        print("ERROR: --config required", file=sys.stderr)
        return 2
    run_id, _store_dir, out_root = _bt_run_context(args)
    try:
        removed = bt_offline.dispose(
            run_id,
            out_root=out_root,
            report=Path(args.report),
            is_tracked=lambda p: bt_offline.git_tracked(p),
        )
    except RuntimeError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1
    print(f"disposed {run_id}" if removed else f"nothing to dispose for {run_id}")
    return 0


def _cmd_tui(args) -> int:
    from mailroom_sandbox.tui.shell import run_shell

    defaults = ["--profile", args.profile]
    for name in ("model", "prompt"):
        if getattr(args, name, None) is not None:
            defaults += [f"--{name}", getattr(args, name)]
    for assignment in args.agent_models:
        defaults += ["--agent-model", assignment]
    return run_shell(defaults)


def _cmd_watch(args) -> int:
    from mailroom_sandbox import paths
    from mailroom_sandbox import watch as watch_mod
    from mailroom_sandbox import watch_target as wt

    target_arg = getattr(args, "target", None)
    if not args.web and (args.host is not None or args.port is not None or args.no_browser or args.demo):
        raise CLIUsageError("--host, --port, --no-browser and --demo require --web (or use `sandbox web`)")
    if args.web and args.once:
        raise CLIUsageError("--once is only available in the terminal (without --web)")
    if args.demo and (args.config or args.follow or args.ledger or args.app or target_arg):
        raise CLIUsageError("--demo cannot watch a TARGET, --config, --follow, --ledger or --app")
    if target_arg and (args.config or args.follow):
        raise CLIUsageError("pass the run either as TARGET or with --config/--follow, not both")
    if getattr(args, "demo", False):
        return _serve_demo(args)
    sand032 = paths.runtime_dir() / "sand032"
    target = wt.resolve_target(
        target_arg,
        config=args.config,
        follow=args.follow,
        app=args.app,
        sand032_current=sand032 / "current",
    )
    if target.follow is not None and target.follow == sand032 / "current" and not args.ledger \
            and (sand032 / "spend.json").is_file():
        args.ledger = str(sand032 / "spend.json")  # bare watch on a SAND-032 run: its ledger too
    if not args.web:
        try:
            target.resolve()
        except wt.WaitingForRun as exc:
            print(f"ERROR: {exc}", file=sys.stderr)
            return 2
    print(f"watching {target.describe}", file=sys.stderr)

    common = dict(
        resolve=target.resolve,
        ledger=Path(args.ledger) if args.ledger else None,
        cap_usd=args.cap_usd,
        logs=not args.no_logs,
        interval=args.interval,
        sand032_root=sand032 if sand032.is_dir() else None,
        campaign_path=target.campaign,
    )
    if getattr(args, "web", False):
        from mailroom_sandbox.tui import web as web_mod

        host = args.host or web_mod.DEFAULT_HOST
        port = web_mod.DEFAULT_PORT if args.port is None else args.port
        open_browser = False if args.no_browser else None
        return web_mod.serve_watch_web(**common, host=host, port=port, open_browser=open_browser)
    return watch_mod.watch(**common, once=args.once, bell=not getattr(args, "no_bell", False))


def _cmd_web(args) -> int:
    """`sandbox web [TARGET]` = `sandbox watch --web [TARGET]`; `--demo` = `sandbox dev`."""
    if args.pipeline and not args.demo:
        raise CLIUsageError("--pipeline requires --demo")
    if args.demo:
        if args.target or args.ledger or args.app:
            raise CLIUsageError("--demo cannot watch a TARGET, --ledger or --app")
        return _serve_demo(args)
    args.web, args.once, args.config, args.follow = True, False, None, None
    return _cmd_watch(args)


def _serve_demo(args) -> int:
    """Dev server: the web watch UI driven by a synthetic run in a temp dir."""
    import tempfile

    from mailroom_sandbox.tui import web as web_mod
    from mailroom_sandbox.tui.demo import DemoRun

    root = Path(tempfile.mkdtemp(prefix="mailroom-watch-demo-"))
    demo = DemoRun(root, pipeline=bool(getattr(args, "pipeline", False)))
    return web_mod.serve_watch_web(
        resolve=demo.resolve,
        ledger=demo.ledger,
        cap_usd=getattr(args, "cap_usd", None) or 5.0,
        logs=False,
        interval=getattr(args, "interval", None) or 1.0,
        times_dir=demo.times_dir,
        log_path=None,
        serving_dir=demo.serving_dir,
        host=args.host or web_mod.DEFAULT_HOST,
        port=web_mod.DEFAULT_PORT if args.port is None else args.port,
        open_browser=False if args.no_browser else None,
        tick=demo.step,
        campaign_path=demo.campaign_path,
    )


def _cmd_dev(args) -> int:
    return _serve_demo(args)


def _cmd_board(args) -> int:
    from mailroom_sandbox.services.poll import periodic_services

    if args.once and not args.tui:
        raise CLIUsageError("--once requires --tui")
    if args.tui and (args.host is not None or args.port is not None or args.no_browser or args.demo):
        raise CLIUsageError("--host, --port, --no-browser and --demo are browser-only (without --tui)")
    interval = getattr(args, "probe_interval", 0)
    live = getattr(args, "live", False)
    if live and not interval:
        raise ServiceError("board --live requires --probe-interval SECS")
    root = Path(args.root).expanduser() if args.root else None
    with periodic_services(args.profile, interval=interval, live=live, root=root):
        return _run_board(args)


def _run_board(args) -> int:
    from mailroom_sandbox.tui import board as board_mod

    root = Path(args.root).expanduser() if args.root else None
    if args.tui:
        return board_mod.run_board_tui(root=root, stale_s=args.stale_s, interval=args.interval, once=args.once)
    return board_mod.serve_board(
        root=root,
        host=args.host or "127.0.0.1",
        port=board_mod.DEFAULT_PORT if args.port is None else args.port,
        open_browser=False if args.no_browser else None,
        stale_s=args.stale_s,
        interval=args.interval,
        demo=args.demo,
    )


def _cmd_floor(args) -> int:
    """Serve the floor viewer, preselecting TARGET or --run.

    Raise CLIUsageError if both identify different runs; return the server's exit code.
    """
    from mailroom_sandbox.tui import floor_app

    if args.target and args.run and args.target != args.run:
        raise CLIUsageError("TARGET and --run name different runs; pass one")
    if args.replay_speed is not None and not (args.replay or args.replay_run):
        raise CLIUsageError("--replay-speed requires --replay or --replay-run")
    base = floor_app.resolve_base(args.base)
    selected = args.run or args.target
    for value in args.register_run:
        try:
            name, _ = floor_app.register_run(base, value)
        except (OSError, ValueError) as exc:
            raise CLIUsageError(str(exc)) from exc
        selected = selected or name
    return floor_app.serve_floor(
        base=base,
        port=floor_app.DEFAULT_PORT if args.port is None else args.port,
        interval=args.interval,
        run=selected,
        replay=args.replay,
        replay_run=args.replay_run,
        replay_speed=args.replay_speed,
    )


def _cmd_beacon_update(args) -> int:
    from mailroom_sandbox.tui.beacon import Beacon

    if any("=" not in m or not m.split("=", 1)[0].strip() for m in args.metric):
        raise CLIUsageError("--metric must be KEY=VALUE with a nonempty key")
    b = Beacon(args.job, package=args.package, title=args.title, root=args.root, resume=True, pid=None)
    metrics = dict(m.split("=", 1) for m in args.metric)
    fields = {k: getattr(args, k) for k in ("phase", "done", "total", "ok", "errors")}
    if args.log:
        b.log(args.log)
    if args.finish:
        if fields["phase"] is None:
            del fields["phase"]  # let finish() stamp DONE/FAILED instead of keeping the old phase
        b.finish(args.finish, metrics=metrics or None, **fields)
    else:
        b.update(metrics=metrics or None, **fields)
    return 0


def _cmd_scorecard(args) -> int:
    from mailroom_sandbox import watch as watch_mod
    from mailroom_sandbox.job import spec as spec_mod
    from mailroom_sandbox.job.checkpoint import RunStore
    from mailroom_sandbox.paths import reports_dir

    store = RunStore(spec_mod.runs_root() / str(args.run_id))
    serving = Path(args.serving_dir) if args.serving_dir else reports_dir() / "serving"
    return watch_mod.print_scorecard(store, serving_dir=serving)


def _cmd_report_help(args) -> int:
    print("Use: sandbox report build --run <run_id> [--iteration N] [--check]\n"
          "     sandbox report build --campaign <campaign> [--check]\n"
          "Layout and naming: reports/campaigns/README.md")
    return 0


def _cmd_report_build(args) -> int:
    """Build or check the campaign report tree; exit 1 on stale output with --check, 2 on bad input."""
    from mailroom_sandbox import report_campaigns as rc

    if bool(args.run_id) == bool(args.campaign):
        print("error: give exactly one of --run <run_id> or --campaign <campaign>", file=sys.stderr)
        return 2
    opts = rc.BuildOptions(
        runs_dir=Path(args.runs_dir).expanduser() if args.runs_dir else None,
        experiment_log=Path(args.experiment_log).expanduser() if args.experiment_log else None,
        served_logs=tuple(Path(p).expanduser() for p in args.served_log),
        copy_cap=args.max_copy_bytes or rc.COPY_CAP_BYTES,
    )
    try:
        if args.run_id:
            result = rc.build_run(args.run_id, args.iteration, check=args.check, opts=opts)
        else:
            result = rc.build_campaign(args.campaign, check=args.check)
    except rc.CampaignError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    if args.json:
        _print(result)
    else:
        verb = "stale" if args.check else "updated"
        for path in result["stale"]:
            print(f"{verb}: {path}")
        print(f"{len(result['stale'])} file(s) {verb}")
    return 1 if args.check and result["stale"] else 0


def _cmd_run_suite(args) -> int:
    """Print or execute a two-operator / full specialist suite (DMR-077)."""
    from mailroom_sandbox.job.suite import (
        list_suite_ids,
        load_suite,
        suite_runbook_md,
        suite_shell_loop,
    )

    if getattr(args, "list", False):
        ids = list_suite_ids()
        if getattr(args, "json", False):
            _print({"suites": ids})
        else:
            print("Suites (config/runs/suites/):")
            for sid in ids:
                print(f"  {sid}")
            print(
                "Aliases: track-a|a, track-b|b, full|all "
                "(operator cards: sandbox runbook show l4-qwen3-8b)"
            )
        return 0

    suite_name = (getattr(args, "suite", None) or "").strip()
    if not suite_name:
        print(
            "error: pass --suite track-a|track-b|full (or --list)",
            file=sys.stderr,
        )
        return 1

    try:
        suite = load_suite(suite_name)
    except (FileNotFoundError, ValueError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1

    if getattr(args, "check", False):
        from mailroom_sandbox.job.benchmark_check import check_suite_benchmark_posture

        require_hermes = not bool(getattr(args, "allow_non_hermes", False))
        # Track B is intentionally non-Hermes — auto-allow when profile ≠ Hermes.
        if suite.track == "b":
            require_hermes = False
        report = check_suite_benchmark_posture(
            suite_name,
            require_hermes=require_hermes,
            require_modernbert=False,
        )
        if getattr(args, "json", False):
            _print(report)
        else:
            print(report.get("markdown", ""))
            for err in report.get("errors") or []:
                print(f"ERROR: {err}", file=sys.stderr)
        return 0 if report.get("ok") else 1

    if getattr(args, "print_loop", False):
        print(suite_shell_loop(suite, job_mode=getattr(args, "mode", None) or "endpoint"))
        return 0

    if getattr(args, "execute", False):
        # Chain each config via the existing start path; with --teardown the app is stopped
        # from a finally block, so an error or Ctrl+C mid-chain still tears it down.
        mode = getattr(args, "mode", None) or "endpoint"
        teardown = (getattr(args, "teardown", False)
                    and not any(getattr(args, flag, False) for flag in ("dry_run", "mock", "offline")))
        rc = 0
        try:
            for cfg in suite.configs:
                print(f"=== suite {suite.suite_id}: {cfg} ===", flush=True)
                ns = argparse.Namespace(**vars(args))
                ns.config = str(cfg)
                ns.suite = None
                ns.mode = mode
                ns.watch = True
                ns.live = True if getattr(args, "live", False) else getattr(args, "live", False)
                # Prefer live when execute unless mock/offline explicitly set.
                if not getattr(args, "mock", None) and not getattr(args, "offline", False):
                    ns.live = True
                rc = _cmd_run_start(ns)
                if rc != 0:
                    print(
                        f"error: suite stopped after {cfg} (rc={rc}); "
                        + ("tearing the app down" if teardown
                           else "app left warm — fix and resume, or teardown manually"),
                        file=sys.stderr,
                    )
                    return rc
        except BaseException:
            if teardown:
                print(f"error: suite {suite.suite_id} interrupted; tearing the app down", file=sys.stderr)
            raise
        finally:
            if teardown:
                torn = _suite_teardown(suite, local=bool(getattr(args, "local", False)))
                rc = rc or torn
        if getattr(args, "dry_run", False):
            print(f"suite {suite.suite_id} planned — no jobs executed")
        elif getattr(args, "mock", False) or getattr(args, "offline", False):
            print(f"suite {suite.suite_id} complete — offline/mock mode; no app teardown performed")
        elif teardown and rc == 0:
            print(f"suite {suite.suite_id} complete — teardown checks finished")
        elif teardown:
            print(f"suite {suite.suite_id} complete — teardown failed; stop the app by hand", file=sys.stderr)
        else:
            print(f"suite {suite.suite_id} complete — teardown with ./deploy/teardown_vllm.sh (do not teardown between configs)")
        return rc

    if getattr(args, "json", False):
        _print(
            {
                "suite_id": suite.suite_id,
                "track": suite.track,
                "title": suite.title,
                "configs": suite.config_paths_rel(),
                "scaledown_seconds": suite.scaledown_seconds,
                "warm_once": suite.warm_once,
                "modal_profile_env": suite.modal_profile_env,
                "modal_profile_default": suite.modal_profile_default,
                "resolved_modal_profile": suite.resolve_modal_profile(),
                "rationale": suite.rationale,
                "shell_loop": suite_shell_loop(suite),
            }
        )
        return 0

    print(suite_runbook_md(suite))
    return 0

def _cmd_modernbert_help(args) -> int:
    print("Use: sandbox modernbert status | eval [--sample N] [--json]")
    return 0


def _cmd_modernbert_status(args) -> int:
    from mailroom_sandbox.modernbert import feeder_status

    status = feeder_status()
    _print(status)
    return 0 if status.get("ok") else 1


def _cmd_modernbert_eval(args) -> int:
    from mailroom_sandbox.modernbert import (
        append_experiment_log_from_eval,
        run_modernbert_eval,
        serving_record_from_eval,
    )

    report = run_modernbert_eval(
        sample=int(args.sample),
        seed=int(args.seed),
        subset=str(args.subset),
        checkpoint=args.checkpoint,
    )
    record = serving_record_from_eval(report)
    log_path = None
    if getattr(args, "append_log", False):
        log_path = append_experiment_log_from_eval(report)
    out = {"report": report, "serving_record": record, "experiment_log": str(log_path) if log_path else None}
    if getattr(args, "json", False):
        _print(out)
    else:
        print(
            f"ModernBERT n={record.get('n')} doc_type_acc="
            f"{(record.get('scores') or {}).get('doc_type_accuracy')} "
            f"e2e_s/doc={record.get('e2e_latency_seconds')} "
            f"$/doc={record.get('cost_per_document')}"
        )
        _print(out)
    return 0


def _cmd_modal_matrix_help(args) -> int:
    print(
        "Use: sandbox modal-matrix list | show <model> | env [<model>] [--gpu GPU]\n"
        "Default catalog row: Qwen/Qwen3.5-9B @ L4 (fp8); frozen specialist suite: Qwen/Qwen3-8B @ L4\n"
        'Swap: eval "$(sandbox modal-matrix env Qwen/Qwen3-8B-AWQ)" && '
        "modal deploy deploy/modal_vllm.py --strategy recreate"
    )
    return 0


def _cmd_modal_matrix_list(args) -> int:
    """List the Modal vLLM matrix models (table, or JSON with --json); the app default is starred."""
    from mailroom_sandbox.modal_matrix import DEFAULT_MODAL_MODEL, list_modal_models

    rows = list_modal_models()
    if getattr(args, "json", False):
        _print({"models": rows})
    else:
        print(f"{'default':8} {'gpu':14} {'quant':8} {'ctx':6} {'tp':3} model")
        for row in rows:
            flag = "*" if row.get("default") else " "
            print(
                f"{flag:8} {str(row.get('gpu') or '-'):14} "
                f"{str(row.get('quantization') or '-'):8} "
                f"{str(row.get('max_model_len') or '-'):6} "
                f"{str(row.get('tp_size') or 1):3} {row['model']}"
            )
        print(
            f"\n* = app default {DEFAULT_MODAL_MODEL}; the frozen specialist cost-eval posture is "
            "Qwen/Qwen3-8B (sandbox runbook show l4-qwen3-8b)"
        )
    return 0


def _resolve_modal_row(args) -> dict:
    """Resolve a matrix row; an unknown model or GPU is a usage error, not a traceback."""
    from mailroom_sandbox.modal_matrix import resolve_modal_row

    try:
        return resolve_modal_row(getattr(args, "model", None), gpu_override=args.gpu)
    except (KeyError, ValueError) as exc:
        raise CLIUsageError(exc.args[0] if exc.args else str(exc)) from exc


def _cmd_modal_matrix_show(args) -> int:
    """Show one Modal matrix row with its env exports and cutover hints (JSON with --json)."""
    from mailroom_sandbox.modal_matrix import cutover_hints

    resolved = _resolve_modal_row(args)
    if getattr(args, "json", False):
        _print({**resolved, "hints": cutover_hints(resolved)})
    else:
        print(f"model:          {resolved['model']}")
        print(f"gpu:            {resolved['gpu']}")
        print(f"quantization:   {resolved['quantization'] or '(none / bf16 or auto-FP8)'}")
        print(f"max_model_len:  {resolved['max_model_len']}")
        print(f"tp_size:        {resolved['tp_size']}")
        print(f"default_posture:{resolved['is_default']}")
        if resolved.get("notes"):
            print(f"notes:          {resolved['notes']}")
        print("env:")
        for k, v in resolved["env"].items():
            print(f"  export {k}={v}")
        print("hints:")
        for h in cutover_hints(resolved):
            print(f"  - {h}")
    return 0


def _cmd_modal_matrix_env(args) -> int:
    from mailroom_sandbox.modal_matrix import env_exports

    _resolve_modal_row(args)
    sys.stdout.write(env_exports(args.model, gpu_override=args.gpu))
    return 0


def _run_load_spec(args) -> tuple[object, Path]:
    """Return a run spec with CLI overrides and its resolved config path.

    Per-agent and per-role CLI choices win over the YAML selections.
    Raises SystemExit when ``--config`` is absent; loading and override
    validation errors propagate.
    """
    config = getattr(args, "config", None)
    if not config:
        raise SystemExit("run commands need --config <run.yaml>")
    from mailroom_sandbox.job.spec import load_run_spec

    spec = load_run_spec(config)
    if getattr(args, "model", None):
        spec.engine.model = args.model
    cli_models = _agent_models(args)
    if cli_models:
        spec.agent_models = {**getattr(spec, "agent_models", {}), **cli_models}
    if getattr(args, "agent_routes", None):
        from mailroom_sandbox.agent_routes import parse_routes
        spec.agent_routes = {**spec.agent_routes, **parse_routes(args.agent_routes)}
    if getattr(args, "agent_knobs", None):
        from mailroom_sandbox.job.spec import parse_agent_knob_assignments

        try:
            parsed = parse_agent_knob_assignments(args.agent_knobs)
        except ValueError as exc:
            raise CLIUsageError(str(exc)) from exc
        merged = {name: dict(knobs) for name, knobs in spec.agent_knobs.items()}
        if not merged:
            # A posture-managed run has no YAML knobs. One CLI key must not
            # replace the posture's other budgets.
            from mailroom_sandbox.job.specialist_posture import agent_knobs_for_run

            posture = agent_knobs_for_run(getattr(spec, "run_id", None)) or {}
            merged = {name: dict(knobs) for name, knobs in posture.items() if isinstance(knobs, dict)}
        for name, knobs in parsed.items():
            merged.setdefault(name, {}).update(knobs)
        try:
            spec = type(spec).model_validate({**spec.model_dump(by_alias=True), "agent_knobs": merged})
        except ValueError as exc:
            errors = getattr(exc, "errors", None)
            message = errors()[0]["msg"].removeprefix("Value error, ") if callable(errors) else str(exc)
            raise CLIUsageError(f"--agent-knob: {message}") from exc
    if getattr(args, "target", None):
        # Re-validate so the CLI target gets the same task check and normalization as the YAML.
        try:
            spec = type(spec).model_validate({**spec.model_dump(by_alias=True), "target": args.target})
        except ValueError as exc:
            errors = getattr(exc, "errors", None)
            message = errors()[0]["msg"].removeprefix("Value error, ") if callable(errors) else str(exc)
            raise CLIUsageError(f"--target: {message}") from exc
    cli_versions = getattr(args, "prompt_versions", None)
    if cli_versions:
        # --prompt-version wins per role over the spec's prompt.versions; the merged
        # selection is part of spec_hash, so the lock names it.
        from mailroom_sandbox.prompt_versions import merge_into_spec_prompt

        spec.prompt = merge_into_spec_prompt(spec.prompt, cli_versions)
    return spec, Path(config).resolve()


def _run_id_required(args) -> str:
    """Return ``--run-id`` or the id embedded in ``--config``."""
    run_id = getattr(args, "run_id", None) or ""
    if not run_id and getattr(args, "config", None):
        from mailroom_sandbox.job.spec import load_run_spec

        run_id = load_run_spec(args.config).run_id
    if not run_id:
        raise SystemExit("--run-id <id> is required here (or pass --config <run.yaml>)")
    return run_id


# Preflight refusals are exit 3 — an operator must decide (re-lock, or name the
# takeover). Any other non-prepared status is exit 1: something is broken.
_REFUSAL_STATUSES = {"drift_refused", "foreign_store_refused", "busy_refused"}


def _require_expanded_inputs(args, spec) -> bool:
    """True when the CLI flag or the run YAML asks preflight to verify expanded inputs."""
    return bool(
        getattr(args, "require_expanded_inputs", False)
        or getattr(getattr(spec, "job", None), "require_expanded_inputs", False)
    )


def _cmd_run_preflight(args) -> int:
    """Run job preflight and print the lock report."""
    from mailroom_sandbox.job import preflight

    spec, config_path = _run_load_spec(args)
    report = preflight.preflight(
        spec,
        run_id=getattr(args, "run_id", None) or "",
        config_path=config_path,
        offline=bool(getattr(args, "offline", False)),
        force=bool(getattr(args, "force", False)),
        dry_run=bool(getattr(args, "dry_run", False)),
        live=False,
        require_expanded_inputs=_require_expanded_inputs(args, spec),
    )
    if report.get("status") == "prepared" and getattr(args, "live", False) and not getattr(args, "dry_run", False):
        from mailroom_sandbox.job.checkpoint import RunStore
        from mailroom_sandbox.job.spec import run_dir
        from mailroom_sandbox.job.spend import authorize

        store = RunStore(run_dir(report["run_id"]))
        authorize(store, initials=getattr(args, "initials", None), probe=True)
        probe = preflight.probe_engine(spec)
        report["checks"].append({"name": "live_engine", **probe})
        if not probe.get("ok"):
            report["status"] = "failed"
        else:
            measurement = preflight.record_cold_boot(store, probe, run_id=report["run_id"])
            if measurement is not None:
                report["cold_boot_seconds"] = measurement["cold_boot_seconds"]
                report["cold_boot_path"] = str(store.cold_boot_path)
    _print(report)
    if report.get("status") == "prepared":
        return 0
    return 3 if report.get("status") in _REFUSAL_STATUSES else 1


def _refuse_modal_max_items(args, mode: str, task: str | None = None) -> None:
    """Refuse an item cap nothing would apply, since accepting one would run the whole paid job.

    The Modal worker has no item cap, and a whole-run task (everything but the per-item
    ``sorter``) scores every locked row in one delegated call.
    """
    if getattr(args, "max_items", None) is None:
        return
    if mode == "modal":
        raise CLIUsageError("--max-items is not applied by the Modal worker; lower dataset.limit in the run config")
    from mailroom_sandbox.job.runner import PER_ITEM_TASKS

    if task and task not in PER_ITEM_TASKS:
        raise CLIUsageError(f"--max-items is not applied by task {task!r}, which runs every locked row; "
                            "lower dataset.limit or point the run config at a smaller dataset")


def _rescore_execution_refusal(store) -> str | None:
    """The reason a rescore directory cannot be started, resumed, or dispatched."""
    from mailroom_sandbox.job.checkpoint import RescoreNotExecutable, refuse_rescore_execution

    try:
        refuse_rescore_execution(store)
    except RescoreNotExecutable as exc:
        return str(exc)
    return None


def _cmd_run_start(args) -> int:
    """Lock a run via preflight, then start it locally or on Modal."""
    from mailroom_sandbox.job import preflight
    from mailroom_sandbox.job import remote as job_remote
    from mailroom_sandbox.job.checkpoint import RunStore
    from mailroom_sandbox.job.spec import run_dir

    spec, config_path = _run_load_spec(args)
    if getattr(args, "mock", None) is not None or getattr(args, "local", None) is not None:
        spec.job.mock = bool(args.mock)
    if getattr(args, "mode", None):
        spec.job.mode = args.mode
    _refuse_modal_max_items(args, getattr(args, "mode", None) or spec.job.mode, spec.task)
    report = preflight.preflight(
        spec,
        run_id=getattr(args, "run_id", None) or "",
        config_path=config_path,
        offline=bool(getattr(args, "offline", False)),
        force=bool(getattr(args, "force", False)),
        dry_run=bool(getattr(args, "dry_run", False)),
        live=False,
        require_expanded_inputs=_require_expanded_inputs(args, spec),
    )
    if report.get("status") != "prepared":
        _print(report)
        return 3 if report.get("status") in _REFUSAL_STATUSES else 1
    run_id = report["run_id"]
    if getattr(args, "dry_run", False):
        _print({"run_id": run_id, "state": "dry_run"})
        return 0
    store = RunStore(run_dir(run_id))
    store.verify_generation()
    refused = _rescore_execution_refusal(store)
    if refused:
        _print({"run_id": run_id, "status": "refused", "detail": refused})
        return 1
    from mailroom_sandbox.job.spend import authorize

    authorize(store, initials=getattr(args, "initials", None), probe=bool(getattr(args, "live", False)),
              ledger={"action": "start", "config": config_path})
    if getattr(args, "live", False):
        probe = preflight.probe_engine(spec)
        if not probe.get("ok"):
            _print({"run_id": run_id, "state": "engine_unreachable", **probe})
            return 1
        preflight.record_cold_boot(store, probe, run_id=run_id)
    mode = getattr(args, "mode", None) or spec.job.mode
    follow = spec.task == "pipeline"  # a launched pipeline run gets the watcher and its results
    if mode == "modal":
        # DMR-048: default live probe before firing — a stale VLLM_BASE_URL
        # used to lock 'prepared' and fail at item 0 on the worker. Skipped
        # for mock runs and explicit --offline runs.
        if not spec.job.mock and not getattr(args, "offline", False):
            from mailroom_sandbox.job import preflight as _pf

            probe = _pf.probe_engine(spec)
            if not probe.get("ok"):
                _print(
                    {
                        "run_id": run_id,
                        "state": "engine_unreachable",
                        "reason": probe.get("reason"),
                        "base_url": probe.get("base_url"),
                    }
                )
                return 1
            _pf.record_cold_boot(store, probe, run_id=run_id)
        remote_action = job_remote.ensure_running(store)
        _print(remote_action)
        auto = follow and not getattr(args, "no_watch", False) and _interactive()
        if not (getattr(args, "watch", False) or auto):
            if follow:
                print(f"follow it: sandbox run status --run-id {run_id} --watch · results when it ends: "
                      f"sandbox run results {run_id} --wait", file=sys.stderr)
            return 0
        rc = _watch_remote(store, args)
        if follow and store.terminal() and not getattr(args, "no_results", False):
            _print_results(store)
        return rc
    if follow and not getattr(args, "no_watch", False) and _interactive():
        return _launch_and_watch(store, args)
    summary = _run_endpoint(store, args)
    _print(summary)
    if follow and not getattr(args, "no_results", False):
        _print_results(store)
    return _endpoint_exit(summary)


LAUNCH_LOG = "launch.log"


def _endpoint_exit(summary: dict) -> int:
    return 0 if summary.get("state") == "done" else 2 if summary.get("state") == "paused" else 1


def _interactive() -> bool:
    """A person at a terminal: both ends are TTYs (nohup, CI and agent shells are not)."""
    return sys.stdin.isatty() and sys.stdout.isatty()


def _print_results(store, *, build_report: bool = True) -> None:
    """Store, interpret and print one run's results; a failure here never fails the run.

    Printed to stderr: `run start` keeps stdout for its JSON summary.
    """
    from mailroom_sandbox.job import run_results as rr

    try:
        results, findings, stored = rr.finish(store, build_report=build_report)
    except Exception as exc:  # noqa: BLE001 — the run already ended; say how to retry
        print(f"warning: results step failed ({type(exc).__name__}: {exc}); "
              f"retry with: sandbox run results {store.run_id}", file=sys.stderr)
        return
    print(rr.render(results, findings, on=_pl_color(sys.stderr)), file=sys.stderr)
    _print_stored(stored, stream=sys.stderr)


def _pl_color(stream) -> bool:
    from mailroom_sandbox.tui import pretty_log as pl

    return pl.use_color(stream)


def _print_stored(stored: dict, *, stream=None) -> None:
    stream = stream or sys.stdout
    print(f"results stored: {stored['results_md']} (and {Path(stored['results_json']).name})", file=stream)
    report = stored.get("report") or {}
    if report.get("paths"):
        print(f"report tree refreshed: {', '.join(report['paths'])}", file=stream)
    elif report.get("skipped"):
        print(f"report tree not built: {report['skipped']}", file=stream)


def _launch_and_watch(store, args) -> int:
    """Run the locked job in a detached process and watch it here; print its results when it ends.

    The run belongs to the child (its own session, output in ``launch.log``), so closing the
    watcher with Ctrl+C, or closing the terminal, leaves the run going.
    """
    import mailroom_sandbox
    from mailroom_sandbox import watch as watch_mod
    from mailroom_sandbox import watch_target as wt

    log = store.dir / LAUNCH_LOG
    cmd = [sys.executable, "-m", "mailroom_sandbox.cli", "run", "_exec", "--run-id", store.run_id]
    if getattr(args, "max_items", None):
        cmd += ["--max-items", str(args.max_items)]
    if getattr(args, "no_results", False):
        cmd.append("--no-results")
    env = dict(os.environ)
    # The child must run this same code (a worktree's .venv can otherwise import the main checkout).
    src = str(Path(mailroom_sandbox.__file__).resolve().parents[1])
    env["PYTHONPATH"] = os.pathsep.join([src, *[p for p in env.get("PYTHONPATH", "").split(os.pathsep) if p]])
    env["NO_COLOR"] = "1"
    with open(log, "ab") as fh:
        child = subprocess.Popen(cmd, stdin=subprocess.DEVNULL, stdout=fh, stderr=subprocess.STDOUT,
                                 start_new_session=True, env=env, cwd=str(repo_root()))
    print(f"launched {store.run_id} (pid {child.pid}); its output goes to {log}", file=sys.stderr)
    print("opening the watcher; Ctrl+C closes it and the run keeps going", file=sys.stderr)
    lock = store.read_lock() or {}
    cap = (lock.get("job") or {}).get("api_cost_cap_usd") or (lock.get("job") or {}).get("cost_cap_usd") or 5.0
    target = wt.resolve_target(store.run_id)
    watch_mod.watch(resolve=target.resolve, ledger=None, cap_usd=float(cap), logs=True, interval=1.0,
                    campaign_path=target.campaign, until=lambda: child.poll() is not None)
    if child.poll() is None:
        print(f"{store.run_id} is still running (pid {child.pid}). Watch again: sandbox watch {store.run_id} · "
              f"results when it ends: sandbox run results {store.run_id} --wait", file=sys.stderr)
        return 0
    summary = store.summary()
    _print({k: summary.get(k) for k in ("run_id", "state", "cursor", "total", "ok", "errors")})
    if not getattr(args, "no_results", False):
        _show_stored_results(store)
    return _endpoint_exit(summary)


def _show_stored_results(store) -> None:
    """Print the results the run's own process stored, or store them now if it could not."""
    from mailroom_sandbox.job import run_results as rr

    path = store.dir / rr.RESULTS_JSON
    if not path.is_file():
        _print_results(store)
        return
    payload = json.loads(path.read_text(encoding="utf-8"))
    print(rr.render(payload, payload.get("findings") or [], on=_pl_color(sys.stderr)), file=sys.stderr)
    print(f"results stored: {store.dir / rr.RESULTS_MD} (and {rr.RESULTS_JSON})", file=sys.stderr)


def _cmd_run_exec(args) -> int:
    """The detached half of ``run start``: execute an already-signed run, then store its results.

    Refuses without the launch's current spend receipt; it never asks for initials.
    """
    from mailroom_sandbox.job.checkpoint import RunStore
    from mailroom_sandbox.job.spec import run_dir
    from mailroom_sandbox.job.spend import authorize

    store = RunStore(run_dir(_run_id_required(args)))
    store.verify_generation()
    authorize(store, initials=None)
    summary = _run_endpoint(store, args)
    _print(summary)
    if not getattr(args, "no_results", False):
        from mailroom_sandbox.job import run_results as rr

        try:
            results, findings, stored = rr.finish(store)
            print(rr.render(results, findings, on=False))
            _print_stored(stored)
        except Exception as exc:  # noqa: BLE001 — logged; the launching terminal recomputes
            print(f"warning: results step failed ({type(exc).__name__}: {exc})")
    return _endpoint_exit(summary)


def _cmd_run_results(args) -> int:
    """`sandbox run results RUN`: store, interpret and print a run's results (no model calls)."""
    from mailroom_sandbox.job import run_results as rr
    from mailroom_sandbox.job.checkpoint import RunStore
    from mailroom_sandbox.job.spec import run_dir

    if getattr(args, "run", None):
        args.run_id = args.run
    store = RunStore(run_dir(_run_id_required(args)))
    if not store.read_lock():
        _print({"run_id": store.run_id, "error": "no locked run found"})
        return 1
    remote = bool((store.read_checkpoint() or {}).get("remote"))
    if getattr(args, "wait", False) and remote and not store.terminal():
        # A Modal run's local checkpoint stays ``running`` until something reads the remote state
        # and finalizes it, so a local poll would wait forever after the worker ends.
        _watch_remote(store, args)
    elif getattr(args, "wait", False):
        while not store.terminal():
            cp = store.read_checkpoint() or {}
            print(f"waiting for {store.run_id}: {cp.get('state')} {cp.get('cursor')}/{cp.get('total')}",
                  file=sys.stderr, flush=True)
            time.sleep(RESULTS_POLL_S)
    if not store.terminal():
        print(f"note: {store.run_id} has not ended ({store.state()}); these results are partial", file=sys.stderr)
    results, findings, stored = rr.finish(store, build_report=not getattr(args, "no_report", False))
    if getattr(args, "json", False):
        _print({**results, "findings": findings, "stored": stored})
    else:
        print(rr.render(results, findings))
        _print_stored(stored)
    return 0


RESULTS_POLL_S = 15.0


def _run_endpoint(store, args) -> dict:
    from mailroom_sandbox.job import otel, runner
    from mailroom_sandbox.tui.session import MailroomConsole, run_event_handler

    console = MailroomConsole()
    lock = store.read_lock() or {}
    task = str(lock.get("task") or "")
    console.run_banner(run_id=store.run_id, task=task, subtitle="sandbox run · endpoint")
    console.phase("PREFLIGHT", "lock verified · scoring dataset")
    on_event = run_event_handler(console)

    tracer = _endpoint_tracer(store.run_id, lock)
    try:
        with store.acquire(), otel.job_span(
            tracer,
            "job.run",
            run_id=store.run_id,
            task=task,
            model=str((lock.get("engine") or {}).get("model") or ""),
        ) as run_span:
            summary = runner.run_job(
                store,
                mock=None,
                dry_run=False,
                max_items=getattr(args, "max_items", None),
                tracer=tracer,
                on_event=on_event,
            )
            for key in ("state", "cursor", "total", "ok", "errors"):
                if summary.get(key) is not None:
                    run_span.set_attribute(f"job.{key}", summary[key])
    finally:
        otel.flush_tracer(tracer)
    local_path = getattr(tracer, "sandbox_local_path", None)
    if local_path is not None and Path(local_path).is_file():
        summary.setdefault("trace_local_path", str(local_path))
    state = str(summary.get("state") or "unknown")
    detail = f"{summary.get('cursor', summary.get('ok', ''))}/{summary.get('total', '')} {task}".strip()
    console.complete(state=state, summary=detail)
    return summary


def _endpoint_tracer(run_id: str, lock: dict):
    """Tracer for an endpoint-mode run: the locked sink plus the local span mirror."""
    from mailroom_sandbox.job import otel

    trace_block = lock.get("trace") or {}
    try:
        sink_cfg = otel.resolve_sink(
            sink=trace_block.get("sink", "none"),
            otlp=bool(trace_block.get("otlp", True)),
            endpoint=trace_block.get("endpoint"),
            environment=trace_block.get("environment", "pilot"),
            service_name="sandbox-job",
            run_id=run_id,
            tags=trace_block.get("tags") or ["sandbox", "job"],
        )
    except ValueError as exc:
        print(f"warning: trace sink unusable ({exc}); local span mirror only")
        sink_cfg = otel.resolve_sink(sink="none", run_id=run_id)
    return otel.configure_tracing(sink_cfg, local_path=otel.local_trace_path(run_id))


def _finalize_remote(store) -> bool:
    """Pull terminal artifacts and append records matching the local generation.

    Return False for a reported transfer/validation failure, True otherwise.
    Store validation, JSON parsing, and local log write errors propagate.
    """
    from mailroom_sandbox.eval import experiment_log
    from mailroom_sandbox.job import remote as job_remote

    rc, err = job_remote.pull_run_dir(store)
    if rc != 0:
        print(
            f"warning: could not pull remote run dir: {err} — check `modal token new` "
            f"and `modal volume ls {job_remote.VOLUME_NAME}`"
        )
        return False
    record_path = store.dir / "experiment_log.jsonl"
    if record_path.is_file():
        for line in record_path.read_text(encoding="utf-8").splitlines():
            if line.strip():
                from mailroom_sandbox.job.evidence import record_matches

                record = json.loads(line)
                lock = store.verify_generation()
                if record_matches(record, store, lock, state=store.state()):
                    experiment_log.append(record)
    # A Modal run's terminal checkpoint is synced back as a file, so write_checkpoint never
    # closed its ledger row; close it here for both `run status` and the `--watch` paths.
    from mailroom_sandbox.job import ledger

    ledger.close_run(store)
    return True


def _watch_remote(store, args) -> int:
    """Poll remote progress and finalize terminal artifacts into the local store.

    Return 0 for a completed run or 1 for failure, failed finalization, or
    20 minutes without a heartbeat when the remote call is no longer alive.
    Store and finalization exceptions propagate.
    """
    from mailroom_sandbox.job import remote as job_remote
    from mailroom_sandbox.tui.session import MailroomConsole, remote_progress_line

    import time
    from datetime import datetime, timezone

    console = MailroomConsole()
    lock = store.read_lock() or {}
    console.run_banner(
        run_id=store.run_id,
        task=str(lock.get("task") or ""),
        subtitle="sandbox run · modal worker",
        route="INBOX → SPECIALIST → REPORT",
    )
    console.phase("DEPLOY", "remote job · state dict mirror")

    # hub#41: the watch must fail after a stall, never poll forever. A worker
    # that dies before its first state_dict.put leaves the Dict without a
    # terminal state; the heartbeat rides the payload, and the remote call
    # liveness is the second leg of the check.
    WATCH_STALL_SECONDS = 20 * 60
    last_heartbeat = time.monotonic()

    while True:
        progress = job_remote.read_progress(store)
        state = (progress or {}).get("state") or store.state() or "unknown"
        remote_progress_line(console, store.run_id, progress)
        heartbeat_at = (progress or {}).get("heartbeat_at")
        if heartbeat_at:
            try:
                ts = datetime.fromisoformat(str(heartbeat_at).replace("Z", "+00:00"))
                if ts.tzinfo is not None:
                    last_heartbeat = time.monotonic() - (datetime.now(timezone.utc) - ts).total_seconds()
            except ValueError:
                pass
        if state in {"done", "failed"}:
            if not _finalize_remote(store):
                return 1
            console.complete(state=state, summary=store.run_id)
            if state == "failed":
                error = (progress or {}).get("error") or (store.read_checkpoint() or {}).get(
                    "last_error"
                )
                trace_tail = (progress or {}).get("traceback_tail")
                print(f"run failed: {error}")
                if trace_tail:
                    print("--- worker traceback tail ---")
                    print(trace_tail)
                    print("-----------------------------")
                print(f"diagnose with: sandbox run status {store.run_id} --watch (or --config ... --force)")
            return 0 if state == "done" else 1
        if (
            time.monotonic() - last_heartbeat > WATCH_STALL_SECONDS
            and not job_remote.is_alive(store)
        ):
            print(
                f"run stalled: no heartbeat for {WATCH_STALL_SECONDS // 60} minutes and the "
                f"remote call is no longer alive (last state: {state!r}) — abandoning watch; "
                f"diagnose with: sandbox run status {store.run_id}"
            )
            return 1
        time.sleep(3.0)


def _cmd_run_routing(args) -> int:
    """Print the offline routing audit for a run store (no inference, no spend)."""
    from mailroom_sandbox.job.routing_audit import audit
    from mailroom_sandbox.job.spec import run_dir

    root = run_dir(_run_id_required(args))
    # A pipeline run writes nodes.jsonl; an isolated specialist run writes only items.jsonl, whose
    # predictions carry the chunk windows the window-rule comparison reads.
    if not any((root / name).is_file() for name in ("nodes.jsonl", "items.jsonl")):
        _print({"status": "failed", "detail": f"no nodes.jsonl or items.jsonl under {root}"})
        return 1
    _print(audit(root, target=float(args.quality_target)))
    return 0


def _cmd_run_gate(args) -> int:
    """Gate a finished run against the production bars; write ``gate.json`` and ``gate.md`` in its run dir.

    Offline: no inference, no spend. Exit 0 on PASS, 2 on FAIL, 1 when the run (or ``--prev-run-id``)
    has no dataset or never started (no ``items.jsonl``), or the gate itself errors (bad bars file,
    scorer failure), each with a JSON ``failed`` status. With ``--prev-run-id`` a run over the same documents gets the paired re-run
    check (not worse than the earlier run), any other run the step-up verdict (new documents only); either
    is folded into the verdict, so a failing comparison fails the command.
    """
    from mailroom_sandbox.job import gate, gate_compare
    from mailroom_sandbox.job.gate_render import render_markdown
    from mailroom_sandbox.job.spec import run_dir

    root = run_dir(_run_id_required(args))
    prev_id = getattr(args, "prev_run_id", None)
    prev = run_dir(prev_id) if prev_id else None
    for label, path in (("run", root), ("previous run", prev)):
        if path is not None and not (path / "dataset.jsonl").is_file():
            _print({"status": "failed", "detail": f"no dataset.jsonl under {path} ({label})"})
            return 1
        if path is not None and not (path / "items.jsonl").is_file():  # preflighted, never started
            _print({"status": "failed", "detail": f"no items.jsonl under {path} ({label} never started)"})
            return 1
    try:
        bars = gate.load_bars(Path(args.bars) if getattr(args, "bars", None) else None)
        report = _gate_with_comparison(gate, gate_compare, root, prev, bars, thresholds=getattr(args, "thresholds", False))
    except Exception as exc:  # noqa: BLE001 - a bad bars file or a scorer failure is an error, not a verdict
        _print({"status": "failed", "detail": f"gate error: {type(exc).__name__}: {exc}"})
        return 1
    (root / "gate.json").write_text(json.dumps(report, indent=2, default=str) + "\n", encoding="utf-8")
    markdown = render_markdown(report, out_dir=root.resolve())
    (root / "gate.md").write_text(markdown, encoding="utf-8")
    if getattr(args, "json", False):
        _print(report)
    else:
        print(markdown.splitlines()[0])
        print(f"wrote {root / 'gate.json'} and {root / 'gate.md'}")
    return 0 if report["verdict"]["pass"] else 2


def _gate_with_comparison(gate, gate_compare, root, prev, bars, *, thresholds: bool) -> dict:
    """The gate report of ``root``, with the re-run or step-up comparison against ``prev`` folded in."""
    report = gate.gate_report(root, bars)
    if prev is not None:
        # Same documents: a fix re-run of the slice (paired, not-worse). Otherwise: a step-up.
        if gate_compare.same_documents(prev, root):
            key, label, compare = "rerun", "re-run", gate_compare.rerun(prev, root, bars)
        else:
            key, label, compare = "step_up", "step-up", gate_compare.step_up(prev, root, bars)
        report[key] = compare
        report["verdict"]["reasons"] += [f"{label}: {r}" for r in compare["verdict"]["reasons"]
                                         if r not in report["verdict"]["reasons"]]
        report["verdict"]["pass"] = not report["verdict"]["reasons"]
    if thresholds:
        report["thresholds"] = gate_compare.threshold_evidence(root, bars)
    return report


def _cmd_run_status(args) -> int:
    """Print the local summary and available remote progress, or watch the run.

    Fetch terminal remote artifacts before reporting. Return 1 for a missing
    lock or failed finalization, otherwise 0, or the watch exit code.
    Store and remote-operation exceptions propagate.
    """
    from mailroom_sandbox.job.checkpoint import RunStore
    from mailroom_sandbox.job.spec import run_dir
    from mailroom_sandbox.job import remote as job_remote

    run_id = _run_id_required(args)
    store = RunStore(run_dir(run_id))
    try:
        store.refuse_replay()
    except RuntimeError as exc:
        raise CLIUsageError(str(exc)) from exc
    if not store.read_lock():
        _print({"run_id": run_id, "error": "no locked run found"})
        return 1
    rescore_refusal = _rescore_execution_refusal(store)
    if getattr(args, "watch", False):
        if rescore_refusal:
            _print({"run_id": run_id, "status": "refused", "detail": rescore_refusal})
            return 1
        return _watch_remote(store, args)
    remote_progress = job_remote.read_progress(store) if _job_mode(store) == "modal" else None
    if remote_progress and remote_progress.get("state") in {"done", "failed"} and not rescore_refusal:
        # Terminal remote run: sync items/checkpoints/records back locally.
        if not _finalize_remote(store):
            return 1
    summary = store.summary()
    if store.terminal():
        # Idempotent backfill for a row a sync before close_run existed left open.
        from mailroom_sandbox.job import ledger

        ledger.close_run(store)
    payload = summary
    payload["dependency_sources"] = (store.read_lock() or {}).get("dependency_sources", {})
    if remote_progress:
        payload["remote"] = remote_progress
    _print(payload)
    return 0


def _cmd_run_resume(args) -> int:
    """Resume a locked run after re-checking preflight when ``--config`` is set.

    Run-ID-only overrides must match the frozen model and prompt choices.
    Return 3 for drift or preflight refusal, 1 for missing/invalid artifacts
    or execution failure, 2 for a paused local run, and 0 for local completion
    or remote dispatch/attach. Watching returns its own exit code.
    Uncaught spec-loading and remote-operation errors propagate.
    """
    from mailroom_sandbox.job.checkpoint import RunStore
    from mailroom_sandbox.job.spec import run_dir

    # Refused before anything else: a --config --force preflight could archive the generation.
    if getattr(args, "live", False):
        raise CLIUsageError("run resume has no --live probe; use `sandbox run preflight --live` first")
    run_id = _run_id_required(args)
    store = RunStore(run_dir(run_id))
    try:
        store.refuse_replay()
    except RuntimeError as exc:
        raise CLIUsageError(str(exc)) from exc
    if not store.read_lock():
        _print({"run_id": run_id, "error": "no locked run to resume"})
        return 1
    refused = _rescore_execution_refusal(store)
    if refused:
        # Before --config --force, which can archive the derived generation, and before
        # spend authorization or Modal attach/spawn.
        _print({"run_id": run_id, "status": "refused", "detail": refused})
        return 1
    if getattr(args, "config", None):
        from mailroom_sandbox.job import preflight

        spec, config_path = _run_load_spec(args)
        report = preflight.preflight(
            spec,
            run_id=run_id,
            config_path=config_path,
            offline=bool(getattr(args, "offline", False)),
            force=bool(getattr(args, "force", False)),
            require_expanded_inputs=_require_expanded_inputs(args, spec),
        )
        if report.get("status") != "prepared":
            _print(report)
            return 3 if report.get("status") in _REFUSAL_STATUSES else 1
    # A run-id-only resume may repeat the locked choices, never alter them
    # implicitly. New choices need a config and an explicit safe generation reset.
    try:
        lock = store.verify_generation()
    except RuntimeError as exc:
        _print({"run_id": run_id, "status": "failed", "detail": str(exc)})
        return 1
    cli_model = getattr(args, "model", None)
    cli_models = _agent_models(args) or {}
    from mailroom_sandbox.agent_routes import parse_routes
    cli_routes = {name: route.model_dump() for name, route in parse_routes(getattr(args, "agent_routes", None)).items()}
    from mailroom_sandbox.prompt_versions import parse_selection, selection_from_lock

    cli_prompts = parse_selection(getattr(args, "prompt_versions", None))
    locked_prompts = selection_from_lock(store.read_prompt_lock() or {}).keys
    drifted = (
        (cli_model is not None and cli_model != (lock.get("engine") or {}).get("model"))
        or any((lock.get("agent_models") or {}).get(name) != value for name, value in cli_models.items())
        or any(locked_prompts.get(name) != value for name, value in cli_prompts.items())
        or any((lock.get("agent_routes") or {}).get(name) != value for name, value in cli_routes.items())
    )
    locked_job = lock.get("job") if isinstance(lock.get("job"), dict) else {}
    drifted = (
        drifted
        or (getattr(args, "mock", None) and not locked_job.get("mock"))
        or (getattr(args, "local", None) and locked_job.get("mock"))
        or (getattr(args, "mode", None) and ("modal" if args.mode == "modal" else "local") != _job_mode(store))
    )
    if drifted:
        _print({"run_id": run_id, "status": "drift_refused", "detail": "runtime overrides differ from the lock"})
        return 3
    _refuse_modal_max_items(args, _job_mode(store), str(lock.get("task") or "sorter"))
    from mailroom_sandbox.job.spend import authorize

    authorize(store, initials=getattr(args, "initials", None),
              ledger={"action": "resume", "config": getattr(args, "config", None)})
    if _job_mode(store) == "modal":
        from mailroom_sandbox.job import remote as job_remote

        action = job_remote.ensure_running(store)
        _print({"run_id": run_id, **action})
        if getattr(args, "watch", False):
            return _watch_remote(store, args)
        return 0
    summary = _run_endpoint(store, args)
    _print(summary)
    return 0 if summary.get("state") == "done" else 2 if summary.get("state") == "paused" else 1


def _job_mode(store) -> str:
    lock = store.read_lock() or {}
    job = lock.get("job") or {}
    if isinstance(job, dict):
        return "modal" if job.get("mode") == "modal" else "local"
    return "local"


def _cmd_run_cancel(args) -> int:
    """Request remote cancellation or cooperative cancellation of a running local job.

    Idle local runs are left without a pending request. Return 1 when no
    local lock exists, otherwise 0 after reporting the request or idle state.
    Remote cancellation and store errors propagate.
    """
    from mailroom_sandbox.job.checkpoint import RunStore
    from mailroom_sandbox.job.remote import cancel as remote_cancel
    from mailroom_sandbox.job.spec import run_dir

    run_id = _run_id_required(args)
    store = RunStore(run_dir(run_id))
    try:
        store.refuse_replay()
    except RuntimeError as exc:
        raise CLIUsageError(str(exc)) from exc
    cp = store.read_checkpoint() or {}
    if isinstance(cp.get("remote"), dict) and cp["remote"].get("call_id"):
        remote_cancel(store)
        _print({"run_id": run_id, "state": "cancel_requested"})
        return 0
    if not store.read_lock():
        _print({"run_id": run_id, "error": "no locked run to cancel"})
        return 1
    # Only a running writer can consume a pending token. Otherwise an idle
    # cancel would make the next resume pause before submitting its first row.
    active = False
    if cp.get("state") == "running":
        try:
            with store.acquire(blocking=False):
                pass
        except BlockingIOError:
            active = True
    if not active:
        _print({"run_id": run_id, "state": cp.get("state"), "detail": "no active local runner"})
        return 0
    from mailroom_sandbox.job.runner import CANCELLABLE_TASKS, _lock_task

    task = _lock_task(store)  # the runner's reading: a lock without the key runs the sorter
    if task not in CANCELLABLE_TASKS:
        # A request it never reads would only report a cancel that does not happen.
        _print({"run_id": run_id, "state": cp.get("state"),
                "error": f"task {task!r} does not read cancel requests (only {', '.join(CANCELLABLE_TASKS)} do); "
                         "stop its process instead"})
        return 1
    store.request_cancel()
    _print({"run_id": run_id, "state": "cancel_requested"})
    return 0


def _cmd_run_list(args) -> int:
    from mailroom_sandbox.job.checkpoint import list_runs
    from mailroom_sandbox.job.spec import runs_root

    _print(list_runs(runs_root()))
    return 0


def _cmd_runbook_help(args) -> int:
    print(
        "Use: sandbox runbook list | show <id> [--shell] | check | write\n"
        "Singular L4:  sandbox runbook show l4-qwen3-8b\n"
        "Improved:     sandbox runbook show improved-awq-c8\n"
        "Edit:         config/runbooks/catalog.yaml  then  sandbox runbook write"
    )
    return 0


def _cmd_runbook_list(args) -> int:
    """Print runbooks, optionally filtered by family, and return 0.

    Text lists ids, families, titles, and blocked markers; JSON also includes
    serving variants. Catalog loading and validation errors propagate.
    """
    from mailroom_sandbox.job.runbooks import get_runbook, list_runbook_ids

    ids = list_runbook_ids(family=getattr(args, "family", None))
    rows = []
    for rid in ids:
        row = get_runbook(rid)
        rows.append(
            {
                "id": rid,
                "family": row.get("family"),
                "title": row.get("title"),
                "serving": row.get("serving") or "baseline",
                "blocked": bool(row.get("blocked")),
            }
        )
    if getattr(args, "json", False):
        _print({"runbooks": rows})
    else:
        print("Runbooks (config/runbooks/catalog.yaml):")
        for row in rows:
            flag = " BLOCKED" if row["blocked"] else ""
            print(f"  {row['id']:36}  [{row['family']}]{flag}  {row['title']}")
        print("Show: sandbox runbook show l4-qwen3-8b")
    return 0


def _cmd_runbook_show(args) -> int:
    from mailroom_sandbox.job.runbooks import (
        env_exports,
        get_runbook,
        render_markdown,
        render_shell,
        resolve_runbook_id,
    )

    try:
        rid = resolve_runbook_id(args.name)
    except (KeyError, ValueError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    if getattr(args, "json", False):
        row = get_runbook(rid)
        _print(
            {
                "id": rid,
                "runbook": row,
                "env": env_exports(row),
                "shell": render_shell(rid),
            }
        )
        return 0
    if getattr(args, "shell", False):
        print(render_shell(rid), end="")
        return 0
    print(render_markdown(rid), end="")
    return 0


def _cmd_runbook_check(args) -> int:
    from mailroom_sandbox.job.runbooks import docs_are_current, verify_live_pins

    errors = verify_live_pins() + docs_are_current()
    if getattr(args, "json", False):
        _print({"ok": not errors, "errors": errors})
        return 0 if not errors else 1
    if errors:
        print("Runbook catalog check FAILED:")
        for err in errors:
            print(f"  ERROR: {err}", file=sys.stderr)
        return 1
    print("Runbook catalog check OK (pins + generated docs).")
    return 0


def _cmd_runbook_write(args) -> int:
    from mailroom_sandbox.job.runbooks import generated_dir, write_docs

    written = write_docs()
    dest = generated_dir()
    print(f"Wrote {len(written)} runbook files under {dest}")
    for path in written:
        print(f"  {path.name}")
    return 0


def _cmd_prompts_help(args):
    print(
        "Use: sandbox prompts list | sandbox prompts show <agent> [--variant X]\n"
        "     sandbox prompts list-versions [--role R] [--lineage archived|frozen|mutation] [--json]\n"
        "     sandbox prompts show <version-key> [--diff <other-key> | --memo | --json]"
    )
    return 0


def _cmd_prompts_list_versions(args) -> int:
    from mailroom_sandbox import prompt_catalog as catalog

    try:
        rows = catalog.list_versions(role=args.role, lineage=args.lineage)
    except KeyError as exc:
        print(f"error: {exc.args[0]}", file=sys.stderr)
        return 2
    if getattr(args, "json", False):
        _print(rows)
    else:
        print(catalog.format_version_table(rows))
    return 0


def _show_prompt_version(args) -> int:
    from mailroom_sandbox import prompt_catalog as catalog

    if args.diff and args.memo:
        print("error: --diff and --memo are mutually exclusive", file=sys.stderr)
        return 2
    try:
        if getattr(args, "json", False):
            _print(catalog.version_json(args.name))
            return 0
        sys.stdout.write(catalog.show_version(args.name, memo_only=args.memo, diff_against=args.diff))
    except KeyError as exc:
        print(f"error: {exc.args[0]}", file=sys.stderr)
        return 2
    return 0


def _cmd_prompts_list(args) -> int:
    from mailroom_sandbox.prompt_registry import agent_prompt_names, local_variants

    _print({"agents": agent_prompt_names(), "local_variants": local_variants()})
    return 0


def _cmd_prompts_show(args) -> int:
    from mailroom_sandbox.job.spec import PromptRef
    from mailroom_sandbox.prompt_registry import FAMILY_B_KEYS, agent_prompt_names, resolve_prompt

    name = args.name
    from mailroom_sandbox.prompt_catalog import is_version_key

    if is_version_key(name) or getattr(args, "diff", None) or getattr(args, "memo", False):
        return _show_prompt_version(args)
    if name not in agent_prompt_names():
        print(
            f"error: unknown agent {name!r} — have {sorted(agent_prompt_names())} "
            "(DMR-056: show now validates, matching prompt_lock_block's refusal)"
        )
        return 2
    variant = getattr(args, "variant", None)
    if variant:
        ref = PromptRef(source="local", file=variant)
    else:
        ref = PromptRef(source="code-default")
    resolved = resolve_prompt(name, ref, offline=bool(getattr(args, "offline", False)))
    # DMR-056: surface the registry's pinned family-B version key (sorter_v14 /
    # contracts_specialist_v33) — the lock resolves it even though code-default
    # refs carry no version of their own.
    pinned = FAMILY_B_KEYS.get(name) if not variant else None
    if pinned:
        resolved["version_key"] = pinned
    _print(resolved)
    return 0


def _cmd_metrics_help(args):
    print(
        "Use: sandbox metrics compare --runs a,b[,c] | --log | --fixture | "
        "--sorter-vs-modernbert [--runs sorter,modernbert]\n"
        "     sandbox metrics extrapolate --run <id> [--corpus-size N] "
        "[--docs-per-day D]\n"
        "     sandbox metrics serving-record --run <id> [--wall-seconds S]\n"
        "     sandbox metrics estimate-suite [--suite track-a|track-b|full] "
        "[--configs run-30-….yaml,…] [--corpus-size N]"
    )
    return 0


_DEFAULT_SPECIALIST_SUITE = (
    "config/runs/legacy/run-30-contracts-specialist.yaml",
    "config/runs/legacy/run-30-merger-specialist.yaml",
    "config/runs/legacy/run-30-corporate-records-specialist.yaml",
    "config/runs/legacy/run-30-correspondence-specialist.yaml",
    "config/runs/legacy/run-30-insurance-claims-specialist.yaml",
)


def _cmd_metrics_estimate_suite(args) -> int:
    from pathlib import Path

    from mailroom_sandbox.job import metrics
    from mailroom_sandbox.job.spec import FAMILY_CORPUS_SIZE

    paths: list[str] = []
    suite_name = (getattr(args, "suite", None) or "").strip()
    if suite_name:
        from mailroom_sandbox.job.suite import load_suite

        try:
            suite = load_suite(suite_name)
        except (FileNotFoundError, ValueError) as exc:
            print(f"error: {exc}", file=sys.stderr)
            return 1
        paths = [str(p) for p in suite.configs]
        print(
            f"# suite={suite.suite_id} track={suite.track} "
            f"scaledown={suite.scaledown_seconds} configs={len(paths)}",
            file=sys.stderr,
        )
    else:
        raw_configs = (getattr(args, "configs", None) or "").strip()
        if raw_configs:
            paths.extend(p.strip() for p in raw_configs.split(",") if p.strip())
        for p in getattr(args, "config_paths", None) or []:
            if p and str(p).strip():
                paths.append(str(p).strip())
        if not paths:
            paths = list(_DEFAULT_SPECIALIST_SUITE)

    missing = [p for p in paths if not Path(p).is_file()]
    if missing:
        print(
            "error: missing run YAML(s):\n  " + "\n  ".join(missing),
            file=sys.stderr,
        )
        return 1

    corpus = None
    if not getattr(args, "no_corpus", False):
        corpus = (
            int(args.corpus_size)
            if args.corpus_size is not None
            else FAMILY_CORPUS_SIZE
        )

    result = metrics.estimate_suite(
        paths,
        gpu_usd_per_hour_rate=getattr(args, "gpu_usd_per_hour", None),
        sec_per_doc_override=getattr(args, "sec_per_doc", None),
        cold_start_seconds=float(args.cold_start_seconds),
        scaledown_seconds=getattr(args, "scaledown_seconds", None),
        inter_run_gap_seconds=float(args.inter_run_gap_seconds),
        corpus_size=corpus,
        gen_tok_per_s=getattr(args, "gen_tok_per_s", None),
    )
    if suite_name:
        result["suite_ref"] = suite_name
    if getattr(args, "json", False):
        _print(result)
    else:
        print(result.get("markdown", ""))
    return 0


def _cmd_metrics_serving_record(args) -> int:
    from pathlib import Path

    from mailroom_sandbox.job import metrics
    from mailroom_sandbox.job.checkpoint import RunStore
    from mailroom_sandbox.job.spec import run_dir

    run_id = str(args.run_id).strip()
    store = RunStore(run_dir(run_id))
    if not store.lock_path.is_file():
        print(
            f"error: run {run_id!r} has no lock at {store.lock_path}",
            file=sys.stderr,
        )
        return 1
    if not store.load_items():
        print(
            f"error: run {run_id!r} has no items.jsonl — nothing to export",
            file=sys.stderr,
        )
        return 1
    out_path = Path(args.out) if getattr(args, "out", "") else None
    try:
        wall = getattr(args, "wall_seconds", None)
        record = metrics.serving_record_from_store(store, wall_seconds=wall)
        written = metrics.write_serving_json(store, out_path, wall_seconds=wall)
    except ValueError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    if getattr(args, "json", False):
        _print({"path": str(written), "record": record})
    else:
        print(f"wrote {written}")
    return 0


def _cmd_metrics_extrapolate(args) -> int:
    from mailroom_sandbox.job import metrics
    from mailroom_sandbox.job.checkpoint import RunStore
    from mailroom_sandbox.job.spec import FAMILY_CORPUS_SIZE, run_dir

    run_id = str(args.run_id).strip()
    store = RunStore(run_dir(run_id))
    if not store.lock_path.is_file():
        print(
            f"error: run {run_id!r} has no lock at {store.lock_path} — "
            "preflight + start a live run before extrapolating",
            file=sys.stderr,
        )
        return 1
    lock = store.read_lock() or {}
    items = store.load_items()
    if not items:
        print(
            f"error: run {run_id!r} has no items.jsonl — nothing to extrapolate",
            file=sys.stderr,
        )
        return 1
    engine = lock.get("engine") or {}
    modal = (engine.get("modal") or {}) if isinstance(engine, dict) else {}
    gpu = str(modal.get("gpu") or "").split(":")[0] or None
    rec = metrics.record_from_run(
        run_id=run_id,
        spec_hash=store.spec_hash() or "",
        task=lock.get("task", "?"),
        profile=lock.get("profile", "?"),
        model=(engine.get("model") if isinstance(engine, dict) else None) or "?",
        prompt_version=str(
            (lock.get("prompt") or {}).get("default", {}).get("source") or "code-default"
        ),
        dataset_fingerprint=(lock.get("dataset") or {}).get("sha256", "") or "",
        items=items,
        gpu=gpu,
        mock=bool((lock.get("job") or {}).get("mock")),
    )
    if not rec.get("cost_per_document") and not rec.get("gpu_cost_per_document"):
        print(
            "error: run has neither token nor GPU $/doc — refusing silent $0 "
            "extrapolation. Ensure live items record usage tokens and/or set "
            "MODAL_BILLED_GPU_SECONDS.",
            file=sys.stderr,
        )
        return 1
    corpus = int(args.corpus_size) if args.corpus_size is not None else FAMILY_CORPUS_SIZE
    result = metrics.extrapolate_cost(
        rec,
        corpus_size=corpus,
        docs_per_day=args.docs_per_day,
        docs_per_month=args.docs_per_month,
        cold_start_seconds=float(args.cold_start_seconds),
        scaledown_seconds=float(args.scaledown_seconds),
        concurrency=int(args.concurrency),
        gpu=gpu,
    )
    if getattr(args, "json", False):
        _print(result)
    else:
        print(result.get("markdown", ""))
    return 0


def _cmd_metrics_compare(args) -> int:
    from mailroom_sandbox.job import metrics

    if getattr(args, "sorter_vs_modernbert", False):
        return _cmd_metrics_sorter_vs_modernbert(args)

    if getattr(args, "fixture", False):
        from mailroom_sandbox.datasets import load_cost_compare_fixtures
        from mailroom_sandbox.eval.serving_parity import score_cost_compare

        fixtures = load_cost_compare_fixtures()
        if not any(fixtures.get(k) for k in ("local", "modal", "api")):
            print("error: cost-compare fixture missing or empty", file=sys.stderr)
            return 1
        result = score_cost_compare(fixtures)
        if getattr(args, "json", False):
            _print(result)
        else:
            print(result.get("markdown", ""))
        return 0 if result.get("parity_ok") else 2

    records = []
    if getattr(args, "log", False):
        from mailroom_sandbox.eval import experiment_log

        records = list(experiment_log.load())
    else:
        from mailroom_sandbox.job.checkpoint import RunStore
        from mailroom_sandbox.job.spec import run_dir

        run_ids = [x.strip() for x in getattr(args, "runs", "").split(",") if x.strip()]
        if not run_ids:
            raise SystemExit("metrics compare needs --runs a,b,c")
        for run_id in run_ids:
            store = RunStore(run_dir(run_id))
            if not store.lock_path.is_file():
                print(
                    f"error: run {run_id!r} has no lock file at {store.lock_path} — "
                    f"nothing was preflighted for it; refusing to compare a "
                    f"garbage '?' record",
                    file=sys.stderr,
                )
                return 1
            store.read_lock()  # a corrupt/missing lock still surfaces here
            # Use the same source as the cards: the run's own container-telemetry
            # window x replicas x rate. Calling record_from_run directly leaves
            # billed_window_seconds unset, which falls back to the latency SUM —
            # a busy-time lower bound the cost doc itself warns OVERCOUNTS at
            # concurrency > 1 (it read 1.91 USD against 0.27 USD of real spend).
            rec = metrics.serving_record_from_store(store)
            records.append(rec)
    result = metrics.compare(records)
    if getattr(args, "json", False):
        _print(result)
    else:
        print(result.get("markdown", ""))
    return 0


def _cmd_metrics_sorter_vs_modernbert(args) -> int:
    """Compare LLM sorter vs ModernBERT from fixtures or two run stores."""
    from mailroom_sandbox.datasets import load_sorter_vs_modernbert_fixtures
    from mailroom_sandbox.job import metrics

    def _scores_from_items(items: list) -> dict | None:
        pairs = [
            (str(i.get("expected") or ""), str(i.get("predicted") or ""))
            for i in items
            if i.get("ok", True) is not False and i.get("predicted") not in (None, "")
        ]
        if not pairs:
            return None
        from mailroom_sandbox.eval import scoring as sc

        return sc.score_classification([e for e, _ in pairs], [p for _, p in pairs])

    run_ids = [x.strip() for x in getattr(args, "runs", "").split(",") if x.strip()]
    if len(run_ids) >= 2:
        from mailroom_sandbox.job.checkpoint import RunStore
        from mailroom_sandbox.job.spec import run_dir

        stores = []
        for run_id in run_ids[:2]:
            store = RunStore(run_dir(run_id))
            if not store.lock_path.is_file():
                print(
                    f"error: run {run_id!r} has no lock — refusing sorter vs ModernBERT compare",
                    file=sys.stderr,
                )
                return 1
            lock = store.read_lock() or {}
            engine = lock.get("engine") or {}
            modal = (engine.get("modal") or {}) if isinstance(engine, dict) else {}
            gpu = str(modal.get("gpu") or "").split(":")[0] or None
            items = store.load_items()
            stores.append(
                metrics.record_from_run(
                    run_id=run_id,
                    spec_hash=store.spec_hash() or "",
                    task=lock.get("task", "sorter"),
                    profile=lock.get("profile", "?"),
                    model=(engine.get("model") if isinstance(engine, dict) else None) or "?",
                    prompt_version=str(
                        (lock.get("prompt") or {}).get("default", {}).get("source") or "code-default"
                    ),
                    dataset_fingerprint=(lock.get("dataset") or {}).get("sha256", "") or "",
                    items=items,
                    scores=_scores_from_items(items),
                    gpu=gpu,
                )
            )
        # Heuristic: modernbert-tagged profile/model second, else order as given.
        left, right = stores[0], stores[1]
        right_blob = f"{right.get('profile')}{right.get('model')}{right.get('serving_kind')}".lower()
        if "modernbert" in right_blob or "bert" in right_blob:
            sorter_rec, mb_rec = left, right
        elif "modernbert" in f"{left.get('profile')}{left.get('model')}".lower():
            sorter_rec, mb_rec = right, left
        else:
            sorter_rec, mb_rec = left, right
    else:
        fixtures = load_sorter_vs_modernbert_fixtures()
        sorter_rec = fixtures.get("sorter") or {}
        mb_rec = fixtures.get("modernbert") or {}
        if not sorter_rec or not mb_rec:
            print(
                "error: sorter_vs_modernbert fixtures missing — expected "
                "data/fixtures/serving/sorter_vs_modernbert.json",
                file=sys.stderr,
            )
            return 1

    result = metrics.compare_sorter_vs_modernbert(sorter_rec, mb_rec)
    if getattr(args, "json", False):
        _print(result)
    else:
        print(result.get("markdown", ""))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
