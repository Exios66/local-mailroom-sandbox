"""rb1-cmp1000 reviewer round: a decision model reviews another arm's answers in its production
reviewer role. The round acts as a quality gate (it catches wrong answers) and as a routing guard (it
clears reviews that were not needed).

The round covers each source arm's rows from the 1,000-document comparison:
- every wrong answer;
- every document the arm sent to a person at staging's cutoffs;
- a seeded control of answers that were right and sent on unattended, which measures how often the
  reviewer flags a right answer.

No model reviews itself. Jev-1.14 is the better-calibrated decision model (ECE 0.023, AUROC 0.998), so
it reviews Haiku 5.5, Qwen3.7-Flash, Luna and DeepSeek 4.1 Flash. Luna reviews Jev-1.14. An arm joins the
round once its full run is done.

Each reviewer runs its staging reviewer question set at staging's class-calibrated reviewer cutoffs:
Jev on 3.5.0 and Luna on reviewer v2, both from ``config/calibration/rb1-cmp1000.cutoffs.yaml``.
Every source row is replayed through the pipeline's own ``decide_review``, and the readout sorts each
row into one of three outcomes:
- **saved**: a wrong answer was caught or corrected, or an unneeded review was cleared;
- **unchanged**;
- **worse**: a new wrong answer went through unattended, or a right answer was sent to a person.

``prepare`` writes the id lists, exclusions and run configs. ``readout`` reads the finished reviewer
runs; it makes no model calls.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Mapping, Sequence

from mailroom_sandbox import sorter_cmp as cmp

KEY = "rb1-cmp1000-review"
CONTROL_N = 50
SMOKE_PER_RUN = 3
SEED = "rb1-cmp1000-review"


@dataclass(frozen=True)
class Reviewer:
    short: str
    model: str
    questions: str
    #: the source run whose staging cutoffs are this model's reviewer-role cutoffs
    cutoffs_from: str
    cost_cap_usd: float


REVIEWERS = {
    "jev": Reviewer("jev", "typesafe/jev-1.14", "reviewer_decisions_v3.5.0", "rb1-cmp1000-jev-1.14-v441", 3.00),
    "luna": Reviewer("luna", "openai/gpt-6-luna-decisions", "reviewer_decisions_v2", "rb1-cmp1000-luna-v441", 2.00),
}
#: source arm -> reviewer: never the same model
PAIRS = {"haiku": "jev", "qwen": "jev", "luna": "jev", "jev": "luna", "deepseek": "jev"}


def _finished(short: str, runs: Path) -> bool:
    return cmp.arm_state(_arm(short).run_id("full"), runs)["state"] == "done"
STRATA = ("error_unattended", "error_routed", "avoidable_review", "control")


def run_id(source: str, *, smoke: bool = False) -> str:
    return f"{KEY}{'-smoke' if smoke else ''}-{source}-by-{PAIRS[source]}"


def _arm(short: str) -> cmp.ArmDef:
    return next(a for a in cmp.ARMS if a.short == short)


def _rank(doc_id: str) -> str:
    return hashlib.sha256(f"{SEED}:{doc_id}".encode()).hexdigest()


def strata(rows: Sequence[Any], routed: set[str], *, control_n: int = CONTROL_N) -> dict[str, str]:
    """``{doc_id: stratum}`` for one source arm.

    A document with no answer (failed, or answered "unknown") goes to a person whatever the reviewer
    says, so it is left out. The control is the first ``control_n`` right answers sent on unattended,
    ordered by a seeded hash.
    """
    out: dict[str, str] = {}
    answered = [r for r in rows if not r.failed and r.pred_class and r.pred_class != "unknown"]
    for r in answered:
        if not r.class_ok:
            out[r.doc_id] = "error_routed" if r.doc_id in routed else "error_unattended"
        elif r.doc_id in routed:
            out[r.doc_id] = "avoidable_review"
    pool = sorted((r.doc_id for r in answered if r.class_ok and r.doc_id not in routed), key=_rank)
    for doc_id in pool[:control_n]:
        out[doc_id] = "control"
    return out


def smoke_pick(chosen: Mapping[str, str], chars: Mapping[str, int], per_run: int = SMOKE_PER_RUN) -> list[str]:
    """One document from each of the first ``per_run`` strata the arm has, the shortest of each."""
    picked = []
    for stratum in STRATA:
        docs = sorted((d for d, s in chosen.items() if s == stratum), key=lambda d: (chars.get(d, 0), d))
        if docs:
            picked.append(docs[0])
        if len(picked) == per_run:
            break
    return picked


def selection(base: Path | None = None, runs: Path | None = None) -> dict[str, Any]:
    """Each source arm's rows, by stratum, from the finished full arms at the staging cutoffs."""
    from mailroom_sandbox import sorter_arms
    from mailroom_sandbox.experiment_splits import load_unit_table

    runs = runs or cmp.runs_root()
    ids = cmp.read_ids(cmp.files(base)["ids"])
    units = load_unit_table(cmp.split_dir(base))
    cutoffs = cmp.stage_cutoffs("full", base)
    out = {}
    for source in [s for s in PAIRS if _finished(s, runs) and _finished(PAIRS[s], runs)]:
        arm_def = _arm(source)
        arm = sorter_arms.load_arm(arm_def.run_id("full"), runs_root=runs)
        rows = sorter_arms.outcomes(arm, ids, units)
        routed = cmp.routed_at(rows, cutoffs[arm.run_id]["primary"]["classes"], task=arm.task)
        chosen = strata(rows, routed)
        out[source] = {"source_run": arm.run_id, "reviewer": PAIRS[source], "rows": chosen,
                       "chars": {d: int((arm.chars or {}).get(d) or 0) for d in chosen}}
    return out


def _config(source: str, ids_file: str, exclude_file: str, n: int, *, smoke: bool) -> str:
    rev = REVIEWERS[PAIRS[source]]
    rid = run_id(source, smoke=smoke)
    cap = 0.50 if smoke else rev.cost_cap_usd
    wall = 1800 if smoke else 10800
    return f"""# {KEY} ({'smoke' if smoke else 'full'}): {rev.model} reviews {_arm(source).label}'s answers in its
# staging reviewer role (question set {rev.questions}), never its own. Rows: every wrong answer, every document
# the arm sent to a person at staging's cutoffs, and {CONTROL_N} seeded right answers sent on unattended (control);
# ids in {ids_file}. Generated by `python scripts/rb1_cmp1000_review_round.py prepare`; the readout replays each
# row through the pipeline's decide_review at the reviewer's staging cutoffs (config/calibration/rb1-cmp1000.cutoffs.yaml).
# Billed on the dedicated sorter-comparison key; a human supplies the initials at the spend gate.
schema: sandbox.run/v1
run_id: {rid}
task: sorter_reviewer
profile: openrouter

prompt:
  default: {{source: code-default}}

dataset:
  provider: huggingface
  repo: Lucius-Morningstar/mailroom-dataset
  config: ground_truth
  split: all
  revision: cb1e8c988bfd14bd2c6b425d0250a29ab391e8ea
  staged_overlay: 9.3.1-rc.18
  exclude_ids_file: {exclude_file}
  draw: ranked
  sample_seed: 3302
  limit: {n}
  require_task_gt: false

engine:
  kind: openrouter
  model: {rev.model}
  modal: null

reviewer:
  backend: decisions
  model: {rev.model}
  questions: {rev.questions}
  max_input_chars: 1020000
  handoff_run: {_arm(source).run_id("full")}

job:
  mode: endpoint
  mock: false
  max_retries: 1
  fail_fast: false
  concurrency: 8
  max_wall_seconds: {wall}
  api_cost_cap_usd: {cap:.2f}

trace:
  sink: none
  environment: pilot
  tags: [sandbox, {KEY}, decisions-api, classification-reviewer, {rev.short}-reviews-{source}{', smoke' if smoke else ''}]
"""


def prepare(base: Path | None = None, runs: Path | None = None) -> dict[str, Any]:
    """Write each run's ids, exclusions and config (full and smoke) and the selection manifest."""
    root = base or cmp.root()
    d = root / "config" / "runs"
    corpus_exclude = set(cmp.read_ids(cmp.files(base)["exclude"]))
    slice_ids = set(cmp.read_ids(cmp.files(base)["ids"]))
    sel = selection(base, runs)
    summary = {}
    for source, s in sel.items():
        rows = s["rows"]
        for smoke in (False, True):
            chosen = smoke_pick(rows, s["chars"]) if smoke else sorted(rows)
            rid = run_id(source, smoke=smoke)
            ids_path, ex_path = d / f"{rid}.ids", d / f"{rid}.exclude.ids"
            ids_path.write_text(f"# {rid}: {len(chosen)} documents ({KEY} selection)\n" + "\n".join(sorted(chosen))
                                + "\n", encoding="utf-8")
            exclude = sorted(corpus_exclude | (slice_ids - set(chosen)))
            ex_path.write_text(f"# Complement of {rid}.ids in the corpus: dataset.exclude_ids_file with split: all.\n"
                               + "\n".join(exclude) + "\n", encoding="utf-8")
            (d / f"{rid}.yaml").write_text(_config(source, f"config/runs/{rid}.ids", f"config/runs/{rid}.exclude.ids",
                                                   len(chosen), smoke=smoke), encoding="utf-8")
        counts = {k: sum(v == k for v in rows.values()) for k in STRATA}
        summary[source] = {"run": run_id(source), "reviewer": s["reviewer"], "rows": len(rows), "strata": counts}
    manifest = {"key": KEY, "pairs": PAIRS, "control_n": CONTROL_N, "seed": SEED,
                "sources": {k: {"source_run": v["source_run"], "reviewer": v["reviewer"], "rows": v["rows"]}
                            for k, v in sel.items()}}
    (root / "config" / "calibration" / f"{KEY}.manifest.json").write_text(
        json.dumps(manifest, indent=1, sort_keys=True) + "\n", encoding="utf-8")
    return summary


# --------------------------------------------------------------------------- simulation

#: a document's state: sent to a person, sent on unattended with the right class, or a misroute
PERSON, RIGHT, MISROUTE = "person", "right", "misroute"
STATES = (PERSON, RIGHT, MISROUTE)
#: who the reviewer reads: only the documents the arm sent to a person (routing guard), or every
#: document (quality gate and routing guard)
POLICIES = ("routed_only", "every_document")
PARKED = "reviewer_parked"


def state(routed: bool, ok: bool) -> str:
    return PERSON if routed else (RIGHT if ok else MISROUTE)


def transition(before: str, after: str) -> str:
    """``saved`` (a misroute caught or corrected, or an unneeded review cleared), ``worse`` (a right
    answer sent to a person, or a new misroute) or ``unchanged``."""
    if before == after:
        return "unchanged"
    if before == MISROUTE or after == RIGHT:
        return "saved"
    return "worse"


def fold_of(doc_id: str, folds: int = cmp.TUNE_FOLDS) -> int:
    return int(_rank(doc_id)[:8], 16) % folds


def _open(r: Any) -> bool:
    """An answer a cutoff can admit: answered a known class, not parked, with a confidence."""
    return not (r.failed or not r.pred_class or r.pred_class == "unknown" or r.abstained or r.confidence is None)


def crossfit_cutoffs(rows: Sequence[Any], *, target: float = cmp.TUNE_TARGET,
                     folds: int = cmp.TUNE_FOLDS) -> tuple[dict[int, dict[str, float]], dict[str, float | None]]:
    """The reviewer's per-class cutoffs fitted on its own answers to these documents: one set per fold,
    fitted without that fold's documents, and one on every document (what a deployment would set)."""
    by_class: dict[str, list[Any]] = {}
    for r in rows:
        if _open(r):
            by_class.setdefault(r.pred_class, []).append(r)

    def fit(keep) -> dict[str, float | None]:
        return {cls: cmp._fit_cutoff([(r.confidence, r.class_ok) for r in members if keep(r)], target)
                for cls, members in sorted(by_class.items())}

    per_fold = {f: {c: v for c, v in fit(lambda r, f=f: fold_of(r.doc_id, folds) != f).items() if v is not None}
                for f in range(folds)}
    return per_fold, fit(lambda r: True)


def review(source: Any, reviewer: Any, *, routed_before: bool, cutoffs: Mapping[str, float],
           labels: Sequence[str] = cmp.CLASSES) -> tuple[str, tuple[str, ...], str | None]:
    """The pipeline's ``decide_review`` for one document: ``(destination, causes, final class)``.

    Where the arm sent the document to a person, the arm is unsure and the reviewer's class replaces
    its own; otherwise the reviewer must agree and clear its class cutoff. A reviewer that failed or
    answered no class is unavailable, and one that parks the document by its routing contract sends
    it to a person.
    """
    from pipeline.decision_review import DecisionAnswer, decide_review

    if reviewer is not None and not reviewer.failed and reviewer.abstained:
        return "human_review", (PARKED,), None
    answer = None
    if reviewer is not None and not reviewer.failed and reviewer.pred_class and reviewer.pred_class != "unknown":
        answer = DecisionAnswer(reviewer.pred_class, None, reviewer.confidence, "reviewer")
    sorter_type = None if source.failed or source.pred_class in (None, "", "unknown") else source.pred_class
    route = decide_review(sorter_type, answer, eligible=labels, cutoffs=cutoffs, has_text=True,
                          sorter_unsure=routed_before)
    final = (answer.doc_type if route.destination == "extract" and answer is not None else None)
    return route.destination, tuple(route.causes), final


def simulate_pair(source_rows: Sequence[Any], reviewer_rows: Sequence[Any], *, routed: set[str],
                  cutoffs_for: Any, policy: str) -> dict[str, Any]:
    """Every document's state before and after the reviewer. ``cutoffs_for(doc_id)`` gives the reviewer
    cutoffs that document is judged at (one set, or the set fitted without its fold)."""
    rev = {r.doc_id: r for r in reviewer_rows}
    rows, matrix = [], {b: {a: 0 for a in STATES} for b in STATES}
    for r in source_rows:
        was_routed = r.doc_id in routed
        before = state(was_routed, r.class_ok)
        reviewed = policy == "every_document" or was_routed
        if reviewed:
            dest, causes, final = review(r, rev.get(r.doc_id), routed_before=was_routed,
                                         cutoffs=cutoffs_for(r.doc_id))
            after = state(dest == "human_review", final == r.truth_class)
        else:
            dest, causes, final, after = "extract", (), r.pred_class, before
        matrix[before][after] += 1
        rows.append({"doc_id": r.doc_id, "truth": r.truth_class, "source_class": r.pred_class,
                     "reviewer_class": getattr(rev.get(r.doc_id), "pred_class", None), "reviewed": reviewed,
                     "before": before, "after": after, "outcome": transition(before, after),
                     "causes": list(causes)})
    n = len(rows)
    reviewed_ids = [x["doc_id"] for x in rows if x["reviewed"]]
    bill = [rev[d].reported_cost_usd for d in reviewed_ids if d in rev and rev[d].reported_cost_usd is not None]
    count = {k: sum(x["outcome"] == k for x in rows) for k in ("saved", "unchanged", "worse")}
    per1k = lambda k: 1000 * k / n if n else None  # noqa: E731
    before_n = {s: sum(matrix[s].values()) for s in STATES}
    after_n = {s: sum(matrix[b][s] for b in STATES) for s in STATES}
    return {"policy": policy, "n": n, "reviewed": len(reviewed_ids), "matrix": matrix, "outcomes": count,
            "reviews_per_1k": {"before": per1k(before_n[PERSON]), "after": per1k(after_n[PERSON])},
            "misroutes_per_1k": {"before": per1k(before_n[MISROUTE]), "after": per1k(after_n[MISROUTE])},
            "reviewer_bill_usd": round(sum(bill), 6), "reviewer_bill_docs": len(bill),
            "reviewer_bill_per_1k_usd": 1000 * sum(bill) / n if n else None,
            "examples": {k: [x for x in rows if x["outcome"] == k][:10] for k in ("saved", "worse")},
            "rows": rows}


def simulate(base: Path | None = None, runs: Path | None = None) -> dict[str, Any]:
    """Every pair, offline: the source arm's answers and the reviewer's own 4.4.1 answers to the same
    1,000 documents, replayed through ``decide_review``.

    The reviewer read each document independently (question set 4.4.1 takes no sorter handoff), so
    this is the second-opinion design with no handoff. Two reviewer cutoff sets:

    - ``staging``: the reviewer's production cutoffs on jjb-staging (Jev 3.5.0, Luna reviewer v2),
      calibrated on handoff question sets, so they are read on a scale they were not fitted for;
    - ``refreshed``: the 4.4.1 cutoffs refit on these 1,000 documents, each document judged at cutoffs
      fitted without its fold (out of fold).
    """
    from mailroom_sandbox import sorter_arms
    from mailroom_sandbox.experiment_splits import load_unit_table

    runs = runs or cmp.runs_root()
    ids = cmp.read_ids(cmp.files(base)["ids"])
    units = load_unit_table(cmp.split_dir(base))
    staging = cmp.stage_cutoffs("full", base)
    loaded = {}
    for a in [a for a in cmp.ARMS if _finished(a.short, runs)]:
        arm = sorter_arms.load_arm(a.run_id("full"), runs_root=runs)
        loaded[a.short] = (arm, sorter_arms.outcomes(arm, ids, units))
    refreshed = {}
    for short in REVIEWERS:
        per_fold, all_data = crossfit_cutoffs(loaded[short][1])
        refreshed[short] = {"all_data": all_data, "per_fold": per_fold}
    pairs = {}
    for source, reviewer in PAIRS.items():
        if source not in loaded or reviewer not in loaded:  # an arm that has not run yet joins later
            continue
        arm, rows = loaded[source]
        routed = cmp.routed_at(rows, staging[arm.run_id]["primary"]["classes"], task=arm.task)
        rev_rows = loaded[reviewer][1]
        stage_cut = staging[REVIEWERS[reviewer].cutoffs_from]["primary"]["classes"]
        folds = refreshed[reviewer]["per_fold"]
        views = {"staging": lambda d, c=stage_cut: c, "refreshed": lambda d, f=folds: f[fold_of(d)]}
        pairs[f"{source}-by-{reviewer}"] = {
            "source": source, "reviewer": reviewer, "source_run": arm.run_id,
            "reviewer_run": loaded[reviewer][0].run_id,
            "source_bill_per_1k_usd": 1000 * sum(r.reported_cost_usd or 0.0 for r in rows) / len(rows),
            "views": {v: {p: simulate_pair(rows, rev_rows, routed=routed, cutoffs_for=fn, policy=p)
                          for p in POLICIES} for v, fn in views.items()}}
    return {"key": KEY, "design": "independent 4.4.1 reads, no handoff; decide_review replay",
            "folds": cmp.TUNE_FOLDS, "target": cmp.TUNE_TARGET, "fold_seed": SEED,
            "reviewer_cutoffs": {s: {"staging": staging[REVIEWERS[s].cutoffs_from]["primary"]["classes"],
                                     "staging_source": staging[REVIEWERS[s].cutoffs_from]["primary"].get("source"),
                                     "refreshed_all_data": refreshed[s]["all_data"],
                                     "refreshed_per_fold": refreshed[s]["per_fold"]} for s in REVIEWERS},
            "pairs": pairs}


# --------------------------------------------------------------------------- readout

VIEW_NAMES = {"staging": "staging reviewer cutoffs", "refreshed": "refreshed 4.4.1 cutoffs, out of fold"}
POLICY_NAMES = {"routed_only": "reviews routed only", "every_document": "reviews every document"}
REVIEW_USD = 1.0  # the illustrative review cost the 25M tables use


def _name(short: str) -> str:
    return cmp.DISPLAY_NAMES[short]


def _total_per_1k(pair: Mapping[str, Any], r: Mapping[str, Any], when: str) -> float:
    extra = r["reviewer_bill_per_1k_usd"] if when == "after" else 0.0
    return pair["source_bill_per_1k_usd"] + extra + REVIEW_USD * r["reviews_per_1k"][when]


def summary(sim: Mapping[str, Any]) -> dict[str, Any]:
    """The simulation without its per-document rows: what the JSON report keeps."""
    out = {k: v for k, v in sim.items() if k != "pairs"}
    out["pairs"] = {}
    for key, pair in sim["pairs"].items():
        views = {v: {p: {k: x for k, x in r.items() if k != "rows"} for p, r in pol.items()}
                 for v, pol in pair["views"].items()}
        for pol in views.values():
            for p, r in pol.items():
                r["total_per_1k_usd_at_1_review"] = {w: round(_total_per_1k(pair, r, w), 4) for w in ("before", "after")}
        out["pairs"][key] = {**{k: x for k, x in pair.items() if k != "views"}, "views": views}
    return out


def changed_rows(sim: Mapping[str, Any]) -> list[dict[str, Any]]:
    """Every document whose state the reviewer changed, per pair, view and policy (the CSV)."""
    out = []
    for key, pair in sim["pairs"].items():
        for view, pol in pair["views"].items():
            for policy, r in pol.items():
                out += [{"pair": key, "view": view, "policy": policy, **{k: x["doc_id"] if k == "doc_id" else x[k]
                         for k in ("doc_id", "truth", "source_class", "reviewer_class", "before", "after", "outcome")},
                         "causes": ";".join(x["causes"])}
                        for x in r["rows"] if x["outcome"] != "unchanged"]
    return out


def _source_line() -> str:
    return f"Source: {KEY} simulation · rb1-cmp1000 full arms, independent 4.4.1 reads, decide_review replay"


def outcomes_svg(sim: Mapping[str, Any]) -> str:
    """Saved and worse documents per pair and policy, at each reviewer cutoff set."""
    from mailroom_sandbox import figure_style as fs

    rows = [(k, p) for k in sim["pairs"] for p in POLICIES]
    with fs.Fig(f"{KEY}-outcomes") as f:
        fig, axes = f.plt.subplots(1, 2, figsize=(fs.WIDTH, 0.34 * len(rows) + 1.9), sharey=True)
        y = list(range(len(rows)))[::-1]
        for ax, view in zip(axes, ("staging", "refreshed")):
            for yi, (key, pol) in zip(y, rows):
                r = sim["pairs"][key]["views"][view][pol]
                saved, worse = r["outcomes"]["saved"], r["outcomes"]["worse"]
                ax.barh(yi, saved, color=fs.GOOD, height=0.62, label="Saved" if yi == y[0] else None)
                ax.barh(yi, -worse, color=fs.CRITICAL, height=0.62, label="Worse" if yi == y[0] else None)
                ax.annotate(f"+{saved:,}", (saved, yi), xytext=(3, 0), textcoords="offset points", va="center",
                            fontsize=fs.SIZE["annotation"], color=fs.INK_2)
                ax.annotate(f"\u2212{worse:,}" if worse else "0", (-worse, yi), xytext=(-3, 0), textcoords="offset points",
                            va="center", ha="right", fontsize=fs.SIZE["annotation"], color=fs.INK_2)
            ax.axvline(0, color=fs.AXIS, linewidth=0.8)
            ax.set_xscale("symlog", linthresh=10)
            ax.set_xticks([-100, -10, 0, 10, 100, 1000], ["100", "10", "0", "10", "100", "1k"])
            ax.set_xlim(-400, 4000)
            ax.set_title(VIEW_NAMES[view].capitalize(), fontsize=fs.SIZE["label"], color=fs.INK_2, loc="left")
            fs.value_axis(ax, "x")
        labels = []
        for key, pol in rows:
            pair = sim["pairs"][key]
            labels.append(f"{_name(pair['source'])} by {_name(pair['reviewer'])}"
                          f"{' · all' if pol == 'every_document' else ' · routed'}")
        axes[0].set_yticks(y, labels)
        axes[0].set_ylim(-0.6, len(rows) - 0.4)
        fs.axis_labels(axes[0], "Documents of 1,000 (symlog scale)")
        best_key, best_pol = max(rows, key=lambda t: (sim["pairs"][t[0]]["views"]["staging"][t[1]]["outcomes"]["saved"]
                                                       - sim["pairs"][t[0]]["views"]["staging"][t[1]]["outcomes"]["worse"],
                                                       t))
        b = sim["pairs"][best_key]
        r = b["views"]["staging"][best_pol]
        title = (f"{_name(b['reviewer'])} reviewing {_name(b['source'])} saves {r['outcomes']['saved']:,} documents "
                 f"and worsens {r['outcomes']['worse']:,}")
        if len(title) > fs.TITLE_MAX:
            title = f"Review saves {r['outcomes']['saved']:,} of {_name(b['source'])}'s documents, worsens {r['outcomes']['worse']:,}"
        fs.heading(fig, axes[0], title, "Saved: a misroute caught or an unneeded review cleared · worse: a new review or "
                   "misroute · same 1,000 documents", _source_line(), above_panel_titles=True)
        fs.legend_below(fig, axes[0], 2)
        return f.svg(fig)


def routing_svg(sim: Mapping[str, Any], view: str = "refreshed") -> str:
    """Reviews and misroutes per 1,000 before and after the reviewer, both policies, one cutoff set."""
    from mailroom_sandbox import figure_style as fs

    keys = list(sim["pairs"])
    marks = {"routed_only": "D", "every_document": "s"}
    with fs.Fig(f"{KEY}-routing-{view}") as f:
        fig, axes = f.plt.subplots(1, 2, figsize=(fs.WIDTH, 0.46 * len(keys) + 1.9), sharey=True)
        y = list(range(len(keys)))[::-1]
        for ax, metric, label in ((axes[0], "reviews_per_1k", "Sent to a person per 1,000"),
                                  (axes[1], "misroutes_per_1k", "Wrong class sent on per 1,000")):
            for yi, key in zip(y, keys):
                pol = sim["pairs"][key]["views"][view]
                before = pol["routed_only"][metric]["before"]
                afters = [pol[p][metric]["after"] for p in POLICIES]
                ax.plot([min([before, *afters]), max([before, *afters])], [yi, yi], color=fs.GRID, linewidth=2.2,
                        zorder=1)
                ax.plot([before], [yi], "o", color=fs.NEUTRAL, markersize=6, zorder=2,
                        label="Arm alone, staging cutoffs" if yi == y[0] else None)
                for dy, p in zip((0.13, -0.13), POLICIES):
                    ax.plot([pol[p][metric]["after"]], [yi + dy], marks[p], color=fs.DECISION, markersize=5,
                            zorder=3, label=f"With reviewer, {POLICY_NAMES[p]}" if yi == y[0] else None)
            ax.set_title(label, fontsize=fs.SIZE["label"], color=fs.INK_2, loc="left")
            ax.set_xscale("symlog", linthresh=10)
            ticks = [0, 10, 100, 1000] if metric == "reviews_per_1k" else [0, 2, 4, 6]
            ax.set_xticks(ticks, [f"{t:,}" for t in ticks])
            if metric == "misroutes_per_1k":
                ax.set_xscale("linear")
                ax.set_xlim(-0.4, 6.4)
            else:
                ax.set_xlim(-0.5, 1000)
            fs.value_axis(ax, "x")
        axes[0].set_yticks(y, [f"{_name(sim['pairs'][k]['source'])} by {_name(sim['pairs'][k]['reviewer'])}"
                               for k in keys])
        axes[0].set_ylim(-0.6, len(keys) - 0.4)
        fs.axis_labels(axes[0], "Documents (symlog scale)")
        q = sim["pairs"].get("qwen-by-jev")
        if q:
            e = q["views"][view]["every_document"]
            m, rv = e["misroutes_per_1k"]["after"], e["reviews_per_1k"]["after"]
            title = (f"{_name(q['reviewer'])} on every {_name(q['source'])} answer: {m:,.0f} "
                     f"misroute{'' if round(m) == 1 else 's'}, {rv:,.0f} reviews per 1,000")
        else:
            title = "Reviews and misroutes per 1,000 with a decision-model reviewer"
        if len(title) > fs.TITLE_MAX:
            title = "Reviews and misroutes per 1,000 with a decision-model reviewer"
        fs.heading(fig, axes[0], title, f"Same 1,000 documents · {VIEW_NAMES[view]} · the arm's own sends at "
                   "staging cutoffs", _source_line(), above_panel_titles=True)
        fs.legend_below(fig, axes[0], 2)
        return f.svg(fig)


def calibration_svg(sim: Mapping[str, Any], labels: Mapping[str, Mapping[str, Any]]) -> str:
    """Each reviewer's staging cutoff and its refreshed 4.4.1 cutoff per class."""
    from mailroom_sandbox import figure_style as fs

    with fs.Fig(f"{KEY}-calibration") as f:
        fig, axes = f.plt.subplots(1, 2, figsize=(fs.WIDTH, 3.0), sharey=True)
        classes = list(cmp.CLASSES)
        y = list(range(len(classes)))[::-1]
        moved = []
        for ax, short in zip(axes, REVIEWERS):
            c = sim["reviewer_cutoffs"][short]
            met = {k: (v or {}).get("meets_target") for k, v in (labels.get(short) or {}).get("classes", {}).items()}
            for yi, cls in zip(y, classes):
                old, new = c["staging"].get(cls), c["refreshed_all_data"].get(cls)
                if old is not None and new is not None:
                    ax.plot([old, new], [yi, yi], color=fs.GRID, linewidth=2.2, zorder=1)
                    moved.append((abs(new - old), short, cls, old, new))
                if old is not None:
                    ax.plot([old], [yi], "o", color=fs.NEUTRAL, markersize=6, zorder=2,
                            label="Staging reviewer cutoff" if yi == y[0] else None)
                if new is not None:
                    ok = met.get(cls)
                    ax.plot([new], [yi], "D", color=fs.DECISION if ok else fs.SURFACE, markeredgecolor=fs.DECISION,
                            markersize=5.5, zorder=3,
                            label=("Refreshed 4.4.1, meets 95% target" if yi == y[0] else None))
            ax.plot([], [], "D", color=fs.SURFACE, markeredgecolor=fs.DECISION, markersize=5.5,
                    label="Refreshed 4.4.1, target not met")
            ax.set_title(_name(short), fontsize=fs.SIZE["label"], color=fs.INK_2, loc="left")
            ax.set_xlim(0.4, 1.0)
            fs.value_axis(ax, "x")
        axes[0].set_yticks(y, [fs.humanize(c) for c in classes])
        axes[0].set_ylim(-0.6, len(classes) - 0.4)
        fs.axis_labels(axes[0], "Reviewer confidence cutoff")
        big = max(moved) if moved else None
        title = (f"Refit on 1,000 documents, {_name(big[1])}'s {fs.humanize(big[2]).lower()} cutoff moves "
                 f"{big[3]:.2f} to {big[4]:.2f}") if big else "Reviewer cutoffs, staging and refreshed"
        if len(title) > fs.TITLE_MAX:
            title = "Reviewer cutoffs refit on the 1,000-document comparison"
        fs.heading(fig, axes[0], title, "Lowest confidence where accepted answers reach 95% class accuracy · "
                   "filled: 5-fold interval clears the target", _source_line(), above_panel_titles=True)
        fs.legend_below(fig, axes[0], 3)
        return f.svg(fig)


def markdown(summ: Mapping[str, Any], figures: Sequence[str]) -> str:
    lines = [f"# {KEY}: simulated reviewer round", "",
             "Generated by `python scripts/rb1_cmp1000_review_round.py simulate`. Each source arm's answers to the "
             "1,000 documents are replayed with the opposite decision model as reviewer, through the pipeline's own "
             "`decide_review`. The reviewer's answers are its own 4.4.1 reads of the same documents, made "
             "independently (4.4.1 takes no sorter handoff), so this costs nothing and sees no sorter reasoning.", "",
             "- **Pairs:** " + ", ".join(f"{_name(p['reviewer'])} reviews {_name(p['source'])}"
                                         for p in summ["pairs"].values()) + ". No model reviews itself.",
             "- **States:** sent to a person, right class sent on, wrong class sent on (misroute).",
             "- **Saved:** a misroute caught or corrected, or an unneeded review cleared. **Worse:** a right answer "
             "sent to a person, or a new misroute.",
             f"- **Reviewer cutoffs:** staging (Jev 3.5.0, Luna reviewer v2) and refreshed 4.4.1 cutoffs refit on "
             f"these documents, judged out of fold ({summ['folds']} folds, {summ['target']:.0%} target).",
             f"- **Total:** source bill + reviewer bill + ${REVIEW_USD:.0f} a review, per 1,000 documents (illustrative).",
             ""]
    for view in ("staging", "refreshed"):
        for pol in POLICIES:
            lines += [f"## {VIEW_NAMES[view].capitalize()}, {POLICY_NAMES[pol]}", "",
                      "| Pair | Reviewed | Saved | Same | Worse | Reviews /1k | Misroutes /1k | Reviewer bill /1k "
                      "| Total /1k |", "| --- | --- | --- | --- | --- | --- | --- | --- | --- |"]
            for pair in summ["pairs"].values():
                r = pair["views"][view][pol]
                o, rv, mr, t = r["outcomes"], r["reviews_per_1k"], r["misroutes_per_1k"], r["total_per_1k_usd_at_1_review"]
                lines.append(f"| {_name(pair['source'])} by {_name(pair['reviewer'])} | {r['reviewed']:,} | "
                             f"{o['saved']:,} | {o['unchanged']:,} | {o['worse']:,} | {rv['before']:,.0f} → "
                             f"{rv['after']:,.0f} | {mr['before']:,.0f} → {mr['after']:,.0f} | "
                             f"${r['reviewer_bill_per_1k_usd']:.2f} | ${t['before']:,.2f} → ${t['after']:,.2f} |")
            lines.append("")
    lines += ["## Reviewer cutoffs", "", "| Reviewer | Class | Staging | Refreshed 4.4.1 (all documents) |",
              "| --- | --- | --- | --- |"]
    for short, c in summ["reviewer_cutoffs"].items():
        for cls in cmp.CLASSES:
            old, new = c["staging"].get(cls), c["refreshed_all_data"].get(cls)
            lines.append(f"| {_name(short)} | {cls} | {'–' if old is None else f'{old:.2f}'} | "
                         f"{'–' if new is None else f'{new:.2f}'} |")
    lines += ["", "## Figures", ""] + [f"![{Path(p).stem}](../figures/{Path(p).name})" for p in figures] + [""]
    return "\n".join(lines)


def write(sim: Mapping[str, Any], base: Path | None = None) -> list[Path]:
    """The simulation's JSON, Markdown, changed-row CSV and figures, under the experiment's report tree."""
    import csv

    d = cmp.reports_dir(base)
    stem = f"{KEY}-full.simulated"
    labels = {}
    for short, rev in REVIEWERS.items():
        path = (base or cmp.root()) / "reports" / "reviewer-calibration" / f"{rev.cutoffs_from}.labels.json"
        if path.is_file():
            labels[short] = json.loads(path.read_text(encoding="utf-8"))
    figs = {f"{stem}.outcomes.svg": outcomes_svg(sim), f"{stem}.routing.svg": routing_svg(sim, "refreshed"),
            f"{stem}.routing-staging.svg": routing_svg(sim, "staging"),
            f"{stem}.calibration.svg": calibration_svg(sim, labels)}
    out = []
    (d / "figures").mkdir(parents=True, exist_ok=True)
    for name, svg in figs.items():
        (d / "figures" / name).write_text(svg, encoding="utf-8")
        out.append(d / "figures" / name)
    summ = summary(sim)
    a = d / "analysis"
    (a / f"{stem}.json").write_text(json.dumps(summ, indent=1, sort_keys=True, default=str) + "\n", encoding="utf-8")
    (a / f"{stem}.md").write_text(markdown(summ, list(figs)), encoding="utf-8")
    rows = changed_rows(sim)
    with (a / f"{stem}.changed.csv").open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=list(rows[0]) if rows else ["pair"], lineterminator="\n")
        w.writeheader()
        w.writerows(rows)
    return out + [a / f"{stem}.json", a / f"{stem}.md", a / f"{stem}.changed.csv"]


__all__ = ["CONTROL_N", "KEY", "changed_rows", "markdown", "summary", "write", "PAIRS", "POLICIES", "REVIEWERS", "STATES", "STRATA", "crossfit_cutoffs",
           "prepare", "review", "run_id", "selection", "simulate", "simulate_pair", "smoke_pick", "state",
           "strata", "transition"]
