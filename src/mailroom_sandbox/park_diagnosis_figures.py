"""Figures for the park root-cause diagnosis (``park_diagnosis.summarize``).

Three figures, one question each:

- ``roots``: why each class's documents were parked or misarchived. Avoidable parks are amber,
  needed parks green or grey, misarchives red.
- ``requests``: how precise the judge's field requests are. Of the fields it named on those documents,
  how many the labels score below 0.9, at or above it, or not at all.
- ``missed``: the fields that most often scored below 0.9 on those documents, and how often the judge
  named them.

Pure functions of the summary; deterministic SVG through ``figure_style.Fig``.
"""
from __future__ import annotations

import csv
import io
from typing import Any, Mapping, Sequence

from mailroom_sandbox.figure_style import (
    CRITICAL, GOOD, INK, NEUTRAL, WARNING, Fig, axis_labels, heading, humanize, legend_below, value_axis,
)

#: Root-cause segments in stacking order: (codes, legend label, colour, hatch).
SEGMENTS = (
    (("P5",), "Avoidable: judge false alarm", WARNING, None),
    (("P2", "P6"), "Avoidable: other cause", WARNING, "///"),
    (("P3",), "Needed: judge named the error", GOOD, None),
    (("P4",), "Needed: judge named other fields", GOOD, "///"),
    (("P1", "P7", "P0"), "Needed or unscored: other cause", NEUTRAL, None),
    (("M2", "M3"), "Misarchived: label artifact", CRITICAL, "///"),
    (("M1", "M4"), "Misarchived: error the judge passed", CRITICAL, None),
)
REQUEST_PARTS = (
    ("asked_true", "Judge right: field is wrong", GOOD),
    ("asked_false", "Judge wrong: field is right", WARNING),
    ("asked_unscored", "No label scores the field", NEUTRAL),
)


def _class_rows(summary: Mapping[str, Any]) -> list[str]:
    by_class = summary["by_class"]
    return sorted(by_class, key=lambda c: (-sum(by_class[c].values()), c))


def roots_title(summary: Mapping[str, Any]) -> str:
    false_alarms = summary["by_root"].get("P5", 0)
    return (f"{summary['avoidable_parks']} of {summary['parks']} parks were avoidable, "
            f"{false_alarms} of them judge false alarms")


def requests_title(summary: Mapping[str, Any]) -> str:
    parts = {k: sum(v.get(k, 0) for v in summary["judge_requests"].values()) for k, *_ in REQUEST_PARTS}
    named = sum(parts.values())
    return f"Only {parts['asked_true']} of {named} fields the judge named were wrong by the labels"


def missed_rows(summary: Mapping[str, Any], top: int = 12) -> list[dict[str, Any]]:
    rows = [r for r in summary["fields"] if r.get("asked_true", 0) + r.get("missed", 0)]
    rows.sort(key=lambda r: (-(r.get("asked_true", 0) + r.get("missed", 0)), r["class"], r["field"]))
    return rows[:top]


def missed_title(summary: Mapping[str, Any]) -> str:
    rows = [r for r in summary["fields"] if r.get("asked_true", 0) + r.get("missed", 0)]
    named = sum(r.get("asked_true", 0) for r in rows)
    total = named + sum(r.get("missed", 0) for r in rows)
    worst = max(rows, key=lambda r: (r.get("missed", 0), r["field"]), default=None)
    tail = f"; it misses {humanize(worst['field']).lower()} most" if worst else ""
    return f"The judge named {named} of {total} fields below 0.9{tail}"


def roots_svg(summary: Mapping[str, Any], *, source: str) -> str:
    classes = _class_rows(summary)
    with Fig("park-diagnosis-roots") as f:
        fig, ax = f.plt.subplots(figsize=(6.4, 0.5 * len(classes) + 2.0))
        labels = [humanize(c) for c in classes][::-1]
        left = [0.0] * len(classes)
        for codes, name, colour, hatch in SEGMENTS:
            values = [float(sum(summary["by_class"][c].get(k, 0) for k in codes)) for c in classes][::-1]
            ax.barh(labels, values, left=left, color=colour, hatch=hatch, edgecolor="white", linewidth=0.6,
                    label=name, height=0.62)
            for i, v in enumerate(values):
                if v >= 3:
                    ax.text(left[i] + v / 2, i, f"{int(v)}", ha="center", va="center", fontsize=8, color=INK)
            left = [lft + v for lft, v in zip(left, values)]
        ax.set_xlim(0, max(left + [1.0]) * 1.08)
        value_axis(ax, "x")
        axis_labels(ax, x="Parked or misarchived documents")
        legend_below(fig, ax, ncol=2)
        heading(fig, ax, roots_title(summary),
                f"Root cause per parked or misarchived document, by labelled class; n = {summary['documents']}",
                source)
        return f.svg(fig)


def requests_svg(summary: Mapping[str, Any], *, source: str) -> str:
    classes = [c for c in _class_rows(summary) if sum(summary["judge_requests"].get(c, {}).values())]
    with Fig("park-diagnosis-requests") as f:
        fig, ax = f.plt.subplots(figsize=(6.4, 0.5 * max(len(classes), 1) + 1.8))
        labels = [humanize(c) for c in classes][::-1]
        left = [0.0] * len(classes)
        for key, name, colour in REQUEST_PARTS:
            values = [float(summary["judge_requests"][c].get(key, 0)) for c in classes][::-1]
            ax.barh(labels, values, left=left, color=colour, edgecolor="white", linewidth=0.6, label=name,
                    height=0.62)
            for i, v in enumerate(values):
                if v >= 4:
                    ax.text(left[i] + v / 2, i, f"{int(v)}", ha="center", va="center", fontsize=8, color=INK)
            left = [lft + v for lft, v in zip(left, values)]
        ax.set_xlim(0, max(left + [1.0]) * 1.08)
        value_axis(ax, "x")
        axis_labels(ax, x="Fields the judge named (findings and flags)")
        legend_below(fig, ax, ncol=2)
        heading(fig, ax, requests_title(summary),
                "Each field the judge named on a parked or misarchived document, graded against its label",
                source)
        return f.svg(fig)


def missed_svg(summary: Mapping[str, Any], *, source: str) -> str:
    rows = missed_rows(summary)
    with Fig("park-diagnosis-missed") as f:
        fig, ax = f.plt.subplots(figsize=(6.4, 0.32 * max(len(rows), 1) + 1.8))
        labels = [f"{humanize(r['field'])} ({humanize(r['class']).lower()})" for r in rows][::-1]
        named = [float(r.get("asked_true", 0)) for r in rows][::-1]
        missed = [float(r.get("missed", 0)) for r in rows][::-1]
        ax.barh(labels, named, color=GOOD, edgecolor="white", linewidth=0.6, label="Named by the judge", height=0.62)
        ax.barh(labels, missed, left=named, color=CRITICAL, edgecolor="white", linewidth=0.6,
                label="Not named by the judge", height=0.62)
        ax.set_xlim(0, max([a + b for a, b in zip(named, missed)] + [1.0]) * 1.08)
        value_axis(ax, "x")
        axis_labels(ax, x="Parked or misarchived documents with the field below 0.9")
        legend_below(fig, ax, ncol=2)
        heading(fig, ax, missed_title(summary),
                "Fields most often below 0.9 on parked or misarchived documents, and whether the judge named them",
                source)
        return f.svg(fig)


def figure_data_csv(summary: Mapping[str, Any]) -> str:
    """One row per (class, field): named true, false, unscored, and missed counts."""
    out = io.StringIO()
    writer = csv.DictWriter(out, fieldnames=["class", "field", "asked_true", "asked_false", "asked_unscored", "missed"],
                            lineterminator="\n")
    writer.writeheader()
    for r in summary["fields"]:
        writer.writerow({k: r.get(k, 0) for k in writer.fieldnames} | {"class": r["class"], "field": r["field"]})
    return out.getvalue()


def build(summary: Mapping[str, Any], *, source: str) -> dict[str, str]:
    """``{file suffix: content}``: the three SVGs and the per-field CSV."""
    return {"roots.svg": roots_svg(summary, source=source), "requests.svg": requests_svg(summary, source=source),
            "missed.svg": missed_svg(summary, source=source), "figure-data.csv": figure_data_csv(summary)}


def pooled(summaries: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    """Several runs' summaries added together (the same documents in several arms count once per arm)."""
    from collections import Counter, defaultdict

    out: dict[str, Any] = {"documents": 0, "parks": 0, "misarchives": 0, "avoidable_parks": 0}
    by_root: Counter = Counter()
    by_class: dict[str, Counter] = defaultdict(Counter)
    requests: dict[str, Counter] = defaultdict(Counter)
    fields: dict[tuple[str, str], Counter] = defaultdict(Counter)
    for s in summaries:
        for k in ("documents", "parks", "misarchives", "avoidable_parks"):
            out[k] += s[k]
        by_root.update(s["by_root"])
        for c, v in s["by_class"].items():
            by_class[c].update(v)
        for c, v in s["judge_requests"].items():
            requests[c].update(v)
        for r in s["fields"]:
            fields[(r["class"], r["field"])].update({k: v for k, v in r.items() if k not in ("class", "field")})
    out["by_root"] = dict(sorted(by_root.items()))
    out["by_class"] = {c: dict(sorted(v.items())) for c, v in sorted(by_class.items())}
    out["judge_requests"] = {c: dict(v) for c, v in sorted(requests.items())}
    out["fields"] = [{"class": c, "field": f, **dict(v)} for (c, f), v in
                     sorted(fields.items(), key=lambda kv: (-sum(kv[1].values()), kv[0]))]
    return out
