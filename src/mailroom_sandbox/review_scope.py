"""How much of a reviewed document a person has to look at, and the minutes it costs (HF-061).

A reviewed document whose judge verdict is ``partial``, whose class nobody doubts and whose judge
named one to K fields it does not trust (``judge_flagged_fields``, HF-061) is a *field check*: the
reviewer opens it at those fields. Every other reviewed document is a full *document* review, and
an archived one costs nothing. The scope is computed from the stored item alone, so recorded runs
without flags read as all full reviews (the offline baseline).

The minutes model is ``config/review_cost.yaml``, an assumption with no timing study behind it;
readouts show it at x0.5 and x2 (``factor``) of the reading and per-field constants.
"""
from __future__ import annotations

import functools
import hashlib
from pathlib import Path
from typing import Any, Mapping

import yaml

from mailroom_sandbox.paths import repo_root

COST_PATH = repo_root() / "config" / "review_cost.yaml"
#: The run ``confidence`` key that sets K, and its default.
MAX_FIELDS_KEY = "field_review_max_fields"
DEFAULT_MAX_FIELDS = 3
#: Review causes that put the class itself in doubt: a field check would trust a class nobody settled.
CLASS_DOUBT_CAUSES = frozenset({"classification_arbiter_escalated", "reviewer_low_confidence",
                                "reviewer_disagreement", "reviewer_ineligible_label",
                                "sorter_low_confidence", "class_conflict"})
SCOPES = ("archive", "fields", "document")


def judged_flags(pred: Mapping[str, Any]) -> list[str] | None:
    """The judge's flag list for the judged extraction, else None (no HF-061 flags recorded).

    The graph's state schema drops keys it does not declare, so the flags survive only on the judged
    attempt in ``extraction_attempt_history``: the selected attempt when it carries them, else the
    latest attempt that does. A top-level ``judge_flagged_fields`` (a stored item) wins.
    """
    if isinstance(pred.get("judge_flagged_fields"), list):
        return pred["judge_flagged_fields"]
    history = [a for a in pred.get("extraction_attempt_history") or []
               if isinstance(a, Mapping) and isinstance(a.get("judge_flagged_fields"), list)]
    if not history:
        return None
    selected = pred.get("selected_attempt")
    chosen = next((a for a in history if selected is not None and a.get("attempt_no") == selected), history[-1])
    return list(chosen["judge_flagged_fields"])


def review_scope(pred: Mapping[str, Any], *, max_fields: int = DEFAULT_MAX_FIELDS) -> tuple[str, list[str]]:
    """``("archive", [])``, ``("fields", flags)`` or ``("document", [])`` for one stored item."""
    if pred.get("stage") == "archived":
        return "archive", []
    causes = pred.get("review_causes") or []
    if isinstance(causes, str):
        causes = [causes]
    flags = judged_flags(pred)
    if (pred.get("error") or pred.get("error_message") or pred.get("judge_verdict") != "partial"
            or CLASS_DOUBT_CAUSES.intersection(causes)
            or not isinstance(flags, list) or not 1 <= len(flags) <= max_fields
            or not all(isinstance(f, str) for f in flags)):
        return "document", []
    return "fields", list(flags)


def review_minutes(scope: str, *, chars: int, schema_fields: int, flagged: int, cost: Mapping[str, Any],
                   factor: float = 1.0) -> float:
    """Estimated minutes for one item; ``factor`` scales the reading and per-field constants only."""
    if scope == "archive":
        return 0.0
    if scope == "fields":
        check = cost["field_check"]
        return check["base_minutes"] + factor * check["minutes_per_field"] * flagged
    if scope != "document":
        raise ValueError(f"unknown review scope {scope!r}")
    full = cost["full_review"]
    reading = min(max(chars, 0) / full["chars_per_minute"], full["max_reading_minutes"])
    return full["base_minutes"] + factor * (reading + full["minutes_per_field"] * schema_fields)


def load_review_cost(path: Path | None = None) -> dict[str, Any]:
    """The minutes model, with the ``sha256`` of the bytes it was read from."""
    data = (path or COST_PATH).read_bytes()
    cost = yaml.safe_load(data)
    return {**cost, "sha256": hashlib.sha256(data).hexdigest()}


@functools.lru_cache(maxsize=1)
def _registry() -> tuple[dict[str, Any], dict[str, Any]]:
    import json

    from mailroom_sandbox.subclass_fields import load_field_lists
    from mailroom_sandbox.subclass_schemas import DEFAULT_OUT

    return json.loads(DEFAULT_OUT.read_text(encoding="utf-8")), load_field_lists()


def schema_field_count(doc_class: str | None, subclass: str | None, *, cost: Mapping[str, Any] | None = None) -> int:
    """Fields a full review checks: the class's request schema narrowed and extended for the subclass."""
    registry, lists = _registry()
    entry = (registry.get("classes") or {}).get(doc_class or "")
    if not entry:
        return int((cost or load_review_cost())["default_schema_fields"])
    sub = (entry.get("subclasses") or {}).get(subclass or "") or {}
    fields = set(sub.get("output_schema_fields") or entry.get("output_schema_fields") or ())
    narrowed = ((lists.get("classes") or {}).get(doc_class) or {}).get(subclass or "") or {}
    return len((fields - set(narrowed.get("drop") or ())) | set(narrowed.get("add") or {}))


def configured_max_fields() -> int:
    """K for the running graph: the run's ``confidence.field_review_max_fields``, else 3."""
    try:
        from graph import routing  # type: ignore

        value = routing._thresholds_for({}).get(MAX_FIELDS_KEY)
    except Exception:  # noqa: BLE001 - no graph loaded (offline readouts): the default
        value = None
    return value if isinstance(value, int) and not isinstance(value, bool) and value >= 0 else DEFAULT_MAX_FIELDS
