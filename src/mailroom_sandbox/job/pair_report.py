"""Paired control/treatment report for ladder runs, with and without templated GT fields.

Both arms of a ladder pair draw the same documents. This module re-scores each arm's
archived predictions offline against the locked rows (``dataset.jsonl``, which already
carries any interim labels the run enabled) twice: on every labelled field, and with the
fields whose Hub labels are templated removed. Corporate-record and correspondence
``keywords`` / ``subject_matter`` are filing metadata or a ``"<subclass> of <Company>"``
template on most rows (llm-dojo-scoring #164, #94), so a correct extraction scores low on
them. No LLM call; nothing is written.
"""
from __future__ import annotations

import json
import math
import statistics
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any, Iterable, Mapping

# Fields whose Hub labels are templated for the class (llm-dojo-scoring #164 corporate, #94 correspondence).
TEMPLATED_FIELDS: dict[str, tuple[str, ...]] = {
    "corporate_record": ("keywords", "subject_matter"),
    "correspondence": ("keywords", "subject_matter"),
}

# Two-sided 95% Student t critical values by degrees of freedom (normal beyond 30).
_T95 = {1: 12.71, 2: 4.30, 3: 3.18, 4: 2.78, 5: 2.57, 6: 2.45, 7: 2.36, 8: 2.31, 9: 2.26, 10: 2.23,
        11: 2.20, 12: 2.18, 13: 2.16, 14: 2.14, 15: 2.13, 16: 2.12, 17: 2.11, 18: 2.10, 19: 2.09,
        20: 2.09, 21: 2.08, 22: 2.07, 23: 2.07, 24: 2.06, 25: 2.06, 26: 2.06, 27: 2.05, 28: 2.05,
        29: 2.05, 30: 2.04}


def _jsonl(path: Path) -> list[dict[str, Any]]:
    if not path.is_file():
        return []
    with path.open(encoding="utf-8") as fh:
        return [json.loads(line) for line in fh if line.strip()]


def _fields(row: Mapping[str, Any]) -> dict[str, Any]:
    raw = row.get("expected_fields")
    if isinstance(raw, str):
        try:
            raw = json.loads(raw) if raw.strip() else {}
        except json.JSONDecodeError:
            return {}
    return dict(raw or {})


def _labels(row: Mapping[str, Any]) -> tuple[Any, Any, dict[str, Any]]:
    """The labels a document is scored and grouped on: its class, subclass and expected fields.

    Two arms pair a document only when all three agree; equal fields under another class or subclass
    would score each arm on its own labels and file both results under one arm's group.
    """
    return row.get("expected_doc_class"), row.get("expected_subclass") or None, _fields(row)


def without_fields(row: Mapping[str, Any], drop: Iterable[str]) -> dict[str, Any]:
    """The row with ``drop`` removed from its expected fields (a copy).

    A dropped field also leaves the ``gt_presence`` codes (SHF-001 would otherwise restore it as
    an expected-empty field) and the SHF-010 ``truth_overrides`` (the raw side would otherwise
    score its interim value again).
    """
    drop = set(drop)
    fields = {k: v for k, v in _fields(row).items() if k not in drop}
    pres = fields.get("gt_presence")
    if pres:
        try:
            codes = json.loads(pres) if isinstance(pres, str) else dict(pres)
        except (json.JSONDecodeError, TypeError, ValueError):
            codes = None
        if isinstance(codes, dict):
            fields["gt_presence"] = json.dumps({k: v for k, v in codes.items() if k not in drop}, sort_keys=True)
    out = {**row, "expected_fields": fields}
    overrides = row.get("truth_overrides")
    if isinstance(overrides, Mapping) and isinstance(overrides.get("SHF-010"), Mapping):
        out["truth_overrides"] = {**overrides,
                                  "SHF-010": {k: v for k, v in overrides["SHF-010"].items() if k not in drop}}
    return out


def load_arm(run_dir: Path) -> dict[str, dict[str, Any]]:
    """``{doc_id: {"row", "item", "nodes"}}`` for one run directory.

    ``dataset.jsonl`` and ``items.jsonl`` are required: a misspelled run id raises
    ``FileNotFoundError`` instead of yielding an empty report. ``nodes.jsonl`` is optional telemetry.
    """
    for required in ("dataset.jsonl", "items.jsonl"):
        if not (run_dir / required).is_file():
            raise FileNotFoundError(f"{run_dir}: missing {required}")
    rows = {str(r.get("id")): r for r in _jsonl(run_dir / "dataset.jsonl")}
    items = {str(r.get("item_id")): r for r in _jsonl(run_dir / "items.jsonl")}
    nodes: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for n in _jsonl(run_dir / "nodes.jsonl"):
        if n.get("status") == "done":
            nodes[str(n.get("doc"))].append(n)
    return {doc: {"row": rows[doc], "item": items[doc],
                  "nodes": sorted(nodes.get(doc, []), key=lambda n: float(n.get("ts") or 0))}
            for doc in items if doc in rows}


def exclusion_sha(run_dir: Path) -> str | None:
    """sha256 of the exclusion list the arm's draw read, from ``spec.lock.json`` (None if absent)."""
    lock = run_dir / "spec.lock.json"
    if not lock.is_file():
        return None
    dataset = json.loads(lock.read_text(encoding="utf-8")).get("dataset") or {}
    return ((dataset.get("excluded") or {}).get("sha256")) or None


#: Locked settings a core comparison's arms may differ in: the core switch itself (and its list sha), the
#: subclass field note and subclass schema switch that go with it, and the trace tags. Anything else is a confound.
CORE_ARM_KEYS = frozenset(
    {"job.core_fields", "job.core_fields_sha256", "job.subclass_field_note", "job.core_subclass_schemas", "trace.tags"}
)


def _flat(value: Any, prefix: str = "") -> dict[str, Any]:
    if isinstance(value, Mapping) and value:
        out: dict[str, Any] = {}
        for key, item in value.items():
            out.update(_flat(item, f"{prefix}.{key}" if prefix else str(key)))
        return out
    return {prefix: value}


def spec_mismatch(arm_a: Path, arm_b: Path) -> list[str] | None:
    """Dotted paths of the locked ``spec_core`` settings (plus the lock's ``prompt_text_sha``) that
    differ between two arms outside :data:`CORE_ARM_KEYS`, sorted; None when either arm has no locked ``spec_core`` (unchecked)."""
    cores = []
    for run_dir in (arm_a, arm_b):
        lock = run_dir / "spec.lock.json"
        locked = json.loads(lock.read_text(encoding="utf-8")) if lock.is_file() else {}
        core = locked.get("spec_core")
        if not isinstance(core, Mapping):
            return None
        flat = _flat(core)
        # spec_core holds prompt refs; the resolved prompt text is hashed beside it (DMR-049), and
        # two arms with the same refs but different prompt bodies are confounded too.
        flat["prompt_text_sha"] = locked.get("prompt_text_sha")
        cores.append(flat)
    a, b = cores

    def allowed(path: str) -> bool:
        return any(path == key or path.startswith(key + ".") for key in CORE_ARM_KEYS)

    return sorted(p for p in set(a) | set(b) if not allowed(p) and a.get(p) != b.get(p))


def _num(value: Any) -> float | None:
    return float(value) if isinstance(value, (int, float)) and not isinstance(value, bool) else None


def _score_dual(row: Mapping[str, Any], pred: Mapping[str, Any]) -> tuple[float | None, float | None]:
    """``(raw Dojo-pin, hotfixed)`` extraction score of one document (``docs/scoring-hotfixes.md``)."""
    from mailroom_sandbox.eval.runners import _score_pipeline_extraction

    if not _fields(row):
        return None, None
    scored = _score_pipeline_extraction(dict(row), dict(pred)) or {}
    fixed = _num(scored.get("overall_extraction_score"))
    raw_side = scored.get("raw_dojo") or {}
    raw = _num(raw_side["overall_extraction_score"]) if "overall_extraction_score" in raw_side else fixed
    return raw, fixed


def _score(row: Mapping[str, Any], pred: Mapping[str, Any]) -> float | None:
    """The hotfixed (headline) extraction score of one document."""
    return _score_dual(row, pred)[1]


def _failed(item: Mapping[str, Any]) -> bool:
    """A document the arm did not finish: not ok, an error, or a pipeline-failed stage."""
    return (item.get("ok") is False or bool(item.get("error"))
            or str((item.get("pred") or {}).get("stage") or "") == "failed")


def _arm_score(item: Mapping[str, Any], row: Mapping[str, Any]) -> tuple[float | None, float | None]:
    """``(raw, hotfixed)`` score of one arm's document.

    Raw is the Dojo-pin score of the prediction whether or not the document finished; hotfixed
    applies the extraction fixes (SHF-001..004, SHF-010). SHF-011: a failed document
    scores 0 (when the row has truth), so a crash never keeps the credit of a partial extraction.
    """
    from mailroom_sandbox import scoring_hotfixes as sh

    raw, fixed = _score_dual(row, item.get("pred") or {})
    if "SHF-011" in sh.current_ids() and _failed(item) and _fields(row):
        return raw, 0.0
    return raw, fixed


def _ci(diffs: list[float]) -> tuple[float, float, float] | None:
    if not diffs:
        return None
    mean = statistics.fmean(diffs)
    if len(diffs) < 2:
        return mean, math.nan, math.nan
    half = _T95.get(len(diffs) - 1, 1.96) * statistics.stdev(diffs) / math.sqrt(len(diffs))
    return mean, mean - half, mean + half


def _finite_bounds(ci: tuple[float, float, float] | None) -> list[float | None] | None:
    """``[low, high]`` of a CI, with an undefined bound (fewer than two pairs) as ``None``, never NaN."""
    if not ci:
        return None
    return [b if math.isfinite(b) else None for b in (ci[1], ci[2])]


def _doc_stats(doc: Mapping[str, Any]) -> dict[str, Any]:
    item, seq = doc["item"], doc["nodes"]
    score = item.get("score") or {}
    names = [n.get("node") for n in seq]
    verdicts = [d.get("answer") for n in seq if n.get("node") == "judge_verify"
                for d in n.get("decisions") or [] if d.get("question") == "extraction_verdict"]
    return {
        "stage": (item.get("pred") or {}).get("stage"),
        "cuad_fp": score.get("cuad_fp"), "cuad_fn": score.get("cuad_fn"),
        "judge_calls": names.count("judge_verify"), "retries": names.count("retry_extract"),
        "verdicts": verdicts,
        "tokens": int(item.get("prompt_tokens") or 0) + int(item.get("completion_tokens") or 0),
    }


def paired_report(control_dir: Path, treatment_dir: Path,
                  templated: Mapping[str, tuple[str, ...]] = TEMPLATED_FIELDS) -> dict[str, Any]:
    """Per-class paired summary over the documents both arms finished."""
    control, treatment = load_arm(control_dir), load_arm(treatment_dir)
    common = sorted(set(control) & set(treatment))
    # A document whose locked labels differ between the arms (for example interim labels in one
    # arm only) would show the label change as a pipeline difference, so it is not paired.
    label_mismatch = [d for d in common if _labels(control[d]["row"]) != _labels(treatment[d]["row"])]
    shared = [d for d in common if d not in set(label_mismatch)]
    by_class: dict[str, list[str]] = defaultdict(list)
    for doc in shared:
        by_class[str(control[doc]["row"].get("expected_doc_class"))].append(doc)
    out: dict[str, Any] = {"control": control_dir.name, "treatment": treatment_dir.name,
                           "shared_docs": len(shared),
                           "only_control": sorted(set(control) - set(treatment)),
                           "only_treatment": sorted(set(treatment) - set(control)),
                           "label_mismatch": label_mismatch, "classes": {}}
    # Each arm reads the exclusion file at its own preflight; an edit between launches changes
    # the ranked draw, so the report names it instead of pairing two different samples silently.
    shas = {"control": exclusion_sha(control_dir), "treatment": exclusion_sha(treatment_dir)}
    if shas["control"] != shas["treatment"]:
        out["exclusion_mismatch"] = shas
    from mailroom_sandbox import scoring_hotfixes as _sh

    out["headline_basis"] = _sh.headline_basis()
    for cls, docs in sorted(by_class.items()):
        drop = templated.get(cls, ())
        lanes: dict[str, dict[str, list[float]]] = {"all_fields": {"c": [], "t": []}}
        raw_lanes: dict[str, dict[str, list[float]]] = {"all_fields": {"c": [], "t": []}}
        if drop:
            lanes["without_templated"] = {"c": [], "t": []}
            raw_lanes["without_templated"] = {"c": [], "t": []}
        failed = {"c": 0, "t": 0}
        arms: dict[str, Counter] = {"c": Counter(), "t": Counter()}
        verdicts: dict[str, Counter] = {"c": Counter(), "t": Counter()}
        per_doc: dict[str, dict[str, float | None]] = {}
        for doc in docs:
            for key, arm in (("c", control[doc]), ("t", treatment[doc])):
                failed[key] += int(_failed(arm["item"]))
                raw_value, value = _arm_score(arm["item"], arm["row"])
                raw_lanes["all_fields"][key].append(raw_value)
                lanes["all_fields"][key].append(value)
                per_doc.setdefault(doc, {})["control" if key == "c" else "treatment"] = value
                if drop:
                    raw_value, value = _arm_score(arm["item"], without_fields(arm["row"], drop))
                    raw_lanes["without_templated"][key].append(raw_value)
                    lanes["without_templated"][key].append(value)
                stats = _doc_stats(arm)
                arms[key].update({"review": stats["stage"] == "review", "judge_calls": stats["judge_calls"],
                                  "retries": stats["retries"], "tokens": stats["tokens"],
                                  "cuad_fp": stats["cuad_fp"] or 0, "cuad_fn": stats["cuad_fn"] or 0})
                verdicts[key].update(stats["verdicts"])
        summary: dict[str, Any] = {"n": len(docs), "dropped_fields": list(drop),
                                   "failed_control": failed["c"], "failed_treatment": failed["t"]}

        def lane_summary(vals: Mapping[str, list[float | None]]) -> dict[str, Any]:
            pairs = [(c, t) for c, t in zip(vals["c"], vals["t"]) if c is not None and t is not None]
            ci = _ci([t - c for c, t in pairs])
            return {
                "scored": len(pairs),
                "control": statistics.fmean(c for c, _ in pairs) if pairs else None,
                "treatment": statistics.fmean(t for _, t in pairs) if pairs else None,
                "diff": ci[0] if ci else None, "ci95": _finite_bounds(ci),
            }

        from mailroom_sandbox import scoring_hotfixes as sh

        on = sorted(sh.current_ids() & (sh.EXTRACTION_FIXES | ({"SHF-011"} if failed["c"] or failed["t"] else set())))
        for lane, vals in lanes.items():
            raw_summary, fixed_summary = lane_summary(raw_lanes[lane]), lane_summary(vals)
            summary[lane] = sh.merge_dual(raw_summary, fixed_summary, on,
                                          keys=("scored", "control", "treatment", "diff"))
        # Per-document hotfixed all-fields scores, keyed by doc id, for the paired tests
        # (experiment_stats.align_by_id / paired_permutation); diff = treatment - control.
        summary["per_doc"] = per_doc
        summary["control_counts"], summary["treatment_counts"] = dict(arms["c"]), dict(arms["t"])
        summary["control_verdicts"], summary["treatment_verdicts"] = dict(verdicts["c"]), dict(verdicts["t"])
        out["classes"][cls] = summary
    return out


def render_markdown(report: Mapping[str, Any]) -> str:
    def f(v: Any) -> str:
        return "—" if v is None or (isinstance(v, float) and math.isnan(v)) else f"{v:.3f}" if isinstance(v, float) else str(v)

    lines = [f"Paired report: `{report['control']}` → `{report['treatment']}` ({report['shared_docs']} shared documents)", "",
             "| Class | n | Lane | Control | Treatment | Diff (95% CI) | Review c→t | Judge calls c→t | Retries c→t | Tokens c→t | CUAD FP c→t | CUAD FN c→t |",
             "|---|---|---|---|---|---|---|---|---|---|---|---|"]
    for cls, s in report["classes"].items():
        c, t = s["control_counts"], s["treatment_counts"]
        for lane in ("all_fields", "without_templated"):
            if lane not in s:
                continue
            q = s[lane]
            ci = q["ci95"] or [None, None]
            lines.append(
                f"| {cls} | {s['n']} | {lane.replace('_', ' ')} | {f(q['control'])} | {f(q['treatment'])} | "
                f"{f(q['diff'])} ({f(ci[0])} to {f(ci[1])}) | {c.get('review', 0)}→{t.get('review', 0)} | "
                f"{c.get('judge_calls', 0)}→{t.get('judge_calls', 0)} | {c.get('retries', 0)}→{t.get('retries', 0)} | "
                f"{c.get('tokens', 0)}→{t.get('tokens', 0)} | {c.get('cuad_fp', 0)}→{t.get('cuad_fp', 0)} | "
                f"{c.get('cuad_fn', 0)}→{t.get('cuad_fn', 0)} |")
    for cls, s in report["classes"].items():
        lines.append(f"\n{cls} judge verdicts: control {s['control_verdicts'] or {}}, treatment {s['treatment_verdicts'] or {}}")
    lines.append("\nHeadline: hotfixed scores (docs/scoring-hotfixes.md); each lane keeps the raw Dojo-pin "
                 "values under raw_dojo. Failed documents c→t: "
                 + ", ".join(f"{cls} {s.get('failed_control', 0)}→{s.get('failed_treatment', 0)}"
                             for cls, s in report["classes"].items()))
    if report["only_control"] or report["only_treatment"]:
        lines.append(f"\nUnpaired: control only {report['only_control']}, treatment only {report['only_treatment']}")
    if report.get("exclusion_mismatch"):
        m = report["exclusion_mismatch"]
        lines.append(f"\nWarning: the arms drew with different exclusion lists (control {m['control']}, "
                     f"treatment {m['treatment']}); the draws are not the same sample")
    if report.get("label_mismatch"):
        lines.append(f"\nExcluded, labels differ between the arms: {report['label_mismatch']}")
    return "\n".join(lines)


# --- core comparison (job.core_fields) ---------------------------------------------------------------------
#
# Arm A is a stored full-schema run, arm B the same draw with ``job.core_fields: v1``. Both arms are scored per
# document on the field set arm B requested for it (SHF-035), so a field arm B never asked for is not held
# against either arm. The report reads stored runs only; no model is called and nothing is written. A figure
# that was not measured is None, never 0 (docs/critical-regressions.md).

#: Each class's clause track on a core run and the score key that reports it (kept out of the core-field rows).
CLAUSE_TRACKS: dict[str, tuple[str, str]] = {
    "contract": ("cuad_clauses", "cuad_presence_f1"),
    "merger_agreement": ("maud_clauses", "maud_accuracy"),
}
_CLAUSE_NAMES = frozenset({"cuad_clauses", "cuad_clause_labels", "maud_clauses", "maud_clause_labels"})
#: Fields the relations scan reads from the stored extraction (spec section 6): compared between the arms.
_RELATION_INPUTS = ("keywords", "subject_matter")
_BOOTSTRAP_ITERS = 2000


class CorePairError(ValueError):
    """The two runs cannot be compared as a core pair; the message names the reason and the documents."""


def _shown(ids: Iterable[str], limit: int = 10) -> str:
    ids = list(ids)
    return ", ".join(ids[:limit]) + (f" and {len(ids) - limit} more" if len(ids) > limit else "")


def _mean(values: Iterable[float]) -> float | None:
    values = list(values)
    return statistics.fmean(values) if values else None


def _paired_stat(pairs: list[tuple[float, float]], seed: int) -> dict[str, Any]:
    """Arm means and the paired per-document delta (arm B minus arm A) with a seeded bootstrap 95% interval.

    ``n`` is the number of documents measured in both arms. The interval is None below two pairs (a
    single pair has no spread) and with no pairs every figure is None.
    """
    from mailroom_sandbox.job.sand42_cards import bootstrap_mean_ci

    if not pairs:
        return {"n": 0, "arm_a": None, "arm_b": None, "delta": None, "ci95": None}
    diffs = [b - a for a, b in pairs]
    ci = bootstrap_mean_ci(diffs, iters=_BOOTSTRAP_ITERS, seed=seed) if len(diffs) > 1 else None
    return {"n": len(pairs), "arm_a": statistics.fmean(a for a, _ in pairs), "arm_b": statistics.fmean(b for _, b in pairs),
            "delta": statistics.fmean(diffs), "ci95": [ci[1], ci[2]] if ci else None}


def _quantile(ordered: list[float], q: float) -> float:
    pos = q * (len(ordered) - 1)
    lo = int(math.floor(pos))
    hi = min(lo + 1, len(ordered) - 1)
    return ordered[lo] + (ordered[hi] - ordered[lo]) * (pos - lo)


def _ranks(values: list[float]) -> list[float]:
    order = sorted(range(len(values)), key=values.__getitem__)
    ranks = [0.0] * len(values)
    i = 0
    while i < len(order):
        j = i
        while j + 1 < len(order) and values[order[j + 1]] == values[order[i]]:
            j += 1
        for k in range(i, j + 1):
            ranks[order[k]] = (i + j) / 2 + 1
        i = j + 1
    return ranks


def _spearman(xs: list[float], ys: list[float]) -> float | None:
    """Rank correlation; None below three pairs or when either side is constant (no correlation to report)."""
    if len(xs) < 3 or len(set(xs)) < 2 or len(set(ys)) < 2:
        return None
    rx, ry = _ranks(xs), _ranks(ys)
    mx, my = statistics.fmean(rx), statistics.fmean(ry)
    cov = sum((a - mx) * (b - my) for a, b in zip(rx, ry))
    return cov / math.sqrt(sum((a - mx) ** 2 for a in rx) * sum((b - my) ** 2 for b in ry))


def _record(pred: Mapping[str, Any]) -> list[str] | None:
    """The stored core request record of a result (its fields), or None when it is not a core result."""
    from mailroom_sandbox import scoring_hotfixes as sh

    record = pred.get(sh.FIELDS_REQUESTED)
    marker = pred.get(sh.CORE_MARKER_KEY)
    if not isinstance(marker, str) or marker not in sh.CORE_MARKERS or not isinstance(record, list):
        return None
    return [str(name) for name in record]


def _pred(doc: Mapping[str, Any]) -> Mapping[str, Any]:
    pred = (doc.get("item") or {}).get("pred")
    return pred if isinstance(pred, Mapping) else {}


def _gate_docs(run_dir: Path) -> dict[str, dict[str, Any]]:
    """``{doc_id: {"row", "item", "nodes"}}`` of every ``dataset.jsonl`` row, as the gate loads a run.

    A row without an item (a document that raised writes none) is kept with ``item`` None, so the gate's
    crash definition counts it. ``load_arm`` runs first for its missing-artifact refusal.
    """
    from mailroom_sandbox.job import gate

    load_arm(run_dir)
    return {str(doc["row"].get("id")): doc for doc in gate._load(run_dir)}


def _arm_state(doc: Mapping[str, Any] | None, bars: Any) -> str:
    """``scored``, or why the arm has no scored result: ``missing`` (no dataset row), ``crashed`` or ``unscored``.

    ``crashed`` is the gate's own outcome (``gate.doc_status``): no item, a failed or errored item, or a
    prediction carrying an error.
    """
    from mailroom_sandbox.job import gate

    if doc is None:
        return "missing"
    if gate.doc_status(doc, bars)["outcome"] == "crashed":
        return "crashed"
    return "scored" if isinstance(_pred(doc).get("extracted_data"), Mapping) else "unscored"


def _core_pairing(a: Mapping[str, Any], b: Mapping[str, Any], bars: Any,
                  ) -> tuple[list[str], list[dict[str, str]], dict[str, dict[str, str]]]:
    """``(paired documents, unpaired entries, state per arm)`` after the refusals of the core comparison.

    A document missing, crashed or unscored in either arm is not paired: it is listed with its arm and
    reason, never filled with 0. The comparison refuses only when a run is not what it claims to be: arm A
    carries the core marker, or arm B has a scored result without its core request record.
    """
    from mailroom_sandbox import scoring_hotfixes as sh

    if not sh.enabled("SHF-035"):
        raise CorePairError("SHF-035 is not current: a core pair would score fields the request never asked for")
    a_core = sorted(d for d, doc in a.items() if _record(_pred(doc)) is not None
                    or _pred(doc).get(sh.CORE_MARKER_KEY) is not None)
    if a_core:
        raise CorePairError(f"arm A is a core run (core_fields on {_shown(a_core)}); arm A must be a full-schema run")
    state = {name: {d: _arm_state(arm.get(d), bars) for d in sorted(set(a) | set(b))}
             for name, arm in (("arm_a", a), ("arm_b", b))}
    not_core = sorted(d for d, st in state["arm_b"].items() if st == "scored" and _record(_pred(b[d])) is None)
    if not_core:
        raise CorePairError(f"arm B is not a core run: {len(not_core)} scored results carry no core_fields "
                            f"{sorted(sh.CORE_MARKERS)} request record ({_shown(not_core)})")
    markers = sorted({str(_pred(b[d]).get(sh.CORE_MARKER_KEY)) for d, st in state["arm_b"].items() if st == "scored"})
    if len(markers) > 1:
        raise CorePairError(f"arm B mixes core list versions {markers}; a pair compares one version")
    paired = [d for d in state["arm_a"] if state["arm_a"][d] == state["arm_b"][d] == "scored"]
    unpaired = [{"id": d, "arm": arm, "reason": state[arm][d]}
                for d in sorted(state["arm_a"]) for arm in ("arm_a", "arm_b")
                if d not in paired and state[arm][d] != "scored"]
    if not paired:
        raise CorePairError("no document was scored by both arms")
    return paired, unpaired, state


def _scored_arm(doc: Mapping[str, Any], record: list[str], record_class: Any = None,
                marker: str | None = None) -> tuple[dict[str, Any], dict[str, Any]]:
    """``(scored payload or {}, doc with the request record)`` of one arm's document on arm B's field set.

    ``record_class`` is the class arm B's request was set up for: where arm B misclassified the document,
    both arms are scored on its true class's core (SHF-035), so the document is scored in arm B (a miss on
    every label its extraction did not fill) rather than a document with no core truth.
    """
    from mailroom_sandbox import schema_extensions
    from mailroom_sandbox import scoring_hotfixes as sh
    from mailroom_sandbox.eval.runners import _score_pipeline_extraction

    # The extension record follows arm B's set too, so an extension field B requested (merger
    # agreement_date) is scored in both arms, not dropped where arm A's full fallback recorded [].
    pred = {**{k: v for k, v in _pred(doc).items() if k != sh.FIELDS_CLASS},
            sh.FIELDS_REQUESTED: list(record), sh.CORE_MARKER_KEY: marker or sh.CORE_MARKER,
            schema_extensions.RECORD_KEY: schema_extensions.requested_in(record),
            **({sh.FIELDS_CLASS: record_class} if record_class else {})}
    scored = _score_pipeline_extraction(dict(doc["row"]), dict(pred)) or {}
    return scored, {**doc, "item": {**doc["item"], "pred": pred}}


def _field_scores(payload: Mapping[str, Any]) -> dict[str, float]:
    return {str(k): float(v) for k, v in (payload.get("field_scores") or {}).items()
            if k not in _CLAUSE_NAMES and _num(v) is not None}


def _group_block(docs: list[dict[str, Any]], doc_class: str, seed: int) -> dict[str, Any]:
    """Per-field accuracy, the core mean and the clause track of one class or subclass group."""
    fields = sorted(set().union(*(d["common"] for d in docs)))
    block: dict[str, Any] = {
        "n_docs": len(docs),
        "core_mean": _paired_stat([(d["core_a"], d["core_b"]) for d in docs
                                   if d["core_a"] is not None and d["core_b"] is not None], seed),
        "fields": {f: _paired_stat([(d["fa"][f], d["fb"][f]) for d in docs if f in d["common"]], seed)
                   for f in fields},
        "clause_tracks": {},
    }
    track = CLAUSE_TRACKS.get(doc_class)
    if track:
        name, key = track
        block["clause_tracks"][name] = {"metric": key, **_paired_stat(
            [(d["ua"], d["ub"]) for d in docs if d["ua"] is not None and d["ub"] is not None], seed)}
    return block


def _value_block(a: Mapping[str, float | None], b: Mapping[str, float | None], seed: int) -> dict[str, Any]:
    """Mean per arm over the documents measured there, and the paired delta over those measured in both."""
    out: dict[str, Any] = {}
    for arm, values in (("arm_a", a), ("arm_b", b)):
        present = [v for v in values.values() if v is not None]
        out[arm] = {"n": len(present), "mean": _mean(present)}
    both = sorted(d for d in a if a[d] is not None and b.get(d) is not None)
    paired = _paired_stat([(a[d], b[d]) for d in both], seed)  # type: ignore[misc]
    out["delta"], out["ci95"], out["n_paired"] = paired["delta"], paired["ci95"], paired["n"]
    return out


def _tokens(item: Mapping[str, Any]) -> float | None:
    parts = [_num(item.get("prompt_tokens")), _num(item.get("completion_tokens"))]
    parts = [p for p in parts if p is not None]
    return float(sum(parts)) if parts else None


def _verdicts(nodes: Iterable[Mapping[str, Any]]) -> list[Any]:
    return [d.get("answer") for n in nodes if n.get("node") == "judge_verify"
            for d in n.get("decisions") or [] if d.get("question") == "extraction_verdict"]


def _count_or_none(values: list[Any]) -> dict[str, int] | None:
    return dict(Counter(str(v) for v in values)) if values else None


def _relation_view(extracted: Any, name: str) -> Any:
    value = extracted.get(name) if isinstance(extracted, Mapping) else None
    if value in (None, "", [], {}):
        return None
    if isinstance(value, (list, tuple, set)):
        return sorted(str(v).strip().lower() for v in value)
    return str(value).strip().lower()


def core_pair_report(arm_a: Path, arm_b: Path, *, seed: int = 0) -> dict[str, Any]:
    """Paired comparison of a full-schema run (arm A) and a core run (arm B) on arm B's per-document field sets.

    Refuses (``CorePairError``, naming the documents) only when arm B is not a core run (a scored result
    without its ``core_fields`` request record) or arm A is one. Only documents both arms scored are paired;
    one missing, crashed or unscored in either arm is listed under ``unpaired`` as ``{id, arm, reason}``
    and never filled with 0.
    Documents whose locked labels (class, subclass or expected fields) differ between the arms are left out
    and listed (``label_mismatch``).
    ``seed`` seeds every bootstrap interval, so the same runs and seed give an identical report.

    Sections: ``fields`` (per class and subclass: ``fields``, the ``core_mean`` and the separate
    ``clause_tracks``), ``no_core_truth``, ``adherence``, ``cost``, ``confidence``, ``routing`` and
    ``relations``; ``field_set_mismatch`` lists documents where the two arms did not score the same fields.
    A figure with no measurement is None.
    """
    from mailroom_sandbox import scoring_hotfixes as sh
    from mailroom_sandbox.job import gate

    a, b = _gate_docs(arm_a), _gate_docs(arm_b)
    bars = gate.load_bars()
    paired, unpaired, state = _core_pairing(a, b, bars)
    mismatch = [d for d in paired if _labels(a[d]["row"]) != _labels(b[d]["row"])]
    shared = [d for d in paired if d not in set(mismatch)]
    if not shared:
        raise CorePairError("every paired document has different labels in the two arms")
    out: dict[str, Any] = {
        "arm_a": arm_a.name, "arm_b": arm_b.name, "seed": seed, "shared_docs": len(shared),
        "unpaired": unpaired,
        "label_mismatch": mismatch, "headline_basis": sh.headline_basis(),
        "core_marker": next((str(_pred(b[d]).get(sh.CORE_MARKER_KEY)) for d in shared), sh.CORE_MARKER),
    }
    shas = {"arm_a": exclusion_sha(arm_a), "arm_b": exclusion_sha(arm_b)}
    if shas["arm_a"] != shas["arm_b"]:
        out["exclusion_mismatch"] = shas
    # Arms run with different reviewers, models, prompts or labels would credit those differences to the
    # schema: list every locked setting that differs outside the core switch (None: a lock is missing).
    out["spec_mismatch"] = spec_mismatch(arm_a, arm_b)

    per_doc: dict[str, dict[str, Any]] = {}
    statuses: dict[str, dict[str, dict[str, Any]]] = {"arm_a": {}, "arm_b": {}}
    for doc in shared:
        record, record_class = _record(_pred(b[doc])) or [], _pred(b[doc]).get(sh.FIELDS_CLASS)
        marker = str(_pred(b[doc]).get(sh.CORE_MARKER_KEY) or sh.CORE_MARKER)
        row = b[doc]["row"]
        entry: dict[str, Any] = {"cls": str(row.get("expected_doc_class")),
                                 "sub": str(row.get("expected_subclass") or "(none)")}
        metric = CLAUSE_TRACKS.get(entry["cls"], (None, None))[1]
        for arm, source in (("a", a[doc]), ("b", b[doc])):
            payload, with_record = _scored_arm(source, record, record_class, marker)
            scores = _field_scores(payload)
            entry["f" + arm] = scores
            entry["u" + arm] = _num(payload.get(metric)) if metric else None
            statuses["arm_" + arm][doc] = gate.doc_status(with_record, bars)
        # Both arms are scored on the same requested set, so the scored fields should agree; a document where
        # they do not is listed (``field_set_mismatch``) and compared on the fields scored in both.
        common = set(entry["fa"]) & set(entry["fb"])
        entry["common"] = common
        entry["mismatch"] = set(entry["fa"]) != set(entry["fb"])
        entry["core_a"] = _mean(entry["fa"][f] for f in common)
        entry["core_b"] = _mean(entry["fb"][f] for f in common)
        per_doc[doc] = entry

    # No core truth: nothing was scored on the requested set (no field score, no clause-track score).
    no_truth = sorted(d for d, e in per_doc.items() if not e["common"] and e["ua"] is None and e["ub"] is None)
    mismatched = sorted(d for d, e in per_doc.items() if e["mismatch"])
    out["field_set_mismatch"] = {"count": len(mismatched), "ids": mismatched}
    out["no_core_truth"] = {"count": len(no_truth), "ids": no_truth,
                            "by_class": dict(Counter(per_doc[d]["cls"] for d in no_truth))}

    by_class: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for entry in per_doc.values():
        by_class[entry["cls"]].append(entry)
    fields_section: dict[str, Any] = {}
    for cls, docs in sorted(by_class.items()):
        block = _group_block(docs, cls, seed)
        by_sub: dict[str, list[dict[str, Any]]] = defaultdict(list)
        for entry in docs:
            by_sub[entry["sub"]].append(entry)
        block["subclasses"] = {sub: _group_block(group, cls, seed) for sub, group in sorted(by_sub.items())}
        fields_section[cls] = block
    out["fields"] = fields_section

    arms = {"arm_a": a, "arm_b": b}
    out["adherence"] = _adherence(arms, shared, state)
    items = {name: {d: arm[d]["item"] for d in shared} for name, arm in arms.items()}
    out["cost"] = {
        "tokens": _value_block(*({d: _tokens(i) for d, i in items[n].items()} for n in ("arm_a", "arm_b")), seed),
        "usd": _value_block(*({d: gate.doc_cost(i) for d, i in items[n].items()} for n in ("arm_a", "arm_b")), seed),
        "latency_ms": _value_block(*({d: _num(i.get("latency_ms")) for d, i in items[n].items()}
                                     for n in ("arm_a", "arm_b")), seed),
    }
    out["confidence"] = {name: _confidence(arms[name], shared, per_doc, "core_" + name[-1]) for name in arms}
    out["routing"] = {name: _routing(arms[name], shared, statuses[name]) for name in arms}
    out["relations"] = _relations(a, b, shared)
    return out


def _adherence(arms: Mapping[str, Mapping[str, Any]], shared: list[str],
               state: Mapping[str, Mapping[str, str]]) -> dict[str, Any]:
    """Valid extraction share (stored ``schema_valid``) over the paired documents, pipeline failures over each run.

    Failures and ``n_docs`` cover every dataset row of the run, as the gate counts them (an itemless row is crashed).
    """
    out: dict[str, Any] = {}
    valid: dict[str, dict[str, bool]] = {}
    for name, arm in arms.items():
        valid[name] = {d: bool((arm[d]["item"].get("score") or {})["schema_valid"]) for d in shared
                       if isinstance(arm[d]["item"].get("score"), Mapping) and "schema_valid" in arm[d]["item"]["score"]}
        failed = sorted(d for d in arm if state[name][d] == "crashed")
        out[name] = {"n": len(valid[name]), "valid": sum(valid[name].values()),
                     "valid_share": _mean(float(v) for v in valid[name].values()),
                     "failed": len(failed), "failed_ids": failed, "n_docs": len(arm)}
    both = [d for d in shared if d in valid["arm_a"] and d in valid["arm_b"]]
    out["flips"] = {"n_compared": len(both),
                    "valid_to_invalid": [d for d in both if valid["arm_a"][d] and not valid["arm_b"][d]],
                    "invalid_to_valid": [d for d in both if not valid["arm_a"][d] and valid["arm_b"][d]]}
    return out


def _confidence(arm: Mapping[str, Any], shared: list[str], per_doc: Mapping[str, Mapping[str, Any]],
                core_key: str) -> dict[str, Any]:
    """Extraction confidence distribution and its rank correlation with the document's core-field mean."""
    conf = {d: _num(_pred(arm[d]).get("extraction_confidence")) for d in shared}
    values = sorted(v for v in conf.values() if v is not None)
    both = [(conf[d], per_doc[d][core_key]) for d in shared if conf[d] is not None and per_doc[d][core_key] is not None]
    return {"n": len(values), "mean": _mean(values),
            **{k: (_quantile(values, q) if values else None) for k, q in (("p10", 0.1), ("p50", 0.5), ("p90", 0.9))},
            "min": values[0] if values else None, "max": values[-1] if values else None,
            "n_with_score": len(both),
            "spearman_with_core_mean": _spearman([c for c, _ in both], [s for _, s in both])}


def _routing(arm: Mapping[str, Any], shared: list[str], statuses: Mapping[str, Mapping[str, Any]]) -> dict[str, Any]:
    """Judge and extraction-gate verdicts, review rate and wrong archives; None where the arm recorded nothing."""
    stages = [_pred(arm[d]).get("stage") for d in shared if _pred(arm[d]).get("stage")]
    gate_verdicts = [(_pred(arm[d]).get("extraction_gate") or {}).get("verdict") for d in shared
                     if isinstance(_pred(arm[d]).get("extraction_gate"), Mapping)]
    archives = [s for s in statuses.values() if s.get("outcome") in ("correct_archive", "wrong_archive")]
    wrong = sum(s["outcome"] == "wrong_archive" for s in archives)
    return {
        "judge_verdicts": _count_or_none([v for d in shared for v in _verdicts(arm[d]["nodes"]) if v is not None]),
        "gate_verdicts": _count_or_none([v for v in gate_verdicts if v is not None]),
        "review_rate": (sum(s == "review" for s in stages) / len(stages)) if stages else None,
        "wrong_archives": ({"count": wrong, "scorable_archives": len(archives), "rate": wrong / len(archives)}
                           if archives else None),
    }


def _relations(a: Mapping[str, Any], b: Mapping[str, Any], shared: list[str]) -> dict[str, Any]:
    """Documents whose relations inputs differ between the arms.

    The relations output itself is not stored on an item, so this compares what the scan reads from the stored
    extraction (``keywords`` and ``subject_matter``, empty values equal): a document listed here would be
    handed to the scan differently. ``by_field`` counts the documents per input.
    """
    by_field = {name: sorted(d for d in shared
                             if _relation_view(_pred(a[d]).get("extracted_data"), name)
                             != _relation_view(_pred(b[d]).get("extracted_data"), name))
                for name in _RELATION_INPUTS}
    ids = sorted(set().union(*by_field.values()))
    return {"basis": "inputs", "fields": list(_RELATION_INPUTS), "n_compared": len(shared), "count": len(ids),
            "ids": ids, "by_field": {k: len(v) for k, v in by_field.items()}}


def render_core_markdown(report: Mapping[str, Any]) -> str:
    """The core comparison as markdown: one table per section; ``—`` marks a figure that was not measured."""
    def f(v: Any) -> str:
        return "—" if v is None else f"{v:.3f}" if isinstance(v, float) else str(v)

    def ci(v: Any) -> str:
        return "—" if not v else f"{f(v[0])} to {f(v[1])}"

    lines = [f"Core comparison: `{report['arm_a']}` (full schema, scored on arm B's fields) → `{report['arm_b']}` "
             f"(core {report['core_marker']}), {report['shared_docs']} paired documents, bootstrap seed {report['seed']}", ""]
    if report.get("spec_mismatch"):
        lines += [f"Warning: the arms' locked settings differ outside the core switch: {report['spec_mismatch']}; "
                  "a difference below may come from them, not from the schema.", ""]
    elif report.get("spec_mismatch") is None:
        lines += ["Note: a lock or its spec_core is missing, so the arms' settings were not compared.", ""]
    lines += ["## Core fields", "", "| Class | Subclass | Field | n | Arm A | Arm B | Delta (95% CI) |", "|---|---|---|---|---|---|---|"]
    for cls, block in report["fields"].items():
        groups = [(cls, "all", block), *((cls, sub, g) for sub, g in block["subclasses"].items())]
        for _, sub, g in groups:
            for name, stat in [("core mean", g["core_mean"]), *g["fields"].items()]:
                lines.append(f"| {cls} | {sub} | {name} | {stat['n']} | {f(stat['arm_a'])} | {f(stat['arm_b'])} | "
                             f"{f(stat['delta'])} ({ci(stat['ci95'])}) |")
    lines += ["", "## Clause tracks (not in the core mean)", "",
              "| Class | Subclass | Track | Metric | n | Arm A | Arm B | Delta (95% CI) |", "|---|---|---|---|---|---|---|---|"]
    for cls, block in report["fields"].items():
        for sub, g in [("all", block), *block["subclasses"].items()]:
            for name, stat in g["clause_tracks"].items():
                lines.append(f"| {cls} | {sub} | {name} | {stat['metric']} | {stat['n']} | {f(stat['arm_a'])} | "
                             f"{f(stat['arm_b'])} | {f(stat['delta'])} ({ci(stat['ci95'])}) |")
    nt = report["no_core_truth"]
    fm = report["field_set_mismatch"]
    if fm["count"]:
        lines += ["", f"Warning: the arms scored different field sets on {fm['count']} documents {fm['ids']}"]
    lines += ["", f"No core truth (unscored, not zero): {nt['count']} {nt['ids']}", "", "## Adherence", "",
              "| Arm | Valid share | n | Failed (whole run) |", "|---|---|---|---|"]
    for arm in ("arm_a", "arm_b"):
        s = report["adherence"][arm]
        lines.append(f"| {arm} | {f(s['valid_share'])} | {s['n']} | {s['failed']} of {s['n_docs']} |")
    fl = report["adherence"]["flips"]
    lines += [f"Flips A→B: valid to invalid {fl['valid_to_invalid']}, invalid to valid {fl['invalid_to_valid']}", "",
              "## Cost per document", "", "| Measure | Arm A | Arm B | Delta (95% CI) |", "|---|---|---|---|"]
    for name, stat in report["cost"].items():
        lines.append(f"| {name} | {f(stat['arm_a']['mean'])} (n {stat['arm_a']['n']}) | "
                     f"{f(stat['arm_b']['mean'])} (n {stat['arm_b']['n']}) | {f(stat['delta'])} ({ci(stat['ci95'])}) |")
    lines += ["", "## Extraction confidence", "", "| Arm | n | Mean | p10 | p50 | p90 | Rank corr. with core mean |",
              "|---|---|---|---|---|---|---|"]
    for arm in ("arm_a", "arm_b"):
        c = report["confidence"][arm]
        lines.append(f"| {arm} | {c['n']} | {f(c['mean'])} | {f(c['p10'])} | {f(c['p50'])} | {f(c['p90'])} | "
                     f"{f(c['spearman_with_core_mean'])} |")
    lines += ["", "## Routing", "", "| Arm | Judge verdicts | Gate verdicts | Review rate | Wrong archives |", "|---|---|---|---|---|"]
    for arm in ("arm_a", "arm_b"):
        r = report["routing"][arm]
        wa = r["wrong_archives"]
        lines.append(f"| {arm} | {f(r['judge_verdicts'])} | {f(r['gate_verdicts'])} | {f(r['review_rate'])} | "
                     f"{'—' if wa is None else str(wa['count']) + ' of ' + str(wa['scorable_archives'])} |")
    rel = report["relations"]
    lines += ["", f"Relations (basis: {rel['basis']}; the relations output is not stored, so the stored "
              f"{', '.join(rel['fields'])} the scan reads are compared): {rel['count']} of {rel['n_compared']} "
              f"documents differ: {rel['ids']}"]
    if report["unpaired"]:
        lines.append("\nUnpaired (left out, never filled with 0): "
                     + ", ".join(f"{u['id']} ({u['arm']}: {u['reason']})" for u in report["unpaired"]))
    if report["label_mismatch"]:
        lines.append(f"\nExcluded, labels differ between the arms: {report['label_mismatch']}")
    if report.get("exclusion_mismatch"):
        m = report["exclusion_mismatch"]
        lines.append(f"\nWarning: the arms drew with different exclusion lists (A {m['arm_a']}, B {m['arm_b']})")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    """``python -m mailroom_sandbox.job.pair_report core ARM_A ARM_B [--seed N] [--out PATH] [--json]``.

    Reads two stored run directories (no model call), prints the core comparison as markdown (or JSON with
    ``--json``) or writes it to ``--out``. A refusal prints its message to stderr and exits 1.
    """
    import argparse
    import sys

    parser = argparse.ArgumentParser(prog="python -m mailroom_sandbox.job.pair_report")
    sub = parser.add_subparsers(dest="command", required=True)
    core = sub.add_parser("core", help="paired comparison of a full-schema run (A) and a core run (B)")
    core.add_argument("arm_a", type=Path, help="stored full-schema run directory")
    core.add_argument("arm_b", type=Path, help="stored core run directory (job.core_fields)")
    core.add_argument("--seed", type=int, default=0, help="bootstrap seed (default 0)")
    core.add_argument("--out", type=Path, default=None, help="write the report here instead of printing it")
    core.add_argument("--json", action="store_true", help="emit JSON instead of markdown")
    args = parser.parse_args(argv)
    try:
        report = core_pair_report(args.arm_a, args.arm_b, seed=args.seed)
    except (CorePairError, FileNotFoundError) as exc:
        print(f"refused: {exc}", file=sys.stderr)
        return 1
    text = json.dumps(report, indent=2, sort_keys=True) if args.json else render_core_markdown(report)
    if args.out:
        args.out.write_text(text + "\n", encoding="utf-8")
    else:
        print(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
