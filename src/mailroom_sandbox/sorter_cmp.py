"""rb1-cmp1000: the 1,000-document classification comparison, one arm at a time behind a smoke gate.

Plan: docs/design/plans/2026-12-01-rb1-cmp1000.md. Four arms classify the same documents, in this
order, each billed through OpenRouter:

    1. rb1-cmp1000-haiku-5.5       anthropic/claude-haiku-5.5, the production LLM sorter (task: isolated)
    2. rb1-cmp1000-qwen3.7-flash   qwen/qwen3.7-flash, the same LLM sorter on the production sorter model
    3. rb1-cmp1000-jev-1.14-v441   typesafe/jev-1.14, decision sorter (question set 4.4.1)
    4. rb1-cmp1000-luna-v441       openai/gpt-6-luna-decisions, decision sorter (question set 4.4.1)

Each has a 25-document smoke twin (``rb1-cmp1000-smoke-<arm>``) whose config differs only in the
draw, the caps and the tags. ``sandbox sorter-cmp``:

    check                    offline pre-spend checks (no network)
    status                   every arm's state, progress and billed cost; the gate; the next step
    smoke --initials XX      run the smoke arms (all, or --arms jev,luna), then the gate and the smoke reports
    gate                     re-evaluate the smoke gate from the finished smoke runs (offline)
    next --initials XX       preflight + start the NEXT full arm only, file its reports, PAUSE
    report [--stage S]       rebuild every report of a stage from finished runs (offline)

Every paid call bills the dedicated OpenRouter key ``OPENROUTER_API_KEY_SORTER_CMP`` (from the
environment or the sandbox ``.env``; never printed): ``smoke`` and ``next`` refuse without it and pass
it to the runs as ``OPENROUTER_API_KEY``.

The full arms stay locked until the smoke gate passes and is current: the configs, cutoffs and
documents it fingerprinted are unchanged, no code under src/, vendor/ or the question sets changed
since the smoke runs locked, and each full arm's lock matches its smoke twin's except for the
allowed keys. Initials belong to the human approving the spend; nothing here invents them.

Reports are filed under ``reports/campaigns/rb1/rb1-cmp1000-sorter-vs-decision/`` (the runner hook
files each run's own tree there; this module adds the gate, a report per arm, every pairwise
comparison, the all-arms comparison with figures, and a summary per stage) and the campaign
index is refreshed.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import subprocess
import sys
from dataclasses import dataclass
from itertools import combinations
from pathlib import Path
from typing import Any, Callable, Mapping, Sequence

import yaml

from mailroom_sandbox.paths import repo_root

KEY = "rb1-cmp1000"
CAMPAIGN = "rb1"
EXPERIMENT_DIR = f"{KEY}-sorter-vs-decision"
STAGES = ("smoke", "full")
CLASSES = ("contract", "corporate_record", "correspondence", "insurance_claim", "merger_agreement")
SLICE_SIZE = 1000
SMOKE_SIZE = 25
_INITIALS = re.compile(r"^[A-Z]{2,6}$")
#: The OpenRouter key dedicated to these comparisons; every paid run of this module bills it.
KEY_ENV = "OPENROUTER_API_KEY_SORTER_CMP"

# Smoke gate criteria, fixed before the smoke runs (plan, "Smoke gate").
SMOKE_MIN_CLASS_ACCURACY = 0.60   # a sanity floor that catches a broken parser or prompt; not a quality claim
COST_HEADROOM = 0.80              # the projected full-run bill must stay under 80% of the arm's api_cost_cap_usd
WALL_HEADROOM = 0.50              # the projected full-run wall time must stay under half of max_wall_seconds

# Keys a smoke config (and its lock) may differ from its full arm in.
SMOKE_ONLY_KEYS = (("run_id",), ("dataset", "exclude_ids_file"), ("dataset", "exclude_ids_sha256"),
                   ("dataset", "limit"), ("job", "max_wall_seconds"), ("job", "api_cost_cap_usd"),
                   ("trace", "tags"))
# Lock blocks that must match between a smoke run and its full arm.
LOCK_KEYS = ("task", "profile", "engine", "prompt_text_sha", "agent_models", "agent_knobs", "effective_confidence",
             "vendor_hotfixes", "scoring_hotfixes", "dependency_sources", "versions", "reviewer", "spec_core")
# Paths whose change after the smoke invalidates it (code, vendored trees, question sets, pins, overlay).
CODE_PATHS = ("src", "vendor", "config/decisions", "config/provider_pins.yaml", "config/taxonomy.overlay.yaml")


@dataclass(frozen=True)
class ArmDef:
    suffix: str
    label: str
    model: str
    short: str
    task: str

    def run_id(self, stage: str) -> str:
        return f"{KEY}-smoke-{self.suffix}" if stage == "smoke" else f"{KEY}-{self.suffix}"


ARMS = (ArmDef("haiku-5.5", "Haiku 5.5 (LLM sorter)", "anthropic/claude-haiku-5.5", "haiku", "isolated"),
        ArmDef("qwen3.7-flash", "qwen3.7-flash (LLM sorter)", "qwen/qwen3.7-flash", "qwen", "isolated"),
        ArmDef("jev-1.14-v441", "jev-1.14 (decision sorter, 4.4.1)", "typesafe/jev-1.14", "jev", "sorter_reviewer"),
        ArmDef("luna-v441", "Luna (decision sorter, 4.4.1)", "openai/gpt-6-luna-decisions", "luna", "sorter_reviewer"),
        # added 2026-12-02 after the first four ran: a third LLM sorter on the same 1,000 documents
        ArmDef("deepseek-4.1-flash", "DeepSeek 4.1 Flash (LLM sorter)", "deepseek/deepseek-v4.1-flash-1017", "deepseek",
               "isolated"))
#: The figures' arm names: a title or legend starts with one, so each is sentence-case safe.
DISPLAY_NAMES = {"haiku": "Haiku 5.5", "qwen": "Qwen3.7-Flash", "jev": "Jev-1.14", "luna": "Luna",
                 "deepseek": "DeepSeek 4.1 Flash"}
_COUNT_WORDS = {2: "two", 3: "three", 4: "four", 5: "five", 6: "six"}


def select_arms(names: str | Sequence[str] | None) -> tuple[ArmDef, ...]:
    """The arms named by short name or suffix (``"jev,luna"``), in experiment order; all when none."""
    if not names:
        return ARMS
    wanted = {n.strip() for n in (names.split(",") if isinstance(names, str) else names) if n.strip()}
    known = {a.short for a in ARMS} | {a.suffix for a in ARMS}
    unknown = sorted(wanted - known)
    if unknown:
        raise ValueError(f"unknown arm(s) {unknown}: choose from {', '.join(a.short for a in ARMS)}")
    return tuple(a for a in ARMS if a.short in wanted or a.suffix in wanted)

LIMITS = (
    "The jev and Luna cutoffs were calibrated in the reviewer role (question sets 3.5.0 and 2.0.0), not as "
    "stand-alone sorters on 4.4.1; the LLM sorter bands were set for the production sorter model "
    "(qwen3.7-flash), not Haiku. "
    "Review figures measure how those production targets transfer, not a fresh calibration.",
    "Luna's primary cutoffs were fitted on 270 of these documents, all 59 merger agreements among them; "
    "`primary_out_of_sample` repeats every arm's review on the other 730, which hold no merger agreement.",
    "483 of the 900 dev documents were read by earlier prompt or question-set work (`tuned`); the strata "
    "table reports never-tuned, train-untuned and tuned documents separately.",
    "The arms run one after another, so latency and wall time also reflect the provider's load at that hour.",
    "merger_agreement has 59 documents: its per-class figures have wide intervals.",
    "Every arm reads whole documents. A document longer than a decision model's context window is refused "
    "(Decisions API `max_tokens_exceeded`) and scored as that arm's failure, not read in part.",
    "The 4.4.x correspondence meeting-request and demand markers are known to misfire; correspondence "
    "subclass is the decision arms' weakest field.",
    "Review hours use the assumed constants in config/review_cost.yaml, not a measurement.",
    "A cost direction is stated only from provider-billed costs on 1,000 paired documents (COST_CLAIM_MIN_DOCS).",
)


def root() -> Path:
    return repo_root()


def config_path(run_id: str, base: Path | None = None) -> Path:
    return (base or root()) / "config" / "runs" / f"{run_id}.yaml"


def files(base: Path | None = None) -> dict[str, Path]:
    b = (base or root()) / "config" / "runs"
    return {"ids": b / f"{KEY}.ids", "exclude": b / f"{KEY}.exclude.ids", "smoke_ids": b / f"{KEY}.smoke.ids",
            "smoke_exclude": b / f"{KEY}.smoke.exclude.ids",
            # not under config/runs: every rb1-*.yaml there is a run config
            "cutoffs": (base or root()) / "config" / "calibration" / f"{KEY}.cutoffs.yaml",
            "overlap": b / f"{KEY}.luna-calibration-overlap.ids"}


def split_dir(base: Path | None = None) -> Path:
    return (base or root()) / "config" / "splits" / "runbook-v2"


def read_ids(path: Path) -> list[str]:
    return [line.strip() for line in path.read_text(encoding="utf-8").splitlines()
            if line.strip() and not line.startswith("#")]


def runs_root() -> Path:
    from mailroom_sandbox.job.spec import runs_root as _root

    return _root()


def reports_dir(base: Path | None = None) -> Path:
    return (base or root()) / "reports" / "campaigns" / CAMPAIGN / EXPERIMENT_DIR


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _jsonl(path: Path) -> list[dict[str, Any]]:
    """Rows of a JSONL file, split on ``\\n`` only (document text holds U+2028, which ``splitlines``
    also splits on). Only a partial last line, one a running run is still writing, is skipped."""
    if not path.is_file():
        return []
    lines = [line for line in path.read_text(encoding="utf-8").split("\n") if line.strip()]
    out = []
    for n, line in enumerate(lines):
        try:
            out.append(json.loads(line))
        except json.JSONDecodeError:
            if n == len(lines) - 1:
                continue
            raise ValueError(f"{path}: line {n + 1} is not JSON") from None
    return out


def _num(value: Any) -> float | None:
    return float(value) if isinstance(value, (int, float)) and not isinstance(value, bool) else None


# --------------------------------------------------------------------------- run state


def arm_state(run_id: str, runs: Path | None = None) -> dict[str, Any]:
    """``state`` is not_started, locked (preflight only), running, done, failed or cancelled."""
    run = (runs or runs_root()) / run_id
    if not (run / "spec.lock.json").is_file():
        return {"run_id": run_id, "state": "not_started"}
    out: dict[str, Any] = {"run_id": run_id, "state": "locked"}
    checkpoint = run / "checkpoint.json"
    if checkpoint.is_file():
        data = json.loads(checkpoint.read_text(encoding="utf-8"))
        out.update(state=str(data.get("state") or "locked"), done=data.get("cursor"), total=data.get("total"),
                   last_error=data.get("last_error"))
    rows = _jsonl(run / "items.jsonl")
    if rows:
        billed = [_num(((r.get("pred") or {}).get("usage") or {}).get("cost")) if isinstance(
            (r.get("pred") or {}).get("usage"), Mapping) else None for r in rows]
        billed = [b if b is not None else _num(r.get("reported_cost_usd")) for b, r in zip(billed, rows)]
        out.update(items=len(rows), failed=sum(1 for r in rows if r.get("error") or not r.get("ok")),
                   billed_usd=sum(b for b in billed if b is not None), billed_items=sum(b is not None for b in billed))
    return out


def _startable(state: Mapping[str, Any]) -> bool:
    """Nothing read yet: no lock, a lock alone, or a prepared dataset (the smoke's projection preflight)."""
    return state["state"] in ("not_started", "locked") or (state["state"] == "prepared" and not state.get("items"))


def next_arm(states: Sequence[Mapping[str, Any]], cost: Mapping[str, float | None] | None = None
             ) -> tuple[str | None, str | None]:
    """``(run_id to start, refusal)``: the startable arm with the lowest projected full cost (``cost`` by
    run id, from the passed smoke gate; experiment order breaks ties and orders arms without one), unless
    an arm is unfinished."""
    for state in states:
        if state["state"] != "done" and not _startable(state):
            return None, (f"{state['run_id']} is {state['state']}: finish it first "
                          f"(`sandbox run resume --config config/runs/{state['run_id']}.yaml`)")
    order = {s["run_id"]: n for n, s in enumerate(states)}
    ready = [s["run_id"] for s in states if _startable(s)]
    if not ready:
        return None, "every arm is done"
    projected = lambda r: (cost or {}).get(r)  # noqa: E731
    return min(ready, key=lambda r: (projected(r) is None, projected(r) or 0.0, order[r])), None


def projected_costs(base: Path | None = None) -> dict[str, float | None]:
    """Each full arm's projected cost, from the filed smoke gate (empty when none is filed)."""
    path = gate_path(base)
    if not path.is_file():
        return {}
    arms = json.loads(path.read_text(encoding="utf-8")).get("arms") or {}
    return {a.run_id("full"): ((arms.get(a.run_id("smoke")) or {}).get("projection") or {}).get("projected_cost_usd")
            for a in ARMS}


# --------------------------------------------------------------------------- offline checks


def _drop(data: Any, path: Sequence[str]) -> None:
    for key in path[:-1]:
        if not isinstance(data, dict):
            return
        data = data.get(key)
    if isinstance(data, dict):
        data.pop(path[-1], None)


def _without(data: Mapping[str, Any], paths: Sequence[Sequence[str]]) -> dict[str, Any]:
    out = json.loads(json.dumps(data, default=str))
    for path in paths:
        _drop(out, path)
        if isinstance(out.get("spec_core"), dict):
            _drop(out["spec_core"], path)
    return out


def _diff(a: Any, b: Any, where: str = "") -> list[str]:
    if isinstance(a, Mapping) and isinstance(b, Mapping):
        out = []
        for key in sorted(set(a) | set(b), key=str):
            out += _diff(a.get(key), b.get(key), f"{where}.{key}" if where else str(key))
        return out
    return [] if a == b else [where or "(root)"]


def config_drift(full: Mapping[str, Any], smoke: Mapping[str, Any]) -> list[str]:
    """Keys a smoke config differs from its full arm in, beyond ``SMOKE_ONLY_KEYS``."""
    return _diff(_without(full, SMOKE_ONLY_KEYS), _without(smoke, SMOKE_ONLY_KEYS))


def lock_drift(full_lock: Mapping[str, Any], smoke_lock: Mapping[str, Any]) -> list[str]:
    """Lock blocks (``LOCK_KEYS``) a full arm's lock differs from its smoke run's in, beyond the allowed keys."""
    pick = lambda lock: _without({k: lock.get(k) for k in LOCK_KEYS}, SMOKE_ONLY_KEYS)  # noqa: E731
    return _diff(pick(full_lock), pick(smoke_lock))


def check(base: Path | None = None) -> list[str]:
    """Problems that must be fixed before any arm spends; empty when ready. No network."""
    base = base or root()
    f = files(base)
    problems: list[str] = []
    ids, excluded = read_ids(f["ids"]), read_ids(f["exclude"])
    smoke, smoke_excluded = read_ids(f["smoke_ids"]), read_ids(f["smoke_exclude"])
    if len(ids) != SLICE_SIZE or len(set(ids)) != SLICE_SIZE:
        problems.append(f"{f['ids'].name}: {len(set(ids))} unique ids, expected {SLICE_SIZE}")
    if set(ids) & set(excluded):
        problems.append(f"{f['exclude'].name} excludes {len(set(ids) & set(excluded))} slice ids")
    assignments = {}
    for line in (split_dir(base) / "assignments.jsonl").read_text(encoding="utf-8").split("\n"):
        if line.strip():
            row = json.loads(line)
            assignments[row["id"]] = row
    corpus = set(assignments)
    if set(ids) | set(excluded) != corpus:
        problems.append(f"slice + exclusions cover {len(set(ids) | set(excluded))} ids, the corpus has {len(corpus)}")
    sets = {assignments.get(i, {}).get("set") for i in ids}
    if sets - {"dev", "pool"}:
        problems.append(f"slice reaches sets {sorted(str(s) for s in sets - {'dev', 'pool'})}: only dev and pool")
    if len(set(smoke)) != SMOKE_SIZE or not set(smoke) <= set(ids):
        problems.append(f"{f['smoke_ids'].name}: {len(set(smoke))} ids, {len(set(smoke) - set(ids))} outside the "
                        f"slice; expected {SMOKE_SIZE} slice ids")
    if set(smoke) | set(smoke_excluded) != corpus or set(smoke) & set(smoke_excluded):
        problems.append(f"{f['smoke_exclude'].name} is not the complement of {f['smoke_ids'].name}")
    overlap = set(read_ids(f["overlap"])) if f["overlap"].is_file() else set()
    if not overlap <= set(ids):
        problems.append(f"{f['overlap'].name}: {len(overlap - set(ids))} ids outside the slice")
    configs: dict[str, dict[str, Any]] = {}
    for arm in ARMS:
        for stage in STAGES:
            run_id = arm.run_id(stage)
            path = config_path(run_id, base)
            if not path.is_file():
                problems.append(f"missing {path.relative_to(base)}")
                continue
            cfg = configs[run_id] = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
            problems += _config_problems(run_id, cfg, stage, f, base)
        full, smk = configs.get(arm.run_id("full")), configs.get(arm.run_id("smoke"))
        if full and smk:
            drift = config_drift(full, smk)
            if drift:
                problems.append(f"{arm.run_id('smoke')} differs from {arm.run_id('full')} in {drift}: a smoke must "
                                "run the full arm's config")
    for stage in STAGES:
        blocks = {json.dumps(c.get("dataset"), sort_keys=True) for r, c in configs.items() if _stage_of(r) == stage}
        if len(blocks) > 1:
            problems.append(f"the {stage} arms' dataset blocks differ: every arm must draw the same documents")
    decision = [c for c in configs.values() if c.get("task") == "sorter_reviewer"]
    if len({json.dumps((c.get("reviewer") or {}).get("questions")) for c in decision}) > 1:
        problems.append("the decision arms use different question sets")
    problems += _price_problems(configs, base)
    problems += _cutoff_problems(f, overlap)
    try:
        from mailroom_sandbox import report_campaigns as rc

        rc.experiment_for_run(ARMS[0].run_id("full"))
    except Exception as exc:  # noqa: BLE001 - a missing campaign row is a problem to report, not a crash
        problems.append(f"campaign mapping: {exc}")
    return problems


def _stage_of(run_id: str) -> str:
    return "smoke" if run_id.startswith(f"{KEY}-smoke-") else "full"


def _config_problems(run_id: str, cfg: Mapping[str, Any], stage: str, f: Mapping[str, Path], base: Path) -> list[str]:
    problems = []
    if cfg.get("run_id") != run_id:
        problems.append(f"{run_id}.yaml: run_id {cfg.get('run_id')!r}")
    job = cfg.get("job") or {}
    if job.get("mock"):
        problems.append(f"{run_id}: job.mock is set")
    for key in ("max_wall_seconds", "api_cost_cap_usd"):
        if not job.get(key):
            problems.append(f"{run_id}: job.{key} is required for a paid run")
    if job.get("long_document_head"):
        problems.append(f"{run_id}: job.long_document_head must be off (every arm reads whole documents)")
    dataset = cfg.get("dataset") or {}
    want = f["exclude"] if stage == "full" else f["smoke_exclude"]
    if dataset.get("exclude_ids_file") != str(want.relative_to(base)):
        problems.append(f"{run_id}: dataset.exclude_ids_file must be {want.relative_to(base)}")
    if dataset.get("limit") != (SLICE_SIZE if stage == "full" else SMOKE_SIZE):
        problems.append(f"{run_id}: dataset.limit must be {SLICE_SIZE if stage == 'full' else SMOKE_SIZE}")
    if (cfg.get("engine") or {}).get("kind") != "openrouter":
        problems.append(f"{run_id}: engine.kind must be openrouter")
    if cfg.get("task") == "sorter_reviewer" and (cfg.get("reviewer") or {}).get("backend") != "decisions":
        problems.append(f"{run_id}: reviewer.backend must be decisions")
    return problems


def _price_problems(configs: Mapping[str, Mapping[str, Any]], base: Path) -> list[str]:
    problems = []
    prices = (yaml.safe_load((base / "config" / "api_prices.yaml").read_text(encoding="utf-8")) or {}).get("models") or {}
    decision_models = (yaml.safe_load((base / "config" / "decision_models.yaml").read_text(encoding="utf-8"))
                       or {}).get("models") or {}
    for run_id, cfg in configs.items():
        model = (cfg.get("engine") or {}).get("model")
        if cfg.get("task") == "sorter_reviewer":
            if model not in decision_models:
                problems.append(f"{run_id}: {model} is not in config/decision_models.yaml")
            questions = (cfg.get("reviewer") or {}).get("questions")
            if not (base / "config" / "decisions" / f"{questions}.yaml").is_file():
                problems.append(f"{run_id}: question set {questions} is missing")
        elif model not in prices:
            problems.append(f"{run_id}: {model} has no price in config/api_prices.yaml")
    return problems


def _cutoff_problems(f: Mapping[str, Path], overlap: set[str]) -> list[str]:
    from mailroom_sandbox import sorter_cutoffs

    try:
        cutoffs = sorter_cutoffs.load_cutoffs(f["cutoffs"])
    except (OSError, ValueError) as exc:
        return [f"{f['cutoffs'].name}: {exc}"]
    problems = []
    for arm in ARMS:
        spec = cutoffs.get(arm.run_id("full")) or {}
        classes = (spec.get("primary") or {}).get("classes") or {}
        missing = [c for c in CLASSES if c not in classes]
        if missing:
            problems.append(f"{f['cutoffs'].name}: {arm.run_id('full')} has no primary cutoff for {missing}")
    fitted = sorter_cutoffs.in_sample_ids(cutoffs, [a.run_id("full") for a in ARMS])
    if fitted != overlap:
        problems.append(f"{f['cutoffs'].name}: the in-sample ids ({len(fitted)}) are not {f['overlap'].name} "
                        f"({len(overlap)})")
    return problems


def stage_cutoffs(stage: str, base: Path | None = None) -> dict[str, dict[str, Any]]:
    """The cutoffs keyed by the stage's run ids (a smoke arm uses its full arm's)."""
    from mailroom_sandbox import sorter_cutoffs

    full = sorter_cutoffs.load_cutoffs(files(base)["cutoffs"])
    return {arm.run_id(stage): full[arm.run_id("full")] for arm in ARMS}


# --------------------------------------------------------------------------- projections


def fit_affine(xs: Sequence[float], ys: Sequence[float]) -> tuple[float, float]:
    """``(a, b)`` of ``y = a + b x`` by least squares, both kept non-negative."""
    n = len(xs)
    if not n:
        return 0.0, 0.0
    mx, my = sum(xs) / n, sum(ys) / n
    sxx = sum((x - mx) ** 2 for x in xs)
    b = sum((x - mx) * (y - my) for x, y in zip(xs, ys)) / sxx if sxx else 0.0
    a = my - b * mx
    if b < 0:
        return max(my, 0.0), 0.0
    if a < 0:  # through the origin
        sx2 = sum(x * x for x in xs)
        return 0.0, (sum(x * y for x, y in zip(xs, ys)) / sx2 if sx2 else 0.0)
    return a, b


def slice_chars(base: Path | None = None, runs: Path | None = None) -> dict[str, int] | None:
    """Character length of every slice document, from a prepared full-arm dataset (None when none is)."""
    for arm in ARMS:
        path = (runs or runs_root()) / arm.run_id("full") / "dataset.jsonl"
        if path.is_file():
            out = {str(r["id"]): len(r.get("doc_text") or "") for r in _jsonl(path)}
            if len(out) == SLICE_SIZE:
                return out
    return None


def project(arm: Any, chars_all: Mapping[str, int], *, concurrency: int) -> dict[str, Any]:
    """Full-run bill and wall time projected from a smoke arm: per-document cost and latency fitted
    against document length, applied to every slice document."""
    xs, cost_y, lat_y = [], [], []
    for doc_id, item in arm.items.items():
        x = float((arm.chars or {}).get(doc_id) or 0)
        usage = (item.get("pred") or {}).get("usage")
        billed = _num(usage.get("cost")) if isinstance(usage, Mapping) else None
        billed = billed if billed is not None else _num(item.get("reported_cost_usd"))
        latency = _num(item.get("latency_ms"))
        if billed is None or latency is None:
            continue
        xs.append(x)
        cost_y.append(billed)
        lat_y.append(latency / 1000.0)
    if not xs:
        return {"documents": 0}
    ca, cb = fit_affine(xs, cost_y)
    la, lb = fit_affine(xs, lat_y)
    total_chars = sum(chars_all.values())
    n = len(chars_all)
    latency_sum = n * la + lb * total_chars
    return {"documents": len(xs), "cost_per_doc_usd": ca, "cost_per_char_usd": cb,
            "projected_cost_usd": n * ca + cb * total_chars,
            "projected_latency_sum_seconds": latency_sum,
            "projected_wall_seconds": latency_sum / max(concurrency, 1),
            # The smoke over-samples long documents, which Haiku bills at its upper tier: a straight line through
            # them overstates the per-character rate of the short ones, so the projection errs high.
            "basis": "least squares on smoke documents' billed cost and latency against length"}


# --------------------------------------------------------------------------- smoke gate


def _criterion(name: str, ok: bool, detail: str) -> dict[str, Any]:
    return {"name": name, "ok": bool(ok), "detail": detail}


def _served_rows(path: Path, run_id: str) -> list[dict[str, Any]]:
    return [r for r in _jsonl(path / "served.jsonl") if r.get("run_id") in (None, run_id)]


def _pins(base: Path) -> dict[str, Any]:
    return (yaml.safe_load((base / "config" / "provider_pins.yaml").read_text(encoding="utf-8")) or {}).get(
        "models") or {}


def fingerprint(base: Path | None = None) -> dict[str, str]:
    """sha256 of every file the gate vouches for: full configs, cutoffs and document lists."""
    base = base or root()
    paths = [config_path(a.run_id("full"), base) for a in ARMS] + list(files(base).values())
    return {p.relative_to(base).as_posix(): _sha(p) for p in paths if p.is_file()}


def git_head(base: Path | None = None) -> str | None:
    try:
        return subprocess.run(["git", "rev-parse", "HEAD"], cwd=base or root(), capture_output=True, text=True,
                              check=True).stdout.strip() or None
    except (OSError, subprocess.CalledProcessError):
        return None


def code_changed(since: str, base: Path | None = None) -> list[str]:
    """Files under ``CODE_PATHS`` changed between commit ``since`` and the working tree (None-safe)."""
    try:
        out = subprocess.run(["git", "diff", "--name-only", since, "--", *CODE_PATHS], cwd=base or root(),
                             capture_output=True, text=True, check=True).stdout
    except (OSError, subprocess.CalledProcessError) as exc:
        return [f"(cannot diff against {since}: {exc})"]
    return [line for line in out.splitlines() if line.strip()]


#: The Decisions API's refusal of a document longer than the model's context window. The decision arms
#: read whole documents on purpose (the owner's choice, 2026-12-02), so such a document is a measured
#: failure of the arm: it is scored as failed, and the smoke gate allows it.
OVER_CONTEXT_ERRORS = ("max_tokens_exceeded",)


def over_context(arm: Any, doc_ids: Sequence[str]) -> list[str]:
    """The failed ``doc_ids`` whose error is an over-context refusal."""
    return [d for d in doc_ids
            if any(e in str((arm.items.get(d) or {}).get("error") or "") for e in OVER_CONTEXT_ERRORS)]


def context_reach(arm: Any) -> dict[str, Any]:
    """How far the arm's whole-document reads reached: the longest document it read (characters and the
    prompt tokens it was billed for) and every document refused as over its context, shortest first. The
    boundary between the two is the arm's measured context reach."""
    chars = arm.chars or {}
    read = [(chars.get(d), item.get("prompt_tokens"), d) for d, item in arm.items.items()
            if item.get("ok") and not item.get("error") and chars.get(d) is not None]
    refused = sorted(({"doc_id": d, "chars": chars.get(d)} for d in over_context(arm, sorted(arm.items))),
                     key=lambda r: (r["chars"] is None, r["chars"] or 0, r["doc_id"]))
    longest = max(read, key=lambda r: (r[0], r[2]), default=None)
    return {"longest_read": ({"doc_id": longest[2], "chars": longest[0], "prompt_tokens": longest[1]}
                             if longest else None),
            "refused": refused, "shortest_refused_chars": refused[0]["chars"] if refused else None}


#: The tuned view: each arm's own per-class cutoffs, fitted the way scripts/calibrate_reviewer.py fits
#: them (per predicted class, the lowest confidence at which accepted answers reach ``TUNE_TARGET``),
#: and scored out of fold (``TUNE_FOLDS`` seeded folds, each scored at cutoffs fitted on the others).
TUNE_TARGET, TUNE_FOLDS, TUNE_SEED = 0.95, 5, 42


def _fit_cutoff(answers: Sequence[tuple[float, bool]], target: float) -> float | None:
    for cutoff in sorted({c for c, _ in answers if c > 0}):
        kept = [ok for c, ok in answers if c >= cutoff]
        if kept and sum(kept) / len(kept) >= target:
            return cutoff
    return None


def tuned_review(rows: Sequence[Any], *, task: str, target: float = TUNE_TARGET, folds: int = TUNE_FOLDS,
                 seed: int = TUNE_SEED) -> dict[str, Any]:
    """Review at cutoffs tuned on the arm's own answers, scored out of fold.

    A document goes to a person when the arm failed, gave no or an unknown class, parked it (a
    decision arm's routing contract), has no confidence, or falls below the cutoff fitted without its
    fold; a class whose other folds never reach ``target`` sends all its documents to a person.
    ``cutoffs_all_data`` are fitted on every document: what a deployment would configure, and
    in-sample here, so only the out-of-fold counts are the estimate.
    """
    import random

    from mailroom_sandbox import sorter_cutoffs

    open_rows, by_class = [], {}
    always = set()
    for r in rows:
        why = sorter_cutoffs.review_route(r, {r.pred_class: 0.0} if r.pred_class else {}, task=task)
        if why is not None:  # routed whatever the cutoff
            always.add(r.doc_id)
        else:
            by_class.setdefault(r.pred_class, []).append(r)
            open_rows.append(r)
    routed, misroutes, cutoffs = set(always), set(), {}
    for cls, members in sorted(by_class.items()):
        members = sorted(members, key=lambda r: (r.confidence, r.class_ok, r.doc_id))
        random.Random(seed).shuffle(members)
        cutoffs[cls] = _fit_cutoff([(r.confidence, r.class_ok) for r in members], target)
        for fold in range(folds):
            fitted = _fit_cutoff([(r.confidence, r.class_ok) for i, r in enumerate(members) if i % folds != fold], target)
            for r in members[fold::folds]:
                if fitted is None or r.confidence < fitted:
                    routed.add(r.doc_id)
                elif not r.class_ok:
                    misroutes.add(r.doc_id)
    n = len(rows)
    auto = [r for r in rows if r.doc_id not in routed]
    return {"target": target, "folds": folds, "seed": seed, "n": n, "routed": len(routed), "auto": len(auto),
            "review_rate": len(routed) / n if n else None, "misroutes": len(misroutes),
            "misroutes_per_1k_docs": 1000 * len(misroutes) / n if n else None,
            "auto_class_accuracy": sum(r.class_ok for r in auto) / len(auto) if auto else None,
            "routed_ids": sorted(routed), "misroute_ids": sorted(misroutes)[:20],
            "cutoffs_all_data": cutoffs}


def routed_at(rows: Sequence[Any], classes: Mapping[str, float], *, task: str) -> set[str]:
    """The documents a person gets at ``classes`` (the report's own routing rule)."""
    from mailroom_sandbox import sorter_cutoffs

    return {r.doc_id for r in rows if sorter_cutoffs.review_route(r, classes, task=task) is not None}


def aurc(rows: Sequence[Any]) -> float | None:
    """Area under the risk-coverage curve: documents taken in falling confidence (failed and unconfident
    ones last, as errors), the mean class error rate over every coverage. Lower is better."""
    if not rows:
        return None
    order = sorted(rows, key=lambda r: (r.failed or r.confidence is None, -(r.confidence or 0.0), r.doc_id))
    wrong = total = 0.0
    for k, r in enumerate(order, 1):
        wrong += not r.class_ok
        total += wrong / k
    return total / len(order)


def reliability(rows: Sequence[Any], bins: int = 10) -> list[dict[str, Any]]:
    """Confidence against accuracy: equal-width confidence bins over [0, 1], each with its document
    count, mean confidence and class accuracy (answers without a confidence are left out)."""
    out = []
    for b in range(bins):
        lo, hi = b / bins, (b + 1) / bins
        inside = [r for r in rows if r.confidence is not None
                  and (lo <= r.confidence < hi or (b == bins - 1 and r.confidence == 1.0))]
        if inside:
            out.append({"lo": lo, "hi": hi, "n": len(inside),
                        "confidence": sum(r.confidence for r in inside) / len(inside),
                        "accuracy": sum(r.class_ok for r in inside) / len(inside)})
    return out


def decision_metrics(summary: Mapping[str, Any], rows: Sequence[Any]) -> dict[str, Any]:
    """The decision-table figures with 95% Wilson intervals (and AURC, worst-class recall, per-document
    tokens and the tail latency) for one arm."""
    from mailroom_sandbox.figure_style import wilson

    n = summary["n"]

    def rate(k: int, of: int) -> dict[str, Any]:
        lo, hi = wilson(k, of) if of else (None, None)
        return {"value": k / of if of else None, "lo": lo, "hi": hi, "k": k, "n": of}

    sub = [r for r in rows if r.sub_scored]
    unit = [r for r in rows if r.unit_scored]
    primary = (summary.get("review") or {}).get("primary") or {}
    fnr = summary.get("class_fnr") or {}
    worst = max(fnr.items(), key=lambda kv: (kv[1] if kv[1] is not None else -1, kv[0]), default=(None, None))
    tokens = summary.get("tokens") or {}
    return {
        "class_accuracy": rate(sum(r.class_ok for r in rows), n),
        "subclass_accuracy": rate(sum(r.sub_ok for r in sub), len(sub)),
        "unit_accuracy": rate(sum(r.unit_ok for r in unit), len(unit)),
        "review_rate": rate(int(primary.get("routed") or 0), n),
        "misroute_rate": rate(int(primary.get("misroutes") or 0), n),
        "auto_class_accuracy": rate(int(round((primary.get("auto_class_accuracy") or 0) * (primary.get("auto") or 0))),
                                    int(primary.get("auto") or 0)),
        "aurc": aurc(rows),
        "worst_class_recall": {"class": worst[0], "value": 1 - worst[1] if worst[1] is not None else None},
        "reliability": reliability(rows),
        "prompt_tokens_per_doc": tokens.get("prompt", 0) / n if n else None,
        "completion_tokens_per_doc": tokens.get("completion", 0) / n if n else None,
    }


def billed_api_per_1k(summary: Mapping[str, Any]) -> tuple[float | None, str]:
    """``(billed API cost per 1,000 documents, basis)``. Every document read must carry the provider's
    charge; a document refused as over the model's context was not read and returned no charge, so it
    counts as $0 (the basis says so). Otherwise None: the cost is not a billed figure."""
    cost = summary.get("cost") or {}
    n, billed, usd = summary.get("n") or 0, cost.get("provider_reported_docs") or 0, cost.get("provider_reported_usd")
    refused = len((summary.get("context_reach") or {}).get("refused") or [])
    if not n or not isinstance(usd, (int, float)) or billed + refused < n:
        return None, "not billed on every document"
    return 1000.0 * usd / n, ("billed" if not refused else f"billed; {refused} over-context refusal(s) at $0")


def break_even(arms: Mapping[str, Mapping[str, Any]], n: int) -> dict[str, Any]:
    """Total cost per 1,000 documents = billed API cost + reviews per 1,000 × cost of one review.

    ``arms``: run id → ``{"api_per_1k", "basis", "reviews_per_1k"}``. Returns the lines, each pair's
    crossover review cost (where the lines meet, when they do at a positive cost) and the arm with the
    lowest total on each interval of review cost (``envelope``)."""
    ids = sorted(arms)
    pairs = {}
    for a, b in combinations(ids, 2):
        ea, eb = arms[a], arms[b]
        d_api, d_rev = eb["api_per_1k"] - ea["api_per_1k"], ea["reviews_per_1k"] - eb["reviews_per_1k"]
        cross = d_api / d_rev if d_rev else None
        pairs[f"{a}|{b}"] = {"a": a, "b": b, "crossover_usd_per_review": cross if cross is not None and cross > 0 else None}
    points = sorted({0.0} | {p["crossover_usd_per_review"] for p in pairs.values() if p["crossover_usd_per_review"]})
    total = lambda r, c: arms[r]["api_per_1k"] + arms[r]["reviews_per_1k"] * c  # noqa: E731
    envelope = []
    for i, start in enumerate(points):
        probe = (start + points[i + 1]) / 2 if i + 1 < len(points) else start + 1.0
        best = min(ids, key=lambda r: (total(r, probe), r))
        if envelope and envelope[-1]["run_id"] == best:
            continue
        envelope.append({"run_id": best, "from_usd_per_review": start})
    return {"n": n, "lines": {r: dict(arms[r]) for r in ids}, "pairs": pairs, "envelope": envelope}


def routing_overlap(routed: Mapping[str, set[str]], misrouted: Mapping[str, set[str]], n: int) -> dict[str, Any]:
    """For each pair, the documents both arms send to a person, only one, or neither, and how many of
    one arm's extra reviews are documents the other auto-routed with the wrong class."""
    out = {}
    for a, b in combinations(sorted(routed), 2):
        ra, rb = routed[a], routed[b]
        out[f"{a}|{b}"] = {"a": a, "b": b, "both": len(ra & rb), "only_a": len(ra - rb), "only_b": len(rb - ra),
                           "neither": n - len(ra | rb),
                           "only_a_catching_b_misroutes": len((ra - rb) & misrouted[b]),
                           "only_b_catching_a_misroutes": len((rb - ra) & misrouted[a])}
    return out


def _clean_code(git: dict[str, Any]) -> dict[str, Any]:
    """The arm ran committed code. A lock that lists ``code_dirty`` is judged on it: the whole-tree
    ``dirty`` flag is also set by the ledger row and reports an earlier arm wrote. An older lock
    without the list is judged on ``dirty``."""
    commit = git.get("commit")
    if "code_dirty" in git:
        code = list(git.get("code_dirty") or [])
        detail = (f"locked at commit {commit}; uncommitted code: {', '.join(code[:5])}" if code
                  else f"locked at commit {commit}; no uncommitted code (whole tree dirty={git.get('dirty')})")
        return _criterion("clean_code", not code, detail)
    return _criterion("clean_code", git.get("dirty") is False, f"locked at commit {commit}, dirty={git.get('dirty')}")


def evaluate_gate(*, base: Path | None = None, runs: Path | None = None) -> dict[str, Any]:
    """The smoke gate: every pre-registered criterion for every smoke arm, and the comparison's scorer."""
    from mailroom_sandbox import sorter_arms
    from mailroom_sandbox.experiment_splits import load_unit_table

    base = base or root()
    runs = runs or runs_root()
    smoke_ids = set(read_ids(files(base)["smoke_ids"]))
    chars_all = slice_chars(base, runs)
    pins = _pins(base)
    arms_out: dict[str, Any] = {}
    commits: set[str] = set()
    # An arm whose full run is done is settled: its smoke is re-read, never re-run, and its lock's commit
    # does not bind an arm added later (DeepSeek, 2026-12-02), whose smoke locks at a newer commit.
    settled = [a.run_id("smoke") for a in ARMS if arm_state(a.run_id("full"), runs)["state"] == "done"]
    pending_commits: set[str] = set()
    for arm_def in ARMS:
        run_id = arm_def.run_id("smoke")
        full_cfg = yaml.safe_load(config_path(arm_def.run_id("full"), base).read_text(encoding="utf-8"))
        state = arm_state(run_id, runs)
        crit: list[dict[str, Any]] = []
        entry: dict[str, Any] = {"run_id": run_id, "state": state["state"], "criteria": crit}
        arms_out[run_id] = entry
        crit.append(_criterion("finished", state["state"] == "done", f"state {state['state']}"))
        if state["state"] == "not_started":
            continue
        try:
            arm = sorter_arms.load_arm(run_id, runs_root=runs)
        except sorter_arms.ArmError as exc:
            crit.append(_criterion("loadable", False, str(exc)))
            continue
        lock = json.loads((arm.path / "spec.lock.json").read_text(encoding="utf-8"))
        commit = (lock.get("git") or {}).get("commit")
        entry["lock"] = {"git": lock.get("git"), "spec_hash": lock.get("spec_hash")}
        if commit:
            commits.add(str(commit))
            if run_id not in settled:
                pending_commits.add(str(commit))
        crit.append(_clean_code(lock.get("git") or {}))
        crit.append(_criterion("documents", set(arm.items) == smoke_ids,
                               f"{len(set(arm.items) & smoke_ids)}/{len(smoke_ids)} smoke documents, "
                               f"{len(set(arm.items) - smoke_ids)} others"))
        rows = sorter_arms.outcomes(arm, sorted(set(arm.items) & set(arm.truth)), load_unit_table(split_dir(base)))
        failed = [r.doc_id for r in rows if r.failed]
        over = over_context(arm, failed) if arm_def.task == "sorter_reviewer" else []
        other = [d for d in failed if d not in over]
        reach = context_reach(arm)
        entry["context_reach"] = reach
        longest = reach["longest_read"] or {}
        crit.append(_criterion("no_failures", not other, f"{len(other)} failed {other[:5]}"
                               + (f"; {len(over)} over the model's context, allowed and counted as failures "
                                  f"{over[:5]} (shortest refused {_f(reach['shortest_refused_chars'], ',.0f')} chars; "
                                  f"longest read {_f(longest.get('chars'), ',.0f')} chars)" if over else "")))
        bad = [r.doc_id for r in rows if not r.failed and (r.pred_class not in CLASSES or r.confidence is None
                                                           or not 0.0 <= r.confidence <= 1.0)]
        crit.append(_criterion("valid_answers", not bad and bool(rows),
                               f"{len(bad)} answers without a known class or a confidence in [0, 1] {bad[:5]}"))
        unbilled = [r.doc_id for r in rows if (r.reported_cost_usd is None or r.reported_cost_usd <= 0)
                    and r.doc_id not in over]  # a refused over-context read is not billed
        crit.append(_criterion("billed_cost", not unbilled and bool(rows),
                               f"{len(rows) - len(over) - len(unbilled)}/{len(rows) - len(over)} documents read "
                               "carry the provider's billed cost"))
        untimed = [r.doc_id for r in rows if r.latency_ms is None]
        crit.append(_criterion("latency", not untimed and bool(rows), f"{len(rows) - len(untimed)}/{len(rows)} timed"))
        served = _served_rows(arm.path, run_id)
        mismatch = [r for r in served if r.get("mismatch")]
        pinned = bool((pins.get(arm.model) or {}).get("order"))
        verified = sum(1 for r in served if r.get("status") == "verified")
        route_ok = bool(served) and not mismatch and (verified == len(served) if pinned else True)
        crit.append(_criterion("served_route", route_ok,
                               f"{len(served)} served calls, {len(mismatch)} mismatched, {verified} verified"
                               + (" (pinned: all must be verified)" if pinned else " (no provider pin)")
                               + f"; providers {sorted({str(r.get('served_provider')) for r in served})}"))
        accuracy = sum(r.class_ok for r in rows) / len(rows) if rows else 0.0
        crit.append(_criterion("sanity_accuracy", accuracy >= SMOKE_MIN_CLASS_ACCURACY,
                               f"class accuracy {accuracy:.1%} (floor {SMOKE_MIN_CLASS_ACCURACY:.0%}; a plumbing check)"))
        job = full_cfg.get("job") or {}
        if chars_all is None:
            crit.append(_criterion("projection", False, "no prepared full-arm dataset to project onto: run "
                                   f"`sandbox run preflight --config config/runs/{arm_def.run_id('full')}.yaml` first"))
        else:
            proj = project(arm, chars_all, concurrency=int(job.get("concurrency") or 1))
            entry["projection"] = proj
            cap, wall = float(job["api_cost_cap_usd"]), float(job["max_wall_seconds"])
            pc, pw = proj.get("projected_cost_usd"), proj.get("projected_wall_seconds")
            crit.append(_criterion("projected_cost", pc is not None and pc <= COST_HEADROOM * cap,
                                   f"projected ${pc if pc is not None else float('nan'):.2f} against "
                                   f"{COST_HEADROOM:.0%} of the ${cap:.2f} cap"))
            crit.append(_criterion("projected_wall", pw is not None and pw <= WALL_HEADROOM * wall,
                                   f"projected {pw if pw is not None else float('nan'):.0f} s against "
                                   f"{WALL_HEADROOM:.0%} of {wall:.0f} s"))
        entry["ok"] = all(c["ok"] for c in crit)
    for entry in arms_out.values():
        entry.setdefault("ok", False)
    finished = [r for r, e in arms_out.items() if e["state"] == "done"]
    scorer = _criterion("scorer", False, f"needs two finished smoke arms, has {len(finished)}")
    if len(finished) >= 2:
        try:
            report = sorter_arms.compare(finished, runs_root=runs, split_dir=split_dir(base),
                                         cutoffs=stage_cutoffs("smoke", base), n_boot=200, n_perm=200)
            scorer = _criterion("scorer", report["n"] == len(smoke_ids),
                                f"the comparison of the {len(finished)} finished arms scored {report['n']} paired "
                                "documents with review at cutoffs")
        except (sorter_arms.ArmError, ValueError) as exc:
            scorer = _criterion("scorer", False, str(exc))
    binding = pending_commits if settled and pending_commits else commits
    one_commit = _criterion("one_commit", len(binding) == 1,
                            f"smoke locks at commits {sorted(binding)}"
                            + (f" (arms still to run; settled arms at {sorted(commits - binding)})" if binding != commits
                               else ""))
    ok = all(e["ok"] for e in arms_out.values()) and scorer["ok"] and one_commit["ok"]
    return {"schema": "mailroom.sorter_cmp_gate/v1", "experiment": KEY, "ok": ok,
            "pending": [r for r, e in arms_out.items() if e["state"] == "not_started"],
            "thresholds": {"smoke_min_class_accuracy": SMOKE_MIN_CLASS_ACCURACY, "cost_headroom": COST_HEADROOM,
                           "wall_headroom": WALL_HEADROOM},
            "arms": arms_out, "checks": [scorer, one_commit],
            "smoke_commit": next(iter(binding)) if len(binding) == 1 else None, "settled": settled,
            "fingerprint": fingerprint(base)}


def gate_path(base: Path | None = None) -> Path:
    return reports_dir(base) / "analysis" / f"{KEY}-smoke-gate.json"


def gate_refusal(base: Path | None = None, runs: Path | None = None) -> str | None:
    """Why the full arms may not start yet, or None when the filed smoke gate passed and is current."""
    path = gate_path(base)
    if not path.is_file():
        return "no smoke gate is filed: run `sandbox sorter-cmp smoke --initials <XX>` first"
    gate = json.loads(path.read_text(encoding="utf-8"))
    if not gate.get("ok"):
        return f"the smoke gate failed ({path.name}): fix the cause and re-run the smoke"
    now = fingerprint(base)
    changed = sorted(k for k in set(now) | set(gate.get("fingerprint") or {}) if now.get(k) != gate["fingerprint"].get(k))
    if changed:
        return f"changed since the smoke gate: {changed}; re-run the smoke"
    commit = gate.get("smoke_commit")
    if not commit:
        return "the smoke gate records no commit"
    code = code_changed(str(commit), base)
    if code:
        return f"code changed since the smoke runs locked at {commit}: {code[:5]}; re-run the smoke"
    return None


# --------------------------------------------------------------------------- reports


def _pct(value: Any, digits: int = 1) -> str:
    return "–" if not isinstance(value, (int, float)) else f"{100 * value:.{digits}f}%"


def _f(value: Any, spec: str) -> str:
    return "–" if not isinstance(value, (int, float)) or isinstance(value, bool) else format(value, spec)


def _usd(value: Any) -> str:
    return "–" if not isinstance(value, (int, float)) else f"${value:,.4f}"


def _label(run_id: str) -> str:
    for arm in ARMS:
        if run_id in (arm.run_id("smoke"), arm.run_id("full")):
            return arm.label
    return run_id


def _table(header: Sequence[str], rows: Sequence[Sequence[Any]]) -> list[str]:
    return (["| " + " | ".join(header) + " |", "|" + "|".join(" --- " for _ in header) + "|"]
            + ["| " + " | ".join(str(c) for c in row) + " |" for row in rows] + [""])


def arm_report(run_id: str, stage: str, *, base: Path | None = None, runs: Path | None = None) -> dict[str, Any]:
    """One arm alone, in the comparison report's shape (``arms`` of one, no ``pairs``)."""
    from mailroom_sandbox import review_scope, sorter_arms, sorter_cutoffs
    from mailroom_sandbox.experiment_splits import load_unit_table

    arm = sorter_arms.load_arm(run_id, runs_root=runs)
    ids = sorted(set(arm.items) & set(arm.truth))
    rows = sorter_arms.outcomes(arm, ids, load_unit_table(split_dir(base)))
    labels = sorted({arm.truth[i][0] for i in ids})
    summary = sorter_arms.arm_summary(arm, rows, labels=labels)
    cutoffs = stage_cutoffs(stage, base)
    spec = cutoffs[run_id]
    cost = review_scope.load_review_cost()
    review = lambda c, rs=rows: sorter_cutoffs.review_at_cutoffs(  # noqa: E731
        rs, c["classes"], task=arm.task, cost=cost, source=c.get("source", ""))
    summary["review"] = {"primary": review(spec["primary"]),
                         "sensitivity": {k: review(v) for k, v in sorted(spec["sensitivity"].items())}}
    summary["risk_coverage"] = sorter_cutoffs.risk_coverage(rows, task=arm.task)
    fitted = sorter_cutoffs.in_sample_ids(cutoffs, list(cutoffs)) & set(ids)
    out_of_sample = None
    if fitted:
        summary["review"]["primary_out_of_sample"] = review(spec["primary"], [r for r in rows if r.doc_id not in fitted])
        out_of_sample = {"n": len(ids) - len(fitted), "excluded": len(fitted),
                         "fitted_by": [r for r in cutoffs if fitted & set(cutoffs[r]["primary"]["in_sample_ids"])]}
    exposure = sorter_arms.exposure_of(split_dir(base))
    strata: dict[str, dict[str, Any]] = {}
    for r in rows:
        s = strata.setdefault(exposure.get(r.doc_id, "unknown"), {"n": 0, "class_correct": 0})
        s["n"] += 1
        s["class_correct"] += r.class_ok
    for s in strata.values():
        s["class_accuracy"] = s["class_correct"] / s["n"] if s["n"] else None
    summary["context_reach"] = context_reach(arm)
    return {"schema": "mailroom.sorter_cmp_arm/v1", "experiment_key": KEY, "stage": stage, "reference": run_id,
            "n": len(ids), "revision": arm.revision, "labels": labels, "arms": [summary], "pairs": {},
            "exposure": dict(sorted(strata.items())), "out_of_sample": out_of_sample}


def comparison_report(run_ids: Sequence[str], stage: str, *, base: Path | None = None,
                      runs: Path | None = None) -> dict[str, Any]:
    from mailroom_sandbox import review_scope, sorter_arms

    report = sorter_arms.compare(list(run_ids), runs_root=runs, split_dir=split_dir(base),
                                 cutoffs=stage_cutoffs(stage, base), review_cost=review_scope.load_review_cost())
    report["experiment_key"] = KEY
    report["stage"] = stage
    arms = {s["run_id"]: sorter_arms.load_arm(s["run_id"], runs_root=runs) for s in report["arms"]}
    for summary in report["arms"]:
        reach = context_reach(arms[summary["run_id"]])
        for refused in reach["refused"]:  # its length in tokens, as the arms that read it were billed
            refused["prompt_tokens_elsewhere"] = {
                r: a.items[refused["doc_id"]].get("prompt_tokens") for r, a in arms.items()
                if r != summary["run_id"] and (a.items.get(refused["doc_id"]) or {}).get("ok")}
        summary["context_reach"] = reach
    _decision_views(report, arms, stage, base)
    return report


def _decision_views(report: dict[str, Any], arms: Mapping[str, Any], stage: str, base: Path | None) -> None:
    """Add the decision metrics, the tuned (cross-fitted) review, routing overlap and break-even."""
    from mailroom_sandbox import sorter_arms
    from mailroom_sandbox.experiment_splits import load_unit_table

    units = load_unit_table(split_dir(base))
    ids = sorted(set.intersection(*(set(a.items) & set(a.truth) for a in arms.values())))
    cutoffs = stage_cutoffs(stage, base)
    routed, misrouted, routed_t, misrouted_t, lines, lines_t = {}, {}, {}, {}, {}, {}
    n = len(ids)
    names = {a.run_id(stage): DISPLAY_NAMES[a.short] for a in ARMS}
    for summary in report["arms"]:
        run_id = summary["run_id"]
        arm = arms[run_id]
        if run_id in names:
            summary["display_name"] = names[run_id]
        rows = sorter_arms.outcomes(arm, ids, units)
        summary["decision_metrics"] = decision_metrics(summary, rows)
        tuned = tuned_review(rows, task=arm.task)
        summary["tuned_review"] = {k: v for k, v in tuned.items() if k != "routed_ids"}
        primary = cutoffs[run_id]["primary"]["classes"]
        routed[run_id] = routed_at(rows, primary, task=arm.task)
        expected = ((summary.get("review") or {}).get("primary") or {}).get("routed")
        if expected is not None and expected != len(routed[run_id]):
            raise ValueError(f"{run_id}: {len(routed[run_id])} routed at the primary cutoffs, the review says {expected}")
        misrouted[run_id] = {r.doc_id for r in rows if r.doc_id not in routed[run_id] and not r.class_ok}
        routed_t[run_id] = set(tuned["routed_ids"])
        misrouted_t[run_id] = {r.doc_id for r in rows if r.doc_id not in routed_t[run_id] and not r.class_ok}
        api, basis = billed_api_per_1k(summary)
        if api is not None and n:
            lines[run_id] = {"api_per_1k": api, "basis": basis, "reviews_per_1k": 1000 * len(routed[run_id]) / n,
                             "misroutes_per_1k": 1000 * len(misrouted[run_id]) / n}
            lines_t[run_id] = {"api_per_1k": api, "basis": basis, "reviews_per_1k": 1000 * len(routed_t[run_id]) / n,
                               "misroutes_per_1k": 1000 * len(misrouted_t[run_id]) / n}
    report["routing_overlap"] = {"primary": routing_overlap(routed, misrouted, n),
                                 "tuned": routing_overlap(routed_t, misrouted_t, n)}
    billed_all = len(lines) == len(report["arms"])
    report["break_even"] = {
        "comparable": billed_all and n >= sorter_arms.COST_CLAIM_MIN_DOCS,
        "why_not": ([] if billed_all else ["not every arm is billed on every document read"])
                   + ([] if n >= sorter_arms.COST_CLAIM_MIN_DOCS else [f"n = {n} < {sorter_arms.COST_CLAIM_MIN_DOCS}"]),
        "primary": break_even(lines, n) if billed_all else None,
        "tuned": break_even(lines_t, n) if billed_all else None,
    }


def _rate_ci(m: Mapping[str, Any] | None) -> str:
    if not m or m.get("value") is None:
        return "–"
    return f"{100 * m['value']:.1f}% ({100 * m['lo']:.1f}–{100 * m['hi']:.1f})"


def _decision_sections(report: Mapping[str, Any]) -> list[str]:
    """Decision table (with 95% intervals), routing overlap and break-even, when the report has them."""
    arms = [s for s in report["arms"] if s.get("decision_metrics")]
    if not arms:
        return []
    out = ["## Decision table", ""]
    out += _table(["Arm", "Class acc", "Subclass acc", "Unit acc", "To a person", "Misroutes", "Unattended class acc",
                   "AURC", "Worst-class recall", "ECE", "Billed / 1k docs", "Prompt tokens / doc", "p99 latency"],
                  [[_label(s["run_id"]), _rate_ci(m["class_accuracy"]), _rate_ci(m["subclass_accuracy"]),
                    _rate_ci(m["unit_accuracy"]), _rate_ci(m["review_rate"]), _rate_ci(m["misroute_rate"]),
                    _rate_ci(m["auto_class_accuracy"]),
                    _f(m["aurc"], ".4f"),
                    f"{_pct(m['worst_class_recall']['value'])} ({m['worst_class_recall']['class'] or '–'})",
                    _f((s.get("calibration") or {}).get("ece"), ".3f"), _usd(billed_api_per_1k(s)[0]),
                    _f(m["prompt_tokens_per_doc"], ",.0f"), f"{_f((s.get('latency_ms') or {}).get('p99'), ',.0f')} ms"]
                   for s, m in ((s, s["decision_metrics"]) for s in arms)])
    out += ["Rates with 95% Wilson intervals. To a person, misroutes (auto-routed with the wrong class, per "
            "document) and unattended accuracy are at the primary (staging) cutoffs. AURC is the mean class error "
            "over every coverage, documents taken by falling confidence (lower is better). Billed / 1k counts an "
            "over-context refusal as $0.", ""]
    tuned = [s for s in arms if s.get("tuned_review")]
    if tuned:
        t0 = tuned[0]["tuned_review"]
        out += ["## Review at each arm's own tuned cutoffs (cross-fitted)", ""]
        out += _table(["Arm", "To a person (staging)", "Misroutes (staging)", "To a person (tuned)", "Misroutes (tuned)",
                       "Unattended class acc (tuned)", "Tuned cutoffs (all 1,000; in-sample)"],
                      [[_label(s["run_id"]), ((s.get("review") or {}).get("primary") or {}).get("routed"),
                        ((s.get("review") or {}).get("primary") or {}).get("misroutes"), t["routed"], t["misroutes"],
                        _pct(t["auto_class_accuracy"], 2),
                        ", ".join(f"{c} {v:.2f}" if v is not None else f"{c} none"
                                  for c, v in sorted(t["cutoffs_all_data"].items()))]
                       for s, t in ((s, s["tuned_review"]) for s in tuned)])
        out += [f"Each arm's cutoffs are fitted on its own answers the way `scripts/calibrate_reviewer.py` fits "
                f"them: per predicted class, the lowest confidence at which accepted answers reach "
                f"{t0['target']:.0%}. The counts are out of fold ({t0['folds']} seeded folds, each scored at cutoffs "
                "fitted on the other four), so no document is scored at cutoffs fitted on it. The cutoffs shown are "
                "fitted on all documents, as a deployment would set them; scoring them on these documents would be "
                "in-sample.", ""]
    for view, label in (("primary", "staging cutoffs"), ("tuned", "tuned cutoffs, out of fold")):
        overlap = (report.get("routing_overlap") or {}).get(view) or {}
        if not overlap:
            continue
        out += [f"## Who sends what to a person ({label})", ""]
        out += _table(["Pair (A vs B)", "Both", "Only A", "Only B", "Neither", "A's extra reviews that catch a B misroute",
                       "B's extra reviews that catch an A misroute"],
                      [[f"{_label(o['a'])} vs {_label(o['b'])}", o["both"], o["only_a"], o["only_b"], o["neither"],
                        o["only_a_catching_b_misroutes"], o["only_b_catching_a_misroutes"]] for o in overlap.values()])
    be = report.get("break_even") or {}
    if be.get("primary"):
        out += ["## Break-even review cost", ""]
        out += ["Total cost per 1,000 documents = billed API cost + documents sent to a person per 1,000 × the cost of "
                "one review. The review cost is an assumption, not a measurement; misroutes are not priced.", ""]
        for view, label in (("primary", "Staging cutoffs"), ("tuned", "Tuned cutoffs, out of fold")):
            b = be.get(view)
            if not b:
                continue
            out += [f"### {label}", ""]
            out += _table(["Arm", "API / 1k docs", "Basis", "Reviews / 1k", "Misroutes / 1k", "At $0.25", "At $1.00",
                           "At $5.00"],
                          [[_label(r), _usd(v["api_per_1k"]), v["basis"], _f(v["reviews_per_1k"], ",.0f"),
                            _f(v["misroutes_per_1k"], ",.0f"),
                            *(f"${v['api_per_1k'] + v['reviews_per_1k'] * c:,.2f}" for c in (0.25, 1.0, 5.0))]
                           for r, v in b["lines"].items()])
            crosses = [p for p in b["pairs"].values() if p["crossover_usd_per_review"]]
            if crosses:
                out += [f"- {_label(p['a'])} and {_label(p['b'])} cost the same at "
                        f"${p['crossover_usd_per_review']:.4f} a review." for p in crosses]
            env = b["envelope"]
            out += ["", "Lowest total: " + "; ".join(
                f"{_label(e['run_id'])} from ${e['from_usd_per_review']:.4f} a review" for e in env) + ".", ""]
        if not be.get("comparable"):
            out += [f"Not a cost comparison: {'; '.join(be.get('why_not') or [])}.", ""]
    return out


def render_md(report: Mapping[str, Any], title: str) -> str:
    """The filed Markdown report: headline, review at the cutoffs, class and subclass detail, tests, limits."""
    from mailroom_sandbox import sorter_arms

    arms = report["arms"]
    labels = report.get("labels") or list(CLASSES)
    stage = report.get("stage")
    out = [f"# {title}", ""]
    out += [f"Experiment `{KEY}` (plan: [2026-12-01-rb1-cmp1000.md](../../../../../docs/design/plans/"
            f"2026-12-01-rb1-cmp1000.md)), stage **{stage}**, {report['n']} paired documents, corpus revision "
            f"`{str(report.get('revision'))[:12]}`, labels 9.3.1-rc.18 with the reviewed subclass corrections (SHF-013). "
            f"Generated offline by `sandbox sorter-cmp report --stage {stage}` from the finished runs; do not edit.", ""]
    if stage == "smoke":
        out += ["> Smoke stage: 25 documents chosen to exercise the plumbing and the longest reads. These figures "
                "check that every arm runs, bills and scores; they are not evidence about the arms.", ""]
    out += ["## Headline", ""]
    out += _table(["Arm", "Model", "n", "Failed", "Class acc", "Macro-F1", "Macro P", "Macro R", "Subclass acc",
                   "Unit acc", "ECE", "AUROC"],
                  [[_label(s["run_id"]), f"`{s['model']}`", s["n"], s["failed"], _pct(s["class_accuracy"]),
                    _pct(s["class_macro_f1"]), _pct((s.get("class_detail") or {}).get("macro_precision")),
                    _pct((s.get("class_detail") or {}).get("macro_recall")), _pct(s["subclass_accuracy"]),
                    _pct(s["unit_accuracy"]), _f((s.get("calibration") or {}).get("ece"), ".3f"),
                    _f((s.get("calibration") or {}).get("auroc"), ".3f")] for s in arms])
    out += ["## Speed and cost", ""]
    out += _table(["Arm", "Latency mean", "p50", "p95", "p99", "Max", "Run wall", "Docs/min", "Billed cost",
                   "Basis", "Billed docs", "Per 1k docs", "Prompt tokens", "Completion tokens"],
                  [[_label(s["run_id"]), *(f"{_f((s.get('latency_ms') or {}).get(k), ',.0f')} ms"
                                           for k in ("mean", "p50", "p95", "p99", "max")),
                    f"{_f(s['runtime'].get('run_wall_seconds'), ',.0f')} s", _f(s['runtime'].get('docs_per_minute'), '.1f'),
                    _usd(s["cost"]["accurate_total_usd"]), s["cost"]["accurate_basis"] or "–",
                    f"{s['cost']['provider_reported_docs']}/{s['n']}",
                    _usd(sorter_arms.billed_per_1k(s)), f"{s['tokens']['prompt']:,}", f"{s['tokens']['completion']:,}"]
                   for s in arms])
    out += ["Billed cost is the provider's `usage.cost` when every document reported one, otherwise the list "
            "price (`Basis`). Latency is per request; run wall is the run's start to done.", ""]
    reach = [(s, s["context_reach"]) for s in arms if s.get("context_reach")]
    if reach:
        out += ["## Context reach", ""]
        out += _table(["Arm", "Longest document read", "Its prompt tokens", "Refused over context",
                       "Shortest refused"],
                      [[_label(s["run_id"]), f"{_f((r['longest_read'] or {}).get('chars'), ',.0f')} chars",
                        _f((r["longest_read"] or {}).get("prompt_tokens"), ",.0f"), len(r["refused"]),
                        f"{_f(r['shortest_refused_chars'], ',.0f')} chars" if r["refused"] else "–"]
                       for s, r in reach])
        for s_, r in reach:
            for d in r["refused"]:
                if d.get("prompt_tokens_elsewhere"):
                    out += [f"- {_label(s_['run_id'])} refused `{d['doc_id']}` ({_f(d['chars'], ',.0f')} chars); "
                            "the arms that read it were billed "
                            + ", ".join(f"{_f(t, ',.0f')} prompt tokens ({_label(o)})"
                                        for o, t in sorted(d["prompt_tokens_elsewhere"].items())) + "."]
        out += ["", "Every arm reads whole documents. A document longer than a decision model's context is refused "
                "(Decisions API `max_tokens_exceeded`) and scored as a failure; the model's limit lies between "
                "its longest document read and its shortest refused.", ""]
    out += _decision_sections(report)
    out += ["## Human review at the class-calibrated cutoffs", ""]
    out += _review_section(arms, "primary")
    oos = report.get("out_of_sample")
    if oos:
        out += [f"### Out of sample ({oos['n']} documents)", "",
                f"Every arm without the {oos['excluded']} documents that the primary cutoffs of "
                f"{', '.join(_label(r) for r in oos['fitted_by'])} were fitted on.", ""]
        out += _review_section(arms, "primary_out_of_sample")
    sens = [(s, name, v) for s in arms for name, v in sorted(((s.get("review") or {}).get("sensitivity") or {}).items())]
    if sens:
        out += ["### Sensitivity cutoffs", ""]
        out += _table(["Arm", "Set", "To a person", "Review rate", "Misroutes", "Unattended class acc", "Source"],
                      [[_label(s["run_id"]), name, f"{v['routed']}/{v['n']}", _pct(v["review_rate"]), v["misroutes"],
                        _pct(v["auto_class_accuracy"]), f"`{v['source']}`"] for s, name, v in sens])
    deltas = [(b, p) for b, p in (report.get("pairs") or {}).items() if p.get("review_delta")]
    if deltas:
        out += ["### Review change against the reference", ""]
        out += _table(["Arm", "To a person (arm / reference)", "Reduction", "Share", "Hours saved", "Misroutes (arm / ref)"],
                      [[_label(b), f"{d['routed']} / {d['routed_reference']}", d["review_reduction_docs"],
                        _pct(d["review_reduction_share"]), _f(d["review_hours_reduction"], ".1f"),
                        f"{d['misroutes']} / {d['misroutes_reference']}"]
                       for b, d in ((b, p["review_delta"]) for b, p in deltas)])
    out += ["## Review by truth class (primary cutoffs)", ""]
    out += _table(["Class", *(_label(s["run_id"]) for s in arms)],
                  [[c, *(_by_class((s.get("review") or {}).get("primary"), c) for s in arms)] for c in labels])
    out += ["Cells: documents to a person / continued unattended / misroutes among them.", ""]
    out += ["## One cutoff for every class", ""]
    sweeps = [(s, s.get("risk_coverage") or []) for s in arms]
    cut = [row["cutoff"] for row in sweeps[0][1]] if sweeps and sweeps[0][1] else []
    out += _table(["Cutoff", *(_label(s["run_id"]) for s, _ in sweeps)],
                  [[f"{c:.2f}", *(f"{row['routed']} to a person, {row['misroutes']} misroutes"
                                  for _, sw in sweeps for row in sw if row["cutoff"] == c)] for c in cut])
    out += ["## Class precision, recall and F1", ""]
    out += _table(["Class", "Support", *(f"{_label(s['run_id'])} P / R / F1" for s in arms)],
                  [[c, ((arms[0].get("class_detail") or {}).get("per_class", {}).get(c) or {}).get("support", "–"),
                    *(" / ".join(_pct(((s.get("class_detail") or {}).get("per_class", {}).get(c) or {}).get(k))
                                 for k in ("precision", "recall", "f1")) for s in arms)] for c in labels])
    out += ["## Class confusion", ""]
    for s in arms:
        detail = s.get("class_detail") or {}
        if not detail:
            continue
        out += [f"**{_label(s['run_id'])}** (rows truth, columns predicted)", ""]
        out += _table(["Truth \\ predicted", *detail["cols"]],
                      [[t, *(detail["matrix"][t].get(c, 0) for c in detail["cols"])] for t in detail["rows"]])
    out += ["## Subclass accuracy", ""]
    out += _table(["Class", *(_label(s["run_id"]) for s in arms)],
                  [[c, *(_sub_cell((s.get("subclass_detail") or {}).get(c)) for s in arms)] for c in labels])
    out += ["Cells: correct / scored (accuracy; accuracy given the right class). Most frequent subclass errors:", ""]
    for s in arms:
        errors = [f"{c}: {e['truth']} → {e['pred']} ({e['n']})" for c, sub in (s.get("subclass_detail") or {}).items()
                  for e in sub["confusions"][:3]]
        out.append(f"- {_label(s['run_id'])}: " + ("; ".join(errors) if errors else "none"))
    out.append("")
    if report.get("exposure"):
        out += ["## Exposure strata", ""]
        out += _table(["Stratum", "n", "Class acc"], [[k, v["n"], _pct(v["class_accuracy"])]
                                                      for k, v in report["exposure"].items()])
    if report.get("pairs"):
        out += ["## Paired tests against the reference", ""]
        out += _table(["Arm", "Δ class acc (95% CI)", "Δ macro-F1 (95% CI)", "Δ unit acc (95% CI)", "McNemar class p",
                       "Macro-F1 permutation p", "Non-inferior macro-F1", "Non-inferior unit"],
                      [[_label(b), _ci(p["differences"]["class_accuracy"]), _ci(p["differences"]["class_macro_f1"]),
                        _ci(p["differences"]["unit_accuracy"]), _f(p["tests"]["mcnemar_class"]["p_value"], ".4f"),
                        _f(p["tests"]["paired_macro_f1_permutation"]["p_value"], ".4f"),
                        p["tests"]["noninferiority_macro_f1"].get("non_inferior"),
                        p["tests"]["noninferiority_unit"].get("non_inferior")]
                       for b, p in report["pairs"].items()])
        out += [f"Δ is the arm minus the reference, {_label(report['reference'])}. Non-inferiority margins: macro-F1 "
                f"{report['margins']['class_macro_f1']}, unit accuracy {report['margins']['unit_accuracy']}.", ""]
        why = sorter_arms.cost_not_comparable(report, [s["run_id"] for s in arms])
        out += ["Cost claim: " + ("not made: " + "; ".join(why) if why else
                                  "the billed costs qualify for a cost comparison."), ""]
    if report.get("strata"):
        out += ["Exposure strata of each pair are in the JSON (`strata`).", ""]
    out += ["## Limits", ""] + [f"- {limit}" for limit in LIMITS] + [""]
    out += ["## Full digest", "", "```text", sorter_arms.render(report) if report.get("pairs") else
            _single_digest(report), "```", ""]
    return "\n".join(out)


def _single_digest(report: Mapping[str, Any]) -> str:
    from mailroom_sandbox import sorter_cutoffs

    return "\n".join(sorter_cutoffs.render(report))


def _ci(d: Mapping[str, Any] | None) -> str:
    if not d or d.get("estimate") is None:
        return "–"
    lo, hi = d.get("ci95") or (None, None)
    return f"{100 * d['estimate']:+.1f} ({_f(100 * lo if lo is not None else None, '+.1f')}, " \
           f"{_f(100 * hi if hi is not None else None, '+.1f')})"


def _by_class(review: Mapping[str, Any] | None, cls: str) -> str:
    v = ((review or {}).get("by_class") or {}).get(cls)
    return "–" if not v else f"{v['routed']} / {v['auto']} / {v['misroutes']}"


def _sub_cell(sub: Mapping[str, Any] | None) -> str:
    if not sub:
        return "–"
    return f"{sub['correct']}/{sub['scored']} ({_pct(sub['accuracy'])}; {_pct(sub['accuracy_given_class'])})"


def _review_section(arms: Sequence[Mapping[str, Any]], key: str) -> list[str]:
    rows = []
    for s in arms:
        v = (s.get("review") or {}).get(key)
        if not v:
            continue
        rows.append([_label(s["run_id"]), f"{v['routed']}/{v['n']}", _pct(v["review_rate"]),
                     _pct(v["review_reduction_vs_all"]), v["misroutes"], _f(v["misroutes_per_1k_docs"], ".1f"),
                     _pct(v["auto_class_accuracy"]), _pct(v["auto_subclass_accuracy"]), v["subclass_misroutes"],
                     v["avoidable_reviews"], _f(v["review_hours"], ".1f"), _f(v["review_hours_per_1k_docs"], ".1f"),
                     ", ".join(f"{k} {n}" for k, n in v["reasons"].items()) or "–"])
    return _table(["Arm", "To a person", "Review rate", "Reviews avoided vs all-human", "Misroutes", "Per 1k",
                   "Unattended class acc", "Unattended subclass acc", "Subclass wrong unattended", "Avoidable reviews",
                   "Review hours", "Hours per 1k", "Reasons"], rows) + [
        "A document goes to a person when its arm failed, gave no or an unknown class or no confidence, answered "
        "below its predicted class's cutoff, or (decision arms) parked it by the question set's contract. A "
        "misroute is a wrong class that continued unattended.", ""]


def _write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text if text.endswith("\n") else text + "\n", encoding="utf-8")


def _portable(text: str) -> str:
    from mailroom_sandbox.paths import portable_text

    return portable_text(text)


def write_reports(stage: str, *, base: Path | None = None, runs: Path | None = None,
                  gate: Mapping[str, Any] | None = None, out: Path | None = None, refresh_index: bool = True,
                  figures: bool = True) -> list[Path]:
    """File every report the stage's finished arms allow (under ``out``, default the experiment folder)."""
    base = base or root()
    runs = runs or runs_root()
    out_dir = out or reports_dir(base)
    analysis, figs = out_dir / "analysis", out_dir / "figures"
    prefix = f"{KEY}-{stage}"
    done = [a for a in ARMS if arm_state(a.run_id(stage), runs)["state"] == "done"]
    written: list[Path] = []

    def emit(name: str, report: Mapping[str, Any], title: str) -> None:
        text = json.dumps(report, indent=2, sort_keys=True, default=_json_default)
        for path, body in ((analysis / f"{name}.json", text), (analysis / f"{name}.md", render_md(report, title))):
            _write(path, _portable(body))
            written.append(path)

    if gate is not None:
        for path, body in ((analysis / f"{KEY}-smoke-gate.json", json.dumps(gate, indent=2, sort_keys=True, default=str)),
                           (analysis / f"{KEY}-smoke-gate.md", render_gate(gate))):
            _write(path, _portable(body))
            written.append(path)
    for arm in done:
        emit(f"{prefix}-{arm.suffix}.report", arm_report(arm.run_id(stage), stage, base=base, runs=runs),
             f"{KEY} {stage}: {arm.label}")
    for a, b in combinations(done, 2):
        emit(f"{prefix}-{a.suffix}-vs-{b.suffix}.comparison",
             comparison_report([a.run_id(stage), b.run_id(stage)], stage, base=base, runs=runs),
             f"{KEY} {stage}: {a.label} vs {b.label}")
    if len(done) >= 2:  # every finished arm: an arm added later joins once it has run
        refs = [a.run_id(stage) for a in done]
        report = comparison_report(refs, stage, base=base, runs=runs)
        emit(f"{prefix}-all-arms.comparison", report,
             f"{KEY} {stage}: all {_COUNT_WORDS.get(len(done), len(done))} arms")
        for name, body in ((f"{prefix}-all-arms.metrics.csv", metrics_csv(report)),
                           (f"{prefix}-all-arms.break-even.csv", break_even_csv(report))):
            _write(analysis / name, body)
            written.append(analysis / name)
        if figures:
            written += _figures(report, refs, figs, prefix, runs)
    summary = analysis / f"{prefix}.summary.md"
    _write(summary, render_summary(stage, runs=runs, out=out_dir))
    written.append(summary)
    if refresh_index:
        from mailroom_sandbox import report_campaigns as rc

        rc.build_campaign(CAMPAIGN, root=base / "reports" / "campaigns")
    return written


def _csv(rows: Sequence[Sequence[Any]]) -> str:
    import csv
    import io

    buf = io.StringIO()
    csv.writer(buf, lineterminator="\n").writerows(rows)
    return buf.getvalue()


def metrics_csv(report: Mapping[str, Any]) -> str:
    """One row per arm and metric (value, 95% interval, k, n): the flat table the figures read."""
    rows: list[list[Any]] = [["run_id", "metric", "view", "value", "lo", "hi", "k", "n"]]
    for s in report["arms"]:
        m = s.get("decision_metrics") or {}
        for key in ("class_accuracy", "subclass_accuracy", "unit_accuracy", "review_rate", "misroute_rate",
                    "auto_class_accuracy"):
            if m.get(key):
                v = m[key]
                rows.append([s["run_id"], key, "primary", v["value"], v["lo"], v["hi"], v["k"], v["n"]])
        for key in ("aurc", "prompt_tokens_per_doc", "completion_tokens_per_doc"):
            rows.append([s["run_id"], key, "", m.get(key), "", "", "", s["n"]])
        rows.append([s["run_id"], "worst_class_recall", (m.get("worst_class_recall") or {}).get("class"),
                     (m.get("worst_class_recall") or {}).get("value"), "", "", "", s["n"]])
        for key in ("ece", "brier", "auroc"):
            rows.append([s["run_id"], key, "", (s.get("calibration") or {}).get(key), "", "", "", s["n"]])
        rows.append([s["run_id"], "billed_api_per_1k_usd", billed_api_per_1k(s)[1], billed_api_per_1k(s)[0], "", "", "",
                     s["n"]])
        for key in ("p50", "p95", "p99", "mean"):
            rows.append([s["run_id"], f"latency_{key}_ms", "", (s.get("latency_ms") or {}).get(key), "", "", "", s["n"]])
        rows.append([s["run_id"], "run_wall_seconds", "", (s.get("runtime") or {}).get("run_wall_seconds"), "", "", "",
                     s["n"]])
        t = s.get("tuned_review") or {}
        if t:
            for key in ("routed", "misroutes"):
                rows.append([s["run_id"], f"tuned_{key}", "tuned_out_of_fold", t[key], "", "", "", t["n"]])
    return _csv(rows)


def break_even_csv(report: Mapping[str, Any]) -> str:
    """Per view and arm: the line (API cost, reviews and misroutes per 1,000); per pair: the crossover."""
    rows: list[list[Any]] = [["view", "kind", "run_id", "other", "api_per_1k_usd", "reviews_per_1k", "misroutes_per_1k",
                              "crossover_usd_per_review", "basis"]]
    be = report.get("break_even") or {}
    for view in ("primary", "tuned"):
        b = be.get(view)
        if not b:
            continue
        for r, v in b["lines"].items():
            rows.append([view, "line", r, "", v["api_per_1k"], v["reviews_per_1k"], v["misroutes_per_1k"], "", v["basis"]])
        for p in b["pairs"].values():
            rows.append([view, "pair", p["a"], p["b"], "", "", "", p["crossover_usd_per_review"] or "", ""])
    return _csv(rows)


def _json_default(value: Any) -> Any:
    if isinstance(value, (set, frozenset)):
        return sorted(value)
    return str(value)


def _figures(report: Mapping[str, Any], refs: Sequence[str], figs: Path, prefix: str, runs: Path) -> list[Path]:
    from mailroom_sandbox import comparison_figures, sorter_arms

    arms = [sorter_arms.load_arm(r, runs_root=runs) for r in refs]
    ids = sorted(set(arms[0].items))
    latencies = {a.run_id: [float(a.items[i]["latency_ms"]) / 1000.0 for i in ids
                            if isinstance((a.items.get(i) or {}).get("latency_ms"), (int, float))] for a in arms}
    prompt_tokens = {a.run_id: [float(a.items[i]["prompt_tokens"]) for i in ids
                                if isinstance((a.items.get(i) or {}).get("prompt_tokens"), (int, float))] for a in arms}
    refused = {a.run_id: {d["doc_id"] for d in context_reach(a)["refused"]} for a in arms}
    reach = {a.run_id: [((a.chars or {}).get(i), (a.items.get(i) or {}).get("prompt_tokens"), i in refused[a.run_id])
                        for i in ids if (a.chars or {}).get(i) is not None] for a in arms}
    written = []
    for name, svg in comparison_figures.build(report, latencies, prompt_tokens, reach).items():
        path = figs / f"{prefix}-all-arms.{name}.svg"
        _write(path, svg)
        written.append(path)
    return written


def render_gate(gate: Mapping[str, Any]) -> str:
    pending = list(gate.get("pending") or [])
    ran_ok = all(e.get("ok") for r, e in (gate.get("arms") or {}).items() if r not in pending)
    verdict = "PASSED" if gate.get("ok") else ("INCOMPLETE" if pending and ran_ok else "FAILED")
    lines = [f"# {KEY} smoke gate: {verdict}", "",
             "Pre-registered in the plan (\"Smoke gate\"). The full arms may start only while this gate passed and is "
             "current: `sandbox sorter-cmp next` re-checks the fingerprinted files, the code since the smoke commit "
             f"`{gate.get('smoke_commit')}`, and each full lock against its smoke lock.", ""]
    if pending:
        lines += [f"Not yet smoked: {', '.join(f'`{r}`' for r in pending)}. The gate opens once every arm has passed.",
                  ""]
    for run_id, entry in (gate.get("arms") or {}).items():
        lines += [f"## {_label(run_id)} (`{run_id}`): {'pass' if entry.get('ok') else 'FAIL'}", ""]
        lines += _table(["Criterion", "Result", "Detail"],
                        [[c["name"], "pass" if c["ok"] else "**FAIL**", c["detail"]] for c in entry["criteria"]])
        proj = entry.get("projection")
        if proj and proj.get("documents"):
            lines += [f"Projection ({proj['basis']}): full run ${proj['projected_cost_usd']:.2f}, "
                      f"about {proj['projected_wall_seconds'] / 60:.0f} minutes at the arm's concurrency.", ""]
    lines += ["## Experiment checks", ""]
    lines += _table(["Check", "Result", "Detail"], [[c["name"], "pass" if c["ok"] else "**FAIL**", c["detail"]]
                                                   for c in gate.get("checks") or []])
    lines += ["Fingerprinted files (sha256):", ""] + [f"- `{k}` `{v[:16]}`" for k, v in
                                                     sorted((gate.get("fingerprint") or {}).items())] + [""]
    return "\n".join(lines)


def render_summary(stage: str, *, runs: Path | None = None, out: Path | None = None) -> str:
    """The stage's index: every arm's state and the files filed for it."""
    prefix = f"{KEY}-{stage}"
    analysis = (out or reports_dir()) / "analysis"
    lines = [f"# {KEY} {stage} stage", "",
             f"Plan: [2026-12-01-rb1-cmp1000.md](../../../../../docs/design/plans/2026-12-01-rb1-cmp1000.md). "
             f"Rebuilt by `sandbox sorter-cmp report --stage {stage}`.", ""]
    rows = []
    for arm in ARMS:
        s = arm_state(arm.run_id(stage), runs)
        report = analysis / f"{prefix}-{arm.suffix}.report.md"
        rows.append([arm.label, f"`{arm.run_id(stage)}`", s["state"], f"{s.get('items', 0)}",
                     s.get("failed", 0), _usd(s.get("billed_usd")),
                     f"[report]({report.name})" if report.is_file() else "–"])
    lines += _table(["Arm", "Run", "State", "Items", "Failed", "Billed", "Report"], rows)
    comparisons = sorted(p.name for p in analysis.glob(f"{prefix}-*.comparison.md")) if analysis.is_dir() else []
    lines += ["Comparisons:", ""] + ([f"- [{n}]({n})" for n in comparisons] or ["- none yet"]) + [""]
    gate_file = analysis / f"{KEY}-smoke-gate.json"
    if stage == "smoke" and gate_file.is_file():
        gate = json.loads(gate_file.read_text(encoding="utf-8"))
        lines += [f"Smoke gate: **{'passed' if gate.get('ok') else 'failed'}** "
                  f"([{KEY}-smoke-gate.md]({KEY}-smoke-gate.md)).", ""]
    return "\n".join(lines)


# --------------------------------------------------------------------------- commands


def _sandbox(*args: str) -> list[str]:
    exe = Path(sys.executable).parent / "sandbox"
    return [str(exe) if exe.exists() else "sandbox", *args]


def dedicated_key() -> str | None:
    """The dedicated billing key: the environment first, then the sandbox ``.env`` files (never logged)."""
    value = (os.environ.get(KEY_ENV) or "").strip()
    if value or os.environ.get("SANDBOX_SKIP_DOTENV"):
        return value or None
    from dotenv import dotenv_values

    from mailroom_sandbox.paths import dotenv_files

    for path in dotenv_files():
        value = (dotenv_values(path).get(KEY_ENV) or "").strip()
        if value:
            return value
    return None


def _env(run_id: str | None = None, base: Path | None = None, *, key: str | None = None) -> dict[str, str]:
    # A worktree's .venv imports the main checkout; this checkout's src must win (#312).
    env = dict(os.environ)
    env["PYTHONPATH"] = os.pathsep.join([str((base or root()) / "src"), *filter(None, [env.get("PYTHONPATH")])])
    env.pop("CLAUDECODE", None)
    if key:  # set in the environment, it wins over .env (load_dotenv never overrides)
        env["OPENROUTER_API_KEY"] = key
    if run_id:  # also the served provider of every call outside the run store
        env.setdefault("SANDBOX_SERVED_LOG", f"data/runtime/{KEY}/served-{run_id}.jsonl")
    return env


def _key_or_refuse() -> str | None:
    key = dedicated_key()
    if not key:
        print(f"sorter-cmp: {KEY_ENV} is not set: add the dedicated key to the sandbox .env (or export it); "
              "these runs never bill the default key", file=sys.stderr)
    return key


def commands(run_id: str, initials: str) -> list[list[str]]:
    config = f"config/runs/{run_id}.yaml"
    return [_sandbox("run", "preflight", "--config", config),
            _sandbox("run", "start", "--config", config, "--initials", initials)]


Runner = Callable[[list[str], dict[str, str]], int]


def _call(cmd: list[str], env: dict[str, str]) -> int:
    return subprocess.call(cmd, cwd=root(), env=env)


def _print_cmds(cmds: Sequence[Sequence[str]]) -> None:
    for cmd in cmds:
        print("$ " + " ".join([Path(cmd[0]).name, *cmd[1:]]))


def _initials_ok(initials: str | None) -> bool:
    return bool(_INITIALS.match(initials or ""))


def run_smoke(initials: str | None, *, arms: str | Sequence[str] | None = None, dry_run: bool = False,
              run: Runner = _call) -> int:
    try:
        chosen = select_arms(arms)
    except ValueError as exc:
        print(f"sorter-cmp: {exc}", file=sys.stderr)
        return 2
    problems = check()
    if problems:
        print("sorter-cmp: fix these before spending:\n  " + "\n  ".join(problems), file=sys.stderr)
        return 2
    if not dry_run and not _initials_ok(initials):
        print("sorter-cmp: --initials (2-6 capital letters, the approving human's) is required", file=sys.stderr)
        return 2
    key = None if dry_run else _key_or_refuse()
    if not dry_run and not key:
        return 2
    if slice_chars() is None:  # the gate projects the smoke onto the prepared slice; preflight spends nothing
        prepare = _sandbox("run", "preflight", "--config", f"config/runs/{ARMS[0].run_id('full')}.yaml")
        _print_cmds([prepare])
        if not dry_run:
            code = run(prepare, _env(ARMS[0].run_id("full"), key=key))
            if code != 0:
                print(f"sorter-cmp: preflight of the slice exited {code}; stopping", file=sys.stderr)
                return code
    for arm in chosen:
        run_id = arm.run_id("smoke")
        state = arm_state(run_id)
        if state["state"] == "done":
            print(f"{run_id}: done")
            continue
        if state["state"] not in ("not_started", "locked"):
            print(f"sorter-cmp: {run_id} is {state['state']}: `sandbox run resume --config config/runs/{run_id}.yaml`, "
                  "or archive it before a fresh smoke", file=sys.stderr)
            return 2
        cmds = commands(run_id, initials or "XX")
        _print_cmds(cmds)
        if dry_run:
            continue
        for cmd in cmds:
            code = run(cmd, _env(run_id, key=key))
            if code != 0:
                print(f"sorter-cmp: `{' '.join(cmd[1:4])}` exited {code}; stopping", file=sys.stderr)
                return code
    if dry_run:
        return 0
    return run_gate(chosen)


def run_gate(arms: Sequence[ArmDef] | None = None) -> int:
    """Evaluate the smoke gate, then file it with the smoke reports."""
    preflight_hint = None
    if slice_chars() is None:
        preflight_hint = ("the cost and wall projections need a prepared slice: "
                          f"`sandbox run preflight --config config/runs/{ARMS[0].run_id('full')}.yaml` (no spend)")
    gate = evaluate_gate()
    paths = write_reports("smoke", gate=gate)
    print(render_gate(gate))
    print(f"filed {len(paths)} files under {reports_dir().relative_to(root())}")
    if preflight_hint and not gate["ok"]:
        print(f"hint: {preflight_hint}", file=sys.stderr)
    if arms is not None and len(arms) < len(ARMS):  # a partial smoke: its own arms must pass
        own = all(gate["arms"][a.run_id("smoke")]["ok"] for a in arms)
        print(f"smoke of {', '.join(a.short for a in arms)}: {'passed' if own else 'FAILED'}; the gate opens once "
              f"every arm has passed (still to smoke: {', '.join(gate['pending']) or 'none'})")
        return 0 if own else 1
    return 0 if gate["ok"] else 1


def run_next(initials: str | None, *, dry_run: bool = False, run: Runner = _call) -> int:
    problems = check()
    if problems:
        print("sorter-cmp: fix these before spending:\n  " + "\n  ".join(problems), file=sys.stderr)
        return 2
    refusal = gate_refusal()
    if refusal:
        print(f"sorter-cmp: the full arms are locked: {refusal}", file=sys.stderr)
        return 2
    states = [arm_state(a.run_id("full")) for a in ARMS]
    cost = projected_costs()
    run_id, why = next_arm(states, cost)
    if run_id is None:
        print(f"sorter-cmp: {why}", file=sys.stderr)
        return 2 if "finish it first" in (why or "") else 0
    if not dry_run and not _initials_ok(initials):
        print("sorter-cmp: --initials (2-6 capital letters, the approving human's) is required", file=sys.stderr)
        return 2
    preflight, start = commands(run_id, initials or "XX")
    _print_cmds([preflight, start])
    if dry_run:
        return 0
    key = _key_or_refuse()
    if not key:
        return 2
    code = run(preflight, _env(run_id, key=key))
    if code != 0:
        print(f"sorter-cmp: preflight exited {code}; stopping", file=sys.stderr)
        return code
    smoke_id = run_id.replace(f"{KEY}-", f"{KEY}-smoke-", 1)
    full_lock = json.loads((runs_root() / run_id / "spec.lock.json").read_text(encoding="utf-8"))
    smoke_lock = json.loads((runs_root() / smoke_id / "spec.lock.json").read_text(encoding="utf-8"))
    drift = lock_drift(full_lock, smoke_lock)
    if drift:
        print(f"sorter-cmp: {run_id}'s lock differs from its smoke run's in {drift}; nothing started", file=sys.stderr)
        return 2
    code = run(start, _env(run_id, key=key))
    if code != 0:
        print(f"sorter-cmp: start exited {code}; stopping", file=sys.stderr)
        return code
    state = arm_state(run_id)
    if state["state"] != "done":
        print(f"sorter-cmp: {run_id} is {state['state']}; resume it before the next arm", file=sys.stderr)
        return 1
    paths = write_reports("full")
    print((reports_dir() / "analysis" / f"{KEY}-full-{run_id.removeprefix(KEY + '-')}.report.md").read_text(
        encoding="utf-8"))
    after, _ = next_arm([arm_state(a.run_id("full")) for a in ARMS], cost)
    print(f"filed {len(paths)} files under {reports_dir().relative_to(root())}")
    print(f"\nPAUSED after {run_id}. Review its report; "
          + (f"`sandbox sorter-cmp next --initials <XX>` starts {after}." if after
             else "every arm is done: the all-arms comparison is filed."))
    return 0


def run_status() -> int:
    for stage in STAGES:
        print(f"{stage}:")
        for n, arm in enumerate(ARMS, 1):
            s = arm_state(arm.run_id(stage))
            size = SMOKE_SIZE if stage == "smoke" else SLICE_SIZE
            print(f"  {n}. {arm.run_id(stage):32} {s['state']:11} items {s.get('items', 0)}/{size} "
                  f"failed {s.get('failed', 0)} billed ${s.get('billed_usd', 0.0):.4f}")
    refusal = gate_refusal()
    print("smoke gate: " + ("passed and current" if refusal is None else refusal))
    print(f"billing key {KEY_ENV}: " + ("set" if dedicated_key() else "NOT SET (smoke and next refuse)"))
    if refusal is None:
        run_id, why = next_arm([arm_state(a.run_id("full")) for a in ARMS], projected_costs())
        print(f"next: {run_id}" if run_id else f"next: none ({why})")
    return 0


def run_check() -> int:
    problems = check()
    for p in problems:
        print(f"FAIL {p}")
    print("ready: no problems found" if not problems else f"{len(problems)} problem(s)")
    return 1 if problems else 0


def run_report(stage: str) -> int:
    if not any(arm_state(a.run_id(stage))["state"] == "done" for a in ARMS):
        print(f"sorter-cmp: no {stage} arm has finished", file=sys.stderr)
        return 2
    paths = write_reports(stage)
    print(f"filed {len(paths)} files under {reports_dir().relative_to(root())}")
    return 0


def _overrides(args: Any) -> list[str]:
    """Shared ``--model`` / ``--prompt`` / ``--agent-model`` / ``--profile`` typed with this command."""
    from mailroom_sandbox.autoresearch.cli import _override_given, _profile_given

    return [flag for flag, given in (("--model", _override_given(args, "model", "--model", "--mo")),
                                     ("--prompt", _override_given(args, "prompt", "--prompt", "--prom")),
                                     ("--agent-model", _override_given(args, "agent_models", "--agent-model", "--a")),
                                     ("--profile", _profile_given(args))) if given]


def cli(args: Any) -> int:
    """``sandbox sorter-cmp`` handler."""
    cmd = getattr(args, "sorter_cmp_cmd", None)
    ignored = _overrides(args)
    if ignored:  # the committed configs set every model, prompt and provider; an override would not apply
        print(f"sorter-cmp: does not apply {', '.join(ignored)}: the arms' committed configs set the provider, "
              "models and prompts", file=sys.stderr)
        return 2
    if cmd == "check":
        return run_check()
    if cmd == "status":
        return run_status()
    if cmd == "smoke":
        return run_smoke(args.initials, arms=args.arms, dry_run=args.dry_run)
    if cmd == "gate":
        return run_gate()
    if cmd == "next":
        return run_next(args.initials, dry_run=args.dry_run)
    if cmd == "report":
        return run_report(args.stage)
    print("usage: sandbox sorter-cmp {check,status,smoke,gate,next,report}", file=sys.stderr)
    return 2


def register(sub: Any, leaf: Any) -> None:
    """``sandbox sorter-cmp``: the rb1-cmp1000 classification comparison."""
    parser = sub.add_parser(
        "sorter-cmp", parents=[leaf],
        help="rb1-cmp1000: Haiku 5.5 vs jev-1.14 vs Luna classification on 1,000 documents, one arm at a time "
             "behind a smoke gate (plan docs/design/plans/2026-12-01-rb1-cmp1000.md)")
    cmds = parser.add_subparsers(dest="sorter_cmp_cmd")
    check_p = cmds.add_parser("check", parents=[leaf], help="offline pre-spend checks: documents, configs, prices, cutoffs")
    status = cmds.add_parser("status", parents=[leaf],
                             help="every arm's state and billed cost, the smoke gate and the next step")
    smoke = cmds.add_parser("smoke", parents=[leaf],
                            help="PAID: run the 25-document smoke arms, then file the gate and smoke reports")
    smoke.add_argument("--arms", help="comma-separated arms to smoke (haiku, qwen, jev, luna); default all")
    nxt = cmds.add_parser("next", parents=[leaf],
                          help="PAID: preflight and start the next full arm only (needs a passing, current smoke "
                               "gate), file its reports, then pause")
    for p in (smoke, nxt):
        p.add_argument("--initials", help="the approving human's initials (2-6 capital letters); never defaulted")
        p.add_argument("--dry-run", action="store_true", help="print the commands; run nothing")
    gate = cmds.add_parser("gate", parents=[leaf],
                           help="re-evaluate the smoke gate from the finished smoke runs and file it (offline)")
    report = cmds.add_parser("report", parents=[leaf], help="rebuild every report of a stage from finished runs (offline)")
    report.add_argument("--stage", choices=STAGES, default="full")
    for p in (parser, check_p, status, smoke, nxt, gate, report):
        p.set_defaults(handler=cli)


__all__ = ["ARMS", "KEY", "KEY_ENV", "LIMITS", "dedicated_key", "select_arms", "arm_report", "arm_state", "check", "cli", "code_changed", "comparison_report",
           "config_drift", "evaluate_gate", "fingerprint", "fit_affine", "gate_refusal", "lock_drift", "next_arm",
           "project", "register", "render_gate", "render_md", "run_next", "run_smoke", "write_reports"]
