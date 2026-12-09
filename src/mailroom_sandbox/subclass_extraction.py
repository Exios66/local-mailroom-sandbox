"""job.subclass_schemas (phase 3, X1): the predicted subclass picks the extraction schema.

:func:`choose_schema` turns (class, predicted subclass, classification confidence, class
schema) into the JSON schema the specialist is sent, using the committed field lists
(:mod:`mailroom_sandbox.subclass_fields`). It falls back to the class schema itself, the
same object, when the subclass is missing, ``unknown``, ``other`` or not listed, or
when the confidence is missing or below the class's ``low`` band. The sorter reports no
separate subclass confidence, so the class confidence decides.

HF-023 (``vendor_hotfixes``) applies the choice to the vendored extraction call while the
switch is active; see :func:`activate`. A corporate specialist whose ``extract`` another
hotfix wraps (the dedicated corporate composer) keeps that hotfix's schema.
"""

from __future__ import annotations

import contextlib
import contextvars
import copy
import functools
import logging
import math
import re
import threading
import types
from typing import Any, Callable, Iterable, Iterator, Mapping

from mailroom_sandbox.schema_guide import guide_classes

_log = logging.getLogger(__name__)
_LOCK = threading.Lock()
#: Process-wide like the governor: agent-task workers do not inherit the lock's ContextVar.
_ACTIVE: dict[str, Any] | None = None
#: The choice ``record_choice`` made for the extraction being set up: (class schema, schema sent,
#: schema the judge reviews against). The last differs from the one sent only under fields_only.
_PENDING: contextvars.ContextVar[tuple[dict, dict, dict, str | None] | None] = contextvars.ContextVar(
    "sandbox_subclass_schema", default=None)
#: Phase 4 field-only retry: the fields a judge-ordered re-extraction asks for (None: every field).
_ONLY: contextvars.ContextVar[frozenset[str] | None] = contextvars.ContextVar("sandbox_fields_only", default=None)
#: Extraction metadata a field-only schema keeps beside the named fields.
_KEEP_META = frozenset({"confidence", "reasoning"})

FALLBACK_SUBCLASSES = frozenset({"", "unknown", "other"})

_LIST_TYPES = frozenset({"list"})


def _is_list_type(kind: str) -> bool:
    base = kind.partition(":")[0]  # the registry spells list types "entity_list:name" and so on
    return base in _LIST_TYPES or base.endswith("_list")


def _added_property(spec: Mapping[str, Any]) -> dict[str, Any]:
    if _is_list_type(str(spec.get("type") or "")):
        return {"type": ["array", "null"], "items": {"type": "string"}}
    return {"type": ["string", "null"]}


def _insert_after(properties: Mapping[str, Any], anchor: str, name: str, spec: dict[str, Any]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for key, value in properties.items():
        out[key] = value
        if key == anchor:
            out[name] = spec
    return out


def _curated(doc_class: str) -> frozenset[str]:
    """Fields whose description ``job.schema_guide`` already sets (its curated text wins)."""
    from mailroom_sandbox.schema_guide import GUIDE_DESCRIPTIONS

    return frozenset(GUIDE_DESCRIPTIONS.get(doc_class) or ())


def _narrow(base: Mapping[str, Any], entry: Mapping[str, Any], *, guide: bool, curated: frozenset[str] = frozenset()
            ) -> dict[str, Any]:
    schema = copy.deepcopy(dict(base))
    properties: dict[str, Any] = schema.setdefault("properties", {})
    required = list(schema.get("required") or [])
    strict = set(required) >= set(properties)
    dropped = set(entry.get("drop") or ())
    for name in dropped:
        properties.pop(name, None)
    required = [name for name in required if name not in dropped]
    guides = entry.get("guide") or {}
    for name, spec in (entry.get("add") or {}).items():
        added = _added_property(spec)
        if isinstance(guides.get(name), str) and guides[name].strip():
            # An added field has no vendored description: its registry guide text is its
            # definition, with or without job.schema_guide.
            added["description"] = guides[name]
        if spec.get("after") in properties:  # a sandbox schema extension keeps its upstream position
            properties = schema["properties"] = _insert_after(properties, spec["after"], name, added)
        else:
            properties[name] = added
        if strict and name not in required:
            required.append(name)
    if guide:
        _apply_guide(properties, entry.get("guide"), curated)
    schema["required"] = required
    return schema


def _apply_guide(properties: dict[str, Any], guides: Mapping[str, str] | None, curated: frozenset[str]) -> None:
    """``job.schema_guide``: the subclass registry's guide text replaces the description of a field the schema
    carries, except one whose curated ``schema_guide`` text already stands. Shared by the subclass and core schemas."""
    for name, text in (guides or {}).items():
        if name in properties and name not in curated and isinstance(properties[name], dict):
            properties[name]["description"] = text


def _confident(confidence: Any, low: float | None) -> bool:
    """A finite numeric confidence at or above ``low``; anything else (missing, NaN, text) falls back."""
    if isinstance(confidence, bool):
        return False
    try:
        value = float(confidence)
    except (TypeError, ValueError):
        return False
    return math.isfinite(value) and (low is None or value >= float(low))


def choose_schema(
    doc_class: str,
    subclass: str | None,
    confidence: float | None,
    base: dict,
    lists: Mapping[str, Any],
    *,
    low: float | None,
    guide: bool,
    merger_drop: Iterable[str] = frozenset(),
) -> tuple[dict, str]:
    """Return ``(schema, reason)``; on fallback ``schema is base``. ``base`` is never mutated.

    ``merger_drop`` (``job.merger.subclass_fields``, phase 5 part 2) also drops those fields on the
    confident-subclass path only (reason ``subclass+merger``); the fallbacks keep every field.
    """
    sub = str(subclass or "").strip()
    entry = ((lists.get("classes") or {}).get(doc_class) or {}).get(sub)
    if sub in FALLBACK_SUBCLASSES or entry is None:
        return base, "fallback:unknown"
    if not _confident(confidence, low):
        return base, "fallback:low_confidence"
    schema = _narrow(base, entry, guide=guide, curated=_curated(doc_class) if guide else frozenset())
    extra = frozenset(merger_drop) & set(schema.get("properties") or {})
    if not extra:
        return schema, "subclass"
    schema["properties"] = {k: v for k, v in schema["properties"].items() if k not in extra}
    schema["required"] = [k for k in schema.get("required") or () if k not in extra]
    return schema, "subclass+merger"


#: Not entity fields: a class's one clause track stays requested, and scored as its own unit, in core mode.
#: The vendored contract schema also carries ``maud_clauses``, which every contract subclass entry drops,
#: so a core run must not ask for it; other classes carry no track.
CLAUSE_FIELDS: dict[str, frozenset[str]] = {
    "contract": frozenset({"cuad_clauses"}),
    "merger_agreement": frozenset({"maud_clauses"}),
}


def core_schema(base: Mapping[str, Any], doc_class: str, names: frozenset[str], *,
                guides: Mapping[str, str] | None = None,
                types: Mapping[str, str] | None = None,
                guide_text: Mapping[str, str] | None = None,
                curated: frozenset[str] = frozenset()) -> dict[str, Any]:
    """HF-064: the class schema restricted to the core ``names`` (``base`` is never mutated).

    Keeps the trace keys (``_restrict``) and the class's own clause track (``CLAUSE_FIELDS``). A core field the
    class schema lacks is added the way :func:`_narrow` adds one: a sandbox schema extension field
    (merger ``agreement_date``, after its upstream anchor; HF-023 never asks for it on a fallback) and a
    subclass add-on the vendored schema does not carry (a corporate indenture's ``trustee``, which the
    corporate composer builds from the Dojo registry). ``guides`` holds a definition for such a field and
    ``types`` its core-list type (``entity_list:name`` is a list of strings, every other type a string).
    ``guide_text`` is the confident subclass's ``job.schema_guide`` text (``curated`` fields keep their own):
    every core field then reads as it does in the guided non-core subclass schema (:func:`_apply_guide`).
    """
    from mailroom_sandbox import schema_extensions

    base_properties = base.get("properties") or {}
    strict = set(base.get("required") or ()) >= set(base_properties)
    schema = _restrict(base, frozenset(names) | (CLAUSE_FIELDS.get(doc_class, frozenset()) & set(base_properties)))
    properties = schema["properties"]
    required = list(schema.get("required") or [])
    anchors = {ext.name: (ext.type, ext.after) for ext in schema_extensions.extension_fields(doc_class)}
    missing = [n for n in anchors if n in names] + sorted(n for n in names if n not in anchors)
    for name in missing:
        if name in properties:
            continue
        kind, after = anchors.get(name) or ((types or {}).get(name) or "", None)
        added = _added_property({"type": kind})
        if isinstance((guides or {}).get(name), str) and guides[name].strip():
            added["description"] = guides[name]
        if after in properties:
            properties = schema["properties"] = _insert_after(properties, after, name, added)
        else:
            properties[name] = added
        if strict and name not in required:
            required.append(name)
    if guide_text:
        _apply_guide(properties, guide_text, curated)
    if "required" in schema or required:
        schema["required"] = required
    return schema


def _extension_guides(lists: Mapping[str, Any], doc_class: str) -> dict[str, str]:
    """The registry guide text of the class's schema extension fields (the first subclass that has one)."""
    from mailroom_sandbox import schema_extensions

    out: dict[str, str] = {}
    for entry in ((lists.get("classes") or {}).get(doc_class) or {}).values():
        for name in schema_extensions.field_types(doc_class):
            text = (entry.get("guide") or {}).get(name)
            if name not in out and isinstance(text, str) and text.strip():
                out[name] = text
    return out


def choose_core_schema(
    doc_class: str,
    subclass: str | None,
    confidence: float | None,
    base: dict,
    core: Mapping[str, Any],
    *,
    low: float | None,
    guides: Mapping[str, str] | None = None,
    lists: Mapping[str, Any] | None = None,
    guide: bool = False,
) -> tuple[dict, str, bool]:
    """HF-064 (``job.core_fields``): ``(schema, reason, confident)`` for a core-only extraction.

    A confident listed subclass gets the class core plus its add-on; every fallback (missing, ``unknown``,
    ``other`` or unlisted subclass, low or missing confidence) gets the class core alone, never the full
    class schema. A class the core list does not carry keeps the class schema itself (``core:unlisted_class``),
    so a missing list entry cannot silently narrow it. ``confident`` is whether the subclass was applied.
    ``guide`` (``job.schema_guide`` active for the class) puts the subclass's guide text from ``lists`` on the
    core fields of a confident choice, as :func:`choose_schema` does; a fallback keeps the class schema's text.
    """
    from mailroom_sandbox.core_fields import core_field_names

    entry = (core.get("classes") or {}).get(doc_class)
    if entry is None:
        return base, "core:unlisted_class", False
    sub = str(subclass or "").strip()
    if sub in FALLBACK_SUBCLASSES or sub not in (entry.get("subclasses") or {}):
        why, confident = "unknown", False
    elif not _confident(confidence, low):
        why, confident = "low_confidence", False
    else:
        why, confident = "", True
    names = core_field_names(core, doc_class, sub, confident=confident)
    evidence = {**entry["core"], **((entry["subclasses"].get(sub) or {}).get("add") or {})}
    guide_text = None
    if guide and confident:
        guide_text = (((lists or {}).get("classes") or {}).get(doc_class) or {}).get(sub, {}).get("guide")
    schema = core_schema(base, doc_class, names, guides=guides,
                         types={name: ev.get("type") or "" for name, ev in evidence.items()},
                         guide_text=guide_text, curated=_curated(doc_class) if guide_text else frozenset())
    return schema, "core:subclass" if confident else f"core:fallback:{why}", confident


def state_class(state: Mapping[str, Any]) -> tuple[str, Any]:
    """``(extract class, subclass)`` the extraction of a graph state (or a stored pipeline result) is set up for.

    The class is the document type resolved to its extraction class; the subclass is a contract's
    ``contract_subtype`` and every other class's ``doc_subclass``. :func:`record_choice` and the rescore
    of a core field set (:func:`core_requested_for`) read the state through this one function.
    """
    from pipeline.config import resolve_extract_class

    doc_type = str(state.get("doc_type") or "")
    doc_class = resolve_extract_class(doc_type) or doc_type
    return doc_class, state.get("contract_subtype") if doc_class == "contract" else state.get("doc_subclass")


def core_request(doc_class: str, subclass: Any, confidence: Any, base: dict, core: Mapping[str, Any], *,
                 lists: Mapping[str, Any] | None = None, guide: bool = False,
                 low_for: Callable[[str], float | None] | None = None) -> tuple[dict, str, bool]:
    """HF-064: ``(schema, reason, confident)`` of a core run's request for one document.

    The one place the confident rule is applied (not a fallback subclass, listed, confidence at or above
    the class's ``low`` band), an unlisted class gets its full base schema (``core:unlisted_class``) and the
    class keeps its one clause track. ``lists`` and ``guide`` (``job.subclass_field_lists`` and
    ``job.schema_guide``) only add guide text, never a field, so a caller that needs the field set alone
    (the rescore) may leave them out. ``low_for`` gives the class's ``low`` band (default: the active
    taxonomy's, :func:`low_band`); a rescore passes the source run's locked band. Used by :func:`record_choice`
    and :func:`core_requested_for`.
    """
    low = (low_for or low_band)(doc_class)
    return choose_core_schema(doc_class, subclass, confidence, base, core, low=low,
                              guides=None if lists is None else _extension_guides(lists, doc_class),
                              lists=lists, guide=guide)


def requested_fields(schema: Mapping[str, Any]) -> list[str]:
    """The extraction fields a schema sent asks for: its sorted properties minus the trace keys."""
    return sorted(set(schema.get("properties") or {}) - _KEEP_META)


def core_requested_for(state: Mapping[str, Any], core: Mapping[str, Any], *,
                       low_for: Callable[[str], float | None] | None = None) -> list[str] | None:
    """The field set a live core run would have recorded for this state, or None (no record).

    ``state`` is a graph state or a stored pipeline result (``doc_type``, ``contract_subtype`` or
    ``doc_subclass``, ``classification_confidence``). None for a class with no specialist schema, where
    :func:`record_choice` writes no record either. ``low_for``: as in :func:`core_request`.
    """
    from langchain_agents.specialist_agents import SPECIALIST_SCHEMAS

    doc_class, subclass = state_class(state)
    base = SPECIALIST_SCHEMAS.get(doc_class)
    if base is None:
        return None
    schema, _, _ = core_request(doc_class, subclass, state.get("classification_confidence"), base, core,
                                low_for=low_for)
    return requested_fields(schema)


def low_band(doc_class: str) -> float | None:
    """The class's ``low`` confidence band from the vendored taxonomy config."""
    from pipeline.config import get_confidence_thresholds

    value = get_confidence_thresholds(doc_class).get("low")
    return None if value is None else float(value)


def activate(lists: Mapping[str, Any] | None = None, *, sha256: str, guide: Any, note: bool = False,
             core: Mapping[str, Any] | None = None) -> None:
    """Turn the switch on for this process; refuses a field list that differs from the lock's.

    ``guide`` is the ``job.schema_guide`` value: the registry guide text is applied to the classes
    it names (``schema_guide.guide_classes``). ``note`` (``job.subclass_field_note``) also appends :func:`field_note` to the system prompt of
    a specialist sent a narrowed subclass schema.

    Without ``lists`` the committed file is read once, and the lists come from the same bytes the
    sha is taken of, so a file replaced between a parse and a hash cannot pass the lock check.

    ``core`` (``job.core_fields``) is the parsed core field list, already checked against the lock by
    the caller (``runtime.activate`` compares the sha of the bytes it was parsed from); None: full schemas.
    """
    from mailroom_sandbox import subclass_fields

    global _ACTIVE
    if lists is None:
        lists, actual = subclass_fields.read_field_lists()
    else:
        actual = subclass_fields.field_lists_sha256()
    if sha256 != actual:
        raise RuntimeError(
            f"job.subclass_schemas: the subclass field list changed after the run was locked "
            f"(locked {sha256[:12] or 'nothing'}, now {actual[:12]}); re-run preflight")
    with _LOCK:
        _ACTIVE = {"lists": copy.deepcopy(dict(lists)), "guide": guide_classes(guide), "note": bool(note),
                   "core": copy.deepcopy(dict(core)) if core is not None else None}


def deactivate() -> None:
    global _ACTIVE
    with _LOCK:
        _ACTIVE = None
    _PENDING.set(None)


def active() -> bool:
    return _ACTIVE is not None


def core_lists() -> Mapping[str, Any] | None:
    """The core field list of a ``job.core_fields`` run (None: full schemas, or nothing activated)."""
    return _ACTIVE.get("core") if _ACTIVE else None


def core_marker() -> str | None:
    """The version of the active core list (``v1``, ``v2``): the marker a core row's record carries."""
    from mailroom_sandbox.core_fields import list_version

    core = core_lists()
    return None if core is None else list_version(core)


def note_active() -> bool:
    return bool(_ACTIVE and _ACTIVE.get("note"))


def field_note(doc_class: str, subclass: str, base: Mapping[str, Any], schema: Mapping[str, Any]) -> str | None:
    """``job.subclass_field_note``: the block appended after a specialist's (frozen) system prompt.

    The promoted prompts are class-level text written before subclass schemas; some name fields
    the subclass schema no longer requests (the MAUD merger prompt sends consideration language to
    ``subject_matter`` or ``keywords``, which every non-fallback merger subclass drops). The strict schema stops
    a dropped field being written, not its content moving into a field that is still requested.
    The note is built from the two schemas only, so it follows the committed field lists. None
    when the field sets are equal (a fallback, or a subclass that drops and adds nothing).
    """
    base_fields = list((base.get("properties") or {}))
    fields = list((schema.get("properties") or {}))
    dropped = [name for name in base_fields if name not in fields]
    added = [name for name in fields if name not in base_fields]
    if not (dropped or added):
        return None
    lines = ["SUBCLASS FIELDS",
             f"This document was sorted as {doc_class} / {subclass}; the response schema lists the fields "
             "to fill for it."]
    if dropped:
        lines.append("Not requested for this subclass: " + ", ".join(f"`{n}`" for n in dropped)
                     + ". Where the instructions above ask for any of these, leave that content out; "
                     "never move it into another field.")
    if added:
        lines.append("Requested for this subclass in addition to the class fields: "
                     + ", ".join(f"`{n}`" for n in added) + " (see each field's description in the schema).")
    return "\n".join(lines)


@contextlib.contextmanager
def fields_only(names: Iterable[str]) -> Iterator[None]:
    """Phase 4 (HF-027): the extraction set up inside asks only for ``names`` (plus metadata)."""
    token = _ONLY.set(frozenset(str(n) for n in names))
    try:
        yield
    finally:
        _ONLY.reset(token)


def _restrict(schema: Mapping[str, Any], names: frozenset[str]) -> dict[str, Any]:
    out = copy.deepcopy(dict(schema))
    keep = names | _KEEP_META
    out["properties"] = {k: v for k, v in (out.get("properties") or {}).items() if k in keep}
    if "required" in out:
        out["required"] = [k for k in out.get("required") or () if k in out["properties"]]
    return out


def core_requested(doc_class: str) -> frozenset[str] | None:
    """HF-064: the extraction fields a core run asks for on this document (None: nothing to narrow).

    The record :func:`_record_requested` wrote at set-up. Without one (no document scope, or a set-up
    that did not run) the class core and clause track, as a fallback gets, so a core run never sends a
    full schema. None while ``job.core_fields`` is off, and for a class the core list does not carry,
    which keeps its whole request as the choice path keeps the class schema (``core:unlisted_class``).
    """
    from mailroom_sandbox import schema_extensions
    from mailroom_sandbox.core_fields import core_field_names
    from mailroom_sandbox.job import call_guard

    core = core_lists()
    if core is None or doc_class not in (core.get("classes") or {}):
        return None
    scope = call_guard.scope()
    record = None if scope is None else scope.get(schema_extensions.REQUESTED_KEY)
    if isinstance(record, (list, tuple)):
        return frozenset(str(name) for name in record)
    return core_field_names(core, doc_class, None, confident=False) | CLAUSE_FIELDS.get(doc_class, frozenset())


def core_restrict(schema: Mapping[str, Any], doc_class: str, *, record: bool = False) -> Any:
    """HF-064: ``schema`` restricted to the document's requested fields (:func:`core_requested`) and the trace keys.

    Returns ``schema`` itself while ``job.core_fields`` is off, so a full-schema run is untouched, and for a
    class the core list does not carry. For the paths that build their own request rather than take the
    chosen schema: the corporate composer and the merger gap retry. ``record`` (the composer, whose request
    is the one the specialist is sent) makes the returned schema's fields the document's requested record in
    a core run, so the record is exactly what was sent.
    """
    if core_lists() is None:
        return schema
    names = core_requested(doc_class)
    out = schema if names is None else _restrict(schema, names)
    if record:
        _record_requested(doc_class, out)
    return out


def composed_schema(base: Mapping[str, Any], schema: dict[str, Any],
                    definitions: Mapping[str, str] | None = None) -> dict[str, Any]:
    """Record a dedicated composer's factual fields and honor a field-only retry.

    Corporate schemas retain empty-only core slots for transport compatibility. They
    cannot carry extracted facts, so the judge must not request or correct them.
    Review the complete extraction even when this call re-reads only a few fields.
    ``definitions`` describes, in the recorded review only, a field the composed schema leaves
    undescribed (HF-041's field contract); the returned request schema is unchanged.
    """
    factual = copy.deepcopy(schema)
    factual["properties"] = {
        name: spec for name, spec in schema.get("properties", {}).items()
        if not (spec.get("type") == "null"
                or ("enum" in spec and all(v in (None, "", [], {}) for v in spec["enum"]))
                or ("array" in ([spec.get("type")] if isinstance(spec.get("type"), str) else spec.get("type", []))
                    and spec.get("maxItems") == 0))
    }
    for name, text in (definitions or {}).items():
        spec = factual["properties"].get(name)
        if isinstance(spec, Mapping) and not spec.get("description"):
            factual["properties"][name] = {**spec, "description": text}
    _record_review(base, factual, sent=schema)
    only = _ONLY.get()
    return schema if only is None else _restrict(schema, only)


def record_choice(state: Mapping[str, Any]) -> None:
    """HF-023: pick the schema for the extraction ``extract_node`` is about to run."""
    from mailroom_sandbox import merger_extract, merger_reads

    merger_extract.note_choice(None)
    _record_extensions(None, None)
    _record_requested(None, None)
    _clear_replies()  # here, not in _record_requested: the corporate composer re-records per window
    cfg, only = _ACTIVE, _ONLY.get()
    if cfg is None and only is None:
        _PENDING.set(None)
        return
    from langchain_agents.specialist_agents import SPECIALIST_SCHEMAS

    doc_class, subclass = state_class(state)
    base = SPECIALIST_SCHEMAS.get(doc_class)
    if base is None:
        _PENDING.set(None)
        return
    merger = doc_class == "merger_agreement"
    schema, note, reason, confident = base, None, "off", False
    core = None if cfg is None else cfg.get("core")
    if core is not None:
        # HF-064: the core list replaces the subclass list's choice; the merger's own field narrowing
        # (job.merger.subclass_fields) is refused beside it, so no drop applies here.
        schema, reason, confident = core_request(
            doc_class, subclass, state.get("classification_confidence"), base, core,
            lists=cfg["lists"], guide=doc_class in cfg["guide"])
        _log.info("core schema for %s: %s/%s -> %s", state.get("doc_id"), doc_class, subclass, reason)
        if cfg.get("note") and schema is not base:
            note = field_note(doc_class, str(subclass or "").strip(), base, schema)
    elif cfg is not None:
        drop = frozenset()
        if merger and merger_reads.on("subclass_fields"):
            from mailroom_sandbox import merger_tables

            drop = merger_tables.dropped_fields(subclass)
        schema, reason = choose_schema(doc_class, subclass, state.get("classification_confidence"), base,
                                       cfg["lists"], low=low_band(doc_class), guide=doc_class in cfg["guide"],
                                       merger_drop=drop)
        _log.info("subclass schema for %s: %s/%s -> %s", state.get("doc_id"), doc_class, subclass, reason)
        if cfg.get("note") and schema is not base:
            note = field_note(doc_class, str(subclass or "").strip(), base, schema)
        confident = reason.startswith("subclass")
    _record_extensions(doc_class, schema)
    _record_requested(doc_class, schema)
    if merger:
        sub = str(subclass or "").strip() or None
        merger_extract.note_choice(merger_extract.Choice(sub, sub if confident else None))
    if only is not None:
        # The judge still reviews the whole (merged) extraction against the subclass schema.
        _PENDING.set((base, _restrict(schema, only), schema, note))
        return
    _PENDING.set(None if schema is base else (base, schema, schema, note))


def _record_extensions(doc_class: str | None, schema: Mapping[str, Any] | None) -> None:
    """Record, in the document's call-guard scope, the sandbox schema extension fields asked for.

    ``schema`` is the whole schema chosen for the extraction (before a field-only retry narrows the
    request; the merged extraction is reviewed and scored on it). Written for a class with extension
    fields only, as a list (empty on a fallback, which keeps the vendored class schema); cleared at
    every set-up, so a re-extraction of another class leaves no stale record. ``eval.runners`` stores
    it on the pipeline result (``schema_extensions.RECORD_KEY``), where SHF-025 reads it.
    """
    from mailroom_sandbox import schema_extensions
    from mailroom_sandbox.job import call_guard

    scope = call_guard.scope()
    if scope is None:
        return
    scope.pop(schema_extensions.RECORD_KEY, None)
    names = schema_extensions.field_types(doc_class)
    if names and schema is not None:
        properties = schema.get("properties") or {}
        scope[schema_extensions.RECORD_KEY] = [name for name in names if name in properties]


def _record_requested(doc_class: str | None, schema: Mapping[str, Any] | None) -> None:
    """HF-064: record, in the document's call-guard scope, the extraction fields the schema sent asks for.

    Written only while ``job.core_fields`` is active (with the core list version), for every class and path,
    a fallback and a class the core list does not carry (``schema`` is then the class schema) included:
    the sorted properties of ``schema`` minus the trace keys, with the extraction class it was set up for.
    Cleared at every set-up, so a re-extraction of another class, or a run without the switch, leaves no
    stale record. ``eval.runners`` stores the keys on the pipeline result, where SHF-035 scores a core row
    on exactly these fields, or on its true class's core when the stored class is not the row's class.
    """
    from mailroom_sandbox import schema_extensions
    from mailroom_sandbox.job import call_guard

    scope = call_guard.scope()
    if scope is None:
        return
    for key in (schema_extensions.REQUESTED_KEY, schema_extensions.CORE_KEY, schema_extensions.CLASS_KEY):
        scope.pop(key, None)
    if doc_class is None or schema is None or core_lists() is None:
        return
    scope[schema_extensions.REQUESTED_KEY] = requested_fields(schema)
    scope[schema_extensions.CORE_KEY] = core_marker()
    scope[schema_extensions.CLASS_KEY] = doc_class


def recorded_extensions(doc_class: str | None) -> frozenset[str] | None:
    """The class's sandbox schema extension fields this document's extraction was asked for.

    Read from the call-guard scope record :func:`_record_extensions` writes at set-up (the record
    SHF-025 scores from), so the judges expect, and define, an extension field exactly when the
    specialist was asked for it. ``None`` outside a document scope, or when no record was written
    (a class without extension fields, or a set-up that did not run): callers keep their own list.
    """
    from mailroom_sandbox import schema_extensions
    from mailroom_sandbox.job import call_guard

    scope = call_guard.scope()
    record = None if scope is None else scope.get(schema_extensions.RECORD_KEY)
    if not isinstance(record, (list, tuple)):
        return None
    return frozenset(str(name) for name in record) & frozenset(schema_extensions.field_types(doc_class))


#: Specialists whose ``extract`` a corporate-schema hotfix may wrap (PR #425 composes its own
#: corporate request schema there); when one does, that hotfix owns the schema.
_COMPOSED_BY_OWN_HOTFIX = frozenset({"CorporateRecordsSpecialist"})


def _hotfix_mark() -> str:
    from mailroom_sandbox.vendor_hotfixes import _MARK

    return _MARK


def _composed_elsewhere(cls: type) -> bool:
    return cls.__name__ in _COMPOSED_BY_OWN_HOTFIX and bool(getattr(getattr(cls, "extract", None), _hotfix_mark(), None))


def bind_choice(agent: Any) -> None:
    """HF-023: give the extraction's specialist instance the recorded schema (consumed once).

    The instance-level ``_call_structured`` swaps ``json_schema`` only when it is the class
    schema object, then calls the class method (read-range observer, sampling, vendored call),
    so the swap holds for every chunk window of this agent and never reaches another agent.
    """
    choice = _PENDING.get()
    _PENDING.set(None)
    _record_review(None)
    if choice is None:
        return
    base, schema, review, note = choice
    cls = type(agent)
    if _composed_elsewhere(cls):
        _log.info("subclass schema for %s left to %s on %s.extract", getattr(agent, "doc_id", None) or "extraction",
                  getattr(cls.extract, _hotfix_mark(), None), cls.__name__)
        if note and core_lists() is not None:
            # HF-064: the composer sends only the requested fields, but its prompt and subclass guidance
            # still name fields a core run never asks for; the note says so, as on every other specialist.
            # A full-schema run's corporate prompt is unchanged.
            _append_note(agent, note)
        if core_lists() is not None:
            _observe_replies(agent, cls)
        return
    _record_review(None if review is base else base, review)
    if getattr(agent, "schema", None) is base:
        # LangChain specialists also normalize and score evidence confidence on self.schema:
        # with the class schema there, every dropped field would count as "not found".
        agent.schema = schema

    @functools.wraps(cls._call_structured)
    def _call_structured(*args: Any, **kwargs: Any) -> Any:
        if kwargs.get("json_schema") is base:
            kwargs["json_schema"] = schema
        elif len(args) >= 2 and args[1] is base:  # (user_message, json_schema, ...)
            args = (args[0], schema, *args[2:])
        reply = cls._call_structured(agent, *args, **kwargs)  # resolved per call: observer, sampling
        _record_reply(reply)
        return reply

    agent._call_structured = _call_structured
    if note:
        _append_note(agent, note)


def _observe_replies(agent: Any, cls: type) -> None:
    """Record the reply keys of a specialist whose own hotfix builds the request (the corporate composer).

    Bound to ``agent`` (a method, not a plain function): the LangChain composer re-binds a bound
    ``_call_structured`` to its per-call copy, so the call, and the usage it records, land on that copy, which
    the composer copies back afterwards.
    """
    def _call_structured(self: Any, *args: Any, **kwargs: Any) -> Any:
        reply = cls._call_structured(self, *args, **kwargs)  # resolved per call, as above
        _record_reply(reply)
        return reply

    agent._call_structured = types.MethodType(functools.wraps(cls._call_structured)(_call_structured), agent)


def _clear_replies() -> None:
    from mailroom_sandbox import schema_extensions
    from mailroom_sandbox.job import call_guard

    scope = call_guard.scope()
    if scope is not None:
        scope.pop(schema_extensions.REPLIED_KEY, None)


def _record_reply(reply: Any) -> None:
    """Core run: add a structured reply's top-level keys to the document's reply record (``REPLIED_KEY``).

    A parse failure adds nothing (its ``_raw``/``_parse_error`` keys are the agent's, not the model's). Written
    only while ``job.core_fields`` is active, so a full-schema run's result is unchanged.
    """
    from mailroom_sandbox import schema_extensions
    from mailroom_sandbox.job import call_guard

    scope = call_guard.scope()
    if scope is None or core_lists() is None or not isinstance(reply, Mapping) or reply.get("_parse_error"):
        return
    seen = set(scope.get(schema_extensions.REPLIED_KEY) or ())
    scope[schema_extensions.REPLIED_KEY] = sorted(seen | {str(key) for key in reply})


def _append_note(agent: Any, note: str) -> None:
    """``job.subclass_field_note``: this instance's default system prompt ends with ``note``.

    The note is added to the method the vendored call falls back to when the caller passes no
    ``system_prompt`` (no specialist passes one): ``augmented_system_prompt()`` for LangChain
    specialists (prompt, skills, tools, memory), ``system_prompt()`` for the legacy ``agents`` family
    (which appends its skill text later, in ``_call_llm``). The call's arguments are left alone, because
    the floor-read observer measures a caller-passed ``system_prompt`` as request text. The promoted
    prompt stays the head; only this one document's specialist instance is changed.
    """
    name = "augmented_system_prompt" if callable(getattr(type(agent), "augmented_system_prompt", None)) \
        else "system_prompt"
    if name == "system_prompt" and core_lists() is not None \
            and callable(getattr(type(agent), "system_prompt_with_skills", None)):
        # HF-064: in a core run the legacy family's ``_call_llm`` appends the skill reference (the full class
        # field table) after ``system_prompt()``, so a note there was followed by every field it says not to
        # fill. The note goes after the skill text instead, as on the LangChain specialists. A full-schema
        # run's subclass note keeps its place, so its prompt bytes are unchanged.
        name = "system_prompt_with_skills"
    default = getattr(agent, name)

    @functools.wraps(default)
    def with_note(*args: Any, **kwargs: Any) -> str:
        return f"{default(*args, **kwargs)}\n\n{note}"

    setattr(agent, name, with_note)


# --- HF-024: the judge and the arbiter see the fields the extraction was asked for ----------

_REVIEW_KEY = "subclass_schema"
_FIELD_LINE = re.compile(r"^  - ([A-Za-z0-9_]+):")


def _record_review(base: Mapping[str, Any] | None, schema: Mapping[str, Any] | None = None, *,
                   sent: Mapping[str, Any] | None = None) -> None:
    """Keep the document's dropped, added and re-described fields in its call-guard scope.

    ``describe`` holds a retained field's description when the subclass schema changed it (the
    subclass guide), so HF-041's field contract shows the judge the text the specialist read.
    ``sent`` holds the description of every reviewed field exactly as the request schema the
    specialist was sent gave it (``sent``, else ``schema``): a composer may describe a field in the
    review only (``composed_schema``'s ``definitions``), and the correcting judge reads what the
    specialist read (``judge_references.specialist_definitions``). Cleared on fallback.
    """
    from mailroom_sandbox.job import call_guard

    scope = call_guard.scope()
    if scope is None:
        return
    if base is None or schema is None:
        scope.pop(_REVIEW_KEY, None)
        return
    before, after = dict(base.get("properties") or {}), dict(schema.get("properties") or {})
    request = dict(((schema if sent is None else sent).get("properties")) or {})

    def text(spec: Any) -> Any:
        return spec.get("description") if isinstance(spec, Mapping) else None

    scope[_REVIEW_KEY] = {"drop": sorted(set(before) - set(after)),
                          "add": {name: after[name] for name in sorted(set(after) - set(before))},
                          "describe": {name: text(after[name]) for name in sorted(set(before) & set(after))
                                       if text(after[name]) and text(after[name]) != text(before[name])},
                          "sent": {name: text(request[name]) for name in sorted(after)
                                   if name in request and text(request[name])}}


def _review() -> Mapping[str, Any] | None:
    from mailroom_sandbox.job import call_guard

    scope = call_guard.scope()
    return None if scope is None else scope.get(_REVIEW_KEY)


def review_fields(fields: dict) -> dict:
    """HF-024: an extraction as the judge, arbiter and retry summary see it, without dropped fields."""
    review = _review()
    if not review:
        return fields
    dropped = set(review.get("drop") or ())
    return {k: v for k, v in fields.items() if k not in dropped}


def review_field_list(text: str) -> str:
    """HF-024: the judge's expected-field list without dropped fields, with added ones."""
    review = _review()
    if not review or not isinstance(text, str):
        return text
    dropped = set(review.get("drop") or ())
    lines = [line for line in text.split("\n")
             if not ((m := _FIELD_LINE.match(line)) and m.group(1) in dropped)]
    for name, spec in (review.get("add") or {}).items():
        kind = spec.get("type") if isinstance(spec, Mapping) else None
        lines.append(f"  - {name}: {'list' if kind == ['array', 'null'] else 'str'} | None")
    return "\n".join(lines)
