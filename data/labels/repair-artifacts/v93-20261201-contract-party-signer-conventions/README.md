# Contract party and signer conventions (2026-12-01)

A **repair** round from the rc.18 contract scoring audit
(`reports/campaigns/rb1/rb1-r13b-sorter-vs-decision/contract-scoring-audit/`). That audit coded three
below-bar contract field scores as label errors and two as convention gaps. Nothing here is human
gold (`use_as_truth: false`). Text: Hub revision `ff4ca546d4346991628c2616ae014afc15e9fe04`.

## Owner rulings (2026-12-01)

| Question | Ruling | Written into |
| --- | --- | --- |
| Is a witness in a signature block ("WITNESS: /s/ … Town Clerk") a contract signatory? | No. Signatories sign for a party; a witness, attester or notary does not. | `LABELING_GUIDE.md` contract `signatories`; `schema_guide.py` contract `signatories` |
| Is an entity that signs "for purposes of Section 21.10 hereof only" (a guarantor) a contracting party? | No. Parties follow the agreement's own definition of the Parties. | `LABELING_GUIDE.md` contract `parties`; `schema_guide.py` contract `parties` |

The witness ruling matches every existing label: a scan of the 413 catalog contract records found
three documents with witness lines, and all three labels already leave the witness out. The
guarantor ruling changes one label (below).

## Label corrections (`gold_labels.py review`)

`submissions/contract-convention-review.jsonl`, two `correct` lines, each superseding the catalog
review it replaces (neither record was settled by `data/labels/review/decisions.jsonl`, so
`decisions_supersede.jsonl` is unchanged):

| Document | Field | Was | Now | Why |
| --- | --- | --- | --- | --- |
| `DOC-a3ec1a93f53ef59f` | `parties` | T&L Fermentation Products, Igene, **Tate & Lyle Industries Ltd.** | T&L Fermentation Products, Igene | The preamble defines the Parties as T&L and Igene; the parent signs only as guarantor (s. 21.10). Its `party_roles` label already left it out. |
| `DOC-a41ac47e80ec56c9` | `termination_notice_period` | 3 months' notice …; **agreement renews automatically for one year (once only) unless a Party objects** | 3 months' notice … | The renewal (s. 13.1) states no notice; it is a renewal term, not a notice period. |

Applied with:

```bash
scripts/gold_labels.py review --corpus <pinned corpus ff4ca546> \
  --review data/labels/repair-artifacts/v93-20261201-contract-party-signer-conventions/submissions/contract-convention-review.jsonl
```

The first attempt was refused by the evidence gate (the short quote did not support "technical or
operating difficulties"); the admitted line quotes the whole s. 13.11 sentence. `gold_labels.py
check` reported `ok`.

## Root cause of the third label error: the release's signer rule

`DOC-84f09002a69dc376` `signatories` was `["Steve Jacobs"]`, missing Brian Larkin. No reviewed
label held that cell: `generated_rule` chose it. The builder's `SIGNER_RX` required a line break
right after each `By: /s/` name, so a side-by-side signature block (`By: /s/ Brian Larkin By: /s/
Steve Jacobs`) kept only the last column, and an inline block kept nothing. Fixed at the source in
`build_label_repaired.py` (`_signers`, test `test_signers_read_every_signer_of_a_signature_block`):
a name now ends at a line break or at the next `By:`, `Name:`, `Title:`, `Its:` or `Date:`;
accented names are read; a rule line, a capacity ("Agent and Attorney-in-Fact") or "Signature
Illegible" is dropped. A witness line carries no `By:` and stays out, as the ruling requires.

Effect on the release (only `generated_rule` cells change value):

| Change | contract | merger_agreement |
| --- | ---: | ---: |
| Unlabeled cell gains a value | 38 (dev 1, heldout 37) | 78 (dev 1, calibration 26, heldout 51) |
| Value gains missed signers | 16 (dev 5, calibration 5, heldout 6) | 2 (calibration 1, heldout 1) |

No reviewed, near-gold or owner value moves (`values_moved_by_reviewed_precedence` is empty). In 72
reviewed cells the rule's vote now differs and is recorded as a conflict the reviewed label wins
(`conflicts_resolved` 782 to 828). A dry run against the reviewed labels found 319 agreeing reads
and 20 where the rule adds a name, mostly a spelling variant of a listed signer; those 20 are not
changed here.

## Rebuilt, in order

1. `gold_labels.py overlay`
2. `sandbox schemas build` and `build_subclass_fields.py` (guide text for contract `parties` and
   `signatories` only; SHF-018 and SHF-026 re-pinned to the new `#classes` digest with a dated note)
3. `build_judge_reference_pool.py` (unchanged)
4. the label-repaired release: labeled cells 46,731 to 46,847, unlabeled 3,653 to 3,537

## Not done here

- The corrections reach scored runs only through the next staged overlay cut (`9.3.1-rc.19`).
- The two other convention gaps the audit raised (a five-year term against an end date; a payment
  schedule richer than its label) need no ruling yet.
