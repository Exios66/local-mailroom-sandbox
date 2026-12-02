#!/usr/bin/env python3
"""Run the sorter-cmp1000 classification comparison one arm at a time, with a pause after each.

Plan: docs/design/plans/2026-12-01-sorter-cmp1000.md. Three arms classify the same 1,000 documents
(config/runs/sorter-cmp1000.ids), in this order, each billed through OpenRouter:

    1. sorter-cmp1000-rc18-haiku-5.5       anthropic/claude-haiku-5.5, LLM sorter (task: isolated)
    2. sorter-cmp1000-rc18-jev-1.14-v441   typesafe/jev-1.14, decision sorter (question set 4.4.1)
    3. sorter-cmp1000-rc18-luna-v441       openai/gpt-6-luna-decisions, decision sorter (4.4.1)

    python scripts/sorter_cmp1000.py check                  # offline pre-spend checks, no network
    python scripts/sorter_cmp1000.py status                 # each arm's state, progress and billed cost
    python scripts/sorter_cmp1000.py next --initials XX     # preflight + start the NEXT arm only, then stop
    python scripts/sorter_cmp1000.py next --dry-run         # print what `next` would run
    python scripts/sorter_cmp1000.py score [--write]        # scorecard: one arm alone, or the comparison

``next`` runs exactly one arm: it refuses while an earlier arm is unfinished, runs
``sandbox run preflight`` and then ``sandbox run start --initials`` (the spend gate; the initials
belong to the human approving the spend), prints that arm's scorecard and stops. Nothing starts the
following arm until someone runs ``next`` again, which is the pause between arms. A run that dies
mid-way is continued with ``sandbox run resume``, never restarted under a new id.

``score`` reads finished runs only (no model call). With two or more arms done it runs
``scripts/compare_sorter_arms.py`` with Haiku as arm A, the pre-registered cutoffs
(config/runs/sorter-cmp1000.cutoffs.yaml) and the runbook-v2 split; ``--write`` stores the report
under reports/campaigns/rb1/rb1-cmp1000-sorter-vs-decision/.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
from pathlib import Path
from typing import Any

import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

ARMS = (
    ("haiku", "sorter-cmp1000-rc18-haiku-5.5"),
    ("jev", "sorter-cmp1000-rc18-jev-1.14-v441"),
    ("luna", "sorter-cmp1000-rc18-luna-v441"),
)
IDS = ROOT / "config" / "runs" / "sorter-cmp1000.ids"
EXCLUDE = ROOT / "config" / "runs" / "sorter-cmp1000.exclude.ids"
CUTOFFS = ROOT / "config" / "runs" / "sorter-cmp1000.cutoffs.yaml"
SPLIT_DIR = ROOT / "config" / "splits" / "runbook-v2"
CLASSES = ("contract", "corporate_record", "correspondence", "insurance_claim", "merger_agreement")
EXPERIMENT_KEY = "rb1-cmp1000"
SLICE_SIZE = 1000
_INITIALS = re.compile(r"^[A-Z]{2,6}$")


def config_path(run_id: str, root: Path = ROOT) -> Path:
    return root / "config" / "runs" / f"{run_id}.yaml"


def _ids(path: Path) -> list[str]:
    return [line.strip() for line in path.read_text(encoding="utf-8").splitlines()
            if line.strip() and not line.startswith("#")]


def runs_root() -> Path:
    from mailroom_sandbox.job.spec import runs_root as _root

    return _root()


def arm_state(run_id: str, root: Path | None = None) -> dict[str, Any]:
    """``state`` is not_started, locked (preflight only), running, done, failed or cancelled."""
    run = (root or runs_root()) / run_id
    if not (run / "spec.lock.json").is_file():
        return {"run_id": run_id, "state": "not_started"}
    out: dict[str, Any] = {"run_id": run_id, "state": "locked"}
    checkpoint = run / "checkpoint.json"
    if checkpoint.is_file():
        data = json.loads(checkpoint.read_text(encoding="utf-8"))
        out.update(state=str(data.get("state") or "locked"), done=data.get("cursor"), total=data.get("total"),
                   last_error=data.get("last_error"))
    items = run / "items.jsonl"
    if items.is_file():
        rows = [json.loads(line) for line in items.read_text(encoding="utf-8").split("\n") if line.strip()]
        billed = [((r.get("pred") or {}).get("usage") or {}).get("cost", r.get("reported_cost_usd")) for r in rows]
        out.update(items=len(rows), failed=sum(1 for r in rows if r.get("error") or not r.get("ok")),
                   billed_usd=sum(b for b in billed if isinstance(b, (int, float)) and not isinstance(b, bool)))
    return out


def next_arm(states: list[dict[str, Any]]) -> tuple[str | None, str | None]:
    """``(run_id to start, refusal)``: the first arm not done, unless an earlier one is unfinished."""
    for state in states:
        if state["state"] == "done":
            continue
        if state["state"] in ("not_started", "locked"):
            return state["run_id"], None
        return None, (f"{state['run_id']} is {state['state']}: finish it first "
                      f"(`sandbox run resume --config {config_path(state['run_id']).relative_to(ROOT)}`)")
    return None, "every arm is done: run `score`"


# --------------------------------------------------------------------------- offline checks


def check(root: Path = ROOT) -> list[str]:
    """Problems that must be fixed before any arm spends; empty when ready. No network."""
    problems: list[str] = []
    ids, excluded = _ids(root / IDS.relative_to(ROOT)), _ids(root / EXCLUDE.relative_to(ROOT))
    if len(ids) != SLICE_SIZE or len(set(ids)) != SLICE_SIZE:
        problems.append(f"{IDS.name}: {len(set(ids))} unique ids, expected {SLICE_SIZE}")
    if set(ids) & set(excluded):
        problems.append(f"{EXCLUDE.name} excludes {len(set(ids) & set(excluded))} slice ids")
    assignments = {}
    for line in (root / SPLIT_DIR.relative_to(ROOT) / "assignments.jsonl").read_text(encoding="utf-8").splitlines():
        if line.strip():
            row = json.loads(line)
            assignments[row["id"]] = row
    if len(set(ids) | set(excluded)) != len(assignments):
        problems.append(f"slice + exclusions cover {len(set(ids) | set(excluded))} ids, the corpus has {len(assignments)}")
    sets = {assignments.get(i, {}).get("set") for i in ids}
    if sets - {"dev", "pool"}:
        problems.append(f"slice reaches sets {sorted(s for s in sets - {'dev', 'pool'} if s)}: only dev and pool are allowed")
    configs = {}
    for _, run_id in ARMS:
        path = config_path(run_id, root)
        if not path.is_file():
            problems.append(f"missing {path.relative_to(root)}")
            continue
        configs[run_id] = yaml.safe_load(path.read_text(encoding="utf-8"))
        cfg = configs[run_id]
        if cfg.get("run_id") != run_id:
            problems.append(f"{path.name}: run_id {cfg.get('run_id')!r} != {run_id!r}")
        job = cfg.get("job") or {}
        if job.get("mock"):
            problems.append(f"{run_id}: job.mock is set")
        for key in ("max_wall_seconds", "api_cost_cap_usd"):
            if not job.get(key):
                problems.append(f"{run_id}: job.{key} is required for a paid run")
        if (cfg.get("dataset") or {}).get("exclude_ids_file") != str(EXCLUDE.relative_to(ROOT)):
            problems.append(f"{run_id}: dataset.exclude_ids_file must be {EXCLUDE.relative_to(ROOT)}")
        if (cfg.get("engine") or {}).get("kind") != "openrouter":
            problems.append(f"{run_id}: engine.kind must be openrouter")
    blocks = {json.dumps(c.get("dataset"), sort_keys=True) for c in configs.values()}
    if len(blocks) > 1:
        problems.append("the arms' dataset blocks differ: every arm must draw the same documents")
    decision = [c for c in configs.values() if c.get("task") == "sorter_reviewer"]
    if len({json.dumps(c.get("reviewer", {}).get("questions")) for c in decision}) > 1:
        problems.append("the decision arms use different question sets")
    for c in decision:
        if (c.get("reviewer") or {}).get("backend") != "decisions":
            problems.append(f"{c.get('run_id')}: reviewer.backend must be decisions")
    problems += _price_problems(configs, root)
    try:
        from mailroom_sandbox import sorter_cutoffs

        cutoffs = sorter_cutoffs.load_cutoffs(root / CUTOFFS.relative_to(ROOT))
    except (OSError, ValueError) as exc:
        problems.append(f"{CUTOFFS.name}: {exc}")
    else:
        for _, run_id in ARMS:
            classes = (cutoffs.get(run_id) or {}).get("primary", {}).get("classes") or {}
            missing = [c for c in CLASSES if c not in classes]
            if missing:
                problems.append(f"{CUTOFFS.name}: {run_id} has no primary cutoff for {missing}")
    return problems


def _price_problems(configs: dict[str, dict[str, Any]], root: Path) -> list[str]:
    problems = []
    prices = (yaml.safe_load((root / "config" / "api_prices.yaml").read_text(encoding="utf-8")) or {}).get("models") or {}
    decision_models = (yaml.safe_load((root / "config" / "decision_models.yaml").read_text(encoding="utf-8"))
                       or {}).get("models") or {}
    for run_id, cfg in configs.items():
        model = (cfg.get("engine") or {}).get("model")
        if cfg.get("task") == "sorter_reviewer":
            if model not in decision_models:
                problems.append(f"{run_id}: {model} is not in config/decision_models.yaml")
            questions = (cfg.get("reviewer") or {}).get("questions")
            if not (root / "config" / "decisions" / f"{questions}.yaml").is_file():
                problems.append(f"{run_id}: question set {questions} is missing")
        elif model not in prices:
            problems.append(f"{run_id}: {model} has no price in config/api_prices.yaml")
    return problems


# --------------------------------------------------------------------------- commands


def _sandbox(*args: str) -> list[str]:
    exe = Path(sys.executable).parent / "sandbox"
    return [str(exe) if exe.exists() else "sandbox", *args]


def _env(run_id: str | None = None) -> dict[str, str]:
    # A worktree's .venv imports the main checkout; this checkout's src must win (#312).
    env = dict(os.environ)
    env["PYTHONPATH"] = os.pathsep.join([str(ROOT / "src"), *filter(None, [env.get("PYTHONPATH")])])
    env.pop("CLAUDECODE", None)
    if run_id:  # the provider that served every call: the check of the provider pin
        env.setdefault("SANDBOX_SERVED_LOG", f"data/runtime/sorter-cmp1000/served-{run_id}.jsonl")
    return env


def commands(run_id: str, initials: str) -> list[list[str]]:
    config = str(config_path(run_id).relative_to(ROOT))
    return [_sandbox("run", "preflight", "--config", config),
            _sandbox("run", "start", "--config", config, "--initials", initials)]


def scorecard(run_ids: list[str], *, write: bool = False) -> int:
    """One arm alone (its own metrics and review at its cutoffs), or the comparison of two or more."""
    if len(run_ids) >= 2:
        cmd = [sys.executable, str(ROOT / "scripts" / "compare_sorter_arms.py"), "--a", run_ids[0]]
        for b in run_ids[1:]:
            cmd += ["--b", b]
        cmd += ["--cutoffs", str(CUTOFFS), "--split-dir", str(SPLIT_DIR), "--experiment-key", EXPERIMENT_KEY]
        if write:
            cmd.append("--write")
        return subprocess.call(cmd, cwd=ROOT, env=_env())
    from mailroom_sandbox import review_scope, sorter_arms, sorter_cutoffs
    from mailroom_sandbox.experiment_splits import load_unit_table

    arm = sorter_arms.load_arm(run_ids[0])
    ids = sorted(arm.items)
    rows = sorter_arms.outcomes(arm, ids, load_unit_table(SPLIT_DIR))
    labels = sorted({arm.truth[i][0] for i in ids})
    summary = sorter_arms.arm_summary(arm, rows, labels=labels)
    spec = sorter_cutoffs.load_cutoffs(CUTOFFS)[arm.run_id]
    cost = review_scope.load_review_cost()
    summary["review"] = {
        "primary": sorter_cutoffs.review_at_cutoffs(rows, spec["primary"]["classes"], task=arm.task, cost=cost,
                                                    source=spec["primary"]["source"]),
        "sensitivity": {k: sorter_cutoffs.review_at_cutoffs(rows, v["classes"], task=arm.task, cost=cost,
                                                            source=v["source"])
                        for k, v in sorted(spec["sensitivity"].items())}}
    summary["risk_coverage"] = sorter_cutoffs.risk_coverage(rows, task=arm.task)
    report = {"arms": [summary], "labels": labels, "pairs": {}}
    c, rt = summary["cost"], summary["runtime"]
    print(f"{arm.run_id} ({arm.model}), n={summary['n']}, failed {summary['failed']}: class "
          f"{100 * (summary['class_accuracy'] or 0):.1f}%, macro-F1 {100 * (summary['class_macro_f1'] or 0):.1f}%, "
          f"subclass {100 * (summary['subclass_accuracy'] or 0):.1f}%, unit {100 * (summary['unit_accuracy'] or 0):.1f}%")
    print(f"  cost {c['accurate_total_usd']} USD ({c['accurate_basis']}), run wall {rt.get('run_wall_seconds')} s, "
          f"tokens {summary['tokens']}")
    print("\n".join(sorter_cutoffs.render(report)))
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = parser.add_subparsers(dest="cmd", required=True)
    sub.add_parser("check", help="offline pre-spend checks")
    sub.add_parser("status", help="each arm's state, progress and billed cost")
    nxt = sub.add_parser("next", help="preflight and start the next arm only, then stop")
    nxt.add_argument("--initials", help="the approving human's initials (2-6 capital letters)")
    nxt.add_argument("--dry-run", action="store_true", help="print the commands; run nothing")
    score = sub.add_parser("score", help="scorecard of the finished arms (offline)")
    score.add_argument("--write", action="store_true", help="store the comparison under reports/campaigns/rb1/")
    args = parser.parse_args(argv)

    if args.cmd == "check":
        problems = check()
        for p in problems:
            print(f"FAIL {p}")
        print("ready: no problems found" if not problems else f"{len(problems)} problem(s)")
        return 1 if problems else 0
    states = [arm_state(run_id) for _, run_id in ARMS]
    if args.cmd == "status":
        for n, s in enumerate(states, 1):
            print(f"{n}. {s['run_id']:38} {s['state']:12} items {s.get('items', 0)}/{SLICE_SIZE} "
                  f"failed {s.get('failed', 0)} billed ${s.get('billed_usd', 0.0):.4f}")
        run_id, why = next_arm(states)
        print(f"next: {run_id}" if run_id else f"next: none ({why})")
        return 0
    if args.cmd == "score":
        done = [s["run_id"] for s in states if s["state"] == "done"]
        if not done:
            print("sorter_cmp1000: no arm has finished", file=sys.stderr)
            return 2
        return scorecard(done, write=args.write)
    # next
    problems = check()
    if problems:
        print("sorter_cmp1000: fix these before spending:\n  " + "\n  ".join(problems), file=sys.stderr)
        return 2
    run_id, why = next_arm(states)
    if run_id is None:
        print(f"sorter_cmp1000: {why}", file=sys.stderr)
        return 2 if "finish it first" in (why or "") else 0
    initials = args.initials or "XX"
    if not args.dry_run and not _INITIALS.match(args.initials or ""):
        print("sorter_cmp1000: --initials (2-6 capital letters, the approving human's) is required", file=sys.stderr)
        return 2
    cmds = commands(run_id, initials)
    for cmd in cmds:
        print("$ PYTHONPATH=src " + " ".join([Path(cmd[0]).name, *cmd[1:]]))
    if args.dry_run:
        return 0
    for cmd in cmds:
        code = subprocess.call(cmd, cwd=ROOT, env=_env(run_id))
        if code != 0:
            print(f"sorter_cmp1000: `{' '.join(cmd[1:4])}` exited {code}; stopping", file=sys.stderr)
            return code
    state = arm_state(run_id)
    if state["state"] != "done":
        print(f"sorter_cmp1000: {run_id} is {state['state']}; resume it before the next arm", file=sys.stderr)
        return 1
    scorecard([run_id])
    after, _ = next_arm([arm_state(r) for _, r in ARMS])
    print(f"\nPAUSED after {run_id}. Review the scorecard above; "
          + (f"run `python scripts/sorter_cmp1000.py next --initials <XX>` to start {after}."
             if after else "every arm is done: run `python scripts/sorter_cmp1000.py score --write`."))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
