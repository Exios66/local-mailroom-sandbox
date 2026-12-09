"""Paired review-load figures for pipeline arms (HF-061 field-level review, archive floors).

Built from ``scripts/review_hours.py --figures``: one summary per arm on the same documents. Three
figures answer the readout's questions:

- ``outcomes``: where each arm sent the documents (archived correct, misarchived, field check,
  full review), so a cut in review load is read next to the misarchives it costs.
- ``hours``: estimated review hours per 100 documents at the minutes model's x1, with the x0.5 to
  x2 range (an assumed model, so the range is the claim).
- ``flags``: of the fields that scored below 0.9 on field-checked documents, how many the judge
  flagged, missed although they were on its field list, or was never asked about.

Pure functions of the summaries; deterministic SVG through ``figure_style.Fig``.
"""
from __future__ import annotations

import csv
import io
from typing import Any, Mapping, Sequence

from mailroom_sandbox.figure_style import (
    CRITICAL, GOOD, INK, LLM, NEUTRAL, WARNING, Fig, axis_labels, heading, legend_below, value_axis,
)

#: Outcome segments in stacking order: (summary key, legend label, colour, hatch).
OUTCOMES = (
    ("archived_correct", "Archived, correct", GOOD, None),
    ("misarchived", "Misarchived", CRITICAL, None),
    ("field_checks", "Field check", WARNING, "///"),
    ("document_reviews", "Full review", WARNING, None),
)
FLAG_PARTS = (
    ("flagged", "Flagged by the judge", GOOD),
    ("missed_requested", "Missed, on the judge's list", CRITICAL),
    ("missed_unrequested", "Missed, not on the judge's list", NEUTRAL),
)


def _n(arm: Mapping[str, Any]) -> int:
    return int(arm["documents"])


def outcomes_title(arms: Sequence[Mapping[str, Any]]) -> str:
    ref = arms[0]
    best = min(arms[1:] or arms, key=lambda a: (a["misarchived"], a["document_reviews"] + a["field_checks"]))
    if best["misarchived"] < ref["misarchived"]:
        return f"{best['label']} cut misarchives from {ref['misarchived']} to {best['misarchived']} of {_n(ref)}"
    return f"No arm misarchived fewer documents than {ref['label']} ({ref['misarchived']} of {_n(ref)})"


def hours_title(arms: Sequence[Mapping[str, Any]]) -> str:
    ref = arms[0]
    base = ref["hours_per_100"]["1"]
    best = min(arms[1:] or arms, key=lambda a: a["hours_per_100"]["1"])
    if base and best["hours_per_100"]["1"] < base:
        pct = round(100 * (base - best["hours_per_100"]["1"]) / base)
        return f"{best['label']} needs an estimated {pct}% fewer review hours than {ref['label']}"
    return f"No arm needs fewer estimated review hours than {ref['label']}"


def flags_title(arms: Sequence[Mapping[str, Any]]) -> str:
    hit = sum(a["flags"]["flagged"] for a in arms)
    total = sum(sum(a["flags"][k] for k, _, _ in FLAG_PARTS) for a in arms)
    return f"The judge flagged {hit} of {total} fields that scored below 0.9 in field checks"


def outcomes_svg(arms: Sequence[Mapping[str, Any]], *, source: str) -> str:
    with Fig("review-hours-outcomes") as f:
        fig, ax = f.plt.subplots(figsize=(6.4, 0.55 * len(arms) + 1.6))
        labels = [a["label"] for a in arms][::-1]
        rows = list(arms)[::-1]
        left = [0.0] * len(rows)
        for key, name, colour, hatch in OUTCOMES:
            values = [float(a[key]) for a in rows]
            ax.barh(labels, values, left=left, color=colour, hatch=hatch, edgecolor="white", linewidth=0.6,
                    label=name, height=0.62)
            for i, v in enumerate(values):
                if v >= 4:
                    ax.text(left[i] + v / 2, i, f"{int(v)}", ha="center", va="center", fontsize=8, color=INK)
            left = [lft + v for lft, v in zip(left, values)]
        for i, a in enumerate(rows):
            ax.text(left[i] + 0.8, i, f"n = {_n(a)}", va="center", fontsize=8, color=INK)
        ax.set_xlim(0, max(left) * 1.14)
        value_axis(ax, "x")
        axis_labels(ax, x="Documents")
        legend_below(fig, ax, ncol=4)
        heading(fig, ax, outcomes_title(arms),
                f"Routing of the same {_n(arms[0])} documents; misarchived: archived with a wrong class or score below 0.9",
                source)
        return f.svg(fig)


def hours_svg(arms: Sequence[Mapping[str, Any]], *, source: str) -> str:
    with Fig("review-hours-hours") as f:
        fig, ax = f.plt.subplots(figsize=(6.4, 0.5 * len(arms) + 1.4))
        rows = list(arms)[::-1]
        labels = [a["label"] for a in rows]
        mid = [a["hours_per_100"]["1"] for a in rows]
        low = [a["hours_per_100"]["0.5"] for a in rows]
        high = [a["hours_per_100"]["2"] for a in rows]
        colours = [NEUTRAL if a is arms[0] else LLM for a in rows]
        ax.barh(labels, mid, color=colours, height=0.55)
        ax.errorbar(mid, labels, xerr=[[m - lo for m, lo in zip(mid, low)], [hi - m for m, hi in zip(mid, high)]],
                    fmt="none", ecolor=INK, elinewidth=0.9, capsize=3)
        for i, (m, hi) in enumerate(zip(mid, high)):
            ax.text(hi + 0.6, i, f"{m:.1f} h", va="center", fontsize=8, color=INK)
        ax.set_xlim(0, max(high) * 1.18)
        value_axis(ax, "x")
        axis_labels(ax, x="Estimated review hours per 100 documents")
        heading(fig, ax, hours_title(arms),
                f"Assumed minutes model at x1; whiskers x0.5 to x2; same {_n(arms[0])} documents per arm",
                source)
        return f.svg(fig)


def flags_svg(arms: Sequence[Mapping[str, Any]], *, source: str) -> str:
    with Fig("review-hours-flags") as f:
        fig, ax = f.plt.subplots(figsize=(6.4, 0.55 * len(arms) + 1.6))
        rows = list(arms)[::-1]
        labels = [a["label"] for a in rows]
        left = [0.0] * len(rows)
        for key, name, colour in FLAG_PARTS:
            values = [float(a["flags"][key]) for a in rows]
            ax.barh(labels, values, left=left, color=colour, edgecolor="white", linewidth=0.6, label=name,
                    height=0.62)
            for i, v in enumerate(values):
                if v >= 5:
                    ax.text(left[i] + v / 2, i, f"{int(v)}", ha="center", va="center", fontsize=8, color=INK)
            left = [lft + v for lft, v in zip(left, values)]
        ax.set_xlim(0, max(left + [1.0]) * 1.08)
        value_axis(ax, "x")
        axis_labels(ax, x="Fields scoring below 0.9 on field-checked documents")
        legend_below(fig, ax, ncol=2)
        heading(fig, ax, flags_title(arms),
                "A field check reviews only the flagged fields; a missed field would be archived unreviewed",
                source)
        return f.svg(fig)


def figure_data_csv(arms: Sequence[Mapping[str, Any]]) -> str:
    """One row per arm: the counts and hours every figure draws."""
    out = io.StringIO()
    keys = ["label", "run", "documents", *(k for k, *_ in OUTCOMES), "hours_x0.5", "hours_x1", "hours_x2",
            *(f"fields_{k}" for k, *_ in FLAG_PARTS)]
    writer = csv.DictWriter(out, fieldnames=keys, lineterminator="\n")
    writer.writeheader()
    for a in arms:
        flags = a.get("flags") or {}
        writer.writerow({"label": a["label"], "run": a.get("run", ""), "documents": a["documents"],
                         **{k: a[k] for k, *_ in OUTCOMES},
                         **{f"hours_x{f}": a["hours_per_100"][f] for f in ("0.5", "1", "2")},
                         **{f"fields_{k}": flags.get(k, 0) for k, *_ in FLAG_PARTS}})
    return out.getvalue()


def build(arms: Sequence[Mapping[str, Any]], *, source: str) -> dict[str, str]:
    """``{file suffix: content}``: the three SVGs (flags only for arms with field checks) and the CSV."""
    out = {"outcomes.svg": outcomes_svg(arms, source=source), "hours.svg": hours_svg(arms, source=source),
           "figure-data.csv": figure_data_csv(arms)}
    flagged = [a for a in arms if a.get("flags") and sum(a["flags"].values())]
    if flagged:
        out["flags.svg"] = flags_svg(flagged, source=source)
    return out
