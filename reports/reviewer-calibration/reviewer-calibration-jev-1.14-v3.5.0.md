# Reviewer calibration: question set 3.5.0 against 3.3.0 on typesafe/jev-1.14

The same 1,000 runbook-v2 calibration documents and the same production-sorter handoff
(`reviewer-calibration-jev-1.14-v3.3.0-sorter`), so the two question sets pair document for
document. Only the question set changes. 3.5.0 also receives the sorter's reasoning (HF-062), uses the
sorter-aligned class and subclass definitions, and keeps the sorter's subclass on a
`continue_sorter_correct` verdict. Truth is the verified class targets
(`data/handoff/sorter-qwen3.7-flash/train.targets.jsonl`). The rule is the pre-registered one: the lowest
confidence at which accepted answers reach 95%, over five seeded folds.

## Executive summary

- **3.5.0 meets the pre-registered replacement rule.**
  - Every class that certifies under 3.3.0 still certifies: correspondence and insurance.
  - Reviewer parks at the calibrated cutoffs halve, from 18 to 9 of 1,000.
  - Misroutes stay at 5.
- **The misroutes are the same documents.**
  - Three contracts are reclassified as corporate records and two correspondence documents as contracts.
  - In four of the five the sorter had the class right and the reviewer overrode it.
  - The reviewer's reclassification is the only path to a misroute. That points to the next lever: require a higher confidence to reclassify than to continue.
- **Subclass accuracy rises from 74% to 87%** (719/983 to 848/991).
  - Almost all of the gain comes from keeping the sorter's subclass, which happens on 971 of 1,000 documents:
    - insurance: 81 gained, 0 lost (Medicare notice parts);
    - correspondence: 61 gained, 17 lost.
  - This is partly in-sample, because 3.4.0, the parent of 3.5.0, was written from 3.3.0's subclass failures on these documents.
  - The class cutoffs, the calibrated quantity, were not tuned here.
- **Mergers stay weakest on subclass (17 of 34),** and they cannot certify on class with 34 documents (Wilson lower bound 0.896).

| Class | Cutoff 3.3.0 | Cutoff 3.5.0 | Accuracy (held-out folds) | Lower bound 3.3.0 | Lower bound 3.5.0 | Parks 3.3.0 | Parks 3.5.0 | Certifies |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Contract | 0.62 | 0.52 | 0.990 / 0.990 | 0.947 | 0.947 | 1 | 1 | no / no |
| Corporate record | 0.69 | 0.66 | 0.983 / 0.983 | 0.940 | 0.942 | 8 | 4 | no / no |
| Correspondence | 0.58 | 0.63 | 1.000 / 1.000 | 0.989 | 0.989 | 5 | 5 | yes / yes |
| Insurance | 0.66 | 0.77 | 1.000 / 1.000 | 0.990 | 0.990 | 7 | 6 | yes / yes |
| Merger | 0.93 | 0.95 | 1.000 / 1.000 | 0.896 | 0.896 | 1 | 1 | no / no |

Verdict mix, 3.3.0 to 3.5.0:

| Verdict | 3.3.0 | 3.5.0 |
| --- | --- | --- |
| Continue, sorter correct | 945 | 974 |
| Subclass correction | 30 | 12 |
| Multiple documents | 17 | 9 |
| Reclassify | 8 | 5 |

## Figures

![Subclass accuracy, 3.5.0](figures/reviewer-calibration-jev-1.14-v3.5.0.subclass.svg)
![Subclass accuracy, 3.3.0](figures/reviewer-calibration-jev-1.14-v3.3.0.subclass.svg)
![Class confidence, 3.5.0](figures/reviewer-calibration-jev-1.14-v3.5.0.confidence.svg)
![Risk and coverage, 3.5.0](figures/reviewer-calibration-jev-1.14-v3.5.0.risk-coverage.svg)

The confidence figures colour parks by the run's own flat routing, not by the calibrated cutoffs. The
cutoff routing is in `reviewer-calibration-jev-1.14-v3.5.0.json` under `routing_at_cutoffs`.

## Next

1. Put 3.5.0 into the production slices with these cutoffs, after a paired dev pipeline check: HF-062 has to be in the pipeline for the reasoning to reach the reviewer.
2. Gate the reviewer's reclassification on a higher probability than a continue, so the sorter's class stands unless the reviewer is very sure.
3. Contract, corporate and merger cannot certify at this calibration size. They need more calibration documents, not a looser rule.

Reproduce:
`python scripts/calibrate_reviewer.py --run reviewer-calibration-jev-1.14-v3.5.0 --targets data/handoff/sorter-qwen3.7-flash/train.targets.jsonl`
(and `--labels` for the label-truth sensitivity, `reviewer-calibration-jev-1.14-v3.5.0.labels.json`).
