# rb1-r13b-devall-rc18-best — readout (2026-12-01)

**Arm:** at-base plus the frontrunner bundle:
- promoted specialist prompts: insurance condensed_v5, correspondence condensed_v6, corporate condensed_v2, contracts condensed_v4;
- reviewer `reviewer_decisions_v3.5.0`;
- schema_guide on, with the #580 judge field definitions (corporate `record_type`/`intent`, merger `effective_time`).

**Labels and pairing:** rc.18 labels, the 78-document dev collection, paired against at-base on the 76 documents both runs finished without an error.

**Run details:**
- spec `b75b371f`, at commit `dbae0c00`, with the merger prompt still maud_v2.
- The first attempt was invalidated by a local DNS outage: 60 of its 78 documents were parked with "Connection error". The cause is fixed in #585.
- The rerun is clean: 78/78 finished with no transient errors.

## Executive summary

| on 76 paired docs | at-base | best | change |
| --- | ---: | ---: | ---: |
| archived correct | 39 | 42 | +3 |
| parked (human review) | 28 | 23 | −5 |
| · needed | 19 | 14 | −5 |
| · avoidable (P2/P5/P6) | 9 | 9 | 0 |
| misarchived | 9 | 11 | +2 |
| est. review hours / 100 docs (×1) | 19.5 | 17.5 | −10% |

**Pre-registered rule:**
- Keep the bundle if misarchives rise by no more than 2 and avoidable parks don't rise. Both hold (+2 and 0), so the bundle is **kept**.
- A class whose misarchives rise by 2 or more reverts its prompt. Corporate rose 0 → 2, so the rule triggered for corporate.
- **Owner decision (2026-12-01): keep corporate condensed_v2.** The diagnosis below shows the prompt is not the cause.

**Mechanism checks:**
- Corporate judge false alarms (P5) fell 4 → 2.
- Corporate rows where the judge named `record_type`/`intent` fell 6 → 2.
- Three corporate parks are now correct archives.
- The merger check is uninformative: no merger misarchive has `effective_time` below the bar in either arm. The merger half used maud_v2 and needs the maud_v3 follow-up arm.

## Root causes of the review load (judge flags, field by field)

1. **The judge's field requests are mostly wrong.** Of 68 fields it named on parked or misarchived documents:
   - 10 were wrong by the labels;
   - 25 were right;
   - 33 have no label (`cuad_clauses`, `contract_value`, `expiration_date` and others).

   That is a precision of 10/35 = 29% on labelled fields. The false flags are spread over about 20 fields, so no single field fix removes them. This is why HF-061 field checks stay off: its gate failed.
2. **Contracts: all 12 park in both arms.** Every one has a `partial` verdict and `retries_exhausted`, so the judge never accepts a contract. Contract false alarms (P5) rose 1 → 5, with field scores 0.92 to 1.00. In the findings text:
   - the completeness half of the judge says "complete and accurate";
   - the accuracy half then names a nit.

   The nits:
   - `party_roles`: `partner` against `other` (4 findings);
   - `cuad_clauses` content (3);
   - redaction placeholders, `[***]` and `'[]'` (2);
   - `document_name` capitalisation (2).
3. **The `document_name` definition contradicts the case rule.** All 124 judge prompts carried the rule that letter case and punctuation are not errors. But the contract and merger definition reads "the agreement's own title **as printed**", and the judge quoted that wording to flag "Gas Franchise Agreement" against "GAS FRANCHISE AGREEMENT". The `signatories` definition says "as printed" too.
4. **The corporate misarchive rise comes from the judge, not the prompt.**
   - The two new corporate misarchives (M4) had the same extraction error in at-base: the same field below the bar and the same score (0.8333 and 0.8889).
   - In at-base the judge's spurious `record_type`/`intent` flags parked them by accident. Without those flags the real error (`effective_date` null; `entity_name` wrong) passed.
   - Reverting the corporate prompt would not change the extraction.
5. **The judge misses the real errors.** These fields score below the bar but the judge didn't name them:
   - contract `payment_terms` (missed 6, named 1);
   - correspondence `recipient` (5), `intent` (4) and `sender` (4).

## Next levers, in order

1. Contract judge leniency:
   - make the `document_name` and `signatories` definitions case-neutral ("as printed" means the words, not the letter case);
   - accept `partner`/`other` roles under the existing listed-role rule;
   - add redaction-placeholder guidance;
   - stop `cuad_clauses` content alone from causing a `partial`.

   A paired arm on the 12 dev contracts would cost about $0.3.
2. Judge recall on corporate `effective_date`/`entity_name`, contract `payment_terms` and correspondence sender/recipient.
3. The maud_v3 merger arm: 30 dev mergers, paired.

## Files

- `figures/review-load.outcomes.svg`, `review-load.hours.svg`: paired routing and review hours.
- `figures/park-diagnosis.roots.svg`, `.requests.svg`, `.missed.svg`: root causes, judge request precision, and missed fields.
- Each figure set has a `*.figure-data.csv` table.
- `paired.txt`: per-class counts, transitions and the 30 changed documents.

## How it was made

- Both runs were rescored with `sandbox rescore` under the current scorer.
- `park_diagnosis` (#577) diagnosed each rescored run.
- `scripts/review_hours.py --parked --figures` produced the review hours and figures.
- The paired counts are on the documents both runs finished without an error.
