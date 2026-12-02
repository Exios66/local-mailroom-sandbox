# rb1-r13b-devc12-rc18-judgelenient — readout (2026-12-01)

**Arm:** the 12 rc.18 dev contracts of `rb1-r13b-devall-rc18-best`, with the same document ids, config, specialist prompt and schema. The one change is four judge-only HF-041 rules:
1. "As printed" fixes the words, not their letter case.
2. A listed role describing the party's function needs no role word (`partner`).
3. Null or `[redacted]` for a redacted value is correct.
4. A `cuad_clauses` category gap alone is not a reason for a `partial` verdict.

The run was clean: 12 of 12 documents, no errors.

## Result: rejected under the pre-registered rule

| 12 paired contracts | best | judge-lenient |
| --- | ---: | ---: |
| parked | 12 | 11 |
| · avoidable (judge false alarm, P5) | 5 | 3 |
| misarchived | 0 | 0 |
| est. review hours / 100 (×1) | 71.6 | 64.6 |

The rule: adopt when parks fall by 3 or more and misarchives rise by at most 1. Parks fell by 1, so the rules are **not adopted**.

**Mechanism:** the rules removed the nits they target. The false-alarm findings no longer cite letter case or "as printed", and `cuad_clauses` mentions fell 4 → 2. The verdict did not change: 10 of 12 are still `partial`. The judge's findings take a fixed shape, a completeness half ("highly complete and accurate") followed by an accuracy half that lists "material errors". With one judge pass, any remaining quibble parks the document.

## Root cause of contract over-parking (offline, no spend)

1. **Most contract parks are needed.** Across at-base, best and this arm (36 contract extractions), only 10 score 0.9 or above. Of the 26 below the bar:
   - 17 miss a structured field: `parties` 11, `signatories` 6, `dispute_forum` 6, `party_roles` 5.
   - 9 miss only free-text fields (`payment_terms`, `term_length`, the notice period, renewal, territory).
2. **The judge's score does not separate good contracts from bad.** Archiving `partial` contracts at a judge score of 0.85 or more would archive 4 good and 12 bad, and 0.90 would archive 3 good and 7 bad. A `judge_archive_min_score` for contracts, as mergers and insurance use, would trade parks for misarchives.
3. **The specialist is the limit, not the judge.** The levers are:
   - extraction recall on `parties`, `signatories` and `dispute_forum`;
   - an audit of free-text scoring. `payment_terms` falls below 0.9 18 times across the three runs, including semantically equivalent answers scored 0.55–0.67, so part of the 9 free-text misses may be scorer artifacts.

## Files

- `figures/review-load.outcomes.svg` and `review-load.hours.svg`: paired routing and hours on the 12 contracts.
- `figures/park-diagnosis.roots.svg`, `.requests.svg` and `.missed.svg`: root causes, judge request precision (6 wrong, 16 right, 25 unlabelled) and missed fields.
