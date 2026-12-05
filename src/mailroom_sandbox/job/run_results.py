"""A finished run's results: store them, interpret them and print them (`sandbox run results`).

``collect`` reads only the run store (lock, checkpoint, events, items, dataset, served ledger) and
makes no model calls. ``interpret`` turns the numbers into plain findings without judging cost
direction (a single run carries no comparison). ``store_results`` writes ``results.json`` and
``results.md`` into the run directory and refreshes the run's campaign report tree when the run
belongs to one. ``render`` is the terminal view. ``sandbox run start`` runs all three after a
pipeline run ends, so every launched experiment leaves its results behind.
"""
from __future__ import annotations

import json
import shutil
import textwrap
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path
from typing import Any, Mapping


RESULTS_JSON = "results.json"
RESULTS_MD = "results.md"
SCORE_BAR = 0.9  # an extraction below this is a wrong archive (mailroom_sandbox.review_hours)
TERMINAL = ("done", "failed", "paused")


def _review_hours():
    """The review-load and parked post hoc readout (:mod:`mailroom_sandbox.review_hours`)."""
    from mailroom_sandbox import review_hours

    return review_hours


def _last_per_document(items: list[Mapping[str, Any]]) -> list[Mapping[str, Any]]:
    """The last item per ``item_id``, as ``review_hours.load_run`` keeps it."""
    last: dict[Any, Mapping[str, Any]] = {}
    for item in items:
        last[item.get("item_id")] = item
    return list(last.values())


def _ts(value: Any) -> datetime | None:
    try:
        return datetime.fromisoformat(str(value))
    except (TypeError, ValueError):
        return None


def _mean(values: list[float]) -> float | None:
    return round(sum(values) / len(values), 4) if values else None


def _error_kind(message: str) -> str:
    text = str(message or "")
    if "[" in text and "]" in text:
        return text[text.index("[") + 1:text.index("]")]
    return text.split(":", 1)[0][:40] or "error"


def _served_cost(run_dir: Path) -> dict[str, Any]:
    path = run_dir / "served.jsonl"
    calls = reported = 0
    usd = 0.0
    if path.is_file():
        for line in path.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            row = json.loads(line)
            calls += 1
            value = row.get("reported_cost_usd")
            if isinstance(value, (int, float)):
                reported += 1
                usd += float(value)
    return {"calls": calls, "calls_with_reported_cost": reported, "reported_usd": round(usd, 6) if reported else None}


def _overlay_version(lock: Mapping[str, Any]) -> str | None:
    """The staged label cut the run scored against, from the lock's spec core."""
    staged = ((lock.get("spec_core") or {}).get("dataset") or {}).get("staged_overlay")
    if isinstance(staged, dict):
        return staged.get("version")
    return staged if isinstance(staged, str) else None


def collect(store: Any) -> dict[str, Any]:
    """Every number the results view shows, read from the run store."""
    from mailroom_sandbox.job import api_budget

    lock = store.read_lock() or {}
    summary = store.summary()
    items = store.load_items()
    events = store.events()
    task = str(lock.get("task") or "")
    first = {e.get("event"): e for e in reversed(events)}
    started = _ts((first.get("start") or {}).get("ts"))
    ended = next((_ts(e.get("ts")) for e in reversed(events) if e.get("event") in TERMINAL), None)
    wall = (ended - started).total_seconds() if started and ended else None
    initials = ((first.get("spend_authorized") or {}).get("detail") or {}).get("initials")

    classes = _review_hours().load_classes(store.dir)
    ok = [i for i in items if i.get("ok") and not i.get("error")]
    errors = [i for i in items if i.get("error") or not i.get("ok")]
    scores = [float(s) for i in ok if isinstance(s := (i.get("score") or {}).get("overall_extraction_score"), (int, float))]
    class_hits = [bool(c) for i in ok if (c := (i.get("score") or {}).get("class_correct")) is not None]
    by_class: dict[str, dict[str, Any]] = {}
    grouped: dict[str, list[Mapping[str, Any]]] = defaultdict(list)
    for item in ok:
        grouped[classes.get(item.get("item_id")) or "(unlabelled)"].append(item)
    for name, rows in sorted(grouped.items()):
        vals = [float(s) for r in rows if isinstance(s := (r.get("score") or {}).get("overall_extraction_score"), (int, float))]
        hits = [bool(c) for r in rows if (c := (r.get("score") or {}).get("class_correct")) is not None]
        by_class[name] = {"documents": len(rows), "mean_score": _mean(vals),
                          "class_accuracy": _mean([float(h) for h in hits]),
                          "below_bar": sum(1 for v in vals if v < SCORE_BAR)}

    review = parked = None
    if task == "pipeline" and items:
        rh = _review_hours()
        # One snapshot for every section: the review and parked inputs come from the ``items`` read
        # above, never a second read of items.jsonl. Only documents that finished have a routing
        # outcome; an errored row has no prediction and must not count as a review.
        processed = [i for i in _last_per_document(items) if i.get("ok") and not i.get("error")]
        _, texts = rh.load_run(store.dir)  # only the dataset text lengths
        review = rh.summarize(processed, texts, rh.load_review_cost())
        parked = {k: v for k, v in rh.parked_posthoc(processed, classes).items() if k != "rows"}

    total = int(summary.get("total") or len(items) or 0)
    return {
        "schema": "sandbox.run-results/v1",
        "run_id": store.run_id,
        "task": task,
        "state": summary.get("state"),
        "model": (lock.get("engine") or {}).get("model"),
        "profile": lock.get("profile"),
        "staged_overlay": _overlay_version(lock),
        "spec_hash": summary.get("spec_hash"),
        "initials": initials,
        "started_at": started.isoformat() if started else None,
        "finished_at": ended.isoformat() if ended else None,
        "wall_seconds": round(wall, 1) if wall is not None else None,
        "documents": {"total": total, "ok": len(ok), "errors": len(errors),
                      "error_kinds": dict(Counter(_error_kind(i.get("error")) for i in errors).most_common())},
        "quality": {"scored": len(scores), "mean_score": _mean(scores),
                    "class_accuracy": _mean([float(h) for h in class_hits]),
                    "below_bar": sum(1 for s in scores if s < SCORE_BAR), "bar": SCORE_BAR,
                    "by_class": by_class},
        "review": review,
        "parked": parked,
        "cost": {**_served_cost(store.dir), "list_price_estimate": api_budget.spend_estimate(lock, items)},
    }


def _pct(n: int | float, d: int | float) -> str:
    return f"{100 * n / d:.1f}%" if d else "—"


def interpret(results: Mapping[str, Any]) -> list[str]:
    """Plain findings, most important first. Facts about this run only; no cost comparison."""
    out: list[str] = []
    docs = results["documents"]
    state = results.get("state")
    if state != "done":
        out.append(f"Run ended {state!r}, not 'done': every number below is partial.")
    if docs["errors"]:
        kinds = ", ".join(f"{k} ×{v}" for k, v in docs["error_kinds"].items())
        out.append(f"{docs['errors']} of {docs['total']} documents errored ({kinds}); they are not scored.")
    elif docs["ok"] >= docs["total"]:
        out.append(f"All {docs['total']} documents finished without an error.")
    else:
        out.append(f"{docs['ok']} of {docs['total']} documents finished without an error; "
                   f"{docs['total'] - docs['ok']} were not processed.")
    q = results["quality"]
    if q["mean_score"] is not None:
        out.append(f"Mean extraction score {q['mean_score']:.3f} on {q['scored']} scored documents; "
                   f"{q['below_bar']} score below {q['bar']}.")
    if q["class_accuracy"] is not None:
        out.append(f"Classification right on {100 * q['class_accuracy']:.1f}% of scored documents.")
    weakest = [(n, c) for n, c in q["by_class"].items() if c["mean_score"] is not None and c["documents"] >= 3]
    if len(weakest) > 1:
        name, c = min(weakest, key=lambda kv: kv[1]["mean_score"])
        out.append(f"Weakest class: {name} (mean {c['mean_score']:.3f} on {c['documents']} documents).")
    r = results.get("review")
    if r:
        reviews = r["document_reviews"] + r["field_checks"]
        out.append(f"{r['archive']} archived ({_pct(r['archive'], r['documents'])}), {reviews} sent to human review; "
                   f"{r['wrong_archives']} archives are wrong (wrong class or extraction below {SCORE_BAR}), "
                   f"{_pct(r['wrong_archives'], r['archive'])} of archives.")
        out.append(f"Estimated review load {r['hours_per_100']['1']} hours per 100 documents "
                   f"(range {r['hours_per_100']['0.5']}–{r['hours_per_100']['2']}, assumed minutes model).")
    p = results.get("parked")
    if p and p.get("parked"):
        line = f"Of {p['parked']} parked documents, {p['needed']} needed review and {p['avoidable']} were avoidable"
        avoidable = [(c, v["avoidable"]) for c, v in p["by_cause"].items() if v["avoidable"]]
        if avoidable:
            cause, n = max(avoidable, key=lambda kv: kv[1])
            line += f"; the most avoidable cause is {cause} ({n})"
        out.append(line + ".")
    cost = results["cost"]
    if cost.get("reported_usd") is not None:
        per = cost["reported_usd"] / docs["total"] if docs["total"] else None
        out.append(f"Provider-reported cost ${cost['reported_usd']:.4f} over {cost['calls_with_reported_cost']} calls"
                   + (f" (${per:.5f} per document)" if per is not None else "")
                   + "; the invoice is the billed total.")
    return out


def _duration(seconds: float | None) -> str:
    if seconds is None:
        return "—"
    m, s = divmod(int(round(seconds)), 60)
    h, m = divmod(m, 60)
    return f"{h}h {m:02d}m {s:02d}s" if h else f"{m}m {s:02d}s"


def _fmt(value: Any, spec: str = "") -> str:
    if value is None:
        return "—"
    return format(value, spec) if spec else str(value)


def to_markdown(results: Mapping[str, Any], findings: list[str]) -> str:
    """``results.md``: findings, then the numbers as tables."""
    d, q = results["documents"], results["quality"]
    lines = [f"# Results — `{results['run_id']}`", "",
             f"Task `{results['task']}` · model `{results['model']}` · profile `{results['profile']}` · "
             f"labels `{results.get('staged_overlay') or '—'}` · state **{results['state']}** · "
             f"wall {_duration(results.get('wall_seconds'))} · signed {results.get('initials') or '—'}", "",
             "## Findings", "", *[f"- {f}" for f in findings], "",
             "## Documents", "", "| total | ok | errors |", "| --- | --- | --- |",
             f"| {d['total']} | {d['ok']} | {d['errors']} |", "",
             "## Quality by class", "", "| class | documents | mean score | class accuracy | below bar |",
             "| --- | --- | --- | --- | --- |"]
    for name, c in q["by_class"].items():
        lines.append(f"| {name} | {c['documents']} | {_fmt(c['mean_score'], '.3f')} | "
                     f"{_fmt(c['class_accuracy'], '.3f')} | {c['below_bar']} |")
    r = results.get("review")
    if r:
        lines += ["", "## Routing and review", "", "| archived | full reviews | field checks | wrong archives | hours/100 (x1) |",
                  "| --- | --- | --- | --- | --- |",
                  f"| {r['archive']} | {r['document_reviews']} | {r['field_checks']} | {r['wrong_archives']} | "
                  f"{r['hours_per_100']['1']} |"]
    p = results.get("parked")
    if p and p.get("parked"):
        lines += ["", "## Parked documents, scored post hoc", "", "| cause | needed | avoidable | unscored |",
                  "| --- | --- | --- | --- |"]
        lines += [f"| {c} | {v['needed']} | {v['avoidable']} | {v['unscored']} |" for c, v in p["by_cause"].items()]
    cost = results["cost"]
    est = cost.get("list_price_estimate") or {}
    lines += ["", "## Cost", "",
              f"- Provider-reported: {_fmt(cost.get('reported_usd'), '.4f')} USD over "
              f"{cost['calls_with_reported_cost']} of {cost['calls']} served calls.",
              f"- List-price ceiling estimate: {_fmt(est.get('est_api_usd'), '.4f')} USD ({est.get('basis', 'no priced API model')}).",
              "", "Generated by `sandbox run results`; no model calls, nothing recomputed from labels beyond the run's own item scores."]
    return "\n".join(lines) + "\n"


def store_results(store: Any, results: Mapping[str, Any], findings: list[str], *, build_report: bool = True) -> dict[str, Any]:
    """Write ``results.json`` and ``results.md`` into the run directory, then refresh the run's report tree.

    The report build is skipped (and said so) when the run belongs to no campaign.
    """
    payload = {**results, "findings": findings}
    json_path = store.dir / RESULTS_JSON
    md_path = store.dir / RESULTS_MD
    json_path.write_text(json.dumps(payload, indent=2, sort_keys=True, default=str) + "\n", encoding="utf-8")
    md_path.write_text(to_markdown(results, findings), encoding="utf-8")
    out: dict[str, Any] = {"results_json": str(json_path), "results_md": str(md_path), "report": None}
    if build_report:
        from mailroom_sandbox import report_campaigns as rc

        try:
            built = rc.build_run(store.run_id, None, check=False, opts=rc.BuildOptions())
            out["report"] = {"updated": len(built.get("stale") or []),
                             "paths": [it["path"] for it in built.get("iterations") or []]}
        except rc.CampaignError as exc:
            out["report"] = {"skipped": str(exc)}
    return out


def render(results: Mapping[str, Any], findings: list[str], *, width: int | None = None, on: bool | None = None) -> str:
    """The terminal view: a run header, the findings, then documents, quality, review and cost boxes."""
    from mailroom_sandbox.tui import pretty_log as pl

    on = pl.use_color() if on is None else on
    width = max(60, min(width or shutil.get_terminal_size((100, 40)).columns, pl.MAX_W))
    p = pl.palette(on)
    inner = width - 5

    def metric(label: str, value: str) -> str:
        return pl._metric(label, value, label_w=28, total_w=inner, on=on)

    d, q = results["documents"], results["quality"]
    head = [metric("task · model", f"{results['task']} · {results['model']}"),
            metric("profile · labels", f"{results['profile']} · {results.get('staged_overlay') or '—'}"),
            metric("state", str(results["state"])),
            metric("wall time", _duration(results.get("wall_seconds"))),
            metric("signed by", str(results.get("initials") or "—"))]
    blocks = [pl._box(f"RUN RESULTS · {results['run_id']}", head, width=width, on=on)]
    wrapped = [line for f in findings for line in textwrap.wrap(f, inner, initial_indent="• ", subsequent_indent="  ")]
    blocks.append(pl._box("WHAT THIS RUN SHOWS", wrapped or ["• nothing recorded"], width=width, on=on))
    quality = [metric("documents ok / total", f"{d['ok']} / {d['total']}"),
               metric("errors", str(d["errors"])),
               metric("mean extraction score", _fmt(q["mean_score"], ".3f")),
               metric("class accuracy", _fmt(q["class_accuracy"], ".3f")),
               metric(f"below {q['bar']}", str(q["below_bar"]))]
    if q["by_class"]:
        quality.append("")
        quality.append(p["dim"](f"{'class':<24}{'docs':>6}{'mean':>9}{'class acc':>11}{'< bar':>7}"))
        for name, c in q["by_class"].items():
            quality.append(f"{name[:24]:<24}{c['documents']:>6}{_fmt(c['mean_score'], '.3f'):>9}"
                           f"{_fmt(c['class_accuracy'], '.3f'):>11}{c['below_bar']:>7}")
    blocks.append(pl._box("QUALITY", quality, width=width, on=on))
    r = results.get("review")
    if r:
        rows = [metric("archived", f"{r['archive']} ({_pct(r['archive'], r['documents'])})"),
                metric("full reviews · field checks", f"{r['document_reviews']} · {r['field_checks']}"),
                metric("wrong archives", f"{r['wrong_archives']} ({_pct(r['wrong_archives'], r['archive'])} of archives)"),
                metric("review hours / 100 docs", f"{r['hours_per_100']['1']} (x0.5 {r['hours_per_100']['0.5']} · x2 {r['hours_per_100']['2']})")]
        prk = results.get("parked")
        if prk and prk.get("parked"):
            rows.append(metric("parked: needed · avoidable", f"{prk['needed']} · {prk['avoidable']} of {prk['parked']}"))
        blocks.append(pl._box("ROUTING AND REVIEW", rows, width=width, on=on))
    cost = results["cost"]
    est = cost.get("list_price_estimate") or {}
    blocks.append(pl._box("COST", [
        metric("provider-reported", f"{_fmt(cost.get('reported_usd'), '.4f')} USD · {cost['calls_with_reported_cost']}/{cost['calls']} calls"),
        metric("list-price ceiling", f"{_fmt(est.get('est_api_usd'), '.4f')} USD (estimate)")], width=width, on=on))
    return "\n".join(blocks)


def finish(store: Any, *, build_report: bool = True) -> tuple[dict[str, Any], list[str], dict[str, Any]]:
    """Collect, interpret and store one run's results; return them with the stored paths."""
    results = collect(store)
    findings = interpret(results)
    stored = store_results(store, results, findings, build_report=build_report)
    return results, findings, stored
