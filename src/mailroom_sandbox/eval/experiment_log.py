"""Append-only sandbox experiment log (JSONL + markdown summary)."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from llm_dojo_scoring.experiment import append_experiment, git_snapshot, load_records, utc_now

from mailroom_sandbox.paths import reports_dir

JSONL_NAME = "experiment_log.jsonl"
MD_NAME = "experiment_log.md"


def jsonl_path() -> Path:
    return reports_dir() / JSONL_NAME


def md_path() -> Path:
    return reports_dir() / MD_NAME


def new_record(**fields: Any) -> dict[str, Any]:
    record = {
        "timestamp": utc_now(),
        "sandbox": True,
        "git": git_snapshot(),
    }
    record.update(fields)
    # An active eval-environment prompt-version selection is part of the record's
    # identity (key + sha256 + per-role map), so mutations never share a group.
    from mailroom_sandbox.prompt_versions import active_selection

    selection = active_selection()
    if selection and selection.label_for(str(record.get("task") or "")) is not None:
        label = selection.label_for(str(record.get("task") or ""))
        if record.get("prompt_version") in (None, label[0], "mailroom-default"):
            selection.stamp(record)
    # The specialist schema descriptions in force (job.schema_guide, or the unlocked default): a lock
    # records them for a locked run, but an ad-hoc eval writes no lock, so the record carries them.
    from mailroom_sandbox.schema_guide import provenance

    for key, value in provenance().items():
        record.setdefault(key, value)
    from mailroom_sandbox.eval.scoring import attach_serving_identity

    return attach_serving_identity(record)


def append(record: dict[str, Any], path: Path | None = None) -> Path:
    """Append an experiment record and regenerate its Markdown summary.

    Mutate ``record`` with the active locked generation identity when present.
    Return the JSONL path; append and summary-generation errors propagate.
    """
    from mailroom_sandbox.runtime import stamp_locked_record

    stamp_locked_record(record)
    dest = path or jsonl_path()
    written = append_experiment(record, dest)
    regenerate_markdown(dest)
    return written


def regenerate_markdown(jsonl: Path | None = None) -> Path:
    src = jsonl or jsonl_path()
    dest = src.with_suffix(".md") if src.name.endswith(".jsonl") else md_path()
    records = load_records(src) if src.is_file() else []
    lines = [
        "# Sandbox experiment log",
        "",
        "Local-variant runs only. Not a mirror of the hub experiment logs.",
        "",
        f"{len(records)} record(s).",
        "",
    ]
    for rec in records:
        name = rec.get("experiment_name") or rec.get("name") or "(unnamed)"
        scores = rec.get("scores") or {}
        headline = scores.get("exact_match")
        if headline is None:
            headline = scores.get("overall_extraction_score")
        if headline is None:
            headline = scores.get("accuracy")
        lines.append(
            f"- `{name}` · profile={rec.get('profile')} · "
            f"provider={rec.get('provider')} · serving={rec.get('serving_kind')} · "
            f"model={rec.get('model')} · "
            f"prompt={rec.get('prompt_version')} · score={headline} · "
            f"backend={rec.get('tracing_backend')}"
        )
        card = rec.get("serving_markdown")
        if not card:
            nested = rec.get("local_vs_api") or rec.get("sorter_vs_modernbert") or {}
            card = nested.get("markdown") if isinstance(nested, dict) else None
        if card:
            lines.extend(["", str(card).rstrip(), ""])
    dest.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return dest


def load() -> list[dict[str, Any]]:
    path = jsonl_path()
    if not path.is_file():
        return []
    return load_records(path)
