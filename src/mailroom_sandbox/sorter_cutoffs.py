"""Classification detail and human review at confidence cutoffs, for the sorter-arm comparison.

``sorter_arms`` scores each arm's class, subclass, calibration, latency and cost. This module adds
what a classification readout needs beside them, from the same per-document ``Outcome`` rows:

* ``class_detail``: the class confusion matrix (truth rows, predicted columns, failures as
  ``__failed__``) with per-class precision, recall, F1 and support.
* ``subclass_detail``: subclass accuracy per true class (all documents, and those whose class was
  right) and the most frequent subclass confusions.
* ``latency_stats``: mean, p50, p90, p95, p99 and max per-document latency.
* ``review_at_cutoffs``: which documents a person must look at when each predicted class's answer
  continues only at or above that class's cutoff, and what continues wrongly (a misroute).
* ``risk_coverage``: the same rule at one global cutoff over a sweep.
* ``review_delta``: one arm's review load against the reference arm's.

The review rule is fixed (``review_route``): a failed document, no or an unknown class, no
confidence, a class without a cutoff, a confidence below the predicted class's cutoff, or (decision
arms) a park by the question set's own contract goes to a person. An LLM sorter's own band routing
(``Outcome.abstained``) is not applied on top, since the cutoffs replace it. Review minutes use the
full-review constants in ``config/review_cost.yaml`` for a classification check: the base minutes
plus reading time, no per-field minutes. Those constants are an assumption, not a measurement.
Offline: no model call.
"""

from __future__ import annotations

import math
from collections import Counter, defaultdict
from pathlib import Path
from typing import TYPE_CHECKING, Any, Mapping, Sequence

if TYPE_CHECKING:  # pragma: no cover - typing only
    from mailroom_sandbox.sorter_arms import Outcome

FAILED = "__failed__"
DECISION_SORTER_TASK = "sorter_reviewer"
SWEEP = (0.0, 0.5, 0.6, 0.7, 0.8, 0.85, 0.9, 0.95, 0.98, 0.99)
TOP_CONFUSIONS = 15
SCHEMA = "mailroom.sorter_cutoffs/v1"


class CutoffError(ValueError):
    pass


def _rate(k: int, n: int) -> float | None:
    return k / n if n else None


def _quantile(values: Sequence[float], q: float) -> float | None:
    if not values:
        return None
    ordered = sorted(values)
    return ordered[max(0, min(len(ordered) - 1, math.ceil(q * len(ordered)) - 1))]


# --------------------------------------------------------------------------- cutoff file


def _classes(value: Any, where: str) -> dict[str, float]:
    if not isinstance(value, Mapping) or not value:
        raise CutoffError(f"{where}: `classes` must map each class to a cutoff")
    out = {}
    for name, cutoff in value.items():
        if isinstance(cutoff, bool) or not isinstance(cutoff, (int, float)) or not 0.0 <= float(cutoff) <= 1.0:
            raise CutoffError(f"{where}: cutoff for {name!r} must be a number in [0, 1], got {cutoff!r}")
        out[str(name)] = float(cutoff)
    return out


def _ids_file(value: Any, where: str, base: Path) -> frozenset[str]:
    """The ids listed in ``value`` (a repo-relative path; ``#`` lines are comments), or none."""
    if value in (None, ""):
        return frozenset()
    from mailroom_sandbox.paths import repo_root

    path = Path(str(value))
    if not path.is_absolute():
        path = next((p for p in (repo_root() / path, base / path) if p.is_file()), repo_root() / path)
    if not path.is_file():
        raise CutoffError(f"{where}: in_sample_ids_file {value} does not exist")
    return frozenset(line.strip() for line in path.read_text(encoding="utf-8").splitlines()
                     if line.strip() and not line.startswith("#"))


def _cutoff_set(value: Mapping[str, Any], where: str, base: Path) -> dict[str, Any]:
    return {"source": str(value.get("source") or ""), "classes": _classes(value.get("classes"), where),
            "in_sample_ids": _ids_file(value.get("in_sample_ids_file"), where, base)}


def load_cutoffs(path: Path) -> dict[str, dict[str, Any]]:
    """``{run_id: {"primary": {"source", "classes", "in_sample_ids"}, "sensitivity": {name: {...}}}}``.

    ``in_sample_ids`` holds the compared documents a set was fitted on (``in_sample_ids_file``), so
    the review can also be reported without them; empty when the set names none.
    """
    import yaml

    data = yaml.safe_load(Path(path).read_text(encoding="utf-8")) or {}
    if data.get("schema") != SCHEMA:
        raise CutoffError(f"{path}: schema must be {SCHEMA!r}")
    arms = data.get("arms")
    if not isinstance(arms, Mapping) or not arms:
        raise CutoffError(f"{path}: no arms")
    base = Path(path).resolve().parent
    out: dict[str, dict[str, Any]] = {}
    for run_id, spec in arms.items():
        spec = spec or {}
        primary = spec.get("primary")
        if not isinstance(primary, Mapping):
            raise CutoffError(f"{path}: arm {run_id!r} has no primary cutoffs")
        entry = {"primary": _cutoff_set(primary, f"{run_id}.primary", base), "sensitivity": {}}
        for name, sens in (spec.get("sensitivity") or {}).items():
            entry["sensitivity"][str(name)] = _cutoff_set(sens or {}, f"{run_id}.{name}", base)
        out[str(run_id)] = entry
    return out


def in_sample_ids(cutoffs: Mapping[str, Mapping[str, Any]], run_ids: Sequence[str]) -> frozenset[str]:
    """Documents any named arm's primary cutoffs were fitted on: left out of the out-of-sample view."""
    out: set[str] = set()
    for run_id in run_ids:
        out |= set(((cutoffs.get(run_id) or {}).get("primary") or {}).get("in_sample_ids") or ())
    return frozenset(out)


# --------------------------------------------------------------------------- class and subclass detail


def class_detail(rows: Sequence["Outcome"], labels: Sequence[str]) -> dict[str, Any]:
    """Confusion matrix and per-class precision / recall / F1 / support (one-vs-rest)."""
    cols = list(labels) + sorted({r.pred_class for r in rows} - set(labels))
    matrix: dict[str, dict[str, int]] = {t: {p: 0 for p in cols} for t in labels}
    for r in rows:
        matrix.setdefault(r.truth_class, {p: 0 for p in cols})
        matrix[r.truth_class][r.pred_class] = matrix[r.truth_class].get(r.pred_class, 0) + 1
    per_class: dict[str, dict[str, Any]] = {}
    for c in labels:
        tp = matrix.get(c, {}).get(c, 0)
        support = sum(matrix.get(c, {}).values())
        predicted = sum(row.get(c, 0) for row in matrix.values())
        precision, recall = _rate(tp, predicted), _rate(tp, support)
        f1 = (2 * precision * recall / (precision + recall)) if precision and recall else (0.0 if support else None)
        per_class[c] = {"support": support, "predicted": predicted, "correct": tp,
                        "precision": precision, "recall": recall, "f1": f1}
    measured_p = [v["precision"] for v in per_class.values() if v["precision"] is not None]
    measured_r = [v["recall"] for v in per_class.values() if v["recall"] is not None]
    errors = Counter((r.truth_class, r.pred_class) for r in rows if r.truth_class != r.pred_class)
    return {
        "rows": list(labels), "cols": cols, "matrix": matrix, "per_class": per_class,
        "macro_precision": sum(measured_p) / len(measured_p) if measured_p else None,
        "macro_recall": sum(measured_r) / len(measured_r) if measured_r else None,
        "confusions": [{"truth": t, "pred": p, "n": n} for (t, p), n in errors.most_common()],
    }


def subclass_detail(rows: Sequence["Outcome"]) -> dict[str, Any]:
    """Per true class: subclass accuracy over every scored document and over the class-right ones,
    and the most frequent (truth subclass, predicted subclass) confusions."""
    from mailroom_sandbox.experiment_splits import _subclass_token

    by_class: dict[str, dict[str, Any]] = {}
    confusions: dict[str, Counter] = defaultdict(Counter)
    for r in rows:
        if not r.sub_scored:
            continue
        entry = by_class.setdefault(r.truth_class, {"scored": 0, "correct": 0, "class_right": 0})
        entry["scored"] += 1
        entry["correct"] += r.sub_ok
        if r.class_ok:
            entry["class_right"] += 1
            if not r.sub_ok:
                truth = _subclass_token(r.truth_class, r.truth_sub) if r.truth_sub else None
                pred = _subclass_token(r.truth_class, r.pred_sub) if r.pred_sub else None
                confusions[r.truth_class][(str(truth), str(pred))] += 1
    for cls, entry in by_class.items():
        entry["accuracy"] = _rate(entry["correct"], entry["scored"])
        entry["accuracy_given_class"] = _rate(entry["correct"], entry["class_right"])
        entry["confusions"] = [{"truth": t, "pred": p, "n": n}
                               for (t, p), n in confusions[cls].most_common(TOP_CONFUSIONS)]
    return dict(sorted(by_class.items()))


def latency_stats(rows: Sequence["Outcome"]) -> dict[str, Any]:
    values = [r.latency_ms for r in rows if r.latency_ms is not None]
    return {"n": len(values), "mean": sum(values) / len(values) if values else None,
            "p50": _quantile(values, 0.50), "p90": _quantile(values, 0.90), "p95": _quantile(values, 0.95),
            "p99": _quantile(values, 0.99), "max": max(values) if values else None}


# --------------------------------------------------------------------------- review at cutoffs


def review_route(r: "Outcome", cutoffs: Mapping[str, float], *, task: str) -> str | None:
    """Why this document goes to a person under ``cutoffs``, or None when it continues unattended."""
    if r.failed:
        return "failed"
    if not r.pred_class or r.pred_class in ("unknown", FAILED):
        return "unknown_class"
    if task == DECISION_SORTER_TASK and r.abstained:
        return "contract_park"
    if r.confidence is None:
        return "no_confidence"
    cutoff = cutoffs.get(r.pred_class)
    if cutoff is None:
        return "no_cutoff"
    return "below_cutoff" if r.confidence < cutoff else None


def _review_minutes(chars: int | None, cost: Mapping[str, Any] | None) -> float | None:
    if cost is None or chars is None:
        return None
    from mailroom_sandbox.review_scope import review_minutes

    return review_minutes("document", chars=chars, schema_fields=0, flagged=0, cost=cost)


def review_at_cutoffs(rows: Sequence["Outcome"], cutoffs: Mapping[str, float], *, task: str,
                      cost: Mapping[str, Any] | None = None, source: str = "") -> dict[str, Any]:
    """Documents routed to a person and continued unattended at ``cutoffs``, with the errors in each."""
    n = len(rows)
    routed, auto = [], []
    reasons: Counter = Counter()
    for r in rows:
        why = review_route(r, cutoffs, task=task)
        if why is None:
            auto.append(r)
        else:
            routed.append(r)
            reasons[why] += 1
    misroutes = [r for r in auto if not r.class_ok]
    auto_sub = [r for r in auto if r.sub_scored]
    sub_misroutes = [r for r in auto_sub if r.class_ok and not r.sub_ok]
    avoidable = [r for r in routed if not r.failed and r.class_ok and (r.sub_ok or not r.sub_scored)]
    minutes = [_review_minutes(r.chars, cost) for r in routed]
    hours = sum(m for m in minutes if m is not None) / 60.0 if cost is not None and all(
        m is not None for m in minutes) else None
    by_class: dict[str, dict[str, int]] = {}
    for r in rows:
        entry = by_class.setdefault(r.truth_class, {"n": 0, "routed": 0, "auto": 0, "misroutes": 0})
        entry["n"] += 1
    for r in routed:
        by_class[r.truth_class]["routed"] += 1
    for r in auto:
        by_class[r.truth_class]["auto"] += 1
        by_class[r.truth_class]["misroutes"] += not r.class_ok
    return {
        "source": source, "cutoffs": dict(sorted(cutoffs.items())), "n": n,
        "routed": len(routed), "auto": len(auto),
        "review_rate": _rate(len(routed), n),
        # every document continued unattended is one a person no longer classifies
        "review_reduction_vs_all": _rate(len(auto), n),
        "reasons": dict(sorted(reasons.items())),
        "misroutes": len(misroutes), "misroute_rate": _rate(len(misroutes), len(auto)),
        "misroutes_per_1k_docs": 1000 * len(misroutes) / n if n else None,
        "misroute_ids": [r.doc_id for r in misroutes][:20],
        "auto_class_accuracy": _rate(len(auto) - len(misroutes), len(auto)),
        "auto_subclass_accuracy": _rate(sum(r.sub_ok for r in auto_sub), len(auto_sub)),
        "auto_unit_accuracy": _rate(sum(r.unit_ok for r in auto if r.unit_scored),
                                    sum(r.unit_scored for r in auto)),
        "subclass_misroutes": len(sub_misroutes),
        "routed_class_accuracy": _rate(sum(r.class_ok for r in routed), len(routed)),
        "avoidable_reviews": len(avoidable),
        "review_hours": hours,
        "review_hours_per_1k_docs": 1000 * hours / n if hours is not None and n else None,
        "by_class": dict(sorted(by_class.items())),
    }


def risk_coverage(rows: Sequence["Outcome"], *, task: str, thresholds: Sequence[float] = SWEEP) -> list[dict[str, Any]]:
    """The review rule at one cutoff for every class, over ``thresholds``."""
    classes = {r.pred_class for r in rows}
    out = []
    for t in thresholds:
        review = review_at_cutoffs(rows, {c: t for c in classes}, task=task)
        out.append({"cutoff": t, "routed": review["routed"], "auto": review["auto"],
                    "review_rate": review["review_rate"], "auto_class_accuracy": review["auto_class_accuracy"],
                    "misroutes": review["misroutes"], "subclass_misroutes": review["subclass_misroutes"]})
    return out


def review_delta(ref: Mapping[str, Any], arm: Mapping[str, Any]) -> dict[str, Any]:
    """The arm's review load against the reference arm's (positive reduction = fewer reviews)."""
    reduction = ref["routed"] - arm["routed"]
    hours = (ref["review_hours"] - arm["review_hours"]
             if ref.get("review_hours") is not None and arm.get("review_hours") is not None else None)
    return {"routed_reference": ref["routed"], "routed": arm["routed"], "review_reduction_docs": reduction,
            "review_reduction_share": _rate(reduction, ref["routed"]) if ref["routed"] else None,
            "review_hours_reduction": hours,
            "misroutes_reference": ref["misroutes"], "misroutes": arm["misroutes"],
            "misroute_change": arm["misroutes"] - ref["misroutes"]}


# --------------------------------------------------------------------------- rendering


def _pct(value: float | None, digits: int = 1) -> str:
    return "-" if value is None else f"{100 * value:.{digits}f}"


def _fmt(value: float | None, spec: str) -> str:
    return "-" if value is None else format(value, spec)


def render(report: Mapping[str, Any]) -> list[str]:
    """Digest lines: precision/recall, confusion, subclass, latency and review at cutoffs."""
    lines: list[str] = []
    labels = report.get("labels") or []
    for s in report["arms"]:
        detail = s.get("class_detail")
        if not detail:
            continue
        run = s["run_id"][:44]
        lines.append(f"{run}: class precision / recall / F1 (support), macro P {_pct(detail['macro_precision'])} "
                     f"R {_pct(detail['macro_recall'])}")
        for c in labels:
            v = detail["per_class"].get(c) or {}
            lines.append(f"  {c:18} P {_pct(v.get('precision')):>6} R {_pct(v.get('recall')):>6} "
                         f"F1 {_pct(v.get('f1')):>6} ({v.get('support', 0)})")
        cols = detail["cols"]
        lines.append("  confusion (rows truth, columns predicted): " + " ".join(f"{c[:10]:>10}" for c in cols))
        for t in detail["rows"]:
            lines.append(f"  {t[:42]:42} " + " ".join(f"{detail['matrix'][t].get(c, 0):>10}" for c in cols))
        lat = s.get("latency_ms") or {}
        lines.append(f"  latency ms: mean {_fmt(lat.get('mean'), '.0f')} p50 {_fmt(lat.get('p50'), '.0f')} "
                     f"p90 {_fmt(lat.get('p90'), '.0f')} p95 {_fmt(lat.get('p95'), '.0f')} "
                     f"p99 {_fmt(lat.get('p99'), '.0f')} max {_fmt(lat.get('max'), '.0f')}")
        for cls, sub in (s.get("subclass_detail") or {}).items():
            top = ", ".join(f"{c['truth']}->{c['pred']} {c['n']}" for c in sub["confusions"][:4])
            lines.append(f"  subclass {cls:18} {sub['correct']}/{sub['scored']} ({_pct(sub['accuracy'])}), "
                         f"given class {_pct(sub['accuracy_given_class'])}" + (f"; top errors {top}" if top else ""))
    for s in report["arms"]:
        review = s.get("review") or {}
        for name, v in [("primary", review.get("primary"))] + sorted((review.get("sensitivity") or {}).items()):
            if not v:
                continue
            hours = (f", est. {_fmt(v['review_hours'], '.1f')} h ({_fmt(v['review_hours_per_1k_docs'], '.1f')} h/1k)"
                     if v.get("review_hours") is not None else "")
            lines.append(f"{s['run_id'][:44]} review at {name} cutoffs: {v['routed']}/{v['n']} to a person "
                         f"({_pct(v['review_rate'])}), {v['auto']} unattended ({_pct(v['review_reduction_vs_all'])} "
                         f"fewer reviews than all-human){hours}")
            lines.append(f"  unattended class acc {_pct(v['auto_class_accuracy'])}, misroutes {v['misroutes']} "
                         f"({_fmt(v['misroutes_per_1k_docs'], '.1f')}/1k), subclass wrong {v['subclass_misroutes']}, "
                         f"avoidable reviews {v['avoidable_reviews']}; reasons {v['reasons']}")
    oos = report.get("out_of_sample")
    if oos:
        lines.append(f"out of sample: {oos['n']} documents, leaving out the {oos['excluded']} a primary cutoff set "
                     f"was fitted on ({', '.join(oos['fitted_by'])})")
        for s in report["arms"]:
            v = (s.get("review") or {}).get("primary_out_of_sample")
            if v:
                lines.append(f"  {s['run_id'][:44]}: {v['routed']}/{v['n']} to a person ({_pct(v['review_rate'])}), "
                             f"misroutes {v['misroutes']} ({_fmt(v['misroutes_per_1k_docs'], '.1f')}/1k), "
                             f"unattended class acc {_pct(v['auto_class_accuracy'])}")
    for b, p in (report.get("pairs") or {}).items():
        d = p.get("review_delta")
        if d:
            lines.append(f"review vs reference, {b[:44]}: {d['routed']} vs {d['routed_reference']} to a person "
                         f"(reduction {d['review_reduction_docs']}, {_pct(d['review_reduction_share'])}), "
                         f"misroutes {d['misroutes']} vs {d['misroutes_reference']}")
    for s in report["arms"]:
        sweep = s.get("risk_coverage")
        if sweep:
            lines.append(f"{s['run_id'][:44]} one cutoff for every class (cutoff: to a person / misroutes): "
                         + "  ".join(f"{row['cutoff']:.2f}: {row['routed']}/{row['misroutes']}" for row in sweep))
    return lines


__all__ = ["CutoffError", "SWEEP", "class_detail", "in_sample_ids", "latency_stats", "load_cutoffs", "render",
           "review_at_cutoffs",
           "review_delta", "review_route", "risk_coverage", "subclass_detail"]
