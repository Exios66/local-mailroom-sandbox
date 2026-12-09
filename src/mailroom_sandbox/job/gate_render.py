"""Markdown rendering of a production slice gate report (``gate.md``); pure, no I/O.

``render_markdown(report)`` takes the dict ``gate.gate_report`` returns, optionally with a ``step_up``
block (``gate_compare.step_up``) or a ``rerun`` block (``gate_compare.rerun``) and a ``thresholds`` block (``gate_compare.threshold_evidence``) added
by the CLI. The first line is the verdict: ``PASS`` or ``FAIL — <reasons>``. Archive links are rendered
relative to the checkout root (``data/archive/...``), so no home path reaches the Markdown; the JSON
report keeps the real paths.
"""
from __future__ import annotations

import os
from pathlib import Path, PurePath
from typing import Any, Mapping

from mailroom_sandbox.job.pair_report import render_markdown as render_paired


def _pct(value: float | None) -> str:
    return "—" if value is None else f"{value:.3f}"


def _verdict_line(verdict: Mapping[str, Any]) -> str:
    return "PASS" if verdict["pass"] else "FAIL — " + "; ".join(verdict["reasons"])


def _rel(path: str | None) -> str | None:
    """``data/archive/...`` for a path inside a checkout's data dir; the bare name otherwise."""
    if not path:
        return None
    parts = PurePath(path).parts
    for i in range(len(parts) - 1):
        if parts[i] == "data" and parts[i + 1] in ("archive", "traces", "runtime"):
            return "/".join(parts[i:])
    return PurePath(path).name


def _link(path: str | None, out_dir: Path | None) -> str | None:
    """A link target for ``path`` that resolves from ``out_dir`` (where gate.md is written), else ``_rel``."""
    if path and out_dir is not None and PurePath(path).is_absolute():
        return Path(os.path.relpath(path, out_dir)).as_posix()
    return _rel(path)


def _class_table(report: Mapping[str, Any]) -> list[str]:
    lines = ["| Class | Gated | n | Review rate | Wrong-archive rate | Scorable / unscorable | Tokens/doc |",
             "|---|---|---|---|---|---|---|"]
    for cls, c in report["classes"].items():
        lines.append(f"| {cls} | {'yes' if c['gated'] else 'no'} | {c['n']} | {_pct(c['review_rate'])} | "
                     f"{_pct(c['wrong_archive_rate'])} | {c['scorable']} / {c['unscorable']} | "
                     f"{_pct(c['tokens_per_doc'])} |")
    return lines


def _pooled_line(report: Mapping[str, Any]) -> str:
    p, bars = report["pooled"], report["bars"]
    return (f"Pooled over the gated classes: review rate {_pct(p['review_rate'])} (Wilson 95% upper "
            f"{_pct(p['review_upper95'])}, bar {bars['review_max']:g}); wrong-archive rate "
            f"{_pct(p['wrong_archive_rate'])} (Wilson 95% upper {_pct(p['wrong_archive_upper95'])}, bar "
            f"{bars['wrong_archive_max']:g}); scorable {p['scorable']}, unscorable {p['unscorable']}; "
            f"crashes {p['crashes']}, judge_error {p['judge_errors']}.")


def _money(value: float | None) -> str:
    return "—" if value is None else f"${value:.4f}"


def _yield_line(report: Mapping[str, Any]) -> list[str]:
    """Qualifying archive yield and measured spend; absent from reports written before they were added."""
    p = report["pooled"]
    if "correct_archive_rate" not in p:
        return []
    return [f"Qualifying archive yield (correct archives over gated documents): {_pct(p['correct_archive_rate'])}; "
            f"measured spend over the gated classes {_money(p.get('cost_usd'))} (provider-reported cost, else "
            f"token-price estimate; ungated classes excluded), per qualifying archive "
            f"{_money(p.get('cost_per_qualifying_archive'))}."]


def _retry_lines(block: Mapping[str, Any]) -> list[str]:
    lines = ["## Retry benefit", "",
             f"Re-extracted documents, first attempt against the kept extraction ({block['label']}).", "",
             "| Scope | Retried | Scored | First score | Final score | Improved / worse / same | Qualifying | "
             "First met bar | Gained | Lost | Cost per qualifying |",
             "|---|---|---|---|---|---|---|---|---|---|---|"]
    for scope, b in [("pooled", block), *block["by_class"].items()]:
        lines.append(f"| {scope} | {b['docs_retried']} | {b['scored_n']} | {_pct(b['first_score'])} | "
                     f"{_pct(b['final_score'])} | {b['improved']} / {b['worse']} / {b['unchanged']} | "
                     f"{b['qualifying_archives']} | {b['first_attempt_met_quality']} | {b['gained']} | {b['lost']} | "
                     f"{_money(b['cost_per_qualifying_archive'])} |")
    return lines


def _shf015_line(report: Mapping[str, Any]) -> list[str]:
    """One line naming the archived documents SHF-015 alone made unscorable; nothing when there are none."""
    pooled = (report.get("pooled") or {}).get("unscorable_by_shf015") or 0
    by_class = {cls: c["unscorable_by_shf015"] for cls, c in report["classes"].items() if c.get("unscorable_by_shf015")}
    if not pooled and not by_class:
        return []
    where = ", ".join(f"{cls} {n}" for cls, n in by_class.items())
    return ["", f"SHF-015: {pooled} archived document(s) in the gated classes are unscorable only because a stale Hub "
                f"label was dropped (enough labels before the drop, fewer than `min_labelled` after); all classes: "
                f"{where or 'none'}. Their `labelled_raw` is in `gate.json`; "
                "see docs/scoring-hotfixes.md."]


def _shf019_line(report: Mapping[str, Any]) -> list[str]:
    """One line naming the archived documents SHF-019's header drop made unscorable; nothing when there are none."""
    pooled = (report.get("pooled") or {}).get("unscorable_by_shf019") or 0
    by_class = {cls: c["unscorable_by_shf019"] for cls, c in report["classes"].items() if c.get("unscorable_by_shf019")}
    if not pooled and not by_class:
        return []
    where = ", ".join(f"{cls} {n}" for cls, n in by_class.items())
    return ["", f"SHF-019: {pooled} archived document(s) in the gated classes are unscorable only because "
                f"correspondence header truth the text does not show was dropped; all classes: {where or 'none'}. "
                "Their `labelled_raw` and `labelled_header_unseen` are in `gate.json`; see docs/scoring-hotfixes.md."]


def _audit_lines(report: Mapping[str, Any]) -> list[str]:
    audit = report.get("audit")
    if audit is None:
        return ["Audit trail: skipped."]
    n = report["n"]
    archived = sum(1 for d in report["docs"] if d["stage"] == "archived")
    linked_archives = sum(1 for d in report["docs"] if d["stage"] == "archived" and (audit["archives"] or {}).get(d["id"]))
    linked_spans = sum(1 for v in (audit["span_ids"] or {}).values() if v)
    mirror = "present" if audit["span_mirror"] else "absent or unreadable"
    return [f"Audit trail ({'ok' if audit['ok'] else 'FAILED'}): span mirror {mirror}; "
            f"{linked_spans}/{n} documents linked to a span, {n - len(audit['missing_nodes'])}/{n} to a node log, "
            f"{linked_archives}/{archived} archived documents to an archive; "
            f"missing: spans {len(audit['missing_spans'])}, nodes {len(audit['missing_nodes'])}, "
            f"archives {len(audit['missing_archive'])}."]


def _bucket_table(report: Mapping[str, Any], out_dir: Path | None = None) -> list[str]:
    buckets = report["buckets"]
    if not buckets:
        return ["No review, wrong-archive or crashed documents."]
    lines = ["| Cause | Count | Document (archive) | Span |", "|---|---|---|---|"]
    for cause, bucket in buckets.items():
        for i, doc in enumerate(bucket["docs"]):
            archive = _link(doc.get("archive"), out_dir)
            link = f"[{doc['id']}]({archive})" if archive else f"{doc['id']} (no archive)"
            span = f"`{doc['span_id']}`" if doc.get("span_id") else "—"
            lines.append(f"| {cause if i == 0 else ''} | {bucket['count'] if i == 0 else ''} | {link} | {span} |")
    return lines


def _rerun_lines(rerun: Mapping[str, Any]) -> list[str]:
    before, after = rerun["prev_pooled"], rerun["next_pooled"]
    lines = ["## Re-run (paired, same slice)", "",
             f"`{rerun['prev']}` → `{rerun['next']}`: {rerun['shared_docs']} shared documents"
             f"{'' if rerun['same_documents'] else ' (the runs drew DIFFERENT documents)'}. Kept only when not worse.", "",
             f"Re-run verdict: {_verdict_line(rerun['verdict'])}", "",
             "| Pooled (gated) | earlier | re-run |", "|---|---|---|"]
    for key in ("wrong_archive_rate", "review_rate", "crashes", "judge_errors"):
        old, new = before.get(key), after.get(key)
        fmt = _pct if key.endswith("_rate") else str
        lines.append(f"| {key} | {fmt(old)} | {fmt(new)} |")
    lines += ["", render_paired(rerun["shared_paired"])]
    return lines


def _step_up_lines(step: Mapping[str, Any]) -> list[str]:
    new = step["new_docs_gate"]
    lines = ["## Step-up", "",
             f"`{step['prev']}` → `{step['next']}`: {len(step['new_docs'])} new documents, slices "
             f"{'nest' if step['nested'] else 'DO NOT nest'}. The step-up verdict is read on the new documents only.", "",
             f"Step-up verdict: {_verdict_line(step['verdict'])}", "", _pooled_line(new), ""]
    lines += _class_table(new)
    lines += ["", "Shared documents (diagnostic, does not decide the verdict):", "",
              render_paired(step["shared_paired"])]
    return lines


def _thresholds_lines(ev: Mapping[str, Any]) -> list[str]:
    lines = ["## Threshold evidence", "",
             f"Replay of \"archived with extraction_confidence < t goes to the judge\" (offline; {ev['label']}). "
             "Projected rates assume every caught wrong archive goes to review; the worst-case review rate "
             "assumes the judge also rejects every other judged document.", "",
             "| Scope | Archived | No confidence | t | Extra judged | Wrong caught (upper bound) | Correct disturbed "
             "| Wrong-archive rate | Review rate | Review rate (worst) |",
             "|---|---|---|---|---|---|---|---|---|---|"]
    for scope, block in (("pooled", ev["pooled"]), *ev["classes"].items()):
        base = block.get("baseline")
        if base:
            lines.append(f"| {scope} | {block['archived']} | {block['no_confidence']} | now | — | — | — "
                         f"| {_pct(base['wrong_archive_rate'])} | {_pct(base['review_rate'])} | — |")
        for i, (t, row) in enumerate(block["thresholds"].items()):
            lead = f"| {scope} | {block['archived']} | {block['no_confidence']} " if i == 0 and not base else "| | | "
            lines.append(f"{lead}| {float(t):.2f} | {row['extra_judged']} | {row['wrong_archives_caught_upper_bound']} | "
                         f"{row['correct_archives_disturbed']} | {_pct(row.get('wrong_archive_rate'))} "
                         f"| {_pct(row.get('review_rate'))} | {_pct(row.get('review_rate_if_disturbed_rejected'))} |")
    return lines


def _document_table(report: Mapping[str, Any], out_dir: Path | None = None) -> list[str]:
    """One row per document: class, outcome, score, labelled units, cause and its audit links."""
    docs = report["docs"]
    if not docs:
        return ["No documents."]
    lines = ["| Document | Class | Outcome | Score | Labelled | Cause | Archive | Span |",
             "|---|---|---|---|---|---|---|---|"]
    for doc in docs:
        archive = _link(doc.get("archive"), out_dir)
        link = f"[archive]({archive})" if archive else "—"
        span = f"`{doc['span_id']}`" if doc.get("span_id") else "—"
        lines.append(f"| {doc['id']} | {doc['class']} | {doc['outcome']} | {_pct(doc.get('score'))} "
                     f"| {doc.get('labelled', '—')} | {doc.get('cause') or '—'} | {link} | {span} |")
    return lines


def _calls_lines(calls: Mapping[str, Any]) -> list[str]:
    """Model calls per document: by agent over the run and per class, then by outcome."""
    agents = list(calls["by_agent"])
    classes = calls["by_class"]
    lines = ["## Model calls", "",
             f"{calls['calls']} calls over {calls['docs']} documents with per-agent usage: "
             f"{calls['per_doc']:.2f} per document.", "",
             "| Agent | Calls | Per document | " + " | ".join(classes) + " |",
             "|---|---:|---:|" + "---:|" * len(classes)]
    for agent in agents:
        a = calls["by_agent"][agent]
        per_class = [f"{(c['by_agent'].get(agent) or {}).get('per_doc', 0):.2f}" for c in classes.values()]
        lines.append(f"| {agent} | {a['calls']} | {a['per_doc']:.2f} | " + " | ".join(per_class) + " |")
    if calls.get("unattributed"):
        lines.append(f"| (unattributed) | {calls['unattributed']} | {calls['unattributed'] / calls['docs']:.2f} | "
                     + " | ".join(f"{c.get('unattributed', 0) / c['docs']:.2f}" for c in classes.values()) + " |")
    lines.append("| **all** | " + f"{calls['calls']} | {calls['per_doc']:.2f} | "
                 + " | ".join(f"{c['per_doc']:.2f}" for c in classes.values()) + " |")
    outcomes = ", ".join(f"{o} {b['per_doc']:.2f} ({b['docs']} docs)" for o, b in calls["by_outcome"].items())
    return lines + ["", f"Calls per document by outcome: {outcomes}."]


def render_markdown(report: Mapping[str, Any], out_dir: Path | None = None) -> str:
    """The gate report as Markdown: verdict first, then classes, pooled line, audit, buckets, optional sections.

    ``out_dir`` is where the Markdown is written; archive links are made relative to it.
    """
    verdict = report["verdict"]
    lines = [_verdict_line(verdict), "", f"# Slice gate: `{report['run_id']}` ({report['n']} documents)", ""]
    if verdict.get("warnings"):
        lines += ["## Warnings", "", *[f"- {w}" for w in verdict["warnings"]], ""]
    bars = report["bars"]
    lines += ["## Classes", "", *_class_table(report), "", _pooled_line(report), *_yield_line(report), *_shf015_line(report), *_shf019_line(report), "",
              f"Bars: quality {bars['quality']:g}, wrong-archive max {bars['wrong_archive_max']:g}, review max "
              f"{bars['review_max']:g}; per-class bars apply from n={bars['per_class_from_n']} "
              f"(this slice: {report['n']}).", "",
              "## Audit", "", *_audit_lines(report), "",
              "## Buckets", "", *_bucket_table(report, out_dir)]
    if report.get("retry_benefit"):
        lines += ["", *_retry_lines(report["retry_benefit"])]
    if report.get("calls"):
        lines += ["", *_calls_lines(report["calls"])]
    lines += ["", "## Documents", "", *_document_table(report, out_dir)]
    if report.get("step_up"):
        lines += ["", *_step_up_lines(report["step_up"])]
    if report.get("rerun"):
        lines += ["", *_rerun_lines(report["rerun"])]
    if report.get("thresholds"):
        lines += ["", *_thresholds_lines(report["thresholds"])]
    return "\n".join(lines) + "\n"
