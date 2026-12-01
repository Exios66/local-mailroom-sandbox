# v93-20261130-contract-runtime-fields

A dev-split **expansion** round for the six contract runtime fields that the extraction schema
scores but the catalog could not hold before this round: `document_name`, `parties`,
`effective_date`, `term_length`, `renewal_terms` and `governing_law`. The release filled them only
from CUAD clause spans (`generated_derived`), so the 37 dev contracts with an empty CUAD map had no
truth for them, and `effective_date` was open on 80 more. It follows the
[dev truth audit](../v93-20261130-dev-truth-audit/README.md). Every assigned cell was unlabeled in the
merged release before the round. No existing label changed, no `heldout`, calibration or pool
document was read, and nothing here is human gold (`use_as_truth: false`).

Text: Hub revision `ff4ca546d4346991628c2616ae014afc15e9fe04`; each label is bound to its
document's `content_sha256`. `INDEX.json` records the sha256 of every file here and which command
read it.

## Admission path

`gold_labels.TARGET_FIELDS` gained the six fields as contract tier 2 (commit "admit contract
runtime fields as catalog targets"), gated by their Dojo field types. Contract `parties` items each
need their own supporting quote. The definitions are in the labeling guide's contract section.
Following the owner's ruling in the dev truth audit, a date the agreement is only dated, made or
signed as of is not an effective date: such a cell is a documented absence whose reason starts
`signing_date_only:`, with the date and its quote kept in the submission's `supplementary` block.

## Queue

| Group | Documents | Cells | Fields | Reading |
| --- | ---: | ---: | --- | --- |
| F (empty CUAD map) | 37 | 211 | all five or six | full read under 40,000 characters, else head + tail + anchor search |
| E | 80 | 80 | `effective_date` | preamble, signature blocks and whole-text search for effective/commencement wording |

Left out on purpose: 119 open dev cells of the original nine contract targets. 93 carry an earlier
`review_rejected` or `gate_reject` row and 26 match the dev entity expansion's contract holds, so
relabeling them would repeat a settled decision.

## Method

1. **Two independent passes** per group (`submissions/crf-raw-{label,check}-g*.jsonl`, five groups,
   ten passes). Each pass read the document text only and was barred from existing labels and from
   the other pass. Label passes saw CUAD clause offsets as locators (`--cuad-pointers`); check passes
   did not. Scripts only retrieved text, searched anchors and formatted output. The brief is
   `review/PASS_BRIEF.md`.
2. **Gate.** Every pass validates with no rejections. The coordinator's triage
   (`review/crf-triage.json`) re-ran the gate against the parquet text itself, confirmed every batch
   text is byte-identical to it, and that every quote relocates in it.
3. **Source review** by a different model from the passes (`claude-opus`, role `review`) of every
   dispute, every one-pass cell, the risk-flagged agreements (confidence below 0.8, a recorded
   alternative, or a `signing_date_only` absence) and a seeded control sample of 12 ordinary
   agreements (seed 20261130). Candidates were anonymised and shuffled
   (`review/crf-packet.jsonl`, `review/crf-candidate-key.json`).
4. **Absence audit** (`review/crf-absence-audit.json`): a whole-text anchor search over every agreed
   absence. The reviewer read each hit behind every `signing_date_only` absence and every term,
   renewal and governing-law absence with hits. No absence was overturned. The hits were another
   instrument's effectiveness, counterpart mechanics, a sub-period, or an amended agreement's dates.
5. **Admission** with `gold_labels.py add --missing-fields` from the projections
   `submissions/crf-{label,check}.jsonl`. Held cells are removed from both projections; the raw
   passes are kept unchanged. Four check passes were byte-identical to their label pass (both
   quoted the same sentence for a single-field document). The guide's rule applies: the copy is
   withheld and the reviewer's source reading is the second reading (`accept` lines naming the value).
6. **Replay.** After admission all 263 new records were replayed against the parquet text: text
   hash, every stored quote offset, and value support. Zero problems.

| | Cells |
| --- | ---: |
| Both passes agree | 261 |
| Dispute | 6 |
| One pass held | 5 |
| Both passes held | 19 |

Dispute verdicts (`review/crf-review.jsonl`): `term_length` trimmed to the defined date wording
(DOC-10d9ed3ec90278aa); `parties` keeps the printed "flex Frac", not "flexFrac" (DOC-a05bef17a3ab844f);
`renewal_terms` keeps the 90-day notice condition (DOC-a05bef17a3ab844f); two `effective_date`
values where the Term "commences on the date hereof" (DOC-f0036b6845ddcb79, DOC-2f92e5c9cfaaa3d1);
an at-will letter's `term_length` is absent, as both passes read two other at-will letters
(DOC-2e3e2bb13d6c83ca).

## Admitted

**263 near-gold labels on 97 documents**: 145 populated and 118 documented absences
(253 two agreeing passes, 10 settled by review).

| Field | Populated | Absent |
| --- | ---: | ---: |
| `document_name` | 36 | 1 |
| `parties` | 35 | 0 |
| `effective_date` | 29 | 65 |
| `term_length` | 17 | 18 |
| `renewal_terms` | 9 | 27 |
| `governing_law` | 19 | 7 |

Of the 65 `effective_date` absences, 35 are `signing_date_only` and the rest are set by an event
(last signature, closing, a filing or condition) with no calendar date stated.

## Held (28 cells, not admitted)

- 19 cells both passes held: blank, bracketed or redacted dates, a missing year, and two dates the
  gate cannot quote as one date ("19t h day of December, 2018", "31 December, --------- 1996").
- 5 one-pass cells and 4 agreed cells the reviewer withheld (`review/crf-reviewer-holds.json`):
  conflicting effective-date clauses, a preamble missing from the text, an OCR-damaged year, form
  party lists with a blank party, a per-service extension right, and two term clauses an amendment
  replaces or points away from.

## Effect on the release

The rebuild changes exactly 263 provenance cells, all from `unlabeled`;
`values_moved_by_reviewed_precedence` is empty and `needs_human` stays at 66. Dev contract gate
coverage in `label_eda.py summary --split dev` rises from 3,295 to 3,558 of 3,705 cells (88.9% to
96.0%). Flat coverage is 46,688 / 50,233 (92.9%). The pinned cut `9.3.1-rc.16` does not carry these
labels; they reach production only through a separately reviewed staged cut.

## Also checked, no change

All 201 dev correspondence `demand_amount` cells are documented absences. A scan of the restored
text (`cb1e8c98`) for dollar figures beside payment language found 9 messages. The reviewer read
each: none demands a stated amount from its recipient (an internal AR worksheet request, a
balance recap, a third party's demand reported to the reader, promotions, a bond issuance). No
correction.

## Known limits

- Some passes read less than the brief asked (shorter head and tail windows, and one script that
  suppressed bare "Effective Date" hits in six long documents). The absence audit and source review
  cover those cells; agreeing populated values outside the risk triggers and controls were not
  individually source-reviewed.
- Bundled amendments are labeled for the operative agreement the preamble names; amendment-replaced
  terms were held.
