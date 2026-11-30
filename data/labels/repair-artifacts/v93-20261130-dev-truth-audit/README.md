# v93-20261130-dev-truth-audit

A **repair** round on the dev split: an audit of labels that were already scored as truth but that
no reader had ever checked against the document. It follows the
[dev entity expansion](../v93-20261130-dev-entity-expansion/README.md) of the same day. Nothing
here is human gold (`use_as_truth: false`); no `heldout`, calibration or pool document was read.

Text: Hub revision `ff4ca546d4346991628c2616ae014afc15e9fe04`. `INDEX.json` records the guide and
queue hashes, the sha256 of every file here and which command read it.

## What was audited, and how

| Scope (dev split) | Cells | Method |
| --- | ---: | --- |
| Insurance claims, all 16 scored fields, Hub labels | 3,664 | Deterministic text check |
| Merger agreements, machine-extracted entity fields (`generated_rule`, `interim_gate`) | 372 | Blind independent reading, then source review of every difference |
| Contracts, single-pass catalog labels (`candidate`, never checked) | 318 | Blind independent check reading, then source review of every difference and every held cell |

A blind reading means the reader was given the document and the field list, not the existing
value, and was barred from `data/labels/`. Readings were compared with the existing value by the
catalog's own agreement rule (`gold_labels.values_agree`). The source reviewer, a different model
from the readers, saw the two values anonymised and shuffled.

## Findings

### Insurance: no correction

Every `claim_number`, `policy_number`, `insurer`, `insured_party`, `date_of_loss`, `date_filed`
and `adjuster` value is in the document text, and every `claimed_amount` matches a dollar figure
in it. Two things are worth knowing and change no score:

- 31 auto claims carry an unrounded `claimed_amount` (for example 6785.647681390898 where the text
  prints $6,785.65). The scorer's one-cent tolerance accepts the printed figure.
- 397 `supporting_documents` items are not in the text (provider identifiers, "repair estimate").
  SHF-018 already leaves out a list item the text does not contain.

Free-text fields (`subject_matter`, `damages_description`, `keywords`) and closed labels were not
audited: a string check cannot judge them.

### Merger agreements: 67 labels corrected

| | Cells |
| --- | ---: |
| Blind reading agrees with the existing value | 258 |
| Differs, sent to source review | 67 |
| Differs, `effective_date` (signing date; recorded as absent on the owner's ruling) | 43 |
| Reader held the cell | 4 |

The source review sided with the blind reading in all 67 reviewed cells (in one it corrected the
names to the capitals the preamble prints). They are admitted as near-gold labels with
`add --missing-fields`, each resting on the blind reading and a review verdict:

| Field | Corrected | What was wrong |
| --- | ---: | --- |
| `parties` | 32 | The list named only the merger sub or only the target; the preamble names every contracting entity |
| `legal_counsel` | 20 | Firms on the agreement's own notice copy lines were missing |
| `governing_law` | 6 | A financing-source or entity-law carve-out was taken as the governing law ("State of New York" for a Delaware agreement) |
| `financial_advisors` | 4 | Advisors in the brokers or fairness-opinion provisions were missing |
| `effective_time` | 3 | The clause was missing or not the document's wording |
| `merger_sub`, `outside_date` | 2 | An incomplete list; an amendment's date in place of the initial one |

**Recorded as absent: 43 `effective_date` cells (owner ruling, 2026-11-30).** The existing value was
the signing date, and the reader found no calendar effective date (the merger takes effect on a
future filing). The owner ruled that a signing date is not the Effective Date: label it as the
signing date and record the effective date as absent. A source review of all 43 cells confirmed, with
a verbatim quote for each, that the date is the one the agreement is dated, made or entered into, and
that the Effective Time is set by a filing with no calendar date (43 absent, 0 kept, 0 corrected).

- The 43 cells are admitted as reviewed absences (`submissions/devq-merger-effdate-*.jsonl`).
- The merger extraction schema has no signing-date field, so the signing date cannot be a scored
  label yet. It is admitted as the pending-schema field `agreement_date`
  (`gold_labels.PENDING_SCHEMA_FIELDS`): 43 near-gold labels, each the reviewer's reading with its
  quote and an independent check pass that agrees
  (`submissions/devq-merger-agreement-date-{label,check}.jsonl`). The catalog holds them; the overlay,
  registry, release and scorers do not read them until the upstream schema ships the field
  ([spec](../../../../docs/gold-labels/MERGER_AGREEMENT_DATE_SPEC.md)). Two documents are amended
  and restated agreements; both readings took the restated agreement's own date and recorded the
  original date as an alternative.
- The 23 `signing_date_as_effective_date` rows of `data/labels/review/interim_audit.jsonl` now say
  `action: clear`. From the next cut the stager records every merger `effective_date` that is only
  the signing date as a documented absence, in every split (the rc.7 rule; 113 cells at rc.16).
- The release builder flags a reviewed absence over a populated value `needs_human`, so the 43
  cells join the sign-off queue (`needs_human` 23 to 66) with the value already absent.

### Contracts: 284 labels confirmed or corrected, 34 withdrawn

| Outcome | Cells |
| --- | ---: |
| Blind check reading agrees: accepted | 221 |
| Source review keeps the label | 21 |
| Source review corrects the label | 42 |
| Source review rejects it: withdrawn, unlabeled again | 34 |

The 284 kept labels are now `near_gold` (`gold_labels.py review`). An accept that rests on the
blind check names that reader (`claude-sonnet`, role `check`); the others name the source reviewer
(`claude-opus`, role `review`). One reviewer evidence quote failed the gate, so that label keeps
its own evidence (`submissions/devq-contract-gate-adjustments.json`).

Corrections by field: `termination_notice_period` 21 (a cure period given as a notice period, or
a termination route left out), `payment_terms` 14, `signatories` 4 (typed names under blank
lines), `dispute_forum` 2, `territory` 1.

Withdrawn by field: `contract_value` 20 (one instalment, an annual minimum, a conditional share
purchase or a redacted or non-dollar amount given as the agreement's value), `agreement_date` 4
(blank or year-less dates), `party_roles` 3, `payment_terms` 3, `territory` 2, `dispute_forum` 1,
`signatories` 1. `gold_labels.py review` takes no reject line, so
[`scripts/apply_withdrawals.py`](scripts/apply_withdrawals.py) moves each record to the
supplementary store as a `review_rejected` row, as the rc.13 pre-promotion audit did;
[`withdrawn-gold-contract.jsonl`](withdrawn-gold-contract.jsonl) keeps the rows as they were.

## Effect on the release

`reports/datasets/mailroom-dataset-v9.3-label-repaired/` was rebuilt after the subclass registry and
the judge reference pool. Against the preceding entity-expansion catalog, 428 provenance cells changed:

- 67 merger cells: `generated_rule` or `interim_gate` to `near_gold_reviewed`, value changed;
- 284 contract cells: `gold_candidate` to `near_gold_reviewed` (242 unchanged in value, 42 changed);
- 34 contract cells: `gold_candidate` to `unlabeled`.
- 43 merger `effective_date` cells: signing dates become reviewed documented absences, with
  the signing date preserved in the supplementary record.

`values_moved_by_reviewed_precedence` is empty. The 43 new absence conflicts increase
`needs_human` from 23 to 66; human sign-off remains open. Labeled cells go
from 46,459 to 46,425. The pinned cut `9.3.1-rc.16` does not carry any of this.

## Known limits

- An agreeing blind reading is a second reading, not a source review. The 258 merger and 221
  contract agreements were not individually reviewed.
- Merger agreements were read by head, tail and anchor search.
- Not audited in this round: contract fields derived from CUAD clause annotations
  (`generated_derived`, about 1,600 dev cells), corporate `record_type` and `intent` (Hub labels),
  and correspondence `communication_type`. A date check that flagged 24 contract dates turned out
  to be OCR spacing ("19t h day of December, 2018"); the dates are in the text.
