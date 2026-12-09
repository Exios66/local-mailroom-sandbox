"""Sandbox schema extensions: extraction fields applied here ahead of the vendored schemas.

A field the owner has ruled into a class schema, but that the pinned Dojo and pipeline snapshots
do not carry yet, is declared once here and applied through hotfixes, never by editing
``vendor/``:

* labels: ``gold_labels`` admits it as a target with the type below, the near-gold overlay
  exports it, and the label-repaired release and the staged cut carry it as a cell;
* registry: ``subclass_schemas`` records it for every subclass of the class with the status
  :data:`STATUS`, and ``subclass_fields`` lists it as an ``add`` (type, position and guide text);
* extraction: HF-023 (``subclass_extraction``) adds an ``add`` field to a confident subclass's
  request schema. A fallback extraction keeps the vendored class schema and is not asked for it,
  except in a core-only run (``job.core_fields``, HF-064), whose merger class core includes
  ``agreement_date`` on every path.
  The set-up records which extension fields were asked for (:data:`RECORD_KEY`, stored on the
  pipeline result);
* scoring: SHF-025 (``scoring_hotfixes``) scores it on the headline with its type where that
  record (on older rows, the key's presence) says it was asked. The raw Dojo-pin side never
  scores it.

An entry retires at the vendor refresh that ships the field: delete it here, retire SHF-025 when
no entry is left, and rebuild the registry (``docs/gold-labels/MERGER_AGREEMENT_DATE_SPEC.md``).
This module imports nothing from the package, so the release builder can read it.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass

#: The stored pipeline result key that records the extension fields an extraction was asked for
#: (HF-023 at set-up, empty on a fallback); SHF-025 scores a labelled extension field from it.
RECORD_KEY = "schema_extensions_requested"

#: Core-only extraction (``job.core_fields``; HF-064): the extraction fields of the schema chosen for a
#: document (fallbacks included; the document-level scoring scope, recorded before a ``fields_only`` retry
#: narrows a later call, so not always the schema of the last call), the core list version and the class the
#: request was set up for, all stored on the result. SHF-035 scores a row whose stored class is not its
#: true class on the true class's core, so a sorter error is scored (a label the extraction did not fill is
#: a miss; a field both classes share can still match), never an unscored row.
REQUESTED_KEY = "schema_fields_requested"
CORE_KEY = "core_fields"
CLASS_KEY = "schema_fields_class"
#: Core-only extraction: the top-level keys of the specialist's own structured replies for the document's
#: extraction (every chunk window and retry since its last set-up, trace keys included), recorded before
#: the pipeline normalizes or enriches the reply, so form adherence can be read on what the model returned
#: rather than on the padded result. Stored on the result only in a core run.
REPLIED_KEY = "schema_fields_replied"

#: The registry status of an extension field (``dojo_status``): the Dojo pin has no such field,
#: the sandbox scores it. An extraction status, unlike ``absent_from_dojo``.
STATUS = "sandbox_extension"


@dataclass(frozen=True)
class ExtensionField:
    name: str
    type: str  # the Dojo scoring type the field will have upstream
    after: str  # the schema field it follows (its position in the upstream schema)
    upstream: str


#: Per class, in schema order. Merger ``agreement_date`` is the date the agreement is dated or
#: made (the owner's 2026-11-30 ruling: a signing date is not the merger's Effective Date).
EXTENSIONS: dict[str, tuple[ExtensionField, ...]] = {
    "merger_agreement": (
        ExtensionField("agreement_date", "date", "signatories",
                       "MergerAgreementExtraction v3 (Exios66/llm-dojo-scoring#194, "
                       "Exios66/llm-mailroom#323)"),
    ),
}


def extension_fields(doc_class: str | None) -> tuple[ExtensionField, ...]:
    return EXTENSIONS.get(str(doc_class or "").strip(), ())


def field_types(doc_class: str | None) -> dict[str, str]:
    """``{field: scoring type}`` of the class's extension fields (empty for most classes)."""
    return {ext.name: ext.type for ext in extension_fields(doc_class)}


def requested_in(names: Iterable[str]) -> list[str]:
    """The extension fields (of any class) among ``names``, sorted: the :data:`RECORD_KEY` value of a field set.

    A rescore or paired report that installs a field set (:data:`REQUESTED_KEY`) sets the extension
    record from the same set, so SHF-025 does not drop a requested extension field (merger
    ``agreement_date`` on a full run's fallback row, which recorded ``[]``) before SHF-035 scores it.
    """
    known = {ext.name for fields in EXTENSIONS.values() for ext in fields}
    return sorted(known & {str(name) for name in names})


def with_extensions(doc_class: str | None, names: list[str] | tuple[str, ...]) -> list[str]:
    """``names`` with each missing extension field placed after its anchor (at the end without one)."""
    out = list(names)
    for ext in extension_fields(doc_class):
        if ext.name in out:
            continue
        out.insert(out.index(ext.after) + 1 if ext.after in out else len(out), ext.name)
    return out
