"""Deterministic scoring via llm-dojo-scoring + local JSONL score sink."""

from __future__ import annotations

import logging
import re
from pathlib import Path
from typing import Any, Collection, Mapping, Sequence

from llm_dojo_scoring import (
    Emitter,
    LocalManifestSink,
    ScoreRecord,
    accuracy,
    bootstrap_ci,
    classify_serving_kind,
    emit_serving_scorecard,
    exact_match,
    get_suite,
    headline_metrics,
    score_extraction,
    score_serving_run,
    score_task,
    suite_for_doc_type,
)
from llm_dojo_scoring.extraction_metrics import extraction_binary_metrics
from llm_dojo_scoring.scorecard_honesty import ProvenanceExportError
from llm_dojo_scoring.serving import CANONICAL_SERVING_KEYS, pair_comparable_runs

from mailroom_sandbox.eval.extraction_scope import scope_extraction_pair
from mailroom_sandbox.eval.schema_adherence import (
    assess_extraction_payload,
    merge_schema_adherence,
)
from mailroom_sandbox.eval.serving_parity import split_serving_records, to_dojo_serving_record
from mailroom_sandbox.eval.cuad_scoring import gt_categories, score_cuad
from mailroom_sandbox.eval.maud_scoring import score_maud

from mailroom_sandbox.paths import reports_dir

_log = logging.getLogger("mailroom_sandbox.eval.scoring")

_SCORING_WARNED: set[str] = set()


def _warn_once(key: str, message: str, exc: BaseException | None = None) -> None:
    if key not in _SCORING_WARNED:
        _SCORING_WARNED.add(key)
        _log.warning("%s", message, exc_info=exc)

# Sorter T0 stays accuracy + f1_macro; serving T0 is local_vs_api only.
_CLASS_MACRO_KEYS = ("f1_macro", "precision_macro", "recall_macro", "f2_macro")
_EXTRACT_PRF_KEYS = (
    "extraction_precision",
    "extraction_recall",
    "extraction_f1",
    "extraction_f2",
    "entity_list_f1",
)
_FIELD_OUTCOME_KEYS = ("n_targeted", "n_value_correct", "n_value_wrong", "n_value_partial")


def scores_path(run_id: str | None = None, *, metadata: Mapping[str, Any] | None = None) -> Path:
    from mailroom_sandbox.report_paths import experiment_prefix, report_folder

    prefix = report_folder(experiment_prefix(run_id, metadata))
    base = reports_dir() / "scores"
    dest = base / prefix / "scores.jsonl" if prefix else base / "scores.jsonl"
    dest.parent.mkdir(parents=True, exist_ok=True)
    return dest


def emit(record: ScoreRecord, path: Path | None = None) -> None:
    LocalManifestSink(path or scores_path(record.run_id, metadata=record.metadata)).emit(record)


def score_classification(expected: list[str], predicted: list[str]) -> dict[str, Any]:
    """Doc-class scores from the importable sorter suite (v0.10+ macros)."""
    acc = accuracy(expected, predicted)
    matches = [exact_match(p, e) for p, e in zip(predicted, expected)]
    ci = bootstrap_ci(matches) if matches else {}
    task = get_suite("sorter").score(expected, predicted)
    task_source = "sorter-suite"
    if not isinstance(task, dict):
        task_source = "score_task-docclass"
        _warn_once(
            "sorter-suite-non-dict",
            "get_suite('sorter').score returned a non-dict — fell back to "
            "score_task('docclass'); macro fields (f1/recall/precision) may be "
            "absent from the payload for this run",
        )
        task = score_task("docclass", expected, predicted)
    payload: dict[str, Any] = {
        "exact_match": acc,
        "accuracy": task.get("accuracy", acc),
        "exact_match_ci": ci,
        "n": len(expected),
        "task": task,
        "task_source": task_source,
    }
    for key in _CLASS_MACRO_KEYS:
        if key in task:
            payload[key] = task[key]
    return payload


def score_extraction_row(
    doc_type: str,
    predicted: dict,
    expected: dict,
    doc_text: str | None = None,
    doc_subclass: str | None = None,
    expected_subclass: str | None = None,
    *,
    field_scores: bool = False,
    truth_overrides: Mapping[str, Any] | None = None,
    overlay_fields: Collection[str] | None = None,
    doc_id: Any = None,
    drop_unseen_headers: bool = True,
    extensions_requested: Any = None,
    fields_requested: Any = None,
    core_marker: Any = None,
    fields_class: Any = None,
) -> dict[str, Any]:
    """Dual-reported row scoring: the hotfixed headline plus the raw Dojo-pin values.

    The row is scored twice through :func:`_score_extraction_row_once`: once with every scoring
    hotfix off (``raw_dojo``: the vendored Dojo pin and the unpatched sandbox seam) and once with
    the current fixes on (the headline). ``scoring_hotfixes`` names the fixes that were on and
    ``scoring_hotfixes_changed`` the keys whose value they moved (``docs/scoring-hotfixes.md``).
    ``truth_overrides`` (a prepared row's ``truth_overrides``) restores the truth SHF-010 replaced
    for the raw side.

    ``overlay_fields`` (``scoring_hotfixes.overlay_fields(row)``: the fields a label overlay
    supplied on the prepared row) turns on SHF-015: the headline drops the Hub labels the Dojo's
    label policy calls stale (heuristic ``intent``, templated ``subject_matter`` / metadata
    ``keywords``) from both sides, never a field an overlay supplied, and names them under
    ``stale_hub_labels``. ``None`` means the caller does not know the row's provenance, so SHF-015
    stays off rather than risk dropping a reviewed correction.

    ``doc_id`` turns on SHF-013 for the extraction: when the document has a reviewed subclass
    correction (``corrected_subclass_truth``), the headline scores against the corrected subclass
    (the subclass-specific field alignment and schema), names it under ``subclass_corrected`` and
    lists SHF-013; the raw side keeps the Hub ``expected_subclass``. A caller-supplied
    ``doc_subclass`` takes precedence over both, as before. The truth fields derived from the
    subclass (corporate ``record_type`` / ``intent``, contract ``cuad_family``, merger
    ``merger_consideration``) follow the correction on the headline and are named under
    ``subclass_derived_truth`` (``scoring_hotfixes.corrected_derived_truth``).

    ``doc_id`` with ``doc_text`` also turns on SHF-019 for correspondence: a header field whose
    truth is the reviewed ``original_header`` label and that the text does not show is left out of
    both sides on the headline and named under ``header_unseen``; the raw side keeps it.
    ``drop_unseen_headers=False`` leaves SHF-019 off (the R02 scorer hand-check's basis).

    ``extensions_requested`` is the stored pipeline result's ``schema_extensions_requested``
    record (the sandbox schema extension fields the specialist was asked for): SHF-025 scores a
    labelled extension field from it. None (a row written before the record, or an isolated
    extraction) infers the request from the key's presence in the prediction.

    ``fields_requested`` and ``core_marker`` are a core run's stored ``schema_fields_requested`` and
    ``core_fields`` (``job.core_fields``, HF-064): SHF-035 scores such a row only on its requested
    fields and its class's clause track. A row without both (every full-schema row) leaves SHF-035
    off and scores exactly as before. ``fields_class`` is the stored ``schema_fields_class`` (the class
    the request was set up for): when it is not ``doc_type``, the row was misclassified and SHF-035 scores
    it on ``doc_type``'s class core instead, so a sorter error is a zero, never an unscored row.
    """
    from mailroom_sandbox import scoring_hotfixes as sh

    raw_expected = sh.revert_truth_overrides(expected or {}, truth_overrides)
    corrected = None if doc_subclass else corrected_subclass_truth(doc_id, doc_type, expected_subclass)
    with sh.raw():
        raw_payload = _score_extraction_row_once(doc_type, predicted, raw_expected, doc_text, doc_subclass,
                                                 expected_subclass, field_scores=field_scores)
    with sh.hotfixed() as on:
        on = on & sh.EXTRACTION_FIXES
        if not (truth_overrides or {}).get("SHF-010"):
            on = on - {"SHF-010"}
        if overlay_fields is None:
            on = on - {"SHF-015"}
        if doc_id is None or not doc_text or not drop_unseen_headers:
            on = on - {"SHF-019"}
        if sh.requested_fields(doc_type, fields_requested, core_marker, fields_class) is None:
            on = on - {"SHF-035"}  # not a core row: nothing to restrict, so the payload is unchanged
        # The overridden truth is SHF-010's correction: with SHF-010 off (stale or unavailable)
        # the headline scores the restored truth too, so nothing moves without being named.
        fixed_expected = expected if "SHF-010" in on else raw_expected
        fixed_predicted = predicted
        stale: dict[str, str] = {}
        if "SHF-015" in on:
            fixed_expected, stale = sh.drop_stale_hub_truth(doc_type, fixed_expected, overlay_fields or ())
            fixed_predicted = {k: v for k, v in (predicted or {}).items() if k not in stale}
        unseen: list[str] = []
        if "SHF-019" in on:
            fixed_expected, unseen = sh.drop_unseen_header_truth(doc_type, doc_id, fixed_expected, doc_text)
            fixed_predicted = {k: v for k, v in (fixed_predicted or {}).items() if k not in unseen}
        derived: dict[str, list[Any]] = {}
        if corrected:
            on = on | {"SHF-013"}
            fixed_expected, derived = sh.corrected_derived_truth(doc_type, expected_subclass, corrected, fixed_expected)
        fixed = _score_extraction_row_once(doc_type, fixed_predicted, fixed_expected, doc_text, doc_subclass,
                                           corrected or expected_subclass, field_scores=field_scores,
                                           extensions_requested=extensions_requested,
                                           fields_requested=fields_requested, core_marker=core_marker,
                                           fields_class=fields_class)
        if stale:
            fixed["stale_hub_labels"] = stale
        if unseen:
            fixed[sh.HEADER_UNSEEN] = unseen
        if corrected:
            fixed["subclass_corrected"] = corrected
        if derived:
            fixed["subclass_derived_truth"] = derived
    out = sh.merge_dual(raw_payload, fixed, on, keys=(*sh.HEADLINE_KEYS, *_FIELD_OUTCOME_KEYS))
    if field_scores:
        out["raw_dojo"]["field_scores"] = raw_payload.get("field_scores")
    return out


#: The contract entity schema: the suite fields other than the two CUAD fields.
CONTRACT_SCHEMA_FIELDS = (
    "document_name", "parties", "party_roles", "signatories", "agreement_date", "effective_date",
    "expiration_date", "term_length", "renewal_terms", "termination_notice_period", "governing_law",
    "dispute_forum", "contract_value", "payment_terms", "territory",
)


def contract_schema_labelled(expected: Mapping[str, Any] | None) -> bool:
    """Whether contract truth labels an entity-schema field, not only CUAD clauses.

    ``cuad_family`` is left out: it follows the subclass, so nearly every row carries it. A row
    whose only gold is CUAD keeps CUAD presence F1 as its headline. Asked of the row's truth
    before any scoping, by the scorer, the gate's label count and its miss diagnosis alike.
    """
    from llm_dojo_scoring.schemas.gt_metadata import is_empty_value, parse_json_container

    if not isinstance(expected, Mapping):
        return False
    return any(not is_empty_value(parse_json_container(expected.get(name)))
               for name in CONTRACT_SCHEMA_FIELDS if name in expected)


def merger_schema_labelled(expected: Mapping[str, Any] | None,
                           extensions: Collection[str] | None = None) -> bool:
    """Whether merger truth labels a subclass entity field, not only MAUD questions.

    The sixteen entity fields of the pinned schema plus ``merger_consideration``, and, while
    SHF-025 is current, the sandbox schema extensions (``agreement_date``) SHF-025 scores for the
    row, so a row labelled only on the signing date is labelled on the schema when its extraction
    was asked for the date. ``extensions`` is that set (``scoring_hotfixes.requested_extensions``
    of the row's prediction); None, with no prediction to ask (corpus selection), counts every
    extension. A row whose only gold is
    ``maud_clause_labels`` is not labelled on the schema, so its headline stays MAUD accuracy.
    The scorer, the gate's label count and its miss diagnosis all ask this of the row's truth
    before any subclass scoping, so the three agree.
    """
    from llm_dojo_scoring.schemas.gt_metadata import is_empty_value, parse_json_container

    from mailroom_sandbox import schema_extensions
    from mailroom_sandbox import scoring_hotfixes as sh

    if not isinstance(expected, Mapping):
        return False
    fields = (
        "document_name", "parties", "acquirer", "target", "merger_sub", "signatories",
        "effective_date", "effective_time", "governing_law", "per_share_cash_amount",
        "exchange_ratio", "target_termination_fee", "parent_termination_fee", "outside_date",
        "financial_advisors", "legal_counsel", "merger_consideration",
        *(name for name in schema_extensions.field_types("merger_agreement")
          if sh.enabled("SHF-025") and (extensions is None or name in extensions)),
    )
    for name in fields:
        if name not in expected:
            continue
        if not is_empty_value(parse_json_container(expected.get(name))):
            return True
    return False


def _score_extraction_row_once(
    doc_type: str,
    predicted: dict,
    expected: dict,
    doc_text: str | None = None,
    doc_subclass: str | None = None,
    expected_subclass: str | None = None,
    *,
    field_scores: bool = False,
    extensions_requested: Any = None,
    fields_requested: Any = None,
    core_marker: Any = None,
    fields_class: Any = None,
) -> dict[str, Any]:
    """Row-level extraction scoring through the vendored dojo suite (one pass, current hotfix mode).

    ``field_scores=True`` also returns the suite's per-field scores (``{field: score}``,
    the Dojo ``ExtractionScoreResult.field_scores``) under ``field_scores``; off by default so
    run payloads are unchanged. The R02 hand-check reads them.

    ``doc_subclass`` / ``expected_subclass``: the row's GT record subclass
    (``expected_subclass`` on a Hub row, e.g. ``bylaws``). For
    ``corporate_record`` it flows into the vendored
    ``suite.score(..., doc_subclass=...)`` so the per-subclass machinery in
    ``llm_dojo_scoring.corporate_record_schema`` actually runs there:
    ``align_unlabeled`` drops blank unlabeled key-entity fields from BOTH
    sides (instead of scoring a blank GT field as expected-empty), extension
    keys the dataset never labeled are never treated as spurious fills, and
    the payload carries the per-row ``unlabeled_fields`` list. Without it the
    suite normalizes the subclass to ``"other"`` — the sandbox-#145 wiring gap.

    Corporate rows use the detailed suite path even without a subclass,
    preserving its aligned precision/recall/F1 and ``unlabeled_fields``.
    ``doc_subclass`` takes precedence over ``expected_subclass``. Corporate
    GT retains blank schema values and ``gt_presence`` annotation metadata.

    Returns scores plus schema-adherence diagnostics. Suite lookup/scoring
    errors fall back to generic scoring and set ``scoring_method``; failed
    PRF derivation omits those fields. Errors from generic scoring and schema
    diagnostics propagate. MAUD/CUAD labels replace the headline score when
    present, retaining the suite headline separately. SHF-025: a sandbox schema
    extension field (merger ``agreement_date``) the specialist was asked for
    (``extensions_requested``, see :func:`score_extraction_row`) is scored with its
    type on the headline and dropped from both sides on the raw side. SHF-035: a core row
    (``fields_requested`` with ``core_marker``, and ``fields_class``, see :func:`score_extraction_row`)
    is scored on its requested fields (a misclassified one on its true class's core) and its class's
    clause track only; whether it labels its entity schema
    (SHF-020, SHF-021) is asked of that requested truth too. SHF-020: a merger row
    that labels a subclass entity field keeps that suite score as the headline
    and still records ``maud_accuracy``.
    """
    sub = str(doc_subclass or expected_subclass or "").strip() or None
    scoring_method = "suite"
    try:
        suite = suite_for_doc_type(doc_type)
        field_types = getattr(suite, "field_types", None) or {}
    except Exception as exc:
        scoring_method = "generic"
        _warn_once(
            f"suite-unavailable-{doc_type}",
            f"suite_for_doc_type({doc_type!r}) failed — scoring switched to the "
            "GENERIC extraction path; a suite-side defect would hide as a "
            "different score on this doc type",
            exc,
        )
        field_types = {}
        suite = None
    predicted = predicted or {}
    expected = expected or {}
    raw_expected = expected  # MAUD/CUAD label maps may be scoped out below
    # Scoping drops meta keys; the adherence check still needs the parse facts.
    parse_facts = {k: predicted[k] for k in ("_parse_error", "_raw") if k in predicted}
    predicted, expected = scope_extraction_pair(doc_type, predicted, expected)
    from mailroom_sandbox import scoring_hotfixes as sh

    if sh.is_active("SHF-001") and str(doc_type or "").strip() != "corporate_record":
        # The seam drops empty truth outside corporate_record, which also dropped the fields the
        # truth documents as absent, so a value stated there was never a false positive.
        expected = sh.restore_documented_absences(doc_type, raw_expected, expected)
    subclass_notes: dict[str, str] = {}
    unscoped_predicted = dict(predicted or {})
    if sh.is_active("SHF-018"):
        # After the absence restore, so a field the subclass schema does not request is not put
        # back as a false positive. The raw pass has the fix off and keeps the class schema.
        expected, predicted, subclass_notes = sh.apply_subclass_score_scope(
            doc_type, sub, expected, predicted, doc_text)
    extensions: frozenset[str] = frozenset()
    if sh.is_active("SHF-025"):
        # A sandbox schema extension (merger agreement_date) is scored with its type where the
        # truth labels it and the specialist was asked for it (the row's record; legacy rows infer
        # it from the key). After the absence restore, so a documented absence counts as a label.
        extensions = sh.requested_extensions(doc_type, extensions_requested, predicted)
        suite, expected, predicted, extension_notes = sh.score_schema_extensions(
            doc_type, suite, expected, predicted, extensions_requested)
        field_types = (getattr(suite, "field_types", None) or {}) if suite is not None else field_types
        subclass_notes.update(extension_notes)
    else:
        # The Dojo pin has no such field: the raw side scores the pair without it.
        expected, predicted = sh.drop_schema_extensions(doc_type, expected, predicted)
    schema_truth: Mapping[str, Any] = raw_expected
    no_requested_truth = wrong_class = False
    if sh.is_active("SHF-035"):
        # A core row is scored on the fields its extraction was asked for (and its clause track): an
        # unrequested label is not truth for it, a value back-filled unasked is not a prediction. The
        # entity-schema headlines below ask the requested truth whether the row labels its schema.
        expected, predicted, request_notes = sh.score_requested_fields(
            doc_type, expected, predicted, fields_requested, core_marker, fields_class)
        subclass_notes.update(request_notes)
        schema_truth = sh.score_requested_fields(doc_type, raw_expected, None, fields_requested, core_marker,
                                                 fields_class)[0]
        no_requested_truth = sh.no_requested_truth(doc_type, expected, fields_requested, core_marker, fields_class)
        wrong_class = sh.wrong_class(doc_type, fields_requested, core_marker, fields_class)
    if sh.is_active("SHF-022"):
        # The schema asks for distinct jurisdictions. Repeated copies of the same
        # jurisdiction are not extra false positives.
        expected, predicted, folded = sh.fold_distinct_jurisdictions(expected, predicted)
        if folded:
            subclass_notes["subsidiary_jurisdictions"] = "distinct_jurisdictions"
    if sh.is_active("SHF-024"):
        # A contract term or renewal whose truth is the CUAD clause span is credited when the span
        # states the predicted duration; the raw pass keeps the token overlap.
        expected, predicted, span_notes = sh.credit_cuad_span_durations(doc_type, expected, predicted)
        subclass_notes.update(span_notes)
    if sh.is_active("SHF-031"):
        # A contract or insurance free-text field (payment terms, a notice period, damages) is
        # credited when the prediction states every fact its truth states; after SHF-024, so a span
        # credit is not counted twice. The raw pass keeps the token overlap.
        expected, predicted, fact_notes = sh.credit_free_text_facts(doc_type, expected, predicted)
        subclass_notes.update(fact_notes)
    if sh.is_active("SHF-032"):
        # A corporate amended provision that names the truth item's article (and section) is that
        # item, though the label quotes the preamble and the prediction states the change; the raw
        # pass keeps the token overlap.
        expected, predicted, provision_notes = sh.pair_amended_provisions(doc_type, expected, predicted)
        subclass_notes.update(provision_notes)
    if sh.is_active("SHF-033"):
        # A contract or merger party copied with its role ("VERIZON ABS LLC, as Depositor") is the
        # truth party; the raw pass keeps the miss.
        expected, predicted, role_notes = sh.strip_party_roles(doc_type, expected, predicted)
        subclass_notes.update(role_notes)
    if sh.is_active("SHF-034"):
        # Contract free text that differs from its truth only in filler words ("nationwide basis");
        # after SHF-031, so a fact credit is not counted twice. The raw pass keeps the token overlap.
        expected, predicted, filler_notes = sh.credit_filler_free_text(doc_type, expected, predicted)
        subclass_notes.update(filler_notes)
    # The unit scores (MAUD, CUAD) read the prediction as it stood before a schema headline took
    # their answers out of the suite pair.
    unit_predicted = predicted
    merger_schema = (sh.is_active("SHF-020") and str(doc_type or "").strip() == "merger_agreement"
                     and merger_schema_labelled(schema_truth, extensions))
    if merger_schema:
        # The amount field a consideration subclass does not use is not in the schema that
        # subclass was asked for (all_cash drops exchange_ratio; all_stock drops the cash amount).
        from mailroom_sandbox import merger_tables

        expected, predicted, amount_notes = sh.drop_disagreed_fields(
            merger_tables.dropped_fields(sub), expected, predicted)
        subclass_notes.update(amount_notes)
        # MAUD is reported beside the headline as maud_accuracy, so the schema score does not
        # score the MAUD answers a second time as the maud_clauses field.
        expected, predicted, maud_notes = sh.drop_maud_field(expected, predicted)
        subclass_notes.update(maud_notes)
    contract_schema = (sh.is_active("SHF-021") and str(doc_type or "").strip() == "contract"
                       and contract_schema_labelled(schema_truth))
    if contract_schema:
        # CUAD is reported beside the headline as cuad_presence_f1, so the entity schema score
        # does not score the clauses again, nor the subclass-derived cuad_family label.
        expected, predicted, cuad_notes = sh.drop_cuad_fields(expected, predicted)
        subclass_notes.update(cuad_notes)
    sub_kwargs = {"doc_subclass": sub} if sub else {}
    detailed = bool(sub or doc_type == "corporate_record")
    bundles: list[dict[str, Any]] = []
    if suite is not None:
        try:
            # A suite payload dict drops the event counts its P/R/F1 came from; keep the
            # suite's own count bundle (on the pair it scored) for the payload.
            with sh.suite_event_counts() as bundles:
                if detailed:
                    # Corporate alignment is authoritative even without a subclass.
                    # Consume the suite's metrics and unlabeled fields directly.
                    result = suite.score(
                        expected, predicted, doc_text=doc_text, detailed=True, **sub_kwargs
                    )
                else:
                    result = suite.score(expected, predicted, doc_text=doc_text)
        except Exception as exc:
            scoring_method = "suite-fallback-generic"
            _warn_once(
                f"suite-score-failed-{doc_type}",
                f"suite.score({doc_type!r}) RAISED — fell back to generic "
                "score_extraction; record carries scoring_method="
                "'suite-fallback-generic' so the methodology swap is visible",
                exc,
            )
            result = score_extraction(
                doc_type, field_types, predicted, expected, doc_text=doc_text
            )
    else:
        result = score_extraction(
            doc_type, field_types, predicted, expected, doc_text=doc_text
        )
    # Subclass-aware results come back as the detailed payload dict; the
    # ExtractionScoreResult itself then sits under result["extraction"].
    extraction_obj = result
    if isinstance(result, dict) and result.get("extraction") is not None:
        extraction_obj = result["extraction"]
    overall = getattr(result, "overall_score", None)
    if overall is None and isinstance(result, dict):
        # SAND-019: the mailroom suites return a FLAT dict whose real aggregate is
        # nested at ``result["extraction"].overall_score`` (an
        # ExtractionScoreResult). Reading only top-level ``overall_score``/
        # ``extraction_overall_score`` left every correspondence row null even
        # with ground truth present — extraction_f1 was computed but the headline
        # score was not.
        overall = result.get("overall_score")
        if overall is None:
            overall = result.get("extraction_overall_score")
        if overall is None:
            nested = result.get("extraction")
            overall = getattr(nested, "overall_score", None)
            if overall is None and isinstance(nested, dict):
                overall = nested.get("overall_score")
    payload: dict[str, Any] = {
        "overall_extraction_score": overall,
        "doc_type": doc_type,
        "scoring_method": scoring_method,
    }
    if hasattr(extraction_obj, "__dict__") and (
        not isinstance(result, dict) or detailed
    ):
        payload["fields"] = {
            k: v
            for k, v in vars(extraction_obj).items()
            if k != "field_scores" and not k.startswith("_")
        }
    if field_scores:
        per_field = getattr(extraction_obj, "field_scores", None)
        payload["field_scores"] = dict(per_field) if isinstance(per_field, Mapping) else {}
    payload.update(_field_value_outcomes(expected, predicted, getattr(extraction_obj, "field_scores", None)))
    if hasattr(result, "__dict__"):
        try:
            prf = extraction_binary_metrics(
                expected,
                predicted,
                field_map=field_types,
                doc_class=doc_type,
                result=result,
                doc_text=doc_text,
            )
        except Exception as exc:
            _warn_once(
                f"prf-failed-{doc_type}",
                f"extraction_binary_metrics({doc_type!r}) failed — extraction "
                "PRF fields are DROPPED from the payload for this row",
                exc,
            )
            prf = {}
        for key in _EXTRACT_PRF_KEYS + ("tp", "fp", "fn"):
            if key in prf and prf[key] is not None:
                payload[key] = prf[key]
    elif isinstance(result, dict):
        for key in _EXTRACT_PRF_KEYS + ("tp", "fp", "fn"):
            if key in result:
                payload[key] = result[key]
        payload.update(sh.captured_event_counts(bundles, result))
    if no_requested_truth:
        # SHF-035: a core row whose labels are all on fields it was never asked for is unscored, not a
        # zero: the suite's empty-truth rates (0.0) would pull a run's per-document F1 mean down.
        for key in _EXTRACT_PRF_KEYS:
            payload.pop(key, None)
    if isinstance(result, dict) and result.get("unlabeled_fields") is not None:
        # The dojo's per-row presence contract, verbatim: the unlabeled
        # key-entity fields this row scored (or none).
        payload["unlabeled_fields"] = result["unlabeled_fields"]
    # SHF-026 takes a field outside the subclass schema out of scoring, not out of schema adherence:
    # a predicted key the subclass schema does not offer is still reported as an extra key.
    outside = {name: unscoped_predicted[name] for name, reason in subclass_notes.items()
               if reason == sh.OUTSIDE_SUBCLASS_SCHEMA and name in unscoped_predicted}
    payload.update(assess_extraction_payload({**predicted, **outside, **parse_facts}, doc_type, doc_subclass=sub))
    if sh.is_active("SHF-001"):
        counts = sh.hallucination_counts(doc_type, raw_expected, predicted)
        # A field SHF-018 removed is not scored, so it is not a hallucination and not in the
        # denominator. Leaving it in the denominator diluted the rate after the prediction was popped.
        # SHF-026: a field outside the subclass schema is not scored either, nor (SHF-035) a field a
        # core row's extraction was never asked for.
        excluded = {name for name, reason in subclass_notes.items()
                    if reason in ("not_in_subclass_schema", sh.OUTSIDE_SUBCLASS_SCHEMA, sh.NOT_REQUESTED)}
        if excluded:
            absent = [name for name in sh.documented_absent_fields(doc_type, raw_expected) if name not in excluded]
            hits = [name for name in counts["hallucinated_fields"] if name not in excluded]
            counts = {
                "n_documented_absent": len(absent),
                "n_hallucinated": len(hits),
                "hallucinated_fields": hits,
                "hallucination_rate": round(len(hits) / len(absent), 4) if absent else None,
            }
        payload.update(counts)
    if subclass_notes:
        payload["subclass_unscored"] = subclass_notes
    if doc_type == "merger_agreement" and raw_expected.get("maud_clause_labels"):
        # SAND-032: a row whose only gold is MAUD question→answer labels has a suite
        # field map that never meets it, so the headline is MAUD accuracy. SHF-020: once
        # the row labels a subclass entity field, that suite score is the headline and
        # MAUD stays beside it.
        maud = score_maud(unit_predicted, raw_expected["maud_clause_labels"])
        payload.update(maud)
        payload["suite_overall_extraction_score"] = payload["overall_extraction_score"]
        if merger_schema and payload["overall_extraction_score"] is not None:
            payload["merger_schema_headline"] = True
            payload["scoring_method"] = f"{scoring_method}+merger_schema"
        else:
            payload["overall_extraction_score"] = maud["maud_accuracy"]
            payload["scoring_method"] = f"{scoring_method}+maud"
    if contract_schema and payload["overall_extraction_score"] is not None:
        # SHF-021: a contract labelled on its entity schema keeps that suite score as the
        # headline; CUAD presence F1 / precision / recall stay beside it where CUAD has gold.
        labels = raw_expected.get("cuad_clause_labels")
        if labels and gt_categories(labels):
            payload.update(score_cuad(unit_predicted, labels))
        elif sh.is_active("SHF-016") and "cuad_clause_labels" in raw_expected and not gt_categories(labels):
            # A present map that names no category, including an empty dict, is unlabeled.
            # A missing key is not a CUAD row and stays unmarked.
            payload["cuad_unlabeled"] = True
        payload["suite_overall_extraction_score"] = payload["overall_extraction_score"]
        payload["contract_schema_headline"] = True
        payload["scoring_method"] = f"{scoring_method}+contract_schema"
    elif doc_type == "contract" and raw_expected.get("cuad_clause_labels"):
        # SAND-032: contract GT is CUAD clause spans only; headline = CUAD
        # category-detection F1 within the row's labeled universe. SHF-016: a row whose CUAD
        # label map names no category has an empty universe, so the F1 is None and would
        # overwrite the suite headline, leaving the row unscoreable even when its reviewed
        # field labels (merged at truth prep) score it. The suite headline stands in and the
        # row is marked ``cuad_unlabeled``; the raw side keeps the Dojo pin's None.
        if sh.is_active("SHF-016") and not gt_categories(raw_expected["cuad_clause_labels"]):
            payload["cuad_unlabeled"] = True
        else:
            cuad = score_cuad(unit_predicted, raw_expected["cuad_clause_labels"])
            payload.update(cuad)
            payload["suite_overall_extraction_score"] = payload["overall_extraction_score"]
            payload["overall_extraction_score"] = cuad["cuad_presence_f1"]
            payload["scoring_method"] = f"{scoring_method}+cuad"
    if wrong_class and payload["overall_extraction_score"] is None:
        # SHF-035: a misclassified core row whose true class core holds no label is still a sorter error: a
        # zero, as a full row with the same read scores, never an unscored row.
        payload["overall_extraction_score"] = 0.0
    return payload


def _field_value_outcomes(expected: Mapping[str, Any], predicted: Mapping[str, Any],
                          per_field: Any) -> dict[str, int]:
    """Per-field outcomes on the targeted fields (``n_targeted``, ``n_value_correct``,
    ``n_value_wrong``, ``n_value_partial``): the Dojo's ``field_value_outcomes``, served by the
    pain-point adapter (``eval/pain_points.py``, the vendored Dojo's ``pipeline.pain_points``). The
    detailed suite path (corporate records, any row with a subclass) returns no ``tp`` / ``fn``,
    so these are the event counts there. Empty when the scorer returned no per-field scores.
    """
    from mailroom_sandbox.eval.pain_points import field_value_outcomes

    return field_value_outcomes(expected, predicted, per_field)


def _norm_label(value: Any) -> str:
    return " ".join(str(value or "").strip().lower().split()).replace(" ", "_")


def _subclass_token(doc_class: Any, subclass: Any) -> str:
    """Canonical subclass token, as the sorter task and the split units compare them
    (``experiment_splits._subclass_token``: the Dojo's ``normalize_corpus_subclass``)."""
    from mailroom_sandbox.experiment_splits import _subclass_token as token

    text = str(subclass or "").strip()
    return token(_norm_label(doc_class), text) if text else ""


def _dojo_subclass_match(expected: Any, predicted: Any) -> bool:
    """The Dojo pin's predicate (``pipeline_subclass_match``): class-blind, raw strings."""
    from llm_dojo_scoring.pipeline.pipeline_scoring import pipeline_subclass_match

    return bool(pipeline_subclass_match(expected, predicted))


def corrected_subclass_truth(doc_id: Any, expected_class: Any, expected_subclass: Any) -> str | None:
    """SHF-013: the reviewed subclass that replaces this document's Hub subclass, or None.

    Only while SHF-013 is current (``scoring_hotfixes.corrected_subclass``: the correction must
    name the row's class and the Hub value it was reviewed against). Applied on the canonical
    (SHF-012) side only; the raw Dojo-pin side always keeps the Hub truth.
    """
    from mailroom_sandbox import scoring_hotfixes as sh

    if doc_id is None or not sh.enabled("SHF-013"):
        return None
    return sh.corrected_subclass(doc_id, expected_class, expected_subclass)


def subclass_correct(expected_class: Any, expected_subclass: Any, predicted_class: Any,
                     predicted_subclass: Any, *, doc_id: Any = None) -> tuple[float, float] | None:
    """``(raw Dojo-pin, hotfixed)`` subclass correctness of one document; None without truth.

    Hotfixed (SHF-012): right class and the same canonical subclass token. Raw: the Dojo's
    class-blind exact string match. With ``doc_id``, SHF-013's reviewed subclass correction
    replaces the Hub subclass on the hotfixed side, as in isolated sorter scoring.
    """
    from mailroom_sandbox import scoring_hotfixes as sh

    if not str(expected_subclass or "").strip():
        return None
    raw = float(_dojo_subclass_match(expected_subclass, predicted_subclass))
    if not sh.enabled("SHF-012"):
        return raw, raw
    truth = corrected_subclass_truth(doc_id, expected_class, expected_subclass) or expected_subclass
    ok = (_norm_label(expected_class) == _norm_label(predicted_class)
          and _subclass_token(expected_class, truth)
          == _subclass_token(predicted_class, predicted_subclass))
    return raw, float(ok)


def score_subclass(
    expected_class: Sequence[Any],
    expected_subclass: Sequence[Any],
    predicted_class: Sequence[Any],
    predicted_subclass: Sequence[Any],
    doc_ids: Sequence[Any] | None = None,
) -> dict[str, Any]:
    """Subclass accuracy and macro-F1, joint with the class, dual reported (SHF-012, SHF-013).

    Each label is ``class/subclass`` on the canonical subclass token, so a document whose class
    is wrong has a wrong subclass (it stays in the denominator), two classes' ``other``
    subclasses never match, and ``Distributor`` meets ``distributor``. A row without a truth
    subclass is left out and counted (``subclass_n_no_truth``). ``subclass_accuracy_given_class``
    is the conditional figure over class-correct rows, named so it is never read as the joint one.
    ``raw_dojo`` holds the Dojo pin's class-blind raw-string figures. With ``doc_ids``, SHF-013's
    reviewed subclass corrections replace the Hub subclass on the canonical side (counted under
    ``subclass_corrections_applied``); the raw side keeps the Hub truth.
    """
    from mailroom_sandbox import scoring_hotfixes as sh
    from mailroom_sandbox.experiment_stats import macro_f1

    n = len(expected_class)
    if not (len(expected_subclass) == len(predicted_class) == len(predicted_subclass) == n):
        raise ValueError("subclass vectors differ in length")
    if doc_ids is not None and len(doc_ids) != n:
        raise ValueError("subclass vectors differ in length")
    fixed_on = sh.enabled("SHF-012")
    ids = list(doc_ids) if doc_ids is not None else [None] * n
    corrected = [corrected_subclass_truth(i, ec, es) if fixed_on and str(es or "").strip() else None
                 for i, ec, es in zip(ids, expected_class, expected_subclass)]

    def compute(canonical: bool) -> dict[str, Any]:
        truth: list[str] = []
        pred: list[str] = []
        given: list[bool] = []
        no_truth = 0
        for ec, es, pc, ps, fix in zip(expected_class, expected_subclass, predicted_class, predicted_subclass,
                                       corrected):
            if not str(es or "").strip():
                no_truth += 1
                continue
            if canonical:
                truth.append(f"{_norm_label(ec)}/{_subclass_token(ec, fix or es)}")
                pred.append(f"{_norm_label(pc)}/{_subclass_token(pc, ps)}")
                if _norm_label(ec) == _norm_label(pc):
                    given.append(truth[-1] == pred[-1])
            else:  # the Dojo pin: class-blind, a hit only on equal non-empty raw strings
                truth.append(str(es).strip().lower())
                hit = _dojo_subclass_match(es, ps)
                # A miss keeps the predicted label, so macro-F1 counts its false positive; only a
                # Dojo miss that folds to the truth label (a case difference) gets a distinct label.
                label = str(ps or "").strip().lower() or "__none__"
                pred.append(truth[-1] if hit else (f"__miss__{label}" if label == truth[-1] else label))
                if _norm_label(ec) == _norm_label(pc):
                    given.append(hit)
        out: dict[str, Any] = {"subclass_n": len(truth), "subclass_n_no_truth": no_truth}
        if truth:
            out["subclass_accuracy"] = round(sum(t == p for t, p in zip(truth, pred)) / len(truth), 6)
            out["subclass_f1_macro"] = round(macro_f1(truth, pred), 6)
        if given:
            out["subclass_accuracy_given_class"] = round(sum(given) / len(given), 6)
            out["subclass_n_given_class"] = len(given)
        return out

    raw = compute(False)
    fixed = compute(True) if fixed_on else raw
    applied = sum(1 for c in corrected if c is not None)
    if fixed_on and doc_ids is not None:
        fixed["subclass_corrections_applied"] = applied
    keys = ("subclass_accuracy", "subclass_f1_macro", "subclass_accuracy_given_class", "subclass_n")
    used = (["SHF-012"] if fixed_on else []) + (["SHF-013"] if applied else [])
    dual = sh.merge_dual(raw, fixed, used, keys=keys)
    return {**{k: v for k, v in dual.items() if k not in ("raw_dojo", "scoring_hotfixes",
                                                          "scoring_hotfixes_changed")},
            "subclass_raw_dojo": dual["raw_dojo"], "subclass_scoring_hotfixes": dual["scoring_hotfixes"],
            "subclass_scoring_hotfixes_changed": dual["scoring_hotfixes_changed"]}


#: Isolated tasks whose answer names a subclass (SHF-013): the sorter (``task: isolated`` runs it) and
#: the sorter_reviewer (a Decisions model acting as the sorter, H5 arm B).
SORTER_SUBCLASS_TASKS = frozenset({"sorter", "sorter_reviewer"})


def sorter_subclass_row(row: Mapping[str, Any], pred: Mapping[str, Any]) -> dict[str, Any] | None:
    """One sorter answer's subclass outcome (SHF-013) on the corrected and the Hub truth; None without truth.

    Joint with the class: a wrong or abstained class is a wrong subclass. The predicted subclass is
    ``doc_subclass``, else ``contract_subtype``; both sides compare as canonical tokens of the truth
    class (``experiment_splits._subclass_token``), so ``Distributor`` meets ``distributor`` and
    ``Affiliate_Agreements`` meets ``affiliate``. A reviewed correction
    (``scoring_hotfixes.corrected_subclass``) replaces the Hub subclass in ``subclass_match``;
    ``hub_subclass_match`` keeps the outcome on the Hub truth.
    """
    from mailroom_sandbox import scoring_hotfixes as sh
    from mailroom_sandbox.experiment_splits import _subclass_token as token

    truth_class = str(row.get("expected_doc_class") or row.get("doc_type") or "").strip()
    hub = str(row.get("expected_subclass") or "").strip()
    if not truth_class or not hub:
        return None
    corrected = sh.corrected_subclass(row.get("id"), truth_class, hub)
    predicted_class = str(pred.get("doc_type") or "")
    predicted = str(pred.get("doc_subclass") or pred.get("contract_subtype") or "").strip()
    abstained = bool(pred.get("abstained") or pred.get("route_to_human") or not predicted_class.strip())

    def fold(label: str) -> str:
        return _norm_label(label).replace("-", "_")

    class_ok = not abstained and fold(truth_class) == fold(predicted_class)

    def match(truth: str) -> float:
        return float(bool(class_ok and predicted and token(truth_class, truth) == token(truth_class, predicted)))

    out: dict[str, Any] = {"expected_subclass": corrected or hub, "predicted_subclass": predicted or None,
                           "subclass_match": match(corrected or hub), "hub_subclass_match": match(hub)}
    if corrected is not None:
        out["subclass_corrected"] = True
        out["hub_subclass"] = hub
    return out


def sorter_subclass_scores(pairs: Sequence[tuple[Mapping[str, Any], Mapping[str, Any] | None]]) -> dict[str, Any]:
    """Run-level subclass scores of an isolated sorter / sorter_reviewer run (SHF-013), dual reported.

    ``pairs`` are ``(locked dataset row, item entry)``; the entry carries ``pred`` and ``error`` /
    ``ok``. A failed entry whose row has a truth subclass scores 0 (it named no class); a row without
    a truth subclass, or without an entry, is left out. The headline (``subclass_scored``,
    ``subclass_match``, ``subclass_by_class`` keyed by truth class, ``subclass_corrections_applied``)
    is on the corrected truth; ``raw_dojo`` holds the same figures on the Hub truth, since the Dojo
    pin scores no subclass for these tasks. Empty when SHF-013 is not current (the pre-fix record).
    """
    from mailroom_sandbox import scoring_hotfixes as sh

    if "SHF-013" not in sh.current_ids():
        return {}
    fixed: list[tuple[str, bool]] = []
    raw: list[tuple[str, bool]] = []
    corrections = 0
    for row, entry in pairs:
        if entry is None:
            continue
        failed = bool(entry.get("error")) or entry.get("ok") is False
        out = sorter_subclass_row(row, {} if failed else (entry.get("pred") or {}))
        if out is None:
            continue
        cls = str(row.get("expected_doc_class") or row.get("doc_type") or "").strip()
        fixed.append((cls, bool(out["subclass_match"])))
        raw.append((cls, bool(out["hub_subclass_match"])))
        corrections += bool(out.get("subclass_corrected"))

    def aggregate(results: list[tuple[str, bool]]) -> dict[str, Any]:
        by_class: dict[str, list[bool]] = {}
        for cls, ok in results:
            by_class.setdefault(cls, []).append(ok)
        return {
            "subclass_scored": len(results),
            "subclass_match": round(sum(ok for _, ok in results) / len(results), 6) if results else None,
            "subclass_by_class": {c: {"n": len(v), "correct": sum(v), "accuracy": round(sum(v) / len(v), 6)}
                                  for c, v in sorted(by_class.items())},
        }

    headline = {**aggregate(fixed), "subclass_corrections_applied": corrections}
    return sh.merge_dual(aggregate(raw), headline, ["SHF-013"],
                         keys=("subclass_scored", "subclass_match", "subclass_by_class"))


def predicted_subclass(result: Mapping[str, Any]) -> str:
    """The subclass a pipeline result names for its final class (SHF-012).

    A contract's subclass is its CUAD family (``contract_subtype``), other classes' the
    ``doc_subclass``; the graph moves both to the reviewer's answer when it overrode the class.
    Falls back to the compiled report's subclass for items recorded before SHF-012.
    """
    keys = ("contract_subtype", "doc_subclass", "subtype") if _norm_label(result.get("doc_type")) == "contract" \
        else ("doc_subclass", "subtype", "contract_subtype")
    for key in keys:
        if result.get(key):
            return str(result[key])
    data = result.get("extracted_data")
    report = (data.get("_report") or {}) if isinstance(data, Mapping) else {}
    return str(report.get("doc_subclass") or "") if isinstance(report, Mapping) else ""


def score_stage(expected: list[str], predicted: list[str]) -> dict[str, Any]:
    acc = accuracy(expected, predicted)
    matches = [exact_match(p, e) for p, e in zip(predicted, expected)]
    return {
        "stage_correct": acc,
        "stage_correct_ci": bootstrap_ci(matches) if matches else {},
        "n": len(expected),
    }


def mean_or_zero(values: list[float]) -> float:
    return sum(values) / len(values) if values else 0.0


def aggregate_schema_adherence(rows: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    """Run-level parse/schema rates from per-row ``score_extraction_row`` dicts."""
    return merge_schema_adherence(rows)


def serving_headlines() -> list[str]:
    return list(headline_metrics("local_vs_api"))


def attach_serving_identity(record: dict[str, Any]) -> dict[str, Any]:
    """Stamp ``serving_kind`` from provider/profile. Do not invent timings.

    The dojo classifier has no ``modal`` category and maps the ``modal-vllm``
    profile to ``local`` — the sandbox's own bucket table is authoritative for
    its records (DMR-049 G), so a Modal run never lands in the local bucket.
    """
    if "serving_kind" not in record:
        record["serving_kind"] = _sandbox_serving_kind(record) or classify_serving_kind(record)
    return record


_SANDBOX_MODAL_PROFILES = ("modal-vllm",)
_SANDBOX_LOCAL_PROFILES = ("ollama", "vllm-local", "vllm-remote", "llamacpp", "lmstudio")
_SANDBOX_API_PROFILES = ("openrouter",)


def _sandbox_serving_kind(record: Mapping[str, Any]) -> str | None:
    """The sandbox bucket for a record, or None when it is not sandbox-scoped."""
    profile = str(record.get("profile") or "")
    provider = str(record.get("provider") or "").lower()
    if profile in _SANDBOX_MODAL_PROFILES or "modal" in profile:
        return "modal"
    if profile in _SANDBOX_API_PROFILES or provider == "openrouter":
        return "api"
    if profile in _SANDBOX_LOCAL_PROFILES or provider in {
        "vllm",
        "ollama",
        "llamacpp",
        "lmstudio",
        "generic",
    }:
        return "local"
    return None


def serving_record(
    *,
    provider: str | None,
    profile: str | None = None,
    model: str | None = None,
    prompt_version: str | None = None,
    task: str | None = None,
    dataset_fingerprint: str | None = None,
    scores: Mapping[str, Any] | None = None,
    extra: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Build a dojo-comparable serving record. Missing timings stay omitted."""
    rec: dict[str, Any] = {
        "provider": provider,
        "profile": profile or provider,
        "model": model,
        "prompt_version": prompt_version,
        "task": task,
        "dataset_fingerprint": dataset_fingerprint,
    }
    if scores:
        rec["scores"] = dict(scores)
    if extra:
        for key, value in extra.items():
            if value is not None:
                rec[key] = value
    rec = {k: v for k, v in rec.items() if v is not None}
    return attach_serving_identity(rec)


def compare_local_vs_api(
    local: Mapping[str, Any] | Sequence[Any],
    api: Mapping[str, Any] | Sequence[Any],
    *,
    quality_metric: str | None = None,
) -> dict[str, Any]:
    """Importable ``get_suite('local_vs_api')`` comparison (no API key required)."""
    kwargs: dict[str, Any] = {}
    if quality_metric:
        kwargs["quality_metric"] = quality_metric
    return get_suite("local_vs_api").score(local, api, **kwargs)


_DERIVED_COMPARISON_TASKS = ("local_vs_api", "sorter_vs_modernbert")


def compare_from_records(
    records: Sequence[Mapping[str, Any]],
    *,
    group: str | int | None = None,
) -> dict[str, Any]:
    """Partition an experiment log and compare local (or Modal) vs API-key runs.

    Dojo ``split_local_api`` no longer folds ``modal-vllm`` into ``local``
    (#21); the sandbox splitter keeps its own Modal bucket (DMR-049) and a
    Modal↔API comparison still goes through ``get_suite("local_vs_api")`` after
    ``to_dojo_serving_record`` so Grant cost-compare logs work without a live
    GPU.

    Rows are grouped by FULL identity (serving kind, model, prompt, task,
    dataset fingerprint / revision, split, draw seed) before comparing, because
    the dojo marks a leg that pools runs differing on any of them
    ``identity_mixed`` and ``emit_serving_scorecard`` refuses it. A local-side
    leg is paired with an API-side leg only when they measured the same thing
    (:func:`mailroom_sandbox.serving_groups.pair_legs`), so a multi-model log
    yields one comparison per comparable pair — ``payload["groups"]`` — instead
    of one pooled, meaningless one.

    ``payload["comparison"]`` (and ``table`` / ``scorecard`` / ``cost`` /
    ``markdown``) are filled when exactly one pair exists or ``group``
    (1-based index or unique label substring) selects one; with several pairs
    and no ``group`` they stay ``None`` and ``note`` lists the choices.
    Legs that found no counterpart are listed under ``unpaired``.
    """
    from mailroom_sandbox.serving_groups import group_legs, pair_legs, select_pair

    # `sandbox eval local_vs_api` / `sorter_vs_modernbert` log their own
    # comparison output as a record; that is a derived result, not a serving
    # run, and would only appear as an unpaired leg on the next --from-log.
    derived = [r for r in records if r.get("task") in _DERIVED_COMPARISON_TASKS]
    rows = [
        to_dojo_serving_record(r) for r in records if r.get("task") not in _DERIVED_COMPARISON_TASKS
    ]
    buckets = split_serving_records(rows)
    local = buckets["local"]
    modal = buckets["modal"]
    api = buckets["api"]
    unknown = buckets["unknown"]
    payload: dict[str, Any] = {
        "local_n": len(local),
        "modal_n": len(modal),
        "api_n": len(api),
        "unknown_n": len(unknown),
        "derived_skipped_n": len(derived),
        "pairs": [],
        "groups": [],
        "unpaired": [],
        "selected_group": None,
        "comparison": None,
        "headlines": serving_headlines(),
        "table": [],
        "scorecard": None,
        "cost": None,
        "markdown": None,
    }
    left = local
    left_label = "local"
    if not left and modal and api:
        left = modal
        left_label = "modal"
        payload["note"] = (
            "Compared Modal vs API via get_suite('local_vs_api'); dojo "
            "identity.serving_kind is 'modal' (no modal→local remap, dojo #21)."
        )
    if not left or not api:
        payload["note"] = (
            "Need API-key (OpenRouter) records plus local (Ollama/vLLM/"
            "llama.cpp/LM Studio) or Modal (modal-vllm) records. Offline "
            "fixtures work without OPENROUTER_API_KEY."
        )
        return payload
    # pair_comparable_runs pairs single runs (record-level); the group pairs
    # below are the leg-level comparisons.
    pairs = pair_comparable_runs(rows)
    suite = get_suite("local_vs_api")
    payload["pairs"] = [suite.score(a, b) for a, b in pairs]

    bucket_of = lambda rec: str(rec.get("serving_kind") or "unknown")  # noqa: E731
    left_legs = group_legs(left, bucket_of)
    api_legs = group_legs(api, bucket_of)
    leg_pairs, lone_left, lone_api = pair_legs(left_legs, api_legs)
    payload["left_serving"] = left_label
    for idx, pair in enumerate(leg_pairs, start=1):
        comparison = suite.score(pair.left.rows, pair.right.rows)
        payload["groups"].append(
            {
                "group": idx,
                "label": pair.label,
                "left_serving": left_label,
                "key": pair.key,
                "local_identity": pair.left.identity,
                "api_identity": pair.right.identity,
                "local_n": len(pair.left.rows),
                "api_n": len(pair.right.rows),
                "comparison": comparison,
                "incomparable_reason": comparison.get("incomparable_reason"),
            }
        )
    for side, legs in ((left_label, lone_left), ("api", lone_api)):
        for leg in legs:
            payload["unpaired"].append(
                {
                    "side": side,
                    "label": leg.label,
                    "identity": leg.identity,
                    "n": len(leg.rows),
                    "reason": (
                        "no opposite-side leg measured the same task / prompt / "
                        "dataset fingerprint / revision / split / draw seed"
                    ),
                }
            )
    if not leg_pairs:
        payload["note"] = (
            f"{len(left_legs)} {left_label} leg(s) and {len(api_legs)} API leg(s) found, "
            "but none measured the same task / prompt / dataset (fingerprint, "
            "revision, split, draw seed) — nothing comparable. See `unpaired`."
        )
        return payload

    chosen = None
    if group is not None:
        chosen = select_pair(leg_pairs, group)
    elif len(leg_pairs) == 1:
        chosen = leg_pairs[0]
    else:
        choices = "; ".join(f"{g['group']}: {g['label']}" for g in payload["groups"])
        payload["note"] = (
            f"{len(leg_pairs)} comparable groups (one comparison each in `groups`); "
            f"pass group=<n|label> (CLI: --group) to pick one for the headline. {choices}"
        )
    if chosen is not None:
        idx = leg_pairs.index(chosen) + 1
        comparison = payload["groups"][idx - 1]["comparison"]
        payload["selected_group"] = idx
        payload["comparison"] = comparison
        payload["table"] = comparison.get("table") or []
        payload["scorecard"] = comparison.get("scorecard")
        payload["cost"] = comparison.get("cost")
        payload["markdown"] = comparison.get("markdown")
    elif payload["groups"]:
        payload["markdown"] = "\n\n".join(
            f"### Group {g['group']}: {g['label']}\n\n{g['comparison'].get('markdown') or ''}".rstrip()
            for g in payload["groups"]
        )
    return payload


class ScorecardEmissionError(ProvenanceExportError):
    """A scorecard cannot be emitted with honest provenance — never downgraded.

    A :class:`~llm_dojo_scoring.scorecard_honesty.ProvenanceExportError` (so
    ``except ProvenanceExportError`` still catches it) that carries the sandbox
    hint: ``field`` is the missing/contradicted provenance key, ``group`` the
    comparison group it was raised for, ``hint`` how to supply it. :meth:`one_line`
    is the single-line CLI reason.
    """

    def __init__(
        self,
        message: str,
        *,
        field: str | None = None,
        group: str | int | None = None,
        hint: str | None = None,
    ) -> None:
        super().__init__(message)
        self.field = field
        self.group = group
        self.hint = hint

    def one_line(self) -> str:
        return " ".join(str(self).split())


_REVISION_HINT = (
    "pin a Hub revision (run through a job spec whose dataset pins a 40-hex "
    "`revision`, e.g. job.spec.FAMILY_HF_REVISION) or pass `--dataset-revision "
    "<40-hex Hub sha>` with the real revision the run scored; it is never derived "
    "from the dataset fingerprint"
)


_FULL_SHA = re.compile(r"[0-9a-f]{40}")


def validate_dataset_revision(value: str) -> str:
    """A caller-supplied ``dataset_revision`` must be a full 40-hex Hub sha.

    A branch name (``main``) moves and a short sha is ambiguous; neither is a
    revision a scorecard can honestly claim, so both raise.
    """
    rev = str(value or "").strip().lower()
    if not _FULL_SHA.fullmatch(rev):
        raise ScorecardEmissionError(
            f"dataset_revision {value!r} is not a full 40-hex Hub commit sha; "
            "resolve the branch/tag to the commit the rows were scored from",
            field="dataset_revision",
            hint=_REVISION_HINT,
        )
    return rev


class _CollectSink:
    """In-memory sink: validates a whole emission before anything is written."""

    def __init__(self) -> None:
        self.records: list[Any] = []

    def emit(self, record: Any) -> None:
        self.records.append(record)

    def flush(self) -> None:
        return None


def _leg_revisions(comparison: Mapping[str, Any]) -> dict[str, str]:
    ident = ((comparison.get("scorecard") or {}).get("identity")) or {}
    return {
        side: str((ident.get(side) or {}).get("dataset_revision") or "")
        for side in ("local", "api")
    }


def _check_override_agrees(
    comparison: Mapping[str, Any], provenance: Mapping[str, Mapping[str, Any]] | None
) -> None:
    """A caller-supplied revision may fill a gap, never contradict the records."""
    recorded = _leg_revisions(comparison)
    for side, stamp in (provenance or {}).items():
        claimed = str((stamp or {}).get("dataset_revision") or "")
        have = recorded.get(side) or ""
        if claimed and have and claimed != have:
            raise ScorecardEmissionError(
                f"{side} leg records dataset_revision {have[:12]} but the supplied "
                f"provenance claims {claimed[:12]}; refusing to restamp a scorecard "
                "with a different revision than the run scored",
                field="dataset_revision",
            )


def emit_local_vs_api_scorecard(
    comparison: Mapping[str, Any],
    *,
    run_id: str | None = None,
    metadata: Mapping[str, Any] | None = None,
    provenance: Mapping[str, Mapping[str, Any]] | None = None,
    emitter: Emitter | None = None,
) -> dict[str, Any]:
    """Persist local and API T0/T1 as separate scorecards (never averaged).

    The dojo (v0.22) refuses to emit a metric without a provenance stamp
    (``dataset_revision``, ``prompt_id``, ``serving_kind``, ``model_id``) and
    refuses an ``identity_mixed`` leg; that refusal is RAISED
    (:class:`ScorecardEmissionError`, a ``ProvenanceExportError``) — nothing is
    written and nothing is downgraded to a report entry. ``provenance`` is the
    optional ``{"local": {...}, "api": {...}}`` override; keys it leaves out
    come from the leg's own records, which is why serving records carry
    ``dataset_revision`` (and ``split`` / ``draw_seed`` where known — see
    ``job.metrics.lock_dataset_provenance``). ``dataset_revision`` is never
    derived from the dataset fingerprint, and an override may fill a gap but
    never contradict a revision the records already carry.
    """
    _check_override_agrees(comparison, provenance)
    em = emitter or Emitter(sinks=[LocalManifestSink(scores_path(run_id, metadata=metadata))])
    try:
        return emit_serving_scorecard(
            comparison, run_id=run_id, emitter=em, provenance=provenance
        )
    except ScorecardEmissionError:
        raise
    except ProvenanceExportError as exc:
        field = "dataset_revision" if "dataset_revision" in str(exc) else None
        hint = _REVISION_HINT if field else None
        raise ScorecardEmissionError(
            f"{exc}" + (f" [sandbox: {hint}]" if hint else ""),
            field=field,
            hint=hint,
        ) from exc


def emit_group_scorecards(
    compared: Mapping[str, Any],
    *,
    run_id: str | None = None,
    metadata: Mapping[str, Any] | None = None,
    provenance: Mapping[str, Mapping[str, Any]] | None = None,
) -> list[dict[str, Any]]:
    """Emit one scorecard per comparable group of :func:`compare_from_records`.

    One group keeps ``run_id`` unchanged (back-compatible); several get
    ``<run_id>.g<n>`` so their rows never collide. Every group is validated
    against an in-memory sink BEFORE any is written, and a group that cannot be
    emitted with honest provenance — missing ``dataset_revision``, an
    incomparable (``identity_mixed``) leg — RAISES
    :class:`ScorecardEmissionError` naming the group. There is no "refused"
    entry, no skip and no fabricated stamp: the call either writes every
    group's scorecard or none.
    """
    groups = list(compared.get("groups") or [])
    plan: list[tuple[dict[str, Any], Mapping[str, Any], str | None]] = []
    for entry in groups:
        comparison = entry.get("comparison") or {}
        gid = f"{run_id}.g{entry['group']}" if run_id and len(groups) > 1 else run_id
        label = f"group {entry['group']} ({entry['label']})"
        if comparison.get("incomparable"):
            raise ScorecardEmissionError(
                f"local_vs_api {label}: cannot emit a scorecard for an incomparable "
                f"comparison ({comparison.get('incomparable_reason')}); fix the "
                "records so the legs measure the same thing, or drop the group",
                field=str(comparison.get("incomparable_reason") or "identity"),
                group=entry["group"],
            )
        plan.append(({"group": entry["group"], "label": entry["label"], "run_id": gid}, comparison, gid))

    def _emit(comparison: Mapping[str, Any], gid: str | None, entry: Mapping[str, Any], em: Emitter | None) -> None:
        try:
            emit_local_vs_api_scorecard(
                comparison, run_id=gid, metadata=metadata, provenance=provenance, emitter=em
            )
        except ScorecardEmissionError as exc:
            label = f"group {entry['group']} ({entry['label']})"
            raise ScorecardEmissionError(
                f"local_vs_api {label}: scorecard not emitted: {exc}",
                field=exc.field,
                group=entry["group"],
                hint=exc.hint,
            ) from exc

    # Validate every group first so a late failure cannot leave a partial manifest.
    for entry, comparison, gid in plan:
        _emit(comparison, gid, entry, Emitter(sinks=[_CollectSink()]))
    results: list[dict[str, Any]] = []
    for entry, comparison, gid in plan:
        _emit(comparison, gid, entry, None)
        results.append({**entry, "emitted": True})
    return results


def score_one_serving_run(record: Mapping[str, Any]) -> dict[str, Any]:
    return score_serving_run(record)


def canonical_serving_keys() -> tuple[str, ...]:
    return CANONICAL_SERVING_KEYS
