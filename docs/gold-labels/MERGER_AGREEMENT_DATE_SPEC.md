# Spec: merger `agreement_date` (MergerAgreementExtraction v3)

The merger signing-date field. This repository applies it now, through hotfixes and without a
`vendor/` edit or refresh. The two repositories that own the merger schema still have to ship it;
the hotfixes retire at the vendor refresh that brings it in.

## Why

The merger schema has `effective_date` and `effective_time` but nowhere to put the date the
agreement is signed. Extractors and rule-based builders filled `effective_date` with the
"dated as of" date instead: the rc.7 audit found 113 such cells, and the 2026-11-30 dev truth
audit confirmed 43 of 43 reviewed dev cells were signing dates. The owner ruled the same day
that a signing date is not the Effective Date. Those cells are now documented absences, which
leaves `effective_date` null on about 84% of labeled mergers and the most reliably stated date
in the document unscored. Contracts already carry `agreement_date`; mergers should too.

## The field

| Property | Value |
|---|---|
| Name | `agreement_date` |
| Scoring type | `date` |
| Model type | `str \| None`, default `None` |
| Applies to | every merger subclass |
| Definition | The date the merger agreement itself is dated, made, entered into or executed ("dated as of"), `YYYY-MM-DD`. For an amended and restated agreement, the restated agreement's own date. Never the Effective Date, Outside Date or a filing date. Null when no complete calendar date is stated. |
| Position | After `signatories`, before `effective_date` (the contract schema's order) |

`effective_date` keeps its meaning: the calendar date the merger takes effect, only when the
agreement states one.

## How the sandbox applies it today

The field is declared once, in `mailroom_sandbox.schema_extensions` (name, scoring type, the
field it follows). Every layer reads that declaration:

| Layer | What happens | Where |
|---|---|---|
| Labels | A tier-1 target on every merger subclass, typed `date` by the label gate. The near-gold overlay exports it; the label-repaired release and the staged cut carry it as a cell on all 152 mergers (43 labeled). | `gold_labels`, `scripts/gold_labels.py overlay`, `build_label_repaired.py`, `scripts/stage_label_overlay.py` |
| Registry | Status `sandbox_extension`, type `date`, on every merger subclass. The field lists carry it as an `add` with its position and the guide text. | `config/extraction/subclass_schemas.json`, `config/extraction/subclass_extraction_fields.json` |
| Extraction | HF-023 adds it to a confident subclass's request schema, after `signatories`, with the guide text as its description. The vendored model ignores the extra key, so no new pipeline hotfix is needed. | `subclass_extraction` |
| Scoring | SHF-025 scores it as a date on the headline. `raw_dojo` never scores it. | `scoring_hotfixes`, [doc](../scoring-hotfixes.md) |

Limits of the hotfix path:

- **Fallback extractions are not asked.** A merger whose subclass is `other`, unknown or below
  the confidence floor, and any run without `job.subclass_schemas` (isolated specialist tasks
  included), keeps the vendored class schema, which has no such field. SHF-025 leaves the field
  unscored there and names it `schema_extension_not_requested` under `subclass_unscored`. A
  core-only run (`job.core_fields`, HF-064) is the exception: `agreement_date` is in the merger
  class core, so its fallbacks are asked for it too.
- **Unlabeled rows do not change.** The field is scored only where the truth labels it (a value
  or a documented absence) and the prediction carries the key. 109 of the 152 release cells are
  unlabeled.
- **No builder rule.** The release builder does not read the preamble date into the field; the
  43 values are the catalog's reviewed labels.
- **No live measurement.** Extraction of the field by a real model has not been run.
- **Not comparable across the change.** Merger headlines on labeled rows gain a scored field, and
  the field-list hash and the scoring-hotfix fingerprint both change, so a run lock made before
  the change refuses to resume.

## What remains upstream

### `llm-dojo-scoring` (scoring schema; ship first)

Filed as [Exios66/llm-dojo-scoring#194](https://github.com/Exios66/llm-dojo-scoring/issues/194).

- `schemas/doc_classes.py`: add `"agreement_date": "date"` to the `merger_agreement` fields.
- `schemas/maud_schema.py`: add the field, its description and prompt descriptor to
  `MergerAgreementExtraction`; bump it to v3 and update the JSON schema and field-count checks.
- Field status: an extraction status (not `pending_annotation`), so subclass schemas keep it.
- Score changelog entry: merger headlines gain one scored field; scores before and after the
  bump are not comparable.

### `llm-mailroom` (pipeline; ship with or after the Dojo release)

Filed as [Exios66/llm-mailroom#323](https://github.com/Exios66/llm-mailroom/issues/323).

- `src/schemas/documents.py`: `agreement_date: str | None = None` on
  `MergerAgreementExtraction`.
- `src/langchain_agents/prompts.py`, `MERGER_AGREEMENT_SPECIALIST_PROMPT`: ask for
  `agreement_date` with the definition above, and state that `effective_date` is null only when
  the agreement states no complete calendar Effective Date. Keep a stated date even when the
  merger takes effect on a filing.
- `src/config/taxonomy.yaml` and `observability/extraction_gt.py`: add the field wherever the
  merger field list is enumerated.

Both issues were filed on 2026-12-01; the hotfix rows cite them.

## Retiring the hotfixes (the vendor refresh that ships the field; one PR)

1. Refresh `vendor/` (`/vendor-sync`) and move `_VENDOR_PINS` and `requirements/dojo-release.txt`.
2. Delete the `merger_agreement` entry from `schema_extensions.EXTENSIONS`.
   `tests/test_schema_extensions.py` fails while an extension is also in a vendored schema.
3. Retire SHF-025 (its `MergerAgreementExtraction` pin goes stale at the refresh) and its doc
   row. The field stays in `TARGET_FIELDS`; nothing is relabeled.
4. Rebuild the registry, subclass fields, judge pool and release. The field becomes an ordinary
   schema field, so the `add` entries go away and fallback extractions are asked for it too.
5. Stage a new cut and re-baseline: the registry hash changes again, and the raw side starts
   scoring the field.

## Deferred

A builder rule that reads the preamble date into `agreement_date`, a structured termination-fee
field (amount with condition) and advisors or counsel split by side. The last two showed up in
review holds, but there are too few labels yet to size them.
