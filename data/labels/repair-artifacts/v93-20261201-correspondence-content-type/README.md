# v93-20261201-correspondence-content-type

A **repair** round on the dev split: the subclass (and with it `communication_type`) of the 201
dev correspondence documents, read by the owner's rule that the correspondence specialist's
taxonomy is the truth: **type the content, not the carrier**. A form that is only mentioned or
attached ("see the demand letter", "attached is the press release") does not make the message that
form. The Hub labels follow the corpus marker precedence
(`llm_dojo_scoring.schemas.sorter_guide.CORRESPONDENCE_SUBCLASS_PRECEDENCE`: the first form whose
marker appears anywhere decides), which the owner ruled is not the correspondence taxonomy; see the
[labeling guide](../../../../docs/gold-labels/LABELING_GUIDE.md#correspondence-communication-type-and-subclass).

Nothing here is human gold. No `heldout`, calibration or pool document was read. Text: Hub
revision `ff4ca546d4346991628c2616ae014afc15e9fe04`. `INDEX.json` records the sha256 of every file.

## Method

1. **Two independent passes.** Reader 1 (Claude Opus) and reader 2 (Claude Sonnet) each read every
   document's whole text under [the brief](review/LABEL_BRIEF.md), blind to the Hub label, to each
   other and to the repository's label files ([submissions/](submissions/)).
2. **Dispute review.** Every document where a reader differs from the Hub or from the other reader
   (113) went to a reviewer from a different model family (Sol 6.1), who saw the Hub value and both
   readings unattributed and gave one type with a verbatim quote ([review/](review/)).
3. **Admission rule, declared before the review was read:** admit the reviewer's type when it
   differs from the Hub and both readers give it, or when one reader gives it and the review is
   high-confidence. Hold everything else; a held document keeps its Hub label.

## Result

| Outcome | Documents |
| --- | ---: |
| Both readers agree with the Hub (no change) | 88 |
| Admitted: all three readings agree | 89 |
| Admitted: two of three, high-confidence review | 5 |
| Held: split, or a review that is not high-confidence | 16 |
| Held: the review keeps the Hub value | 3 |

Of the 94 admitted corrections, 59 move a mention-only form to `email` (demand 17, memo 14,
press release 10, notice 8, letter 8, attorney demand 1, meeting request 1). The other 35 type a
form the text itself is (for example 6 `email` to `meeting_request`, 5 `letter` to `notice`, 4
`demand` to `press_release` for news items that report a demand). Every decision is in
[admission.jsonl](admission.jsonl).

`DOC-f4ce492b979c34e3` had a reviewed rejection (2026-11-19) that kept the Hub `demand` under the
marker precedence. Its entry is replaced by the admitted `email` correction, which records the
superseded verdict.

## Where it applies

The corrections are SHF-013 entries in
[`data/labels/review/subclass_corrections.jsonl`](../../review/subclass_corrections.jsonl): a
correction binds only to the document, class and Hub value it reviewed, and SHF-013 moves the
derived correspondence `communication_type` with the subclass when that field still holds the Hub
value. The file's sha256 is pinned in SHF-013, so a run lock records which corrections it scored
against. Raw (`raw_dojo`) scores keep the Hub truth. No staged overlay cut is changed; folding these
into a release is a separate step.
