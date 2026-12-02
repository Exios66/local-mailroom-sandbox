"""Root-cause every parked and misarchived document of a pipeline run from the judge's own requests.

A park says that a person must look; it does not say why the judge asked or whether it was right to.
For each parked or misarchived document this module joins what the judge asked for and the label
truth:

- the fields the judge named in its findings (back-quoted field names) and, with HF-061, its
  ``judge_flagged_fields``;
- the per-field scores against the labels.

It then sorts each document into one root cause:

| Code | Root cause | Meaning |
| --- | --- | --- |
| P1 | ``wrong_class`` | Parked with a wrong class: the review was needed. |
| P2 | ``classification_park`` | Parked by a classification cause only (reviewer or sorter); class right and extraction at the bar or unscored. |
| P3 | ``judge_caught_error`` | Judge park, extraction below the bar, and the judge named a field that is wrong. |
| P4 | ``judge_wrong_fields`` | Judge park, extraction below the bar, but no field the judge named is wrong: the right park for the wrong reason. |
| P5 | ``judge_false_alarm`` | Judge park, extraction at or above the bar: avoidable. |
| P6 | ``other_avoidable`` | Another cause, extraction at or above the bar. |
| P7 | ``other_needed`` | Another cause, extraction below the bar. |
| P0 | ``unscored`` | No extraction or no field truth. |
| M1 | ``misarchive_wrong_class`` | Archived with a wrong class. |
| M2 | ``misarchive_label_artifact`` | Archived below the bar only on fields with a known label or definition artifact. |
| M3 | ``misarchive_error_and_artifact`` | Both a real error and an artifact. |
| M4 | ``misarchive_judge_passed`` | A real error the judge passed. |

Each judge-named field is also graded:

- ``true``: it scored below the bar;
- ``false``: at or above the bar;
- ``unscored``: no label scores it.

That grading is how precise the judge's granular requests are, and which wrong fields it never names.
Pure functions over items and dataset rows; no model call.
"""
from __future__ import annotations

import json
import re
from collections import Counter, defaultdict
from typing import Any, Iterable, Mapping

BAR = 0.9
_FIELD = re.compile(r"`([A-Za-z_][A-Za-z0-9_]*)`")
JUDGE_CAUSE_PREFIX = "judge"
CLASSIFICATION_CAUSES = frozenset({
    "reviewer_low_confidence", "classification_disagreement", "reviewer_reclassify", "sorter_low_confidence",
})

ROOTS = {
    "P1": "wrong_class", "P2": "classification_park", "P3": "judge_caught_error", "P4": "judge_wrong_fields",
    "P5": "judge_false_alarm", "P6": "other_avoidable", "P7": "other_needed", "P0": "unscored",
    "M1": "misarchive_wrong_class", "M2": "misarchive_label_artifact", "M3": "misarchive_error_and_artifact",
    "M4": "misarchive_judge_passed",
}
#: Roots where the park was not needed: archiving the document would have been right.
AVOIDABLE = frozenset({"P2", "P5", "P6"})


def _tokens(value: Any) -> set[str]:
    return set(re.findall(r"[a-z0-9]+", json.dumps(value, default=str).lower()))


def label_artifact(doc_class: str | None, field: str, pred: Any, label: Any) -> str | None:
    """Why a low field score is a label or definition artifact rather than a reading error, or None.

    Known cases from the rc.18 devall readout:

    - correspondence ``communication_type`` and ``intent`` derive from the content subclass, which the
      specialist answers by carrier;
    - a sender or recipient label that holds only part of the extracted name (a first name) scores 0.5;
    - ``action_items`` paraphrases score 0.
    """
    if doc_class == "correspondence" and field in ("communication_type", "intent"):
        return "content_vs_carrier"
    if field in ("sender", "recipient") and label and _tokens(label) and _tokens(label) < _tokens(pred):
        return "label_is_part_of_value"
    if field == "action_items":
        return "paraphrase"
    return None


def _judged_attempt(pred: Mapping[str, Any]) -> Mapping[str, Any]:
    for attempt in reversed(pred.get("extraction_attempt_history") or []):
        if isinstance(attempt, Mapping) and attempt.get("judge_verdict"):
            return attempt
    return {}


def _findings_text(attempt: Mapping[str, Any]) -> str:
    findings = attempt.get("judge_findings")
    if isinstance(findings, list):
        return " ".join(str(f) for f in findings)
    return str(findings or "")


def diagnose_item(item: Mapping[str, Any], row: Mapping[str, Any] | None) -> dict[str, Any] | None:
    """One parked or misarchived document's root cause and judge-request grading; None otherwise."""
    pred = item.get("pred") or {}
    if not item.get("ok") or pred.get("error"):
        return None
    score = item.get("score") if isinstance(item.get("score"), Mapping) else {}
    row = row or {}
    doc_class = row.get("expected_doc_class")
    q = score.get("overall_extraction_score")
    q = q if isinstance(q, (int, float)) else None
    class_ok = score.get("class_correct", 1) >= 1
    parked = pred.get("stage") == "review"
    misarchived = not parked and (not class_ok or q is None or q < BAR)
    if not parked and not misarchived:
        return None
    fields = {k: v for k, v in (score.get("field_scores") or {}).items() if isinstance(v, (int, float))}
    extracted = pred.get("extracted_data") if isinstance(pred.get("extracted_data"), Mapping) else {}
    schema = set(extracted) - {"reasoning"}
    findings = _findings_text(_judged_attempt(pred))
    named = sorted({f for f in _FIELD.findall(findings) if f in schema})
    flagged = sorted(pred.get("judge_flagged_fields") or [])
    asked = set(named) | set(flagged)
    bad = sorted(k for k, v in fields.items() if v < BAR)
    labels = row.get("expected_fields") if isinstance(row.get("expected_fields"), Mapping) else {}
    artifacts = {k: a for k in bad if (a := label_artifact(doc_class, k, extracted.get(k), labels.get(k)))}
    causes = list(pred.get("review_causes") or [])
    judge_cause = any(str(c).startswith(JUDGE_CAUSE_PREFIX) for c in causes)
    if misarchived:
        if not class_ok:
            code = "M1"
        elif bad and len(artifacts) == len(bad):
            code = "M2"
        elif artifacts:
            code = "M3"
        else:
            code = "M4"
    elif not class_ok:
        code = "P1"
    elif causes and set(causes) <= CLASSIFICATION_CAUSES and (q is None or q >= BAR):
        code = "P2"
    elif q is None or not extracted:
        code = "P0"
    elif judge_cause:
        code = "P5" if q >= BAR else ("P3" if asked & set(bad) else "P4")
    else:
        code = "P6" if q >= BAR else "P7"
    return {
        "id": item.get("item_id"), "class": doc_class, "subclass": row.get("expected_subclass"),
        "kind": "misarchive" if misarchived else "park", "code": code, "root": ROOTS[code],
        "causes": causes, "verdict": pred.get("judge_verdict"), "score": q, "fields_below_bar": bad,
        "named": named, "flagged": flagged,
        "asked_true": sorted(asked & set(bad)),
        "asked_false": sorted(asked & {k for k, v in fields.items() if v >= BAR}),
        "asked_unscored": sorted(asked - set(fields)),
        "missed": sorted(set(bad) - asked), "artifacts": artifacts,
        "field_detail": {k: {"pred": extracted.get(k), "label": labels.get(k), "score": fields[k]} for k in bad},
        "findings": findings[:1500],
    }


def diagnose(items: Iterable[Mapping[str, Any]], rows: Mapping[str, Mapping[str, Any]]) -> list[dict[str, Any]]:
    """Every parked or misarchived document of a run, in item order."""
    out = []
    for item in items:
        diagnosed = diagnose_item(item, rows.get(str(item.get("item_id"))))
        if diagnosed:
            out.append(diagnosed)
    return out


def summarize(diagnosed: list[Mapping[str, Any]]) -> dict[str, Any]:
    """Counts by root and class, judge-request grading by class and field, and the fields it missed."""
    by_root = Counter(d["code"] for d in diagnosed)
    by_class: dict[str, Counter] = defaultdict(Counter)
    requests: dict[str, Counter] = defaultdict(Counter)
    fields: dict[tuple[str, str], Counter] = defaultdict(Counter)
    for d in diagnosed:
        cls = d["class"] or "unknown"
        by_class[cls][d["code"]] += 1
        for part in ("asked_true", "asked_false", "asked_unscored"):
            requests[cls][part] += len(d[part])
            for f in d[part]:
                fields[(cls, f)][part] += 1
        for f in d["missed"]:
            fields[(cls, f)]["missed"] += 1
    parks = [d for d in diagnosed if d["kind"] == "park"]
    return {
        "documents": len(diagnosed), "parks": len(parks), "misarchives": len(diagnosed) - len(parks),
        "avoidable_parks": sum(d["code"] in AVOIDABLE for d in parks),
        "by_root": dict(sorted(by_root.items())),
        "by_class": {c: dict(sorted(v.items())) for c, v in sorted(by_class.items())},
        "judge_requests": {c: dict(v) for c, v in sorted(requests.items())},
        "fields": [{"class": c, "field": f, **dict(v)} for (c, f), v in
                   sorted(fields.items(), key=lambda kv: (-sum(kv[1].values()), kv[0]))],
    }
