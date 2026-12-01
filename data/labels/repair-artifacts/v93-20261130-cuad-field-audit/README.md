# v93-20261130-cuad-field-audit

A dev-split **audit** of contract cells whose only source is the release builder's reading of CUAD
clause spans (`generated_derived`, `cuad_span`). No reader had checked them. A blind reader
labeled every queued cell from the document text, a script compared the reading with the staged
value, and a second model reviewed every difference at the source. It follows the
[contract runtime-field round](../v93-20261130-contract-runtime-fields/README.md) and the
[dev truth audit](../v93-20261130-dev-truth-audit/README.md). No `heldout`, calibration or pool
document was read, and nothing here is human gold (`use_as_truth: false`).

Text: Hub revision `ff4ca546d4346991628c2616ae014afc15e9fe04`; each label is bound to its
document's `content_sha256`. `INDEX.json` records the sha256 of every file here and which command
read it.

## Queue

1,394 cells on 210 dev contracts (`review/cuad-audit-queue.jsonl`): every dev contract cell of
`document_name`, `parties`, `agreement_date`, `effective_date`, `expiration_date`, `term_length`,
`renewal_terms`, `governing_law`, `termination_notice_period` and `dispute_forum` that the staged
cut `9.3.1-rc.16` fills from a builder source and the near-gold catalog does not hold.

> **Correction (2026-12-01).** "Does not hold" overstates it: 47 queued cells already had a
> single-pass `candidate` row from earlier contract batches (not admitted near-gold). The 5 of
> those cells this audit withdrew keep their candidate row. The release summary's
> `conflicts_resolved` also moved, from 599 to 723: 124 of the 126 admitted cells now hold the
> reviewed label and a different builder value, so each counts as a resolved conflict. Neither
> point changes a label, a score or the release data.

## Method

1. **Blind reading** (`submissions/cuad-audit-raw-label.jsonl`, 42 batches of five documents,
   `claude-sonnet`). Readers saw the document text and the field definitions only, not the staged
   value. The brief is `review/READER_BRIEF.md`. Every submission passes
   `gold_labels.py validate`.
2. **Comparison** (`review/cuad-audit-compare.jsonl`), one row per queued cell.
3. **Source review** (`claude-opus`, role `review`) of all 225 cells that were not a plain
   agreement: 80 different values, 50 presence disagreements, 69 cells the reader held, and all 26
   `document_name` and `governing_law` agreements that were not character-identical
   (`review/cuad-audit-packets.jsonl`, `review/REVIEW_BRIEF.md`). The reviewer chose the staged
   value, the reader's value, a third gate-valid value, or withdrawal
   (`review/cuad-audit-decisions.jsonl`). `review/decision_gate_check.py` (`rcheck.py` in the brief)
   gate-checked every decision file.
4. **Admission.** Corrections enter the catalog with `gold_labels.py add --missing-fields` from
   `submissions/cuad-audit-label.jsonl` (the reader's entries for the corrected cells) and
   `review/cuad-audit-review.jsonl` (`accept` naming the reader's value, or `correct` with the
   reviewer's entry). `submissions/cuad-audit-check-empty.jsonl` is empty: the reviewer's source
   reading is the second reading. One cell already had a single-pass candidate record and is
   corrected with `gold_labels.py review` (`review/cuad-audit-catalog-review.jsonl`).
   Withdrawals are appended to `data/labels/review/validation_corrections.jsonl`
   (`review/cuad-audit-withdrawals.jsonl`).

## Result

| Comparison | Cells | Staged right | Reader right | Third value | Withdrawn |
| --- | ---: | ---: | ---: | ---: | ---: |
| Agree (not reviewed) | 1,169 | 1,169 | | | |
| Near agreement, reviewed | 26 | 14 | 10 | 2 | 0 |
| Different value | 80 | 10 | 62 | 7 | 1 |
| Staged absent, reader value | 32 | 1 | 28 | 2 | 1 |
| Staged value, reader absent | 18 | 3 | 15 | 0 | 0 |
| Reader held | 69 | 20 | 0 | 2 | 47 |
| **Total** | **1,394** | **1,217** | **115** | **13** | **49** |

The staged value is confirmed on 1,217 cells (87.3%) and wrong or unsupported on 177 (12.7%).
The two third values on reader-held cells are the reviewer's own absence readings; they are
withdrawn, not admitted (below), and the field table counts them as withdrawn.

| Field | Reviewed | Staged right | Corrected | Withdrawn |
| --- | ---: | ---: | ---: | ---: |
| `agreement_date` | 33 | 12 | 2 | 19 |
| `document_name` | 21 | 7 | 13 | 1 |
| `effective_date` | 26 | 8 | 5 | 13 |
| `expiration_date` | 2 | 0 | 1 | 1 |
| `governing_law` | 22 | 9 | 11 | 2 |
| `parties` | 32 | 1 | 30 | 1 |
| `renewal_terms` | 41 | 3 | 34 | 4 |
| `term_length` | 38 | 8 | 23 | 7 |
| `termination_notice_period` | 10 | 0 | 7 | 3 |

What was wrong, by class:

- `parties`: defined short names and role labels listed as parties ("Party A", "Notes Trustee"),
  or a signing party missing.
- `renewal_terms`: staged absent where the text has a renewal or an extension by mutual
  agreement, or a value that is not a renewal clause.
- `term_length`: a termination right or a sub-period taken as the term.
- `document_name` and `governing_law`: truncated values ("Province", a title ending ", d"), or the
  amended agreement's title on an amendment.
- Dates: a signing date staged as the effective date, an event-set effective date staged as a
  calendar date, and blank or redacted dates staged as values or as absences.

## Admitted and withdrawn

**126 near-gold labels on 104 documents**, all `near_gold_reviewed`: 125 new records (114 the
reader's value accepted, 11 the reviewer's correction) and one corrected candidate
(DOC-7037a114701d153a `agreement_date`). 111 are populated and 15 are documented absences.

**51 withdrawals** (`presence: unlabeled` rows in `validation_corrections.jsonl`), applied by
`scripts/stage_label_overlay.py` at the next cut: the 49 the reviewer withdrew (28 staged as an
absence, 21 as a value; mostly dates the text leaves blank, redacts or splits so the gate cannot
quote them) and two cells where the reviewer read an absence that the reader had held
(DOC-13348ef7d312c0d3 `effective_date`, DOC-fb12cef8c4fce111 `expiration_date`). A single reading is
not admitted, so those two are not scored.

## Effect on the release

The rebuild changes exactly the 126 admitted provenance cells: 118 from `generated_derived` and 8
from `cuad_span`, all to `near_gold_reviewed`. `values_moved_by_reviewed_precedence` is empty. 15
reviewed absences now override a builder value, which queues them for sign-off: `needs_human`
goes from 66 to 81. Flat coverage stays at 46,688 / 50,233 (92.9%). The 51 withdrawals do not
change the release build; they take effect in the next staged cut. The pinned cut `9.3.1-rc.16`
carries none of this.

## Known limits

- The 1,169 plain agreements rest on the builder value and one blind reading. They were not
  source-reviewed and are not admitted to the catalog; their provenance is unchanged.
- The agreement test is lenient for free text (`term_length`, `renewal_terms`): a reader value
  that matches the staged clause in substance counts as agreement. Only `document_name` and
  `governing_law` near-agreements were all reviewed.
- Reviewers flagged a few decisions as close calls, recorded in the decision notes: for example
  DOC-2fc0ce4204e741a4 `effective_date` (preamble and term clause give different dates, withdrawn)
  and DOC-a3ec1a93f53ef59f `parties` (a guarantor that signs is included).
- Not looked at: DOC-d88df91b9999b660 `expiration_date` agrees between reader and builder but
  predates the effective date; it is left as staged.
