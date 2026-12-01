# Spec: merger `agreement_date` (MergerAgreementExtraction v3)

A change request for the two repositories that own the merger schema. This repository cannot
make it: `vendor/` is a byte-identical snapshot, and a new scored field is not a scoring hotfix.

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

## Changes by repository

### `llm-dojo-scoring` (scoring schema; ship first)

- `schemas/doc_classes.py`: add `"agreement_date": "date"` to the `merger_agreement` fields.
- `schemas/maud_schema.py`: add the field, its description and prompt descriptor to
  `MergerAgreementExtraction`; bump it to v3 and update the JSON schema and field-count checks.
- Field status: an extraction status (not `pending_annotation`), so subclass schemas keep it.
- Score changelog entry: merger headlines gain one scored field; scores before and after the
  bump are not comparable.

### `llm-mailroom` (pipeline; ship with or after the Dojo release)

- `src/schemas/documents.py`: `agreement_date: str | None = None` on
  `MergerAgreementExtraction`.
- `src/langchain_agents/prompts.py`, `MERGER_AGREEMENT_SPECIALIST_PROMPT`: ask for
  `agreement_date` with the definition above, and state that `effective_date` is null only when
  the agreement states no complete calendar Effective Date. Keep a stated date even when the
  merger takes effect on a filing.
- `src/config/taxonomy.yaml` and `observability/extraction_gt.py`: add the field wherever the
  merger field list is enumerated.

### `local-mailroom-sandbox` (after both ship; one PR)

1. Refresh `vendor/` (`/vendor-sync`) and move `_VENDOR_PINS` and `requirements/dojo-release.txt`.
2. Move `agreement_date` from `gold_labels.PENDING_SCHEMA_FIELDS` to
   `TARGET_FIELDS["merger_agreement"]["tier1"]`, add it to the guide's merger table (17 direct
   fields) and update the tests that pin 16.
3. Rebuild the overlay, registry, subclass fields, judge pool and release; the labels already in
   the catalog then export without relabeling.
4. Add the builder rule that reads the preamble date into `agreement_date` (the rule that used to
   fill `effective_date`), and check SHF-020's field count.
5. Stage a new cut, then re-baseline: the registry hash changes, so existing run locks refuse to
   resume, and merger scores are not comparable across the change.

## What exists today

- The label gate admits merger `agreement_date` as a pending-schema field. It is kept out of the
  overlay, so nothing scores it.
- 43 dev labels are in the catalog (two agreeing readings each, with quotes), from the documents
  whose `effective_date` held the signing date.
- Remaining dev mergers can be labeled the same way at any time; the field is in the preamble.

## Deferred

A structured termination-fee field (amount with condition) and advisors or counsel split by side.
Both showed up in review holds, but there are too few labels yet to size them.
