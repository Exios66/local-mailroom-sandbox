"""Figures comparing sorter arms (LLM sorter vs decision model as sorter, H5), offline.

Built from the ``sorter_arms.compare`` report (and, for the latency strip, each arm's per-document
latencies), so every number in a figure is a number in ``comparison.json``:

- ``runtime``: total wall-clock run time per arm on the same documents, with throughput, the
  speed-up over the reference and hours per 100k documents.
- ``latency``: per-document latency per arm (log scale), median marked.
- ``quality``: candidate minus reference on class accuracy, class macro-F1 and subclass-unit
  accuracy, 95% paired-bootstrap intervals, with the pre-registered non-inferiority margins.
- ``routing``: per arm, auto-routed and right, auto-routed and wrong, parked for a person, failed.
- ``cost-quality``: cost per 1,000 documents at the compared documents' mix against subclass-unit
  accuracy. Its title names a cheaper arm only when every arm's cost is billed and at least
  ``COST_CLAIM_MIN_DOCS`` paired documents were compared; otherwise it says why cost is not yet
  comparable. A per-document cost depends on the document-length mix, so a small sample is not a
  price comparison.
- ``pricing``: each arm's list input price per million tokens against prompt size, from
  ``config/api_prices.yaml`` (OpenRouter's sheet), with each compared call's prompt size
  marked. This is the ground truth any cost figure rests on.
- ``break-even`` / ``break-even-tuned``: total cost per 1,000 documents (billed API cost + documents
  sent to a person × an assumed cost per review) against that review cost, one line per arm, at the
  report's ``break_even`` views (staging cutoffs; each arm's own cutoffs scored out of fold), with an
  inset where the cheapest lines cross. Built only when the report carries ``break_even`` (the
  rb1-cmp1000 comparisons); its title names the cheapest arm only when the costs are comparable.

Colour follows the system (``figure_style.SYSTEM_COLOURS``), never the arm's position.
"""
from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any

from mailroom_sandbox import figure_style as fs, sorter_arms

# A cost direction ("costs more", "cheaper") is a claim only on billed costs over at least this many
# paired documents; below it, or with any arm priced from the sheet, the figure says it is not comparable.
COST_CLAIM_MIN_DOCS = sorter_arms.COST_CLAIM_MIN_DOCS

# (difference key, label, margin key, non-inferiority test key in the report)
MEASURES = (("class_accuracy", "Class accuracy", None, None),
            ("class_macro_f1", "Class macro-F1", "class_macro_f1", "noninferiority_macro_f1"),
            ("unit_accuracy", "Subclass-unit accuracy", "unit_accuracy", "noninferiority_unit"))


def _system(arm: Mapping[str, Any]) -> str:
    return fs.system_of_task(arm.get("task"))


def arm_labels(arms: Sequence[Mapping[str, Any]]) -> dict[str, str]:
    """``run_id -> label``: the system name, plus the model when one system ran several models, plus
    the run-id words that tell apart arms still sharing a label (``Decision model, smoke20c``)."""
    out = {}
    for a in arms:
        sysname = fs.SYSTEM_NAMES[_system(a)]
        models = {x["model"] for x in arms if _system(x) == _system(a)}
        out[a["run_id"]] = sysname if len(models) == 1 else f"{sysname}, {fs.short_model(a['model'])}"
    for label in set(out.values()):
        same = [rid for rid, lab in out.items() if lab == label]
        if len(same) < 2:
            continue
        common = set.intersection(*(set(rid.split("-")) for rid in same))
        for rid in same:
            extra = [w for w in rid.split("-") if w not in common]
            out[rid] = f"{label}, {' '.join(extra) or rid}"
    return out


def _group(arms: Sequence[Mapping[str, Any]], ref: Mapping[str, Any]) -> tuple[str, list[Mapping[str, Any]]] | None:
    """The non-reference arms when they are all one system: ``("the decision model" | "decision model
    runs", arms)``; ``None`` when they mix systems."""
    others = [a for a in arms if a is not ref]
    systems = {_system(a) for a in others}
    if len(systems) != 1:
        return None
    name = fs.SYSTEM_NAMES[systems.pop()]
    return (f"the {_lower(name)}" if len(others) == 1 else f"{_lower(name)} runs"), others


def _span(values: Sequence[float], fmt: str) -> str:
    lo, hi = min(values), max(values)
    return format(lo, fmt) if format(lo, fmt) == format(hi, fmt) else f"{format(lo, fmt)}–{format(hi, fmt)}"


def _lower(s: str) -> str:
    return s if s.startswith("LLM") else s[:1].lower() + s[1:]


def _cap(s: str) -> str:
    return s[:1].upper() + s[1:]


def _ref(report: Mapping[str, Any], arms: Sequence[Mapping[str, Any]]) -> Mapping[str, Any]:
    return next((a for a in arms if a["run_id"] == report["reference"]), arms[0])


def _wall_covers(arm: Mapping[str, Any]) -> bool:
    """Whether the run's wall time covers only the compared documents (no ``--set`` subset)."""
    rt = arm.get("runtime") or {}
    compared = (rt.get("answered") or 0) + (rt.get("failed") or 0)
    return bool(rt.get("run_wall_seconds")) and rt.get("run_items") is not None and rt["run_items"] == compared


def _isolated(arm: Mapping[str, Any]) -> bool:
    """Whether the active window timed only the compared documents (no other document ran inside it)."""
    rt = arm.get("runtime") or {}
    return bool(rt.get("active_seconds")) and rt.get("interleaved_docs") == 0 and rt.get("timing_complete") is True


def _basis(arms: Sequence[Mapping[str, Any]]) -> str | None:
    """One timing basis for every arm, so bars and speed-ups compare like with like.

    ``wall`` when each run was exactly the compared documents (the run's wall clock needs no item
    timestamps), ``active`` when every arm's active window is complete and held no other document,
    else None: the subset has no run time of its own.
    """
    if arms and all(_wall_covers(a) for a in arms):
        return "wall"
    if arms and all(_isolated(a) for a in arms):  # every arm's own active window, complete and unshared
        return "active"
    return None


def _seconds(arm: Mapping[str, Any], basis: str | None = "active") -> float | None:
    rt = arm.get("runtime") or {}
    return rt.get("run_wall_seconds") if basis == "wall" else rt.get("active_seconds") if basis == "active" else None


def _source(report: Mapping[str, Any]) -> str:
    key = report.get("experiment_key") or "sorter arms"
    scope = f"set {report['set']}" if report.get("set") else "all paired documents"
    sim = "SIMULATED: mock runs, not evidence · " if report.get("simulated") else ""
    return f"{sim}Source: {key} sorter-arm comparison · {scope} · reference {report['reference']}"


def _heading(fig: Any, ax: Any, report: Mapping[str, Any], title: str, sub: str, *,
             panels: bool = False) -> None:
    """``fs.heading`` with the source line; mock comparisons say so in the subtitle and the source.
    ``panels`` lifts the heading above per-panel titles."""
    if report.get("simulated"):
        sub = f"Simulated, not evidence · {sub}"
        if len(sub) > fs.SUBTITLE_MAX:
            sub = "Simulated mock runs, not evidence"
    fs.heading(fig, ax, title, sub, _source(report), above_panel_titles=panels)


def _runtime(f: fs.Fig, report: Mapping[str, Any], labels: Mapping[str, str]) -> str | None:
    basis = _basis(report["arms"])
    arms = [a for a in report["arms"] if _seconds(a, basis)]
    if basis is None or len(arms) != len(report["arms"]) or not arms:
        return None  # no common timing basis: a bar or speed-up would compare different work
    ref = next((a for a in arms if a["run_id"] == report["reference"]), arms[0])
    fig, ax = f.plt.subplots(figsize=(fs.WIDTH, 0.5 * len(arms) + 1.4))
    y = list(range(len(arms)))[::-1]
    secs = [_seconds(a, basis) for a in arms]
    ax.barh(y, secs, color=[fs.SYSTEM_COLOURS[_system(a)] for a in arms], height=0.56)
    for yi, a, s in zip(y, arms, secs):
        # rates from the same seconds the bar shows, so bar, rate and speed-up agree
        rt = a.get("runtime") or {}
        answered = rt["answered"] if rt.get("answered") is not None else (a.get("n") or report.get("n") or 0)
        per_min = answered / s * 60 if s else 0
        bits = [fs.fmt_seconds(s)]
        if per_min:
            bits += [f"{per_min:.0f} documents/min", f"{100_000 / per_min / 60:.1f} h per 100k"]
        ax.text(s + max(secs) * 0.015, yi, " · ".join(bits), va="center", fontsize=fs.SIZE["annotation"], color=fs.INK_2)
    ax.set_yticks(y, [labels[a["run_id"]] for a in arms])
    ax.set_xlim(0, max(secs) * 1.75)
    fs.value_axis(ax, "x")
    fs.axis_labels(ax, "Total run time (s)")
    n = report.get("n")
    grp = _group(arms, ref)
    ratios = [_seconds(ref, basis) / _seconds(o, basis) for o in (grp[1] if grp else [])]
    if grp and all(r > 1 for r in ratios):
        title = f"{_cap(grp[0])} finished {_span(ratios, '.1f')}× faster than the {_lower(labels[ref['run_id']])}"
    elif grp and all(r < 1 for r in ratios):
        title = f"{_cap(grp[0])} took {_span([1 / r for r in ratios], '.1f')}× longer than the {_lower(labels[ref['run_id']])}"
    else:
        fastest = min(arms, key=lambda a: _seconds(a, basis))
        title = f"The {_lower(labels[fastest['run_id']])} finished first, in {fs.fmt_seconds(_seconds(fastest, basis))}"
    if len(title) > fs.TITLE_MAX:
        title = "Total run time per arm on the same documents"
    conc = sorted({(a.get("runtime") or {}).get("concurrency") for a in arms} - {None})
    told = "Wall-clock run time" if basis == "wall" else "Active time, first request to last answer,"
    sub = f"{told} on the same {n} documents"
    sub += f" at concurrency {conc[0]}" if len(conc) == 1 else " · concurrency differs, compare per-worker rates"
    _heading(fig, ax, report, title, sub)
    return f.svg(fig)


def _latency(f: fs.Fig, report: Mapping[str, Any], labels: Mapping[str, str],
             latencies: Mapping[str, Sequence[float]]) -> str | None:
    import hashlib

    from matplotlib.ticker import FixedLocator, FuncFormatter, NullLocator

    series = {a["run_id"]: sorted(float(v) for v in latencies.get(a["run_id"]) or []
                                  if isinstance(v, (int, float)) and v > 0) for a in report["arms"]}
    arms = [a for a in report["arms"] if series[a["run_id"]]]  # a log axis needs positive values
    if not arms:
        return None
    fig, ax = f.plt.subplots(figsize=(fs.WIDTH, 0.55 * len(arms) + 1.4))
    y = list(range(len(arms)))[::-1]
    allv = []
    medians = {}
    for yi, a in zip(y, arms):
        vals = series[a["run_id"]]
        allv += vals
        jit = [(int(hashlib.sha256(f"{a['run_id']}{i}".encode()).hexdigest()[:8], 16) / 0xFFFFFFFF - 0.5) * 0.36
               for i in range(len(vals))]
        ax.scatter(vals, [yi + j for j in jit], s=24, color=fs.SYSTEM_COLOURS[_system(a)], alpha=0.85,
                   edgecolors=fs.SURFACE, linewidths=0.8, zorder=3)
        # the report's p50 (nearest rank over every latency, zeros included), so figure and digest agree
        p50 = ((a.get("latency_ms") or {}).get("p50"))
        all_vals = [float(v) for v in latencies.get(a["run_id"]) or [] if isinstance(v, (int, float))]
        med = p50 / 1000.0 if isinstance(p50, (int, float)) else sorter_arms._quantile(all_vals, 0.5)
        medians[a["run_id"]] = med
        if med > 0:  # a log axis cannot place zero
            ax.plot([med, med], [yi - 0.3, yi + 0.3], color=fs.INK, linewidth=2, zorder=4)
            ax.text(med, yi + 0.34, f"median {med:.2f} s", ha="center", va="bottom", fontsize=fs.SIZE["annotation"],
                    color=fs.INK)
    ax.set_xscale("log")
    lo, hi = min(allv), max(allv)
    ticks = [m * 10 ** e for e in range(-2, 5) for m in (1, 2, 5) if lo / 1.5 <= m * 10 ** e <= hi * 1.5]
    ax.xaxis.set_major_locator(FixedLocator(ticks))
    ax.xaxis.set_major_formatter(FuncFormatter(lambda v, _: f"{v:g}"))
    ax.xaxis.set_minor_locator(NullLocator())
    ax.set_yticks(y, [labels[a["run_id"]] for a in arms])
    ax.set_ylim(-0.6, len(arms) - 0.2)
    fs.value_axis(ax, "x")
    fs.axis_labels(ax, "Latency per document (s, log scale)")
    ref = _ref(report, arms)
    grp = _group(arms, ref)
    if grp:
        title = (f"Median latency: {_span([medians[o['run_id']] for o in grp[1]], '.2f')} s for {grp[0]}, "
                 f"{medians[ref['run_id']]:.2f} s for the {_lower(labels[ref['run_id']])}")
    else:
        title = f"Median latency per document ranged {_span(list(medians.values()), '.2f')} s"
    if len(title) > fs.TITLE_MAX:
        title = f"Median latency per document ranged {_span(list(medians.values()), '.2f')} s"
    _heading(fig, ax, report, title, "Each dot is one document; bar marks the median")
    return f.svg(fig)


def _quality(f: fs.Fig, report: Mapping[str, Any], labels: Mapping[str, str]) -> str | None:
    pairs = report.get("pairs") or {}
    arms = {a["run_id"]: a for a in report["arms"]}
    rows = []
    for rid, p in pairs.items():
        for key, name, margin_key, test_key in MEASURES:
            d = (p.get("differences") or {}).get(key) or {}
            if d.get("estimate") is None:
                continue
            ci = d.get("ci95") or [d["estimate"], d["estimate"]]
            margin = (report.get("margins") or {}).get(margin_key) if margin_key else None
            test = ((p.get("tests") or {}).get(test_key) or {}) if test_key else {}
            bound = test.get("lower95_one_sided")
            rows.append((rid, name, 100 * d["estimate"], 100 * ci[0], 100 * ci[1], margin,
                         100 * bound if isinstance(bound, (int, float)) else None))
    if not rows:
        return None
    fig, ax = f.plt.subplots(figsize=(fs.WIDTH, 0.36 * len(rows) + 1.6))
    y = list(range(len(rows)))[::-1]
    for yi, (rid, _name, est, lo, hi, margin, bound) in zip(y, rows):
        colour = fs.SYSTEM_COLOURS[_system(arms[rid])]
        if bound is not None:
            # the bound the non-inferiority test decides on (exact, one-sided): thin ink line to it
            ax.plot([bound, est], [yi, yi], color=fs.INK_2, linewidth=1, zorder=2)
            ax.plot([bound], [yi], marker="|", markersize=9, markeredgewidth=1.6, color=fs.INK, zorder=3)
        ax.plot([lo, hi], [yi, yi], color=colour, linewidth=2.5, solid_capstyle="butt", zorder=3)
        ax.scatter([est], [yi], s=46, color=colour, edgecolors=fs.SURFACE, linewidths=1.5, zorder=4)
        if margin:
            ax.plot([-100 * margin] * 2, [yi - 0.38, yi + 0.38], color=fs.CRITICAL, linewidth=1.2,
                    linestyle=(0, (3, 2)), zorder=2)
        note = f"{est:+.1f} [{lo:+.1f}, {hi:+.1f}]" + (f", test bound {bound:+.1f}" if bound is not None else "")
        ax.text(max(hi, est) + 0.6, yi, note, va="center", fontsize=fs.SIZE["annotation"], color=fs.INK_2)
    ax.axvline(0, color=fs.INK_2, linewidth=1, zorder=2)
    multi = len(pairs) > 1
    ax.set_yticks(y, [f"{name} · {labels[rid]}" if multi else name for rid, name, *_ in rows])
    span = max(max(abs(r[3]), abs(r[4]), abs(r[6] or 0)) for r in rows) + 4
    ax.set_xlim(-span, span * 1.6)
    fs.value_axis(ax, "x")
    fs.axis_labels(ax, "Candidate minus reference (percentage points)")
    tests = [(p.get("tests") or {}) for p in pairs.values()]
    flags = [t.get(k, {}).get("non_inferior") for t in tests for k in ("noninferiority_macro_f1", "noninferiority_unit")]
    n = report.get("n")
    if flags and all(flags):
        title = "Non-inferior on class macro-F1 and subclass-unit accuracy"
    elif any(flags):
        title = "Non-inferiority shown on some margins but not all"
    else:
        title = f"Non-inferiority not shown at n = {n}: test bounds fall below the margins"
    ref = arms.get(report["reference"])
    sub = (f"Each arm minus the {_lower(labels[ref['run_id']]) if ref else 'reference'} · colour: 95% bootstrap · "
           "black tick: test bound · red: margin")
    if len(sub) > fs.SUBTITLE_MAX:
        sub = "Candidate minus reference · colour: 95% bootstrap · black tick: test bound · red: margin"
    _heading(fig, ax, report, title, sub)
    return f.svg(fig)


def _routing(f: fs.Fig, report: Mapping[str, Any], labels: Mapping[str, str]) -> str:
    arms = report["arms"]
    cats = (("right", "Auto-routed, right class", fs.GOOD), ("wrong", "Auto-routed, wrong class", fs.CRITICAL),
            ("parked", "Parked for a person", fs.WARNING), ("failed", "Failed", fs.NEUTRAL))
    data = []
    for a in arms:
        r = a.get("routing") or {}
        auto = r.get("auto_routed") or 0
        right = round(auto * (r.get("auto_class_accuracy") or 0))
        data.append({"right": right, "wrong": auto - right, "parked": r.get("abstained") or 0,
                     "failed": a.get("failed") or 0})
    used = [c for c in cats if any(d[c[0]] for d in data)]
    fig, ax = f.plt.subplots(figsize=(fs.WIDTH, 0.5 * len(arms) + 1.5))
    y = list(range(len(arms)))[::-1]
    left = [0] * len(arms)
    n = max(sum(d.values()) for d in data) or 1
    for key, label, colour in used:
        vals = [d[key] for d in data]
        ax.barh(y, vals, left=left, color=colour, height=0.56, label=label, edgecolor=fs.SURFACE, linewidth=1.5)
        for yi, v, lo in zip(y, vals, left):
            if v and v >= max(1, 0.06 * n):
                ax.text(lo + v / 2, yi, str(v), ha="center", va="center", fontsize=fs.SIZE["annotation"],
                        color=fs.INK if colour in (fs.WARNING, fs.NEUTRAL) else "#ffffff")
        left = [lo + v for lo, v in zip(left, vals)]
    ax.set_yticks(y, [labels[a["run_id"]] for a in arms])
    ax.set_xlim(0, n * 1.04)
    from matplotlib.ticker import MaxNLocator

    ax.xaxis.set_major_locator(MaxNLocator(integer=True, steps=[1, 2, 5, 10]))
    fs.value_axis(ax, "x")
    fs.axis_labels(ax, "Documents")
    ref = _ref(report, arms)
    rate = {a["run_id"]: (a.get("routing") or {}).get("abstain_rate") or 0 for a in arms}
    grp = _group(arms, ref)
    if grp:
        title = (f"{_cap(grp[0])} parked {_span([rate[o['run_id']] for o in grp[1]], '.0%')}; the "
                 f"{_lower(labels[ref['run_id']])} parked {rate[ref['run_id']]:.0%}")
    else:
        title = f"{_span(list(rate.values()), '.0%')} of documents were parked for a person"
    if len(title) > fs.TITLE_MAX:
        title = "Share of documents parked for a person, per arm"
    wrong = sum(d["wrong"] for d in data)
    sub = f"Routing on the same {report.get('n')} documents · {wrong} auto-routed with the wrong class across arms"
    _heading(fig, ax, report, title, sub)
    fs.legend_below(fig, ax, len(used))
    return f.svg(fig)


def _cost_quality(f: fs.Fig, report: Mapping[str, Any], labels: Mapping[str, str]) -> str | None:
    from matplotlib.ticker import PercentFormatter

    arms = [a for a in report["arms"] if (a.get("cost") or {}).get("per_1k_docs_usd") is not None
            and a.get("unit_accuracy") is not None]
    if len(arms) < 2:
        return None
    # per_1k_docs_usd is list price × tokens for every arm; a billed total is a charge. Plot billed
    # values only when every arm has them, so the axis never mixes the two.
    billed = {a["run_id"]: sorter_arms.billed_per_1k(a) for a in arms}
    all_billed = all(v is not None for v in billed.values())
    cost = {a["run_id"]: (billed[a["run_id"]] if all_billed else a["cost"]["per_1k_docs_usd"]) for a in arms}
    unbilled = [labels[a["run_id"]] for a in arms if billed[a["run_id"]] is None]
    fig, ax = f.plt.subplots(figsize=(fs.WIDTH, 3.4))
    xs = [cost[a["run_id"]] for a in arms]
    ys = [a["unit_accuracy"] for a in arms]
    for a, x, yv in zip(arms, xs, ys):
        ax.scatter([x], [yv], s=70, color=fs.SYSTEM_COLOURS[_system(a)], edgecolors=fs.SURFACE, linewidths=1.5, zorder=3)
    # direct labels, nudged apart when two arms sit on the same point
    seen: dict[tuple[float, float], int] = {}
    for a, x, yv in zip(arms, xs, ys):
        k = (round(x, 2), round(yv, 3))
        i = seen.get(k, 0)
        seen[k] = i + 1
        ax.annotate(labels[a["run_id"]], (x, yv), textcoords="offset points", xytext=(8, -4 - 12 * i),
                    ha="left", va="center", fontsize=fs.SIZE["annotation"], color=fs.INK_2)
    pad = (max(xs) - min(xs)) or max(xs) * 0.2 or 1
    ax.set_xlim(max(0, min(xs) - pad * 0.6), max(xs) + pad * 1.5)
    ax.set_ylim(max(0, min(ys) - 0.1), 1.0)
    for coll in ax.collections:
        coll.set_clip_on(False)  # a 100% arm sits on the top edge
    ax.yaxis.set_major_formatter(PercentFormatter(1.0, decimals=0))
    ax.xaxis.set_major_formatter(lambda v, _: f"${v:.2f}")
    ax.grid(True)
    ax.set_axisbelow(True)
    fs.axis_labels(ax, "Billed cost per 1,000 documents (USD)" if all_billed
                   else "List-price cost per 1,000 documents at this mix (USD)", "Subclass-unit accuracy")
    ref = _ref(report, arms)
    n = int(report.get("n") or 0)
    grp = _group(arms, ref)
    title = None
    if grp and all_billed and n >= COST_CLAIM_MIN_DOCS:
        diffs = [cost[o["run_id"]] - cost[ref["run_id"]] for o in grp[1]]
        word = "more" if all(d > 0 for d in diffs) else "less" if all(d < 0 for d in diffs) else None
        if word:
            title = (f"{_cap(grp[0])} cost ${_span([abs(d) for d in diffs], '.2f')} {word} per 1,000 documents "
                     f"than the {_lower(labels[ref['run_id']])}")
    if title is None:
        why = ([f"n = {n}"] if n < COST_CLAIM_MIN_DOCS else []) + (
            [f"{_lower(unbilled[0])} cost estimated"] if len(unbilled) == 1 else ["costs estimated"] if unbilled else [])
        title = "Cost is not yet comparable: " + " and ".join(why) if why else \
            "Cost per 1,000 documents against subclass-unit accuracy"
    if len(title) > fs.TITLE_MAX:
        title = "Cost is not yet comparable" if unbilled or n < COST_CLAIM_MIN_DOCS else \
            "Cost per 1,000 documents against subclass-unit accuracy"
    basis = ("all costs as billed" if all_billed else
             "list price × tokens; no billed cost: " + ", ".join(_lower(e) for e in unbilled)
             if len(unbilled) < len(arms) else "list price × tokens; no arm billed")
    sub = f"Same {n} documents, this sample's length mix · up and left is better · {basis}"
    if len(sub) > fs.SUBTITLE_MAX:
        sub = f"Same {n} documents, this sample's length mix · {basis}"
    if len(sub) > fs.SUBTITLE_MAX:
        sub = f"Same {n} documents, this sample's length mix · list price × tokens, not all billed"
    _heading(fig, ax, report, title, sub)
    return f.svg(fig)


def _price_checked() -> str | None:
    """The date ``config/api_prices.yaml`` was last checked against OpenRouter."""
    try:
        import yaml

        from mailroom_sandbox.paths import repo_root

        doc = yaml.safe_load((repo_root() / "config" / "api_prices.yaml").read_text(encoding="utf-8")) or {}
        return str(doc["checked"]) if doc.get("checked") else None
    except Exception:  # noqa: BLE001 - the date is a caption, never a reason to drop the figure
        return None


def _pricing(f: fs.Fig, report: Mapping[str, Any], labels: Mapping[str, str],
             prompt_tokens: Mapping[str, Sequence[float]]) -> str | None:
    """List input price per million tokens against prompt size, one step line per model."""
    from matplotlib.ticker import FixedLocator, NullLocator

    from mailroom_sandbox.job import metrics

    models: dict[str, Mapping[str, Any]] = {}
    for a in report["arms"]:
        models.setdefault(str(a.get("model") or ""), a)
    sheets = {m: metrics.price_sheet(m) for m in models if m}
    sheets = {m: sh for m, sh in sheets.items() if sh}
    if len(sheets) < 2:
        return None
    lo_x, hi_x = 1_000, 1_000_000
    fig, ax = f.plt.subplots(figsize=(fs.WIDTH, 3.2))
    top = 0.0
    for m, sheet in sheets.items():
        arm = models[m]
        colour = fs.SYSTEM_COLOURS[_system(arm)]
        xs, ys = [], []
        for i, tier in enumerate(sheet):
            start = max(lo_x, float(tier.get("min_prompt_tokens") or 0))
            end = float(sheet[i + 1]["min_prompt_tokens"]) if i + 1 < len(sheet) else hi_x
            if end <= lo_x:
                continue
            xs += [start, end]
            ys += [float(tier["prompt"])] * 2
        top = max(top, *ys)
        ax.plot(xs, ys, color=colour, linewidth=2, drawstyle="default", zorder=3)
        name = fs.SYSTEM_NAMES[_system(arm)]
        # a flat price is labelled at the left, a tiered one at its last step, so no step cuts a label
        at, ha, dx = ((xs[0], ys[0]), "left", 4) if len(set(ys)) == 1 else ((xs[-1], ys[-1]), "right", -4)
        ax.annotate(f"{name} ({fs.short_model(m)})", at, textcoords="offset points",
                    xytext=(dx, 6), ha=ha, va="bottom", fontsize=fs.SIZE["annotation"], color=fs.INK_2)
    # each compared call's prompt size (the size a price tier applies to), one tick row per system
    systems = []
    for a in report["arms"]:
        toks = [t for t in prompt_tokens.get(a["run_id"], []) if t]
        if toks and _system(a) not in systems:
            systems.append(_system(a))
            yrow = -top * (0.06 + 0.07 * (len(systems) - 1))
            ax.scatter([min(max(t, lo_x), hi_x) for t in toks], [yrow] * len(toks), marker="|", s=60,
                       linewidths=1.2, color=fs.SYSTEM_COLOURS[_system(a)], zorder=3, clip_on=False)
            ax.annotate(f"{fs.SYSTEM_NAMES[_system(a)]} calls", (hi_x, yrow), textcoords="offset points",
                        xytext=(-4, 0), ha="right", va="center", fontsize=fs.SIZE["annotation"], color=fs.INK_2)
    ax.set_xscale("log")
    ax.set_xlim(lo_x, hi_x)
    ax.set_ylim(-top * (0.06 + 0.07 * max(len(systems), 1)), top * 1.25)
    ax.xaxis.set_major_locator(FixedLocator([1e3, 1e4, 3.2e4, 1e5, 2.56e5, 1e6]))
    ax.xaxis.set_minor_locator(NullLocator())
    ax.xaxis.set_major_formatter(lambda v, _: f"{v / 1000:g}k" if v < 1e6 else "1M")
    ax.yaxis.set_major_formatter(lambda v, _: f"${v:.2f}" if v >= 0 else "")
    fs.value_axis(ax, "y")
    fs.axis_labels(ax, "Prompt size of one call (tokens, log scale)", "Input price per 1M tokens (USD)")
    checked = _price_checked()
    sub = (f"OpenRouter list prices{', checked ' + checked if checked else ''} · output billed separately · "
           "ticks: each call's prompt size")
    _heading(fig, ax, report, "List input price per million tokens, by prompt size", sub)
    return f.svg(fig)


def _usd_review(c: float) -> str:
    return f"${c:.3f}" if c < 0.1 else f"${c:.2f}"


def _break_even(f: fs.Fig, report: Mapping[str, Any], labels: Mapping[str, str], view: str,
                x_max: float = 1.0) -> str | None:
    """Total cost per 1,000 documents against the assumed cost of one review: one line per arm, from
    ``report["break_even"][view]`` (billed API cost + reviews per 1,000 × cost per review)."""
    be = report.get("break_even") or {}
    data = be.get(view)
    if not data or len(data.get("lines") or {}) < 2:
        return None
    arms = {a["run_id"]: a for a in report["arms"] if a["run_id"] in data["lines"]}
    lines = data["lines"]
    total = lambda r, c: lines[r]["api_per_1k"] + lines[r]["reviews_per_1k"] * c  # noqa: E731
    fig, ax = f.plt.subplots(figsize=(fs.WIDTH, 3.9))
    xs = [x_max * i / 100 for i in range(101)]
    seen: dict[str, int] = {}
    style = {}
    for r in sorted(lines, key=lambda r: (_system(arms[r]), r)):
        sysk = _system(arms[r])
        style[r] = (fs.SYSTEM_COLOURS[sysk], _LINE_STYLES[min(seen.get(sysk, 0), len(_LINE_STYLES) - 1)])
        seen[sysk] = seen.get(sysk, 0) + 1
        ax.plot(xs, [total(r, x) for x in xs], color=style[r][0], linestyle=style[r][1], linewidth=1.8,
                label=labels[r], zorder=3)
    top = max(total(r, x_max) for r in lines)
    ax.set_xlim(0, x_max)
    ax.set_ylim(0, top * 1.06)
    # direct labels at the right edge, pushed apart so none overlap
    ends = sorted(lines, key=lambda r: total(r, x_max))
    gap, placed = top * 0.13, []
    for r in ends:
        y = total(r, x_max)
        if placed and y - placed[-1] < gap:
            y = placed[-1] + gap
        placed.append(y)
        v = lines[r]
        mis = v.get("misroutes_per_1k")
        plural = lambda k, word: f"{k:,.0f} {word}" + ("" if round(k) == 1 else "s")  # noqa: E731
        ax.annotate(f"{_name(arms[r])}\n${v['api_per_1k']:.2f} API · "
                    + plural(v["reviews_per_1k"], "review") + (f" · {plural(mis, 'misroute')}" if mis is not None else ""),
                    (x_max, y),
                    xytext=(6, 0), textcoords="offset points", ha="left", va="center",
                    fontsize=fs.SIZE["annotation"], color=style[r][0], annotation_clip=False)
    ax.xaxis.set_major_formatter(lambda v, _: f"${v:.2f}")
    ax.yaxis.set_major_formatter(lambda v, _: f"${v:,.0f}")
    fs.value_axis(ax, "y")
    fs.axis_labels(ax, "Cost of one human review (USD, assumed)", "Total cost per 1,000 documents (USD)")
    env = data.get("envelope") or []
    cross = env[1]["from_usd_per_review"] if len(env) > 1 else None
    if cross is not None and cross < x_max * 0.25:  # zoom in where the cheapest lines cross
        ins = ax.inset_axes([0.06, 0.52, 0.36, 0.40])
        zx = [cross * 3 * i / 60 for i in range(61)]
        near = [e["run_id"] for e in env]
        for r in near:
            ins.plot(zx, [total(r, x) for x in zx], color=style[r][0], linestyle=style[r][1], linewidth=1.4)
        y_cross = total(env[1]["run_id"], cross)
        ins.plot([cross], [y_cross], marker="o", markersize=5, color=fs.INK, markerfacecolor=fs.SURFACE, zorder=4)
        ins.set_xlim(0, cross * 3)
        lo = min(total(r, x) for r in near for x in zx)
        hi = max(total(r, x) for r in near for x in zx)
        ins.set_ylim(lo - (hi - lo) * 0.1, hi + (hi - lo) * 0.1)
        ins.set_xticks([0, cross, cross * 2])
        ins.xaxis.set_major_formatter(lambda v, _: _usd_review(v) if v else "$0")
        ins.yaxis.set_major_formatter(lambda v, _: f"${v:.2f}")
        ins.tick_params(labelsize=fs.SIZE["tick"] - 1)
        ins.set_facecolor(fs.SURFACE)
        ins.annotate(f"Equal at {_usd_review(cross)} a review", (cross, y_cross), xytext=(8, -12),
                     textcoords="offset points", fontsize=fs.SIZE["tick"] - 1, color=fs.INK_2)
        ins.set_title("Zoomed in: where the cheapest lines cross", fontsize=fs.SIZE["tick"], color=fs.INK_2,
                      loc="left", pad=4)
    n = int(data.get("n") or report.get("n") or 0)
    cheapest = env[-1]["run_id"] if env else None
    if be.get("comparable") and cheapest and cross is not None:
        name = _name(arms[cheapest])
        title = f"Once a review costs over {_usd_review(cross)}, {name} has the lowest total cost"
    elif be.get("comparable") and cheapest:
        title = f"At every review cost, {_name(arms[cheapest])} has the lowest total cost"
    else:
        title = "Cost is not yet comparable: " + "; ".join(be.get("why_not") or ["not every arm billed"])
    if len(title) > fs.TITLE_MAX:
        title = "Total cost per 1,000 documents against the cost of one review"
    which = "staging cutoffs" if view == "primary" else "each arm's tuned cutoffs, out of fold"
    sub = f"Billed API cost + reviews × review cost · {which} · n = {n} · misroutes not priced"
    if len(sub) > fs.SUBTITLE_MAX:
        sub = f"Billed API cost + reviews × review cost · {which} · misroutes not priced"
    _heading(fig, ax, report, title, sub)
    fs.legend_below(fig, ax, min(len(lines), 2))
    return f.svg(fig)


# ---------------------------------------------------------------- the decision suite (rb1-cmp1000)
# Built from the fields sorter_cmp adds to a comparison (decision_metrics, tuned_review,
# routing_overlap); a report without them builds none of these.

def _name(a: Mapping[str, Any]) -> str:
    """The arm's display name when the report gives one (sorter_cmp does), else its short model id."""
    return str(a.get("display_name") or fs.short_model(str(a.get("model") or a["run_id"])))


#: arms of one system share its colour and differ by line style or marker, in arm order
_LINE_STYLES = ("-", (0, (4, 2)), (0, (1, 1.5)))
_MARKS = ("o", "^", "s")


def _colour(a: Mapping[str, Any]) -> str:
    return fs.SYSTEM_COLOURS[_system(a)]


def _suite_arms(report: Mapping[str, Any]) -> list[Mapping[str, Any]]:
    return [a for a in report["arms"] if a.get("decision_metrics")]


def _fit(title: str, fallback: str) -> str:
    return title if len(title) <= fs.TITLE_MAX else fallback


def _pct_span(values: Sequence[float], digits: int = 1) -> str:
    lo, hi = min(values), max(values)
    a, b = f"{100 * lo:.{digits}f}", f"{100 * hi:.{digits}f}"
    return f"{a}%" if a == b else f"{a}–{b}%"


def _accuracy(f: fs.Fig, report: Mapping[str, Any]) -> str | None:
    """Class, subclass and unit accuracy per arm with 95% Wilson intervals, one panel each."""
    from matplotlib.ticker import PercentFormatter

    arms = _suite_arms(report)
    if len(arms) < 2:
        return None
    keys = (("class_accuracy", "Class"), ("subclass_accuracy", "Subclass"), ("unit_accuracy", "Subclass unit"))
    fig, axes = f.plt.subplots(1, 3, figsize=(fs.WIDTH, 0.42 * len(arms) + 1.7), sharey=True)
    y = list(range(len(arms)))[::-1]
    for ax, (key, label) in zip(axes, keys):
        ms = [a["decision_metrics"][key] for a in arms]
        for yi, a, m in zip(y, arms, ms):
            if m["value"] is None:
                continue
            ax.plot([m["lo"], m["hi"]], [yi, yi], color=_colour(a), linewidth=2, solid_capstyle="round")
            ax.plot([m["value"]], [yi], "o", color=_colour(a), markersize=5, markeredgecolor=fs.SURFACE)
        lows = [m["lo"] for m in ms if m["lo"] is not None]
        ax.set_xlim(max(0.0, min(lows) - 0.02), 1.0)
        ax.xaxis.set_major_formatter(PercentFormatter(1.0, decimals=0))
        ax.set_title(label, fontsize=fs.SIZE["label"], color=fs.INK_2, loc="left")
        fs.value_axis(ax, "x")
        ax.locator_params(axis="x", nbins=3)
    axes[0].set_yticks(y, [_name(a) for a in arms])
    axes[1].xaxis.label.set_gid("xlabel")
    fs.axis_labels(axes[1], "Accuracy (95% Wilson interval)")
    cls = [a["decision_metrics"]["class_accuracy"]["value"] for a in arms]
    sub = [a["decision_metrics"]["subclass_accuracy"]["value"] for a in arms]
    title = _fit(f"Class accuracy {_pct_span(cls)} and subclass {_pct_span(sub)} across the arms",
                 "Class, subclass and unit accuracy per arm")
    _heading(fig, axes[0], report, title, f"Same {report.get('n')} documents · failures count as wrong · "
             "colour: blue decision model, orange LLM sorter", panels=True)
    return f.svg(fig)


def _heat(f: fs.Fig, report: Mapping[str, Any], rows: Sequence[str], cols: Sequence[str],
          values: Sequence[Sequence[float | None]], *, fmt: str, colour: str, title: str, sub: str,
          xlabel: str, vmin: float | None = None, vmax: float | None = None, reverse: bool = False,
          light_text: bool = True) -> str:
    """A labelled heatmap: one-hue ramp from the surface to ``colour``, every value printed."""
    from matplotlib.colors import LinearSegmentedColormap

    cmap = LinearSegmentedColormap.from_list("ramp", [fs.SURFACE, colour] if not reverse else [colour, fs.SURFACE])
    flat = [v for row in values for v in row if v is not None]
    lo = min(flat) if vmin is None else vmin
    hi = max(flat) if vmax is None else vmax
    fig, ax = f.plt.subplots(figsize=(fs.WIDTH, 0.42 * len(rows) + 1.9))
    grid = [[(v if v is not None else float("nan")) for v in row] for row in values]
    ax.imshow(grid, cmap=cmap, vmin=lo, vmax=hi if hi > lo else lo + 1e-9, aspect="auto")
    for i, row in enumerate(values):
        for j, v in enumerate(row):
            if v is None:
                continue
            share = (v - lo) / (hi - lo) if hi > lo else 0.0
            dark = light_text and (share > 0.6 if not reverse else share < 0.4)
            ax.text(j, i, format(v, fmt), ha="center", va="center", fontsize=fs.SIZE["annotation"],
                    color="#ffffff" if dark else fs.INK)
    ax.set_xticks(range(len(cols)), cols)
    ax.set_yticks(range(len(rows)), rows)
    ax.tick_params(length=0)
    for spine in ax.spines.values():
        spine.set_visible(False)
    fs.axis_labels(ax, xlabel)
    _heading(fig, ax, report, title, sub)
    return f.svg(fig)


def _class_f1(f: fs.Fig, report: Mapping[str, Any]) -> str | None:
    arms = _suite_arms(report)
    labels = list(report.get("labels") or [])
    if len(arms) < 2 or not labels:
        return None
    values = [[(a.get("class_f1") or {}).get(c) for c in labels] for a in arms]
    worst = min(((v, a, c) for a, row in zip(arms, values) for c, v in zip(labels, row) if v is not None),
                key=lambda t: (t[0], _name(t[1]), t[2]))
    title = _fit(f"Lowest class F1 is {_name(worst[1])} on {_lower(fs.humanize(worst[2]))}, {worst[0]:.1%}",
                 "Class F1 per arm and class")
    return _heat(f, report, [_name(a) for a in arms], [fs.humanize(c) for c in labels], values, fmt=".1%",
                 colour=fs.INK_2, title=title, sub=f"F1 per truth class on the same {report.get('n')} documents · "
                 "darker is higher", xlabel="Truth class", vmin=min(0.9, worst[0]), vmax=1.0)


def _subclass(f: fs.Fig, report: Mapping[str, Any]) -> str | None:
    arms = _suite_arms(report)
    labels = list(report.get("labels") or [])
    if len(arms) < 2 or not labels:
        return None
    values = [[((a.get("subclass_detail") or {}).get(c) or {}).get("accuracy") for c in labels] for a in arms]
    cells = [(v, a, c) for a, row in zip(arms, values) for c, v in zip(labels, row) if v is not None]
    if not cells:
        return None
    worst = min(cells, key=lambda t: (t[0], _name(t[1]), t[2]))
    title = _fit(f"Weakest subclass cell: {_name(worst[1])} on {_lower(fs.humanize(worst[2]))}, {worst[0]:.0%}",
                 "Subclass accuracy per arm and class")
    return _heat(f, report, [_name(a) for a in arms], [fs.humanize(c) for c in labels], values, fmt=".0%",
                 colour=fs.INK_2, title=title, sub="Subclass right among each truth class's documents (a class "
                 "error counts as wrong) · darker is higher", xlabel="Truth class", vmin=min(0.3, worst[0]), vmax=1.0)


def _confusion(f: fs.Fig, report: Mapping[str, Any]) -> str | None:
    """Class confusions per arm, small multiples; errors (off the diagonal) on a red ramp."""
    from matplotlib.colors import LinearSegmentedColormap

    arms = [a for a in _suite_arms(report) if (a.get("class_detail") or {}).get("matrix")]
    if len(arms) < 2:
        return None
    rows = list(arms[0]["class_detail"]["matrix"])  # truth classes
    # prediction columns: every class plus any "unknown" answer or failure an arm has, so each panel's
    # cells add up to its error count
    extra = sorted({c for a in arms for c in a["class_detail"]["cols"] if c not in rows})
    cols = rows + extra
    short = {**_abbreviations(rows), **{c: _OUTCOME_COLUMNS.get(c, fs.humanize(c)) for c in extra}}
    errors = {a["run_id"]: sum(n for t, row in a["class_detail"]["matrix"].items() for p, n in row.items() if t != p)
              for a in arms}
    peak = max([n for a in arms for t, row in a["class_detail"]["matrix"].items() for p, n in row.items() if t != p]
               + [1])
    ncol = 2
    nrow = (len(arms) + 1) // ncol
    fig, axes = f.plt.subplots(nrow, ncol, figsize=(fs.WIDTH, 2.9 * nrow + 0.6))
    flat_axes = list(getattr(axes, "flat", [axes]))
    cmap = LinearSegmentedColormap.from_list("err", [fs.SURFACE, fs.CRITICAL])
    for ax, a in zip(flat_axes, arms):
        m = a["class_detail"]["matrix"]
        grid = [[(m.get(t) or {}).get(p, 0) if t != p else 0 for p in cols] for t in rows]
        ax.imshow(grid, cmap=cmap, vmin=0, vmax=peak, aspect="equal")
        for i, t in enumerate(rows):
            for j, p in enumerate(cols):
                n = (m.get(t) or {}).get(p, 0)
                if n or i == j:
                    ax.text(j, i, str(n), ha="center", va="center", fontsize=fs.SIZE["annotation"],
                            color=fs.INK_2 if i == j else ("#ffffff" if n > 0.6 * peak else fs.INK))
        ax.set_xticks(range(len(cols)), [short[c] for c in cols])
        left = flat_axes.index(ax) % ncol == 0
        ax.set_yticks(range(len(rows)), [fs.humanize(c) if left else "" for c in rows])
        ax.tick_params(length=0)
        for spine in ax.spines.values():
            spine.set_visible(False)
        ax.set_title(f"{_name(a)} · {errors[a['run_id']]} class errors", fontsize=fs.SIZE["label"],
                     color=fs.INK_2, loc="left")
    for ax in flat_axes[len(arms):]:
        ax.set_visible(False)
    fs.axis_labels(flat_axes[(nrow - 1) * ncol], "Predicted class", "Truth class")
    most = max(arms, key=lambda a: (errors[a["run_id"]], _name(a)))
    top = max(((n, t, p) for t, row in most["class_detail"]["matrix"].items() for p, n in row.items() if t != p),
              default=(0, "", ""))
    title = _fit(f"{_name(most)} made the most class errors, {errors[most['run_id']]}, most often "
                 f"{_lower(fs.humanize(top[1]))} read as {_lower(fs.humanize(top[2]))}",
                 f"{_name(most)} made the most class errors: {errors[most['run_id']]}")
    sub = "Truth (rows) by prediction (columns, first letters of the row names) · darker red is more errors"
    if "unknown" in extra:
        sub = "Truth (rows) by prediction (columns: row names' first letters; Unk: answered unknown) · red: errors"
    _heading(fig, flat_axes[0], report, title, sub, panels=True)
    return f.svg(fig)


#: Confusion columns that are outcomes rather than classes.
_OUTCOME_COLUMNS = {"__failed__": "Failed", "unknown": "Unk"}


def _abbreviations(cols: Sequence[str]) -> dict[str, str]:
    """The shortest prefix of each class's first word (three letters or more) that no other class shares."""
    words = {c: c.split("_")[0] for c in cols}
    out = {}
    for c, w in words.items():
        k = min(3, len(w))
        while k < len(w) and any(o != c and words[o][:k] == w[:k] for o in cols):
            k += 1
        out[c] = w[:k].capitalize()
    return out


def _risk_coverage(f: fs.Fig, report: Mapping[str, Any]) -> str | None:
    """Misroutes per 1,000 against reviews per 1,000 as one cutoff sweeps, with each arm's staging
    (filled) and tuned (hollow) cutoffs marked."""
    arms = [a for a in _suite_arms(report) if a.get("risk_coverage")]
    if len(arms) < 2:
        return None
    n = int(report.get("n") or 0) or 1
    fig, ax = f.plt.subplots(figsize=(fs.WIDTH, 3.6))
    seen: dict[str, int] = {}
    for a in sorted(arms, key=lambda a: (_system(a), a["run_id"])):
        sysk = _system(a)
        dash = _LINE_STYLES[min(seen.get(sysk, 0), len(_LINE_STYLES) - 1)]
        seen[sysk] = seen.get(sysk, 0) + 1
        pts = sorted({(1000 * p["routed"] / n, 1000 * p["misroutes"] / n) for p in a["risk_coverage"]})
        ax.plot([x for x, _ in pts], [y for _, y in pts], color=_colour(a), linestyle=dash, linewidth=1.6,
                label=_name(a), drawstyle="steps-post")
        prim = (a.get("review") or {}).get("primary") or {}
        if prim:
            ax.plot([1000 * prim["routed"] / n], [1000 * prim["misroutes"] / n], "o", color=_colour(a), markersize=6,
                    markeredgecolor=fs.SURFACE, zorder=4)
        t = a.get("tuned_review") or {}
        if t:
            ax.plot([1000 * t["routed"] / n], [1000 * t["misroutes"] / n], "D", color=fs.SURFACE, markersize=5.5,
                    markeredgecolor=_colour(a), markeredgewidth=1.4, zorder=4)
    ax.set_xscale("symlog", linthresh=10)
    ticks = [0, 5, 10, 20, 50, 100, 200, 500, 1000]
    ax.set_xticks(ticks, [str(t) for t in ticks])
    ax.set_xlim(0, 1000)
    ax.set_ylim(bottom=0)
    fs.value_axis(ax, "y")
    ax.xaxis.grid(True)
    fs.axis_labels(ax, "Documents sent to a person per 1,000 (symlog scale)",
                   "Wrong class sent on unattended per 1,000")
    best = min(arms, key=lambda a: (a["decision_metrics"]["aurc"] if a["decision_metrics"]["aurc"] is not None else 9,
                                    _name(a)))
    title = _fit(f"{_name(best)} ranks its errors best: AURC {best['decision_metrics']['aurc']:.4f}",
                 "Misroutes against reviews as the confidence cutoff moves")
    _heading(fig, ax, report, title, "One cutoff for every class, swept · dot: staging cutoffs · diamond: tuned, "
             "out of fold · lower left is better")
    fs.legend_below(fig, ax, min(len(arms), 4))
    return f.svg(fig)


def _reliability(f: fs.Fig, report: Mapping[str, Any]) -> str | None:
    arms = [a for a in _suite_arms(report) if a["decision_metrics"].get("reliability")]
    if len(arms) < 2:
        return None
    ncol = 2
    nrow = (len(arms) + 1) // ncol
    fig, axes = f.plt.subplots(nrow, ncol, figsize=(fs.WIDTH, 2.5 * nrow + 0.6), sharex=True, sharey=True)
    flat_axes = list(getattr(axes, "flat", [axes]))
    for ax, a in zip(flat_axes, arms):
        bins = a["decision_metrics"]["reliability"]
        ax.plot([0, 1], [0, 1], color=fs.NEUTRAL, linewidth=1, linestyle=(0, (3, 2)))
        biggest = max(b["n"] for b in bins)
        for b in bins:
            ax.plot([b["confidence"]], [b["accuracy"]], "o", color=_colour(a), markeredgecolor=fs.SURFACE,
                    markersize=3.5 + 7 * (b["n"] / biggest) ** 0.5)
        ece = (a.get("calibration") or {}).get("ece")
        ax.set_title(f"{_name(a)} · ECE {ece:.3f}" if ece is not None else _name(a), fontsize=fs.SIZE["label"],
                     color=fs.INK_2, loc="left")
        ax.set_xlim(0, 1.02)
        ax.set_ylim(0, 1.02)
        ax.grid(True)
        ax.set_axisbelow(True)
    for ax in flat_axes[len(arms):]:
        ax.set_visible(False)
    fs.axis_labels(flat_axes[(nrow - 1) * ncol], "Stated confidence", "Class accuracy")
    with_ece = [a for a in arms if (a.get("calibration") or {}).get("ece") is not None]
    if with_ece:
        best = min(with_ece, key=lambda a: (a["calibration"]["ece"], _name(a)))
        title = _fit(f"{_name(best)}'s confidence matches its accuracy best: ECE {best['calibration']['ece']:.3f}",
                     "Stated confidence against class accuracy per arm")
    else:
        title = "Stated confidence against class accuracy per arm"
    _heading(fig, flat_axes[0], report, title, "Ten equal confidence bins · dot area: documents in the bin · "
             "dashed: perfect calibration", panels=True)
    return f.svg(fig)


def _review_views(f: fs.Fig, report: Mapping[str, Any]) -> str | None:
    """Reviews and misroutes per 1,000 at the staging cutoffs and at each arm's tuned cutoffs."""
    arms = [a for a in _suite_arms(report) if a.get("tuned_review") and (a.get("review") or {}).get("primary")]
    if len(arms) < 2:
        return None
    n = int(report.get("n") or 0) or 1
    fig, axes = f.plt.subplots(1, 2, figsize=(fs.WIDTH, 0.42 * len(arms) + 1.8), sharey=True)
    y = list(range(len(arms)))[::-1]
    for ax, key, label in ((axes[0], "routed", "Sent to a person per 1,000"),
                           (axes[1], "misroutes", "Wrong class sent on per 1,000")):
        for yi, a in zip(y, arms):
            s_v = 1000 * a["review"]["primary"][key] / n
            t_v = 1000 * a["tuned_review"][key] / n
            ax.plot([s_v, t_v], [yi, yi], color=fs.GRID, linewidth=2.2, zorder=1)
            ax.plot([s_v], [yi], "o", color=fs.NEUTRAL, markersize=6, zorder=2,
                    label="Staging cutoffs" if yi == y[0] else None)
            ax.plot([t_v], [yi], "D", color=_colour(a), markersize=5.5, zorder=3)
            ax.annotate(f"{s_v:,.0f} → {t_v:,.0f}", (max(s_v, t_v), yi), xytext=(4, 8), textcoords="offset points",
                        ha="right", va="bottom", fontsize=fs.SIZE["annotation"], color=fs.INK_2)
        ax.set_title(label, fontsize=fs.SIZE["label"], color=fs.INK_2, loc="left")
        ax.set_xscale("symlog", linthresh=10)
        ticks = [0, 10, 100, 1000] if key == "routed" else [0, 5, 10, 20]
        ax.set_xticks(ticks, [str(t) for t in ticks])
        ax.set_xlim(-0.5, 1000 if key == "routed" else 30)
        ax.set_ylim(-0.5, len(arms) - 0.35)
        fs.value_axis(ax, "x")
    axes[0].set_yticks(y, [_name(a) for a in arms])
    fs.axis_labels(axes[0], "Documents (symlog scale)")
    moved = max(arms, key=lambda a: (a["review"]["primary"]["routed"] - a["tuned_review"]["routed"], _name(a)))
    p, t = moved["review"]["primary"], moved["tuned_review"]
    title = _fit(f"Tuned cutoffs take {_name(moved)} from {p['routed']} to {t['routed']} reviews and "
                 f"{p['misroutes']} to {t['misroutes']} misroutes",
                 f"Tuned cutoffs: {_name(moved)} {p['routed']} → {t['routed']} reviews, "
                 f"{p['misroutes']} → {t['misroutes']} misroutes")
    _heading(fig, axes[0], report, title, f"Same {report.get('n')} documents · tuned: each arm's own per-class "
             "cutoffs, 95% target, 5-fold out of fold", panels=True)
    axes[0].plot([], [], "D", color=fs.SURFACE, markeredgecolor=fs.INK_2, markersize=5.5,
                 label="Tuned cutoffs, out of fold (arm colour)")
    fs.legend_below(fig, axes[0], 2)
    return f.svg(fig)


def _routing_overlap(f: fs.Fig, report: Mapping[str, Any]) -> str | None:
    """Documents the row arm sends to a person that the column arm sends on (staging cutoffs)."""
    overlap = (report.get("routing_overlap") or {}).get("primary") or {}
    arms = _suite_arms(report)
    if len(arms) < 2 or not overlap:
        return None
    ids = [a["run_id"] for a in arms]
    only = {}
    for o in overlap.values():
        only[(o["a"], o["b"])] = o["only_a"]
        only[(o["b"], o["a"])] = o["only_b"]
    values = [[None if r == c else only.get((r, c)) for c in ids] for r in ids]
    top = max(((v, r, c) for (r, c), v in only.items()), key=lambda t: (t[0], t[1], t[2]))
    by = {a["run_id"]: a for a in arms}
    title = _fit(f"{_name(by[top[1]])} sends {top[0]:,} documents to a person that {_name(by[top[2]])} sends on",
                 "Documents one arm sends to a person and the other sends on")
    return _heat(f, report, [_name(a) for a in arms], [_name(a) for a in arms], values, fmt=",.0f",
                 colour=fs.WARNING, title=title, sub="Row arm sends to a person, column arm sends on unattended · "
                 "staging cutoffs", xlabel="Sends the document on unattended", light_text=False)


def _context(f: fs.Fig, report: Mapping[str, Any],
             reach: Mapping[str, Sequence[tuple[int, int | None, bool]]]) -> str | None:
    """Prompt tokens against document length per arm; documents refused as over the context marked."""
    arms = [a for a in report["arms"] if reach.get(a["run_id"])]
    if len(arms) < 2:
        return None
    fig, ax = f.plt.subplots(figsize=(fs.WIDTH, 3.6))
    marks = _MARKS
    seen: dict[str, int] = {}
    top = max(t for a in arms for _, t, _ in reach[a["run_id"]] if t) or 1
    for a in sorted(arms, key=lambda a: (_system(a), a["run_id"])):
        sysk = _system(a)
        m = marks[min(seen.get(sysk, 0), len(marks) - 1)]
        seen[sysk] = seen.get(sysk, 0) + 1
        pts = [(c, t) for c, t, refused in reach[a["run_id"]] if t and not refused]
        ax.scatter([c for c, _ in pts], [t for _, t in pts], s=7, marker=m, color=_colour(a), alpha=0.45,
                   linewidths=0, label=_name(a), rasterized=False)
        for c, _, refused in reach[a["run_id"]]:
            if refused:
                ax.scatter([c], [top * 1.25], s=46, marker="X", color=fs.CRITICAL, zorder=4)
                ax.annotate(f"{_name(a)} refused this {c:,}-character document", (c, top * 1.25), xytext=(-6, 0),
                            textcoords="offset points", ha="right", va="center", fontsize=fs.SIZE["annotation"],
                            color=fs.CRITICAL)
    ax.set_xscale("log")
    ax.set_yscale("log")
    from matplotlib.ticker import FuncFormatter, NullFormatter

    plain = FuncFormatter(lambda v, _: f"{v / 1000:,.0f}k" if v >= 1000 else f"{v:,.0f}")
    for axis in (ax.xaxis, ax.yaxis):
        axis.set_major_formatter(plain)
        axis.set_minor_formatter(NullFormatter())  # a range under a decade would label minor ticks, small
    ax.grid(True)
    ax.set_axisbelow(True)
    fs.axis_labels(ax, "Document length (characters, log scale)", "Prompt tokens billed (log scale)")
    refusals = [(a, d) for a in arms for d in ((a.get("context_reach") or {}).get("refused") or [])]
    if refusals:
        a, d = refusals[0]
        longest = ((a.get("context_reach") or {}).get("longest_read") or {})
        title = _fit(f"{_name(a)} refused {len(refusals)} document{'s' if len(refusals) != 1 else ''} over its "
                     f"context but read {longest.get('prompt_tokens') or 0:,} tokens elsewhere",
                     f"{_name(a)} refused {len(refusals)} document over its context window")
    else:
        title = "Every arm read every document whole"
    _heading(fig, ax, report, title, "One point per document and arm · whole-document reads, no truncation · "
             "X: refused as over the model's context")
    fs.legend_below(fig, ax, min(len(arms), 4), markerscale=2.5)
    return f.svg(fig)


# ---------------------------------------------------------------- projection to a large mailroom
# A straight-line projection of the 1,000-document results: every per-document rate (billed API
# cost, documents sent to a person, review hours, misroutes) is assumed to hold at any volume, with the
# sample's document-length and class mix. Nothing here is measured at scale.

#: Illustrative monthly volume of a large corporate mailroom, and the band drawn around it.
SCALE_DOCS_PER_MONTH = 25_000_000
SCALE_BAND = (10_000_000, 50_000_000)
_VOLUMES = [10 ** (4 + i / 20) for i in range(81)]  # 10k to 100M documents a month


def _compact(v: float, unit: str = "") -> str:
    for size, suffix in ((1e9, "B"), (1e6, "M"), (1e3, "k")):
        if abs(v) >= size:
            x = v / size
            return f"{unit}{x:,.0f}{suffix}" if x >= 10 or x == int(x) else f"{unit}{x:,.1f}{suffix}"
    return f"{unit}{v:,.0f}" if v >= 1 or v == 0 else f"{unit}{v:,.2f}"


def _scale_axis(ax: Any, axis: str = "x") -> None:
    from matplotlib.ticker import FuncFormatter, NullFormatter

    target = ax.xaxis if axis == "x" else ax.yaxis
    target.set_major_formatter(FuncFormatter(lambda v, _: _compact(v)))
    target.set_minor_formatter(NullFormatter())


def _projection_arms(report: Mapping[str, Any]) -> list[Mapping[str, Any]] | None:
    """The arms with a billed line in the staging break-even view, or None when cost is not comparable."""
    be = report.get("break_even") or {}
    lines = (be.get("primary") or {}).get("lines") or {}
    if not be.get("comparable") or len(lines) < 2:
        return None
    arms = [a for a in _suite_arms(report) if a["run_id"] in lines]
    return sorted(arms, key=lambda a: (_system(a), a["run_id"])) if len(arms) >= 2 else None


def _dashes(arms: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    seen: dict[str, int] = {}
    out = {}
    for a in arms:
        sysk = _system(a)
        out[a["run_id"]] = _LINE_STYLES[min(seen.get(sysk, 0), len(_LINE_STYLES) - 1)]
        seen[sysk] = seen.get(sysk, 0) + 1
    return out


def _values_at(ax: Any, values: Sequence[tuple[Mapping[str, Any], float]], unit: str) -> None:
    """Each arm's value at the illustrative volume, in the right margin of a log-y axis, pushed apart so none
    overlap."""
    import math

    lo, hi = (math.log10(v) for v in ax.get_ylim())
    gap = (hi - lo) * 0.11
    placed: list[float] = []
    for a, v in sorted(values, key=lambda t: t[1]):
        y = math.log10(max(v, 10 ** lo))
        if placed and y - placed[-1] < gap:
            y = placed[-1] + gap
        placed.append(y)
        ax.annotate(f"{_name(a)} {_compact(v, unit)}", (1.0, 10 ** y), xycoords=("axes fraction", "data"),
                    xytext=(6, 0), textcoords="offset points", ha="left", va="center", fontsize=fs.SIZE["tick"],
                    color=_colour(a), annotation_clip=False)


def _scale_projection(f: fs.Fig, report: Mapping[str, Any]) -> str | None:
    """API bill and review hours a month against monthly volume (log-log, staging cutoffs; hours with a
    95% Wilson band on the routed rate), and misroutes a month at ``SCALE_DOCS_PER_MONTH`` with intervals."""
    arms = _projection_arms(report)
    if not arms:
        return None
    lines = report["break_even"]["primary"]["lines"]
    dash = _dashes(arms)
    v_scale = SCALE_DOCS_PER_MONTH
    fig = f.plt.figure(figsize=(fs.WIDTH, 6.6))
    grid = fig.add_gridspec(3, 1, height_ratios=[1, 1, 0.8], hspace=0.62)
    ax_api = fig.add_subplot(grid[0])
    ax_hours = fig.add_subplot(grid[1], sharex=ax_api)
    ax_mis = fig.add_subplot(grid[2])

    def hours_per_doc(a: Mapping[str, Any]) -> float:
        return float(((a.get("review") or {}).get("primary") or {}).get("review_hours_per_1k_docs") or 0) / 1000

    for ax, per_doc, label in ((ax_api, lambda a: lines[a["run_id"]]["api_per_1k"] / 1000, "API bill (USD a month)"),
                               (ax_hours, hours_per_doc, "Review hours a month (assumed minutes per review)")):
        ax.axvspan(*SCALE_BAND, color=fs.GRID, alpha=0.6, linewidth=0, zorder=0)
        for a in arms:
            rate = per_doc(a)
            ax.plot(_VOLUMES, [rate * v for v in _VOLUMES], color=_colour(a), linestyle=dash[a["run_id"]],
                    linewidth=1.6, label=_name(a) if ax is ax_api else None, zorder=3)
            m = a["decision_metrics"].get("review_rate") if ax is ax_hours else None
            if m and m.get("value"):  # hours scale with the documents routed: band from the routed-rate interval
                ax.fill_between(_VOLUMES, [rate * m["lo"] / m["value"] * v for v in _VOLUMES],
                                [rate * m["hi"] / m["value"] * v for v in _VOLUMES], color=_colour(a), alpha=0.12,
                                linewidth=0, zorder=2)
        ax.set_xscale("log")
        ax.set_yscale("log")
        ax.set_xlim(_VOLUMES[0], _VOLUMES[-1])
        _scale_axis(ax, "x")
        _scale_axis(ax, "y")
        ax.grid(True, which="major")
        ax.set_axisbelow(True)
        ax.set_title(label, fontsize=fs.SIZE["label"], color=fs.INK_2, loc="left")
        _values_at(ax, [(a, per_doc(a) * v_scale) for a in arms], "$" if ax is ax_api else "")
    ax_api.yaxis.set_major_formatter(lambda v, _: _compact(v, "$"))
    ax_api.annotate(f"10–50M a month · values at right: {_compact(v_scale)}", (SCALE_BAND[0], 0.04),
                    xycoords=("data", "axes fraction"), xytext=(-4, 0), textcoords="offset points", ha="right",
                    va="bottom", fontsize=fs.SIZE["tick"], color=fs.INK_2)
    fs.axis_labels(ax_hours, "Documents a month (log scale)")
    # misroutes at the illustrative volume: one dot and interval per arm
    y = list(range(len(arms)))[::-1]
    for yi, a in zip(y, arms):
        m = a["decision_metrics"]["misroute_rate"]
        if m.get("value") is None:
            continue
        ax_mis.plot([m["lo"] * v_scale, m["hi"] * v_scale], [yi, yi], color=_colour(a), linewidth=2,
                    solid_capstyle="round")
        ax_mis.plot([m["value"] * v_scale], [yi], "o", color=_colour(a), markersize=5, markeredgecolor=fs.SURFACE)
        ax_mis.annotate(f"{_compact(m['value'] * v_scale)} ({m['k']} in {m['n']:,})", (m["hi"] * v_scale, yi),
                        xytext=(6, 0), textcoords="offset points", ha="left", va="center",
                        fontsize=fs.SIZE["tick"], color=fs.INK_2)
    ax_mis.set_yticks(y, [_name(a) for a in arms])
    ax_mis.set_xscale("symlog", linthresh=1000)
    top = max(a["decision_metrics"]["misroute_rate"]["hi"] or 0 for a in arms) * v_scale
    ax_mis.set_xlim(0, top * 4)
    ax_mis.set_xticks([t for t in (0, 1e3, 1e4, 1e5, 1e6, 1e7) if t <= top * 4])
    _scale_axis(ax_mis, "x")
    ax_mis.set_ylim(-0.6, len(arms) - 0.4)
    fs.value_axis(ax_mis, "x")
    ax_mis.set_title(f"Wrong class sent on unattended a month at {_compact(v_scale)} documents (95% Wilson)",
                     fontsize=fs.SIZE["label"], color=fs.INK_2, loc="left")
    fs.axis_labels(ax_mis, "Documents a month (symlog scale)")
    api = min(arms, key=lambda a: (lines[a["run_id"]]["api_per_1k"], _name(a)))
    few = min(arms, key=lambda a: (hours_per_doc(a), _name(a)))
    at = f"At {_compact(v_scale)} a month"
    title = (f"{at}: {_name(api)} has the lowest API bill and the fewest review hours" if api is few
             else f"{at}: {_name(api)} has the lowest API bill, {_name(few)} fewest reviews")
    title = _fit(title, "API bill, review hours and misroutes a month as volume grows")
    _heading(fig, ax_api, report, title, "Straight-line projection of 1,000 documents · staging cutoffs · same "
             "length mix assumed · billed basis", panels=True)
    fs.legend_below(fig, ax_mis, min(len(arms), 4), handles=ax_api.get_legend_handles_labels()[0])
    return f.svg(fig)


def _scale_total(f: fs.Fig, report: Mapping[str, Any]) -> str | None:
    """Monthly total (billed API + reviews × an assumed review cost) at ``SCALE_DOCS_PER_MONTH``, against the
    review cost (log-log), at the staging cutoffs and at each arm's tuned cutoffs."""
    arms = _projection_arms(report)
    be = report.get("break_even") or {}
    if not arms or not (be.get("tuned") or {}).get("lines"):
        return None
    dash = _dashes(arms)
    v_scale = SCALE_DOCS_PER_MONTH
    costs = [10 ** (-2 + i / 25) for i in range(76)]  # $0.01 to $10 a review
    fig, axes = f.plt.subplots(1, 2, figsize=(fs.WIDTH, 3.2), sharey=True)

    def total(view: str, run_id: str, c: float) -> float:
        line = be[view]["lines"][run_id]
        return v_scale / 1000 * (line["api_per_1k"] + line["reviews_per_1k"] * c)

    for ax, view, label in ((axes[0], "primary", "Staging cutoffs"),
                            (axes[1], "tuned", "Each arm's tuned cutoffs, out of fold")):
        ax.axvline(1.0, color=fs.NEUTRAL, linewidth=0.9, linestyle=(0, (2, 2)), zorder=1)
        for a in arms:
            if a["run_id"] not in be[view]["lines"]:
                continue
            ax.plot(costs, [total(view, a["run_id"], c) for c in costs], color=_colour(a),
                    linestyle=dash[a["run_id"]], linewidth=1.6, label=_name(a) if view == "primary" else None,
                    zorder=3)
        ax.set_xscale("log")
        ax.set_yscale("log")
        ax.set_xlim(costs[0], costs[-1])
        ax.set_xticks([0.01, 0.1, 1, 10])
        ax.xaxis.set_major_formatter(lambda v, _: f"${v:g}")
        from matplotlib.ticker import NullFormatter

        ax.xaxis.set_minor_formatter(NullFormatter())
        ax.yaxis.set_major_formatter(lambda v, _: _compact(v, "$"))
        ax.yaxis.set_minor_formatter(NullFormatter())
        ax.grid(True, which="major")
        ax.set_axisbelow(True)
        ax.set_title(label, fontsize=fs.SIZE["label"], color=fs.INK_2, loc="left")
    fs.axis_labels(axes[0], "Cost of one human review (USD, assumed, log scale)",
                   f"Total a month at {_compact(v_scale)} documents")
    best = min(arms, key=lambda a: (total("primary", a["run_id"], 1.0), _name(a)))
    # two dollar signs in one text would start matplotlib mathtext: escape them
    usd = "\\$"
    best_total = _compact(total("primary", best["run_id"], 1.0), usd)
    title = _fit(f"{_compact(v_scale)} documents a month at {usd}1 a review: {_name(best)} totals {best_total}, "
                 "the lowest",
                 f"Monthly total at {_compact(v_scale)} documents against the cost of one review")
    _heading(fig, axes[0], report, title, "Straight-line projection of 1,000 documents · billed API + reviews × "
             "review cost · misroutes not priced", panels=True)
    fs.legend_below(fig, axes[0], min(len(arms), 4))
    return f.svg(fig)


def build(report: Mapping[str, Any], latencies: Mapping[str, Sequence[float]] | None = None,
          prompt_tokens: Mapping[str, Sequence[float]] | None = None,
          reach: Mapping[str, Sequence[tuple[int, int | None, bool]]] | None = None) -> dict[str, str]:
    """``{figure name: svg}`` for a ``sorter_arms`` comparison report."""
    labels = arm_labels(report["arms"])
    out: dict[str, str | None] = {}
    with fs.Fig(str(report.get("experiment_key") or report["reference"])) as f:
        out["runtime"] = _runtime(f, report, labels)
        out["latency"] = _latency(f, report, labels, latencies or {})
        out["quality"] = _quality(f, report, labels)
        out["routing"] = _routing(f, report, labels)
        out["cost-quality"] = _cost_quality(f, report, labels)
        out["pricing"] = _pricing(f, report, labels, prompt_tokens or {})
        out["break-even"] = _break_even(f, report, labels, "primary")
        out["break-even-tuned"] = _break_even(f, report, labels, "tuned")
        out["accuracy"] = _accuracy(f, report)
        out["class-f1"] = _class_f1(f, report)
        out["subclass"] = _subclass(f, report)
        out["confusion"] = _confusion(f, report)
        out["risk-coverage"] = _risk_coverage(f, report)
        out["reliability"] = _reliability(f, report)
        out["review-views"] = _review_views(f, report)
        out["routing-overlap"] = _routing_overlap(f, report)
        out["context-reach"] = _context(f, report, reach or {})
        out["scale-projection"] = _scale_projection(f, report)
        out["scale-total"] = _scale_total(f, report)
    return {k: v for k, v in out.items() if v}
