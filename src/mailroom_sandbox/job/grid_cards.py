"""SAND-037 score & cost cards for the aligned specialist grid.

Every grid run exports one card (markdown + JSON) and every fleet shape gets one
finalized suite card, all under ``reports/SAND-37/``::

    reports/SAND-37/1L4/<specialist>/<run_id>.card.md     # one per 1×L4 run
    reports/SAND-37/1L4/<specialist>/<run_id>.card.json
    reports/SAND-37/1L4/L4x1-SCORE-COST-CARD.md           # finalized 1×L4 suite card
    reports/SAND-37/1L4/L4x1-SCORE-COST-CARD.json
    reports/SAND-37/2L4/...                                # same for 2×L4 (L4x2-…)
    reports/SAND-37/probes/<specialist>/<run_id>.card.md  # SAND-40 validation probes

SAND-40 probe cards stay in ``probes/``. They are not cells of the 1×L4 or
2×L4 suite. ``collect_master`` reads them only for the master card's matched
probe appendix and never pools them, so a probe cannot fill a scorecard column.

The card follows the S2a/S2b score-card template: a conditions table, then one
Metric | Value table grouped into Run, Time, Cost, Tokens, Throughput, Latency,
Engine (vLLM /metrics), Quality and clause scoring, then the error ledger and
per-document rows. Values are measured from the run store (items, lock, serving
record, ``vllm_metrics_{before,after}.json``); nothing is inferred. A field the
run did not capture renders as "not captured".

The JSON twin is the post hoc source of truth: the suite card is rebuilt from the
committed ``*.card.json`` files, so it never needs the gitignored run stores.
"""

from __future__ import annotations

import json
import logging
import statistics
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping

from llm_dojo_scoring import aggregate_sandbox_scores

from mailroom_sandbox.job.checkpoint import RunStore
from mailroom_sandbox.paths import repo_root

_log = logging.getLogger("mailroom_sandbox.job.grid_cards")

SCHEMA = "sandbox.grid-card/v1"
ROOT_REL = Path("reports") / "SAND-37"
SHAPE_DIRS: dict[int, str] = {1: "1L4", 2: "2L4"}
SUITE_STEMS: dict[int, str] = {1: "L4x1-SCORE-COST-CARD", 2: "L4x2-SCORE-COST-CARD"}
RUNBOOK_FOR_REPLICAS: dict[int, str] = {1: "grid-1l4", 2: "grid-2l4"}

# SAND-042 writes its own study folder so the SAND-37/39/40 tree stays untouched.
STUDY_BY_PREFIX: tuple[tuple[str, str], ...] = (("sand42-", "SAND42"),)


def study_for_run(run_id: str | None) -> str:
    """Report study folder for a run id (default: the SAND-37 grid tree)."""
    rid = str(run_id or "")
    for prefix, study in STUDY_BY_PREFIX:
        if rid.startswith(prefix):
            return study
    return ROOT_REL.name


def study_root(run_id: str | None, *, repo: Path | None = None) -> Path:
    return (repo or repo_root()) / "reports" / study_for_run(run_id)


def condition_dir(run_id: str | None, replicas: int) -> str:
    """Folder for one experimental condition under a study root.

    SAND-042 has five conditions — {1×L4, 2×L4} × {client concurrency 8, 16} plus the
    2×L4 C32 saturation point (SAND-047) — so
    its folders are ``1L4-c8`` … ``2L4-c32`` rather than the SAND-037 ``1L4``/``2L4``
    (which would merge C8 and C16 into one folder).
    """
    from mailroom_sandbox.job.specialist_posture import sand42_cell_label

    label = sand42_cell_label(run_id)
    if label:
        shape, _, concurrency = label.removeprefix("sand42-").partition("-")
        return f"{shape.upper()}-{concurrency}"
    return SHAPE_DIRS.get(int(replicas), f"{int(replicas)}L4")

# Specialist folder and display label, in grid order.
SPECIALISTS: tuple[tuple[str, str, str], ...] = (
    ("correspondence_specialist", "correspondence", "Correspondence"),
    ("insurance_claims_specialist", "insurance_claims", "Insurance Claims"),
    ("corporate_records_specialist", "corporate_records", "Corporate Records"),
    ("contracts_specialist", "contracts", "Contracts"),
    ("merger_agreement_specialist", "merger_agreement", "Merger Agreements"),
)
_FOLDER = {task: folder for task, folder, _ in SPECIALISTS}
_LABEL = {task: label for task, _, label in SPECIALISTS}

NOT_CAPTURED = "not captured"


# ── helpers ──────────────────────────────────────────────────────────────────


def _d(value: Any) -> dict[str, Any]:
    return dict(value) if isinstance(value, Mapping) else {}


def _num(value: Any) -> float | None:
    try:
        return None if value is None else float(value)
    except (TypeError, ValueError):
        return None


def _p95(values: list[float]) -> float | None:
    if not values:
        return None
    ordered = sorted(values)
    return ordered[min(len(ordered) - 1, int(round(0.95 * (len(ordered) - 1))))]


def _read_json(path: Path) -> dict[str, Any]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def _error_kind(error: Any) -> str:
    text = str(error or "").strip()
    if not text:
        return "unknown"
    return text.split(":", 1)[0].strip() or "unknown"


def _probe_run(run_id: str) -> bool:
    """True for a SAND-40 validation probe or gate check. Those cards are not scorecard cells."""
    from mailroom_sandbox.job.specialist_posture import SAND40_CHECK_CELLS, SAND40_PROBE_CELLS

    return run_id in SAND40_PROBE_CELLS or run_id in SAND40_CHECK_CELLS


def card_dir(task: str, replicas: int, *, repo: Path | None = None, run_id: str | None = None) -> Path:
    folder = _FOLDER.get(task, task)
    root = study_root(run_id, repo=repo)
    if run_id and _probe_run(run_id):
        return root / "probes" / folder
    return root / condition_dir(run_id, replicas) / folder


def card_paths(run_id: str, task: str, replicas: int, *, repo: Path | None = None) -> dict[str, Path]:
    base = card_dir(task, replicas, repo=repo, run_id=run_id)
    return {"dir": base, "md": base / f"{run_id}.card.md", "json": base / f"{run_id}.card.json"}


def suite_paths(replicas: int, *, repo: Path | None = None) -> dict[str, Path]:
    base = (repo or repo_root()) / ROOT_REL / SHAPE_DIRS[int(replicas)]
    stem = SUITE_STEMS[int(replicas)]
    return {"dir": base, "md": base / f"{stem}.md", "json": base / f"{stem}.json"}


# ── engine telemetry (vLLM /metrics before/after) ───────────────────────────


def _midrun_block(store: RunStore) -> dict[str, Any] | None:
    """The mid-run KV/queue sample, collapsed for the card.

    Two producers write this artifact under one name:
      * ``scrape-metrics --label mid`` (periodic from the runbook, or an ad-hoc probe)
        writes the latest doc plus a ``.series.jsonl`` holding every sample;
      * ``scripts/sand42/midrun_kv.py fold`` writes the cell-level sampler's aggregate.
    Both collapse to one shape here: ``replicas`` = the latest sample per replica and
    ``cell_max`` = the maximum of each gauge over every sample, in the scrape's own bare
    key names (``kv_cache_usage_perc``, not ``vllm:kv_cache_usage_perc``).
    """
    doc = _read_json(store.dir / "vllm_metrics_mid.json") or _read_json(
        store.dir / "vllm_metrics_midrun.json"
    )
    entries: list[dict[str, Any]] = []
    series_path = store.dir / "vllm_metrics_mid.series.jsonl"
    if series_path.is_file():
        for line in series_path.read_text(encoding="utf-8").splitlines():
            try:
                entries.append(json.loads(line))
            except ValueError:
                continue
    if not doc and not entries:
        return None

    gauges = ("kv_cache_usage_perc", "num_requests_running", "num_requests_waiting")
    latest: dict[str, dict[str, Any]] = {}
    maxima: dict[str, float] = {}

    def _ingest(rep: Mapping[str, Any], *, is_latest: bool) -> None:
        for g in gauges:
            v = rep.get(g)
            if isinstance(v, (int, float)):
                maxima[g] = max(maxima.get(g, float("-inf")), float(v))

    # the doc's own cell_max may carry the older `vllm:`-prefixed keys
    for key, val in (doc or {}).get("cell_max", {}).items():
        if isinstance(val, (int, float)):
            maxima[key.removeprefix("vllm:")] = max(
                maxima.get(key.removeprefix("vllm:"), float("-inf")), float(val)
            )
    for rid, rep in ((doc or {}).get("replicas") or {}).items():
        if isinstance(rep, dict):
            latest[str(rid)] = rep
            _ingest(rep, is_latest=True)
    for entry in entries:                        # oldest → newest: the last write wins
        for rid, rep in (entry.get("replicas") or {}).items():
            if isinstance(rep, dict):
                latest[str(rid)] = rep
                _ingest(rep, is_latest=True)

    out = dict(doc or {})
    out["replicas"] = latest
    out["cell_max"] = {k: round(v, 4) for k, v in maxima.items()}
    if entries:
        out["samples"] = int((doc or {}).get("samples") or 0) + len(entries)
    return out


def _engine_block(store: RunStore, replicas: int) -> dict[str, Any]:
    before = _read_json(store.dir / "vllm_metrics_before.json")
    after = _read_json(store.dir / "vllm_metrics_after.json")
    if not after:
        return {"captured": False, "expected_replicas": replicas}
    b_reps = _d(before.get("replicas"))
    rows = []
    for key, rep in sorted(_d(after.get("replicas")).items()):
        rep = _d(rep)
        prev = _d(b_reps.get(key))

        def delta(name: str) -> float | None:
            now = _num(rep.get(name))
            if now is None:
                return None
            return now - (_num(prev.get(name)) or 0.0)

        rows.append(
            {
                "replica": key,
                "requests": delta("requests"),
                "preemptions": delta("preemptions"),
                "length_finishes": delta("length_finishes"),
                "ttft_mean_seconds": _num(rep.get("ttft_mean_seconds")),
                "prefix_cache_hit_rate": _num(rep.get("prefix_cache_hit_rate")),
                "kv_cache_usage_perc": _num(rep.get("kv_cache_usage_perc")),
            }
        )
    return {
        "captured": True,
        "expected_replicas": replicas,
        "coverage": after.get("coverage"),
        "replicas": rows,
        "scrape_errors": list(after.get("errors") or []),
        "gpu": _container_telemetry(store),
        # Mid-run sample. The before/after scrapes fire at the run's drained edges, where
        # kv_cache_usage_perc is 0 by construction, so this is the only real KV/queue
        # reading. Written by `scrape-metrics --label mid` (periodic from the runbook, or
        # an ad-hoc probe), or by scripts/sand42/midrun_kv.py fold for the cell-level
        # sampler. Same file name either way so both producers are readable here.
        "midrun": _midrun_block(store),
    }


def _container_telemetry(store: RunStore) -> dict[str, Any]:
    """SAND-042: nvidia-smi samples taken inside the serving replica(s).

    The Modal container appends one JSON line per sample to a Modal Volume; the
    runbook's after-scrape pulls it to ``container_telemetry_after.json``. Absent
    on every pre-SAND-042 run (and on a scrape that could not reach the volume),
    so the block says so rather than inventing zeros.
    """
    from mailroom_sandbox.job.container_telemetry import summarize_samples

    doc = _read_json(store.dir / "container_telemetry_after.json")
    if not doc:
        return {"captured": False, "reason": "no container telemetry file for this run"}
    return summarize_samples(doc)


# ── per-run card ─────────────────────────────────────────────────────────────


# Characters per Qwen3 token for legal / business English, measured by the per-run fits below on
# the SAND-37/39/40 contracts cells (4.39–4.58). Used when a run cannot be fitted: every document
# truncated to the same cap (frozen merger), or chunked runs whose re-samples blur the call count.
FALLBACK_CHARS_PER_TOKEN = 4.5
_FIT_RATIO_RANGE = (3.0, 6.0)


def _input_profile(store: RunStore, posture: Mapping[str, Any], *, split=None) -> dict[str, tuple[int, int]]:
    """``item_id -> (model calls, document characters sent)`` under the run's input knobs."""
    from mailroom_sandbox.eval.agents import _doc_text, chunk_window

    rows = store.dataset_rows()
    cap = int(posture.get("max_input_chars") or 0)
    out: dict[str, tuple[int, int]] = {}
    if posture.get("chunk_chars"):
        window, overlap = chunk_window(
            cap, int(posture["chunk_chars"]), int(posture.get("overlap_chars") or 8_000)
        )
        split = split or _vendor_split_chunks()
        for r in rows:
            chunks = split(_doc_text(dict(r)), window, overlap)
            out[str(r.get("id"))] = (len(chunks), sum(len(c) for c in chunks))
        return out
    for r in rows:
        try:
            n = len(_doc_text(dict(r)))
        except Exception:  # noqa: BLE001 — a row without text just has no profile
            continue
        out[str(r.get("id"))] = (1, min(n, cap) if cap else n)
    return out


def token_split(docs: list[Mapping[str, Any]], *, chunked: bool = False) -> dict[str, Any] | None:
    """Split prompt tokens into instructions/template and document text; completion is the output.

    Fits ``prompt_tokens = I × calls + chars / r`` over successful documents (I = instruction
    and template tokens per call, r = characters per token). When the fit is not identifiable —
    every document cut to the same cap, or a chunked run whose re-samples add uncounted calls —
    document tokens use ``FALLBACK_CHARS_PER_TOKEN`` and instructions take the remainder.
    """
    pts = [
        (float(d["prompt_tokens"]), float(d["calls"]), float(d["input_chars"]), float(d.get("completion_tokens") or 0))
        for d in docs
        if d.get("ok") and d.get("prompt_tokens") and d.get("calls") and d.get("input_chars")
    ]
    if not pts:
        return None
    n = len(pts)
    ratio, method = None, "fallback"
    xs = [x for _, _, x, _ in pts]
    mean_x = sum(xs) / n
    spread = (sum((x - mean_x) ** 2 for x in xs) / n) ** 0.5 / mean_x if mean_x else 0.0
    if not chunked and n >= 8 and spread >= 0.1:
        scc = sum(c * c for _, c, _, _ in pts)
        scx = sum(c * x for _, c, x, _ in pts)
        sxx = sum(x * x for x in xs)
        scp = sum(c * p for p, c, _, _ in pts)
        sxp = sum(x * p for p, _, x, _ in pts)
        det = scc * sxx - scx * scx
        if det:
            inst = (scp * sxx - scx * sxp) / det
            slope = (scc * sxp - scx * scp) / det
            if slope > 0 and inst > 0 and _FIT_RATIO_RANGE[0] <= 1 / slope <= _FIT_RATIO_RANGE[1]:
                ratio, method = 1 / slope, "fit"
    ratio = ratio or FALLBACK_CHARS_PER_TOKEN
    prompt = sum(p for p, _, _, _ in pts)
    document = min(prompt, sum(x for _, _, x, _ in pts) / ratio)
    calls = sum(c for _, c, _, _ in pts)
    completion = sum(o for _, _, _, o in pts)
    return {
        "documents": n,
        "method": method,
        "chars_per_token": ratio,
        "calls": calls,
        "instruction_tokens": prompt - document,
        "document_tokens": document,
        "completion_tokens": completion,
        "instruction_per_call": (prompt - document) / calls if calls else None,
        "per_document": {
            "instruction": (prompt - document) / n,
            "document": document / n,
            "completion": completion / n,
        },
    }


def _pipeline_block(store: RunStore, items: list[dict[str, Any]]) -> dict[str, Any]:
    """Routing outcomes of a connected run, whole-run and per expected class."""
    expected = {str(row.get("id")): str(row.get("expected_doc_class") or "unknown")
                for row in store.dataset_rows()}

    def outcomes(rows: list[dict[str, Any]]) -> dict[str, Any]:
        preds = [_d(row.get("pred")) for row in rows]
        scores = [_d(row.get("score")) for row in rows]
        stages = Counter(str(pred.get("stage") or "unknown") for pred in preds)

        def mean(key: str) -> float | None:
            values = [float(s[key]) for s in scores if isinstance(s.get(key), (int, float))]
            return statistics.fmean(values) if values else None

        latency = [float(row["latency_ms"]) / 1000.0 for row in rows if row.get("latency_ms") is not None]
        return {
            "documents": len(rows),
            "stages": dict(stages),
            "review_rate": stages["review"] / len(rows) if rows else None,
            "class_correct": mean("class_correct"),
            "stage_correct": mean("stage_correct"),
            "extraction_mean": mean("overall_extraction_score"),
            "latency_p95": _p95(latency),
        }

    block = outcomes(items)
    causes: Counter[str] = Counter()
    for pred in (_d(item.get("pred")) for item in items):
        if pred.get("stage") == "review":
            causes.update(pred.get("review_causes") or ["no_cause_recorded"])
    block["review_causes"] = dict(causes.most_common())
    by_class: dict[str, list[dict[str, Any]]] = {}
    for item in items:
        by_class.setdefault(expected.get(str(item.get("item_id")), "unknown"), []).append(item)
    block["by_class"] = {name: outcomes(rows) for name, rows in sorted(by_class.items())}
    # A class without a decision reviewer gets the LLM band, which a confident sorter skips.
    reviewer = _d((store.read_lock() or {}).get("reviewer"))
    cutoffs = _d(reviewer.get("classes"))
    for name, row in block["by_class"].items():
        row["reviewer"] = f"{reviewer.get('backend')}:{reviewer.get('model')}" if name in cutoffs else None
        row["reviewer_cutoff"] = cutoffs.get(name)
    return block


def collect_card(
    store: RunStore,
    *,
    wall_seconds: float | None = None,
    scores: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Every metric the card shows, measured from one run store."""
    from mailroom_sandbox.job import metrics
    from mailroom_sandbox.job.specialist_posture import posture_for_run

    lock = store.read_lock() or {}
    engine = _d(lock.get("engine"))
    vllm = _d(engine.get("vllm"))
    modal = _d(engine.get("modal"))
    job = _d(lock.get("job"))
    dataset = _d(lock.get("dataset"))
    prompt = _d(lock.get("prompt"))
    task = str(lock.get("task") or "")
    run_id = str(lock.get("run_id") or store.run_id)
    replicas = max(1, int(modal.get("max_containers") or 1))
    concurrency = max(1, int(job.get("concurrency") or 1))
    gpu = str(modal.get("gpu") or "L4")
    rate = metrics.gpu_usd_per_hour(gpu)
    # Prefer the knobs frozen at preflight over the live posture table: a later
    # posture edit must never rewrite what a historical card says the run used.
    locked_knobs = _d(_d(lock.get("agent_knobs")).get(task))
    posture = {**(posture_for_run(run_id) or {}), **locked_knobs}

    items = store.load_items()
    try:
        profile = _input_profile(store, posture) if posture else {}
    except Exception:  # noqa: BLE001 — the split is descriptive; never fail a card over it
        _log.warning("input profile unavailable for %s", run_id, exc_info=True)
        profile = {}
    rec = metrics.serving_record_from_store(store, wall_seconds=wall_seconds, scores=scores)
    n = len(items)
    ok_rows = [i for i in items if i.get("ok") is not False]
    err_rows = [i for i in items if i.get("ok") is False]

    wall = _num(rec.get("wall_seconds"))
    busy_usd = wall * replicas * rate / 3600.0 if wall else None
    # What the run actually metered: the billed window (the run's own container
    # telemetry, from metrics.serving_record_from_store) x replicas x GPU rate.
    # Computed from the run, never scraped from a billing CLI. Falls back to the
    # busy figure so a pre-telemetry run still shows a number rather than a blank.
    billed_usd = _num(rec.get("estimated_gpu_cost_usd")) or busy_usd
    ptok = sum(int(i.get("prompt_tokens") or 0) for i in ok_rows)
    ctok = sum(int(i.get("completion_tokens") or 0) for i in ok_rows)
    tot = ptok + ctok
    compl = [int(i["completion_tokens"]) for i in ok_rows if i.get("completion_tokens") is not None]
    lat_ok = [float(i["latency_ms"]) / 1000.0 for i in ok_rows if i.get("latency_ms") is not None]
    lat_all = [float(i["latency_ms"]) / 1000.0 for i in items if i.get("latency_ms") is not None]
    parallelism = (sum(lat_all) / wall) if wall and lat_all else None

    item_scores = [_d(i.get("score")) for i in ok_rows]
    overall = [float(s["overall_extraction_score"]) for s in item_scores
               if isinstance(s.get("overall_extraction_score"), (int, float))]
    suite_overall = [float(s["suite_overall_extraction_score"]) for s in item_scores
                     if isinstance(s.get("suite_overall_extraction_score"), (int, float))]
    # Pipeline items carry the adherence fraction: valid means every key conformed.
    schema = [bool(s["schema_valid"]) if "schema_valid" in s else s["schema_adherence"] >= 1.0
              for s in item_scores if "schema_valid" in s or "schema_adherence" in s]
    method = next((s.get("scoring_method") for s in item_scores if s.get("scoring_method")), None)

    clause: dict[str, Any] = {}
    # The schema headlines keep the clause score beside the entity score, so a method that
    # ends +contract_schema or +merger_schema still aggregates CUAD or MAUD.
    method_text = str(method or "")
    if method_text.endswith(("+cuad", "+contract_schema")):
        clause = aggregate_sandbox_scores("cuad", item_scores)
    elif method_text.endswith(("+maud", "+merger_schema")):
        clause = aggregate_sandbox_scores("maud", item_scores)

    temperature = posture.get("temperature")
    temperature_source = "posture knob" if temperature is not None else "vendored call site"
    if temperature is None:
        temperature = 0.1

    agents = _d(prompt.get("agents"))
    prompt_file = next((str(_d(v).get("file")) for v in agents.values() if _d(v).get("file")), None)
    if task == "pipeline":
        prompt_file = f"{len(agents)} agent prompts"

    card = {
        "schema": SCHEMA,
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "run_id": run_id,
        "task": task,
        "specialist": _LABEL.get(task, task),
        "n": int(dataset.get("limit") or n),
        "conditions": {
            "model": engine.get("model"),
            "image_tag": modal.get("image_tag"),
            "modal_app": modal.get("app"),
            "gpu": gpu,
            "gpu_usd_per_hour": rate,
            "replicas": replicas,
            "concurrency": concurrency,
            "prompt": prompt_file,
            "temperature": temperature,
            "temperature_source": temperature_source,
            "max_tokens": posture.get("max_tokens"),
            "max_input_chars": posture.get("max_input_chars"),
            "max_retries": job.get("max_retries"),
            "dataset": {
                "repo": dataset.get("repo"),
                "config": dataset.get("config"),
                "split": dataset.get("split"),
                "revision": str(dataset.get("revision") or "")[:8] or None,
                "seed": dataset.get("sample_seed"),
                "fingerprint": rec.get("dataset_fingerprint"),
            },
            "engine": {
                "quantization": vllm.get("quantization"),
                "kv_cache_dtype": vllm.get("kv_cache_dtype") or "auto",
                "cuda_graphs": not bool(vllm.get("enforce_eager")),
                "cudagraph_capture_sizes": vllm.get("cudagraph_capture_sizes"),
                "max_model_len": vllm.get("max_model_len"),
                "max_num_seqs": vllm.get("max_num_seqs"),
                "max_inputs": vllm.get("max_inputs"),
                "prefix_caching": vllm.get("enable_prefix_caching"),
                "thinking": vllm.get("enable_thinking"),
            },
            "spec_hash": store.spec_hash(),
            **_optimized_conditions(posture, vllm),
        },
        "time": {
            "wall_seconds": wall,
            "gpu_seconds": _num(rec.get("gpu_seconds")),
            "cold_boot_seconds": _num(rec.get("cold_boot_seconds")),
        },
        "cost": {
            # Two windows, two questions. `busy` is the GPU $ attributable to the busy
            # interval; `billed` is what the run metered — its own container-telemetry
            # window x replicas x rate, computed from the run rather than scraped from
            # a billing CLI. Per-document figures use `billed`: that is the money spent.
            "busy_gpu_usd": busy_usd,
            "billed_gpu_usd": _num(rec.get("estimated_gpu_cost_usd")),
            "billed_seconds": _num(rec.get("gpu_seconds")),
            "idle_usd": _num(rec.get("idle_estimated_usd")),
            "idle_seconds": _num(rec.get("idle_container_seconds")),
            "usd_per_document": billed_usd / n if billed_usd and n else None,
            "usd_per_ok_document": billed_usd / len(ok_rows) if billed_usd and ok_rows else None,
            "usd_per_million_tokens": billed_usd / tot * 1e6 if billed_usd and tot else None,
        },
        "tokens": {
            "prompt": ptok,
            "completion": ctok,
            "total": tot,
            "completion_share": ctok / tot if tot else None,
            "per_document": tot / len(ok_rows) if ok_rows else None,
            "completion_p95": _p95([float(c) for c in compl]),
            "completion_max": max(compl) if compl else None,
        },
        "throughput": {
            "tokens_per_second": tot / wall if wall and tot else None,
            "tokens_per_second_per_gpu": tot / wall / replicas if wall and tot else None,
            "documents_per_minute": n / wall * 60.0 if wall and n else None,
            # The per-GPU rate the master card / comparison read: nothing ever
            # produced this key, so their `documents/min/GPU` row read
            # "not captured" while the cell card's same-labelled row silently
            # showed the ABSOLUTE rate (wrong by the replica count).
            "documents_per_minute_per_gpu": (n / wall * 60.0 / replicas) if wall and n and replicas else None,
        },
        "latency": {
            "mean": statistics.mean(lat_ok) if lat_ok else None,
            "p50": statistics.median(lat_ok) if lat_ok else None,
            "p95": _p95(lat_ok),
            "max": max(lat_ok) if lat_ok else None,
        },
        "concurrency": {
            "parallelism": parallelism,
            "occupancy": parallelism / concurrency if parallelism else None,
            "slot_utilization": _num(rec.get("slot_utilization")),
        },
        "engine_telemetry": _engine_block(store, replicas),
        "quality": {
            "documents": n,
            "ok": len(ok_rows),
            "errors": len(err_rows),
            "error_kinds": dict(Counter(_error_kind(i.get("error")) for i in err_rows)),
            "overall_mean": statistics.mean(overall) if overall else None,
            "overall_sd": statistics.pstdev(overall) if len(overall) > 1 else None,
            "overall_min": min(overall) if overall else None,
            "overall_max": max(overall) if overall else None,
            "suite_overall_mean": statistics.mean(suite_overall) if suite_overall else None,
            "schema_valid_rate": sum(schema) / len(schema) if schema else None,
            "parse_errors": sum(1 for s in item_scores if s.get("parse_error")),
            "scoring_method": method,
            "clause": clause,
        },
        "documents": [
            {
                "item_id": i.get("item_id"),
                "ok": i.get("ok") is not False,
                "score": _d(i.get("score")).get("overall_extraction_score"),
                "latency_seconds": float(i["latency_ms"]) / 1000.0 if i.get("latency_ms") is not None else None,
                "prompt_tokens": i.get("prompt_tokens"),
                "completion_tokens": i.get("completion_tokens"),
                "calls": (profile.get(str(i.get("item_id"))) or (None, None))[0],
                "input_chars": (profile.get(str(i.get("item_id"))) or (None, None))[1],
                "error": str(i.get("error"))[:160] if i.get("error") else None,
            }
            for i in items
        ],
    }
    if task == "pipeline":
        card["pipeline"] = _pipeline_block(store, items)
    card["tokens"]["split"] = token_split(card["documents"], chunked=bool(posture.get("chunk_chars")))
    return card


# ── formatting ───────────────────────────────────────────────────────────────


def _f(value: Any, digits: int = 2, suffix: str = "") -> str:
    if value is None:
        return NOT_CAPTURED
    if isinstance(value, bool):
        return "on" if value else "off"
    if isinstance(value, int):
        return f"{value:,}{suffix}"
    if isinstance(value, float):
        return f"{value:,.{digits}f}{suffix}"
    return f"{value}{suffix}"


def _usd(value: Any, digits: int = 6) -> str:
    return NOT_CAPTURED if value is None else f"${float(value):,.{digits}f}"


def _pct(value: Any, digits: int = 1) -> str:
    return NOT_CAPTURED if value is None else f"{float(value) * 100:.{digits}f}%"


def _per_replica(rows: list[dict[str, Any]], key: str, fmt) -> str:
    if not rows:
        return NOT_CAPTURED
    return " / ".join(fmt(r.get(key)) for r in rows)


def _engine_text(e: Mapping[str, Any]) -> str:
    graphs = "CUDA graphs " + str(e.get("cudagraph_capture_sizes") or "") if e.get("cuda_graphs") else "eager"
    thinking = "thinking off" if e.get("thinking") is False else "thinking on"
    return (
        f"{e.get('quantization') or 'none'} · {e.get('kv_cache_dtype')} KV · {graphs} · "
        f"prefix caching {'on' if e.get('prefix_caching') else 'off'} · {thinking}"
    )


def _split_rows(split: Mapping[str, Any] | None) -> list[tuple[str, str]]:
    """Per-document token split rows: instructions/template, document text, output."""
    if not split:
        return []
    per = split["per_document"]
    total = per["instruction"] + per["document"] + per["completion"]
    basis = (
        f"fit across documents, {split['chars_per_token']:.2f} chars/token"
        if split["method"] == "fit"
        else f"document chars ÷ {split['chars_per_token']:.1f} chars/token; instructions are the remainder"
    )
    return [
        ("Per document: instructions + template", f"{_f(per['instruction'], 0)} ({_pct(per['instruction'] / total)})"),
        ("Per document: document text", f"{_f(per['document'], 0)} ({_pct(per['document'] / total)})"),
        ("Per document: output", f"{_f(per['completion'], 0)} ({_pct(per['completion'] / total)})"),
        ("Instruction tokens per model call", f"{_f(split['instruction_per_call'], 0)} over {_f(split['calls'], 0)} calls"),
        ("Token split basis", basis),
    ]


def _gpu_rows(gpu: Any) -> list[tuple[str, str]]:
    """SAND-042 GPU hardware rows for the card's engine section.

    Absent on every pre-SAND-042 run, so it says so rather than printing zeros —
    the same honesty rule the engine block follows for a missing scrape.
    """
    g = gpu if isinstance(gpu, dict) else {}
    if not g.get("captured"):
        return [("**GPU hardware (nvidia-smi)**", NOT_CAPTURED)]

    def stat(key: str, digits: int = 1, suffix: str = "") -> str:
        block = g.get(key)
        if not isinstance(block, dict) or block.get("mean") is None:
            return NOT_CAPTURED
        return (
            f"{_f(block['mean'], digits, suffix)} "
            f"(min {_f(block['min'], digits)} / max {_f(block['max'], digits)})"
        )

    util = g.get("util_mean_perc")
    cov = g.get("sampling_coverage_pct")
    rows = [
        ("**GPU hardware (nvidia-smi)**", f"{g.get('samples')} samples · {g.get('src')}"),
        (
            "GPU utilization",
            (
                f"{_f(util, 1, ' %')} mean (p95 {_f(g.get('util_p95_perc'), 1)} / "
                f"peak {_f(g.get('util_peak_perc'), 1)} / min {_f(g.get('util_min_perc'), 1)})"
                if util is not None
                else NOT_CAPTURED
            ),
        ),
        (
            "Sampling coverage",
            (
                f"{_f(cov, 1, ' %')}"
                + (" — **below the 90% gate (issue #128)**" if cov is not None and cov < 90 else "")
                if cov is not None
                else NOT_CAPTURED
            ),
        ),
        ("GPU power draw", stat("power_draw_w", 1, " W")
            + (f" of {_f(g.get('power_limit_w', {}).get('mean'), 0, ' W')} cap"
               if isinstance(g.get("power_limit_w"), dict) and g["power_limit_w"].get("mean")
               else "")),
        ("GPU memory bandwidth", stat("utilization_memory_perc", 1, " %")),
        ("GPU SM clock", stat("clocks_sm_mhz", 0, " MHz")),
        ("GPU temperature", stat("temperature_c", 1, " C")),
        ("GPU memory used", stat("memory_used_mib", 0, " MiB")),
    ]
    return rows


def _card_rows(c: Mapping[str, Any]) -> list[tuple[str, str]]:
    """(metric, value) rows in template order; section headers carry an empty value."""
    cond, t, cost, tok = c["conditions"], c["time"], c["cost"], c["tokens"]
    thr, lat, conc, q = c["throughput"], c["latency"], c["concurrency"], c["quality"]
    eng = c["engine_telemetry"]
    reps = eng.get("replicas") or []
    rows: list[tuple[str, str]] = [
        ("**Run**", ""),
        ("Run ID", f"`{c['run_id']}`"),
        ("GPUs / replicas", str(cond["replicas"])),
        ("Concurrency", f"{cond['concurrency']} ({cond['concurrency'] // max(cond['replicas'], 1)} per replica)"),
        ("Documents", str(c["n"])),
        ("Spec hash", f"{str(cond.get('spec_hash') or '')[:8]}…" if cond.get("spec_hash") else NOT_CAPTURED),
        ("**Time**", ""),
        ("Wall (busy)", _f(t["wall_seconds"], 2, " s")),
        ("GPU seconds", _f(t["gpu_seconds"], 2, " s")),
        ("Cold boot", _f(t["cold_boot_seconds"], 2, " s")),
        ("**Cost**", ""),
        ("Busy-window GPU $", _usd(cost["busy_gpu_usd"])),
        ("Billed GPU $", _usd(cost["billed_gpu_usd"])),
        ("Billed seconds", _f(cost.get("billed_seconds"), 2, " s")),
        ("Idle $", f"{_usd(cost['idle_usd'])} ({_f(cost['idle_seconds'], 2, ' s')})" if cost["idle_usd"] is not None else NOT_CAPTURED),
        ("Cost per document", _usd(cost["usd_per_document"])),
        ("Cost per ok document", _usd(cost["usd_per_ok_document"])),
        ("Cost per 1M tokens", _usd(cost["usd_per_million_tokens"], 4)),
        ("**Tokens**", ""),
        ("Prompt tokens", _f(tok["prompt"])),
        ("Completion tokens", f"{_f(tok['completion'])} ({_pct(tok['completion_share'])})"),
        ("Total tokens", _f(tok["total"])),
        ("Tokens per document", _f(tok["per_document"], 0)),
        *_split_rows(tok.get("split")),
        ("Completion p95 / max (ok docs)", f"{_f(tok['completion_p95'], 0)} / {_f(tok['completion_max'])}"),
        ("**Throughput**", ""),
        ("Tokens / second", _f(thr["tokens_per_second"], 1)),
        ("Tokens / second per L4", _f(thr["tokens_per_second_per_gpu"], 1)),
        ("Documents / minute", _f(thr["documents_per_minute"], 2)),
        ("**Latency (per document, ok rows)**", ""),
        ("Mean", _f(lat["mean"], 2, " s")),
        ("p50", _f(lat["p50"], 2, " s")),
        ("p95", _f(lat["p95"], 2, " s")),
        ("Max", _f(lat["max"], 2, " s")),
        ("**Engine (vLLM /metrics)**", ""),
        ("Parallelism (Σ latency ÷ wall)", f"{_f(conc['parallelism'], 2)}× of {cond['concurrency']}" if conc["parallelism"] else NOT_CAPTURED),
        ("Slot occupancy", _pct(conc["occupancy"])),
        ("Coverage", str(eng.get("coverage")) if eng.get("captured") else NOT_CAPTURED),
        ("Requests per replica (this run)", _per_replica(reps, "requests", lambda v: _f(v, 0))),
        ("Mean TTFT per replica", _per_replica(reps, "ttft_mean_seconds", lambda v: _f(v, 3, " s"))),
        ("Prefix-cache hit per replica", _per_replica(reps, "prefix_cache_hit_rate", _pct)),
        ("Preemptions per replica (this run)", _per_replica(reps, "preemptions", lambda v: _f(v, 0))),
        ("Length-capped finishes per replica (this run)", _per_replica(reps, "length_finishes", lambda v: _f(v, 0))),
        *(_gpu_rows(eng.get("gpu"))),
        ("**Quality**", ""),
        ("Overall extraction score", f"{_f(q['overall_mean'], 4)} (sd {_f(q['overall_sd'], 3)})" if q["overall_mean"] is not None else NOT_CAPTURED),
        ("Score min / max", f"{_f(q['overall_min'], 4)} / {_f(q['overall_max'], 4)}"),
        ("Scoring method", f"`{q['scoring_method']}`" if q["scoring_method"] else NOT_CAPTURED),
        ("Schema-valid rate", _f(q["schema_valid_rate"], 2)),
        ("Parse errors", str(q["parse_errors"])),
        ("Errors", f"{q['errors']} / {q['documents']}"),
    ]
    clause = q.get("clause") or {}
    if clause.get("kind") == "cuad":
        rows += [
            ("**Clause scoring (CUAD)**", ""),
            ("Docs with CUAD labels", str(clause["docs_labeled"])),
            ("Micro precision / recall / F1", f"{_f(clause['precision'], 3)} / {_f(clause['recall'], 3)} / {_f(clause['f1'], 3)}"),
            ("Metadata value checks", f"{clause['value_correct']} / {clause['value_checked']}"),
            ("Suite field score (mean)", _f(q["suite_overall_mean"], 4)),
        ]
    elif clause.get("kind") == "maud":
        rows += [
            ("**Clause scoring (MAUD)**", ""),
            ("Questions answered / labeled", f"{clause['answered']} / {clause['questions']} ({_pct(clause['coverage'])})"),
            ("Micro accuracy", _pct(clause["accuracy"])),
            ("Precision on answered", _pct(clause["precision_answered"])),
            ("Clean subset", f"{clause['clean_correct']} / {clause['clean_questions']}"),
            ("Suite field score (mean)", _f(q["suite_overall_mean"], 4)),
        ]
    # SAND-049: state the paired n in one place. ``n`` counts documents RUN; a delta can only
    # use documents that produced a score, which is fewer when a document errored or when the
    # class's task-native metric has no ground truth for it. Reading "Documents | 50" beside
    # "Errors | 1 / 50" and inferring 49 — or missing it entirely — is how a 44-document paired
    # delta gets mistaken for a 50-document one.
    _labeled = clause.get("docs_labeled")
    _paired = _labeled if isinstance(_labeled, int) else q["ok"]
    _why = []
    if q["errors"]:
        _why.append(f"{q['errors']} error{'s' if q['errors'] != 1 else ''}")
    if isinstance(_labeled, int) and _labeled < q["ok"]:
        _why.append(f"{q['ok'] - _labeled} with no ground truth for the class metric")
    rows += [
        ("**Paired n**", ""),
        ("Documents a paired delta can use",
         f"{_paired} of {q['documents']}" + (f" ({'; '.join(_why)})" if _why else "")),
    ]
    return rows


def render_card_md(c: Mapping[str, Any], *, figure: str | None = None) -> str:
    cond = c["conditions"]
    ds = cond["dataset"]
    eng = cond["engine"]
    shape = f"{cond['replicas']}× L4"
    lines = [
        f"# {c['specialist']} — {shape} · C{cond['concurrency']} · n={c['n']}",
        "",
        f"**Run:** `{c['run_id']}` · **Model:** {cond['model']} · vLLM {cond['image_tag']} · "
        f"Modal `{cond['modal_app']}` · {cond['gpu']} @ ${cond['gpu_usd_per_hour']:.2f}/GPU-hr",
        "",
        "## Conditions",
        "",
        "| Condition | Value |",
        "| --- | --- |",
        f"| Task | {c['task']} |",
        f"| Prompt | {cond['prompt'] or NOT_CAPTURED} |",
        f"| Temperature | {cond['temperature']} ({cond['temperature_source']}) |",
        f"| Output cap (max_tokens) | {_f(cond['max_tokens'])} |",
        f"| Input cap (max_input_chars) | {_f(cond['max_input_chars'])} |",
        *_sampling_rows(cond),
        f"| Job retries | {cond['max_retries']} |",
        f"| Dataset | {ds['repo']} {ds['config']} @ {ds['revision']}, split={ds['split']}, seed {ds['seed']} |",
        f"| Draw | {c['n']} docs (fingerprint {ds['fingerprint'] or NOT_CAPTURED}) |",
        f"| Engine | {_engine_text(eng)} |",
        f"| Admission | max_model_len {eng['max_model_len']} · max_num_seqs {eng['max_num_seqs']} per replica · max_inputs {eng['max_inputs']} |",
        "",
        "## Score & cost card",
        "",
        "| Metric | Value |",
        "| --- | ---: |",
    ]
    lines += [f"| {k} | {v} |" for k, v in _card_rows(c)]
    q = c["quality"]
    if q["error_kinds"]:
        lines += ["", "## Errors", "", "| Error | Count |", "| --- | ---: |"]
        lines += [f"| {k} | {v} |" for k, v in sorted(q["error_kinds"].items())]
    if figure:  # SAND-042 run dashboard, living beside the card markdown
        lines += ["", "## Figure", "", f"![{c['specialist']} run dashboard]({figure})"]
    lines += [
        "",
        "## Per-document results",
        "",
        "| # | Document | OK | Score | Latency (s) | Prompt tok | Completion tok | Error |",
        "| ---: | --- | --- | ---: | ---: | ---: | ---: | --- |",
    ]
    for idx, d in enumerate(c["documents"], 1):
        err = (d["error"] or "").replace("|", "/")
        lines.append(
            f"| {idx} | `{d['item_id']}` | {'yes' if d['ok'] else 'no'} | "
            f"{_f(d['score'], 4) if d['score'] is not None else '—'} | "
            f"{_f(d['latency_seconds'], 1) if d['latency_seconds'] is not None else '—'} | "
            f"{d['prompt_tokens'] if d['prompt_tokens'] is not None else '—'} | "
            f"{d['completion_tokens'] if d['completion_tokens'] is not None else '—'} | {err or '—'} |"
        )
    lines += [
        "",
        f"_Generated {c['generated_at']} by `sandbox run card`. Machine-readable twin: `{c['run_id']}.card.json`._",
        "",
    ]
    return "\n".join(lines)


def write_card(
    store: RunStore,
    *,
    repo: Path | None = None,
    wall_seconds: float | None = None,
    scores: Mapping[str, Any] | None = None,
) -> dict[str, Path]:
    """Write ``<run_id>.card.{md,json}`` under reports/SAND-37/<shape>/<specialist>/.

    SAND-40 probe runs write under ``reports/SAND-37/probes/<specialist>/``
    instead, so they stay out of the 2×L4 suite and the master scorecard.

    A re-render without ``wall_seconds`` (``sandbox run card`` after the
    /metrics after-scrape) reuses the runner's busy wall from the existing card,
    so the timing never falls back to item timestamps.
    """
    if wall_seconds is None:
        lock = store.read_lock() or {}
        replicas = max(1, int(_d(_d(lock.get("engine")).get("modal")).get("max_containers") or 1))
        prior = _read_json(
            card_paths(str(lock.get("run_id") or store.run_id), str(lock.get("task") or ""), replicas, repo=repo)["json"]
        )
        wall_seconds = _num(_d(prior.get("time")).get("wall_seconds"))
    card = collect_card(store, wall_seconds=wall_seconds, scores=scores)
    paths = card_paths(card["run_id"], card["task"], card["conditions"]["replicas"], repo=repo)
    paths["dir"].mkdir(parents=True, exist_ok=True)
    paths["json"].write_text(json.dumps(card, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    figure: str | None = None
    if study_for_run(card["run_id"]) == "SAND42":
        # Regenerate the run's dashboard after every scored run, so the figure is
        # never stale. A missing module or a plotting error must never break the card.
        try:
            from mailroom_sandbox.job import sand42_figures

            path = sand42_figures.maybe_write_run_figure(card, paths["dir"])
            # Link only a figure that is really on disk: a writer that returned a
            # path without landing the file must not ship a broken relative link.
            figure = path.name if path is not None and path.is_file() else None
        except Exception:  # noqa: BLE001
            _log.warning("SAND-042 run figure failed for %s", card["run_id"], exc_info=True)
    paths["md"].write_text(render_card_md(card, figure=figure), encoding="utf-8")
    _log.info("SAND-37 card written: %s", paths["md"])
    return paths


def _optimized_conditions(posture: Mapping[str, Any], vllm: Mapping[str, Any]) -> dict[str, Any]:
    """SAND-040 knobs recorded on the card when the posture sets them."""
    out: dict[str, Any] = {}
    for key in ("top_p", "top_k", "presence_penalty", "length_retries", "chunk_chars", "overlap_chars"):
        if posture.get(key) is not None:
            out[key] = posture[key]
    if posture.get("optimized"):
        out["optimized"] = True
    hf = vllm.get("hf_overrides")
    if hf:
        out["hf_overrides"] = hf
    return out


def _sampling_rows(cond: Mapping[str, Any]) -> list[str]:
    rows: list[str] = []
    if cond.get("optimized"):
        rows.append("| Optimized long-document settings | yes |")
    for key, label in (
        ("top_p", "top_p"),
        ("top_k", "top_k"),
        ("presence_penalty", "presence_penalty"),
        ("length_retries", "Length re-samples"),
        ("chunk_chars", "Chunk window (chars)"),
        ("overlap_chars", "Chunk overlap (chars)"),
    ):
        if cond.get(key) is not None:
            rows.append(f"| {label} | {cond[key]} |")
    if cond.get("hf_overrides"):
        rows.append(f"| hf_overrides | `{json.dumps(cond['hf_overrides'], sort_keys=True)}` |")
    return rows


# ── SAND-040 chunk gate ──────────────────────────────────────────────────────


def _vendor_split_chunks():
    """The pipeline's own splitter, so the gate counts exactly the windows the agent sends."""
    from mailroom_sandbox.runtime import _prepend_sys_path, resolve_mailroom_src

    src = resolve_mailroom_src()
    if src is not None:
        _prepend_sys_path(src)
    from langchain_agents.specialist_agents import _SpecialistBase  # type: ignore

    return _SpecialistBase._split_chunks


def expected_chunks(rows: list[Mapping[str, Any]], knobs: Mapping[str, Any], split=None) -> list[int]:
    """Requests each document needs under the run's chunk knobs (1 when it fits one window)."""
    from mailroom_sandbox.eval.agents import _doc_text, chunk_window

    window, overlap = chunk_window(
        int(knobs["max_input_chars"]), int(knobs["chunk_chars"]), int(knobs.get("overlap_chars") or 8_000)
    )
    split = split or _vendor_split_chunks()
    return [len(split(_doc_text(dict(r)), window, overlap)) for r in rows]


def chunk_gate(store: RunStore, *, split=None) -> list[str]:
    """Errors when a chunked run may have lost windows; empty means the gate passes.

    ``extract_chunked`` skips a chunk whose call fails (for example a request vLLM rejects for
    exceeding the window), so a document can be ok with part of its text unread. vLLM counts
    only accepted requests: with every chunk accepted, requests − length-capped finishes
    (each allows at most one re-sample) is at least the number of chunks the documents need.
    """
    from mailroom_sandbox.job.specialist_posture import posture_for_run

    knobs = posture_for_run(store.run_id) or {}
    if not knobs.get("chunk_chars"):
        return [f"{store.run_id}: not a chunked run"]
    card = collect_card(store)
    q = card["quality"]
    errors: list[str] = []
    if q["errors"] or q["ok"] != card["n"]:
        errors.append(f"documents ok {q['ok']}/{card['n']} (errors {q['errors']}: {q.get('error_kinds') or {}})")
    if q.get("parse_errors"):
        errors.append(f"parse errors {q['parse_errors']}")
    tel = card.get("engine_telemetry") or {}
    reps = tel.get("replicas") or []
    if not tel.get("captured") or not reps:
        errors.append("vLLM telemetry not captured (run scrape-metrics before and after)")
        return errors
    rows = store.dataset_rows()
    if len(rows) != card["n"]:
        errors.append(f"dataset rows {len(rows)} != n {card['n']}")
        return errors
    need = sum(expected_chunks(rows, knobs, split))
    requests = sum(r.get("requests") or 0 for r in reps)
    capped = sum(r.get("length_finishes") or 0 for r in reps)
    if requests - capped < need:
        errors.append(
            f"vLLM accepted {requests:.0f} requests ({capped:.0f} length-capped) but the documents need "
            f"{need} chunk calls; some chunks were rejected or lost"
        )
    return errors


def maybe_write_card(store: RunStore, **kwargs: Any) -> dict[str, Path]:
    """Runner hook: grid and SAND-040 cells, never fails the scored job."""
    from mailroom_sandbox.job.specialist_posture import (
        GRID_CELLS,
        SAND40_CELLS,
        SAND40_CHECK_CELLS,
        SAND40_PROBE_CELLS,
        SAND42_CHECK_RUNS,
        SAND42_RUNS,
    )

    try:
        lock = store.read_lock() or {}
        if str(lock.get("run_id") or store.run_id) not in (
            GRID_CELLS | SAND40_CELLS | SAND40_PROBE_CELLS | SAND40_CHECK_CELLS
            | SAND42_RUNS | SAND42_CHECK_RUNS
        ):
            return {}
        if _d(lock.get("job")).get("mock") or not store.load_items():
            return {}
        return write_card(store, **kwargs)
    except Exception:
        _log.exception("SAND-37 card write failed for %s", store.run_id)
        return {}


# ── finalized suite card (one per fleet shape) ──────────────────────────────


_SUITE_ROWS: tuple[tuple[str, Any], ...] = (
    ("**Status**", None),
    ("Run ID", lambda c: f"`{c['run_id']}`"),
    ("Documents ok / total", lambda c: f"{c['quality']['ok']} / {c['quality']['documents']}"),
    ("Errors", lambda c: ", ".join(f"{k} {v}" for k, v in sorted(c["quality"]["error_kinds"].items())) or "0"),
    ("**Time**", None),
    ("Wall (busy)", lambda c: _f(c["time"]["wall_seconds"], 1, " s")),
    ("**Cost**", None),
    ("Busy-window GPU $", lambda c: _usd(c["cost"]["busy_gpu_usd"], 4)),
    ("Billed GPU $", lambda c: _usd(c["cost"]["billed_gpu_usd"], 4)),
    ("Cost per document", lambda c: _usd(c["cost"]["usd_per_document"])),
    ("Cost per 1M tokens", lambda c: _usd(c["cost"]["usd_per_million_tokens"], 4)),
    ("**Tokens**", None),
    ("Total tokens", lambda c: _f(c["tokens"]["total"])),
    ("Completion share", lambda c: _pct(c["tokens"]["completion_share"])),
    ("Completion max (ok docs)", lambda c: _f(c["tokens"]["completion_max"])),
    ("**Throughput**", None),
    ("Tokens / second", lambda c: _f(c["throughput"]["tokens_per_second"], 1)),
    ("Tokens / second per L4", lambda c: _f(c["throughput"]["tokens_per_second_per_gpu"], 1)),
    ("Documents / minute", lambda c: _f(c["throughput"]["documents_per_minute"], 2)),
    ("**Latency**", None),
    ("p50 / p95", lambda c: f"{_f(c['latency']['p50'], 1)} / {_f(c['latency']['p95'], 1)} s"),
    ("Max", lambda c: _f(c["latency"]["max"], 1, " s")),
    ("**Engine**", None),
    ("Slot occupancy", lambda c: _pct(c["concurrency"]["occupancy"])),
    ("Mean TTFT per replica", lambda c: _per_replica(c["engine_telemetry"].get("replicas") or [], "ttft_mean_seconds", lambda v: _f(v, 2))),
    ("Prefix-cache hit per replica", lambda c: _per_replica(c["engine_telemetry"].get("replicas") or [], "prefix_cache_hit_rate", lambda v: _pct(v, 0))),
    ("Length-capped finishes", lambda c: _per_replica(c["engine_telemetry"].get("replicas") or [], "length_finishes", lambda v: _f(v, 0))),
    ("**Quality**", None),
    ("Overall extraction score", lambda c: _f(c["quality"]["overall_mean"], 4)),
    ("Clause score", lambda c: _clause_short(c["quality"].get("clause") or {})),
    ("Schema-valid rate", lambda c: _f(c["quality"]["schema_valid_rate"], 2)),
)


def _clause_short(clause: Mapping[str, Any]) -> str:
    if clause.get("kind") == "cuad":
        return f"CUAD F1 {_f(clause.get('f1'), 3)}"
    if clause.get("kind") == "maud":
        return f"MAUD acc {_pct(clause.get('accuracy'))}"
    return "—"


def _expected_cells(replicas: int) -> list[str]:
    from mailroom_sandbox.job.runbooks import get_runbook

    return [Path(rel).stem for rel in get_runbook(RUNBOOK_FOR_REPLICAS[replicas])["configs"]]


def _pooled(cards: list[Mapping[str, Any]], replicas: int) -> dict[str, Any]:
    docs = sum(c["quality"]["documents"] for c in cards)
    ok = sum(c["quality"]["ok"] for c in cards)
    errors = sum(c["quality"]["errors"] for c in cards)
    wall = sum(c["time"]["wall_seconds"] or 0.0 for c in cards)
    busy = sum(c["cost"]["busy_gpu_usd"] or 0.0 for c in cards)
    tokens = sum(c["tokens"]["total"] or 0 for c in cards)
    return {
        "cells": len(cards),
        "documents": docs,
        "ok": ok,
        "errors": errors,
        "error_rate": errors / docs if docs else None,
        "wall_seconds": wall or None,
        "busy_gpu_usd": busy or None,
        "tokens": tokens,
        "usd_per_document": busy / docs if busy and docs else None,
        "usd_per_million_tokens": busy / tokens * 1e6 if busy and tokens else None,
        "tokens_per_second": tokens / wall if wall and tokens else None,
        "tokens_per_second_per_gpu": tokens / wall / replicas if wall and tokens else None,
        "documents_per_minute": docs / wall * 60.0 if wall and docs else None,
        "documents_per_minute_per_gpu": (docs / wall * 60.0 / replicas) if wall and docs and replicas else None,
    }


# Record figures (reports/SAND-37/figures/record/, one chart per PNG) embedded in each suite card:
# the shape's own cost and latency charts, then the shared 1x-vs-2x L4 comparison.
SUITE_FIG_DIR = "figures/record"
SUITE_FIGURES: dict[int, tuple[tuple[str, str], ...]] = {
    1: (
        ("1xL4-C8-n50-cost", "Cost per 1,000 ok documents, Experiment 2 (1x L4 C=8 n=50)"),
        ("1xL4-C8-n50-latency", "Latency p50 to p99, Experiment 2 (1x L4 C=8 n=50)"),
        ("1x-vs-2xL4-cost", "Cost per 1,000 ok documents, 1x vs 2x L4 on the same 250 documents"),
        ("1x-vs-2xL4-throughput", "Throughput, 1x vs 2x L4 on the same 250 documents"),
    ),
    2: (
        ("2xL4-C32-n50-cost", "Cost per 1,000 ok documents, Experiment 3 (2x L4 C=32 n=50)"),
        ("2xL4-C32-n50-latency", "Latency p50 to p99, Experiment 3 (2x L4 C=32 n=50)"),
        ("1x-vs-2xL4-cost", "Cost per 1,000 ok documents, 1x vs 2x L4 on the same 250 documents"),
        ("1x-vs-2xL4-throughput", "Throughput, 1x vs 2x L4 on the same 250 documents"),
    ),
}
SUITE_EXPERIMENTS = {1: "Experiments 1–2", 2: "Experiment 3"}


def collect_suite(replicas: int, *, repo: Path | None = None) -> dict[str, Any]:
    """Gather the committed per-run card JSON for one fleet shape."""
    root = (repo or repo_root()) / ROOT_REL / SHAPE_DIRS[int(replicas)]
    fig_dir = (repo or repo_root()) / ROOT_REL / SUITE_FIG_DIR
    found: dict[str, dict[str, Any]] = {}
    for path in sorted(root.glob("*/*.card.json")):
        data = _read_json(path)
        if data.get("schema") == SCHEMA and data.get("run_id"):
            found[str(data["run_id"])] = data
    expected = _expected_cells(int(replicas))
    cells = []
    for run_id in expected:
        n = int(run_id.split("-")[1])
        task = next(t for t, folder, _ in SPECIALISTS if f"-{_slug(folder)}-" in run_id)
        cells.append({"run_id": run_id, "n": n, "task": task, "card": found.get(run_id)})
    present = [c["card"] for c in cells if c["card"]]
    by_n = {n: _pooled([c["card"] for c in cells if c["card"] and c["n"] == n], replicas) for n in (20, 50)}
    return {
        "schema": SCHEMA,
        "kind": "suite",
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "replicas": int(replicas),
        "runbook": RUNBOOK_FOR_REPLICAS[int(replicas)],
        "cells": [{"run_id": c["run_id"], "n": c["n"], "task": c["task"], "reported": bool(c["card"])} for c in cells],
        "pooled": {"all": _pooled(present, replicas), "n20": by_n[20], "n50": by_n[50]},
        "cards": {c["run_id"]: c["card"] for c in cells if c["card"]},
        "figures": [stem for stem, _ in SUITE_FIGURES[int(replicas)] if (fig_dir / f"{stem}.png").is_file()],
    }


def _slug(folder: str) -> str:
    return {
        "correspondence": "correspondence",
        "insurance_claims": "insurance-claims",
        "corporate_records": "corporate-records",
        "contracts": "contracts",
        "merger_agreement": "merger",
    }[folder]


def render_suite_md(suite: Mapping[str, Any]) -> str:
    replicas = suite["replicas"]
    cards: dict[str, Any] = suite["cards"]
    shape = f"{replicas}× L4"
    total = len(suite["cells"])
    reported = sum(1 for c in suite["cells"] if c["reported"])
    first = next(iter(cards.values()), None)
    lines = [
        f"# {shape} · C{8 if replicas == 1 else 32} score & cost card ({SUITE_EXPERIMENTS[replicas]})",
        "",
        f"**Cells reported:** {reported} of {total} · **Runbook:** `{suite['runbook']}` · "
        "**Model:** Qwen/Qwen3-8B-AWQ · L4 @ $0.80/GPU-hr",
        "",
    ]
    if first:
        cond = first["conditions"]
        ds = cond["dataset"]
        lines += [
            "## Shared conditions",
            "",
            "| Condition | Value |",
            "| --- | --- |",
            f"| Engine | {_engine_text(cond['engine'])} |",
            f"| Admission | max_model_len {cond['engine']['max_model_len']} · max_num_seqs {cond['engine']['max_num_seqs']} per replica · max_inputs {cond['engine']['max_inputs']} |",
            f"| Fleet | {replicas} replica(s) · client concurrency {cond['concurrency']} |",
            f"| Dataset | {ds['repo']} {ds['config']} @ {ds['revision']}, split={ds['split']}, seed {ds['seed']}, one class bucket (n=20 nested in n=50) |",
            f"| Output cap | max_tokens {_f(cond['max_tokens'])} |",
            "| Temperature | 0.7 contracts and merger (JSON-schema grammar); 0.1 elsewhere (vendored call site) |",
            "",
        ]
    pooled = suite["pooled"]
    lines += [
        "## Pooled totals",
        "",
        "| Metric | n = 20 | n = 50 | All cells |",
        "| --- | ---: | ---: | ---: |",
    ]
    pooled_rows = (
        ("Cells reported", lambda p: str(p["cells"])),
        ("Documents ok / total", lambda p: f"{p['ok']} / {p['documents']}"),
        ("Error rate", lambda p: _pct(p["error_rate"])),
        ("Wall (Σ busy)", lambda p: _f(p["wall_seconds"], 1, " s")),
        ("Busy-window GPU $", lambda p: _usd(p["busy_gpu_usd"], 4)),
        ("Cost per document (pooled)", lambda p: _usd(p["usd_per_document"])),
        ("Cost per 1M tokens (pooled)", lambda p: _usd(p["usd_per_million_tokens"], 4)),
        ("Tokens", lambda p: _f(p["tokens"])),
        ("Tokens / second (pooled)", lambda p: _f(p["tokens_per_second"], 1)),
        ("Tokens / second per L4", lambda p: _f(p["tokens_per_second_per_gpu"], 1)),
        ("Documents / minute (pooled)", lambda p: _f(p["documents_per_minute"], 2)),
    )
    for label, fn in pooled_rows:
        lines.append(f"| {label} | {fn(pooled['n20'])} | {fn(pooled['n50'])} | {fn(pooled['all'])} |")
    lines.append("")
    have = set(suite.get("figures") or ())
    figs = [(stem, alt) for stem, alt in SUITE_FIGURES[replicas] if stem in have]
    if figs:
        lines += ["## Figures", ""]
        for stem, alt in figs:
            lines += [f"![{alt}](../{SUITE_FIG_DIR}/{stem}.png)", ""]
    for n in (20, 50):
        cells = [c for c in suite["cells"] if c["n"] == n]
        header = " | ".join(_LABEL[c["task"]] for c in cells)
        lines += [
            f"## Per specialist · n = {n}",
            "",
            f"| Metric | {header} |",
            "| --- |" + " ---: |" * len(cells),
        ]
        for label, fn in _SUITE_ROWS:
            if fn is None:
                lines.append(f"| {label} |" + " |" * len(cells))
                continue
            vals = []
            for c in cells:
                card = cards.get(c["run_id"])
                vals.append(fn(card) if card else "not run")
            lines.append(f"| {label} | " + " | ".join(vals) + " |")
        lines.append("")
    lines += [
        "## Per-run cards",
        "",
        "| Specialist | n | Run ID | Card |",
        "| --- | ---: | --- | --- |",
    ]
    for c in suite["cells"]:
        folder = _FOLDER[c["task"]]
        link = f"[{c['run_id']}.card.md]({folder}/{c['run_id']}.card.md)" if c["reported"] else "not run"
        lines.append(f"| {_LABEL[c['task']]} | {c['n']} | `{c['run_id']}` | {link} |")
    lines += [
        "",
        f"_Generated {suite['generated_at']} by `sandbox run card --runbook {suite['runbook']}` from the committed per-run `*.card.json`._",
        "",
    ]
    return "\n".join(lines)


def write_suite(replicas: int, *, repo: Path | None = None) -> dict[str, Path]:
    suite = collect_suite(replicas, repo=repo)
    paths = suite_paths(replicas, repo=repo)
    paths["dir"].mkdir(parents=True, exist_ok=True)
    paths["json"].write_text(json.dumps(suite, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    paths["md"].write_text(render_suite_md(suite), encoding="utf-8")
    return paths
