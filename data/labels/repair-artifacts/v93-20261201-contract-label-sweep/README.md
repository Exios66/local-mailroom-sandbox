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

## Held for the owner

- `DOC-a419adc4a0232ea7` (calibration) `signatories` lists Brett Ogle, who signs only an appended
  personal guaranty of the agreement. The guarantor ruling covers `parties`; whether a guarantor who
  signs only the guaranty is a signatory is not ruled. The label is unchanged.

## Not changed

- Scorer-side artifacts the audit found (role suffixes, filler words, reference-only payment terms)
  are handled by SHF-033, SHF-034 and the SHF-031 extension, not by relabelling.
- The 400-character cut of a long CUAD span is kept; it can still end a value mid-word.
- The corrections reach scored runs only through the next staged overlay cut.
