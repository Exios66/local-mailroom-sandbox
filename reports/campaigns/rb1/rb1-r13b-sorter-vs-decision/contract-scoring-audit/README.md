# Contract field scoring audit (rc.18 dev, 2026-12-01)

**Question:** are contract parks mostly needed because extraction is wrong, or partly because the scorer or the labels call correct extractions wrong?

**Population:** every contract field scored below 0.9 in three paired runs on the same 12 rc.18 dev contracts: `rb1-r13b-devall-rc18-at-base`, `rb1-r13b-devall-rc18-best` and `rb1-r13b-devc12-rc18-judgelenient`. That gives 36 contract extractions and 102 below-bar field scores. All three runs were rescored under the current scorer; SHF-031 applied to every row.

**Method:** each field score was read against its label and, where needed, the document text. Each was coded as one of:

| Code | Meaning |
| --- | --- |
| A | scorer artifact: the prediction says what the label says |
| L | label error |
| C | convention gap: the definition does not settle it |
| R | real extraction error |
| Rm | minor real: a partial omission |

The full table is in `coded-fields.csv`.

**Re-coded (2026-12-01):** two `DOC-…6c0506` `payment_terms` rows (`best`, `lenient`) first coded A
are Rm. The document pays the Up-Front Fee upon execution, and those two predictions leave the timing
out; the `at-base` prediction keeps it and stays A. The document-level tally below is unchanged: both
extractions already score 0.944.

## Result

| cause | rows | share |
| --- | ---: | ---: |
| R real | 46 | 45% |
| Rm minor real | 18 | 18% |
| A scorer artifact | 26 | 25% |
| L label error | 4 | 4% |
| C convention gap | 8 | 8% |

**Document level:** 10 of the 36 extractions score 0.9 or above. Scoring the A and L fields as matches would raise that to 17. All 7 extractions that cross 0.9 were parked, so roughly 7 contract parks counted as needed are avoidable.

The contract judge-score threshold is still rejected on the corrected scores. A threshold of 0.90 would archive 10 extractions, 3 of them below the bar, and 0.85 would archive 16, 7 of them below.

## By field

| field | R | Rm | A | L | C | what the artifacts and label errors are |
| --- | ---: | ---: | ---: | ---: | ---: | --- |
| payment_terms | 13 | 6 | 4 | | 1 | "within [] days after the calendar quarter" against "within a redacted number of days after quarter end"; "as set forth on Exhibit A" against "per the amounts set out in Exhibit A". These labels state no fact SHF-031 can check, so token F1 alone scores them (0.51–0.67). |
| renewal_terms | 5 | | 5 | | | The prediction is a near-verbatim span of the label (0.80, 0.83), or the label also carries the initial-term sentence (0.61–0.67). |
| territory | 1 | 2 | 6 | | | "nationwide basis" / "nationwide"; "Territorial Limits of Grantor" / "Grantor's Territorial Limits". |
| term_length | 5 | | 4 | | 1 | The same end point in fewer words; "indefinite period" / "until the date this Agreement is terminated". |
| dispute_forum | 1 | 2 | 4 | | | The same forum, with or without a procedural tail ("under its Rules of Arbitration"; "under AAA rules"). |
| parties | 5 | | 3 | | 3 | A role suffix on a correct name ("VERIZON ABS LLC, as Depositor"). |
| signatories | 1 | 3 | | 3 | 3 | The label misses a person who signed (Brian Larkin, "By: /s/ Brian Larkin… President"). |
| termination_notice_period | 5 | 5 | | 1 | | The label carries a renewal sentence ("agreement renews automatically…"). |
| party_roles, document_name, contract_value, agreement_date | 10 | | | | | |

**Convention gaps (C):**
- Witnesses in a signature block ("WITNESS: /s/ … Town Clerk"): are they signatories?
- A guarantor that signs "for purposes of Section 21.10 hereof only": is it a contracting party?
- A five-year term against an end date.
- A payment schedule richer than its label.

**Label check on the rejected judge rule:** the `party_roles` labels mark a cooperation agreement's parties `other`, not `partner`. The judge-lenient rule that `partner` needs no role word ran against the labels.

## What it changes

1. **Contract review load is still mostly real.** 64 of 102 rows are extraction misses. The largest are `payment_terms` nulls and omissions (17), `parties` (5: a merged list item, an issuer added as a party), notice periods, and the null or wrong date/value fields. The specialist is the main lever.
2. **About 7 contract parks are mis-scored as needed.** The scorer cannot see paraphrase on free-text fields whose truth states no checkable fact, nor names carrying a role suffix. Reports undercount avoidable contract parks until that is fixed.

## Proposed follow-ups (none applied here)

- **Label repair (near-gold round):**
  - the `signatories` of `DOC-…9dc376` (add Brian Larkin);
  - the `termination_notice_period` of `DOC-…ec56c9` (drop the renewal sentence, which belongs in `renewal_terms`);
  - owner rulings on the witness and limited-guarantor conventions, written into `LABELING_GUIDE.md` and the definitions.
- **Scoring hotfix candidates.** Each needs tests that it credits only the A rows here and none of the R/Rm rows:
  1. A name or entity-list item credited when it equals the label after a trailing `, as <role>` descriptor is removed (3 rows).
  2. SHF-031 extended so that exhibit, schedule or section references, redaction markers and payment frequencies count as facts (2 documents, 6 rows).
  3. A free-text containment rule for spans of the label with no checkable fact, guarded against dropping a clause (`United States` against `the United States or online` is Rm and must stay unmatched).

## Follow-up status (2026-12-01)

- Label repairs and the witness and limited-guarantor rulings: #591. The CUAD term/renewal split
  found by a sweep of every contract and merger label, and a reviewed `term_length` for `DOC-…9dc376`:
  #593. They reach scored runs through the next staged overlay cut.
- Scoring hotfixes SHF-033, SHF-034 and the SHF-031 extension: #592. With the #591 and #593 labels,
  all 26 A rows score 1.0 and none of the 64 R or Rm rows reaches 0.9. A shuffled-document control
  credits nothing, and no recorded contract or merger read scores lower.
