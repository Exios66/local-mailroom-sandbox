"""Pre-registered paired readout for the fix-validation pair (no model call; runs are only read).

Design and decision rule: ``docs/design/specs/2026-11-30-fix-validation-design.md``. The control and
treatment arms read the same documents; every primary metric is paired per document over the gated
classes, with the gate's own outcome per document (``gate.doc_status``):

* ``correct_archive``: archived and scoring at least the quality bar (0.90), over all documents;
* ``review``: parked for review, over all documents;
* ``wrong_archive``: archived below the bar or as the wrong class, over all documents (the paired
  form; the gate's ratio over scorable archives has a different denominator in each arm and is
  reported beside it, not tested);
* ``mean_score``: the final prediction's score on documents with enough labels in both arms,
  archived or not (a crashed document scores 0, as SHF-011 does).

The rates take an exact McNemar test and the score a sign-flip permutation test; Holm adjusts the
four p-values. Judge catches and disturbs (``judge_policy``) and the SHF-024 sensitivity are
secondary and carry no decision weight. Only dev and calibration documents are read: the pair is
refused when a document of either arm sits in another set, or when the arms differ in dataset
bytes, text revision, label overlay, exclusion list or scoring hotfixes.
"""

from __future__ import annotations

import contextlib
import json
import math
import statistics
from collections import Counter
from pathlib import Path
from typing import Any, Iterator, Mapping, Sequence

ALPHA = 0.05
PRIMARY = ("correct_archive", "review", "wrong_archive", "mean_score")
# The direction that counts as an improvement: +1 higher is better, -1 lower is better.
IMPROVES = {"correct_archive": 1, "review": -1, "wrong_archive": -1, "mean_score": 1}
DEFAULT_SETS = ("dev", "calibration")
SCORING_FIX = "SHF-024"


class FixValidationError(RuntimeError):
    """A pair that cannot give a paired readout."""


def _lock(run_dir: Path) -> dict[str, Any]:
    path = run_dir / "spec.lock.json"
    if not path.is_file():
        raise FixValidationError(f"{run_dir.name}: no spec.lock.json")
    return json.loads(path.read_text(encoding="utf-8"))


def _identity(lock: Mapping[str, Any]) -> dict[str, Any]:
    ds = lock.get("dataset") or {}
    overlay = (ds.get("metadata") or {}).get("staged_overlay") or {}
    return {"dataset_sha256": ds.get("sha256"), "revision": ds.get("revision_resolved") or ds.get("revision"),
            "staged_overlay": [overlay.get("version"), overlay.get("manifest_sha256")],
            "excluded_sha256": ((lock.get("spec_core") or {}).get("dataset") or {}).get("exclude_ids_sha256"),
            "scoring_hotfixes": sorted(f.get("id") for f in (lock.get("scoring_hotfixes") or {}).get("fixes") or ())}


def pair_refusals(control: Mapping[str, Any], treatment: Mapping[str, Any]) -> list[str]:
    """Why two locks are not one pair (empty when they are)."""
    a, b = _identity(control), _identity(treatment)
    refusals = [f"arms differ in {key}: {a[key]!r} vs {b[key]!r}" for key in a if a[key] != b[key]]
    for name, identity in (("control", a), ("treatment", b)):
        for key, value in identity.items():
            if not value or (isinstance(value, list) and not all(value)):
                refusals.append(f"{name} lacks {key}")
    return refusals


@contextlib.contextmanager
def scoring_fix_masked(fix_id: str = SCORING_FIX) -> Iterator[None]:
    """Score as if ``fix_id`` were not current (its stale/current status is restored afterwards)."""
    from mailroom_sandbox import scoring_hotfixes as sh

    sh.status()
    saved = sh._STATUS.get(fix_id)
    sh._STATUS[fix_id] = "masked"
    try:
        yield
    finally:
        if saved is None:
            sh._STATUS.pop(fix_id, None)
        else:
            sh._STATUS[fix_id] = saved


def doc_outcomes(run_dir: Path, bars: Any) -> dict[str, dict[str, Any]]:
    """``{doc_id: {class, outcome, score, labelled}}`` for the gated classes of one arm."""
    from mailroom_sandbox.job import gate
    from mailroom_sandbox.job.attempt_replay import ReplayError, _verify_dataset
    from mailroom_sandbox.job.judge_policy import FINISHED_STATES
    from mailroom_sandbox.job.pair_report import TEMPLATED_FIELDS, _failed, _score, without_fields

    lock = _lock(run_dir)
    try:
        verified = _verify_dataset(run_dir, lock)
    except ReplayError as exc:
        raise FixValidationError(str(exc)) from exc
    if not verified:
        raise FixValidationError(f"{run_dir.name}: no verifiable dataset digest")
    checkpoint = run_dir / "checkpoint.json"
    state = json.loads(checkpoint.read_text(encoding="utf-8")).get("state") if checkpoint.is_file() else None
    if state not in FINISHED_STATES:
        raise FixValidationError(f"{run_dir.name}: unfinished or missing checkpoint")
    out: dict[str, dict[str, Any]] = {}
    for doc in gate._load(run_dir):
        status = gate.doc_status(doc, bars)
        if status["class"] not in bars.gated:
            continue
        score = None
        if status["labelled"] >= bars.min_labelled and doc["item"] is not None:
            item = doc["item"]
            pred = item.get("pred")
            if _failed(item) or not isinstance(pred, Mapping):
                score = 0.0
            else:
                score = _score(without_fields(doc["row"], TEMPLATED_FIELDS.get(status["class"], ())), pred)
        elif status["labelled"] >= bars.min_labelled:
            score = 0.0  # never written: a crash
        out[status["id"]] = {"class": status["class"], "outcome": status["outcome"], "score": score,
                             "header_unseen": status.get("labelled_header_unseen", 0),
                             "cost": gate.doc_cost(doc["item"] or {}) if doc["item"] else None}
    return out


def _rate_test(ids: Sequence[str], a: Mapping[str, Mapping[str, Any]], b: Mapping[str, Mapping[str, Any]],
               outcome: str) -> dict[str, Any]:
    from mailroom_sandbox.experiment_stats import mcnemar

    x = [a[i]["outcome"] == outcome for i in ids]
    y = [b[i]["outcome"] == outcome for i in ids]
    m = mcnemar(x, y)
    n = len(ids)
    diff = (m.c - m.b) / n if n else 0.0
    # Paired (Wald) interval on the difference of two correlated proportions.
    se = math.sqrt(max(0.0, (m.b + m.c) - (m.c - m.b) ** 2 / n)) / n if n else 0.0
    return {"n": n, "control": sum(x) / n if n else None, "treatment": sum(y) / n if n else None,
            "diff": diff, "ci95": [diff - 1.96 * se, diff + 1.96 * se],
            "control_only": m.b, "treatment_only": m.c, "discordance": m.discordance, "p": m.p_value}


def _score_test(ids: Sequence[str], a: Mapping[str, Mapping[str, Any]], b: Mapping[str, Mapping[str, Any]],
                *, n_perm: int, seed: int) -> dict[str, Any]:
    from mailroom_sandbox.experiment_stats import paired_permutation
    from mailroom_sandbox.job.pair_report import _ci

    pairs = [(a[i]["score"], b[i]["score"]) for i in ids if a[i]["score"] is not None and b[i]["score"] is not None]
    if not pairs:
        return {"n": 0, "control": None, "treatment": None, "diff": None, "ci95": None, "p": 1.0}
    x, y = [p[0] for p in pairs], [p[1] for p in pairs]
    diff, p = paired_permutation(x, y, n_perm=n_perm, seed=seed)
    ci = _ci([t - c for c, t in pairs])
    sd = statistics.stdev([t - c for c, t in pairs]) if len(pairs) > 1 else None
    return {"n": len(pairs), "control": statistics.fmean(x), "treatment": statistics.fmean(y), "diff": diff,
            "ci95": [ci[1], ci[2]] if ci and len(pairs) > 1 else None, "sd_diff": sd, "p": p}


def verdict(primary: Mapping[str, Mapping[str, Any]], alpha: float = ALPHA) -> dict[str, Any]:
    """The pre-registered decision: improves, regresses, mixed or no_measurable_change."""
    from mailroom_sandbox.experiment_stats import holm

    adjusted = holm({k: float(primary[k]["p"]) for k in PRIMARY})
    better, worse = [], []
    for key in PRIMARY:
        diff = primary[key]["diff"]
        if adjusted[key] < alpha and diff:
            (better if diff * IMPROVES[key] > 0 else worse).append(key)
    call = ("mixed" if better and worse else "improves" if better else "regresses" if worse
            else "no_measurable_change")
    return {"call": call, "holm_p": adjusted, "improved": better, "worsened": worse, "alpha": alpha}


def _arm_summary(docs: Mapping[str, Mapping[str, Any]]) -> dict[str, Any]:
    c = Counter(d["outcome"] for d in docs.values())
    archived = c["correct_archive"] + c["wrong_archive"]
    costs = [d["cost"] for d in docs.values() if d["cost"] is not None]
    return {"n": len(docs), "outcomes": dict(sorted(c.items())),
            "gate_wrong_archive_rate": c["wrong_archive"] / archived if archived else None,
            "crashed": c["crashed"], "header_unseen_labels": sum(d["header_unseen"] for d in docs.values()),
            "cost_usd": sum(costs) if costs else None, "cost_docs": len(costs)}


def _judge_side(run_dir: Path, assignments: Mapping[str, str], bar: float) -> dict[str, Any]:
    from mailroom_sandbox.job import judge_policy
    from mailroom_sandbox.job.pair_report import load_arm

    records, skipped = judge_policy.records_from_arm(load_arm(run_dir), assignments, sets=DEFAULT_SETS)
    by_class: dict[str, dict[str, int]] = {}
    for r in records:
        side = "flagged" if r["verdict"] in judge_policy.FLAGGED else "complete"
        key = {("flagged", True): "disturbs", ("flagged", False): "catches",
               ("complete", True): "confirms", ("complete", False): "passes"}[(side, r["quality"] >= bar)]
        by_class.setdefault(r["class"], Counter())[key] += 1
    total: Counter[str] = Counter()
    for counts in by_class.values():
        total.update(counts)
    return {"judged": len(records), "total": dict(total), "by_class": {k: dict(v) for k, v in sorted(by_class.items())},
            "skipped": dict(sorted(skipped.items()))}


def _primary(ids: Sequence[str], a: Mapping[str, Any], b: Mapping[str, Any], *, n_perm: int, seed: int) -> dict[str, Any]:
    out = {key: _rate_test(ids, a, b, key) for key in PRIMARY[:3]}
    out["mean_score"] = _score_test(ids, a, b, n_perm=n_perm, seed=seed)
    return out


def readout(control_dir: Path, treatment_dir: Path, *, bars: Any | None = None,
            assignments: Mapping[str, str] | None = None, n_perm: int = 10_000, seed: int = 0) -> dict[str, Any]:
    """The pre-registered readout of one control/treatment pair."""
    from mailroom_sandbox.job import gate

    bars = bars or gate.load_bars()
    control_lock, treatment_lock = _lock(control_dir), _lock(treatment_dir)
    refusals = pair_refusals(control_lock, treatment_lock)
    if assignments is None:
        assignments = _assignments(control_lock)
    a, b = doc_outcomes(control_dir, bars), doc_outcomes(treatment_dir, bars)
    outside = sorted({i for i in (*a, *b) if assignments.get(i) not in DEFAULT_SETS})
    if outside:
        refusals.append(f"{len(outside)} document(s) outside dev/calibration, e.g. {outside[0]}")
    if refusals:
        raise FixValidationError("; ".join(refusals))
    ids = sorted(set(a) & set(b))
    if not ids or set(a) != set(b):
        raise FixValidationError("arms have empty or different gated document populations")
    primary = _primary(ids, a, b, n_perm=n_perm, seed=seed)
    with scoring_fix_masked():
        a_raw, b_raw = doc_outcomes(control_dir, bars), doc_outcomes(treatment_dir, bars)
    sensitivity = _primary(ids, a_raw, b_raw, n_perm=n_perm, seed=seed)
    moved = {arm: sorted(i for i in ids if (x[i]["outcome"], x[i]["score"]) != (y[i]["outcome"], y[i]["score"]))
             for arm, x, y in (("control", a, a_raw), ("treatment", b, b_raw))}
    classes: dict[str, Any] = {}
    for cls in sorted({a[i]["class"] for i in ids}):
        sub = [i for i in ids if a[i]["class"] == cls]
        classes[cls] = {k: {"control": v["control"], "treatment": v["treatment"], "diff": v["diff"], "n": v["n"]}
                        for k, v in _primary(sub, a, b, n_perm=2_000, seed=seed).items()}
    return {
        "label": "fix-validation paired readout (offline; dev/calibration only)",
        "control": control_dir.name, "treatment": treatment_dir.name, "paired_docs": len(ids),
        "only_control": sorted(set(a) - set(b)), "only_treatment": sorted(set(b) - set(a)),
        "quality_bar": bars.quality, "primary": primary, "verdict": verdict(primary),
        "arms": {"control": _arm_summary(a), "treatment": _arm_summary(b)},
        "classes": classes,
        "judge": {"control": _judge_side(control_dir, assignments, bars.quality),
                  "treatment": _judge_side(treatment_dir, assignments, bars.quality)},
        "scoring_fix": {"id": SCORING_FIX, "docs_moved": moved,
                        "verdict_without_it": verdict(sensitivity)["call"],
                        "primary_without_it": {k: {"diff": v["diff"], "p": v["p"]} for k, v in sensitivity.items()}},
        "cost_note": "measured spend only: no cost direction below a billed 1,000-document comparison",
    }


def _assignments(lock: Mapping[str, Any]) -> dict[str, str]:
    from mailroom_sandbox.experiment_splits import split_dir_of_spec

    split = split_dir_of_spec(lock.get("dataset") if isinstance(lock.get("dataset"), dict) else None)
    if split is None:
        raise FixValidationError("no committed split identifies the arms' documents; pass assignments")
    out: dict[str, str] = {}
    for line in (split / "assignments.jsonl").read_text(encoding="utf-8").splitlines():
        if line.strip():
            row = json.loads(line)
            out[str(row["id"])] = str(row.get("set") or "")
    return out


def _fmt(value: Any, spec: str = ".3f") -> str:
    return "n/a" if value is None else format(value, spec)


def render_markdown(r: Mapping[str, Any]) -> str:
    v = r["verdict"]
    lines = [f"# Fix validation: `{r['control']}` (control) vs `{r['treatment']}` (treatment)", "",
             f"Verdict: **{v['call']}** (Holm-adjusted, alpha {v['alpha']:g}); {r['paired_docs']} paired documents, "
             f"quality bar {r['quality_bar']:g}. {r['label']}.", "",
             "| Metric | n | Control | Treatment | Diff | 95% CI | p | Holm p |", "|---|---:|---:|---:|---:|---|---:|---:|"]
    for key in PRIMARY:
        m = r["primary"][key]
        ci = "n/a" if not m.get("ci95") else f"[{m['ci95'][0]:+.3f}, {m['ci95'][1]:+.3f}]"
        lines.append(f"| {key} | {m['n']} | {_fmt(m['control'])} | {_fmt(m['treatment'])} | "
                     f"{_fmt(m['diff'], '+.3f')} | {ci} | {m['p']:.4f} | {v['holm_p'][key]:.4f} |")
    lines += ["", "| Arm | Outcomes | Gate wrong-archive ratio | Crashed | Spend (USD) |", "|---|---|---:|---:|---:|"]
    for arm in ("control", "treatment"):
        s = r["arms"][arm]
        lines.append(f"| {arm} | {s['outcomes']} | {_fmt(s['gate_wrong_archive_rate'])} | {s['crashed']} | "
                     f"{_fmt(s['cost_usd'], '.4f')} |")
    lines += ["", "Judge (first verdict against the judged attempt's score; descriptive):", ""]
    for arm in ("control", "treatment"):
        j = r["judge"][arm]
        lines.append(f"- {arm}: {j['judged']} judged; {j['total']}")
    sf = r["scoring_fix"]
    lines += ["", f"{sf['id']} masked on both arms: verdict {sf['verdict_without_it']}; documents moved "
              f"control {len(sf['docs_moved']['control'])}, treatment {len(sf['docs_moved']['treatment'])}.",
              "", f"Per class (descriptive): {', '.join(r['classes'])}.", "", r["cost_note"] + "."]
    return "\n".join(lines) + "\n"
