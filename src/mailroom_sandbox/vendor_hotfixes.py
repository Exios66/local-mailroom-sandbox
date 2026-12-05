"""Sandbox hotfixes over the vendored llm-mailroom snapshot, until upstream catches up.

``vendor/`` stays byte-identical to its pin (``tests/test_vendor_drift.py``), so a fix the
experiments need before the owning repo ships it is installed here, at activation, as a
wrapper around one vendored function. Each hotfix is bound to the exact source of the
function it wraps:

- the target's ``inspect.getsource`` sha256 must equal ``source_sha256``. After a vendor
  refresh changes the function, the hotfix is not applied and its status is ``stale``:
  ``sandbox run preflight`` fails until the hotfix is re-validated against the new code or
  retired because upstream shipped the fix.
- every run lock records the hotfix set (``dependency_sources.describe()["hotfixes"]``): ids,
  target fingerprints and the sha256 of this module, so results name the code that scored them.

Add a hotfix only for pipeline behavior an experiment depends on, with a test, an upstream
issue or PR in ``upstream`` and the CHANGELOG entry. Scoring corrections do not go here: they
live in ``scoring_hotfixes.py``, dual reported beside the Dojo pin's raw values. See
``docs/vendor-hotfixes.md`` and ``docs/scoring-hotfixes.md``.

``attr`` may name a method (``Class.method``); the wrapper then replaces it on the class.
"""

from __future__ import annotations

import copy
import difflib
import contextvars
import functools
import hashlib
import importlib
import threading
import inspect
import logging
import json
import math
import re
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Mapping, Sequence

_log = logging.getLogger("mailroom_sandbox.vendor_hotfixes")

_MARK = "_sandbox_hotfix"


@dataclass(frozen=True)
class Hotfix:
    id: str
    module: str
    attr: str
    source_sha256: str  # sha256 of inspect.getsource(<vendored target>) the fix was written against
    upstream: str
    summary: str
    install: Callable[[Any, Callable[..., Any]], Callable[..., Any]]
    # Other functions whose behavior the fix relies on: (attr, sha256), the attr in the same
    # module, or "other.module:attr" in another one. Any mismatch makes the whole fix stale,
    # like a change to the target itself.
    also: tuple[tuple[str, str], ...] = ()
    # Re-run on an already-applied fix, for side effects a test or a reload can undo (route rules).
    refresh: Callable[[Any], None] | None = None


def corporate_record_type_for(subclass: Any) -> str | None:
    """The Hub ``record_type`` a corporate-record subclass implies (Dojo ``corporate_record_schema``).

    The sorter catalog has eleven corporate subclasses, the Hub ``record_type`` inventory five;
    Dojo maps each subclass onto one (indenture, board_resolution, officer_certificate and
    subsidiary_list are ``other``; charter_amendment and certificate_of_formation are
    ``articles_of_incorporation``). Unknown tokens map to nothing.
    """
    from langchain_agents.doc_inventories import sorter_subclass_catalog  # type: ignore
    from llm_dojo_scoring.schemas import corporate_record_schema as crs

    token = str(subclass or "").strip().lower()
    if token not in sorter_subclass_catalog("corporate_record"):
        return None
    return crs.subclass_schema(token).record_type or None


def _install_record_type_from_subclass(_module: Any, original: Callable[..., Any]) -> Callable[..., Any]:
    @functools.wraps(original)
    def enrich_extraction(extracted: dict | None = None, *, doc_type: str | None = None,
                          extract_class: str | None = None, subtype: str | None = None) -> dict:
        out = original(extracted, doc_type=doc_type, extract_class=extract_class, subtype=subtype)
        # Upstream backfills a null record_type from the subclass only when the subclass is one
        # of the five Hub tokens; the other six corporate subclasses left it null.
        if str(doc_type or "") == "corporate_record" and subtype and not out.get("record_type"):
            token = corporate_record_type_for(subtype)
            if token:
                out["record_type"] = token
        return out

    return enrich_extraction


def _install_subclass_schemas(module: Any, original: Callable[..., Any]) -> Callable[..., Any]:
    """HF-023 (job.subclass_schemas): the predicted subclass picks the extraction schema.

    ``extract_node`` builds the specialist handoff from the document state, then instantiates
    the specialist once for the whole (possibly chunked) extraction. The handoff wrapper records
    the choice (``subclass_extraction.record_choice``); the instantiate wrapper hands it to that
    one agent instance (``bind_choice``). Off, both pass straight through.
    """
    from mailroom_sandbox import subclass_extraction as sx

    handoff = module._build_handoff_context
    if getattr(handoff, _MARK, None) != "HF-023":
        @functools.wraps(handoff)
        def _build_handoff_context(state):
            out = handoff(state)
            sx.record_choice(state)
            return out

        setattr(_build_handoff_context, _MARK, "HF-023")
        module._build_handoff_context = _build_handoff_context

    @functools.wraps(original)
    def _instantiate_specialist(agent_fn, handoff_context):
        agent = original(agent_fn, handoff_context)
        sx.bind_choice(agent)
        return agent

    return _instantiate_specialist


def _install_review_fields(module: Any, original: Callable[..., Any]) -> Callable[..., Any]:
    """HF-024 (job.subclass_schemas): the judge and the arbiter see the fields extraction was asked for.

    ``_clean_fields_for_judge`` builds the extraction the judge, the arbiter and the retry summary
    read; ``CompletenessJudge._field_list`` is the judge's expected-field list. Both drop the fields
    HF-023's narrowed schema left out for this document (``subclass_extraction.review_fields`` and
    ``review_field_list`` read the document's call-guard scope). Off or on a fallback, both pass through.
    """
    from agents.judge import CompletenessJudge

    from mailroom_sandbox import subclass_extraction as sx

    field_list = CompletenessJudge.__dict__["_field_list"].__func__
    if getattr(field_list, _MARK, None) != "HF-024":
        @functools.wraps(field_list)
        def _field_list(doc_type: str) -> str:
            return sx.review_field_list(field_list(doc_type))

        setattr(_field_list, _MARK, "HF-024")
        CompletenessJudge._field_list = staticmethod(_field_list)

    @functools.wraps(original)
    def _clean_fields_for_judge(extracted):
        return sx.review_fields(original(extracted))

    return _clean_fields_for_judge


_JUDGE_FIELD_LINE = re.compile(r"^  - ([A-Za-z0-9_]+):")


def requested_field_list(doc_type: str, text: str) -> str:
    """HF-042: the judge's expected-field list without fields the specialist is never asked for.

    ``CompletenessJudge._field_list`` lists every content field of the class's Pydantic model.
    Insurance ``cms_source_table`` is in that model (the pipeline derives it from the sorter
    subclass, ``doc_inventories.enrich_extraction``) but not in the specialist's request schema, so
    the judge expected a field no extraction can supply. A listed field stays when the live
    specialist schema requests it or HF-024's subclass review added it for this document. A sandbox
    schema extension field (merger ``agreement_date``) stays exactly when the document's request
    record (``schema_extensions_requested``, the one SHF-025 scores from) lists it.
    """
    from langchain_agents.specialist_agents import get_extraction_schema

    from mailroom_sandbox import schema_extensions
    from mailroom_sandbox import subclass_extraction as sx

    if not isinstance(text, str):
        return text
    try:
        schema = get_extraction_schema(doc_type)
    except Exception:  # noqa: BLE001 — no specialist schema: the vendored list stands
        schema = None
    if not isinstance(schema, Mapping):
        return text
    asked = set(schema.get("properties") or {}) | set(((sx._review() or {}).get("add") or {}))
    record = sx.recorded_extensions(doc_type)
    if record is not None:
        asked = (asked - set(schema_extensions.field_types(doc_type))) | set(record)
    return "\n".join(line for line in text.split("\n")
                     if not ((m := _JUDGE_FIELD_LINE.match(line)) and m.group(1) not in asked))


def _install_requested_field_list(module: Any, original: Callable[..., Any]) -> Callable[..., Any]:
    """HF-042: ``CompletenessJudge._field_list`` (a staticmethod) keeps only requested fields.

    Installed beside the target method, which passes through: ``_field_list`` is a staticmethod,
    and the registry's setattr would bind a plain wrapper as an instance method. It wraps outside
    HF-024's layer, so a field HF-024 added is checked against the document's review scope.
    """
    field_list = module.CompletenessJudge.__dict__["_field_list"].__func__
    if not _has_layer(field_list, "HF-042"):
        @functools.wraps(field_list)
        def _field_list(doc_type: str) -> str:
            return requested_field_list(doc_type, field_list(doc_type))

        setattr(_field_list, _MARK, "HF-042")
        module.CompletenessJudge._field_list = staticmethod(_field_list)

    @functools.wraps(original)
    def judge_completeness(self: Any, *args: Any, **kwargs: Any) -> Any:
        return original(self, *args, **kwargs)

    return judge_completeness


#: The reasoning the vendored CompletenessJudge returns when its structured output failed to parse.
JUDGE_PARSE_FAILURE = "judge output failed to parse"


class JudgeParseError(RuntimeError):
    """A judge's answer did not parse: no verdict was reached (HF-002 completeness, HF-013 accuracy)."""


def _is_completeness_parse_failure(out: Mapping[str, Any]) -> bool:
    return str(out.get("reasoning") or "") == JUDGE_PARSE_FAILURE and out.get("completeness") == 0.0


def _is_correctness_parse_failure(out: Mapping[str, Any]) -> bool:
    return (str(out.get("reasoning") or "") == JUDGE_PARSE_FAILURE and out.get("extraction_correctness") == 0.0
            and out.get("extraction_correctness_label") == "inaccurate")


#: Appended to a judge's re-ask (L3), followed by the start of the reply that did not parse.
JUDGE_REPAIR_NOTE = ("Your previous reply could not be read as the required JSON object. Reply again with only "
                     "that JSON object, no other text. Your previous reply began:\n")
JUDGE_REPAIR_RAW_CHARS = 1000


def _with_model_call(agent: Any, through: Callable[..., Any], run: Callable[[], Any]) -> Any:
    """Run ``run`` with ``agent._call_structured`` passed through ``through(call, user_message, ...)``.

    The vendored judge builds its user message inside the method HF-002 / HF-013 wrap, so the
    only seam for the message and the raw reply is the agent's model call. The override is an
    instance attribute on a judge the graph creates per node call, and the previous binding (a
    class method, or an instance attribute a caller set) is put back afterwards. The call itself
    is the agent's own, so the guard, pins and read observer still see every request.
    """
    had = "_call_structured" in vars(agent)
    saved = vars(agent).get("_call_structured")
    call = agent._call_structured
    agent._call_structured = lambda user_message, *a, **k: through(call, user_message, *a, **k)
    try:
        return run()
    finally:
        if had:
            agent._call_structured = saved
        else:
            del agent._call_structured


#: HF-048's re-ask note for a reply cut at its output cap, followed by the start of that reply.
JUDGE_LENGTH_NOTE = ("Your previous reply was cut off at the output limit before the JSON object closed. Reply "
                     "again with only that JSON object, no other text, and keep each finding to one short "
                     "sentence. Your previous reply began:\n")
#: Run ``confidence`` key of HF-048 (default off; top level or per class, frozen in the lock).
JUDGE_LENGTH_REASK_KEY = "judge_length_reask"
#: The largest output cap HF-048 gives a re-ask (the fitted specialists' cap), and the factor it raises by.
JUDGE_LENGTH_MAX_TOKENS = 16384
JUDGE_LENGTH_FACTOR = 2
#: Tokens kept free of a re-ask's context window beside its estimated prompt (system prompt, schema).
JUDGE_LENGTH_CONTEXT_MARGIN = 4096


def _judge_length_reask(args: tuple, kwargs: Mapping[str, Any]) -> bool:
    """HF-048 is applied and ``confidence.judge_length_reask`` is true for the judged document's class."""
    if _STATUS.get("HF-048") != "applied":
        return False
    from graph import routing

    doc_type = kwargs.get("doc_type", args[0] if args else None)
    return routing._thresholds_for({"doc_type": doc_type}).get(JUDGE_LENGTH_REASK_KEY) is True


def _judge_cap(agent: Any, kwargs: Mapping[str, Any]) -> int | None:
    """The output cap a judge request went out with: its own ``max_tokens``, else the agent's configured one."""
    cap = kwargs.get("max_tokens")
    if cap is None:
        try:
            cap = agent._configured_max_tokens()
        except Exception:  # noqa: BLE001 — no config: the cap is unknown
            return None
    try:
        return int(cap) if cap else None
    except (TypeError, ValueError):
        return None


def _length_cut_cap(agent: Any, kwargs: Mapping[str, Any], notes: list[Mapping[str, Any]], seen: int) -> int | None:
    """The cap a failed judge reply stopped at (its completion reached it), else None.

    The reply's usage is the provider call noted beside ``record_usage`` (HF-004) during this request;
    a length stop's completion count equals the request's ``max_tokens`` (reasoning included). With no
    noted call (no per-row usage capture) nothing is known and the vendored re-ask stands.
    If a lower layer clamps the sent cap below ``_judge_cap`` (context fitting), a length stop's
    completion falls short of it and reads as no length cut: the vendored re-ask, the safe direction.
    """
    if len(notes) <= seen:
        return None
    cap = _judge_cap(agent, kwargs)
    try:
        completion = int(notes[-1].get("completion") or 0)
    except (TypeError, ValueError):
        return None
    return cap if cap and completion >= cap else None


def _model_output_limit(model: Any) -> int | None:
    from mailroom_sandbox.context_fit import api_output_limits

    name = str(model or "").removeprefix("openrouter/")
    return api_output_limits().get(name)


def _raised_judge_cap(agent: Any, cap: int, prompt_chars: int) -> int | None:
    """A larger output cap for a length-cut judge re-ask, or None when none fits.

    At most ``JUDGE_LENGTH_FACTOR`` times the cap, ``JUDGE_LENGTH_MAX_TOKENS`` and the model's
    ``max_completion_tokens`` (``config/api_prices.yaml``), and small enough that the estimated prompt
    (0.25 tokens per character, plus ``JUDGE_LENGTH_CONTEXT_MARGIN``) and the cap fit its context window.
    A model with no price-sheet row (Modal, local) has no known limit and is not raised.
    """
    from mailroom_sandbox.context_fit import api_context_lengths
    from mailroom_sandbox.job.call_guard import TOKENS_PER_CHAR

    name = str(getattr(agent, "model", "") or "").removeprefix("openrouter/")
    limit = _model_output_limit(name)
    context = api_context_lengths().get(name)
    if not limit or not context:
        return None
    room = int(context) - int(prompt_chars * TOKENS_PER_CHAR) - JUDGE_LENGTH_CONTEXT_MARGIN
    raised = min(cap * JUDGE_LENGTH_FACTOR, JUDGE_LENGTH_MAX_TOKENS, int(limit), room)
    return raised if raised > cap else None


def _install_judge_length_reask(_module: Any, original: Callable[..., Any]) -> Callable[..., Any]:
    """HF-048 changes the HF-002/HF-013 re-ask (``_ask_once_more``); the configured cap itself is unchanged."""

    @functools.wraps(original)
    def _configured_max_tokens(self: Any) -> Any:
        return original(self)

    return _configured_max_tokens


def _ask_once_more(judge: str, original: Callable[..., Any], failed: Callable[[Mapping[str, Any]], bool],
                   self: Any, args: tuple, kwargs: dict) -> dict:
    """One judge call, re-asked once when its answer did not parse; raises when the re-ask fails too.

    Only the vendored parse-failure sentinel triggers the re-ask: a transport or provider error
    raises out of ``original`` untouched (HF-012 bounds those at node level), and an answer that
    parsed, however low, is a verdict. The re-ask is the same vendored method with the same
    arguments, so it passes the API call guard, the provider pins, usage capture and the spend caps
    like any call. It is made at most once per call, so a pass holds at most two calls per judge
    method. The re-ask is recorded as ``asked`` before it is made, so one that raises (transport
    error, guard refusal) still counts, and the error propagates unchanged; ``recovered`` is
    recorded when the second answer parses and ``parked`` when it does not either, so a re-ask that
    raised is neither (counts only, never document text).
    """
    first: dict[str, Any] = {}

    def capture(call: Callable[..., Any], user_message: str, *a: Any, **k: Any) -> Any:
        from mailroom_sandbox.job.usage_capture import provider_calls

        seen = len(provider_calls())
        answer = call(user_message, *a, **k)
        if isinstance(answer, Mapping) and answer.get("_parse_error"):
            first["raw"] = str(answer.get("_raw") or "")
            first["length_cap"] = _length_cut_cap(self, k, provider_calls(), seen)
            first["prompt_chars"] = len(user_message)
        return answer

    out = _with_model_call(self, capture, lambda: original(self, *args, **kwargs))
    if not failed(out):
        return out
    from mailroom_sandbox.job import call_guard

    raised: int | None = None
    cut = first.get("length_cap")
    if cut and _judge_length_reask(args, kwargs):
        # HF-048: the reply stopped at its output cap. The same request with the same cap would stop
        # there again, so the re-ask gets a larger cap within the model's output limit and context,
        # or, when no larger cap fits, none is made: the judge error path takes the document now.
        raised = _raised_judge_cap(self, int(cut), int(first.get("prompt_chars") or 0))
        if raised is None:
            _log.warning("HF-048: %s judge reply cut at its %d-token cap and no larger cap fits; "
                         "not re-asking the same request", judge, int(cut))
            raise JudgeParseError(JUDGE_PARSE_FAILURE)
    call_guard.note_judge_reask(judge)
    # L3 (phase 2): the re-ask says what went wrong and shows the start of the reply that failed.
    note = (JUDGE_LENGTH_NOTE if raised else JUDGE_REPAIR_NOTE) + first.get("raw", "")[:JUDGE_REPAIR_RAW_CHARS]

    def repair(call: Callable[..., Any], user_message: str, *a: Any, **k: Any) -> Any:
        if raised:
            k = {**k, "max_tokens": raised}
        return call(f"{user_message}\n\n{note}", *a, **k)

    out = _with_model_call(self, repair, lambda: original(self, *args, **kwargs))
    if failed(out):
        call_guard.note_judge_parked(judge)
        raise JudgeParseError(JUDGE_PARSE_FAILURE)
    call_guard.note_judge_recovered(judge)
    return out


#: Run ``confidence`` key of HF-052 (default off; top level, frozen in the lock).
JUDGE_REASONING_FIRST_KEY = "judge_reasoning_first"


def _judge_reasoning_first() -> bool:
    """HF-052 is applied and ``confidence.judge_reasoning_first`` is true at the run's top level."""
    if _STATUS.get("HF-052") != "applied":
        return False
    from graph import routing

    return routing._thresholds_for({}).get(JUDGE_REASONING_FIRST_KEY) is True


def _install_judge_reasoning_first(_module: Any, original: Callable[..., Any]) -> Callable[..., Any]:
    """HF-052: the judge schemas list ``reasoning`` first, so the verdict follows the reasoning.

    The vendored judge schemas order ``score -> label -> reasoning``; with structured output and no
    hidden reasoning the model commits its score and label before it reasons, and a reply whose
    reasoning clears the extraction still reads ``partial``. Only the key order changes: the same
    keys stay required and the vendored parsing reads them by name.
    """

    @functools.wraps(original)
    def build_structured_schema(properties: dict, *args: Any, **kwargs: Any) -> dict:
        schema = original(properties, *args, **kwargs)
        if "reasoning" not in schema.get("properties", {}) or not _judge_reasoning_first():
            return schema
        props = schema["properties"]
        schema["properties"] = {"reasoning": props["reasoning"],
                                **{k: v for k, v in props.items() if k != "reasoning"}}
        required = list(schema.get("required") or [])
        if "reasoning" in required:
            schema["required"] = ["reasoning", *(k for k in required if k != "reasoning")]
        return schema

    return build_structured_schema


#: Run ``confidence`` key of HF-057 (default off; top level, frozen in the lock).
CONTENT_SUBCLASS_KEY = "correspondence_content_subclass"

#: HF-057's correspondence catalog block: the correspondence specialist's taxonomy (content, not
#: carrier), which the owner adopted as the sandbox truth (LABELING_GUIDE "Correspondence
#: communication type"), in place of the Dojo guide's marker precedence.
CONTENT_SUBCLASS_INSTRUCTION = (
    "the form the content itself takes, not the carrier: a memo, letter, notice, demand, press "
    "release or meeting request sent, forwarded or pasted in an email takes that form; a form only "
    "mentioned, discussed or attached does not count, and a keyword alone never decides; email only "
    "for ordinary email correspondence with no other form inside it"
)
CONTENT_SUBCLASS_GUIDE = {
    "attorney_demand": "a demand signed by or sent for an attorney or law firm",
    "letter": "a formal letter (letterhead or addressee block, Dear ... salutation, formal closing), on paper or pasted in an email",
    "press_release": "a press release or published news: wire articles, news items, news digests, newsletters",
    "memo": "a memorandum (MEMORANDUM title or TO / FROM / DATE / RE header block heading the body)",
    "demand": "the text itself demands that the reader pay or cure (past due, remit by); not a mention of a demand letter",
    "notice": "a formal notice or announcement to a group or the public (Notice of ..., policy, schedule, outage, system announcements)",
    "meeting_request": "proposes, schedules or invites to a meeting or call (calendar invitation, conference-call details)",
    "email": "ordinary email correspondence with no other form inside it",
}


def _content_subclass() -> bool:
    """HF-057 is applied and ``confidence.correspondence_content_subclass`` is true at the top level."""
    if _STATUS.get("HF-057") != "applied":
        return False
    from graph import routing

    return routing._thresholds_for({}).get(CONTENT_SUBCLASS_KEY) is True


def _install_content_subclass(_module: Any, original: Callable[..., Any]) -> Callable[..., Any]:
    """HF-057: the sorter's correspondence catalog types the content, not the carrier.

    The vendored sorter and sorter reviewer render each class's subclass catalog from the Dojo
    sorter guide, whose correspondence block is the corpus marker precedence ("the FIRST of these
    forms whose marker appears anywhere in the text"). With the switch on, that one block carries the
    content rule and per-key meanings instead; its keys, their order and every other class are
    unchanged.
    """

    @functools.wraps(original)
    def format_sorter_subclass_guide(doc_type: Any) -> str:
        block = original(doc_type)
        if str(doc_type or "") != "correspondence" or not block or not _content_subclass():
            return block
        keys = [line.strip().split(":", 1)[0] for line in block.splitlines()[1:] if line.strip()]
        lines = [f"- correspondence ({CONTENT_SUBCLASS_INSTRUCTION}):"]
        lines.extend(f"    {key}: {CONTENT_SUBCLASS_GUIDE[key]}" if key in CONTENT_SUBCLASS_GUIDE else f"    {key}"
                     for key in keys)
        return "\n".join(lines)

    return format_sorter_subclass_guide


#: The code-default sorter prompt's correspondence hard case (marker precedence) and HF-058's
#: replacement, which states the content rule HF-057's catalog carries.
MARKER_SORTER_RULE = ("- Correspondence: scan the whole text, quoted and forwarded mail included, and give the "
                      "FIRST form in catalog order whose marker appears; email only when none does.")
CONTENT_SORTER_RULE = ("- Correspondence: type the form the content itself takes, not the carrier (a memo, letter, "
                       "notice, demand, press release or meeting request pasted or forwarded in an email takes that "
                       "form); a form only mentioned, discussed or attached does not count; email only for ordinary "
                       "email correspondence with no other form inside it.")


def _install_content_sorter_rule(_module: Any, original: Callable[..., Any]) -> Callable[..., Any]:
    """HF-058: with HF-057's switch on, the sorter's system prompt states the content rule too.

    HF-057 changes the catalog in the user message, but the code-default system prompt still tells the
    sorter to give the first form whose marker appears. The two would contradict each other; with the
    switch on, that one hard-case line is replaced after the vendored guard checks have run.
    """

    @functools.wraps(original)
    def system_prompt(self: Any) -> str:
        text = original(self)
        if not _content_subclass() or MARKER_SORTER_RULE not in text:
            return text
        return text.replace(MARKER_SORTER_RULE, CONTENT_SORTER_RULE)

    return system_prompt


def _install_judge_parse_error(_module: Any, original: Callable[..., Any]) -> Callable[..., Any]:
    @functools.wraps(original)
    def judge_completeness(self: Any, *args: Any, **kwargs: Any) -> dict:
        # Upstream turns a parse failure into a real "incomplete 0.0" verdict, which sends the
        # document to the arbiter as if the extraction were judged incomplete and is never counted
        # as a judge error. A single unparseable answer is asked once more; when the second one
        # fails too, raising takes the graph's own hard-failure path: judge_verdict "judge_error",
        # routed to human review and counted by the gate.
        return _ask_once_more("completeness", original, _is_completeness_parse_failure, self, args, kwargs)

    return judge_completeness


def _install_judge_correctness_parse_error(_module: Any, original: Callable[..., Any]) -> Callable[..., Any]:
    @functools.wraps(original)
    def judge_extraction_correctness(self: Any, *args: Any, **kwargs: Any) -> dict:
        # HF-002's gap: the accuracy judge runs after a "complete" completeness verdict, and its
        # parse failure becomes "inaccurate 0.0", which judge_verify turns into an "incomplete"
        # verdict that spends an arbiter call and a re-extraction. No verdict was reached, so it is
        # asked once more and, failing again, takes the same judge_error path as a completeness
        # parse failure (HF-002).
        return _ask_once_more("correctness", original, _is_correctness_parse_failure, self, args, kwargs)

    return judge_extraction_correctness


#: The least share of the source a single-window intake ``cleaned_text`` must keep to replace it.
INTAKE_CLEAN_MIN_SHARE = 0.9
#: Content check: the source and cleaned words are aligned in order; the longest run of source
#: words with no counterpart and the share of such words are bounded.
INTAKE_CLEAN_MAX_LOST_RUN = 8
INTAKE_CLEAN_MAX_LOST_SHARE = 0.05

_WORD = re.compile(r"\w+")


def lost_words(source: str, cleaned: str) -> tuple[int, float]:
    """``(longest run, share)`` of source words the cleaned text does not keep, in order.

    Words are case-folded and aligned with :class:`difflib.SequenceMatcher` (its autojunk
    heuristic keeps a 400k-character document to milliseconds). An OCR or hyphenation repair
    loses a word or two; a dropped clause loses every word in it, in one run, even when the same
    wording recurs elsewhere in the document (a set of n-grams would miss that).
    """
    src = [w.casefold() for w in _WORD.findall(source or "")]
    dst = [w.casefold() for w in _WORD.findall(cleaned or "")]
    if not src:
        return 0, 0.0
    longest = matched = prev = 0
    for block in difflib.SequenceMatcher(None, src, dst).get_matching_blocks():
        longest = max(longest, block.a - prev)
        prev = block.a + block.size
        matched += block.size
    return longest, (len(src) - matched) / len(src)


def _intake_clean_refusal(doc_text: str, cleaned: str) -> str | None:
    """Why a single-window ``cleaned`` may not replace ``doc_text`` (None when it may)."""
    if len(cleaned) < INTAKE_CLEAN_MIN_SHARE * len(doc_text or ""):
        return f"cleaned_text kept {len(cleaned)} of {len(doc_text or '')} characters (HF-003)"
    run, share = lost_words(doc_text, cleaned)
    if run >= INTAKE_CLEAN_MAX_LOST_RUN or share > INTAKE_CLEAN_MAX_LOST_SHARE:
        return f"cleaned_text lost {share:.1%} of the source words, {run} in a row (HF-003)"
    return None


def _install_intake_clean_guard(_module: Any, original: Callable[..., Any]) -> Callable[..., Any]:
    @functools.wraps(original)
    def intake_run(self: Any, doc_text: str, filename: str | None = None) -> dict:
        prep = original(self, doc_text, filename)
        cleaned = prep.get("cleaned") if isinstance(prep, dict) else None
        # Upstream accepts any non-empty cleaned_text from a single-window read, and the graph
        # then replaces the whole document with it. Context fit sends a long document in one
        # window while the output allowance stays ~2k tokens, so a short or partial reply would
        # replace a merger with a fragment. The source stands unless the cleaned text keeps its
        # length and its words: a dropped clause is refused even when the length survives.
        refusal = _intake_clean_refusal(doc_text, cleaned) if cleaned else None
        if refusal:
            for key in ("cleaned", "clean_stats"):
                prep.pop(key, None)
            prep["changed"] = False
            prep["clean_refused"] = refusal
        return prep

    return intake_run


class HotfixDrift(RuntimeError):
    """The vendored text a hotfix rewrites is not where the hotfix expects it (reported ``stale``)."""


#: What the triage-only intake prompt says where the vendored CLEAN block was (HF-016).
INTAKE_TRIAGE_ONLY_BLOCK = (
    "NO CLEANING — not requested here. The deterministic intake clerk has already normalized the "
    "text, and the sorter reads that text, not yours. Set cleaned_text to null (or leave it out) and "
    "changes_applied to an empty array; never return any part of the document.\n\n")
_INTAKE_CLEAN_BLOCK = re.compile(r"^CLEAN\b.*?(?=^PREPARE\b)", re.S | re.M)
#: The closing instruction added when a served prompt (managed or local) carries no CLEAN block.
INTAKE_TRIAGE_ONLY_TAIL = ("\n\nIgnore any instruction to return the document text: set cleaned_text to null and "
                           "changes_applied to an empty array in every answer; the text is never returned (HF-016).")
#: The section map's size in the served prompt (and in the swapped schema, when it carries a limit).
#: The vendored prompt allows 40 sections, an estimated 1.9k to 2.5k output tokens against intake's
#: 2,048-token ``max_tokens``; the map is reporting only (``section_count`` and ``roles`` in
#: ``intake_meta.prep``), so a short one costs nothing downstream.
INTAKE_SECTION_CAP = 12
_INTAKE_VENDORED_SECTION_LIMIT = re.compile(r"\bat most 40 sections\b")
_INTAKE_SECTION_LIMIT = re.compile(r"\bat most \d+ sections\b", re.I)
#: Marks the validate_intake wrapper that nulls ``cleaned_text`` (HF-016); copied onto outer wrappers.
_NULL_CLEAN_MARK = "_sandbox_null_clean"


def _intake_triage_only(text: str) -> str:
    """``text`` with its CLEAN block replaced by the null instruction and its section map capped."""
    if INTAKE_TRIAGE_ONLY_BLOCK in text or INTAKE_TRIAGE_ONLY_TAIL in text:
        return text  # already rewritten
    out, n = _INTAKE_CLEAN_BLOCK.subn(lambda _m: INTAKE_TRIAGE_ONLY_BLOCK, text)
    out = out.replace("TRIAGE, CLEAN, and PREPARE", "TRIAGE and PREPARE")
    if not n:
        # No CLEAN block (a managed or local variant): drop any line that asks for the whole or repaired
        # text in cleaned_text, then end with an explicit override of whatever remains.
        kept = [ln for ln in out.splitlines()
                if not (re.search(r"cleaned_text", ln, re.I) and re.search(r"\b(full|repaired)\b", ln, re.I))]
        out = "\n".join(kept).rstrip() + INTAKE_TRIAGE_ONLY_TAIL
    out, limits = _INTAKE_SECTION_LIMIT.subn(f"at most {INTAKE_SECTION_CAP} sections", out)
    if not limits:  # a served prompt that states no limit still gets one
        out = out.rstrip() + f"\n\nInclude at most {INTAKE_SECTION_CAP} sections."
    return out


def _swap_intake_schema(module: Any) -> None:
    """Point ``agents.intake.INTAKE_SCHEMA`` at a copy without ``cleaned_text`` and with a capped section list.

    The copy only changes what it must: ``cleaned_text`` is dropped, and a ``maxItems`` the sections
    array carries is set to :data:`INTAKE_SECTION_CAP` (the vendored schema carries none). Idempotent.
    """
    schema = module.INTAKE_SCHEMA
    props = schema.get("properties", {})
    sections = props.get("sections")
    capped = isinstance(sections, dict) and "maxItems" in sections and sections["maxItems"] != INTAKE_SECTION_CAP
    if "cleaned_text" in props or capped:
        new_props = {k: v for k, v in props.items() if k != "cleaned_text"}
        if capped:
            new_props["sections"] = {**sections, "maxItems": INTAKE_SECTION_CAP}
        module.INTAKE_SCHEMA = {**schema, "properties": new_props}


def _has_null_clean(fn: Any) -> bool:
    """Whether ``fn`` or a function it wraps is the HF-016 null-clean wrapper."""
    depth = 0
    while fn is not None and depth < 16:
        if getattr(fn, "__dict__", {}).get(_NULL_CLEAN_MARK):
            return True
        fn, depth = getattr(fn, "__wrapped__", None), depth + 1
    return False


def _install_null_clean(module: Any) -> None:
    """Wrap ``module.validate_intake`` so every intake reply leaves it with ``cleaned_text`` None (idempotent).

    The prompt only asks the model for a null clean; a model can still return one. Upstream
    ``intake_run`` replaces the document with any non-empty ``cleaned_text`` of a single-window read,
    and HF-003 checks only its length and lost words, so altered numbers or appended text would
    become the working text. ``validate_intake`` is the one seam every reply passes through before
    ``prep["cleaned"]`` is built (``_call_one`` looks it up on the module), so the clean is dropped
    there and ``clean_refused`` records that a clean was returned and ignored. HF-003 stays behind it
    as a latent guard. HF-017 wraps the same function; they are independent, so the order is only
    cosmetic (``HOTFIXES`` lists HF-016 first, which leaves the null clean innermost).
    """
    current = module.validate_intake
    if _has_null_clean(current):
        return

    @functools.wraps(current)
    def validate_intake(result: dict, text: str) -> dict:
        out = current(result, text)
        if out.get("cleaned_text"):
            out["clean_refused"] = "cleaned_text ignored: intake is triage-only, the clerk's text stays (HF-016)"
        out["cleaned_text"] = None
        return out

    setattr(validate_intake, _NULL_CLEAN_MARK, True)
    module.validate_intake = validate_intake


def _refresh_intake_triage_only(module: Any) -> None:
    """Re-swap the schema and re-wrap ``validate_intake`` if a reload restored the vendored objects."""
    _swap_intake_schema(module)
    _install_null_clean(module)


def _install_intake_triage_only(module: Any, original: Callable[..., Any]) -> Callable[..., Any]:
    """Intake returns triage and a short section map only; it never re-emits the document (HF-016).

    The vendored prompt asks a messy document's model to return the FULL repaired text as
    ``cleaned_text``. On OpenRouter intake's output allowance is 2,048 tokens, so any document over
    2-3k characters is likely to be cut off mid-JSON, the whole answer (triage and sections too)
    is lost and the input is still paid. The clerk's deterministic output stays the working text:
    the prompt asks for a null clean, the schema drops the field, and ``validate_intake`` nulls
    whatever a model returns anyway. The 40-section allowance is cut to
    :data:`INTAKE_SECTION_CAP`, which makes a cut-off much less likely (an estimate, not a
    guarantee). The prompt text is rewritten after it is served, so a Langfuse-managed or locally
    overridden prompt gets the same instruction; a vendored prompt whose CLEAN block or section
    limit moved fails here, not silently.
    """
    if not _INTAKE_CLEAN_BLOCK.search(module.INTAKE_SYSTEM_PROMPT):
        raise HotfixDrift("agents.intake.INTAKE_SYSTEM_PROMPT has no CLEAN block to replace (HF-016)")
    if not _INTAKE_VENDORED_SECTION_LIMIT.search(module.INTAKE_SYSTEM_PROMPT):
        raise HotfixDrift("agents.intake.INTAKE_SYSTEM_PROMPT no longer says 'at most 40 sections' (HF-016)")
    if "cleaned_text" not in module.INTAKE_SCHEMA.get("properties", {}):
        raise HotfixDrift("agents.intake.INTAKE_SCHEMA no longer carries cleaned_text (HF-016)")
    _swap_intake_schema(module)
    _install_null_clean(module)

    @functools.wraps(original)
    def system_prompt(self: Any) -> str:
        return _intake_triage_only(original(self))

    return system_prompt


def _usable_triage(triage: Any) -> bool:
    return isinstance(triage, dict) and bool(triage.get("primary_doc_class"))


def _catalog_subclass(primary_class: Any, subclass: Any) -> str | None:
    """The canonical sorter subclass token for ``primary_class``, or None when it is not in its catalog."""
    from langchain_agents.doc_inventories import valid_sorter_subclasses  # type: ignore

    cls = str(primary_class or "").strip()
    token = str(subclass or "").strip().lower()
    # The guard's own acceptance set (the class catalog; contract also takes CUAD ``other``).
    # ``normalize_sorter_subclass`` is not used: it falls back to ``other`` for any unknown token.
    return token if cls and token in valid_sorter_subclasses(cls) else None


def _install_empty_intake_prior(module: Any, original: Callable[..., Any]) -> Callable[..., Any]:
    """A failed intake read feeds the sorter no prior; an invented subclass is not printed (HF-017).

    ``validate_intake`` turned a parse failure (a cut-off reply, prose, a JSON list) into a
    truthy triage of ``unknown`` / 0.0 / no gist, and ``format_intake_prior`` rendered it as an
    advisory read. An empty triage is falsy, ``_merge_triage`` falls back to the first window's
    read and ``format_intake_prior`` returns "". A model that answers ``unknown`` with a gist is a
    real read and keeps its prior. The subclass line is printed only for a token in the sorter's
    own catalog for that primary class. ``_merge_triage`` drops empty reads before it merges, so a
    failed window never hides another window's real read.
    """

    @functools.wraps(original)
    def validate_intake(result: dict, text: str) -> dict:
        out = original(result, text)
        if not isinstance(result, dict) or result.get("_parse_error") or not _usable_triage(result.get("triage")):
            out["triage"] = {}
        return out

    merge = module._merge_triage
    if getattr(merge, _MARK, None) != "HF-017":
        @functools.wraps(merge)
        def _merge_triage(reads: list[dict]) -> dict:
            # Upstream's all-unknown fallback is reads[0], so a failed (empty) first window hid an
            # honest ``unknown`` read from a later one. Empty reads are dropped first.
            return merge([r for r in reads if r] or reads)

        setattr(_merge_triage, _MARK, "HF-017")
        module._merge_triage = _merge_triage

    prior = module.format_intake_prior
    if getattr(prior, _MARK, None) != "HF-017":
        @functools.wraps(prior)
        def format_intake_prior(prep: dict | None) -> str:
            triage = (prep or {}).get("triage")
            if isinstance(triage, dict) and triage.get("doc_subclass"):
                token = _catalog_subclass(triage.get("primary_doc_class"), triage["doc_subclass"])
                prep = {**prep, "triage": {**triage, "doc_subclass": token}}
            return prior(prep)

        setattr(format_intake_prior, _MARK, "HF-017")
        module.format_intake_prior = format_intake_prior
    return validate_intake


def _refresh_empty_intake_prior(module: Any) -> None:
    """Re-wrap ``format_intake_prior`` and ``_merge_triage`` if a reload restored the vendored functions."""
    if (getattr(module.format_intake_prior, _MARK, None) != "HF-017"
            or getattr(module._merge_triage, _MARK, None) != "HF-017"):
        _install_empty_intake_prior(module, module.validate_intake)


def _install_call_spend(_module: Any, original: Callable[..., Any]) -> Callable[..., Any]:
    @functools.wraps(original)
    def record_usage(usage: Any, model: str | None = None, agent: str | None = None,
                     served_model: str | None = None) -> None:
        original(usage, model, agent=agent, served_model=served_model)
        # Upstream records usage per document for reporting only; the run's API cap was checked
        # between documents, so one long document could spend without bound. Each returned call
        # is priced against the run's cap here (job.call_guard; no-op unless a budget is armed).
        if usage is not None:
            from mailroom_sandbox.job import call_guard
            from mailroom_sandbox.job.usage_capture import note_provider_call

            # The vendored accumulator keeps token counts only. The provider's own
            # ``usage.cost`` and cache split are what an accurate bill is priced from.
            reported = note_provider_call(usage)
            # Priced at the requested model (Phase 4 review), never below the provider's own cost.
            call_guard.after_call(usage, model=model, reported_cost=reported)

    return record_usage


#: Seconds between "holding" log lines from the watcher's backpressure gate (HF-005).
DISPATCH_HOLD_LOG_SECONDS = 30.0


def _install_dispatch_backpressure(_module: Any, original: Callable[..., Any]) -> Callable[..., Any]:
    last_log = [0.0]

    @functools.wraps(original)
    def submit(self: Any, name: str, fn: Any, path: Any) -> bool:
        # Upstream queues every inbox file the 1-second rescan sees, with no bound on the
        # in-memory dispatch queue or on processing/. Over a limit the file is not queued: it
        # stays in inbox/ and the next rescan offers it again, so intake slows and nothing is
        # dropped. submit's False ("not queued") is the return its callers already ignore.
        import time

        from mailroom_sandbox import backpressure

        full = backpressure.saturated(("dispatch", "processing", "review"),
                                      depths={"dispatch": self.queued_count()})
        if full:
            now = time.monotonic()
            if now - last_log[0] >= DISPATCH_HOLD_LOG_SECONDS:
                last_log[0] = now
                _log.warning("HF-005 backpressure: %s stays in the inbox while %s",
                             name, ", ".join(map(str, full)))
            return False
        return original(self, name, fn, path)

    return submit


def _install_explicit_zero_confidence(_module: Any, original: Callable[..., Any]) -> Callable[..., Any]:
    @functools.wraps(original)
    def confidence_missing(self: Any, result: dict) -> bool:
        value = result.get("confidence")
        if isinstance(value, (int, float)) and not isinstance(value, bool) and value == 0:
            return False
        return original(self, result)

    return confidence_missing


_SWITCH_OFF = ("off", "false", "0", "no")


def _install_judge_above_band(module: Any, original: Callable[..., Any]) -> Callable[..., Any]:
    """High self-reported confidence no longer skips the judge (#215, llm-mailroom#278), unless a class says so.

    ``confidence.judge_above_band: false`` (globally or under ``by_class``, locked with the run; spec
    validation requires an explicit ``judge_band_high`` beside it) restores the vendored band
    (low <= confidence < judge_band_high) for that class. Unset, or true, every extraction at or above
    ``low`` reaches the judge. ``MAILROOM_JUDGE_VERIFY=off`` still disables the lane and
    ``MAILROOM_JUDGE_HIGH_BAND=off`` still restores the band everywhere (preflight refuses both).
    """

    @functools.wraps(original)
    def judge_gate(state: Mapping[str, Any]) -> bool:
        import os

        if os.environ.get("MAILROOM_JUDGE_VERIFY", "on").lower() in _SWITCH_OFF:
            return False
        if os.environ.get("MAILROOM_JUDGE_HIGH_BAND", "on").lower() in _SWITCH_OFF:
            return original(state)
        thresholds = module._thresholds_for(state)
        if thresholds.get("judge_above_band", True) is False:
            return original(state)  # this class's judge band, measured per class (judge_policy)
        confidence = state.get("extraction_confidence")
        if isinstance(confidence, bool) or not isinstance(confidence, (int, float)):
            return False
        low = float(thresholds.get("low", 0.70))
        return float(confidence) >= low

    return judge_gate


def _agreement_norm(value: Any) -> str:
    """Comparable form of one extracted value: numbers by value, text folded, structure sorted.

    Mirrors the tolerance of the vendored chunk dedupe (whitespace collapse +
    casefold) so a window that re-quotes a value with different spacing or case
    still agrees with itself across the overlap.
    """
    if value is None:
        return "\u2205"  # ∅ — a stated null agrees with another stated null, not with a value
    if isinstance(value, bool):
        return f"bool:{value}"
    if isinstance(value, (int, float)):
        return f"num:{float(value)!r}"
    if isinstance(value, str):
        return " ".join(str(value).split()).casefold()
    if isinstance(value, dict):
        return "{" + ";".join(
            f"{_agreement_norm(k)}={_agreement_norm(v)}" for k, v in sorted(value.items(), key=lambda kv: str(kv[0]))
        ) + "}"
    if isinstance(value, (list, tuple)):
        return "[" + ";".join(sorted(_agreement_norm(item) for item in value)) + "]"
    return " ".join(str(value).split()).casefold()


def _pair_agreement(a: Any, b: Any) -> float:
    """One pair's agreement: exact on the comparable form, Jaccard on list-shaped values."""
    if isinstance(a, (list, tuple)) and isinstance(b, (list, tuple)) and not isinstance(a, str) and not isinstance(b, str):
        sa = {_agreement_norm(item) for item in a}
        sb = {_agreement_norm(item) for item in b}
        union = sa | sb
        return 1.0 if not union else len(sa & sb) / len(union)
    return 1.0 if _agreement_norm(a) == _agreement_norm(b) else 0.0


def _asserts(value: Any) -> bool:
    """True when a window actually asserts content for a field.

    Every surviving window passes the vendored ``normalize_extraction``, which
    fills EVERY schema key — ``None`` for nullable scalars, ``[]`` for arrays —
    so a field one window never saw is not missing, it is a fill. A fill is
    "not seen here", not a conflicting assertion: only a pair where both
    windows assert content is comparable (Bugbot, #402).
    """
    if value is None:
        return False
    if isinstance(value, str):
        return bool(value.strip())
    if isinstance(value, (list, tuple, dict, set)):
        return len(value) > 0
    return True


def cross_window_agreement(windows: list[tuple[dict, str | None]]) -> dict[str, Any]:
    """Self-consistency across a document's chunk windows (SAND-214).

    For every field key two or more windows assert, compare the asserted values
    pairwise (Jaccard for lists, exact on the comparable form otherwise) and
    average. Two normalization facts shape this (Bugbot, #402):

    - ``normalize_extraction`` fills every schema key, so ``None``/``[]``/``{}``
      mean "not seen in this window". A pair counts only when BOTH windows
      assert content; a value is never scored against a window's fill, and
      two fills are not scored as agreement either.
    - ``reasoning`` (the per-field trace contracts and merger emit on every
      window) and the per-window ``confidence`` describe the scan or the
      self-report, not asserted content; both are excluded, as are underscore
      bookkeeping keys.

    Returns ``{"agreement": float | None, "fields": int, "conflicts": int}`` —
    ``agreement`` averages only the keys with at least one comparable pair and
    is None when none exist (fewer than two windows, or no shared asserted
    content). Self-consistency over shared content is the measure the #214
    runs left untested: the specialist's single self-reported confidence does
    not predict quality (AUROC 0.36-0.47), while agreement between independent
    reads of overlapping text is a model-behavior signal the merge wrapper
    already has in hand.
    """
    results = [result for result, _text in windows if isinstance(result, dict)]
    if len(results) < 2:
        return {"agreement": None, "fields": 0, "conflicts": 0}
    # Per-key presence, not the all-window key intersection: a field asserted by
    # two of three windows is comparable even when a third window lacks the key
    # entirely (CodeRabbit, #402). With normalize fills every window carries
    # every key, so `_asserts` decides comparability either way.
    candidate = set()
    for result in results:
        candidate |= {k for k in result
                      if not str(k).startswith("_") and k not in ("confidence", "reasoning")}
    # Underscore keys are merge bookkeeping; `confidence` is the per-window
    # self-report and `reasoning` the per-field trace this measure replaces —
    # none is asserted content.
    if not candidate:
        return {"agreement": None, "fields": 0, "conflicts": 0}
    scores: list[float] = []
    conflicts = 0
    for key in sorted(candidate):
        values = [result[key] for result in results if key in result]
        pairwise = [_pair_agreement(a, b) for i, a in enumerate(values) for b in values[i + 1:]
                    if _asserts(a) and _asserts(b)]
        if not pairwise:
            continue  # no window pair both asserted this field: nothing comparable
        mean = sum(pairwise) / len(pairwise)
        scores.append(mean)
        if mean < 1.0:
            conflicts += 1
    if not scores:
        return {"agreement": None, "fields": 0, "conflicts": 0}
    return {"agreement": round(sum(scores) / len(scores), 4),
            "fields": len(scores), "conflicts": conflicts}


def _install_window_confidences(_module: Any, original: Callable[..., Any]) -> Callable[..., Any]:
    """Record each surviving window's confidence and character length. The merged value stays the vendor's minimum.

    Also records the cross-window agreement the #214 runs did not measure
    (``_window_agreement`` + compared/conflicting field counts): the
    specialist's self-reported confidence does not predict quality, so the
    routing audit needs a behavior-based signal to test against judged
    outcomes.
    """

    @functools.wraps(original)
    def merge_chunk_windows(windows: list[tuple[dict, str | None]], *, agent_name: str) -> dict | None:
        merged = original(windows, agent_name=agent_name)
        if not isinstance(merged, dict):
            return merged
        recorded: list[float | None] = []
        lengths: list[int | None] = []
        for result, text in windows:
            value = result.get("confidence") if isinstance(result, dict) else None
            if isinstance(value, bool) or not isinstance(value, (int, float)):
                recorded.append(None)
            else:
                recorded.append(float(value))
            lengths.append(len(text) if isinstance(text, str) else None)
        merged["_window_confidences"] = recorded
        merged["_window_lengths"] = lengths
        merged["_window_agreement"] = cross_window_agreement(windows)
        return merged

    return merge_chunk_windows


class WholeDocumentTooLong(ValueError):
    """An API-routed specialist got a document longer than its input budget (HF-009)."""


def _api_route(agent_name: str) -> bool:
    """True when ``agent_name`` calls a hosted API, not Modal/vLLM or another self-hosted server.

    A route that cannot be resolved (no or a mock OpenRouter key, an unknown provider or tier)
    is not treated as an API route: the vendored path runs and resolves its client lazily, so a
    ``--mock`` run that stubs the call still extracts, and a real call there fails the same way
    it would have without this fix. Nothing is chunked against a hosted API this way, because no
    client for it can exist.
    """
    from llm.client import is_free_only_exempt, resolve_agent_model  # type: ignore
    from pipeline.config import get_agent_config  # type: ignore

    try:
        resolved = resolve_agent_model(agent_name, get_agent_config(agent_name))
    except (KeyError, ValueError):
        return False
    return not (resolved.served_by_vllm or is_free_only_exempt(resolved.provider.name))


def _install_api_whole_document(module: Any, original: Callable[..., Any]) -> Callable[..., Any]:
    """On an API route a specialist reads the whole document in one call; chunking stays local.

    Context fit widens API readers' budgets to the model's context, but the vendored graph
    still windows any document longer than that budget. On OpenRouter that multiplies calls
    per document, so it is refused: the document fails with :class:`WholeDocumentTooLong`
    (the extract node's parse-failure path, then review) instead of being chunked or
    truncated. Modal, vLLM and other self-hosted routes keep the vendored chunking.
    """

    @functools.wraps(original)
    def _run_chunked_extraction(agent_fn, doc_text, pages, handoff_context):
        name = str(getattr(agent_fn, "agent_name", "") or "")
        if not name or not _api_route(name):
            return original(agent_fn, doc_text, pages, handoff_context)
        agent = module._instantiate_specialist(agent_fn, handoff_context)
        budget = module._specialist_input_budget(agent)
        if len(doc_text or "") > budget:
            raise WholeDocumentTooLong(
                f"{name}: {len(doc_text)} chars exceed the {budget}-char input budget on an API "
                "route, which never chunks; route this class to Modal/vLLM to window it")
        try:
            return agent.extract(doc_text, pages=pages, handoff_context=handoff_context)
        except TypeError:
            return agent.extract(doc_text, pages=pages)

    return _run_chunked_extraction


def _calling_reader() -> str:
    """``agent_name`` of the agent method that called ``sliding_windows`` (sorter or intake), else ``""``."""
    frame = inspect.currentframe()
    try:
        caller = frame.f_back.f_back if frame and frame.f_back else None
        reader = caller.f_locals.get("self") if caller else None
        return str(getattr(reader, "agent_name", "") or "")
    finally:
        del frame


def _install_api_single_window(module: Any, original: Callable[..., Any]) -> Callable[..., Any]:
    """On an API route the sorter and intake read the whole document in one window.

    Both readers slide windows through ``agents.intake.sliding_windows`` when a document is
    longer than their budget. When the calling agent is API-routed and the text needs more
    than one window, the read fails with :class:`WholeDocumentTooLong` instead. Intake fails
    soft (the deterministic clerk output stays); the sorter's failure takes the graph's error
    path. Calls from no agent, or from a Modal/vLLM or self-hosted route, keep the windows.
    """

    @functools.wraps(original)
    def sliding_windows(text: str, budget: int, overlap_chars: int) -> list[tuple[str, int]]:
        windows = original(text, budget, overlap_chars)
        if len(windows) <= 1:
            return windows
        name = _calling_reader()
        if name and _api_route(name):
            raise WholeDocumentTooLong(
                f"{name}: {len(text)} chars exceed the {budget}-char input budget on an API "
                "route, which never slides windows; route this reader to Modal/vLLM to window it")
        return windows

    return sliding_windows


#: Route-rule name prefix of HF-011 (``graph.route_spec`` registry).
JUDGE_EXHAUSTED_RULES = "HF-011:"


def _judge_passes_spent(routing: Any, state: Mapping[str, Any]) -> bool:
    passes = int(state.get("judge_pass_count") or 0)
    return passes >= routing._judge_max_passes(routing._thresholds_for(state))


def _exhausted_to_arbiter_enabled(routing: Any, state: Mapping[str, Any]) -> bool:
    return routing._thresholds_for(state).get("judge_exhausted_to_arbiter") is True


def judge_exhausted_rule(routing: Any) -> Callable[[Mapping[str, Any], str], str | None]:
    """``judge_verify``: a ``partial`` verdict on the last judge pass asks the arbiter, not a person.

    The vendored ``after_judge`` parks a ``partial`` verdict once ``judge_max_passes`` is spent
    without consulting the arbiter, the fallback that exists to accept a materially sound
    extraction with caveats. Only that park is redirected: an ``incomplete`` verdict, a judge
    error, a transient error, or a pass budget not yet spent keep the router's answer, and so
    does an extraction ``after_arbiter`` would park even on acceptance (still unsure, or an
    unadjudicated conflict, unless HF-014 lets a whole-source acceptance archive): asking the
    arbiter there would spend a call for the same park.
    """

    def decide(state: Mapping[str, Any], proposed: str) -> str | None:
        if proposed != "human_review" or state.get("transient_error"):
            return None
        if state.get("judge_verdict") != "partial" or not _exhausted_to_arbiter_enabled(routing, state):
            return None
        if not _judge_passes_spent(routing, state):
            return None
        # after_arbiter parks these whatever the arbiter says, so its call would be wasted
        # (HF-014 keeps an acceptance from a whole-source reading out of that park).
        if acceptance_parks(routing, state):
            return None
        return "arbiter"

    return decide


def arbiter_final_rule(routing: Any) -> Callable[[Mapping[str, Any], str], str | None]:
    """``arbiter``: no re-extraction once the judge passes are spent.

    A retry there could not be judged again, so the arbiter's ruling on the last pass is
    final: it accepts with caveats (``after_arbiter`` still parks an unsure extraction or an
    unadjudicated conflict) or the document goes to a person. The park carries the
    ``retries_exhausted`` cause the judge's last ``partial`` verdict already earned.
    """

    def decide(state: Mapping[str, Any], proposed: str) -> str | None:
        if proposed != "retry_extract" or not _exhausted_to_arbiter_enabled(routing, state):
            return None
        return "human_review" if _judge_passes_spent(routing, state) else None

    return decide


def _register_judge_exhausted_rules(module: Any) -> None:
    """(Re)register the HF-011 rules first on their nodes; idempotent.

    ``apply_hotfixes`` runs on every runtime activation, possibly while another thread is
    routing a document. A rule already registered first for this ``module`` is left in
    place, so a concurrent route decision never sees it missing. Only a registry clear
    (the rule is absent: added, nothing removed) or a reloaded routing module (the rule
    points at the old one: swapped) changes the registry.
    """
    from graph import route_spec

    rules = (("judge_verify", "judge_exhausted_to_arbiter", judge_exhausted_rule),
             ("arbiter", "arbiter_final_after_last_pass", arbiter_final_rule))
    for node, name, build in rules:
        full = JUDGE_EXHAUSTED_RULES + name
        current = route_spec.route_rules(node)
        mine = next((r for r in current if r.name == full), None)
        # First, except behind the HF-053 / HF-055 archive rules: an archive they allow wins over the arbiter.
        others = [r for r in current if r.name != full]
        position = next((i for i, r in enumerate(others) if r.name not in _ARCHIVE_LEAD_RULES), len(others))
        if (mine is not None and current.index(mine) == position
                and getattr(mine.decide, "_hf011_module", None) is module):
            continue
        decide = build(module)
        decide._hf011_module = module  # type: ignore[attr-defined]
        if mine is not None:
            route_spec.remove_route_rule(node, full)
        route_spec.add_route_rule(node, route_spec.RouteRule(full, decide), position=position)


def _install_judge_exhausted_to_arbiter(module: Any, original: Callable[..., Any]) -> Callable[..., Any]:
    """Register the HF-011 route rules; the router itself is unchanged.

    ``graph.route_spec`` binds the routers at import, so a wrapper could not change the
    graph; its rule registry is the sanctioned hook. The rules are placed first so a
    decision-point rule cannot follow a retry the pass budget no longer covers. Both are
    off unless the class's ``confidence.judge_exhausted_to_arbiter`` is ``true``, so a run
    locked without the key routes exactly as the vendored graph does.
    """
    _register_judge_exhausted_rules(module)

    @functools.wraps(original)
    def after_judge(state: dict) -> Any:
        return original(state)

    return after_judge


#: Run ``confidence`` key of HF-053 (per class under ``by_class``; unset: off for that class).
GATE_ARCHIVE_KEY = "gate_archive_min_accept"
#: Route-rule name of HF-053 (``graph.route_spec`` registry, first on ``judge_verify``).
GATE_ARCHIVE_RULE = "HF-053:gate_archive"


def gate_archive_cutoff(routing: Any, state: Mapping[str, Any]) -> float | None:
    """HF-053's accept-probability cutoff for ``state``'s class, else None (off)."""
    value = routing._thresholds_for(state).get(GATE_ARCHIVE_KEY)
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        return None
    return float(value) if 0 <= value <= 1 else None


def gate_accept_probability(state: Mapping[str, Any]) -> float | None:
    """The extraction gate's accept probability for the current extraction, else None.

    The vendored extract and retry nodes rewrite ``extraction_gate`` on every attempt, so the
    answer is always about the extraction the judge just read. A gate error, a skipped review
    (parse error, empty extraction) or a class the gate was not asked about has no probability.
    """
    gate = state.get("extraction_gate")
    if not isinstance(gate, Mapping) or gate.get("error") or gate.get("skipped"):
        return None
    value = gate.get("accept_probability")
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        return None
    return float(value) if 0 <= value <= 1 else None


def gate_archive_rule(routing: Any) -> Callable[[Mapping[str, Any], str], str | None]:
    """``judge_verify``: a ``partial`` verdict archives when the extraction gate accepts at the class cutoff.

    The judge cannot rank extractions (rc17 dev25: r = 0.35 against the true score), while the
    Decisions extraction gate reaches the 0.90 precision target on insurance claims (cutoff 0.64,
    recall 0.44 over 986 documents, ``extraction-gate-luna-v1.3.0-corrected``). So for a class with
    ``gate_archive_min_accept``, a gate accept probability at or above it archives the extraction
    instead of spending an arbiter call and a re-extraction, or a person. Everything else keeps the
    router's answer: an ``incomplete`` verdict, a judge error or transient error, a missing gate
    answer, and an extraction the vendored router or HF-035 would never archive (still unsure, an
    unadjudicated conflict, under the archive floor).
    """

    def decide(state: Mapping[str, Any], proposed: str) -> str | None:
        if proposed not in ("arbiter", "human_review") or state.get("transient_error"):
            return None
        if state.get("judge_verdict") != "partial":
            return None
        cutoff = gate_archive_cutoff(routing, state)
        accept = gate_accept_probability(state) if cutoff is not None else None
        if accept is None or accept < cutoff:
            return None
        if (routing._extraction_still_unsure(state) or routing._unadjudicated_conflict(state)
                or below_archive_floor(routing, state)):
            return None
        _log.info("HF-053 gate archive: doc_id=%s accept=%.3f cutoff=%.3f", state.get("doc_id"), accept, cutoff)
        return "compile_report"

    return decide


def _register_gate_archive_rule(module: Any) -> None:
    """(Re)register the HF-053 rule first on ``judge_verify``; idempotent (see HF-011)."""
    from graph import route_spec

    current = route_spec.route_rules("judge_verify")
    mine = next((r for r in current if r.name == GATE_ARCHIVE_RULE), None)
    if mine is not None and current[0] is mine and getattr(mine.decide, "_hf053_module", None) is module:
        return
    decide = gate_archive_rule(module)
    decide._hf053_module = module  # type: ignore[attr-defined]
    if mine is not None:
        route_spec.remove_route_rule("judge_verify", GATE_ARCHIVE_RULE)
    route_spec.add_route_rule("judge_verify", route_spec.RouteRule(GATE_ARCHIVE_RULE, decide), position="first")


def _install_gate_archive(module: Any, original: Callable[..., Any]) -> Callable[..., Any]:
    """Register the HF-053 route rule; the router itself is unchanged (off unless a class sets the key)."""
    _register_gate_archive_rule(module)

    @functools.wraps(original)
    def after_judge(state: dict) -> Any:
        return original(state)

    return after_judge


#: Run ``confidence`` key of HF-055 (per class under ``by_class``; unset: off for that class).
JUDGE_ARCHIVE_KEY = "judge_archive_min_score"
#: Route-rule name of HF-055 (``graph.route_spec`` registry, on ``judge_verify`` right behind HF-053).
JUDGE_ARCHIVE_RULE = "HF-055:judge_score_archive"
#: The archive rules HF-011 stays behind on ``judge_verify``.
_ARCHIVE_LEAD_RULES = (GATE_ARCHIVE_RULE, JUDGE_ARCHIVE_RULE)


def judge_archive_cutoff(routing: Any, state: Mapping[str, Any]) -> float | None:
    """HF-055's first-pass judge-score cutoff for ``state``'s class, else None (off)."""
    value = routing._thresholds_for(state).get(JUDGE_ARCHIVE_KEY)
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        return None
    return float(value) if 0 <= value <= 1 else None


def judge_archive_rule(routing: Any) -> Callable[[Mapping[str, Any], str], str | None]:
    """``judge_verify``: a first-pass ``partial`` verdict archives when the judge's own score reaches the class cutoff.

    On insurance claims a first judge pass that says ``partial`` but scores 0.8 or more, on an
    extraction at or above the HF-035 floor (0.96), was good 14 of 18 times at the 0.90 bar and
    18 of 18 at 0.80 (14 documents, 7 runs; the misses scored 0.86 to 0.89). Today that verdict
    parks or spends an arbiter call and a re-extraction. So for a class with
    ``judge_archive_min_score`` the first such verdict archives. Everything else keeps the
    router's answer: a later judge pass, an ``incomplete`` verdict, a judge or transient error,
    a missing score, and an extraction the vendored router or HF-035 would never archive (still
    unsure, an unadjudicated conflict, under the archive floor).
    """

    def decide(state: Mapping[str, Any], proposed: str) -> str | None:
        if proposed not in ("arbiter", "human_review") or state.get("transient_error"):
            return None
        if state.get("judge_verdict") != "partial" or int(state.get("judge_pass_count") or 0) != 1:
            return None
        cutoff = judge_archive_cutoff(routing, state)
        score = state.get("judge_score")
        if (cutoff is None or isinstance(score, bool) or not isinstance(score, (int, float))
                or not math.isfinite(score) or score < cutoff):
            return None
        if (routing._extraction_still_unsure(state) or routing._unadjudicated_conflict(state)
                or below_archive_floor(routing, state)):
            return None
        _log.info("HF-055 judge-score archive: doc_id=%s score=%.3f cutoff=%.3f", state.get("doc_id"), score, cutoff)
        return "compile_report"

    return decide


def _register_judge_archive_rule(module: Any) -> None:
    """(Re)register the HF-055 rule on ``judge_verify`` right behind HF-053 (first without it); idempotent."""
    from graph import route_spec

    current = route_spec.route_rules("judge_verify")
    mine = next((r for r in current if r.name == JUDGE_ARCHIVE_RULE), None)
    others = [r for r in current if r.name != JUDGE_ARCHIVE_RULE]
    position = next((i + 1 for i, r in enumerate(others) if r.name == GATE_ARCHIVE_RULE), 0)
    if (mine is not None and current.index(mine) == position
            and getattr(mine.decide, "_hf055_module", None) is module):
        return
    decide = judge_archive_rule(module)
    decide._hf055_module = module  # type: ignore[attr-defined]
    if mine is not None:
        route_spec.remove_route_rule("judge_verify", JUDGE_ARCHIVE_RULE)
    route_spec.add_route_rule("judge_verify", route_spec.RouteRule(JUDGE_ARCHIVE_RULE, decide), position=position)


def _install_judge_archive(module: Any, original: Callable[..., Any]) -> Callable[..., Any]:
    """Register the HF-055 route rule; the router itself is unchanged (off unless a class sets the key)."""
    _register_judge_archive_rule(module)

    @functools.wraps(original)
    def after_judge(state: dict) -> Any:
        return original(state)

    return after_judge


def _install_code_defect_guard(_module: Any, original: Callable[..., Any]) -> Callable[..., Any]:
    """HF-056: a code defect raises past the vendored handlers instead of becoming a parse error or a park.

    Every LLM-calling node (classify, reviewer, classification arbiter, extract, retry, judge, arbiter,
    boss) and the chunked specialists ask this predicate inside their ``except Exception`` blocks, and
    treat a False answer as a hard model failure: a parse error, a park, a failed chunk. A call-signature
    ``TypeError`` (``ab-contracts-condensed-rc11-v1arm``: ``extract() got an unexpected keyword argument
    'handoff_context'``) then reads as a model that cannot extract. For a code defect
    (``code_defects.is_defect``) the predicate records it and raises ``CodeDefect``, so the document
    fails with the defect named and the runner stops the run. A caller that swallows even that
    (``graph.decision_points``) still leaves it recorded. Provider and model errors are answered as before.
    """
    from mailroom_sandbox import code_defects

    return functools.wraps(original)(code_defects.guard_transient(original))


def _install_truncated_body_retry(_module: Any, original: Callable[..., Any]) -> Callable[..., Any]:
    """HF-054: a provider body that is not JSON is a transient transport failure, retried like a 5xx.

    OpenRouter keeps a slow non-streaming request open with whitespace before the JSON. When the
    upstream fails after that, the 200 body holds only the whitespace and the OpenAI SDK raises
    ``json.JSONDecodeError`` while reading it (rc17 noretry: ``Expecting value: line 9 column 1
    (char 44)`` on a judge call, which parked a document that scored 1.0). The vendored predicate
    treats it as a hard failure, so neither ``retry_chat_completion`` nor the node's transient
    budget retries it. A model's own unparsable answer never raises here: agents parse the
    returned content themselves (``BaseAgent`` records ``_parse_error``), so only the transport
    body reaches this predicate.
    """

    @functools.wraps(original)
    def _is_retryable(exc: Exception) -> bool:
        return isinstance(exc, json.JSONDecodeError) or original(exc)

    return _is_retryable


def _transient_budget(thresholds: Mapping[str, Any]) -> int | None:
    raw = thresholds.get("transient_retry_max")
    if isinstance(raw, bool) or not isinstance(raw, int) or raw < 0:
        return None
    return raw


def _install_transient_budget(module: Any, original: Callable[..., Any]) -> Callable[..., Any]:
    """Each node's transient self-loop follows ``confidence.transient_retry_max`` when set.

    ``retry_chat_completion`` already retries a transient provider error up to its own
    ``max_attempts`` (5) inside one node call, so the vendored two node-level re-runs on
    top of that repeat whole extractions or judge passes. With the key set, a node re-runs
    at most that many times (0: straight to review); without it, the vendored budget
    (``_TRANSIENT_MAX_RETRIES``) stands. The counters and the ``transient_exhausted`` review
    cause are unchanged.
    """

    @functools.wraps(original)
    def _transient_decision(state: dict, *, retry_target: str) -> Any:
        budget = _transient_budget(module._thresholds_for(state))
        if budget is None:
            return original(state, retry_target=retry_target)
        retries = state.get(f"transient_retries_{retry_target}", 0)
        if retries <= budget:
            module.logger.warning("transient_retry", retry_target=retry_target, retries=retries,
                                  budget=budget, error=state.get("error_message"))
            return "retry"
        module.logger.warning("transient_retries_exhausted", retry_target=retry_target, retries=retries,
                              budget=budget, doc_id=state.get("doc_id"))
        return "human_review"

    return _transient_decision


def _corporate_definitions() -> bool:
    """``confidence.specialist_field_definitions``: the corporate specialist reads each field's definition."""
    from graph import routing

    return routing._thresholds_for({"doc_type": "corporate_record"}).get("specialist_field_definitions") is True


#: Run ``confidence`` key of HF-047 (default off; per class or top level, frozen in the lock).
SCHEMA_ERROR_DETAIL_KEY = "schema_error_detail"
#: The most text HF-047 adds to the retry handoff (the vendored summary has its own cap, #253).
SCHEMA_ERROR_DETAIL_MAX_CHARS = 800


def _schema_error_detail(state: Mapping[str, Any]) -> bool:
    """HF-047 is applied and ``confidence.schema_error_detail`` is true for this document's class."""
    if _STATUS.get("HF-047") != "applied":
        return False
    from graph import routing

    return routing._thresholds_for(state).get(SCHEMA_ERROR_DETAIL_KEY) is True


def _note_schema_violations(into: list[str], result: Mapping[str, Any], schema: dict[str, Any],
                            *, allow_missing_confidence: bool = False) -> None:
    """HF-047: keep where a rejected corporate reply broke its schema (only with the key on)."""
    if not _schema_error_detail({"doc_type": "corporate_record"}):
        return
    from mailroom_sandbox.corporate_extraction import schema_violations

    into[:] = schema_violations(dict(result), schema, allow_missing_confidence=allow_missing_confidence)


def _with_schema_violations(out: Any, violations: list[str]) -> Any:
    """A corporate extraction that ended in a parse error carries the last rejected reply's violations."""
    if violations and isinstance(out, dict) and out.get("_parse_error") and out.get("_schema_violations") is None:
        return {**out, "_schema_violations": list(violations)}
    return out


def _install_retry_schema_detail(_module: Any, original: Callable[..., Any]) -> Callable[..., Any]:
    """HF-047: the retry handoff names the fields a schema-rejected reply broke, and how.

    HF-020/HF-021 reject a corporate reply that parses but breaks its composed schema, and the whole
    paid answer becomes ``_parse_error``; the vendored retry handoff then says only "the previous reply
    could not be parsed", so the re-read can repeat the same mistake. With
    ``confidence.schema_error_detail`` the handoff adds each violation as ``field: problem`` (never
    the value, #253). Without the key, or without recorded violations, the handoff is unchanged.
    """

    @functools.wraps(original)
    def _retry_handoff_summary(state: Mapping[str, Any]) -> str:
        text = original(state)
        previous = state.get("extracted_data")
        found = previous.get("_schema_violations") if isinstance(previous, Mapping) else None
        if not found or not isinstance(found, list) or not _schema_error_detail(state):
            return text
        detail = ("The previous reply was valid JSON but broke the extraction schema: "
                  + "; ".join(str(v) for v in found) + ". Return every field in its schema type, "
                  "use only the listed values for an enumerated field, and use null for a field you cannot find.")
        if len(detail) > SCHEMA_ERROR_DETAIL_MAX_CHARS:
            detail = detail[:SCHEMA_ERROR_DETAIL_MAX_CHARS - 1] + "…"
        return f"{text} {detail}" if text else detail

    return _retry_handoff_summary


#: Run ``confidence`` key of HF-060 (default off; top level, frozen in the lock).
SPECIALIST_TRACE_KEY = "specialist_evidence"
#: The specialists whose request schema has no per-field trace (contracts and mergers already have one).
TRACE_AGENTS = frozenset({"corporate_records_specialist", "correspondence_specialist", "insurance_claims_specialist"})
SPECIALIST_TRACE_INSTRUCTION = (
    "Evidence trace: before the field values, fill `reasoning` with a one-sentence `summary` of your scan "
    "and one entry per populated field: `field` (its name), `evidence` (a short verbatim quote from the "
    "document, at most 200 characters, that shows the value) and `section_ref` (where it was found: a "
    "heading, header line, page or table, or null). Quote the document exactly; leave fields you left "
    "empty out. The trace is checked against the source by verification, is never scored and never "
    "replaces a field value."
)


def _specialist_trace_on() -> bool:
    if _STATUS.get("HF-060") != "applied":
        return False
    from graph import routing

    return routing._thresholds_for({}).get(SPECIALIST_TRACE_KEY) is True


def _without_trace(result: Any) -> Any:
    """``result`` without HF-060's trace key, for validating against the schema it was asked for."""
    if isinstance(result, dict) and "reasoning" in result and _specialist_trace_on():
        return {k: v for k, v in result.items() if k != "reasoning"}
    return result


def _with_trace(schema: Mapping[str, Any]) -> dict[str, Any]:
    """``schema`` with the contracts specialist's ``reasoning`` trace property first, and required."""
    import copy

    from langchain_agents.specialist_agents import CONTRACTS_SCHEMA

    trace = copy.deepcopy(CONTRACTS_SCHEMA["properties"]["reasoning"])
    out = dict(schema)
    out["properties"] = {"reasoning": trace, **dict(schema.get("properties") or {})}
    out["required"] = ["reasoning", *[k for k in schema.get("required") or [] if k != "reasoning"]]
    return out


def _install_specialist_trace(_module: Any, original: Callable[..., Any]) -> Callable[..., Any]:
    """HF-060: the corporate, correspondence and insurance specialists cite evidence per field.

    The contracts and merger schemas carry a ``reasoning`` trace (a quote and section per populated
    field); these three classes' schemas do not, so their extractions reached the judge and the
    evaluation with no evidence. With the switch on, their request schema gains the same trace property
    (first, required) and the system prompt one instruction. Every other agent, and these three with the
    switch off, call the model exactly as before.
    """
    signature = inspect.signature(original)

    @functools.wraps(original)
    def _call_structured(self: Any, *args: Any, **kwargs: Any) -> dict:
        if getattr(self, "agent_name", None) not in TRACE_AGENTS or not _specialist_trace_on():
            return original(self, *args, **kwargs)
        bound = signature.bind(self, *args, **kwargs)
        schema = bound.arguments.get("json_schema")
        if not isinstance(schema, Mapping) or "reasoning" in (schema.get("properties") or {}):
            return original(self, *args, **kwargs)
        bound.arguments["json_schema"] = _with_trace(schema)
        base = bound.arguments.get("system_prompt")
        if base is None:
            base = self.system_prompt()
        bound.arguments["system_prompt"] = base + "\n\n" + SPECIALIST_TRACE_INSTRUCTION
        return original(*bound.args, **bound.kwargs)

    return _call_structured


def _install_corporate_native(module: Any, original: Callable[..., Any]) -> Callable[..., Any]:
    @functools.wraps(original)
    def extract(self: Any, doc_text: str, pages: Any = None, handoff_context: str | None = None) -> dict:
        import copy
        from mailroom_sandbox.corporate_extraction import (entity_definitions, handoff_with_guidance, request_schema,
                                                           subclass_from_handoff, validate_response)

        subclass = subclass_from_handoff(handoff_context)
        from mailroom_sandbox.subclass_extraction import composed_schema

        agent = copy.copy(self)
        call = self._call_structured
        violations: list[str] = []
        def structured(message: str, **kwargs: Any) -> dict:
            schema = composed_schema(module.CORPORATE_RECORDS_SCHEMA,
                                     request_schema(subclass, module.CORPORATE_RECORDS_SCHEMA,
                                                    definitions=_corporate_definitions()),
                                     entity_definitions(subclass))
            kwargs["json_schema"] = schema
            result = call(message, **kwargs)
            if result.get("_parse_error") or validate_response(_without_trace(result), schema):
                return result
            _note_schema_violations(violations, result, schema)
            return {"_parse_error": True, "_schema_error": True}
        agent._call_structured = structured
        out = original(agent, doc_text, pages=pages, handoff_context=handoff_with_guidance(handoff_context, subclass))
        return _with_schema_violations(out, violations)
    return extract


def _install_corporate_langchain(_module: Any, original: Callable[..., Any]) -> Callable[..., Any]:
    @functools.wraps(original)
    def extract(self: Any, *args: Any, **kwargs: Any) -> dict:
        import copy
        from mailroom_sandbox.corporate_extraction import (entity_definitions, handoff_with_guidance, request_schema,
                                                           subclass_from_handoff, validate_response)

        # The one-window chunked path calls extract on the same per-call copy.
        if getattr(self, "_corporate_schema_active", False):
            return original(self, *args, **kwargs)
        agent = copy.copy(self)
        agent._corporate_schema_active = True
        handoff = getattr(self, "handoff_context", None)
        subclass = subclass_from_handoff(handoff)
        from mailroom_sandbox.subclass_extraction import composed_schema

        agent.schema = composed_schema(self.schema,
                                       request_schema(subclass, self.schema, definitions=_corporate_definitions()),
                                       entity_definitions(subclass))
        agent.handoff_context = handoff_with_guidance(handoff, subclass)
        call = agent._call_structured
        if getattr(call, "__self__", None) is self:
            call = call.__func__.__get__(agent, type(agent))
        violations: list[str] = []
        def structured(message: str, **call_kwargs: Any) -> dict:
            result = call(message, **call_kwargs)
            if result.get("_parse_error") or validate_response(result, agent.schema, allow_missing_confidence=True):
                return result
            _note_schema_violations(violations, result, agent.schema, allow_missing_confidence=True)
            return {"_parse_error": True, "_schema_error": True}
        agent._call_structured = structured
        try:
            return _with_schema_violations(original(agent, *args, **kwargs), violations)
        finally:
            for key, value in vars(agent).items():
                if key.startswith("_last_"):
                    setattr(self, key, value)
    return extract


#: Run ``confidence`` key that turns on HF-014 and HF-015 (overlay default ``true``). Both stay inert
#: unless context fit widened the arbiter's source window, so Modal/vLLM and local routes are unchanged.
FULL_SOURCE_KEY = "arbiter_full_source"
#: Run ``confidence`` key: the extraction confidence an HF-014 acceptance needs. Unset (the
#: overlay default) it is the class's own ``low`` band, read the way routing reads it.
FULL_SOURCE_FLOOR_KEY = "arbiter_full_source_min_confidence"
#: Route-rule name of HF-014 (``graph.route_spec`` registry, ``arbiter`` node).
FULL_SOURCE_RULE = "HF-014:arbiter_full_source_accepts"
#: The note HF-015 adds to the arbiter's request when no re-extraction budget is left.
RETRY_CLOSED_NOTE = ("RE-EXTRACTION IS NOT AVAILABLE: no re-extraction budget is left, so this ruling is "
                     "final. Decide accept_with_caveats or human_review; retry_extraction cannot be chosen.")


def arbiter_source_window() -> tuple[int | None, bool]:
    """``(the extraction arbiter's source window, whether context fit widened it)``.

    The window is ``agents.arbiter.SOURCE_CHARS`` as the arbiter reads it at call time
    (:mod:`mailroom_sandbox.source_windows` raises it on a fitted route and restores the vendored
    value on every other activation). ``(None, False)`` when the vendored agent is not importable.
    """
    from mailroom_sandbox.source_windows import vendored_windows

    try:
        arbiter = importlib.import_module("agents.arbiter")
    except Exception:  # noqa: BLE001 — optional (pipeline extra)
        return None, False
    window = int(arbiter.SOURCE_CHARS)
    vendored = vendored_windows().get("agents.arbiter.SOURCE_CHARS")
    return window, vendored is not None and window > vendored


def _full_source_route(routing: Any, state: Mapping[str, Any]) -> bool:
    if routing._thresholds_for(state).get(FULL_SOURCE_KEY) is not True:
        return False
    return arbiter_source_window()[1]


def _full_source_rule_registered() -> bool:
    from graph import route_spec

    return any(rule.name == FULL_SOURCE_RULE for rule in route_spec.route_rules("arbiter"))


def _caveat_park_rule_registered() -> bool:
    from graph import route_spec

    return any(rule.name == CAVEAT_PARK_RULE for rule in route_spec.route_rules("arbiter"))


def arbiter_read_whole_source(routing: Any, state: Mapping[str, Any]) -> bool:
    """HF-014: whether an ``accept_with_caveats`` on ``state`` rests on the whole source.

    True on a context-fitted route (``confidence.arbiter_full_source`` on and the arbiter window
    widened) when the arbiter read every character of the document (``doc_text`` no longer than
    its window), no chunked window was lost and no matter conflict is unadjudicated.
    """
    if not _full_source_route(routing, state):
        return False
    window, _ = arbiter_source_window()
    text = state.get("doc_text")
    if window is None or not isinstance(text, str) or len(text) > window:
        return False
    return not routing._chunks_lost(state) and not routing._unadjudicated_conflict(state)


def full_source_floor(routing: Any, state: Mapping[str, Any]) -> float:
    """HF-014's confidence floor for ``state``'s class: ``confidence.arbiter_full_source_min_confidence``,
    else the class's ``low`` band (by-class overrides included, vendored default 0.70)."""
    thresholds = routing._thresholds_for(state)
    raw = thresholds.get(FULL_SOURCE_FLOOR_KEY)
    return float(raw if raw is not None else thresholds.get("low", 0.70))


def confidence_floor_met(routing: Any, state: Mapping[str, Any]) -> bool:
    """Whether the extraction confidence reaches HF-014's floor (missing or non-finite: it does not)."""
    confidence = state.get("extraction_confidence")
    if isinstance(confidence, bool) or not isinstance(confidence, (int, float)) or not math.isfinite(confidence):
        return False
    return confidence >= full_source_floor(routing, state)


def full_source_accepts(routing: Any, state: Mapping[str, Any]) -> bool:
    """HF-014: an ``accept_with_caveats`` on ``state`` archives (whole source read, floor reached).

    Never where HF-034 parks every acceptance of the class, nor under HF-035's archive floor."""
    if caveat_acceptance_parks(routing, state) or below_archive_floor(routing, state):
        return False
    return arbiter_read_whole_source(routing, state) and confidence_floor_met(routing, state)


#: Run ``confidence`` key (set per class under ``by_class``) that turns on HF-034. Unset or false
#: the vendored route is unchanged.
CAVEAT_PARK_KEY = "caveat_acceptance_parks"
#: Route-rule name of HF-034 (``graph.route_spec`` registry, ``arbiter`` node).
CAVEAT_PARK_RULE = "HF-034:caveat_acceptance_parks"


def caveat_acceptance_parks(routing: Any, state: Mapping[str, Any]) -> bool:
    """HF-034: whether ``state``'s class parks every arbiter ``accept_with_caveats`` (the rule registered)."""
    return routing._thresholds_for(state).get(CAVEAT_PARK_KEY) is True and _caveat_park_rule_registered()


def caveat_park_rule(routing: Any) -> Callable[[Mapping[str, Any], str], str | None]:
    """``arbiter``: with ``confidence.caveat_acceptance_parks`` on, an acceptance goes to a person.

    The vendored ``after_arbiter`` archives an ``accept_with_caveats`` once the extraction
    confidence reaches the class ``low`` band. A model that reports the same high confidence
    on good and bad extractions clears that band every time, so the caveat archive becomes a
    silent wrong archive (the rc.11 smokes: 14 of 18 caveat archives scored under 0.90 on
    contracts, correspondence and insurance; corporate records' 3 were right). The class's
    acceptances park instead; ``retry_extraction`` and ``human_review`` rulings keep their routes.
    """

    def decide(state: Mapping[str, Any], proposed: str) -> str | None:
        if proposed != "compile_report" or state.get("transient_error"):
            return None
        if state.get("arbiter_decision") != "accept_with_caveats":
            return None
        return "human_review" if caveat_acceptance_parks(routing, state) else None

    return decide


def _register_caveat_park_rule(module: Any) -> None:
    """(Re)register the HF-034 rule after the HF-011 rules and HF-014's on ``arbiter``; idempotent.

    It answers a ``compile_report`` proposal only, HF-014 a ``human_review`` one and HF-011's
    arbiter rule a ``retry_extract`` one, so their order never changes a route; it sits ahead of
    any later rule (a ``decision_point:*`` one) that could answer the same proposal.
    """
    from graph import route_spec

    current = route_spec.route_rules("arbiter")
    position = sum(1 for rule in current
                   if rule.name.startswith(JUDGE_EXHAUSTED_RULES) or rule.name == FULL_SOURCE_RULE)
    mine = next((rule for rule in current if rule.name == CAVEAT_PARK_RULE), None)
    if (mine is not None and current.index(mine) == position
            and getattr(mine.decide, "_hf034_module", None) is module):
        return
    decide = caveat_park_rule(module)
    decide._hf034_module = module  # type: ignore[attr-defined]
    if mine is not None:
        route_spec.remove_route_rule("arbiter", CAVEAT_PARK_RULE)
        position = sum(1 for rule in route_spec.route_rules("arbiter")
                       if rule.name.startswith(JUDGE_EXHAUSTED_RULES) or rule.name == FULL_SOURCE_RULE)
    route_spec.add_route_rule("arbiter", route_spec.RouteRule(CAVEAT_PARK_RULE, decide), position=position)


def _install_caveat_park(module: Any, original: Callable[..., Any]) -> Callable[..., Any]:
    """Register the HF-034 route rule; the router itself is unchanged (see HF-011)."""
    _register_caveat_park_rule(module)

    @functools.wraps(original)
    def after_arbiter(state: dict) -> Any:
        return original(state)

    return after_arbiter


def acceptance_parks(routing: Any, state: Mapping[str, Any]) -> bool:
    """Whether ``after_arbiter`` (with HF-014, HF-034 and HF-035 when registered) parks an ``accept_with_caveats``."""
    if caveat_acceptance_parks(routing, state) or below_archive_floor(routing, state):
        return True
    if not (routing._extraction_still_unsure(state) or routing._unadjudicated_conflict(state)):
        return False
    return not (_full_source_rule_registered() and full_source_accepts(routing, state))


#: Run ``confidence`` key (set per class under ``by_class``) that turns on HF-035: the extraction
#: confidence a document of the class needs to reach the archive. Unset, every route is unchanged.
ARCHIVE_FLOOR_KEY = "archive_min_extraction_confidence"
#: Route-rule name of HF-035 (``graph.route_spec`` registry, one rule on each node below).
ARCHIVE_FLOOR_RULE = "HF-035:archive_min_extraction_confidence"
#: The nodes whose router can send an extraction to ``compile_report`` (and so to the archive).
ARCHIVE_FLOOR_NODES = ("extract", "retry_extract", "judge_verify", "arbiter", "boss_escalation")
#: Of those, the ones whose router may re-extract: they retry while the class's budget remains.
_ARCHIVE_FLOOR_RETRY_NODES = ("extract", "retry_extract")


def archive_floor(routing: Any, state: Mapping[str, Any]) -> float | None:
    """HF-035's archive floor for ``state``'s class (``confidence.by_class.<class>.archive_min_extraction_confidence``), else None."""
    raw = routing._thresholds_for(state).get(ARCHIVE_FLOOR_KEY)
    if isinstance(raw, bool) or not isinstance(raw, (int, float)) or not math.isfinite(raw):
        return None
    return float(raw)


def _archive_floor_rule_registered() -> bool:
    from graph import route_spec

    return any(rule.name == ARCHIVE_FLOOR_RULE for rule in route_spec.route_rules("extract"))


def below_archive_floor(routing: Any, state: Mapping[str, Any]) -> bool:
    """HF-035: whether ``state``'s extraction confidence is under its class's archive floor.

    False when the class sets no floor or the rule is not registered. A missing or non-finite
    confidence is under any floor.
    """
    floor = archive_floor(routing, state)
    if floor is None or not _archive_floor_rule_registered():
        return False
    confidence = state.get("extraction_confidence")
    if isinstance(confidence, bool) or not isinstance(confidence, (int, float)) or not math.isfinite(confidence):
        return True
    return confidence < floor


def _judge_ruling_owed(state: Mapping[str, Any]) -> bool:
    """Whether HF-027 owes this re-read a judge ruling (a correct-mode judge ordered it)."""
    from mailroom_sandbox import correcting_judge

    return bool(correcting_judge.retry_owed(state))


def archive_floor_rule(routing: Any, node: str) -> Callable[[Mapping[str, Any], str], str | None]:
    """``node``: an extraction under its class's archive floor does not go to the report.

    For a class whose self-reported extraction confidence does separate good from bad
    extractions, but above the class ``low`` band: on seven OpenRouter flash runs (dev and
    calibration documents) 6 of 9 insurance claims archived at 0.95 scored under 0.90, against
    3 of 45 at 0.97 or 1.0, and the judge passed most of the 0.95 ones as complete. Raising
    ``low`` itself would also move the class's classification routing, which reads the same key.
    On an extraction node, while the class's ``retry_max`` allows it, an extraction under the
    floor re-extracts instead of going to the report or to the judge: a ``complete`` verdict
    could not archive it, so the attempt has to earn its own confidence first. With the budget
    spent, the judge lane runs as before. A ``compile_report`` proposal under the floor that is
    not retried, and every one after a judge, arbiter or boss ruling, becomes ``human_review``
    (HF-036 records the ``below_archive_floor`` review cause). Every other proposal, and every
    class without the key, keeps its route.
    """
    retries = node in _ARCHIVE_FLOOR_RETRY_NODES
    answers = ("compile_report", "judge_verify") if retries else ("compile_report",)

    def decide(state: Mapping[str, Any], proposed: str) -> str | None:
        if proposed not in answers or state.get("transient_error"):
            return None
        if not below_archive_floor(routing, state):
            return None
        if retries and _judge_ruling_owed(state):
            return None  # HF-027 sends a judge-ordered re-read to its owed ruling, which this rule then gates
        if retries:
            attempts = int(state.get("extraction_attempts") or 0)
            if attempts <= int(routing._thresholds_for(state).get("retry_max", 2)):
                return "retry_extract"
        return "human_review" if proposed == "compile_report" else None

    return decide


def _register_archive_floor_rules(module: Any) -> None:
    """(Re)register the HF-035 rule on each node, ahead of any ``decision_point:*`` rule; idempotent.

    It answers a ``compile_report`` proposal, and on the extraction nodes a ``judge_verify`` one.
    On ``retry_extract`` HF-027 answers those too, but only for a judge-ordered re-read, which
    this rule leaves alone (``_judge_ruling_owed``); on the other nodes the other rules answer
    different proposals, except HF-034 on ``arbiter``, which parks the same proposal, so their
    order never changes a route.
    """
    from graph import route_spec

    for node in ARCHIVE_FLOOR_NODES:
        current = route_spec.route_rules(node)
        mine = next((rule for rule in current if rule.name == ARCHIVE_FLOOR_RULE), None)
        others = [rule for rule in current if rule.name != ARCHIVE_FLOOR_RULE]
        position = next((i for i, rule in enumerate(others) if rule.name.startswith("decision_point:")),
                        len(others))
        if (mine is not None and current.index(mine) == position
                and getattr(mine.decide, "_hf035_module", None) is module):
            continue
        if mine is not None:
            route_spec.remove_route_rule(node, ARCHIVE_FLOOR_RULE)
        decide = archive_floor_rule(module, node)
        decide._hf035_module = module  # type: ignore[attr-defined]
        route_spec.add_route_rule(node, route_spec.RouteRule(ARCHIVE_FLOOR_RULE, decide), position=position)


def _install_archive_floor(module: Any, original: Callable[..., Any]) -> Callable[..., Any]:
    """Register the HF-035 route rules; the router itself is unchanged (see HF-034)."""
    _register_archive_floor_rules(module)

    @functools.wraps(original)
    def after_extraction(state: dict) -> Any:
        return original(state)

    return after_extraction


#: Review cause HF-036 records for a document HF-035 kept out of the archive.
ARCHIVE_FLOOR_CAUSE = "below_archive_floor"


def _extraction_ran(state: Mapping[str, Any]) -> bool:
    """Whether ``state`` carries an extraction attempt (#254 history, stored data or a confidence)."""
    return (bool(state.get("extraction_attempt_history")) or state.get("extracted_data") is not None
            or state.get("extraction_confidence") is not None)


def _install_archive_floor_cause(module: Any, original: Callable[..., Any]) -> Callable[..., Any]:
    """``collect_review_causes``: name HF-035's floor when it is why a document parks.

    ``human_review_node`` derives the park reason from state, not from the route, so a complete
    judge verdict on an extraction under the floor but above ``low`` would otherwise park with no
    cause. The token is added whenever the extraction is under its class's floor, beside any
    other cause, so a person sees it. A document that never reached extraction (a park at the
    classification arbiter) has no confidence to be under the floor, so it gets no token.
    """

    @functools.wraps(original)
    def collect_review_causes(state: Mapping[str, Any] | None = None, *args: Any, **kwargs: Any) -> list[str]:
        causes = original(state, *args, **kwargs)
        if state and _extraction_ran(state):
            from graph import routing

            if below_archive_floor(routing, state) and ARCHIVE_FLOOR_CAUSE not in causes:
                causes = [*causes, ARCHIVE_FLOOR_CAUSE]
        return causes

    return collect_review_causes


#: HF-037: per-node confidence bands, set in the global ``confidence`` block or per class. Each
#: falls back to the shared ``high`` / ``low`` when unset, so pinning one node never moves another.
NODE_THRESHOLD_KEYS = ("sorter_high", "sorter_low", "reviewer_high", "arbiter_high", "extraction_low")

#: The vendored function that asks for thresholds, and the node whose band it applies.
_THRESHOLD_NODES: dict[tuple[str, str], str] = {
    ("graph.routing", "after_classify"): "sorter",
    ("graph.routing", "after_retry_classify"): "sorter",
    ("graph.build_graph", "classify_node"): "sorter",
    ("graph.build_graph", "retry_classify_node"): "sorter",
    ("graph.build_graph", "_sorter_is_unsure"): "sorter",
    ("graph.build_graph", "_decision_handoff"): "sorter",
    ("graph.build_graph", "review_classify_node"): "reviewer",
    ("graph.routing", "after_review_classify"): "reviewer",
    ("graph.build_graph", "classification_arbiter_node"): "arbiter",
    ("graph.routing", "_extraction_still_unsure"): "extraction",
    ("graph.routing", "after_extraction"): "extraction",
    ("graph.routing", "judge_gate"): "extraction",
    # Sandbox code reading the same bands (HF-007's judge gate, HF-015/HF-016's full-source floor,
    # the subclass extraction band and the Decisions calibration handoff).
    ("mailroom_sandbox.vendor_hotfixes", "judge_gate"): "extraction",
    ("mailroom_sandbox.vendor_hotfixes", "full_source_floor"): "extraction",
    ("mailroom_sandbox.subclass_extraction", "low_band"): "extraction",
    ("mailroom_sandbox.decision_backends", "calibration_handoff"): "sorter",
}


def node_thresholds(thresholds: Mapping[str, Any], node: str | None) -> dict:
    """``thresholds`` with ``node``'s own ``<node>_high`` / ``<node>_low`` in place of the shared bands."""
    out = dict(thresholds)
    for band in ("high", "low"):
        value = thresholds.get(f"{node}_{band}") if node else None
        if value is not None:
            out[band] = value
    return out


JUDGE_FIRST_RETRY_RULE = "HF-038:judge_before_confidence_retry"


def judge_first_retry_rule(routing: Any) -> Callable[[Mapping[str, Any], str], str | None]:
    """Offer a valid first read to the judge before an untargeted confidence retry.

    Enabled by the sandbox overlay. No retry or judge budget is enlarged; failed reads and an owed
    ruling keep their existing routes. The archive floor still gates every acceptance.
    """
    def decide(state: Mapping[str, Any], proposed: str) -> str | None:
        thresholds = node_thresholds(routing._thresholds_for(state), "extraction")
        if thresholds.get("judge_before_confidence_retry") is not True:
            return None
        if (int(state.get("extraction_attempts") or 0) != 1
                or int(state.get("judge_pass_count") or 0) != 0
                or int(state.get("arbiter_retry_count") or 0) != 0
                or int(thresholds.get("retry_max", 2)) < 1
                or state.get("transient_error") or state.get("conflict_detected")
                or routing._extraction_is_unsupported(state)
                or routing._judge_max_passes(thresholds) < 1):
            return None
        # A judge verdict cannot clear HF-035. Keep its existing bounded floor retry:
        # judging first would spend a ruling and then park without giving that retry
        # a chance to recover. This rule replaces confidence-only rereads, not floors.
        if proposed != "retry_extract" or below_archive_floor(routing, state):
            return None
        confidence = state.get("extraction_confidence")
        if confidence is not None and confidence >= thresholds.get("low", 0.70):
            return None
        if not routing._judge_can_review(state) or not routing.judge_should_run(state):
            return None
        from pipeline.reconsideration import coverage_below_floor, extraction_is_hollow, routing_expected_fields

        extracted = state.get("extracted_data")
        if (not isinstance(extracted, Mapping) or extracted.get("_parse_error")
                or extraction_is_hollow(extracted)
                or routing.validate_extraction(state.get("doc_type"), extracted).get("schema_valid") is False):
            return None
        expected_fields, sources = routing_expected_fields(state)
        if coverage_below_floor(extracted, expected_fields, doc_type=state.get("doc_type"), sources=sources):
            return None
        return "judge_verify"

    return decide


def _register_judge_first_retry_rule(module: Any) -> None:
    """Keep the first-read rule ahead of the floor's blind-retry proposal."""
    from graph import route_spec

    current = route_spec.route_rules("extract")
    mine = next((rule for rule in current if rule.name == JUDGE_FIRST_RETRY_RULE), None)
    others = [rule for rule in current if rule.name != JUDGE_FIRST_RETRY_RULE]
    position = next((index for index, rule in enumerate(others) if rule.name == ARCHIVE_FLOOR_RULE), len(others))
    if (mine is not None and current.index(mine) == position
            and getattr(mine.decide, "_hf038_module", None) is module):
        return
    decide = judge_first_retry_rule(module)
    setattr(decide, "_hf038_module", module)
    if mine is not None:
        route_spec.remove_route_rule("extract", JUDGE_FIRST_RETRY_RULE)
    route_spec.add_route_rule("extract", route_spec.RouteRule(JUDGE_FIRST_RETRY_RULE, decide), position=position)


def _install_judge_first_retry(module: Any, original: Callable[..., Any]) -> Callable[..., Any]:
    """HF-038 registers a route rule; direct routing and existing locks stay unchanged."""
    _register_judge_first_retry_rule(module)

    @functools.wraps(original)
    def after_extraction(state: dict) -> Any:
        return original(state)

    return after_extraction


#: Route-rule name of HF-040 (``graph.route_spec`` registry, one rule on each node below).
SETTLED_VERIFICATION_RULE = "HF-040:skip_settled_verification"
#: The nodes whose verification proposals HF-040 answers, with the proposals it answers there.
_SETTLED_PROPOSALS = {"extract": ("judge_verify", "boss_escalation"),
                      "retry_extract": ("judge_verify", "boss_escalation"),
                      "judge_verify": ("arbiter",)}
SETTLED_VERIFICATION_NODES = tuple(_SETTLED_PROPOSALS)


def floor_review_settled(routing: Any, state: Mapping[str, Any]) -> bool:
    """HF-040: whether HF-035's floor and the spent budgets already make ``human_review`` certain.

    True when the extraction is under its class's archive floor, the confidence retry is spent
    (``extraction_attempts > retry_max``) and the arbiter's repair allowance is spent
    (``arbiter_retry_count >= arbiter_retry_max``; the vendored count is approval-inclusive, so a
    further approval would exceed the bound). From there no judge, arbiter or boss outcome can
    reach the archive: a complete verdict or an acceptance meets HF-035's park, and a repair order
    is over its bound. An owed correcting-judge ruling (HF-027) is never pre-empted.
    """
    if not below_archive_floor(routing, state) or state.get("transient_error") or _judge_ruling_owed(state):
        return False
    thresholds = routing._thresholds_for(state)
    if int(state.get("extraction_attempts") or 0) <= int(thresholds.get("retry_max", 2)):
        return False
    raw = thresholds.get("arbiter_retry_max")
    arbiter_max = int(raw) if raw is not None else 2  # the vendored after_arbiter default
    return int(state.get("arbiter_retry_count") or 0) >= arbiter_max


def settled_verification_rule(routing: Any, node: str) -> Callable[[Mapping[str, Any], str], str | None]:
    """``node``: a verification call that cannot change a settled review parks the document now.

    Off unless ``confidence.skip_settled_verification`` is true (the overlay default; a lock frozen
    before it existed stays inert). It answers only the proposals in ``_SETTLED_PROPOSALS``, never a
    retry, a self-loop or a park, so no recovery path, budget or floor changes: the same documents
    reach review with the same ``below_archive_floor`` cause (HF-036), without the extra calls.
    """
    answers = _SETTLED_PROPOSALS[node]

    def decide(state: Mapping[str, Any], proposed: str) -> str | None:
        if proposed not in answers:
            return None
        if routing._thresholds_for(state).get("skip_settled_verification") is not True:
            return None
        return "human_review" if floor_review_settled(routing, state) else None

    return decide


#: HF-040 sits directly ahead of the first of these on a node. Each answers states HF-040 leaves
#: alone (HF-038: a first read; HF-035: a read with a retry left), so the order changes no route,
#: and anchoring ahead of them keeps their own re-registration positions stable on refresh.
_SETTLED_ANCHORS = (JUDGE_FIRST_RETRY_RULE, ARCHIVE_FLOOR_RULE)


def _register_settled_verification_rules(module: Any) -> None:
    """(Re)register HF-040 on each node ahead of HF-038/HF-035 (or of decision points); idempotent."""
    from graph import route_spec

    for node in SETTLED_VERIFICATION_NODES:
        current = route_spec.route_rules(node)
        mine = next((rule for rule in current if rule.name == SETTLED_VERIFICATION_RULE), None)
        others = [rule for rule in current if rule.name != SETTLED_VERIFICATION_RULE]
        position = next((i for i, rule in enumerate(others)
                         if rule.name in _SETTLED_ANCHORS or rule.name.startswith("decision_point:")),
                        len(others))
        if (mine is not None and current.index(mine) == position
                and getattr(mine.decide, "_hf040_module", None) is module):
            continue
        if mine is not None:
            route_spec.remove_route_rule(node, SETTLED_VERIFICATION_RULE)
        decide = settled_verification_rule(module, node)
        decide._hf040_module = module  # type: ignore[attr-defined]
        route_spec.add_route_rule(node, route_spec.RouteRule(SETTLED_VERIFICATION_RULE, decide), position=position)


def _install_settled_verification(module: Any, original: Callable[..., Any]) -> Callable[..., Any]:
    """HF-040 registers route rules; the router itself is unchanged (see HF-035)."""
    _register_settled_verification_rules(module)

    @functools.wraps(original)
    def after_judge(state: dict) -> Any:
        return original(state)

    return after_judge


#: Run ``confidence`` key of HF-049 (default off; per class or top level, frozen in the lock).
FLOOR_REREAD_PARK_KEY = "park_below_floor_after_reread"
#: Route-rule name of HF-049 (``graph.route_spec`` registry, on HF-040's nodes, just ahead of it).
FLOOR_REREAD_PARK_RULE = "HF-049:park_below_floor_after_reread"
_FLOOR_REREAD_ANCHORS = (SETTLED_VERIFICATION_RULE, *_SETTLED_ANCHORS)


def floor_reread_spent(routing: Any, state: Mapping[str, Any]) -> bool:
    """HF-049: under the class's archive floor once the confidence retry is spent, arbiter repair or not.

    HF-040's state without its arbiter condition. From here a complete verdict or an acceptance parks
    on HF-035's floor; only a partial verdict whose arbiter orders a repair that then clears the floor
    can still archive, and HF-049 gives up that path for the judge and arbiter calls it costs. An owed
    correcting-judge ruling (HF-027) and a transient error are never pre-empted.
    """
    if not below_archive_floor(routing, state) or state.get("transient_error") or _judge_ruling_owed(state):
        return False
    return int(state.get("extraction_attempts") or 0) > int(routing._thresholds_for(state).get("retry_max", 2))


def floor_reread_park_rule(routing: Any, node: str) -> Callable[[Mapping[str, Any], str], str | None]:
    """``node``: with ``confidence.park_below_floor_after_reread`` true, a verification proposal under the
    floor after the confidence re-read parks now (HF-040's proposals only; never a retry or a park)."""
    answers = _SETTLED_PROPOSALS[node]

    def decide(state: Mapping[str, Any], proposed: str) -> str | None:
        if proposed not in answers:
            return None
        if routing._thresholds_for(state).get(FLOOR_REREAD_PARK_KEY) is not True:
            return None
        return "human_review" if floor_reread_spent(routing, state) else None

    return decide


def _register_floor_reread_park_rules(module: Any) -> None:
    """(Re)register HF-049 on each of HF-040's nodes, ahead of HF-040 and its anchors; idempotent."""
    from graph import route_spec

    for node in SETTLED_VERIFICATION_NODES:
        current = route_spec.route_rules(node)
        mine = next((rule for rule in current if rule.name == FLOOR_REREAD_PARK_RULE), None)
        others = [rule for rule in current if rule.name != FLOOR_REREAD_PARK_RULE]
        position = next((i for i, rule in enumerate(others)
                         if rule.name in _FLOOR_REREAD_ANCHORS or rule.name.startswith("decision_point:")),
                        len(others))
        if (mine is not None and current.index(mine) == position
                and getattr(mine.decide, "_hf049_module", None) is module):
            continue
        if mine is not None:
            route_spec.remove_route_rule(node, FLOOR_REREAD_PARK_RULE)
        decide = floor_reread_park_rule(module, node)
        decide._hf049_module = module  # type: ignore[attr-defined]
        route_spec.add_route_rule(node, route_spec.RouteRule(FLOOR_REREAD_PARK_RULE, decide), position=position)


def _install_floor_reread_park(module: Any, original: Callable[..., Any]) -> Callable[..., Any]:
    """HF-049 registers route rules; the router itself is unchanged (see HF-040)."""
    _register_floor_reread_park_rules(module)

    @functools.wraps(original)
    def after_arbiter(state: dict) -> Any:
        return original(state)

    return after_arbiter


CLASS_JUDGE_GUIDANCE = {
    "contract": (
        "Check agreement/execution, effective, amendment and termination dates separately. "
        "Do not substitute an original agreement date for the current amendment date. Verify "
        "each party and its role from this instrument. Audit only the requested schema fields; "
        "do not require CUAD categories absent from that schema."
    ),
    "merger_agreement": (
        "Distinguish target, parent, merger subsidiary and their roles. Verify dates, amounts "
        "and consideration against the operative transaction clauses, not contents entries or "
        "definitions for a different party. Audit only the requested entity fields; do not "
        "require MAUD questions absent from that schema."
    ),
    "corporate_record": (
        "Distinguish the subject entity from subsidiaries and signers. An exhibit number is "
        "not an official filing number. Distinguish adoption, meeting and amendment dates. "
        "Check every requested subclass entity field; a correct summary does not establish "
        "that the entity fields are correct."
    ),
    "insurance_claim": (
        "Distinguish claimant, insured and insurer, and incident, notification and policy dates. "
        "Distinguish supporting documents actually supplied from documents merely requested "
        "or recommended. Verify the claimed amount, currency and claim type independently. "
        "Do not use the specialist's confidence as evidence of factual support."
    ),
    "correspondence": (
        "Identify the outermost authored message before reading quoted or forwarded headers. "
        "A first visible From/Sent/To block below an outer salutation or sign-off can belong "
        "to a nested message: it does not establish the outer sender, recipient or sent date. "
        "Do not derive communication_date from a URL, attachment name, deadline or meeting "
        "date. An unstated outer date or addressee must remain null. Type the visible content, "
        "not its carrier; do not invent the contents or issuer of an article merely linked."
    ),
}


def _class_guided_judge(original: Callable[..., Any]) -> Callable[..., Any]:
    @functools.wraps(original)
    def judge(self: Any, doc_type: str, extracted: dict, doc_text: str) -> dict:
        from graph import routing

        guidance = CLASS_JUDGE_GUIDANCE.get(doc_type)
        enabled = routing._thresholds_for({"doc_type": doc_type}).get("judge_class_guidance") is True
        if not enabled or not guidance:
            return original(self, doc_type, extracted, doc_text)

        def through(call: Callable[..., Any], user_message: str, *args: Any, **kwargs: Any) -> Any:
            rubric = (
                "Class-specific source-grounding audit (not a calibrated score threshold):\n"
                "Apply only rules for fields in the supplied extraction schema. A field "
                "outside that schema is not missing.\n"
                + guidance
                + "\nCheck populated values as well as omissions. A matching topic or correct "
                "keywords cannot excuse a contradicted identity, role, date or amount. Cite "
                "the visible source for each material error; never import ground truth or "
                "facts from another document. Keep the requested response schema."
            )
            base = kwargs.get("system_prompt")
            if base is None:
                base = self.system_prompt()
            kwargs["system_prompt"] = base + "\n\n" + rubric
            return call(user_message, *args, **kwargs)

        return _with_model_call(self, through, lambda: original(self, doc_type, extracted, doc_text))

    return judge


def _install_class_judge_guidance(module: Any, original: Callable[..., Any]) -> Callable[..., Any]:
    """HF-039 adds the configured class rubric to both verification methods, without another call."""
    current = module.CompletenessJudge.judge_extraction_correctness
    if not _has_layer(current, "HF-039"):
        wrapped = _class_guided_judge(current)
        setattr(wrapped, _MARK, "HF-039")
        module.CompletenessJudge.judge_extraction_correctness = wrapped
    return _class_guided_judge(original)


JUDGE_FIELD_CONTRACT_RULES = (
    "Audit each value against its own field's definition above, not against another common "
    "reading of the field name (for example which date a date field means). A value that "
    "follows its definition and is supported by the visible source is correct. When a "
    "definition lists allowed values, any listed value the source supports is acceptable: flag "
    "it only when another listed value clearly fits the source better, and name that listed "
    "value. Never require or suggest a value outside the list. Do not report a field as missing "
    "or wrong for a convention its definition does not state. Letter case and punctuation (a "
    "title printed in capitals and extracted in title case), a party's defined short name kept "
    "beside or left out of its full name, and a listed role that fits the party although the "
    "document uses another word for it are not errors."
)


def judge_field_contract(doc_type: str) -> str | None:
    """HF-041: the requested fields' definitions as the specialist's schema gave them, or ``None``.

    The vendored judge sees field names and types (completeness) or nothing (accuracy), so it
    audited categorical and date fields against its own reading of them. The definitions come
    from the live specialist schema (``schema_guide`` edits it in place), narrowed and extended
    by HF-024's subclass choice exactly as the judge's expected-field list is, and a retained
    field the subclass guide re-described carries that text, as the specialist's schema did.
    """
    from agents.judge import _is_content_field
    from langchain_agents.specialist_agents import get_extraction_schema

    from mailroom_sandbox import subclass_extraction as sx

    schema = get_extraction_schema(doc_type)
    if not isinstance(schema, Mapping):
        return None
    props = dict(schema.get("properties") or {})
    review = sx._review() or {}
    for name in review.get("drop") or ():
        props.pop(name, None)
    props.update(review.get("add") or {})
    for name, text in (review.get("describe") or {}).items():
        if name in props:
            props[name] = {**(props[name] if isinstance(props[name], Mapping) else {}), "description": text}
    lines = []
    for name, spec in props.items():
        if not _is_content_field(name):
            continue
        description = spec.get("description") if isinstance(spec, Mapping) else None
        lines.append(f"  - {name}: {description or '(no definition given)'}")
    if not lines:
        return None
    return ("Field contract: the definition and any allowed values the extraction was asked to "
            "follow for each requested field.\n" + "\n".join(lines) + "\n" + JUDGE_FIELD_CONTRACT_RULES)


def _field_contract_judge(original: Callable[..., Any]) -> Callable[..., Any]:
    @functools.wraps(original)
    def judge(self: Any, doc_type: str, extracted: dict, doc_text: str) -> dict:
        from graph import routing

        enabled = routing._thresholds_for({"doc_type": doc_type}).get("judge_field_contract") is True
        contract = judge_field_contract(doc_type) if enabled else None
        if contract is None:
            return original(self, doc_type, extracted, doc_text)

        def through(call: Callable[..., Any], user_message: str, *args: Any, **kwargs: Any) -> Any:
            base = kwargs.get("system_prompt")
            if base is None:
                base = self.system_prompt()
            kwargs["system_prompt"] = base + "\n\n" + contract
            return call(user_message, *args, **kwargs)

        return _with_model_call(self, through, lambda: original(self, doc_type, extracted, doc_text))

    return judge


def _install_judge_field_contract(module: Any, original: Callable[..., Any]) -> Callable[..., Any]:
    """HF-041 adds the requested fields' definitions to both verification methods, without another call."""
    current = module.CompletenessJudge.judge_extraction_correctness
    if not _has_layer(current, "HF-041"):
        wrapped = _field_contract_judge(current)
        setattr(wrapped, _MARK, "HF-041")
        module.CompletenessJudge.judge_extraction_correctness = wrapped
    return _field_contract_judge(original)


#: Run ``confidence`` key of HF-059 (default off; top level, frozen in the lock).
SPECIALIST_EVIDENCE_KEY = "judge_specialist_evidence"
#: The last extraction ``_clean_fields_for_judge`` cleaned in this thread: its content fields, then
#: the raw extraction with the specialist's ``reasoning`` and ``confidence``.
_SPECIALIST_EVIDENCE: contextvars.ContextVar[tuple[dict, dict] | None] = contextvars.ContextVar(
    "hf059_specialist_evidence", default=None)
EVIDENCE_MAX_ENTRIES = 60
EVIDENCE_MAX_QUOTE = 300
SPECIALIST_EVIDENCE_RULES = (
    "The user message may end with SPECIALIST_EVIDENCE: the quote and section the extracting "
    "specialist cited for each field, and its self-reported confidence. These are claims to check, "
    "not facts. Find each quote in the source text and check that it supports the value. A quote "
    "missing from the visible source, or one that does not support its value, is an error; a value "
    "is not correct because it has a quote, and a field without a quote is not wrong for that "
    "reason alone. The confidence is uncalibrated: never use it as evidence. Keep the requested "
    "response schema."
)


def specialist_evidence(extracted: Mapping[str, Any] | None) -> str | None:
    """HF-059: the specialist's cited evidence for the judge, or ``None`` when it cited none.

    LangChain specialists return ``reasoning: {summary, entries: [{field, evidence, section_ref}]}``
    beside the fields; the vendored judge drops it (``_clean_fields_for_judge``, ``_content_fields``).
    """
    raw = dict(extracted or {})
    reasoning = raw.get("reasoning")
    entries = reasoning.get("entries") if isinstance(reasoning, Mapping) else None
    lines = []
    for entry in entries if isinstance(entries, list) else []:
        if not isinstance(entry, Mapping) or not entry.get("field") or not str(entry.get("evidence") or "").strip():
            continue
        quote = " ".join(str(entry["evidence"]).split())[:EVIDENCE_MAX_QUOTE]
        ref = str(entry.get("section_ref") or "").strip()
        lines.append(f"  - {entry['field']}: \"{quote}\"" + (f" [{ref[:80]}]" if ref else ""))
        if len(lines) == EVIDENCE_MAX_ENTRIES:
            break
    confidence = raw.get("confidence")
    numeric = isinstance(confidence, (int, float)) and not isinstance(confidence, bool) and 0 <= confidence <= 1
    if not lines and not numeric:
        return None
    head = [f"Specialist self-reported confidence: {float(confidence):.2f}"] if numeric else []
    return "\n".join(head + (["Cited evidence per field:"] + lines if lines else []))


def _evidence_for(doc_type: str, extracted: Mapping[str, Any] | None) -> str | None:
    """The evidence block for this judge call: switch on, and the stash is this very extraction."""
    from agents.judge import _content_fields
    from graph import routing

    if routing._thresholds_for({"doc_type": doc_type}).get(SPECIALIST_EVIDENCE_KEY) is not True:
        return None
    stash = _SPECIALIST_EVIDENCE.get()
    if stash is None or stash[0] != _content_fields(dict(extracted or {})):
        return None
    return specialist_evidence(stash[1])


def _evidence_judge(original: Callable[..., Any]) -> Callable[..., Any]:
    @functools.wraps(original)
    def judge(self: Any, doc_type: str, extracted: dict, doc_text: str) -> dict:
        block = _evidence_for(doc_type, extracted)
        if block is None:
            return original(self, doc_type, extracted, doc_text)

        def through(call: Callable[..., Any], user_message: str, *args: Any, **kwargs: Any) -> Any:
            base = kwargs.get("system_prompt")
            if base is None:
                base = self.system_prompt()
            kwargs["system_prompt"] = base + "\n\n" + SPECIALIST_EVIDENCE_RULES
            message = f"{user_message}\n\n<SPECIALIST_EVIDENCE>\n{block}\n</SPECIALIST_EVIDENCE>"
            return call(message, *args, **kwargs)

        return _with_model_call(self, through, lambda: original(self, doc_type, extracted, doc_text))

    return judge


def _install_specialist_evidence(module: Any, original: Callable[..., Any]) -> Callable[..., Any]:
    """HF-059: both verification methods receive the specialist's cited evidence and confidence.

    ``graph.build_graph._clean_fields_for_judge`` strips ``reasoning`` (and the judge strips
    ``confidence``) before verification; the wrapper keeps what it stripped for the judge call that
    follows in the same thread. The judge uses it only when the extraction it is asked about is the
    one stashed, so a judge called on another extraction never sees stale evidence. No extra call.
    """
    build_graph = importlib.import_module("graph.build_graph")
    clean = build_graph._clean_fields_for_judge
    if not _has_layer(clean, "HF-059"):
        @functools.wraps(clean)
        def _clean_fields_for_judge(extracted):
            from agents.judge import _content_fields

            cleaned = clean(extracted)
            _SPECIALIST_EVIDENCE.set((_content_fields(dict(cleaned or {})), dict(extracted or {})))
            return cleaned

        setattr(_clean_fields_for_judge, _MARK, "HF-059")
        build_graph._clean_fields_for_judge = _clean_fields_for_judge
    current = module.CompletenessJudge.judge_extraction_correctness
    if not _has_layer(current, "HF-059"):
        wrapped = _evidence_judge(current)
        setattr(wrapped, _MARK, "HF-059")
        module.CompletenessJudge.judge_extraction_correctness = wrapped
    return _evidence_judge(original)



#: Run ``confidence`` key of HF-061 (top level, frozen in the lock; the staging overlay turns it on).
FLAGGED_FIELDS_KEY = "judge_flagged_fields"
#: The verdict / attempt key HF-061 writes.
FLAGGED_FIELDS_STATE = "judge_flagged_fields"
FLAGGED_FIELDS_RULE = ("Also return flagged_fields: every requested field that is missing, wrong or not "
                       "supported by the source; an empty list when none. The list never changes your score "
                       "or label.")
#: The flags each judge reply of the current ``judge_verify_node`` call returned, in call order.
_FLAGGED: contextvars.ContextVar[list[list[str]] | None] = contextvars.ContextVar("hf061_flagged", default=None)


def _flagged_fields_on() -> bool:
    """HF-061 is applied and ``confidence.judge_flagged_fields`` is true at the run's top level."""
    if _STATUS.get("HF-061") != "applied":
        return False
    from graph import routing

    return routing._thresholds_for({}).get(FLAGGED_FIELDS_KEY) is True


def requested_judge_fields(doc_type: str) -> list[str]:
    """The field names the judge is asked about: its ``_field_list`` (HF-024 and HF-042 scoping apply)."""
    from agents.judge import CompletenessJudge

    names = []
    for line in str(CompletenessJudge._field_list(doc_type) or "").splitlines():
        match = _JUDGE_FIELD_LINE.match(line)
        if match and match.group(1) not in names:
            names.append(match.group(1))
    return names


def clean_flags(value: Any, allowed: Sequence[str]) -> list[str]:
    """Requested field names only, in reply order, once each; anything but a list of names is no flag."""
    if not isinstance(value, list):
        return []
    out: list[str] = []
    for name in value:
        if isinstance(name, str) and name in allowed and name not in out:
            out.append(name)
    return out


def _flag_judge(original: Callable[..., Any]) -> Callable[..., Any]:
    @functools.wraps(original)
    def judge(self: Any, doc_type: str, extracted: dict, doc_text: str) -> dict:
        collected = _FLAGGED.get()
        if collected is None or not _flagged_fields_on():
            return original(self, doc_type, extracted, doc_text)
        allowed = requested_judge_fields(doc_type)

        def through(call: Callable[..., Any], user_message: str, *args: Any, **kwargs: Any) -> Any:
            schema = kwargs.get("json_schema")
            if isinstance(schema, Mapping) and isinstance(schema.get("properties"), Mapping):
                schema = dict(schema)
                schema["properties"] = {**schema["properties"], "flagged_fields": {
                    "type": "array", "items": {"type": "string", "enum": list(allowed)},
                    "description": "Requested fields that are missing, wrong or unsupported; empty when none"}}
                schema["required"] = [*(schema.get("required") or []), "flagged_fields"]
                kwargs["json_schema"] = schema
            base = kwargs.get("system_prompt")
            if base is None:
                base = self.system_prompt()
            kwargs["system_prompt"] = base + "\n\n" + FLAGGED_FIELDS_RULE
            reply = call(user_message, *args, **kwargs)
            if isinstance(reply, Mapping) and not reply.get("_parse_error"):
                collected.append(clean_flags(reply.get("flagged_fields"), allowed))
            return reply

        return _with_model_call(self, through, lambda: original(self, doc_type, extracted, doc_text))

    return judge


def _install_flagged_fields(module: Any, original: Callable[..., Any]) -> Callable[..., Any]:
    """HF-061: the judge names the fields it doubts; the verdict carries the list.

    With ``confidence.judge_flagged_fields`` both verification calls gain a required
    ``flagged_fields`` property (an enum of the requested fields) and one instruction line. The
    node wrapper puts the order-preserving union of the parsed replies' lists on the verdict update
    and on the judged attempt. A reply that failed to parse contributes nothing; a skipped pass, a judge
    error or a transient error records nothing; and the verdict, score, findings and route are the vendored
    node's. No extra call.
    """
    judge_mod = importlib.import_module("agents.judge")
    for name in ("judge_completeness", "judge_extraction_correctness"):
        current = getattr(judge_mod.CompletenessJudge, name)
        if not _has_layer(current, "HF-061"):
            wrapped = _flag_judge(current)
            setattr(wrapped, _MARK, "HF-061")
            setattr(judge_mod.CompletenessJudge, name, wrapped)

    @functools.wraps(original)
    def judge_verify_node(state: Any) -> dict[str, Any]:
        collected: list[list[str]] = []
        token = _FLAGGED.set(collected)
        try:
            update = original(state)
        finally:
            _FLAGGED.reset(token)
        verdict = str((update or {}).get("judge_verdict") or "")
        if (not _flagged_fields_on() or verdict in ("", "skipped", "judge_error")
                or update.get("transient_error")):
            return update
        union: list[str] = []
        for flags in collected:
            union.extend(f for f in flags if f not in union)
        update = {**update, FLAGGED_FIELDS_STATE: union}
        history = update.get("extraction_attempt_history")
        if isinstance(history, list) and history:
            history = [dict(entry) for entry in history]
            history[-1][FLAGGED_FIELDS_STATE] = list(union)
            update["extraction_attempt_history"] = history
        return update

    return judge_verify_node

#: HF-062: the sorter's last reasoning in this thread (set by the sorter wrapper, read by the node
#: wrapper around the same call), and the latest reasoning per document for the reviewer handoff.
_SORTER_REASONING: contextvars.ContextVar[str | None] = contextvars.ContextVar("hf062_sorter_reasoning",
                                                                              default=None)
_REASONING_BY_DOC: "dict[str, str]" = {}
_REASONING_LOCK = threading.Lock()
_REASONING_KEEP = 4096


def remember_sorter_reasoning(doc_id: Any, reasoning: Any) -> None:
    """Keep a document's latest sorter reasoning (bounded; the oldest document is dropped first).

    A classification without reasoning forgets the earlier one, so a retry's answer is never handed
    to the reviewer with the reasoning of the attempt it replaced.
    """
    if doc_id is None:
        return
    with _REASONING_LOCK:
        _REASONING_BY_DOC.pop(str(doc_id), None)
        if not isinstance(reasoning, str) or not reasoning.strip():
            return
        _REASONING_BY_DOC[str(doc_id)] = reasoning
        while len(_REASONING_BY_DOC) > _REASONING_KEEP:
            _REASONING_BY_DOC.pop(next(iter(_REASONING_BY_DOC)))


def sorter_reasoning_for(doc_id: Any) -> str | None:
    """The latest sorter reasoning recorded for ``doc_id``, if any."""
    with _REASONING_LOCK:
        return _REASONING_BY_DOC.get(str(doc_id)) if doc_id is not None else None


def _reasoning_sorter(original: Callable[..., Any]) -> Callable[..., Any]:
    @functools.wraps(original)
    def classify_json(self: Any, doc_text: str, *args: Any, **kwargs: Any) -> dict:
        result = original(self, doc_text, *args, **kwargs)
        if isinstance(result, dict):
            _SORTER_REASONING.set(str(result.get("reasoning") or "") or None)
        return result

    return classify_json


def _reasoning_node(original: Callable[..., Any]) -> Callable[..., Any]:
    @functools.wraps(original)
    def node(state: Any, *args: Any, **kwargs: Any) -> Any:
        token = _SORTER_REASONING.set(None)
        try:
            out = original(state, *args, **kwargs)
            reasoning = _SORTER_REASONING.get()
        finally:
            _SORTER_REASONING.reset(token)
        if isinstance(out, dict) and out.get("doc_type") and isinstance(state, Mapping):
            remember_sorter_reasoning(state.get("doc_id"), reasoning)
        return out

    return node


def _install_sorter_reasoning_handoff(module: Any, original: Callable[..., Any]) -> Callable[..., Any]:
    """HF-062: the reviewer's sorter handoff carries the sorter's own reasoning.

    The vendored ``classify_node`` keeps the sorter's reasoning in state only below the high band
    (as ``escalation_reason``), and ``_decision_handoff`` never sends it. The sorter call is wrapped
    to note its reasoning, both classify nodes to record it by document, and ``_decision_handoff``
    to add ``sorter_reasoning`` (at most ``SORTER_REASONING_CHARS``). ``decision_backends.decide``
    sends only the keys a question set lists in ``handoff.fields``, so 3.0.0-3.4.0 requests are
    unchanged and only 3.5.0+ receives the reasoning. No extra call; routes are untouched.
    """
    sorter_mod = importlib.import_module("agents.sorter")
    current = sorter_mod.SorterAgent.classify_json
    if not _has_layer(current, "HF-062"):
        wrapped = _reasoning_sorter(current)
        setattr(wrapped, _MARK, "HF-062")
        sorter_mod.SorterAgent.classify_json = wrapped
    for name in ("classify_node", "retry_classify_node"):
        node = getattr(module, name)
        if not _has_layer(node, "HF-062"):
            wrapped = _reasoning_node(node)
            setattr(wrapped, _MARK, "HF-062")
            setattr(module, name, wrapped)

    @functools.wraps(original)
    def _decision_handoff(state: Any) -> dict:
        from mailroom_sandbox.decision_backends import SORTER_REASONING_CHARS

        handoff = original(state)
        reasoning = sorter_reasoning_for(state.get("doc_id")) if isinstance(state, Mapping) else None
        if isinstance(handoff, dict) and reasoning:
            handoff = {**handoff, "sorter_reasoning": reasoning.strip()[:SORTER_REASONING_CHARS]}
        return handoff

    return _decision_handoff


def _threshold_node(frame: Any) -> str | None:
    """The node asking for thresholds: the first caller that is not ``routing._thresholds_for``."""
    while frame is not None and frame.f_code.co_name == "_thresholds_for":
        frame = frame.f_back
    if frame is None:
        return None
    return _THRESHOLD_NODES.get((frame.f_globals.get("__name__"), frame.f_code.co_name))


def _install_node_thresholds(module: Any, original: Callable[..., Any]) -> Callable[..., Any]:
    """``get_confidence_thresholds``: answer each node with its own band when one is configured.

    One class ``high`` is the sorter's auto-accept bar, the reviewer's agree/override bar and the
    classification arbiter's default cutoff, and one ``low`` is both the sorter's and the
    extraction's floor, so calibrating one node moved the others. ``graph.routing`` and
    ``graph.build_graph`` bind the function at import, so they are rebound to the wrapper too.
    A caller not in ``_THRESHOLD_NODES`` gets the shared bands unchanged.
    """

    @functools.wraps(original)
    def get_confidence_thresholds(doc_type: str | None = None) -> dict:
        return node_thresholds(original(doc_type), _threshold_node(sys._getframe(1)))

    for name in ("graph.routing", "graph.build_graph"):
        bound = importlib.import_module(name)
        if getattr(bound, "get_confidence_thresholds", None) is not original:
            raise HotfixDrift(f"{name}.get_confidence_thresholds is not pipeline.config's")
        bound.get_confidence_thresholds = get_confidence_thresholds
    return get_confidence_thresholds


def full_source_accept_rule(routing: Any) -> Callable[[Mapping[str, Any], str], str | None]:
    """``arbiter``: an acceptance from a whole-source reading goes to the report, not to a person.

    The vendored ``after_arbiter`` parks ``accept_with_caveats`` while the extraction is still
    unsure (confidence under the class ``low`` band and no source-verified judge verdict). On a
    16k-excerpt route that park guards against an arbiter that never saw most of the document.
    Where the arbiter read all of it, its acceptance is the ruling the judge/arbiter lane exists
    for, so the document archives with its caveats on record (``arbiter_decision`` and
    ``arbiter_reasoning`` in the manifest and the matter report; ``arbiter_caveats`` on the
    sandbox item). The extraction confidence must still reach a floor
    (``confidence.arbiter_full_source_min_confidence``, else the class ``low`` band): below it,
    or with none recorded, the document parks as before. Lost chunks and an unadjudicated
    conflict still park. The judge verdict is not gated.
    """

    def decide(state: Mapping[str, Any], proposed: str) -> str | None:
        if proposed != "human_review" or state.get("transient_error"):
            return None
        if state.get("arbiter_decision") != "accept_with_caveats":
            return None
        return "compile_report" if full_source_accepts(routing, state) else None

    return decide


def _register_full_source_rule(module: Any) -> None:
    """(Re)register the HF-014 rule right after the HF-011 rules on ``arbiter``; idempotent.

    HF-011 keeps its rules first. This rule acts on a different proposal (``human_review``, not
    ``retry_extract``), so the order between them never changes a route; keeping it fixed avoids
    re-registering on every activation.
    """
    from graph import route_spec

    current = route_spec.route_rules("arbiter")
    position = sum(1 for rule in current if rule.name.startswith(JUDGE_EXHAUSTED_RULES))
    mine = next((rule for rule in current if rule.name == FULL_SOURCE_RULE), None)
    if (mine is not None and current.index(mine) == position
            and getattr(mine.decide, "_hf014_module", None) is module):
        return
    decide = full_source_accept_rule(module)
    decide._hf014_module = module  # type: ignore[attr-defined]
    if mine is not None:
        route_spec.remove_route_rule("arbiter", FULL_SOURCE_RULE)
        position = sum(1 for rule in route_spec.route_rules("arbiter")
                       if rule.name.startswith(JUDGE_EXHAUSTED_RULES))
    route_spec.add_route_rule("arbiter", route_spec.RouteRule(FULL_SOURCE_RULE, decide), position=position)


def arbiter_caveats(state: Mapping[str, Any]) -> dict[str, Any] | None:
    """The visible caveat marker of an archived ``accept_with_caveats`` document, else None.

    ``{"decision", "reasoning", "judge_verdict", "whole_source", "hf014"}``: ``whole_source`` is
    whether the arbiter read the whole document (HF-014's condition) and ``hf014`` whether the
    vendored ``after_arbiter`` would have parked it (extraction still unsure), so HF-014 alone
    archived it. Every caveat-accepted archive gets the marker, whichever route archived it, so
    reports, the floor digest and the gate can count and separate them from clean archives.
    """
    if state.get("stage") != "archived" or state.get("arbiter_decision") != "accept_with_caveats":
        return None
    try:
        routing = importlib.import_module("graph.routing")
        whole = arbiter_read_whole_source(routing, state)
        unsure = bool(routing._extraction_still_unsure(state)) and confidence_floor_met(routing, state)
    except Exception:  # noqa: BLE001 — the marker never fails a record
        whole, unsure = False, False
    return {"decision": "accept_with_caveats",
            "reasoning": str(state.get("arbiter_reasoning") or "")[:500] or None,
            "judge_verdict": state.get("judge_verdict"),
            "whole_source": whole, "hf014": whole and unsure}


def _install_full_source_accept(module: Any, original: Callable[..., Any]) -> Callable[..., Any]:
    """Register the HF-014 route rule; the router itself is unchanged (see HF-011)."""
    _register_full_source_rule(module)

    @functools.wraps(original)
    def after_arbiter(state: dict) -> Any:
        return original(state)

    return after_arbiter


def retry_closed(routing: Any, state: Mapping[str, Any]) -> bool:
    """HF-015: on a full-source route, whether the arbiter has no re-extraction left to order.

    Closed when HF-011's last judge pass is spent (a retry could not be judged again), or when
    ``arbiter_retry_count`` has reached ``arbiter_retry_max`` (``after_arbiter`` would refuse it).
    """
    if not _full_source_route(routing, state):
        return False
    thresholds = routing._thresholds_for(state)
    if thresholds.get("judge_exhausted_to_arbiter") is True and _judge_passes_spent(routing, state):
        return True
    raw = thresholds.get("arbiter_retry_max")
    retry_max = int(raw) if raw is not None else 2
    return int(state.get("arbiter_retry_count") or 0) >= retry_max


def _arbiter_node_state() -> Mapping[str, Any] | None:
    """The graph state of the ``arbiter_node`` call that invoked the wrapped ``arbitrate``, else None."""
    frame = inspect.currentframe()
    try:
        caller = frame.f_back.f_back if frame and frame.f_back else None
        if caller is None or caller.f_code.co_name != "arbiter_node":
            return None
        state = caller.f_locals.get("state")
        return state if isinstance(state, Mapping) else None
    finally:
        del frame


def _without_retry(schema: Any) -> Any:
    """``schema`` with ``retry_extraction`` dropped from its ``decision`` enum (a copy)."""
    if not isinstance(schema, Mapping):
        return schema
    out = copy.deepcopy(dict(schema))
    decision = (out.get("properties") or {}).get("decision")
    if isinstance(decision, dict) and isinstance(decision.get("enum"), list):
        decision["enum"] = [d for d in decision["enum"] if d != "retry_extraction"]
    return out


def _install_final_ruling(_module: Any, original: Callable[..., Any]) -> Callable[..., Any]:
    """With no re-extraction budget left, the arbiter is asked for a final ruling.

    The vendored arbiter is always offered ``retry_extraction``; HF-011 and ``after_arbiter``
    then turn a retry they cannot grant into a park, under the arbiter's "ordered re-extraction"
    reason. On a full-source route this request drops ``retry_extraction`` from the decision
    enum and says why, so the model chooses between accepting with caveats and a person. An
    answer that still names a retry (a provider that does not enforce the schema) becomes
    ``human_review`` with its own reason. Every other call, and every Modal/vLLM or local call,
    is the vendored request.
    """

    @functools.wraps(original)
    def arbitrate(self: Any, *args: Any, **kwargs: Any) -> dict:
        state = _arbiter_node_state()
        try:
            routing = importlib.import_module("graph.routing")
        except Exception:  # noqa: BLE001 — optional (pipeline extra)
            routing = None
        if state is None or routing is None or not retry_closed(routing, state):
            return original(self, *args, **kwargs)
        had_own = "_call_structured" in vars(self)
        own = vars(self).get("_call_structured")
        call = self._call_structured

        def final_call(user_message: str, schema: Any = None, *a: Any, **k: Any) -> dict:
            return call(f"{user_message}\n\n{RETRY_CLOSED_NOTE}", _without_retry(schema), *a, **k)

        self._call_structured = final_call
        try:
            result = original(self, *args, **kwargs)
        finally:
            if had_own:
                self._call_structured = own
            else:
                del self._call_structured
        if isinstance(result, dict) and result.get("decision") == "retry_extraction":
            result = {**result, "decision": "human_review",
                      "reasoning": "arbiter asked for a re-extraction with no budget left; escalated "
                                   f"({str(result.get('reasoning') or '')[:200]})"}
        return result

    return arbitrate


def _install_governor(_module: Any, original: Callable[..., Any]) -> Callable[..., Any]:
    """The loop governor sees every conditional route's final answer (HF-018, phase 2).

    ``decide_route`` is where the base router and every registered rule (HF-011, HF-014) have
    already spoken; the governor may swap a round for a stop outcome. Off (no ``job.governor``) or
    outside a document scope, ``governor.govern`` returns the answer unchanged.
    """
    from mailroom_sandbox import governor

    @functools.wraps(original)
    def decide_route(spec: Any, state: Any) -> str:
        dest = original(spec, state)
        return governor.govern(spec.node, state, dest, tuple(spec.destinations))

    return decide_route


def _install_duplicate_link(module: Any, original: Callable[..., Any]) -> Callable[..., Any]:
    """L4 (HF-019, phase 2): a re-ingested or near-identical document is linked, not sent to the Boss.

    Upstream compares every extraction with the matter's archived records of the same class, so a
    second copy of an archived document (or one a few words off) reads as a field conflict and
    spends a boss entry. With ``job.governor`` and ``link_duplicates`` on, a conflict whose every
    compared row is a duplicate (same ``file_sha256``, or shingle Jaccard at the threshold) is
    recorded as ``duplicate_of`` and reported as no conflict. Any other conflict is unchanged, and
    a failure here keeps the original answer.
    """
    from mailroom_sandbox import governor
    from mailroom_sandbox.job import call_guard

    @functools.wraps(original)
    def _detect_conflict(state: dict, extracted_data: dict | None) -> tuple[bool, list[str]]:
        found, details = original(state, extracted_data)
        spec = governor.active()
        if spec is None or not spec.link_duplicates:
            return found, details
        try:
            matter = state.get("matter_id")
            if found and matter:
                from storage.catalog import get_matter_documents

                dup = governor.duplicate_of(state, module._run_coro(lambda: get_matter_documents(matter)),
                                            extracted_data)
                if dup is not None:
                    scope = call_guard.scope()
                    if scope is not None:
                        scope["duplicate_of"] = dup
                    found, details = False, []
        except Exception as exc:  # noqa: BLE001 — linking is best-effort; the conflict stands
            _log.warning("HF-019 duplicate check failed: %s", exc)
        governor.note_seen(state.get("matter_id"), state.get("doc_id"), str(state.get("doc_text") or ""))
        return found, details

    return _detect_conflict


#: The sentence the vendored handoff uses to tell a specialist to follow the sorter.
_HANDOFF_FOLLOW = ("Extract this document's fields accordingly, ensuring every expected item of "
                   "this document class is captured.")
#: Replaces that sentence. The sorter line stays, as unverified context the specialist may correct.
_HANDOFF_CORRECTION = (
    "The sorter classification above is unverified. If this document is not that doc_type, do not "
    "extract it: set confidence to 0, leave this class's fields null, and set reasoning to "
    "\"specialist_handoff_refusal\". A confidence of 0 without that reasoning means no fields were "
    "found, and it is not a refusal. If the subclass, type token, or clause family disagrees with "
    "the document, extract the document's own values and do not copy the sorter's label."
)
#: The contract inventory still says the CUAD family matches the sorter. The check replaces that clause.
_FAMILY_FOLLOW = "matching the sorter subtype."
_FAMILY_CHECK = "read from the document; do not copy the sorter subtype when it disagrees."
#: On ``extraction_guardrail`` when a specialist answers 0. Routing reads it and does not call again.
HANDOFF_REFUSAL = "specialist_handoff_refusal"
_HANDOFF_RULE = "hf028_specialist_handoff_refusal"
# Type tokens a specialist left empty. Enrichment must not fill these from the sorter subclass.
_TYPE_FIELDS = ("record_type", "communication_type", "claim_type", "cuad_family")


def _explicit_zero(value: Any) -> bool:
    """True for a numeric 0 the specialist stated. ``False`` and ``None`` are not that number."""
    return isinstance(value, (int, float)) and not isinstance(value, bool) and value == 0


def _reasoning_has_refusal(reasoning: Any) -> bool:
    """True when the specialist named the handoff refusal in ``reasoning``."""
    if isinstance(reasoning, str):
        return HANDOFF_REFUSAL in reasoning
    if isinstance(reasoning, Mapping):
        return any(_reasoning_has_refusal(value) for value in reasoning.values())
    if isinstance(reasoning, (list, tuple)):
        return any(_reasoning_has_refusal(value) for value in reasoning)
    return False


def _mark_handoff_refusal(out: Any) -> Any:
    """Mark an explicit wrong-class refusal. A confidence of 0 with no such mark is unchanged.

    Production prompts use 0 for "no fields found". That answer keeps the retry and the judge.
    A parse exception and a missing specialist also store 0, and they keep their own route.
    Only a specialist that set ``reasoning`` to the refusal token is not called again.
    """
    if not isinstance(out, dict) or out.get("transient_error") or not _explicit_zero(out.get("extraction_confidence")):
        return out
    data = out.get("extracted_data")
    if not isinstance(data, dict) or data.get("_parse_error") or data.get("_exception") or data.get("_unsupported"):
        return out
    if not _reasoning_has_refusal(data.get("reasoning")):
        return out
    issues = [str(item) for item in (out.get("extraction_guardrail") or [])]
    if HANDOFF_REFUSAL not in issues:
        issues.append(HANDOFF_REFUSAL)
    note = "specialist refused the sorter handoff (confidence 0) and is not called again"
    reason = str(out.get("escalation_reason") or "")
    if note not in reason:
        reason = f"{reason}; {note}" if reason else note
    return {**out, "extraction_guardrail": issues, "escalation_reason": reason}


def _register_handoff_refusal_rules() -> None:
    """An explicit handoff refusal goes to a person, not back to the same specialist.

    Registered first. It returns a destination only for that refusal, so every other proposed
    route, including HF-011 and HF-014, is unchanged. Idempotent: a rule already first on its
    node is left there.
    """
    from graph import route_spec

    def decide(state: Mapping[str, Any], proposed: str) -> str | None:
        if proposed != "retry_extract" or state.get("transient_error"):
            return None
        issues = state.get("extraction_guardrail") or ()
        return "human_review" if HANDOFF_REFUSAL in issues else None

    for node in ("extract", "retry_extract"):
        current = route_spec.route_rules(node)
        mine = next((rule for rule in current if rule.name == _HANDOFF_RULE), None)
        if mine is not None and current and current[0] is mine:
            continue
        if mine is not None:
            route_spec.remove_route_rule(node, _HANDOFF_RULE)
        route_spec.add_route_rule(node, route_spec.RouteRule(_HANDOFF_RULE, decide), position="first")


def _wrap_handoff(module: Any) -> None:
    """The sorter line stays. The instruction to follow it becomes an instruction to check it."""
    current = module._build_handoff_context
    if getattr(current, "_hf021_handoff", None):
        return

    @functools.wraps(current)
    def _build_handoff_context(state: Any) -> Any:
        context = current(state)
        if not isinstance(context, str):
            return context
        if _HANDOFF_FOLLOW in context:
            context = context.replace(_HANDOFF_FOLLOW, _HANDOFF_CORRECTION, 1)
        elif _HANDOFF_CORRECTION not in context:
            context = f"{context} {_HANDOFF_CORRECTION}"
        if _FAMILY_FOLLOW in context:
            context = context.replace(_FAMILY_FOLLOW, _FAMILY_CHECK, 1)
        return context

    _build_handoff_context._hf021_handoff = True  # type: ignore[attr-defined]
    module._build_handoff_context = _build_handoff_context


def _gold_subclass_derivation() -> bool:
    """True when an isolated specialist run asked derived fields to copy the labeled subclass.

    ``job.specialist_subclass: gold`` is that request. A pipeline run and a saved sorter pass
    are not: their subclass is the sorter's, and an empty type field must not copy it.
    """
    try:
        from mailroom_sandbox.runtime import specialist_subclass_source
    except Exception:  # noqa: BLE001 — enrichment must not fail closed on an import
        return False
    return specialist_subclass_source()[0] == "gold"


def _wrap_refusal_enrich() -> None:
    """A type field the specialist left empty does not gain the sorter subclass.

    HF-001 still fills a null corporate ``record_type`` underneath this wrapper. This layer
    removes that fill, and the same fill for ``communication_type``, ``claim_type`` and
    ``cuad_family``, whenever the specialist did not set the field, at every confidence.
    An isolated run with ``specialist_subclass: gold`` keeps the fill: that setting asks
    derived fields to copy the labeled subclass. An explicit refusal still drops them.
    A value the specialist set keeps enrichment's canonical form (a ``pde`` claim line stays
    ``health``). ``cms_source_table`` stays derived, except on an explicit refusal, where an
    empty one is dropped too.
    """
    from langchain_agents import doc_inventories

    current = doc_inventories.enrich_extraction
    if getattr(current, "_hf021_enrich", None):
        return

    @functools.wraps(current)
    def enrich_extraction(extracted: dict | None = None, *, doc_type: str | None = None,
                          extract_class: str | None = None, subtype: str | None = None) -> dict:
        incoming = dict(extracted or {})
        out = current(extracted, doc_type=doc_type, extract_class=extract_class, subtype=subtype)
        refused = (_reasoning_has_refusal(incoming.get("reasoning"))
                   and _explicit_zero(incoming.get("confidence")))
        if _gold_subclass_derivation() and not refused:
            return out
        keys = _TYPE_FIELDS
        if refused:
            keys = (*keys, "cms_source_table")
        for key in keys:
            if not incoming.get(key):
                out.pop(key, None)
        return out

    # HF-001's mark stays on the function tests and the lock identity read.
    mark = getattr(current, "_sandbox_hotfix", None)
    if mark is not None:
        enrich_extraction._sandbox_hotfix = mark  # type: ignore[attr-defined]
    enrich_extraction._hf021_enrich = True  # type: ignore[attr-defined]
    doc_inventories.enrich_extraction = enrich_extraction


def _wrap_retry_extract(module: Any) -> None:
    current = module.retry_extract_node
    if getattr(current, "_hf021_retry", None):
        return

    @functools.wraps(current)
    def retry_extract_node(state: Any) -> Any:
        return _mark_handoff_refusal(current(state))

    retry_extract_node._hf021_retry = True  # type: ignore[attr-defined]
    # wraps copies the inner function's mark. This layer is not that hotfix, and leaving the
    # copy makes a re-apply count HF-027 twice after the node under it is put back.
    retry_extract_node.__dict__.pop("_sandbox_hotfix", None)
    module.retry_extract_node = retry_extract_node


def _install_specialist_handoff(module: Any, original: Callable[..., Any]) -> Callable[..., Any]:
    """HF-028: a specialist checks the sorter handoff and is not called again after a refusal."""
    _wrap_handoff(module)
    _wrap_retry_extract(module)
    _wrap_refusal_enrich()
    _register_handoff_refusal_rules()

    @functools.wraps(original)
    def extract_node(state: Any) -> Any:
        return _mark_handoff_refusal(original(state))

    return extract_node


def _refresh_specialist_handoff(module: Any) -> None:
    _wrap_handoff(module)
    _wrap_retry_extract(module)
    _wrap_refusal_enrich()
    _register_handoff_refusal_rules()

def _judge_model_name() -> str:
    """The model the vendored judge agent is routed to (its ``get_llm`` answer), or ``""``."""
    try:
        return str(importlib.import_module("agents.base").get_llm("judge")[1] or "")
    except Exception:  # noqa: BLE001 — the record never fails a document
        return ""


def _install_judge_node(module: Any, original: Callable[..., Any]) -> Callable[..., Any]:
    """HF-025: with a ``judge:`` section, record each judge pass and the extraction it first saw.

    Verify mode runs the vendored node unchanged and then records its verdict; a skipped pass
    or a transient error (the node is re-run) records nothing. Without the section the node is
    the vendored one.
    """

    @functools.wraps(original)
    def judge_verify_node(state: Any) -> dict[str, Any]:
        from mailroom_sandbox import correcting_judge, judge_record

        cfg = correcting_judge.active()
        if not cfg:
            return original(state)
        if state.get("conflict_detected"):
            judge_record.note_conflict()
        if cfg.get("mode") == "correct" and (module.judge_should_run(state)
                                             or correcting_judge.retry_owed(state)):
            return _correcting_judge_pass(module, state)
        update = original(state)
        verdict = str((update or {}).get("judge_verdict") or "")
        if not verdict or verdict == "skipped" or update.get("transient_error"):
            return update
        judge_record.note_before(module._clean_fields_for_judge(state.get("extracted_data")))
        score = update.get("judge_score")
        judge_record.note_ruling({
            "pass": int(update.get("judge_pass_count") or int(state.get("judge_pass_count") or 0) + 1),
            "mode": "verify",
            "ruling": verdict,
            "score": None if score is None else float(score),
            "reason": " ".join(str(f) for f in update.get("judge_findings") or ()) or str(
                update.get("escalation_reason") or ""),
            "fixes": [],
            "retry_fields": [],
            "wrong_fields": [],
            "model": _judge_model_name(),
        })
        return update

    return judge_verify_node


#: How a correcting ruling reads to the vendored routers (after_judge, the arbiter, the gate).
_RULING_VERDICT = {"accept": "complete", "retry_fields": "partial", "human_review": "incomplete"}


def _correcting_judge_pass(module: Any, state: Any) -> dict[str, Any]:
    """HF-025, ``mode: correct``: one ruling replaces the vendored completeness and accuracy calls.

    An accept or a retry writes its verified fixes into ``extracted_data`` (the judge read the whole
    document, so an accept's verdict is source-verified) and re-runs the matter conflict check on
    the fixed extraction; a retry reads as ``partial`` and a person as ``incomplete``. A transient provider error is re-run like the vendored node's; a reply that
    does not parse after one re-ask, or any other failure, is ``judge_error`` and goes to review.
    """
    from llm.retry import is_transient_error

    from mailroom_sandbox import correcting_judge, judge_record
    from mailroom_sandbox.judge_fixes import apply_fixes

    pass_no = int(state.get("judge_pass_count") or 0) + 1
    judge_record.note_before(module._clean_fields_for_judge(state.get("extracted_data")))
    try:
        entry = correcting_judge.rule(state, pass_no=pass_no)
    except Exception as exc:  # noqa: BLE001 — every failure is a transient re-run or a person
        if is_transient_error(exc):
            transient = int(state.get("transient_retries_judge_verify") or 0) + 1
            return {"transient_error": True, "transient_retries_judge_verify": transient,
                    "error_message": f"transient provider error: {str(exc)[:200]}"}
        cause = "judge_parse_error" if isinstance(exc, JudgeParseError) else type(exc).__name__
        judge_record.note_ruling({"pass": pass_no, "mode": "correct", "ruling": "human_review", "score": None,
                                  "reason": cause, "fixes": [], "retry_fields": [], "wrong_fields": [],
                                  "model": correcting_judge.judge_model(correcting_judge._doc_class(state))})
        return {"judge_verdict": "judge_error", "transient_error": False,
                "escalation_reason": f"correcting judge failed ({cause}) — routing to human review"}
    judge_record.note_ruling(entry)
    verdict = _RULING_VERDICT[entry["ruling"]]
    score, findings = entry["score"], [entry["reason"]] if entry["reason"] else []
    update: dict[str, Any] = {"judge_verdict": verdict, "judge_score": score, "judge_findings": findings,
                              "judge_source_verified": verdict == "complete", "judge_pass_count": pass_no,
                              "transient_error": False}
    if entry["ruling"] in correcting_judge.APPLIES_FIXES:
        fixes = [check for check in entry["fixes"] if check["verified"]]
        if fixes:
            fixed = apply_fixes(state.get("extracted_data") or {}, fixes)
            update["extracted_data"] = fixed
            judge_record.note_corrected()
            # The vendored conflict check ran on the extraction before the fixes: run it again on
            # the fixed one, so a fixed value that contradicts the matter's archive is never archived
            # unadjudicated (after_judge parks it for a person).
            if not state.get("conflict_detected"):
                conflict, details = module._detect_conflict({**dict(state), "extracted_data": fixed}, fixed)
                if conflict:
                    update["conflict_detected"], update["conflict_details"] = True, list(details or [])
                    judge_record.note_conflict()
    history = module.attempt_history.record_verdict(state, verdict=verdict, score=score, findings=findings,
                                                    source_verified=verdict == "complete")
    if history is not None:
        update[module.attempt_history.HISTORY_KEY] = history
    return update


def _install_arbiter_passthrough(_module: Any, original: Callable[..., Any]) -> Callable[..., Any]:
    """HF-026: in ``judge: mode: correct`` the judge's ruling is final; the arbiter makes no call.

    The ruling the judge just recorded is mapped onto the arbiter's state keys, so the vendored
    ``after_arbiter`` routes it: a retry ruling becomes ``retry_extraction`` with the named fields,
    an accept ``accept_with_caveats``, anything else (or no ruling) a person with the judge's
    reason. Verify mode, and no judge section, run the vendored arbiter.
    """

    @functools.wraps(original)
    def arbiter_node(state: Any) -> dict[str, Any]:
        from mailroom_sandbox import correcting_judge

        if not correcting_judge.correcting():
            return original(state)
        last = correcting_judge.last_ruling() or {}
        reason = str(last.get("reason") or "no correcting-judge ruling recorded")
        update: dict[str, Any] = {"arbiter_reasoning": reason, "arbiter_handoff": reason, "transient_error": False}
        if last.get("ruling") == "retry_fields" and last.get("retry_fields"):
            fields = list(last["retry_fields"])
            return {**update, "arbiter_decision": "retry_extraction", "arbiter_fields_to_fix": fields,
                    "arbiter_retry_count": int(state.get("arbiter_retry_count") or 0) + 1,
                    "escalation_reason": f"judge ordered re-extraction of {', '.join(fields)}: {reason[:300]}"}
        if last.get("ruling") == "accept":
            return {**update, "arbiter_decision": "accept_with_caveats",
                    "escalation_reason": f"judge accepted: {reason[:400]}"}
        return {**update, "arbiter_decision": "human_review",
                "escalation_reason": f"judge sent the document to human review: {reason[:400]}"}

    return arbiter_node


#: The HF-027 route rule on ``retry_extract``.
JUDGE_RETRY_RULE = "HF-027:judge_retry_rejudges"
#: The fields the judge-ordered re-extraction now running replaces (None: not a field-only retry).
_FIELD_RETRY: contextvars.ContextVar[tuple[dict, frozenset[str]] | None] = contextvars.ContextVar(
    "sandbox_field_retry", default=None)


def _judge_retry_rule(state: Mapping[str, Any], proposed: str) -> str | None:
    """``retry_extract``: a judge-ordered re-read gets its second ruling, or a person.

    Only a transient self-loop and a matter conflict for the Boss keep the router's answer. Any
    other proposal (archive, review, the band gate's ``judge_verify``, a further retry) becomes the
    judge's second, final ruling when the re-read can be reviewed, and a person when it cannot (the
    vendored ``_judge_can_review`` limits: empty, a guardrail failure, a lost chunk; plus a
    specialist failure, an unsupported or schema-invalid extraction). So a failed re-read is never
    archived, never ruled on again and never retried past the one field retry.
    """
    from graph import routing

    from mailroom_sandbox import correcting_judge

    if proposed == "boss_escalation" or state.get("transient_error"):
        return None
    if not correcting_judge.retry_owed(state):
        return None
    extracted = state.get("extracted_data")
    if (not isinstance(extracted, Mapping) or extracted.get("_parse_error") or not routing._judge_can_review(state)
            or routing._extraction_is_unsupported(state)
            or routing.validate_extraction(state.get("doc_type"), extracted).get("schema_valid") is False):
        return "human_review"
    return "judge_verify"


def _register_judge_retry_rule(_module: Any) -> None:
    """(Re)register the HF-027 route rule last on ``retry_extract``; idempotent."""
    from graph import route_spec

    if any(rule.name == JUDGE_RETRY_RULE for rule in route_spec.route_rules("retry_extract")):
        return
    route_spec.add_route_rule("retry_extract", route_spec.RouteRule(JUDGE_RETRY_RULE, _judge_retry_rule))


def _has_layer(fn: Any, fix_id: str) -> bool:
    """Whether a wrapper ``fix_id`` installed is anywhere in ``fn``'s ``__wrapped__`` chain.

    Each layer's own mark is read (``functools.wraps`` copies the one below it, and
    :func:`apply_hotfixes` then overwrites it), so a layer under another hotfix's still counts.
    """
    seen = 0
    while fn is not None and seen < 64:
        if getattr(fn, "__dict__", {}).get(_MARK) == fix_id:
            return True
        fn, seen = getattr(fn, "__wrapped__", None), seen + 1
    return False


def _carried_drops(result: Any, previous: Mapping[str, Any], names: frozenset[str]) -> Any:
    """A field-only retry's result with the previous extraction's drop record for the fields it carries."""
    record = previous.get("_evidence_dropped")
    if not isinstance(result, Mapping) or not isinstance(record, Mapping):
        return result
    carried = {f: v for f, v in record.items() if f not in names}
    if not carried:
        return result
    fresh = result.get("_evidence_dropped")
    return {**result, "_evidence_dropped": {**carried, **(fresh if isinstance(fresh, Mapping) else {})}}


def _install_evidence_check(_module: Any, original: Callable[..., Any]) -> Callable[..., Any]:
    """HF-029: with ``job.evidence_check``, a one-call read's unquotable list items are dropped.

    ``_enrich_contract_result`` is the call right after the specialist's in both ``extract_node``
    and ``retry_extract_node``, so the filtered extraction is what the guard, the conflict check,
    the attempt history and the judge see. Installed after HF-027, this layer runs first: on a
    judge-ordered field-only retry it filters the fresh fields, and the fields HF-027 carries over
    from the previous (already filtered) extraction count for the emptiness rule and keep their
    part of its ``_evidence_dropped`` record. A read that was also given page images
    (``state["doc_pages"]``) is left alone and marked ``_evidence_skipped: "pages"``: a clause read
    from an image has no quote in ``doc_text``.
    """
    from langchain_agents import specialist_agents

    from mailroom_sandbox import evidence_check

    # The check is only meaningful while the vendored test still has the shape it was written for.
    if not evidence_check.fields():
        raise HotfixDrift("the vendored evidence fields no longer include cuad_clauses or claim_checklist")
    if getattr(specialist_agents, "_MIN_SPAN_CHARS", None) != 12:
        raise HotfixDrift("the vendored _MIN_SPAN_CHARS is no longer 12")

    @functools.wraps(original)
    def _enrich_contract_result(result: Any, state: Any) -> Any:
        if evidence_check.active() and isinstance(state, Mapping) and state.get("doc_pages"):
            if isinstance(result, Mapping) and "_n_chunks" not in result and not result.get("_parse_error"):
                result = {**result, "_evidence_skipped": "pages"}
        elif evidence_check.active():
            pending = _FIELD_RETRY.get()
            keeps = None
            if pending is not None:
                previous, names = pending
                keeps = {k: v for k, v in previous.items() if k not in names and not str(k).startswith("_")}
            doc_text = state.get("doc_text") if isinstance(state, Mapping) else None
            try:
                result = evidence_check.filter_one_read(result, doc_text, keeps=keeps)
                if pending is not None:
                    result = _carried_drops(result, pending[0], pending[1])
            except Exception:  # noqa: BLE001 - an opt-in filter must never turn a good read into a parse error
                _log.warning("HF-029 evidence check failed; the extraction passes through unfiltered", exc_info=True)
        return original(result, state)

    return _enrich_contract_result


def _install_field_retry(module: Any, original: Callable[..., Any]) -> Callable[..., Any]:
    """HF-027: a judge-ordered re-extraction asks only for the named fields and replaces only them.

    The specialist is sent the chosen schema restricted to the named fields (``fields_only``); its
    answer is merged into the previous extraction before the vendored guard, conflict check and
    attempt history see it (through ``_enrich_contract_result``, the call right after the
    specialist's), so every other field keeps its value. Any other retry is the vendored node.
    """
    from mailroom_sandbox import subclass_extraction as sx

    enrich = module._enrich_contract_result
    # Checked down the chain: HF-029 wraps this layer, so a re-install of the node (after a reload
    # or a test put the vendored node back) must not wrap the merge a second time.
    if not _has_layer(enrich, "HF-027"):
        @functools.wraps(enrich)
        def _enrich_contract_result(result: Any, state: Any) -> Any:
            pending = _FIELD_RETRY.get()
            if pending is not None and isinstance(result, Mapping):
                previous, names = pending
                fresh = {k: v for k, v in result.items() if k in names or k in sx._KEEP_META or str(k).startswith("_")}
                result = {**{k: v for k, v in previous.items() if not str(k).startswith("_")}, **fresh}
            return enrich(result, state)

        setattr(_enrich_contract_result, _MARK, "HF-027")
        module._enrich_contract_result = _enrich_contract_result
    _register_judge_retry_rule(module)

    @functools.wraps(original)
    def retry_extract_node(state: Any) -> dict[str, Any]:
        from mailroom_sandbox import correcting_judge

        last = correcting_judge.last_ruling() if correcting_judge.correcting() else None
        if not last or last.get("ruling") != "retry_fields" or not last.get("retry_fields"):
            return original(state)
        names = frozenset(str(n) for n in last["retry_fields"])
        token = _FIELD_RETRY.set((dict(state.get("extracted_data") or {}), names))
        try:
            with sx.fields_only(names):
                return original(state)
        finally:
            _FIELD_RETRY.reset(token)

    return retry_extract_node


def _install_merger_reads(_module: Any, original: Callable[..., Any]) -> Callable[..., Any]:
    """HF-030 (job.merger): the merger specialist's one-call read is followed by section-only reads.

    Wraps ``MergerAgreementSpecialist.extract`` (inherited from ``_SpecialistBase``; set on the merger
    class only). ``merger_extract.extract`` runs the vendored read, then the MAUD question-group reads,
    the gap retry or the dropped-field call that ``job.merger`` switches on, from located sections only.
    The signature matches the vendored one, so the graph's ``handoff_context`` probe still raises its
    ``TypeError`` before any call. Off, a multi-window read (never calls ``extract``), a field-only
    retry and a parse error pass through.
    """
    from mailroom_sandbox import merger_extract

    merger_extract.register_merger_judge_rule()

    @functools.wraps(original)
    def extract(self, doc_text: str, pages: list[str] | None = None) -> dict:
        return merger_extract.extract(self, original, doc_text, pages)

    return extract


def _register_merger_judge_rule(_module: Any) -> None:
    from mailroom_sandbox import merger_extract

    merger_extract.register_merger_judge_rule()


def _head_cut(reader: Any, text: Any, head: int, tail: int) -> Any:
    """``job.long_document_head``: the head (and tail) of an API reader's long ``text``; else ``text``."""
    from mailroom_sandbox import merger_reads

    name = str(getattr(reader, "agent_name", "") or "")
    if (not merger_reads.head_active() or not isinstance(text, str) or len(text) <= merger_reads.HEAD_THRESHOLD
            or not name or not _api_route(name)):
        return text
    cut = merger_reads.head_text(text, head, tail)
    merger_reads.record_head_read(name, len(cut), len(text))
    return cut


def _install_sorter_head(_module: Any, original: Callable[..., Any]) -> Callable[..., Any]:
    """HF-032 (job.long_document_head): an API sorter reads a long document's head and tail only.

    Over ``merger_reads.HEAD_THRESHOLD`` characters, the sorter is sent the first ``SORTER_HEAD`` and
    the last ``SORTER_TAIL`` characters with an omission marker, in one window, before the vendored
    method composes its prior or slides windows. HF-010 still refuses every read this does not cover.
    """
    from mailroom_sandbox import merger_reads

    @functools.wraps(original)
    def classify_json(self: Any, doc_text: str, *args: Any, **kwargs: Any) -> dict:
        cut = _head_cut(self, doc_text, merger_reads.SORTER_HEAD, merger_reads.SORTER_TAIL)
        return original(self, cut, *args, **kwargs)

    return classify_json


def _install_intake_head(_module: Any, original: Callable[..., Any]) -> Callable[..., Any]:
    """HF-033 (job.long_document_head): an API intake reads a long document's first ``INTAKE_HEAD`` only.

    Installed over HF-003 on the same method, so it runs first. A head read never replaces the
    document: its cleaned text is dropped (``clean_refused: "head_read"``), and only the triage
    prior and the section counts are kept.
    """
    from mailroom_sandbox import merger_reads

    @functools.wraps(original)
    def intake_run(self: Any, doc_text: str, filename: str | None = None) -> dict:
        cut = _head_cut(self, doc_text, merger_reads.INTAKE_HEAD, 0)
        prep = original(self, cut, filename)
        if cut is not doc_text and isinstance(prep, dict):
            for key in ("cleaned", "clean_stats"):
                prep.pop(key, None)
            prep["changed"] = False
            prep["clean_refused"] = "head_read"
        return prep

    return intake_run


#: Model ids whose structured outputs Anthropic validates (OpenRouter passes the schema through, HF-063).
ANTHROPIC_MODEL_PREFIXES = ("anthropic/",)
#: Keywords Anthropic's structured outputs reject; HF-063 states them in the description and checks them.
ANTHROPIC_UNSUPPORTED_KEYWORDS = ("minimum", "maximum", "exclusiveMinimum", "exclusiveMaximum", "multipleOf",
                                  "minLength", "maxLength")


def _is_anthropic_model(model: Any) -> bool:
    return isinstance(model, str) and model.startswith(ANTHROPIC_MODEL_PREFIXES)


def anthropic_schema(schema: Any) -> tuple[Any, dict[tuple[str, ...], dict[str, Any]]]:
    """``schema`` in the subset Anthropic's structured outputs accept, plus the constraints it dropped.

    A ``type`` list (``["string", "null"]``) becomes an ``anyOf`` of single types; an ``enum``
    goes on the branch its values belong to, and ``null`` gets its own branch, so a nullable enum
    keeps its meaning. Numeric and string-length constraints are removed, written into the
    description (as Anthropic's SDK does) and returned by property path for a client-side check.
    The input is not modified.
    """
    dropped: dict[tuple[str, ...], dict[str, Any]] = {}

    def walk(node: Any, path: tuple[str, ...]) -> Any:
        if isinstance(node, list):
            return [walk(item, path) for item in node]
        if not isinstance(node, dict):
            return node
        # Only a property's own schema keeps a plain path; anything under items, anyOf or $defs is marked.
        out = {k: walk(v, path + (f"~{k}",)) for k, v in node.items() if k != "properties"}
        if isinstance(node.get("properties"), dict):
            out["properties"] = {name: walk(sub, path + (name,)) for name, sub in node["properties"].items()}
        limits = {k: out.pop(k) for k in ANTHROPIC_UNSUPPORTED_KEYWORDS if k in out}
        if limits:
            dropped[path] = limits
            note = ", ".join(f"{k} {v}" for k, v in limits.items())
            out["description"] = (f"{out['description']} " if out.get("description") else "") + f"({note})"
        types = out.get("type")
        if isinstance(types, list):
            shared = {k: v for k, v in out.items() if k not in {"type", "enum"}}
            enum = out.get("enum")
            branches = []
            for kind in types:
                branch: dict[str, Any] = {"type": kind}
                if enum is not None and kind != "null":
                    branch["enum"] = [v for v in enum if v is not None]
                branches.append(branch)
            out = {**shared, "anyOf": branches}
        return out

    return walk(copy.deepcopy(schema), ()), dropped


def anthropic_limit_violations(result: Any, dropped: Mapping[tuple[str, ...], Mapping[str, Any]]) -> list[str]:
    """Top-level reply values outside the constraints :func:`anthropic_schema` removed."""
    problems: list[str] = []
    if not isinstance(result, Mapping):
        return problems
    for path, limits in dropped.items():
        if len(path) != 1 or path[0] not in result:
            continue
        value = result[path[0]]
        if value is None:
            continue
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            if "minimum" in limits and value < limits["minimum"] or "maximum" in limits and value > limits["maximum"]:
                problems.append(f"{path[0]}={value!r} outside {dict(limits)}")
        elif isinstance(value, str):
            if "minLength" in limits and len(value) < limits["minLength"] or \
                    "maxLength" in limits and len(value) > limits["maxLength"]:
                problems.append(f"{path[0]} length {len(value)} outside {dict(limits)}")
    return problems


def _install_anthropic_schema(_module: Any, original: Callable[..., Any]) -> Callable[..., Any]:
    """HF-063: structured calls to Anthropic models send a schema Anthropic accepts.

    The vendored sorter schema declares ``contract_subtype`` as ``{"type": ["string", "null"],
    "enum": [...]}`` and ``confidence`` with ``minimum``/``maximum``; OpenRouter passes the schema to
    Anthropic, whose structured outputs reject both (HTTP 400 on every document of the
    rb1-cmp1000 Haiku smoke). For ``anthropic/*`` models the request schema is rewritten by
    :func:`anthropic_schema` and the dropped bounds are checked on the parsed reply: a reply outside
    them returns the vendored parse-failure result, so it fails like any unreadable reply instead
    of passing an unbounded confidence to the cutoffs. Every other model's call is unchanged.
    """
    signature = inspect.signature(original)

    @functools.wraps(original)
    def _call_structured(self: Any, *args: Any, **kwargs: Any) -> dict:
        if not _is_anthropic_model(getattr(self, "model", None)):
            return original(self, *args, **kwargs)
        bound = signature.bind(self, *args, **kwargs)
        schema, dropped = anthropic_schema(bound.arguments.get("json_schema"))
        bound.arguments["json_schema"] = schema
        result = original(*bound.args, **bound.kwargs)
        problems = anthropic_limit_violations(result, dropped)
        if problems:
            _log.warning("HF-063: %s reply outside the schema bounds: %s", getattr(self, "agent_name", "?"),
                         "; ".join(problems))
            return {"_raw": json.dumps(result, default=str), "_parse_error": True}
        return result

    return _call_structured


HOTFIXES: tuple[Hotfix, ...] = (
    Hotfix(id="HF-020", module="agents.corporate_records_specialist", attr="CorporateRecordsSpecialist.extract",
           source_sha256="7dee5e0929633efe57f7b115c4129ab33ed62a19656b986711987f304c99df86",
           upstream="Exios66/llm-mailroom#322", summary="Select corporate schema from observed subclass", install=_install_corporate_native),
    Hotfix(id="HF-021", module="langchain_agents.specialist_agents", attr="CorporateRecordsSpecialist.extract",
           source_sha256="6485a75a43f73b60a04180a88438246563d646dd90d549a2df5ee5e02361bd3d",
           upstream="Exios66/llm-mailroom#322", summary="Select corporate schema for LangChain extraction", install=_install_corporate_langchain),
    Hotfix(id="HF-022", module="langchain_agents.specialist_agents", attr="CorporateRecordsSpecialist.extract_chunked",
           source_sha256="6e7ac75666a140570b6b6f8308b3a914494fcbddc3538597f53d58c08ae0a349",
           upstream="Exios66/llm-mailroom#322", summary="Select corporate schema for chunked extraction", install=_install_corporate_langchain),
    Hotfix(
        id="HF-001",
        module="langchain_agents.doc_inventories",
        attr="enrich_extraction",
        source_sha256="a9986cab125fc26e76d36de77ccd4a18d0537f5fa93f6ce146e9389186d20a90",
        upstream="Exios66/llm-mailroom#313",
        summary="corporate_record: a null record_type is filled from every corporate subclass "
                "through Dojo's subclass -> record_type map, not only the five Hub tokens",
        install=_install_record_type_from_subclass,
    ),
    Hotfix(
        id="HF-002",
        module="agents.judge",
        attr="CompletenessJudge.judge_completeness",
        source_sha256="880f296bc037e17376a34cf8964568bcf7a35ede7a0d1648d990b434ade5fbb9",
        upstream="Exios66/llm-mailroom#315",
        summary="a completeness-judge parse failure is asked once more; a second failure is a judge "
                "error (human review, counted), not an 'incomplete 0.0' verdict",
        install=_install_judge_parse_error,
    ),
    Hotfix(
        id="HF-003",
        module="agents.intake",
        attr="IntakeAgent.intake_run",
        source_sha256="f578ebf0562082c3eab3c64ff49782eed13236a4d3ff413aa74cf099a11ab5b1",
        upstream="Exios66/llm-mailroom#316",
        summary="a single-window intake cleaned_text replaces the document only when it keeps "
                "90% of its length and its words (no dropped run of 8+ words, under 5% lost); "
                "context fit reads long documents in one window",
        install=_install_intake_clean_guard,
    ),
    Hotfix(
        id="HF-004",
        module="pipeline.limits",
        attr="record_usage",
        source_sha256="f150e39413a1b6501feddcd6eed7f79414e5c44754e6c0f10486b0a7e344ed8b",
        upstream="Exios66/llm-mailroom#317",
        summary="every returned call is priced against the run's API cap as it returns, so a "
                "document in flight cannot spend past job.api_cost_cap_usd (job.call_guard)",
        install=_install_call_spend,
    ),
    Hotfix(
        id="HF-005",
        module="pipeline.watcher",
        attr="_DispatchPool.submit",
        source_sha256="be8d41188d093a667196d2c9af16342b0d35a237188660eca75308df0292018c",
        upstream="Exios66/llm-mailroom#318",
        summary="the watcher queues an inbox file only while dispatch, processing (and review, "
                "when limited) are below MAILROOM_MAX_QUEUE_DEPTH_<STAGE>; a held file stays in "
                "the inbox for the next rescan, never dropped (mailroom_sandbox.backpressure)",
        install=_install_dispatch_backpressure,
    ),
    Hotfix(
        id="HF-006",
        module="langchain_agents.specialist_agents",
        attr="_SpecialistBase._confidence_missing",
        source_sha256="dc2dacb46b6cfd3e7ccd3fd4bd4dff611ba1c91356f86c91567a57086078858c",
        upstream="https://github.com/Exios66/llm-mailroom/issues/279",
        summary="an explicit numeric confidence of zero remains zero on single and chunked "
                "extractions instead of being replaced by field-presence confidence",
        install=_install_explicit_zero_confidence,
    ),
    Hotfix(
        id="HF-007",
        module="graph.routing",
        attr="judge_gate",
        source_sha256="2ad6b396fa388c9ed478139a9460b3cf6a3e9b5b85b67a0f64670b81e8797e4b",
        upstream="https://github.com/Exios66/llm-mailroom/issues/278",
        summary="extraction confidence at or above judge_band_high still reaches the judge, except for a "
                "class whose locked confidence sets judge_above_band: false (its judge_band_high applies); "
                "MAILROOM_JUDGE_HIGH_BAND=off restores the vendored band (#215)",
        install=_install_judge_above_band,
    ),
    Hotfix(
        id="HF-008",
        module="langchain_agents.specialist_agents",
        attr="merge_chunk_windows",
        source_sha256="016b350d7e462b8e032fb17cbeb2a5c0b62825ff583bc09cd7045fe56fc14234",
        upstream="https://github.com/Exios66/llm-mailroom/issues/255",
        summary="a chunked merge records each surviving window's confidence and length under "
                "_window_confidences and _window_lengths, plus the cross-window agreement under "
                "_window_agreement; the merged confidence stays the weakest window (#214)",
        install=_install_window_confidences,
    ),
    Hotfix(
        id="HF-009",
        module="graph.build_graph",
        attr="_run_chunked_extraction",
        source_sha256="4582ca088cf6c34869891e093119c6b692d55e633f0b46f54e5a018c3b452a5f",
        upstream="Exios66/llm-mailroom#319 (budgets: #321)",
        summary="an API-routed specialist reads the whole document in one call and refuses a "
                "document over its budget; only Modal/vLLM and self-hosted routes chunk",
        install=_install_api_whole_document,
    ),
    Hotfix(
        id="HF-010",
        module="agents.intake",
        attr="sliding_windows",
        source_sha256="f826d7f9d88570fbd46a86e6a7dc3c7e5c973661e0caeaf0cdfa20f2fa2788a4",
        upstream="Exios66/llm-mailroom#319 (budgets: #321)",
        summary="an API-routed sorter or intake refuses a document that needs more than one "
                "window; only Modal/vLLM and self-hosted routes slide windows",
        install=_install_api_single_window,
    ),
    Hotfix(
        id="HF-011",
        module="graph.routing",
        attr="after_judge",
        source_sha256="f56bf75e06bfef996de395dc06cc1dfe8b23c8cdd681451b0e2f0c1f333f0a66",
        upstream="Exios66/llm-mailroom#320",
        summary="with confidence.judge_exhausted_to_arbiter, a partial verdict on the last judge "
                "pass goes to the arbiter (accept with caveats or a person) instead of straight to "
                "review, and the arbiter cannot order a retry the pass budget no longer covers",
        install=_install_judge_exhausted_to_arbiter,
        refresh=_register_judge_exhausted_rules,
        also=(("after_arbiter", "6cf2a63495a3c87a755f03b6fb59b424514f2ad7898882c79e192252aca94529"),),
    ),
    Hotfix(
        id="HF-012",
        module="graph.routing",
        attr="_transient_decision",
        source_sha256="506a662ea96308180e4c402a8276720698d4bacea01a5762e860eb3b101ca5f2",
        upstream="Exios66/llm-mailroom#320",
        summary="confidence.transient_retry_max, when set, bounds each node's transient self-loop "
                "(retry_chat_completion already retries inside the call); unset keeps the vendored 2",
        install=_install_transient_budget,
    ),
    Hotfix(
        id="HF-013",
        module="agents.judge",
        attr="CompletenessJudge.judge_extraction_correctness",
        source_sha256="dd2b8dae82df4c789b9636c694dd35ca1bd16212dbdd14788530d41aad0b4634",
        upstream="to file (Exios66/llm-mailroom)",
        summary="an accuracy-judge parse failure is asked once more; a second failure is a judge "
                "error (human review, counted), not an 'inaccurate 0.0' answer that reads as an "
                "incomplete verdict",
        install=_install_judge_correctness_parse_error,
    ),
    Hotfix(
        id="HF-014",
        module="graph.routing",
        attr="after_arbiter",
        source_sha256="6cf2a63495a3c87a755f03b6fb59b424514f2ad7898882c79e192252aca94529",
        upstream="to file (Exios66/llm-mailroom)",
        summary="with confidence.arbiter_full_source on a context-fitted route, an arbiter "
                "accept_with_caveats from a whole-source reading archives with its caveats when the "
                "extraction confidence reaches confidence.arbiter_full_source_min_confidence (unset: the "
                "class low, so no route changes); below it, lost chunks and conflicts still park",
        install=_install_full_source_accept,
        refresh=_register_full_source_rule,
        also=(("_extraction_still_unsure", "21700548d1be504e6bd7ce93164d6630fc25e05a86a82df8585d1b8bd3d5bd67"),
              ("_unadjudicated_conflict", "7084a3d97357b5ec6848b7847c95e3eabbbacfe7b474c8baf6270d5c2f24d1ce"),
              ("_chunks_lost", "85eca48ae57b740f0d5fbd6118eea1682778bc774c14a274cf7d32b704109b2a")),
    ),
    Hotfix(
        id="HF-015",
        module="agents.arbiter",
        attr="ArbiterAgent.arbitrate",
        source_sha256="c6c7b3ac5c4aa19ae58c84527901658c3caa41f5788da3010ef046295445e6d4",
        upstream="to file (Exios66/llm-mailroom)",
        summary="with confidence.arbiter_full_source on a context-fitted route, an arbiter with no "
                "re-extraction budget left is not offered retry_extraction: its ruling is final",
        install=_install_final_ruling,
        # The wrapper reads the graph state from this caller's frame (_arbiter_node_state).
        also=(("graph.build_graph:arbiter_node", "16755ef96c46505540bb921ce6a7b5eddc3c10819b300743868b92fdc51afc6f"),),
    ),
    Hotfix(
        id="HF-016",
        module="agents.intake",
        attr="IntakeAgent.system_prompt",
        source_sha256="9d2e6238b09d65b18f70356c08bc8f712a70898a464662fc299d6abcdecbb886",
        upstream="upstream issue to be filed (llm-mailroom: intake CLEAN re-emits the document under a 2k output cap)",
        summary="intake returns triage and a short section map only: the prompt's CLEAN block becomes "
                "\"set cleaned_text to null\", the section map is capped at 12, INTAKE_SCHEMA drops "
                "cleaned_text and validate_intake nulls any clean a model returns anyway, so a long "
                "messy document's answer is much less likely to be cut off mid-JSON and the clerk's "
                "text stays the working text (HF-003 stays as a latent guard)",
        install=_install_intake_triage_only,
        refresh=_refresh_intake_triage_only,
    ),
    Hotfix(
        id="HF-017",
        module="agents.intake",
        attr="validate_intake",
        source_sha256="c6957091af25c45f4af88ce8475349fb64cc3c40b4f2e66756eb5d91a3043df6",
        upstream="upstream issue to be filed (llm-mailroom: a failed intake read becomes an unknown/0.0 prior)",
        summary="a failed intake read (parse error, no triage object) has an empty triage and so no "
                "sorter prior instead of 'unknown / 0.0', and a failed window never hides another "
                "window's read in the merge; the prior's subclass line is printed only "
                "for a token in the sorter's catalog for that class",
        install=_install_empty_intake_prior,
        refresh=_refresh_empty_intake_prior,
        also=(("format_intake_prior", "362de8106d119675265fa4e2193cad50255361d414fd3a05d7cd0ba36b5da94a"),
              ("_merge_triage", "cc787080421317f2858cfa8065febdc823352f58b3106c86c2284c09dd5ddf4f")),
    ),
    Hotfix(
        id="HF-018",
        module="graph.route_spec",
        attr="decide_route",
        source_sha256="8237ef5be5e6b88376931695301b42eceaf6beac507b0830611d837d5fa7b821",
        upstream="sandbox-only (phase 2 loop governor; upstream issue to be filed with the pilot's results)",
        summary="with job.governor set, a route that would add a counted round (a retry or a boss "
                "entry; an arbiter ruling only once the judge has already passed, except in "
                "judge mode correct) past the document's "
                "retry, call or spend budget goes to human review, or to the archive when the current "
                "extraction passed the judge; an arbiter ruling on an extraction the judge has not "
                "passed is not a counted round, and call and spend budgets still stop that ruling "
                "except in judge mode correct, where the pass-through arbiter makes no model call "
                "and returns before those checks; "
                "L2 sends a sorter retry at the measured sorter ceiling "
                "to the second opinion instead",
        install=_install_governor,
    ),
    Hotfix(
        id="HF-019",
        module="graph.build_graph",
        attr="_detect_conflict",
        source_sha256="dcc08fe49223c4cb922003ad477bf47ce0520ca3cdb7e5776892888cca143f2d",
        upstream="upstream issue to be filed (llm-mailroom: a re-ingested document reads as a matter conflict)",
        summary="with job.governor and link_duplicates on, a matter conflict whose every compared archived "
                "row is the same file (file_sha256) or a near copy (shingle Jaccard at the threshold) is "
                "recorded as duplicate_of and does not go to the Boss",
        install=_install_duplicate_link,
        also=(("_fetch_matter_context", "87ce2d4d4a41dfb8d2b9b1bc4fdb848ebd0ea88d34f0d85883d1d0492b445ab2"),),
    ),
    Hotfix(
        id="HF-023",
        module="graph.build_graph",
        attr="_instantiate_specialist",
        source_sha256="0f0d09381dade4bba6cdf244be99c47b62d20aadd00e0aa01d53fb9442a20b1a",
        upstream="upstream issue to be filed (llm-mailroom: every subclass is asked for the whole class "
                 "schema, including fields the Dojo marks not applicable; the merger agreement_date extension it "
                 "adds is Exios66/llm-mailroom#323)",
        summary="with job.subclass_schemas set, the extraction specialist is sent its predicted subclass's "
                "schema from the committed field lists (class fields the Dojo marks not applicable dropped, "
                "labeled extension fields added); an unknown, other or unlisted subclass, or a class "
                "confidence below the low band, keeps the class schema",
        install=_install_subclass_schemas,
        also=(("_build_handoff_context", "92d686345bb9ed5344fa77518f873e646e286a5e043ce119b5b8e6a222485fde"),
              ("extract_node", "612c1be6914e5cff628f8ec95742c4a7b08e07b94cced573543ffe3fe95a24c5"),
              ("_run_chunked_extraction", "4582ca088cf6c34869891e093119c6b692d55e633f0b46f54e5a018c3b452a5f"),
              ("retry_extract_node", "1006d95b2db8d156ee55bd784721e82baa7b7adf186b9140dd405d02a0c9ed52")),
    ),
    Hotfix(
        id="HF-024",
        module="graph.build_graph",
        attr="_clean_fields_for_judge",
        source_sha256="fe41e32bc90964836846b87ee1e0c16f20534eeef251d4af30be8e5b41e55a76",
        upstream="upstream issue to be filed (llm-mailroom: the judge expects every class field, including "
                 "fields the extraction was not asked for)",
        summary="with job.subclass_schemas, the judge's expected-field list, and the fields the judge, the "
                "arbiter and the retry summary see, are the ones the document's extraction was asked for "
                "(fields the subclass schema dropped are left out, added ones listed); a fallback extraction "
                "shows the class fields",
        install=_install_review_fields,
        also=(("judge_verify_node", "47ffddc38ccd9db993718beaff30ee99572c7fdbd686267100ffc4b694a3d57e"),
              ("arbiter_node", "16755ef96c46505540bb921ce6a7b5eddc3c10819b300743868b92fdc51afc6f"),
              ("_retry_handoff_summary", "b55d8b530a3ef4610af94e21c4d1c2caf9260173121747aad6b116eeae32cce7"),
              ("agents.judge:CompletenessJudge._field_list",
               "fcb6f8f6c946c86f61ffc878988e0f352530fb9d7f15d29ecaa074596a54ba98")),
    ),
    Hotfix(
        id="HF-025",
        module="graph.build_graph",
        attr="judge_verify_node",
        source_sha256="47ffddc38ccd9db993718beaff30ee99572c7fdbd686267100ffc4b694a3d57e",
        upstream="sandbox-only (phase 4 correcting judge; upstream issue to be filed with the pilot's results)",
        summary="with a judge: section, every judge pass is recorded (pass, ruling, score, reason, model) with "
                "the extraction the judge first saw; mode verify leaves the vendored judge unchanged",
        install=_install_judge_node,
        also=(("graph.routing:after_judge", "f56bf75e06bfef996de395dc06cc1dfe8b23c8cdd681451b0e2f0c1f333f0a66"),
              ("agents.judge:CompletenessJudge.judge_completeness",
               "880f296bc037e17376a34cf8964568bcf7a35ede7a0d1648d990b434ade5fbb9")),
    ),
    Hotfix(
        id="HF-026",
        module="graph.build_graph",
        attr="arbiter_node",
        source_sha256="16755ef96c46505540bb921ce6a7b5eddc3c10819b300743868b92fdc51afc6f",
        upstream="sandbox-only (phase 4 correcting judge; upstream issue to be filed with the pilot's results)",
        summary="with judge: mode correct, the arbiter makes no model call: the judge's ruling is mapped onto "
                "the arbiter's decision (retry the named fields, accept, or a person with the judge's reason)",
        install=_install_arbiter_passthrough,
        also=(("graph.routing:after_arbiter", "6cf2a63495a3c87a755f03b6fb59b424514f2ad7898882c79e192252aca94529"),),
    ),
    Hotfix(
        id="HF-027",
        module="graph.build_graph",
        attr="retry_extract_node",
        source_sha256="1006d95b2db8d156ee55bd784721e82baa7b7adf186b9140dd405d02a0c9ed52",
        upstream="sandbox-only (phase 4 correcting judge; upstream issue to be filed with the pilot's results)",
        summary="with judge: mode correct, a judge-ordered re-extraction asks only for the named fields, "
                "replaces only them in the previous extraction, and returns to the judge for a second, "
                "final ruling",
        install=_install_field_retry,
        refresh=_register_judge_retry_rule,
        also=(("_enrich_contract_result", "03afc1269a3a7b68f7dbe420ff57372657a32c37b598a15e6fc8a4baa56f3bf2"),
              ("graph.routing:after_retry_extraction_gated", "1dfa11277467523d6b9bcde376f100bb047d369d04ed8be32259bcf3416fbebe")),
    ),
    Hotfix(
        id="HF-028",
        module="graph.build_graph",
        attr="extract_node",
        source_sha256="612c1be6914e5cff628f8ec95742c4a7b08e07b94cced573543ffe3fe95a24c5",
        upstream="upstream issue to be filed (a specialist follows a wrong sorter handoff and is called again)",
        summary="the sorter classification in the specialist handoff is unverified. A specialist that "
                "sets reasoning to specialist_handoff_refusal and confidence to 0 is not called again; "
                "a confidence of 0 without that reasoning means no fields were found and still retries, "
                "then reaches the judge. A type field the specialist left empty is not filled from the "
                "sorter subclass, including a null corporate record_type. An isolated run with "
                "specialist_subclass gold keeps that labeled derivation. A value the specialist set "
                "keeps its canonical form",
        install=_install_specialist_handoff,
        refresh=_refresh_specialist_handoff,
        also=(("retry_extract_node", "1006d95b2db8d156ee55bd784721e82baa7b7adf186b9140dd405d02a0c9ed52"),
              ("_build_handoff_context", "92d686345bb9ed5344fa77518f873e646e286a5e043ce119b5b8e6a222485fde")),
    ),
    Hotfix(
        id="HF-029",
        module="graph.build_graph",
        attr="_enrich_contract_result",
        source_sha256="03afc1269a3a7b68f7dbe420ff57372657a32c37b598a15e6fc8a4baa56f3bf2",
        upstream="sandbox-only (phase 5 evidence check; upstream issue to be filed with the replay's results)",
        summary="with job.evidence_check, a cuad_clauses or claim_checklist item from a one-call read "
                "that has a checkable quote not found in the document is "
                "dropped and recorded under _evidence_dropped; a drop that would empty the extraction is skipped",
        install=_install_evidence_check,
        # Installed after HF-027 (both wrap _enrich_contract_result): this layer runs first.
        also=(("extract_node", "612c1be6914e5cff628f8ec95742c4a7b08e07b94cced573543ffe3fe95a24c5"),
              ("retry_extract_node", "1006d95b2db8d156ee55bd784721e82baa7b7adf186b9140dd405d02a0c9ed52"),
              ("langchain_agents.specialist_agents:_item_support",
               "3ce628784c5f74b073dbdb91b02f900f195855f9741055efea66eb2c7df2a1da"),
              ("langchain_agents.specialist_agents:_evidence_fragments",
               "830794c4d2c28ef6c738edd29e673ac19bff07c4ec48627c084cf1394efeb88f"),
              ("langchain_agents.specialist_agents:_fold",
               "99927a58b944d0627665db8f884639225dc5e5cf1de28eba1ad6540adf47263e"),
              ("langchain_agents.specialist_agents:_contains_evidence",
               "bef5c22ffa332bcc66d6e00f1ed0a39c84259f75524e0331ff256eaf4adbb1cd"),
              ("pipeline.guards:_has_substantive_content",
               "f2c330e491e66e415b6f2fd8dc17b7532350b6c729202b1ad675c6e16298978f")),
    ),
    Hotfix(
        id="HF-030",
        module="agents.merger_agreement_specialist",
        attr="MergerAgreementSpecialist.extract",
        source_sha256="6485a75a43f73b60a04180a88438246563d646dd90d549a2df5ee5e02361bd3d",
        upstream="sandbox-only (phase 5 part 2 merger reads; upstream issue to be filed with the merger arm's results)",
        summary="with job.merger, the merger specialist's one whole-document read is followed by MAUD "
                "question-group reads from located sections only (the owning read's valid answer wins, entity "
                "fields stay the main read's), one gap retry for missing or invalid items, or the dropped "
                "consideration field after a subclass disagreement; a section the locator misses is never "
                "read from the whole document",
        install=_install_merger_reads,
        refresh=_register_merger_judge_rule,
        also=(("langchain_agents.specialist_agents:_SpecialistBase.extract_chunked",
               "6e7ac75666a140570b6b6f8308b3a914494fcbddc3538597f53d58c08ae0a349"),
              ("langchain_agents.base_agent:BaseAgent._call_structured",
               "c995f455120c2ee587695e6acf71d33c4a832151dfb24a96b0a595d9c01c4820"),
              ("graph.build_graph:_run_chunked_extraction",
               "4582ca088cf6c34869891e093119c6b692d55e633f0b46f54e5a018c3b452a5f")),
    ),
    Hotfix(
        id="HF-032",
        module="agents.sorter",
        attr="SorterAgent.classify_json",
        source_sha256="81912af10716c465970646e327288174d58958d347eac6b6803df89c64fcbd80",
        upstream="sandbox-only (phase 5 part 2 head reads; upstream issue to be filed with the sorter arms' results)",
        summary="with job.long_document_head, an API-routed sorter read of a document over 150,000 characters "
                "sends the first 120,000 and the last 8,000 characters (an omission marker between) in one "
                "window instead of being refused by HF-010; recorded as head_read",
        install=_install_sorter_head,
        also=(("agents.intake:sliding_windows", "f826d7f9d88570fbd46a86e6a7dc3c7e5c973661e0caeaf0cdfa20f2fa2788a4"),),
    ),
    Hotfix(
        id="HF-033",
        module="agents.intake",
        attr="IntakeAgent.intake_run",
        source_sha256="f578ebf0562082c3eab3c64ff49782eed13236a4d3ff413aa74cf099a11ab5b1",
        upstream="sandbox-only (phase 5 part 2 head reads; upstream issue to be filed with the sorter arms' results)",
        summary="with job.long_document_head, an API-routed intake read of a document over 150,000 characters "
                "reads its first 40,000 characters only; a head read never replaces the document (its cleaned "
                "text is dropped) and is recorded as head_read",
        install=_install_intake_head,
        # Installed over HF-003 (the same method): this layer runs first.
        also=(("sliding_windows", "f826d7f9d88570fbd46a86e6a7dc3c7e5c973661e0caeaf0cdfa20f2fa2788a4"),),
    ),
    Hotfix(
        id="HF-034",
        module="graph.routing",
        attr="after_arbiter",
        source_sha256="6cf2a63495a3c87a755f03b6fb59b424514f2ad7898882c79e192252aca94529",
        upstream="sandbox-only (rc.11 live smokes; upstream issue to be filed with the 50-document results)",
        summary="with confidence.caveat_acceptance_parks on a class, an arbiter accept_with_caveats goes to "
                "human review instead of the archive, and HF-011 no longer asks the arbiter on a last "
                "partial pass of that class (its acceptance would park)",
        install=_install_caveat_park,
        refresh=_register_caveat_park_rule,
        # Installed over HF-014 (the same router): both are pass-through wrappers around route rules.
    ),
    Hotfix(
        id="HF-035",
        module="graph.routing",
        attr="after_extraction",
        source_sha256="a32f9f53bbc251e9edaa64d6955e756d7d1f212a32d3df082f1a8376dc06fdd9",
        upstream="sandbox-only (rc.11/rc.13 live-smoke calibration; upstream issue to be filed with the next slice)",
        summary="with confidence.archive_min_extraction_confidence set on a class, an extraction under it "
                "never goes to the report: the extraction nodes retry while the class's retry_max allows, "
                "then a person; the judge, arbiter and boss nodes park it; HF-014 does not archive it and "
                "HF-011 does not ask the arbiter for it",
        install=_install_archive_floor,
        refresh=_register_archive_floor_rules,
        also=(("after_retry_extraction", "166d9a9918910091dea9f247654ed6b43a7c65b01f6350aca536aba53c85d3aa"),),
    ),
    Hotfix(
        id="HF-036",
        module="pipeline.reconsideration",
        attr="collect_review_causes",
        source_sha256="26edee93c12c9f2e5c984e574a8c583802ad31e19c64ab564b7822b4b88b87cd",
        upstream="sandbox-only (companion of HF-035)",
        summary="a document under its class's HF-035 archive floor carries the below_archive_floor "
                "review cause, so a park after a complete judge verdict is not left without a reason",
        install=_install_archive_floor_cause,
    ),
    Hotfix(
        id="HF-037",
        module="pipeline.config",
        attr="get_confidence_thresholds",
        source_sha256="ec0fb1053e37114ab5015c19894e4b78016b94b1be83c917516f9e6a1d2ba1ab",
        upstream="sandbox-only (per-node confidence bands)",
        summary="sorter_high, sorter_low, reviewer_high, arbiter_high and extraction_low pin one "
                "node's band (globally or per class) and fall back to the shared high / low, so "
                "calibrating the sorter no longer moves the reviewer, arbiter or extraction gates",
        install=_install_node_thresholds,
        # The callers whose bands it splits: a change to any of them re-validates the node map.
        also=(
            ("graph.routing:after_classify", "7df6c8fc6c856257e407d3e84d142751229b8105d391400f6a227bf2680ba4c7"),
            ("graph.routing:after_retry_classify", "2d93218165e3c3745b4b29deb1ccd8ce408335435775451bc167c8545dd703e3"),
            ("graph.build_graph:classify_node", "6271b3ba7c214918c388e613e0bb3ee51fc1e6fea59f1d5ee49e77f515b8136e"),
            ("graph.build_graph:retry_classify_node", "fd8c182242aeed3f93fb427e9bcb49020e3812aca6dfc662cd1e3ca3f7ecae23"),
            ("graph.build_graph:_sorter_is_unsure", "9fbbadc56a9e11d9e9cd81a7b143bd1da138e471b196c125d5e7c13774eb1bee"),
            ("graph.build_graph:_decision_handoff", "36aea336ab0f08723c914ced4b1f44738b76e84298c4e735fdf962c2ebaf5665"),
            ("graph.build_graph:review_classify_node", "1d7ec5dbcea36614995509141e12a9d3064b8ed055d7056698e34a2318db7bab"),
            ("graph.routing:after_review_classify", "69f495bb6aaa15864bfb2f4af84c53bb85ef6f58e08a82616d93768cfb220d94"),
            ("graph.build_graph:classification_arbiter_node", "e4c2caedbeb91ebf0252e67026c5bfce8e28a6fa3eea6255bd0b47dd5076ee88"),
            ("graph.routing:_extraction_still_unsure", "21700548d1be504e6bd7ce93164d6630fc25e05a86a82df8585d1b8bd3d5bd67"),
            ("graph.routing:after_extraction", "a32f9f53bbc251e9edaa64d6955e756d7d1f212a32d3df082f1a8376dc06fdd9"),
            ("graph.routing:judge_gate", "2ad6b396fa388c9ed478139a9460b3cf6a3e9b5b85b67a0f64670b81e8797e4b"),
            ("graph.routing:_thresholds_for", "12bd377ddc5b88b1bf1c6195c0449c5cfc94927a7c2df327eaedb26cecfa38f3"),
        ),
    ),
    Hotfix(
        id="HF-038",
        module="graph.routing",
        attr="after_extraction",
        source_sha256="a32f9f53bbc251e9edaa64d6955e756d7d1f212a32d3df082f1a8376dc06fdd9",
        upstream="sandbox-only (default judge-first confidence retry)",
        summary="with confidence.judge_before_confidence_retry, a valid first extraction reaches "
                "the judge before a blind confidence retry; floor-driven recovery, hard failures, pass budgets, the "
                "arbiter retry allowance and archive floors remain unchanged",
        install=_install_judge_first_retry,
        refresh=_register_judge_first_retry_rule,
        also=(("_judge_can_review", "7855373e37f7cb2ffc27e339c0bf4e225a1970490e257c5b94a89204fd89245b"),
              ("judge_should_run", "c837bba53be94da9f381a1057f7531035e413ed628e6bb25a6de041182de248b")),
    ),
    Hotfix(
        id="HF-039",
        module="agents.judge",
        attr="CompletenessJudge.judge_completeness",
        source_sha256="880f296bc037e17376a34cf8964568bcf7a35ede7a0d1648d990b434ade5fbb9",
        upstream="sandbox-only (default class-specific verification rubric)",
        summary="with confidence.judge_class_guidance, completeness and accuracy verification "
                "receive class-specific source-grounding guidance; scores, labels, routes, "
                "models and call counts are not overridden",
        install=_install_class_judge_guidance,
        also=(("CompletenessJudge.judge_extraction_correctness",
               "dd2b8dae82df4c789b9636c694dd35ca1bd16212dbdd14788530d41aad0b4634"),),
    ),
    Hotfix(
        id="HF-040",
        module="graph.routing",
        attr="after_judge",
        source_sha256="f56bf75e06bfef996de395dc06cc1dfe8b23c8cdd681451b0e2f0c1f333f0a66",
        upstream="sandbox-only (default skip of verification calls a settled floor review cannot use)",
        summary="with confidence.skip_settled_verification, an extraction under its HF-035 archive floor "
                "whose confidence retry and arbiter repair are both spent parks without another judge, "
                "arbiter or boss call; the same documents park with the same cause, and every recovery "
                "path, budget and floor is unchanged",
        install=_install_settled_verification,
        refresh=_register_settled_verification_rules,
        also=(("after_arbiter", "6cf2a63495a3c87a755f03b6fb59b424514f2ad7898882c79e192252aca94529"),
              ("after_extraction", "a32f9f53bbc251e9edaa64d6955e756d7d1f212a32d3df082f1a8376dc06fdd9")),
    ),
    Hotfix(
        id="HF-041",
        module="agents.judge",
        attr="CompletenessJudge.judge_completeness",
        source_sha256="880f296bc037e17376a34cf8964568bcf7a35ede7a0d1648d990b434ade5fbb9",
        upstream="sandbox-only (the judge audits fields it was never given definitions for)",
        summary="with confidence.judge_field_contract, completeness and accuracy verification receive "
                "the requested fields' definitions and allowed values from the specialist schema; scores, "
                "labels, routes, models and call counts are not overridden",
        install=_install_judge_field_contract,
        also=(("CompletenessJudge.judge_extraction_correctness",
               "dd2b8dae82df4c789b9636c694dd35ca1bd16212dbdd14788530d41aad0b4634"),
              ("_is_content_field", "a8ed337e3eb906971b7b9479e5db23d3610a06f711538a36885870bcf16eb2df"),
              ("langchain_agents.specialist_agents:get_extraction_schema",
               "947cce3607a4336ac3e5e02407fdf6b288c80308875c713f7e7b8506bce1320b")),
    ),
    Hotfix(
        id="HF-042",
        module="agents.judge",
        attr="CompletenessJudge.judge_completeness",
        source_sha256="880f296bc037e17376a34cf8964568bcf7a35ede7a0d1648d990b434ade5fbb9",
        upstream="upstream issue to be filed (llm-mailroom: the completeness judge expects every Pydantic "
                 "field, including the derived insurance cms_source_table the specialist is never asked for)",
        summary="the completeness judge's expected-field list keeps only the fields the specialist's request "
                "schema asks for (and fields HF-024's subclass review added), so insurance claims are no longer "
                "judged on the derived cms_source_table; a sandbox schema extension field stays exactly when "
                "the document's schema_extensions_requested record lists it",
        install=_install_requested_field_list,
        also=(("CompletenessJudge._field_list", "fcb6f8f6c946c86f61ffc878988e0f352530fb9d7f15d29ecaa074596a54ba98"),
              ("langchain_agents.specialist_agents:get_extraction_schema",
               "947cce3607a4336ac3e5e02407fdf6b288c80308875c713f7e7b8506bce1320b")),
    ),
    Hotfix(
        id="HF-047",
        module="graph.build_graph",
        attr="_retry_handoff_summary",
        source_sha256="b55d8b530a3ef4610af94e21c4d1c2caf9260173121747aad6b116eeae32cce7",
        upstream="sandbox-only (a schema-rejected corporate reply is retried blind)",
        summary="with confidence.schema_error_detail, a corporate reply HF-020/HF-021 rejected for breaking "
                "its schema records each violation (field and rule, never the value) and the retry handoff "
                "names them instead of only 'could not be parsed'; valid replies, routes and budgets are "
                "unchanged",
        install=_install_retry_schema_detail,
    ),
    Hotfix(
        id="HF-048",
        module="agents.base",
        attr="BaseAgent._configured_max_tokens",
        source_sha256="a9f4afd7ed8af9c07a83f85765b9ad149c775093d373610e5b8869607c6b276d",
        upstream="sandbox-only (a judge reply cut at its output cap is re-asked with the same cap)",
        summary="with confidence.judge_length_reask, a judge reply that failed to parse because it stopped at "
                "its output cap is re-asked (HF-002/HF-013) with a larger cap within the model's output limit "
                "and context, or not re-asked when none fits (the judge error path); other parse failures are "
                "re-asked as before",
        install=_install_judge_length_reask,
        also=(("BaseAgent._call_structured", "12bac1a622ef857993adadda650ac3c78e00b85f843737c5be58e09fa65634af"),
              ("agents.judge:CompletenessJudge.judge_completeness",
               "880f296bc037e17376a34cf8964568bcf7a35ede7a0d1648d990b434ade5fbb9"),
              ("agents.judge:CompletenessJudge.judge_extraction_correctness",
               "dd2b8dae82df4c789b9636c694dd35ca1bd16212dbdd14788530d41aad0b4634")),
    ),
    Hotfix(
        id="HF-052",
        module="agents.judge",
        attr="build_structured_schema",
        source_sha256="567e3709182e6b16b8d78cf5c56a01dc6911ea6f651b94e297fd663ae4cb637c",
        upstream="sandbox-only (the judge commits its verdict before its reasoning)",
        summary="with confidence.judge_reasoning_first, the judge's structured-output schemas list reasoning "
                "before the score and label, so the verdict is written after the reasoning; the keys, "
                "required set, parsing, labels and routes are unchanged",
        install=_install_judge_reasoning_first,
        also=(("CompletenessJudge.judge_completeness",
               "880f296bc037e17376a34cf8964568bcf7a35ede7a0d1648d990b434ade5fbb9"),
              ("CompletenessJudge.judge_extraction_correctness",
               "dd2b8dae82df4c789b9636c694dd35ca1bd16212dbdd14788530d41aad0b4634")),
    ),
    Hotfix(
        id="HF-053",
        module="graph.routing",
        attr="after_judge",
        source_sha256="f56bf75e06bfef996de395dc06cc1dfe8b23c8cdd681451b0e2f0c1f333f0a66",
        upstream="sandbox-only (llm-mailroom decision_slots archive_gate is not in the pinned vendor)",
        summary="with confidence.by_class.<class>.gate_archive_min_accept, a judge-partial extraction whose "
                "extraction-gate accept probability is at or above it archives instead of going to the arbiter "
                "or a person; unsure, conflicted and under-floor extractions keep the router's answer",
        install=_install_gate_archive,
        refresh=_register_gate_archive_rule,
        also=(("_extraction_still_unsure", "21700548d1be504e6bd7ce93164d6630fc25e05a86a82df8585d1b8bd3d5bd67"),
              ("_unadjudicated_conflict", "7084a3d97357b5ec6848b7847c95e3eabbbacfe7b474c8baf6270d5c2f24d1ce")),
    ),
    Hotfix(
        id="HF-054",
        module="llm.retry",
        attr="_is_retryable",
        source_sha256="38cd67735f57836f6d6c41564710fa5811ad0222cf1dd6d661eb5a9e1c1d880c",
        upstream="sandbox-only (a truncated provider body is a transport failure, not a hard error)",
        summary="a provider response body that is not JSON (the SDK's json.JSONDecodeError, e.g. OpenRouter "
                "keep-alive whitespace with no completion) is retried like a 5xx by retry_chat_completion and "
                "counts as a transient node error, instead of a hard failure that parks the document",
        install=_install_truncated_body_retry,
    ),
    Hotfix(
        id="HF-056",
        module="llm.retry",
        attr="is_transient_error",
        source_sha256="89b86b0e663b4d95190a6acb4e0a4fcef44f5fd438d88fa0c85e678d06845995",
        upstream="sandbox-only (a code defect must fail loudly, never read as a model outcome)",
        summary="a code defect (a call that does not match its signature, a missing name or import, an "
                "unimplemented path) seen by the transient-error predicate raises CodeDefect and is recorded, "
                "so the document fails with it named and the runner fails the run instead of a node turning "
                "it into a parse error or a park",
        install=_install_code_defect_guard,
    ),
    Hotfix(
        id="HF-055",
        module="graph.routing",
        attr="after_judge",
        source_sha256="f56bf75e06bfef996de395dc06cc1dfe8b23c8cdd681451b0e2f0c1f333f0a66",
        upstream="sandbox-only (a judge-score archive cutoff derived from the rc-era routing replay)",
        summary="with confidence.by_class.<class>.judge_archive_min_score, a first-pass partial judge verdict "
                "whose judge score is at or above it archives instead of going to the arbiter or a person; "
                "later passes and unsure, conflicted and under-floor extractions keep the router's answer",
        install=_install_judge_archive,
        refresh=_register_judge_archive_rule,
        also=(("_extraction_still_unsure", "21700548d1be504e6bd7ce93164d6630fc25e05a86a82df8585d1b8bd3d5bd67"),
              ("_unadjudicated_conflict", "7084a3d97357b5ec6848b7847c95e3eabbbacfe7b474c8baf6270d5c2f24d1ce")),
    ),
    Hotfix(
        id="HF-057",
        module="llm_dojo_scoring.schemas.sorter_guide",
        attr="format_sorter_subclass_guide",
        source_sha256="e0903b5904437cb9a8b500fa4a6bd30ee3ab709b6941bb828ed1ce8eeeec227d",
        upstream="sandbox-only (owner adopted the correspondence specialist's content taxonomy as truth; "
                 "the Dojo sorter guide keeps the corpus marker precedence)",
        summary="with confidence.correspondence_content_subclass, the sorter's correspondence subclass "
                "catalog types the content, not the carrier (a form only mentioned or attached does not "
                "count); keys, other classes, parsing and routes are unchanged",
        install=_install_content_subclass,
    ),
    Hotfix(
        id="HF-058",
        module="agents.sorter",
        attr="SorterAgent.system_prompt",
        source_sha256="984cc686582a69be330d4408c3355a388c0665b51dbf7f6ef94a06319ef7ec73",
        upstream="sandbox-only (pairs with HF-057: the system prompt's correspondence hard case is the "
                 "marker precedence)",
        summary="with confidence.correspondence_content_subclass, the sorter system prompt's correspondence "
                "hard case states the content rule instead of the first marker in catalog order, so it "
                "agrees with HF-057's catalog; other lines and the vendored guard checks are unchanged",
        install=_install_content_sorter_rule,
    ),
    Hotfix(
        id="HF-049",
        module="graph.routing",
        attr="after_arbiter",
        source_sha256="6cf2a63495a3c87a755f03b6fb59b424514f2ad7898882c79e192252aca94529",
        upstream="sandbox-only (opt-in: no verification calls under the floor once the re-read is spent)",
        summary="with confidence.park_below_floor_after_reread, an extraction under its HF-035 archive floor "
                "whose confidence retry is spent parks without a judge, arbiter or boss call even while the "
                "arbiter repair is unspent; that gives up the partial-verdict -> arbiter repair -> floor-clearing "
                "re-read path, so it is off by default and needs an A/B",
        install=_install_floor_reread_park,
        refresh=_register_floor_reread_park_rules,
        also=(("after_judge", "f56bf75e06bfef996de395dc06cc1dfe8b23c8cdd681451b0e2f0c1f333f0a66"),
              ("after_extraction", "a32f9f53bbc251e9edaa64d6955e756d7d1f212a32d3df082f1a8376dc06fdd9")),
    ),
    Hotfix(
        id="HF-060",
        module="agents.base",
        attr="BaseAgent._call_structured",
        source_sha256="12bac1a622ef857993adadda650ac3c78e00b85f843737c5be58e09fa65634af",
        upstream="sandbox-only (the corporate, correspondence and insurance schemas have no per-field trace; "
                 "contracts and mergers do)",
        summary="with confidence.specialist_evidence, the corporate, correspondence and insurance specialists' "
                "request schema gains the contracts specialist's reasoning trace (a quote and section per "
                "populated field) and one instruction; the trace is never scored, and every other agent's call "
                "is unchanged",
        install=_install_specialist_trace,
        also=(("agents.correspondence_specialist:CorrespondenceSpecialist.extract",
               "5334d53196638bd237f3fb3b026761305aa2f3a4351e72d604b59884d5429fcf"),
              ("agents.insurance_claims_specialist:InsuranceClaimsSpecialist.extract",
               "57851cfece76a2fd18cccd1dffd47bcd331a952beeff2b3faaefc5fdc63463f3"),
              ("agents.corporate_records_specialist:CorporateRecordsSpecialist.extract",
               "7dee5e0929633efe57f7b115c4129ab33ed62a19656b986711987f304c99df86")),
    ),
    Hotfix(
        id="HF-059",
        module="agents.judge",
        attr="CompletenessJudge.judge_completeness",
        source_sha256="880f296bc037e17376a34cf8964568bcf7a35ede7a0d1648d990b434ade5fbb9",
        upstream="sandbox-only (the judge verifies blind: the vendored graph strips the specialist's cited "
                 "evidence before verification)",
        summary="with confidence.judge_specialist_evidence, completeness and accuracy verification receive the "
                "specialist's cited quote and section per field and its self-reported confidence, as claims "
                "to check against the source; no extra call, and verdicts, routes and budgets are not overridden",
        install=_install_specialist_evidence,
        also=(("CompletenessJudge.judge_extraction_correctness",
               "dd2b8dae82df4c789b9636c694dd35ca1bd16212dbdd14788530d41aad0b4634"),
              ("_content_fields", "cf6a92fe07e9971da451f48eb5c0ce784bfb52981e03907daf3d4dad9c304b5d"),
              ("graph.build_graph:_clean_fields_for_judge",
               "fe41e32bc90964836846b87ee1e0c16f20534eeef251d4af30be8e5b41e55a76")),
    ),
    Hotfix(
        id="HF-061",
        module="graph.build_graph",
        attr="judge_verify_node",
        source_sha256="47ffddc38ccd9db993718beaff30ee99572c7fdbd686267100ffc4b694a3d57e",
        upstream="sandbox-only (field-level review: a reviewer gets the judge's doubted fields, not the whole "
                 "document)",
        summary="with confidence.judge_flagged_fields, both verification calls also return flagged_fields (an "
                "enum of the requested fields) and judge_verify_node records their union on the verdict and the "
                "judged attempt; no extra call, and verdicts, scores and routes are unchanged",
        install=_install_flagged_fields,
        also=(("agents.judge:CompletenessJudge.judge_completeness",
               "880f296bc037e17376a34cf8964568bcf7a35ede7a0d1648d990b434ade5fbb9"),
              ("agents.judge:CompletenessJudge.judge_extraction_correctness",
               "dd2b8dae82df4c789b9636c694dd35ca1bd16212dbdd14788530d41aad0b4634"),
              ("agents.judge:CompletenessJudge._field_list",
               "fcb6f8f6c946c86f61ffc878988e0f352530fb9d7f15d29ecaa074596a54ba98")),
    ),
    Hotfix(
        id="HF-062",
        module="graph.build_graph",
        attr="_decision_handoff",
        source_sha256="36aea336ab0f08723c914ced4b1f44738b76e84298c4e735fdf962c2ebaf5665",
        upstream="sandbox-only (the decision reviewer checks the sorter's answer without its reasoning)",
        summary="the decision reviewer's sorter handoff carries the sorter's reasoning (at most 600 characters); "
                "sent only to question sets that list sorter_reasoning in handoff.fields (3.5.0+), so earlier "
                "sets' requests are unchanged; no extra call",
        install=_install_sorter_reasoning_handoff,
        also=(("classify_node", "6271b3ba7c214918c388e613e0bb3ee51fc1e6fea59f1d5ee49e77f515b8136e"),
              ("retry_classify_node", "fd8c182242aeed3f93fb427e9bcb49020e3812aca6dfc662cd1e3ca3f7ecae23"),
              ("agents.sorter:SorterAgent.classify_json",
               "81912af10716c465970646e327288174d58958d347eac6b6803df89c64fcbd80")),
    ),
    Hotfix(
        id="HF-063",
        module="langchain_agents.base_agent",
        attr="BaseAgent._call_structured",
        source_sha256="c995f455120c2ee587695e6acf71d33c4a832151dfb24a96b0a595d9c01c4820",
        upstream="sandbox-only (Anthropic's structured outputs reject nullable type lists with an enum and "
                 "numeric bounds; no production route sends an Anthropic model)",
        summary="structured calls to anthropic/* models send the schema as anyOf branches without "
                "minimum/maximum/length bounds (stated in the description) and check those bounds on the "
                "reply, which fails like an unreadable reply when outside them; every other model is unchanged",
        install=_install_anthropic_schema,
    ),
)

_STATUS: dict[str, str] = {}


def _source_sha(obj: Any) -> str:
    return hashlib.sha256(inspect.getsource(inspect.unwrap(obj)).encode("utf-8")).hexdigest()


def module_sha256() -> str:
    """sha256 of this module: the hotfix code identity a run lock records."""
    return hashlib.sha256(Path(__file__).read_bytes()).hexdigest()


#: Serializes ``apply_hotfixes``: two threads installing at once could both find a route rule
#: missing and register it twice (``add_route_rule`` refuses a duplicate name).
_APPLY_LOCK = threading.RLock()


def apply_hotfixes(hotfixes: tuple[Hotfix, ...] = HOTFIXES) -> dict[str, str]:
    """Install every hotfix whose target still matches (idempotent); ``{id: status}``.

    Status is ``applied``, ``stale`` (the vendored target changed, so the fix was not
    installed) or ``unavailable`` (the vendored module cannot be imported here).
    """
    with _APPLY_LOCK:
        return _apply_hotfixes(hotfixes)


def _apply_hotfixes(hotfixes: tuple[Hotfix, ...]) -> dict[str, str]:
    for fix in hotfixes:
        if fix.id in {"HF-020", "HF-021", "HF-022"}:
            from mailroom_sandbox.corporate_extraction import registry_matches
            if not registry_matches():
                _STATUS[fix.id] = "stale"
                continue
        try:
            module = importlib.import_module(fix.module)
        except Exception as exc:  # noqa: BLE001 — optional (pipeline extra)
            _log.debug("%s: %s unavailable: %s", fix.id, fix.module, exc)
            _STATUS[fix.id] = "unavailable"
            continue
        owner_path, _, name = fix.attr.rpartition(".")
        owner: Any = module
        for part in owner_path.split(".") if owner_path else ():
            owner = getattr(owner, part)
        current = getattr(owner, name)
        # Anywhere in the wrapper chain: a later fix on the same target (HF-033 over HF-003) leaves
        # its own mark on top, and the earlier fix must not wrap a second time on the next apply.
        if getattr(current, _MARK, None) == fix.id or _has_layer(current, fix.id):
            if fix.refresh is not None:
                fix.refresh(module)
            _STATUS[fix.id] = "applied"
            continue
        drifted = [attr for attr, sha in fix.also if _also_sha(module, attr) != sha]
        if _source_sha(current) != fix.source_sha256 or drifted:
            _log.warning("%s not applied: vendored %s.%s changed since the hotfix was written "
                         "(re-validate it or retire it)", fix.id, fix.module, fix.attr)
            _STATUS[fix.id] = "stale"
            continue
        try:
            wrapped = fix.install(module, current)
        except HotfixDrift as exc:
            _log.warning("%s not applied: %s (re-validate it or retire it)", fix.id, exc)
            _STATUS[fix.id] = "stale"
            continue
        setattr(wrapped, _MARK, fix.id)
        setattr(owner, name, wrapped)
        _STATUS[fix.id] = "applied"
        _log.info("%s applied: %s", fix.id, fix.summary)
    return {fix.id: _STATUS[fix.id] for fix in hotfixes}


def _also_sha(module: Any, attr: str) -> str | None:
    """The source sha of the function an ``also`` entry names (``attr`` of ``module``, or
    ``other.module:attr``); ``None`` when it is gone, which counts as drift."""
    try:
        if ":" in attr:
            other, _, attr = attr.partition(":")
            module = importlib.import_module(other)
        owner: Any = module
        for part in attr.split("."):
            owner = getattr(owner, part)
        return _source_sha(owner)
    except Exception:  # noqa: BLE001 — a missing helper is drift, never a crash
        return None


def describe() -> dict[str, Any]:
    """Portable hotfix identity for run locks: module sha and each fix's target fingerprint."""
    from mailroom_sandbox.corporate_extraction import registry_fingerprints

    return {
        "module_sha256": module_sha256(),
        "corporate_registry_sha256": registry_fingerprints(),
        "corporate_extraction_sha256": hashlib.sha256(Path(__file__).with_name("corporate_extraction.py").read_bytes()).hexdigest(),
        "fixes": [{"id": f.id, "target": f"{f.module}.{f.attr}", "source_sha256": f.source_sha256}
                  for f in HOTFIXES],
    }


def stale() -> list[str]:
    """Hotfixes whose vendored target no longer matches (after :func:`apply_hotfixes`)."""
    status = apply_hotfixes()
    return [i for i, s in status.items() if s == "stale"]
