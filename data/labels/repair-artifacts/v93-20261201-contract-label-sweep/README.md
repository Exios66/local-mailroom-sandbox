# Contract label sweep after the rc.18 scoring audit (2026-12-01)

A **sweep** round: the rc.18 contract scoring audit found label defects on a few dev documents
(see [the convention round](../v93-20261201-contract-party-signer-conventions/README.md)). This round
searched every contract and merger label cell of the label-repaired release, in every split, for the
same defects, so they are corrected before they reach a later run. Nothing here is human gold.

## What was searched, and what was found

| Pattern | Cells matched | Real defects | Action |
| --- | ---: | ---: | --- |
| `termination_notice_period` holding a renewal clause that states no notice | 3 | 0 | none: each is a notice to stop renewal, which the definition includes |
| `renewal_terms` stating the initial term, or `term_length` holding the renewal | 9 and 38 on the first patterns; 60 cells cut | 60 | builder fix (below) |
| `parties` item carrying `, as <Role>` | 0 | 0 | none (SHF-033 covers predictions) |
| `parties` holding a limited-purpose signer (guarantor, joinder, "for purposes of Section ...") | 1 | 0 | none: the hit is a preamble party |
| `signatories` holding a witness, attester or notary who signs no `By:` line | 2 | 0 | none, one held (below) |

**Root cause of the one systemic defect.** The release builder copied the first CUAD Expiration Date
span into `term_length` and the first Renewal Term span into `renewal_terms`, whole. CUAD often marks
one sentence for both ("an initial term of seven (7) years and will automatically renew for one or
more annual periods"). `build_label_repaired._split_term_and_renewal` now cuts such a span at its
renewal (a renewal sentence, or a renewal verb joined by "and", "with" or "which") when the part
before states an initial term and no renewal, and strips a connector the cut leaves dangling. A span
that is only a fragment casts no vote instead of a value. Tests:
`test_a_term_and_renewal_span_splits_at_the_renewal`, `test_a_span_without_both_parts_is_kept_whole`,
`test_cuad_term_and_renewal_fields_take_their_own_part_and_drop_fragments`.

Effect on the release (all `generated_derived`; no reviewed value moves):

| Field | dev | calibration | held-out |
| --- | ---: | ---: | ---: |
| `term_length` keeps only the initial term | 11 | 5 | 12 |
| `renewal_terms` keeps only the renewal | 13 | 4 | 14 |
| `renewal_terms` fragment now unlabeled | 0 | 0 | 1 |

Every one of the 60 changed values was read after the cut; none ends on a dangling word.

## One missing term label (`gold_labels.py add --missing-fields`)

The audit scored `DOC-84f09002a69dc376` (dev) `term_length` against the release's whole CUAD clause,
because the catalog held no reviewed term for it. One near-gold label is added, bound to revision
`ff4ca546d4346991628c2616ae014afc15e9fe04`: "from the Effective Date until the date that payment is
due for Minimum Payment Period 7", quoting s. 4.1 ("shall commence on the Effective Date and shall
end on the date that payment is due for Minimum Payment Period 7"). The renewal right (s. 4.2) stays
in `renewal_terms`. Files: `submissions/term-9dc376-label.jsonl`, an empty check pass
(`term-9dc376-check.jsonl`) and the review accept (`term-9dc376-review.jsonl`).

Rebuilt in order: `gold_labels.py overlay` (one label; every record's `gate_run` stamp follows the
catalog hash), `sandbox schemas build` and `build_subclass_fields.py` (contract `term_length` dev
counts 58 to 59), `build_judge_reference_pool.py` (unchanged), and the release: the cell's vote is
now `near_gold_reviewed` over the CUAD clause (`conflicts_resolved` 828 to 829); labeled and
unlabeled counts are unchanged and no reviewed value moves.

## Appended-instrument signers (owner ruling 2026-12-01)

Ruling: someone who signs only an instrument appended to the agreement (a guaranty, an
acknowledgment, a consent or a joinder after its signature blocks) has not signed the agreement and
is not a signatory. Written into `LABELING_GUIDE.md` (contract and merger `signatories`) and the
contract definition in `schema_guide.py`; SHF-018 and SHF-026 re-pinned for that guide text only.

A sweep of all 532 contract and merger documents with signatories (every split) for a signer whose
every signature follows an appended-instrument heading after the execution block found 3 hits:

| Document | Split | Label | Finding |
| --- | --- | --- | --- |
| `DOC-a419adc4a0232ea7` | calibration | near-gold two-pass: Hochman, Murray, Brett Ogle | Ogle signs only the appended GUARANTY. Corrected to Hochman and Murray (`submissions/guaranty-signer-review.jsonl`). |
| `DOC-879a49ec79c0acb2` | dev | signer rule: James A. Doran | Doran signs only the appended ACKNOWLEDGMENT OF BORROWERS, and the rule missed both agreement signers. A near-gold label (`signer-879a49-*.jsonl`, empty check) gives Douglas P. McCormick and Christopher J. Schaaf. |
| `DOC-cf055bc08b3a94f1` | held-out | signer rule: Ben Wolff, J. Trevor Anderson | Not a mistake: Bell Canada is a party and accepts on the agreement's own signature page. |

The release builder now reads contract and merger signers only up to the first appended-instrument
heading after `IN WITNESS WHEREOF` (`_executed_part`, test
`test_a_contract_signer_is_read_before_any_appended_instrument`). Across the release that changes one
cell (`DOC-879a49ec79c0acb2`), which the new near-gold label then fills.

Both corrections are recorded as possible label mistakes in `data/labels/review/label_notes.jsonl`. The
builder copies them into a new `label_notes` column on the document's release row (test
`test_label_notes_reach_the_document_row`), and the overlay stager treats that column as bookkeeping.

Release effect: 2 `signatories` cells change, both now `near_gold_reviewed`. Counts are unchanged
(46,846 labeled, 3,538 unlabeled), and no reviewed value moves.

## Not changed

- Scorer-side artifacts the audit found (role suffixes, filler words, reference-only payment terms)
  are handled by SHF-033, SHF-034 and the SHF-031 extension, not by relabelling.
- The 400-character cut of a long CUAD span is kept; it can still end a value mid-word.
- The corrections reach scored runs only through the next staged overlay cut (`9.3.1-rc.19`).
