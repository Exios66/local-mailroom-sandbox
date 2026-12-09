# Devall rc.18 review-load readout: field flags and archive floors

Three pipeline arms on the 78 rc.17-labelled dev documents, scored against the rc.18 overlay,
with the production configuration and the calibrated jev reviewer (cutoffs 0.62 / 0.69 / 0.58 /
0.66 / 0.93). The comparison uses the 74 documents that every arm finished without an error.

| Arm | Run | Change from baseline |
| --- | --- | --- |
| Baseline | `rb1-r13b-devall-rc18-at-base` | none (HF-061 off) |
| Field flags | `rb1-r13b-devall-rc18-at-ff` | HF-061 on: the judge names the fields it doubts |
| Flags + floors | `rb1-r13b-devall-rc18-at-ff-fl85c90` | HF-061 on, HF-035 floors 0.85 (contract, corporate), 0.90 (correspondence) |

## Executive summary

- **Field-level review fails its pre-registered gate; it is not promoted.**
  - Hours drop 80% under the assumed minutes model (gate: at least 30%).
  - The field-check miss rate is 0.79, against a gate of at most 0.10.
  - Misarchives rise from 9 to 13 (gate: no rise).
  - The judge flagged 16 of the 105 fields that scored below 0.9 on field-checked documents.
  - A field check would therefore archive most of the wrong fields unreviewed, so the hours saving is not real.
  - The staging overlay now leaves `judge_flagged_fields` off.
- **The floor arm's drop from 9 to 4 misarchives is run-to-run variance, not the floors.**
  - The floors never fired. Specialists report extraction confidence of 0.95 or 1.0 on 33 of 36 documents in this arm, above both floors.
  - The arm has 2 floor parks, the same as the baseline.
  - Every one of the 7 documents that changed between baseline and floor arm changed because the judge verdict (complete or partial) or the extraction itself differed between runs.
  - Floors at 0.85 or 0.90 are therefore not promoted. Self-reported extraction confidence does not separate good extractions from bad ones.
- **Most misarchives come from correspondence the judge calls complete.**
  - Baseline misarchives are 5 correspondence, 3 merger and 1 insurance.
  - Two of the merger misarchives score 0.886 and 0.900, just under the 0.9 bar.
- **Single runs of 78 documents cannot resolve a difference of a few misarchives.**
  - The baseline and flag arms differ by 4 misarchives with no change to routing logic.
  - That is the scale of run-to-run judge variance, so a decision on any arm needs replicates or more documents.
- **Parked documents, scored post hoc:**

  | Arm | Parked | Review needed | Review avoidable |
  | --- | --- | --- | --- |
  | Baseline | 28 | 20 | 8 |
  | Field flags | 31 | 22 | 9 |
  | Flags + floors | 32 | 22 | 10 |

  - Avoidable parks are mostly `judge_partial` with retries exhausted.
- **Cost:** the token-price estimates are $1.12, $0.98 and $0.96 per arm for this generation, which are not billed totals. No cost direction is claimed (n is below 1,000).

## Figures

![Routing](review-load.outcomes.svg)

![Review hours](review-load.hours.svg)

![Judge flags](review-load.flags.svg)

Data: `review-load.figure-data.csv`. Reproduce:
`python scripts/review_hours.py rb1-r13b-devall-rc18-at-base rb1-r13b-devall-rc18-at-ff rb1-r13b-devall-rc18-at-ff-fl85c90 --figures <dir> --labels "Baseline,Field flags,Flags + floors" --parked`.

## Run integrity

- **The three arms ran at the same time in one checkout.** This broke two things:
  - **Shared inbox.** The runs share `data/pipeline/inbox`, so one run deleted another's input file. That caused 2 `FileNotFoundError` documents each in the baseline and flag arms; they are excluded from the comparison.
  - **Cancel ignored.** `sandbox run cancel` records a request, but the whole-run `pipeline` task never reads it, so the two arms meant to wait ran to completion.
  - Both are harness defects and are fixed separately.
- The baseline and floor arms have no infrastructure errors on the 74 documents.

## Next

1. **Misarchives.** Work on the judge's complete verdict for correspondence, the class with the most misarchives. Possible levers are its field contract and the HF-055 judge-score archive.
2. **Confidence signal.** Replace the self-reported extraction confidence as a routing signal, for example with the extraction gate's probabilities (recorded in these runs) under per-class HF-053.
3. **Replicates.** Before deciding on any arm, run the baseline twice, or use more dev documents, to measure run-to-run variance.
