"""Production slice gate: bars, per-document outcome and pooled rates for one finished run.

Offline and deterministic (no LLM call, nothing written). Each document of a run lands in one
outcome, using the same scoring as ``job/pair_report.py`` (Dojo ``overall_extraction_score`` on
the row without the templated fields):

- ``correct_archive``: archived and scored at or above the quality bar;
- ``wrong_archive``: archived and scored below it, or archived under another class than the expected one
  (a wrong-class archive is wrong whatever the extraction scores, and counts as scorable);
- ``review``: routed to review (counts toward the review rate, never the wrong-archive rate);
- ``unscorable_archive``: archived but with fewer than ``min_labelled`` labelled fields, so no
  score is trusted (left out of the wrong-archive rate);
- ``crashed``: no item at all, or an item with an error (a run error, which fails the slice).

Every ``review``, ``wrong_archive`` and ``crashed`` status also carries one ``cause`` (see
``job/gate_causes.py``) and the report groups them in ``buckets``.

The slice passes when, pooled over the gated classes, the wrong-archive rate (wrong archives
over scorable archives) and the review rate (reviews over documents) are within the bars and
there are no crashes and no ``judge_error``. Point rates come with Wilson 95% upper bounds.
Per-class bars bite only from ``per_class_from_n`` documents (counted over the whole slice, every
class); below that they are diagnostic.

Rates and what they divide: ``review_rate`` is reviews over all documents of the pool;
``wrong_archive_rate`` is wrong archives over scorable archives; ``correct_archive_rate`` (per class,
reporting only, and pooled as the qualifying archive yield) is correct archives over all documents. Crashes and ``judge_error`` count slice-wide,
``merger_agreement`` included: they are harness faults, not quality. Rates use the gated classes only.

Entity-labelled contracts and mergers use their schema headline (SHF-021 / SHF-020), so their
labelled count follows those fields. CUAD-only and MAUD-only rows count their categories or
questions, and only when at least one carries gold; see ``labelled_count``.

The gate never passes blind: gated archives with none scorable fail ("no scorable archives", also
per gated class once per-class bars apply). A share of unscorable gated archives above
``_UNSCORABLE_WARN`` adds a ``verdict["warnings"]`` entry; warnings never change ``pass``.

The audit trail is a hard requirement (``job/gate_audit.py``): every document needs spans in the
local span mirror and a node log, and every archived document its archive directory. Each failure
kind is a failing verdict reason and the report's ``audit`` block lists the documents; ``buckets``
entries carry the document's real ``archive`` path, run-level ``trace_id`` and own ``span_id`` (``None`` when it has none).
``gate_report`` finds the traces and archive from the run dir's checkout (``<root>/data/...``);
a run dir outside that layout fails with "audit trail not located" unless ``traces_dir`` and
``archive_dir`` are passed, or ``audit=False`` (no audit block, unlinked buckets).
Design: ``docs/design/specs/2026-11-16-production-slice-gate-design.md``.
"""
from __future__ import annotations

import json
import math
from collections import defaultdict
from dataclasses import asdict, dataclass, fields
from pathlib import Path
from typing import Any, Collection, Mapping

import yaml

from mailroom_sandbox.eval.extraction_scope import is_empty_gt, scope_extraction_pair
from mailroom_sandbox.job.pair_report import (
    TEMPLATED_FIELDS,
    _fields,
    _jsonl,
    _score,
    load_arm,
    without_fields,
)
from mailroom_sandbox.paths import config_dir

DEFAULT_BARS_PATH = "production/bars.yaml"
# Not labels: annotation metadata kept on corporate rows so Dojo can tell absence from unlabelled,
# and the evidence columns, which Dojo drops rather than scores (``peel_non_extraction_fields``).
_NOT_LABELS = frozenset({"gt_presence", "label_evidence", "topic_evidence", "sentiment_evidence"})
_Z95 = 1.96
_UNSCORABLE_WARN = 0.25
# Classes the Dojo scores on one label field (a dict of category or question to gold) instead of
# per-field values; that field is not in the live extraction schema, so field scoping drops it.
_UNIT_FIELD = {"contract": "cuad_clause_labels", "merger_agreement": "maud_clause_labels"}


def scored_fields(doc_class: str) -> frozenset[str] | None:
    """The fields the Dojo scores for ``doc_class`` (its extraction schema), or None if unregistered.

    Corpus annotations such as ``content_topic``, ``sentiment_label`` and ``sentiment_score`` ride
    on the rows but are not in the schema, so the Dojo never scores them. Counting them as labels
    made a correspondence row scored on ``intent`` alone look like a four-label row.

    Corporate records add every subclass entity field (``trustee``, ``registered_agent``, ...):
    the Dojo scores one wherever the row labels it, so a row with one core label and labelled
    subclass fields is scorable, as its score is.

    SHF-025: while it is current, a class's sandbox schema extensions (merger ``agreement_date``)
    are scored on the headline, so they count too.
    """
    import mailroom_sandbox.eval.scoring  # noqa: F401 - puts the selected Dojo on the path
    from llm_dojo_scoring.schemas.doc_classes import field_names

    from mailroom_sandbox import schema_extensions
    from mailroom_sandbox import scoring_hotfixes as sh

    try:
        names = frozenset(field_names(doc_class))
    except KeyError:
        return None
    if sh.enabled("SHF-025"):
        names |= frozenset(schema_extensions.field_types(doc_class))
    if doc_class == "corporate_record":
        from llm_dojo_scoring.schemas.corporate_record_schema import all_entity_field_types

        names |= frozenset(all_entity_field_types())
    return names


@dataclass(frozen=True)
class Bars:
    quality: float = 0.90
    wrong_archive_max: float = 0.02
    review_max: float = 0.05
    gated: tuple[str, ...] = ("contract", "corporate_record", "correspondence", "insurance_claim")
    min_labelled: int = 2
    per_class_from_n: int = 500
    # From per_class_from_n, a gated class needs this many scorable archives, or its per-class rates
    # are not evidence (corporate records are mostly unscorable: llm-dojo-scoring#164).
    min_scorable_per_class: int = 20


class _UniqueKeyLoader(yaml.SafeLoader):
    """A safe loader that refuses a repeated mapping key (the bars are the pass/fail policy)."""

    def construct_mapping(self, node, deep=False):  # type: ignore[override]
        seen: set[Any] = set()
        for key_node, _ in node.value:
            key = self.construct_object(key_node, deep=deep)
            if key in seen:
                raise ValueError(f"duplicate bar key {key!r} at line {key_node.start_mark.line + 1}")
            seen.add(key)
        return super().construct_mapping(node, deep=deep)


def load_bars(path: Path | None = None) -> Bars:
    """Bars from ``path`` (default ``config/production/bars.yaml``); unknown or repeated keys are an error."""
    path = Path(path) if path else config_dir() / DEFAULT_BARS_PATH
    try:
        raw = yaml.load(path.read_text(encoding="utf-8"), Loader=_UniqueKeyLoader) or {}  # noqa: S506  # nosec B506 — SafeLoader subclass
    except ValueError as exc:
        raise ValueError(f"{path}: {exc}") from None
    known = {f.name for f in fields(Bars)}
    unknown = sorted(set(raw) - known)
    if unknown:
        raise ValueError(f"{path}: unknown bar key(s) {unknown}; known: {sorted(known)}")
    if "gated" in raw:
        raw["gated"] = tuple(raw["gated"])
    return Bars(**raw)


def _blank(value: Any) -> bool:
    """Absence, not a stated fact: empty values and strings that spell an empty list or dict."""
    if is_empty_gt(value):
        return True
    if isinstance(value, str) and value.strip() in ("[]", "{}", "null"):
        return True
    return False


def _has_gold(value: Any) -> bool:
    """A category's gold: a non-empty span list, or for MAUD a mapping with some non-blank part."""
    if isinstance(value, Mapping):
        return any(not _blank(v) for v in value.values())
    return not _blank(value)


def _unit_labels(value: Any) -> dict[str, Any]:
    """The label dict of a CUAD/MAUD field, parsing the JSON string E3 rows store; ``{}`` if unusable."""
    if isinstance(value, str):
        try:
            value = json.loads(value) if value.strip() else {}
        except json.JSONDecodeError:
            return {}
    return dict(value) if isinstance(value, Mapping) else {}


def cuad_unlabeled(row: Mapping[str, Any], doc_class: str) -> bool:
    """SHF-016 applies: a contract whose CUAD map names no category, scored on its field labels."""
    if doc_class != "contract":
        return False
    from mailroom_sandbox import scoring_hotfixes as sh
    from mailroom_sandbox.eval.cuad_scoring import gt_categories

    return sh.enabled("SHF-016") and not gt_categories(_unit_labels(_fields(row).get(_UNIT_FIELD["contract"])))


def scored_extensions(doc_class: str, pred: Mapping[str, Any] | None) -> frozenset[str] | None:
    """SHF-025: the sandbox schema extension fields the headline scores for this prediction.

    Read as the scorer reads it (``scoring_hotfixes.requested_extensions``): the stored result's
    ``schema_extensions_requested`` record, or on an older row the key's presence in the extraction.
    None without a prediction (corpus selection before a run), where every extension label counts.
    """
    if not isinstance(pred, Mapping):
        return None
    from mailroom_sandbox import scoring_hotfixes as sh

    extracted = pred.get("extracted_data")
    predicted, _ = scope_extraction_pair(doc_class, dict(extracted) if isinstance(extracted, Mapping) else {}, {})
    return sh.requested_extensions(doc_class, pred.get(sh.EXTENSIONS_REQUESTED), predicted)


def requested_scope(doc_class: str, pred: Mapping[str, Any] | None) -> frozenset[str] | None:
    """SHF-035: the fields the headline scores for a core row's stored prediction, or None.

    Read as the scorer reads it (``scoring_hotfixes.requested_fields``): the stored result's
    ``schema_fields_requested`` record with its ``core_fields`` marker, plus the class's clause track,
    or the true class's core when its stored ``schema_fields_class`` is another class. None for a full-schema row, without a prediction (corpus selection) or while SHF-035 is not
    current, where every label counts as before.
    """
    if not isinstance(pred, Mapping):
        return None
    from mailroom_sandbox import scoring_hotfixes as sh

    if not sh.enabled("SHF-035"):
        return None
    return sh.requested_fields(doc_class, pred.get(sh.FIELDS_REQUESTED), pred.get(sh.CORE_MARKER_KEY),
                               pred.get(sh.FIELDS_CLASS))


def unit_scored(row: Mapping[str, Any], doc_class: str, pred: Mapping[str, Any] | None = None) -> bool:
    """The row's headline is one unit-label score (CUAD F1, MAUD accuracy), so no field is lowest.

    False for the per-field classes, for a contract SHF-016 scores on its fields or that labels its
    entity schema (SHF-021), and for a merger that labels its subclass schema (SHF-020). The label count, the miss type and the primary cause
    all ask this, so they agree with the headline. ``pred`` (the stored prediction) decides whether a
    labelled extension field counts toward the merger schema: only where SHF-025 scores it; and, for a
    core row (SHF-035), whether an entity label counts toward either schema: only a requested one.
    """
    if doc_class not in _UNIT_FIELD:
        return False
    from mailroom_sandbox import scoring_hotfixes as sh

    if doc_class == "contract":
        return not cuad_unlabeled(row, doc_class) and not (sh.enabled("SHF-021") and _contract_schema_labelled(row, pred))
    return not (sh.enabled("SHF-020") and _merger_schema_labelled(row, pred))


def labelled_count(row: Mapping[str, Any], doc_class: str, *, hotfixed: bool = True,
                   drop_unseen_headers: bool = True, pred: Mapping[str, Any] | None = None) -> int:
    """Labelled units of a row: what the Dojo scores it on, after dropping the templated fields.

    Contracts (``cuad_clause_labels``) and mergers (``maud_clause_labels``) are scored on that one
    field: the count is its number of categories (the scored universe) when at least one carries
    gold, else 0. SHF-016: a contract whose CUAD map names no category is scored on its field
    labels instead, so it counts them as other classes do. SHF-020: a merger that labels a subclass
    entity field is scored on its schema, so it counts its entity labels (MAUD excluded) the same way.
    Other classes count non-empty expected
    values after class scoping. SHF-015: a
    stale Hub label no overlay supplied (a heuristic ``intent``) is no label, as the headline
    score does not score it (``docs/scoring-hotfixes.md``). SHF-019: neither is a correspondence
    header label the text does not show. ``hotfixed=False`` counts with no SHF-015 or SHF-019 drop:
    ``_status`` records that as ``labelled_raw`` beside it, to attribute an unscorable document to
    those drops. SHF-016 is not part of that switch (it decides which labels exist to count, not
    which are dropped), so a contract without a CUAD map counts its field labels either way.
    ``drop_unseen_headers=False`` applies SHF-015 only (``_status`` records the difference as
    ``labelled_header_unseen``). SHF-025: given the stored prediction (``pred``), a sandbox schema
    extension label counts only where the headline scores it (the extraction was asked for the
    field, :func:`scored_extensions`); without one it counts, as for corpus selection. SHF-035: a core
    row's stored prediction counts only its requested labels and its clause track
    (:func:`requested_scope`), with or without ``hotfixed``, as the headline scores only those.
    """
    from mailroom_sandbox import schema_extensions
    from mailroom_sandbox import scoring_hotfixes as sh

    unit_field = _UNIT_FIELD.get(doc_class)
    merger_schema = doc_class == "merger_agreement" and not unit_scored(row, doc_class, pred)
    if unit_field and unit_scored(row, doc_class, pred):
        labels = _unit_labels(_fields(row).get(unit_field))
        return len(labels) if any(_has_gold(v) for v in labels.values()) else 0
    raw = _fields(row)
    stale: dict[str, str] = {}
    if hotfixed and sh.enabled("SHF-015"):
        _, stale = sh.drop_stale_hub_truth(doc_class, raw, sh.overlay_fields(row))
    unseen: list[str] = []
    if hotfixed and drop_unseen_headers and sh.enabled("SHF-019"):
        _, unseen = sh.drop_unseen_header_truth(doc_class, row.get("id"), raw, row.get("doc_text"))
    _, expected = scope_extraction_pair(doc_class, {}, raw)
    drop = {*TEMPLATED_FIELDS.get(doc_class, ()), *stale, *unseen}
    if merger_schema:  # SHF-020: the schema headline scores entity fields; MAUD is reported beside it
        drop |= {"maud_clauses", "maud_clause_labels"}
    if doc_class == "contract" and sh.enabled("SHF-021") and _contract_schema_labelled(row, pred):
        drop |= set(sh.CUAD_KEYS)  # SHF-021: the entity schema headline; CUAD is reported beside it
    extensions = scored_extensions(doc_class, pred)
    if extensions is not None:  # SHF-025: an extension label the headline does not score is no label
        drop |= set(schema_extensions.field_types(doc_class)) - extensions
    scored = scored_fields(doc_class)
    requested = requested_scope(doc_class, pred)
    return sum(1 for key, value in expected.items()
               if key not in drop and key not in _NOT_LABELS and not _blank(value)
               and (scored is None or key in scored) and (requested is None or key in requested))


def _request_record(pred: Mapping[str, Any]) -> dict[str, Any]:
    """The prediction's request records, carried to a re-scored earlier extraction of it.

    SHF-025's ``schema_extensions_requested`` and SHF-035's ``schema_fields_requested`` with its
    ``core_fields`` marker and ``schema_fields_class``, each only where the prediction has it, so an
    earlier attempt of a core row is scored on the same requested fields as the extraction the run kept.
    """
    from mailroom_sandbox import scoring_hotfixes as sh

    return {key: pred[key] for key in (sh.EXTENSIONS_REQUESTED, sh.FIELDS_REQUESTED, sh.CORE_MARKER_KEY,
                                       sh.FIELDS_CLASS)
            if key in pred}


def _schema_truth(row: Mapping[str, Any], doc_class: str, pred: Mapping[str, Any] | None) -> Mapping[str, Any]:
    """The truth an entity-schema headline is asked of: a core row's requested labels only (SHF-035)."""
    fields = _fields(row)
    requested = requested_scope(doc_class, pred)
    return fields if requested is None else {k: v for k, v in fields.items() if k in requested}


def _contract_schema_labelled(row: Mapping[str, Any], pred: Mapping[str, Any] | None = None) -> bool:
    from mailroom_sandbox.eval.scoring import contract_schema_labelled

    return contract_schema_labelled(_schema_truth(row, "contract", pred))


def _merger_schema_labelled(row: Mapping[str, Any], pred: Mapping[str, Any] | None = None) -> bool:
    from mailroom_sandbox.eval.scoring import merger_schema_labelled

    return merger_schema_labelled(_schema_truth(row, "merger_agreement", pred),
                                  scored_extensions("merger_agreement", pred))


def _wilson_upper(k: int, n: int) -> float | None:
    if n <= 0:
        return None
    p, z2 = k / n, _Z95 * _Z95
    centre = p + z2 / (2 * n)
    spread = _Z95 * math.sqrt(p * (1 - p) / n + z2 / (4 * n * n))
    return min(1.0, (centre + spread) / (1 + z2 / n))


def _rate(k: int, n: int) -> float | None:
    return k / n if n else None


def is_wrong_class(expected_class: str, pred: Mapping[str, Any]) -> bool:
    """Whether the prediction names a class other than the expected one (never when it names none)."""
    # Exact comparison after lowercasing, with no alias map: a future class alias must be added here.
    got = str(pred.get("doc_type") or "").strip().lower()
    return bool(got) and got != str(expected_class).strip().lower()


def _judge_reask_counts(raw: Any) -> dict[str, dict[str, int]]:
    """A pipeline result's ``judge_reasks`` as plain ints: ``{judge: {"asked", "recovered", "parked"}}``."""
    out: dict[str, dict[str, int]] = {}
    for judge, counts in raw.items():
        if not isinstance(counts, Mapping):
            continue
        try:
            out[str(judge)] = {key: _reask_count(counts.get(key)) for key in ("asked", "recovered", "parked")}
        except (TypeError, ValueError, OverflowError):
            continue  # a hand-edited or corrupt count: skip that judge, never raise out of the gate
    return out


def _reask_count(value: Any) -> int:
    """A non-negative whole count; a negative, fractional or boolean value is corrupt (ValueError)."""
    if value is None:
        return 0
    if isinstance(value, bool) or (isinstance(value, float) and not value.is_integer()):
        raise ValueError(f"not a whole count: {value!r}")
    count = int(value)
    if count < 0:
        raise ValueError(f"negative count: {value!r}")
    return count


def _judge_reask_block(reasked: list[Mapping[str, Any]]) -> dict[str, Any]:
    """Totals of the documents whose judge was re-asked: per judge and overall.

    Every re-ask ends as ``recovered`` (the second answer parsed), ``parked`` (it did not parse either, so
    the judge raised and the document went to review as a ``judge_error``) or ``errored`` (the second call
    itself raised, a transport error or the call guard's refusal: no parse outcome, and HF-012 may have
    re-run the node), so ``asked = recovered + parked + errored``.
    """
    by_judge: dict[str, dict[str, int]] = {}
    for status in reasked:
        for judge, counts in status["judge_reasks"].items():
            total = by_judge.setdefault(judge, {"asked": 0, "recovered": 0, "parked": 0, "errored": 0})
            for key in ("asked", "recovered", "parked"):
                total[key] += counts[key]
            total["errored"] += max(0, counts["asked"] - counts["recovered"] - counts["parked"])
    totals = {key: sum(c[key] for c in by_judge.values()) for key in ("asked", "recovered", "parked", "errored")}
    return {"documents": len(reasked), **totals, "by_judge": dict(sorted(by_judge.items())),
            "docs": [s["id"] for s in reasked]}


def _governor_fields(out: dict[str, Any], pred: Mapping[str, Any]) -> None:
    """The loop governor's marks on a result (phase 2): its stop, a linked duplicate, skipped sorter retries."""
    stop = pred.get("governor_stop")
    if isinstance(stop, Mapping) and stop.get("reason"):
        out["governor_stop"] = {"reason": str(stop["reason"]), "outcome": str(stop.get("outcome") or "")}
    duplicate = pred.get("duplicate_of")
    if isinstance(duplicate, Mapping) and duplicate.get("kind"):
        out["duplicate_of"] = str(duplicate["kind"])
    skips = pred.get("governor_skips")
    if isinstance(skips, Mapping) and _reask_count(skips.get("classify_retry")):
        out["governor_skips"] = _reask_count(skips.get("classify_retry"))


def _governor_block(statuses: list[dict[str, Any]]) -> dict[str, Any]:
    stops: dict[str, dict[str, int]] = {}
    duplicates: dict[str, int] = {}
    for s in statuses:
        if "governor_stop" in s:
            by_outcome = stops.setdefault(s["governor_stop"]["reason"], {})
            by_outcome[s["governor_stop"]["outcome"]] = by_outcome.get(s["governor_stop"]["outcome"], 0) + 1
        if "duplicate_of" in s:
            duplicates[s["duplicate_of"]] = duplicates.get(s["duplicate_of"], 0) + 1
    return {"stops": {r: dict(sorted(o.items())) for r, o in sorted(stops.items())},
            "duplicates": dict(sorted(duplicates.items())),
            "skipped_classify_retries": sum(int(s.get("governor_skips") or 0) for s in statuses),
            "docs": [s["id"] for s in statuses
                     if "governor_stop" in s or "duplicate_of" in s or "governor_skips" in s]}


def _evidence_fields(out: dict[str, Any], pred: Mapping[str, Any]) -> None:
    """HF-029's marks on a finished extraction (``job.evidence_check``): items dropped per field, a skipped read."""
    extracted = pred.get("extracted_data")
    if not isinstance(extracted, Mapping):
        return
    record = extracted.get("_evidence_dropped")
    if isinstance(record, Mapping):
        dropped = {str(f): len(v) for f, v in sorted(record.items()) if isinstance(v, list) and v}
        if dropped:
            out["evidence_dropped"] = dropped
    if extracted.get("_evidence_skipped") in ("would_empty", "pages"):
        out["evidence_skipped"] = str(extracted["_evidence_skipped"])


def _evidence_block(statuses: list[dict[str, Any]]) -> dict[str, Any]:
    dropped: dict[str, int] = {}
    skipped: dict[str, int] = {}
    by_class: dict[str, dict[str, int]] = {}
    for s in statuses:
        if s.get("evidence_skipped"):
            skipped[s["evidence_skipped"]] = skipped.get(s["evidence_skipped"], 0) + 1
        for f, n in (s.get("evidence_dropped") or {}).items():
            dropped[f] = dropped.get(f, 0) + n
            cls = by_class.setdefault(s["class"], {})
            cls[f] = cls.get(f, 0) + n
    return {"dropped": dict(sorted(dropped.items())),
            "skipped": dict(sorted(skipped.items())),
            "by_class": {c: dict(sorted(v.items())) for c, v in sorted(by_class.items())},
            "docs": [s["id"] for s in statuses if "evidence_dropped" in s or "evidence_skipped" in s]}


# --- phase 4: the judge block (judge: section, ``judge_record``) -------------------------------------------

#: Agents whose calls are judge-related (ruling 17), beside the judge-ordered re-extractions.
JUDGE_AGENTS = ("judge", "arbiter")


def _agent_calls(item: Mapping[str, Any], agents: Collection[str]) -> int:
    usage = item.get("usage_by_agent") or {}
    return sum(_reask_count((usage.get(a) or {}).get("calls")) for a in agents if isinstance(usage, Mapping))


def judge_retries(pred: Mapping[str, Any], nodes: Collection[Mapping[str, Any]] = ()) -> int:
    """Re-extractions a judge (or the vendored arbiter) ordered: retry_extract visits, else retry rulings."""
    visits = sum(1 for n in nodes or () if n.get("node") == "retry_extract")
    if visits:
        return visits
    return sum(1 for r in pred.get("judge_rulings") or () if isinstance(r, Mapping) and r.get("ruling") == "retry_fields")


def judge_related_calls(item: Mapping[str, Any], pred: Mapping[str, Any], nodes: Collection[Mapping[str, Any]] = ()) -> int:
    """Judge, arbiter and judge-ordered re-extraction calls of one document (ruling 17)."""
    return _agent_calls(item, JUDGE_AGENTS) + judge_retries(pred, nodes)


def _calls_block(doc_pairs: Collection[tuple[Mapping[str, Any], Mapping[str, Any]]]) -> dict[str, Any] | None:
    """Model calls per document by agent, class and outcome, from each item's ``usage_by_agent``.

    ``unattributed`` is the item's ``llm_calls`` beyond its agent slots (calls the per-agent capture
    did not see), never spread over agents. ``None`` when no item recorded per-agent usage.
    """
    rows = []
    for doc, status in doc_pairs:
        item = doc.get("item") or {}
        usage = item.get("usage_by_agent")
        if not isinstance(usage, Mapping) or not usage:
            continue
        agents = {str(a): _reask_count((slot or {}).get("calls")) for a, slot in usage.items()
                  if isinstance(slot, Mapping)}
        total = _reask_count(item.get("llm_calls"))
        rows.append((status, agents, max(total - sum(agents.values()), 0)))
    if not rows:
        return None

    def summarize(group: list[tuple[Mapping[str, Any], dict[str, int], int]]) -> dict[str, Any]:
        n = len(group)
        by_agent: dict[str, int] = defaultdict(int)
        for _, agents, _extra in group:
            for agent, calls in agents.items():
                by_agent[agent] += calls
        unattributed = sum(extra for _, _, extra in group)
        total = sum(by_agent.values()) + unattributed
        return {"docs": n, "calls": total, "per_doc": round(total / n, 3),
                "by_agent": {a: {"calls": c, "per_doc": round(c / n, 3)}
                             for a, c in sorted(by_agent.items(), key=lambda kv: (-kv[1], kv[0])) if c},
                **({"unattributed": unattributed} if unattributed else {})}

    by_class: dict[str, list] = defaultdict(list)
    by_outcome: dict[str, list] = defaultdict(list)
    for row in rows:
        by_class[str(row[0].get("class"))].append(row)
        by_outcome[str(row[0].get("outcome"))].append(row)
    return {**summarize(rows),
            "by_class": {cls: summarize(group) for cls, group in sorted(by_class.items())},
            "by_outcome": {out: summarize(group) for out, group in sorted(by_outcome.items())}}


def doc_cost(item: Mapping[str, Any]) -> float | None:
    """The document's USD cost: the provider's reported cost, else its usage priced per agent model."""
    reported = item.get("reported_cost_usd")
    if isinstance(reported, (int, float)) and not isinstance(reported, bool):
        return float(reported)
    from mailroom_sandbox.job.metrics import call_cost, item_calls_cost

    usage = item.get("usage_by_agent") or {}
    named = [{str(m) for m in slot.get("models") or [] if m}
             for slot in (usage.values() if isinstance(usage, Mapping) else ())
             if isinstance(slot, Mapping) and slot.get("calls")]
    models = set().union(*named)
    if (len(models) == 1 and all(names == models for names in named)
            and isinstance(item.get("call_usage"), list) and item["call_usage"]):
        # One model, named by every slot with calls: each call at its own tier and cache rates, not
        # each slot at its average call's tier. A slot without a model name may have run on another
        # model, so the per-slot path (which cannot price it) decides.
        cost, _ = item_calls_cost(next(iter(models)), item)
        if cost is not None:
            return cost
    total = 0.0
    for slot in usage.values() if isinstance(usage, Mapping) else ():
        models = slot.get("models") or []
        if not slot.get("calls"):
            continue
        cost = call_cost(models[0] if models else None, slot.get("prompt_tokens") or 0,
                         slot.get("completion_tokens") or 0, calls=int(slot["calls"]))
        if cost is None:
            return None
        total += cost
    return total if usage else None


def _fix_accuracy(row: Mapping[str, Any], fixes: list[Mapping[str, Any]]) -> tuple[int, int]:
    """Verified fixes on labelled fields scored against the truth: ``(right, wrong)`` (ruling 16).

    The truth is the headline's: a Hub label SHF-015 drops as stale (a heuristic ``intent``, a
    templated title) is no label here either, so a fix to that field is not scored; nor is a fix to a
    correspondence header label SHF-019 leaves out because the text does not show it.
    """
    from mailroom_sandbox import scoring_hotfixes as sh
    from mailroom_sandbox.job.gate_causes import ScorerError, _field_scores

    stale: dict[str, str] = {}
    if sh.enabled("SHF-015"):
        _, stale = sh.drop_stale_hub_truth(str(row.get("expected_doc_class")), _fields(row), sh.overlay_fields(row))
    unseen: list[str] = []
    if sh.enabled("SHF-019"):
        _, unseen = sh.drop_unseen_header_truth(str(row.get("expected_doc_class")), row.get("id"), _fields(row),
                                                row.get("doc_text"))
    right = wrong = 0
    for fix in fixes:
        if fix["field"] in stale or fix["field"] in unseen:
            continue
        try:
            scores = _field_scores(row, {"extracted_data": {fix["field"]: fix.get("value")}})
        except ScorerError:
            continue
        if fix["field"] in scores:
            if scores[fix["field"]] >= 0.999:
                right += 1
            else:
                wrong += 1
    return right, wrong


def _judge_fields(out: dict[str, Any], doc: Mapping[str, Any], pred: Mapping[str, Any], bars: Bars) -> None:
    """A judged document's record (rulings, fixes, scores before and after the judge, calls, cost)."""
    rulings = [r for r in pred.get("judge_rulings") or () if isinstance(r, Mapping)]
    if not rulings:
        return
    row, item = doc["row"], doc.get("item") or {}
    fixes = [f for r in rulings for f in r.get("fixes") or () if isinstance(f, Mapping)]
    verified = [f for f in fixes if f.get("verified")]
    # An accept and a retry write their verified fixes (HF-025, correcting_judge.APPLIES_FIXES); a review
    # ruling's are not applied.
    from mailroom_sandbox.correcting_judge import APPLIES_FIXES

    applied = [f for r in rulings if r.get("ruling") in APPLIES_FIXES for f in r.get("fixes") or ()
               if isinstance(f, Mapping) and f.get("verified")]
    scorable = out["labelled"] >= bars.min_labelled
    scored_row = without_fields(row, TEMPLATED_FIELDS.get(out["class"], ()))
    before = pred.get("before_judge")
    right, wrong = _fix_accuracy(row, applied) if scorable else (0, 0)
    out["judge"] = {
        "rulings": [[int(r.get("pass") or 0), str(r.get("ruling") or "")] for r in rulings],
        "proposed": len(fixes), "verified": len(verified), "applied": len(applied),
        "rejected": dict(sorted(defaultdict_count(str(f.get("why")) for f in fixes if not f.get("verified")).items())),
        "right": right, "wrong": wrong,
        "corrected": bool(pred.get("judge_corrected")),
        "retries": sum(1 for r in rulings if r.get("ruling") == "retry_fields"),
        "score_before": (_score(scored_row, {**_request_record(pred), "extracted_data": before})
                         if scorable and isinstance(before, Mapping) else None),
        "score_after": _score(scored_row, pred) if scorable else None,
        "calls": _reask_count(item.get("llm_calls")),
        "judge_calls": judge_related_calls(item, pred, doc.get("nodes") or ()),
        "cost": doc_cost(item),
        "cached_tokens": _reask_count(item.get("cached_tokens")) if item.get("cached_tokens") is not None else None,
        "conflict": bool(pred.get("judge_conflict")),
    }


def defaultdict_count(keys: Any) -> dict[str, int]:
    counts: dict[str, int] = {}
    for key in keys:
        counts[key] = counts.get(key, 0) + 1
    return counts


def _mean(values: list[float]) -> float | None:
    return sum(values) / len(values) if values else None


def _judge_block(statuses: list[dict[str, Any]]) -> dict[str, Any] | None:
    judged = [s for s in statuses if "judge" in s]
    if not judged:
        return None
    rulings: dict[str, dict[str, int]] = {}
    rejected: dict[str, int] = {}
    for s in judged:
        for pass_no, kind in s["judge"]["rulings"]:
            rulings.setdefault(kind, {})[str(pass_no)] = rulings.get(kind, {}).get(str(pass_no), 0) + 1
        for why, n in s["judge"]["rejected"].items():
            rejected[why] = rejected.get(why, 0) + n
    paired = [s["judge"] for s in judged if s["judge"]["score_before"] is not None and s["judge"]["score_after"] is not None]
    costs: dict[str, list[float]] = {}
    for s in judged:
        if s["judge"]["cost"] is not None:
            costs.setdefault(s["class"], []).append(s["judge"]["cost"])
    cached = [s["judge"]["cached_tokens"] for s in judged if s["judge"]["cached_tokens"] is not None]
    archived = [s for s in judged if s["outcome"] in ("correct_archive", "wrong_archive")]
    stops: dict[str, int] = {}
    for s in judged:
        if "governor_stop" in s:
            stops[s["governor_stop"]["reason"]] = stops.get(s["governor_stop"]["reason"], 0) + 1
    return {
        "docs_judged": len(judged),
        "rulings": {k: dict(sorted(v.items())) for k, v in sorted(rulings.items())},
        "fixes": {"proposed": sum(s["judge"]["proposed"] for s in judged),
                  "verified": sum(s["judge"]["verified"] for s in judged),
                  "applied": sum(s["judge"]["applied"] for s in judged),
                  "rejected": dict(sorted(rejected.items())),
                  "right": sum(s["judge"]["right"] for s in judged), "wrong": sum(s["judge"]["wrong"] for s in judged)},
        "judge_corrected": sum(s["judge"]["corrected"] for s in judged),
        "retries": sum(s["judge"]["retries"] for s in judged),
        # Scores that include judge fixes are labelled "after judge" (spec "How we will measure it").
        "scores_label": "after judge", "scored_n": len(paired),
        "score_before": _mean([j["score_before"] for j in paired]),
        "score_after": _mean([j["score_after"] for j in paired]),
        "calls_per_judged_doc": _mean([float(s["judge"]["calls"]) for s in judged]),
        "judge_related_calls_per_judged_doc": _mean([float(s["judge"]["judge_calls"]) for s in judged]),
        "cost_per_judged_doc": {cls: _mean(v) for cls, v in sorted(costs.items())},
        **({"cached_prompt_tokens": sum(cached)} if cached else {}),
        "review_rate": _rate(sum(s["outcome"] == "review" for s in judged), len(judged)),
        "wrong_archive_rate": _rate(sum(s["outcome"] == "wrong_archive" for s in archived), len(archived)),
        "crashes": sum(s["outcome"] == "crashed" for s in judged),
        "matter_conflicts": sum(s["judge"]["conflict"] for s in judged),
        "governor_stops": dict(sorted(stops.items())),
        "docs": [s["id"] for s in judged],
    }


def _status(doc: Mapping[str, Any], bars: Bars) -> dict[str, Any]:
    row, item = doc["row"], doc.get("item")
    doc_class = str(row.get("expected_doc_class"))
    # SHF-025: the stored prediction says which extension labels the headline scores (a crashed
    # document without one counts them, as before).
    stored = item.get("pred") if isinstance(item, Mapping) else None
    stored = stored if isinstance(stored, Mapping) else None
    out: dict[str, Any] = {"id": str(row.get("id")), "class": doc_class, "stage": "crashed", "score": None,
                           "scorable": False, "outcome": "crashed", "tokens": 0, "judge_error": False,
                           "labelled": labelled_count(row, doc_class, pred=stored)}
    # SHF-015: the count before the stale-label drop, recorded only when the drop changed it, so a
    # class that fell below min_labelled shows which documents moved and by how much.
    raw_labelled = labelled_count(row, doc_class, hotfixed=False, pred=stored)
    if raw_labelled != out["labelled"]:
        out["labelled_raw"] = raw_labelled
        # SHF-019: how many of the dropped labels are correspondence header truth the text does not
        # show, so an unscorable document is attributed to the fix that took it below the bar.
        unseen = labelled_count(row, doc_class, drop_unseen_headers=False, pred=stored) - out["labelled"]
        if unseen:
            out["labelled_header_unseen"] = unseen
    if item is None:
        return out
    pred = item.get("pred") or {}  # an absent or empty prediction reads as before
    if not isinstance(pred, Mapping):
        # A malformed ``pred`` (hand-edited items.jsonl) is never read as an archive or a review:
        # the row stays ``crashed``, error row or not.
        return out
    if isinstance(pred.get("judge_reasks"), Mapping):
        # HF-002 / HF-013: a judge answer was asked twice. Read before the crash returns below: a document
        # the run returned as failed still made (and billed) its re-asks. A document that raises (the API
        # call guard stopped it, say) writes no item, so its re-asks are not counted: a lower bound.
        out["judge_reasks"] = _judge_reask_counts(pred["judge_reasks"])
    if pred.get("judge_rulings") and not (item.get("error") or item.get("ok") is False or pred.get("error")):
        _judge_fields(out, doc, pred, bars)
    elif pred.get("judge_rulings"):
        out["judge"] = {"rulings": [[int(r.get("pass") or 0), str(r.get("ruling") or "")]
                                    for r in pred["judge_rulings"] if isinstance(r, Mapping)],
                        "proposed": 0, "verified": 0, "applied": 0, "rejected": {}, "right": 0, "wrong": 0, "corrected": False,
                        "retries": sum(1 for r in pred["judge_rulings"] if isinstance(r, Mapping)
                                       and r.get("ruling") == "retry_fields"),
                        "score_before": None, "score_after": None,  # a crashed judged document has no score
                        # ...but the calls it made before the failure were made, and billed
                        "calls": _reask_count(item.get("llm_calls")),
                        "judge_calls": judge_related_calls(item, pred, doc.get("nodes") or ()),
                        "cost": doc_cost(item),
                        "cached_tokens": _reask_count(item.get("cached_tokens"))
                        if item.get("cached_tokens") is not None else None, "conflict": False}
    if item.get("error") or item.get("ok") is False or pred.get("error"):
        return out
    out["tokens"] = int(item.get("prompt_tokens") or 0) + int(item.get("completion_tokens") or 0)
    _governor_fields(out, pred)
    _evidence_fields(out, pred)
    out["judge_error"] = "judge_error" in (pred.get("review_causes") or [])
    out["stage"] = "review" if pred.get("stage") == "review" else "archived"
    if out["stage"] == "archived":
        out["archived_class"] = str(pred.get("doc_type") or "").strip().lower() or None
        if isinstance(pred.get("arbiter_caveats"), Mapping):  # HF-014 marker: accepted with caveats
            out["arbiter_caveats"] = True
            out["caveats_hf014"] = bool(pred["arbiter_caveats"].get("hf014"))
    out["scorable"] = out["labelled"] >= bars.min_labelled
    if out["stage"] == "review":
        out["outcome"] = "review"
        return out
    out["scorer_failed"] = False
    if out["scorable"]:
        out["score"] = _score(without_fields(row, TEMPLATED_FIELDS.get(doc_class, ())), pred)
        # Enough labels but no score: the scorer failed. The archive cannot count either way, so
        # it is unscorable here and fails the gate below rather than shrinking the denominator.
        out["scorer_failed"] = out["score"] is None
        out["scorable"] = out["score"] is not None
    if is_wrong_class(doc_class, pred):
        out["scorable"], out["outcome"] = True, "wrong_archive"
    elif not out["scorable"]:
        out["outcome"] = "unscorable_archive"
    else:
        out["outcome"] = "correct_archive" if out["score"] >= bars.quality else "wrong_archive"
    return out


# --- retry benefit: the first extraction against the one the run kept ------------------------------------


def _retry_fields(out: dict[str, Any], doc: Mapping[str, Any], bars: Bars) -> None:
    """A re-extracted document's first attempt scored beside the extraction the run kept (``retry``).

    Retry benefit is read from extraction quality and qualifying archives, never from a change of
    judge verdict: ``first_score`` scores attempt 1 of ``extraction_attempt_history`` (llm-mailroom
    #254, which records every attempt's extraction) with the gate's own scorer, ``final_score`` the kept
    extraction. ``first_meets_quality`` is a quality-only counterfactual: routing might still have sent
    the first attempt to review, so it says what the first read was worth, not where it would have gone.
    """
    item = doc.get("item")
    pred = item.get("pred") if isinstance(item, Mapping) else None
    if not isinstance(pred, Mapping) or out["outcome"] == "crashed":
        return
    history = [a for a in pred.get("extraction_attempt_history") or () if isinstance(a, Mapping)]
    if len(history) < 2:
        return
    first = history[0].get("extracted_data")
    scored = out["labelled"] >= bars.min_labelled
    row = without_fields(doc["row"], TEMPLATED_FIELDS.get(out["class"], ()))
    first_score = (_score(row, {**_request_record(pred), "extracted_data": first})
                   if scored and isinstance(first, Mapping) else None)
    final_score = out["score"] if out["score"] is not None else (_score(row, pred) if scored else None)
    out["retry"] = {
        "retries": len(history) - 1,
        "first_score": first_score, "final_score": final_score,
        "first_meets_quality": first_score is not None and first_score >= bars.quality,
        "qualifying": out["outcome"] == "correct_archive",
        "cost": doc_cost(item),
    }


def _retry_summary(retried: list[dict[str, Any]]) -> dict[str, Any]:
    paired = [s["retry"] for s in retried
              if s["retry"]["first_score"] is not None and s["retry"]["final_score"] is not None]
    costs = [s["retry"]["cost"] for s in retried]
    spend = sum(costs) if None not in costs else None  # every retried document priced, or no total
    qualifying = sum(s["retry"]["qualifying"] for s in retried)
    return {
        "docs_retried": len(retried), "retries": sum(s["retry"]["retries"] for s in retried),
        "scored_n": len(paired),
        "first_score": _mean([r["first_score"] for r in paired]),
        "final_score": _mean([r["final_score"] for r in paired]),
        "score_delta": _mean([r["final_score"] - r["first_score"] for r in paired]),
        "improved": sum(r["final_score"] > r["first_score"] for r in paired),
        "worse": sum(r["final_score"] < r["first_score"] for r in paired),
        "unchanged": sum(r["final_score"] == r["first_score"] for r in paired),
        "qualifying_archives": qualifying,
        "first_attempt_met_quality": sum(r["first_meets_quality"] for r in paired),
        # A qualifying archive whose first attempt was below the quality bar (the retry earned it), and a
        # first attempt at the bar whose document did not end as a qualifying archive (it was lost after).
        "gained": sum(r["qualifying"] and not r["first_meets_quality"] for r in paired),
        "lost": sum(r["first_meets_quality"] and not r["qualifying"] for r in paired),
        "cost": spend,
        "cost_per_qualifying_archive": spend / qualifying if spend is not None and qualifying else None,
    }


def _retry_block(statuses: list[dict[str, Any]]) -> dict[str, Any] | None:
    """Retry benefit over every re-extracted document, pooled and per class (``_retry_fields``)."""
    retried = [s for s in statuses if "retry" in s]
    if not retried:
        return None
    by_class: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for s in retried:
        by_class[s["class"]].append(s)
    return {"label": "first attempt vs kept extraction (quality-only counterfactual)",
            **_retry_summary(retried),
            "by_class": {cls: _retry_summary(v) for cls, v in sorted(by_class.items())},
            "docs": [s["id"] for s in retried]}


def doc_status(doc: Mapping[str, Any], bars: Bars) -> dict[str, Any]:
    """The outcome of one document: ``doc`` is ``{"row", "item", "nodes"}`` with ``item`` None if missing.

    A review, a wrong archive or a crash also gets its primary ``cause``.
    """
    from mailroom_sandbox.job.gate_causes import primary_cause

    out = _status(doc, bars)
    _retry_fields(out, doc, bars)
    if out["outcome"] in ("review", "wrong_archive", "crashed"):
        out["cause"] = primary_cause(doc, out)
    return out


def _load(run_dir: Path) -> list[dict[str, Any]]:
    """Every dataset row of the run with its latest item (None when the run never wrote one).

    A run without ``items.jsonl`` loads with every document crashed; the CLI refuses such a run
    before gating it, but the report itself fails closed rather than raising.
    """
    arm = load_arm(run_dir) if (run_dir / "items.jsonl").is_file() else {}
    docs = []
    for row in _jsonl(run_dir / "dataset.jsonl"):
        doc_id = str(row.get("id"))
        docs.append(arm.get(doc_id) or {"row": row, "item": None, "nodes": []})
    return docs


def _unscorable_by_shf015(statuses: Collection[Mapping[str, Any]], bars: Bars) -> int:
    """Archived documents that SHF-015 alone made unscorable: enough labels before the stale drop, too few after.

    Counted before SHF-019's drop (``labelled`` plus ``labelled_header_unseen``), so a document that
    only SHF-019 took below the bar is counted by :func:`_unscorable_by_shf019` instead.
    """
    return sum(1 for s in statuses
               if s["outcome"] == "unscorable_archive"
               and s["labelled"] + s.get("labelled_header_unseen", 0) < bars.min_labelled <= s.get("labelled_raw", 0))


def _unscorable_by_shf019(statuses: Collection[Mapping[str, Any]], bars: Bars) -> int:
    """Archived documents that SHF-019's drop of unseen correspondence header truth took below ``min_labelled``."""
    return sum(1 for s in statuses
               if s["outcome"] == "unscorable_archive"
               and s["labelled"] < bars.min_labelled <= s["labelled"] + s.get("labelled_header_unseen", 0))


def _counts(docs: list[dict[str, Any]]) -> dict[str, int]:
    tally = {"n": len(docs), "review": 0, "wrong": 0, "correct": 0, "unscorable": 0, "crashed": 0, "tokens": 0}
    for d in docs:
        tally["tokens"] += d["tokens"]
        key = {"review": "review", "wrong_archive": "wrong", "correct_archive": "correct",
               "unscorable_archive": "unscorable", "crashed": "crashed"}[d["outcome"]]
        tally[key] += 1
    return tally


def _class_rates(c: Mapping[str, int]) -> dict[str, Any]:
    scorable = c["wrong"] + c["correct"]
    return {"n": c["n"], "review_rate": _rate(c["review"], c["n"]),
            "wrong_archive_rate": _rate(c["wrong"], scorable),
            "correct_archive_rate": _rate(c["correct"], c["n"]),
            "scorable": scorable, "unscorable": c["unscorable"], "tokens_per_doc": c["tokens"] / c["n"] if c["n"] else None}


def _breaches(label: str, review: float | None, wrong: float | None, bars: Bars) -> list[str]:
    reasons = []
    if wrong is not None and wrong > bars.wrong_archive_max:
        reasons.append(f"{label}wrong_archive_rate {wrong:.3f} > {bars.wrong_archive_max:g}")
    if review is not None and review > bars.review_max:
        reasons.append(f"{label}review_rate {review:.3f} > {bars.review_max:g}")
    return reasons


def _blindness(label: str, c: Mapping[str, int]) -> tuple[list[str], list[str]]:
    """(failing reasons, warnings) for one pool: no scorable archive at all, or too many unscorable."""
    scorable = c["wrong"] + c["correct"]
    archives = scorable + c["unscorable"]
    reasons = [f"{label}no scorable archives"] if archives and not scorable else []
    share = c["unscorable"] / archives if archives else 0.0
    warnings = []
    if share > _UNSCORABLE_WARN:
        warnings.append(f"{label}unscorable share {share:.3f} of gated archives exceeds {_UNSCORABLE_WARN:g} "
                        f"({c['unscorable']}/{archives})")
    return reasons, warnings


def _buckets(statuses: list[dict[str, Any]], audit: Mapping[str, Any] | None = None) -> dict[str, Any]:
    """Documents grouped by primary cause, biggest bucket first; ``archive``/``trace_id`` are audit links."""
    archives = (audit or {}).get("archives") or {}
    traces = (audit or {}).get("trace_ids") or {}
    spans = (audit or {}).get("span_ids") or {}
    grouped: dict[str, list[str]] = defaultdict(list)
    for status in statuses:
        if "cause" in status:
            grouped[status["cause"]].append(status["id"])
    order = sorted(grouped, key=lambda cause: (-len(grouped[cause]), cause))
    return {cause: {"count": len(grouped[cause]),
                    "docs": [{"id": doc_id, "archive": archives.get(doc_id), "trace_id": traces.get(doc_id),
                             "span_id": spans.get(doc_id)}
                             for doc_id in grouped[cause]]}
            for cause in order}


def _audit(run_dir: Path, statuses: list[dict[str, Any]], traces_dir: Path | None,
           archive_dir: Path | None) -> dict[str, Any]:
    from mailroom_sandbox.job.gate_audit import audit_trail, default_dirs

    located = default_dirs(run_dir) if traces_dir is None or archive_dir is None else None
    traces_dir = Path(traces_dir) if traces_dir is not None else (located[0] if located else None)
    archive_dir = Path(archive_dir) if archive_dir is not None else (located[1] if located else None)
    if traces_dir is None or archive_dir is None:
        reason = ("audit trail not located: the run dir is not <root>/data/runtime/runs/<run_id>; "
                  "pass traces_dir and archive_dir")
        return {"trace_ids": {}, "span_ids": {}, "archives": {}, "missing_spans": [], "missing_nodes": [], "missing_archive": [],
                "span_mirror": False, "reasons": [reason], "ok": False}
    archived = {s["id"]: s.get("archived_class") for s in statuses if s["stage"] == "archived"}
    return audit_trail(run_dir, [s["id"] for s in statuses], archived, traces_dir=traces_dir, archive_dir=archive_dir)


def gate_report(run_dir: Path, bars: Bars, *, traces_dir: Path | None = None, archive_dir: Path | None = None,
                audit: bool = True, only_ids: Collection[str] | None = None) -> dict[str, Any]:
    """Per-document outcomes, per-class and pooled rates, the audit trail and the verdict for one run.

    ``traces_dir`` and ``archive_dir`` default to ``<root>/data/traces`` and ``<root>/data/archive`` of the
    checkout holding ``run_dir``; ``audit=False`` skips the audit trail (the report has ``audit: None``).
    ``only_ids`` restricts everything (rates, buckets, audit, ``n``, the per-class bar threshold) to those
    documents; ``None`` is the whole run.
    """
    run_dir = Path(run_dir)
    keep = None if only_ids is None else {str(i) for i in only_ids}
    docs = [doc for doc in _load(run_dir) if keep is None or str(doc["row"].get("id")) in keep]
    statuses = [doc_status(doc, bars) for doc in docs]
    # Kept now: the per-class loop below rebinds ``docs``.
    doc_pairs = list(zip(docs, statuses))
    trail = _audit(run_dir, statuses, traces_dir, archive_dir) if audit else None
    for status in statuses if trail else []:
        status["span_id"] = trail["span_ids"].get(status["id"])
        status["trace_id"] = trail["trace_ids"].get(status["id"])
        status["archive"] = trail["archives"].get(status["id"])
    by_class: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for status in statuses:
        by_class[status["class"]].append(status)
    classes = {cls: {**_class_rates(_counts(docs)), "gated": cls in bars.gated,
                     "unscorable_by_shf015": _unscorable_by_shf015(docs, bars),
                     "unscorable_by_shf019": _unscorable_by_shf019(docs, bars)}
               for cls, docs in sorted(by_class.items())}
    pooled_docs = [s for s in statuses if s["class"] in bars.gated]
    pooled = _counts(pooled_docs)
    scorable = pooled["wrong"] + pooled["correct"]
    crashes = sum(s["outcome"] == "crashed" for s in statuses)
    judge_errors = sum(s["judge_error"] for s in statuses)
    review_rate, wrong_rate = _rate(pooled["review"], pooled["n"]), _rate(pooled["wrong"], scorable)
    # Measured spend of the gated documents and per qualifying archive: None unless every document
    # that ran has a cost (a missing item ran nothing), so a partial sum never reads as the run's spend.
    gated_costs = [doc_cost(d["item"]) for d, s in doc_pairs if s["class"] in bars.gated and d.get("item")]
    spend = sum(gated_costs) if gated_costs and None not in gated_costs else None

    reasons: list[str] = []
    warnings: list[str] = []
    if not pooled_docs:
        reasons.append("no gated documents")
    else:
        reasons += _breaches("", review_rate, wrong_rate, bars)
        blind, warn = _blindness("", pooled)
        reasons, warnings = reasons + blind, warnings + warn
        per_class = len(statuses) >= bars.per_class_from_n
        for cls, docs in sorted(by_class.items()):
            if cls not in bars.gated:
                continue
            block = classes[cls]
            if per_class:
                reasons += _breaches(f"class {cls} ", block["review_rate"], block["wrong_archive_rate"], bars)
            blind, warn = _blindness(f"class {cls} ", _counts(docs))
            reasons += blind if per_class else []
            warnings += warn
        # Every configured gated class needs the minimum, including one the slice holds no document of.
        for cls in bars.gated if per_class else ():
            scorable_k = (classes.get(cls) or {}).get("scorable", 0)
            # A present class with archives but none scorable is already failed by _blindness above.
            if scorable_k < bars.min_scorable_per_class and (scorable_k or cls not in by_class):
                reasons.append(f"class {cls} has {scorable_k} scorable archives < {bars.min_scorable_per_class}")
        failed = sum(1 for s in pooled_docs if s["outcome"] == "unscorable_archive" and s.get("scorer_failed"))
        if failed:
            reasons.append(f"{failed} archive(s) with enough labels that the scorer could not score")
    if crashes:
        reasons.append(f"{crashes} crashed document(s) (run error or missing item)")
    if judge_errors:
        reasons.append(f"{judge_errors} judge_error document(s)")
    reasons += trail["reasons"] if trail else []
    from mailroom_sandbox.job.gate_slots import decision_slot_report

    gated = [(d, s) for d, s in doc_pairs if s["class"] in bars.gated]
    slots = decision_slot_report([d for d, _ in gated], [s for _, s in gated],
                                 max_wrong_archive_rate=bars.wrong_archive_max)
    from mailroom_sandbox import scoring_hotfixes as sh

    caveated = [s for s in statuses if s.get("arbiter_caveats")]
    reasked = [s for s in statuses if s.get("judge_reasks")]
    governor = _governor_block(statuses)
    evidence = _evidence_block(statuses)
    judge = _judge_block(statuses)
    retry = _retry_block(statuses)
    calls = _calls_block(doc_pairs)
    return {
        # Present only when items recorded per-agent usage: model calls per document by agent, class
        # and outcome, so a run shows where its calls go (sorter, specialist, judge, arbiter, ...).
        **({"calls": calls} if calls else {}),
        # Present only when a judge: section recorded rulings (phase 4, judge_record): rulings, fixes
        # and their accuracy, scores before and after the judge, calls, cost, outcomes and stops.
        **({"judge": judge} if judge else {}),
        # Present only when the loop governor acted (phase 2, job.governor): stops by reason and
        # outcome, duplicates linked instead of escalated (HF-019) and sorter retries skipped (L2).
        **({"governor": governor} if governor["docs"] else {}),
        # Present only when a document was re-extracted (extraction_attempt_history): retry benefit by
        # extraction score and qualifying archives, first attempt against the kept extraction.
        **({"retry_benefit": retry} if retry else {}),
        # Present only when the evidence check (HF-029, job.evidence_check) dropped an item or left a
        # read unfiltered (``would_empty``: the drop would have emptied it; ``pages``: it was read from
        # page images too): items dropped per field and class, and skipped reads by reason.
        **({"evidence_check": evidence} if evidence["docs"] else {}),
        # Present only when a judge answer that did not parse was asked once more (HF-002 / HF-013):
        # how often, and how each re-ask ended: ``recovered`` (second answer parsed), ``parked``
        # (it did not parse either: a judge error, counted under ``judge_errors`` above) or
        # ``errored`` (the second call raised; HF-012 may have re-run the node). Counts only; the
        # block carries no judge-call denominator, so the live parse-failure rate needs the run's
        # judge calls from its usage.
        **({"judge_reasks": _judge_reask_block(reasked)} if reasked else {}),
        # Present only when the run used llm-mailroom decision slots (job/gate_slots.py).
        **({"decision_slots": slots} if slots is not None else {}),
        # Present only when an archive was accepted with arbiter caveats (HF-014 marker). These
        # archives are scored like any other; ``hf014`` counts those the vendored route parked.
        **({"arbiter_caveats": {"archives": len(caveated),
                                "hf014": sum(1 for s in caveated if s.get("caveats_hf014")),
                                "docs": [s["id"] for s in caveated]}} if caveated else {}),
        "run_id": run_dir.name, "n": len(statuses), "bars": {**asdict(bars), "gated": list(bars.gated)},
        # The document scores are the hotfixed headline; these are the fixes in force when scored.
        "headline_basis": sh.headline_basis(), "scoring_hotfixes": sorted(sh.current_ids()),
        "classes": classes,
        "pooled": {"review_rate": review_rate, "wrong_archive_rate": wrong_rate,
                   "review_upper95": _wilson_upper(pooled["review"], pooled["n"]),
                   "wrong_archive_upper95": _wilson_upper(pooled["wrong"], scorable),
                   # Qualifying archive yield: correct archives over all gated documents (reporting only).
                   "correct_archive_rate": _rate(pooled["correct"], pooled["n"]),
                   "cost_usd": spend,
                   "cost_per_qualifying_archive": spend / pooled["correct"] if spend is not None and pooled["correct"] else None,
                   "scorable": scorable, "unscorable": pooled["unscorable"],
                   "unscorable_by_shf015": _unscorable_by_shf015(pooled_docs, bars),
                   "unscorable_by_shf019": _unscorable_by_shf019(pooled_docs, bars),
                   "crashes": crashes, "judge_errors": judge_errors},
        "verdict": {"pass": not reasons, "reasons": reasons, "warnings": warnings},
        "audit": trail,
        "buckets": _buckets(statuses, trail),
        "docs": statuses,
    }
