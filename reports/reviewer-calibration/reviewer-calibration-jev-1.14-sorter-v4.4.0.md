# Sorter calibration: typesafe/jev-1.14 as the primary sorter (question sets 4.4.0 and 4.4.1)

jev-1.14 classified the 1,000 runbook-v2 calibration documents from the document alone, with no
handoff. These are the same documents, revision and rc.18 overlay as the reviewer calibrations, so it
pairs document for document with the production LLM sorter (qwen/qwen3.7-flash, the step-1 handoff
run). Truth is the verified class targets. The per-class cutoff rule is the reviewer's, which was
fixed before the run.

## Executive summary

- **On class, the decision sorter beats the LLM sorter: 983 versus 958 of 999 right.**
  - Of its 16 errors, the LLM sorter had 15 right.
  - Eight park. The other 8 are sent on and misroute:
    - three contracts answered as corporate records (the same three documents the reviewer misroutes);
    - three correspondence documents answered as contracts;
    - two insurance claims answered as correspondence at 0.51 and 0.53, just over the low correspondence cutoff (0.51).
- **Correspondence and insurance certify** (Wilson lower bounds 0.984 and 0.990). Contract, corporate record and merger do not, at these sizes.
  - At the calibrated cutoffs it parks 27 of 1,000 documents and misroutes 8.
  - The production pair of LLM sorter and reviewer 3.5.0 parks 9 and misroutes 5 on the same documents.
  - The difference is mostly the form questions: 15 fragment and 8 multiple-document parks. Those questions are 4.1.0's provisional thresholds.
- **Subclass is mixed.**

  | Class | Decision sorter (4.4.0) | LLM sorter |
  | --- | --- | --- |
  | Corporate record | 116 of 122 | 57 |
  | Insurance | 375 of 383 | 335 |
  | Contract | 86 of 105 | 89 |
  | Merger | 17 of 17 | 17 |
  | Correspondence | 72 of 355 | 228 |

- **The correspondence collapse had one cause, and 4.4.1 fixes it.**
  - jev read an email's own From/To/Date/Subject lines as a memo's TO / FROM / DATE / RE block.
  - The memo marker said yes on 172 of 248 emails, and memo comes early in the marker order.
  - 4.4.1 changes only that marker's wording. On the 355 correspondence documents:
    - correspondence subclass rises from 72 to 208, against 228 for the LLM sorter;
    - memo fires on 1 of 248 emails.
  - This is in-sample: the fix came from these documents.
- **Two correspondence markers still miss.**
  - The meeting-request marker fires on 44 of 248 emails.
  - The demand marker finds 0 of 13 demands.
  - Both are the next 4.4.x patch, to be checked on dev, not on these documents again.

| Class | Cutoff | Accuracy (held-out folds) | Lower bound | Parks at the cutoff | Certifies |
| --- | --- | --- | --- | --- | --- |
| Contract | 0.59 | 0.980 | 0.930 | 6 | no |
| Corporate record | 0.80 | 0.983 | 0.941 | 6 | no |
| Correspondence | 0.51 | 0.997 | 0.984 | 13 | yes |
| Insurance | 0.85 | 1.000 | 0.990 | 1 | yes |
| Merger | 0.88 | 1.000 | 0.890 | 3 | no |

## What this means for the pipeline

The decision sorter is the stronger classifier on class, and it costs one input-only request per
document. A hybrid is the natural next arm, and would need a paired dev pipeline run:
- class from the jev decision sorter;
- subclass from whichever source is better per class: jev for corporate and insurance, the LLM sorter or the reviewer for correspondence until the markers are fixed.

The class cutoffs above are the calibrated values for that arm. Nothing changes in production from this
calibration alone.

## Figures

![Class confidence](figures/reviewer-calibration-jev-1.14-sorter-v4.4.0.confidence.svg)
![Risk and coverage](figures/reviewer-calibration-jev-1.14-sorter-v4.4.0.risk-coverage.svg)
![Park reasons](figures/reviewer-calibration-jev-1.14-sorter-v4.4.0.park-reasons.svg)
![Subclass, 4.4.0](figures/reviewer-calibration-jev-1.14-sorter-v4.4.0.subclass.svg)
![Correspondence subclass, 4.4.1](figures/reviewer-calibration-jev-1.14-sorter-v4.4.1-correspondence.subclass.svg)

The subclass figures count archived documents only, so their totals (653 of 973; 205 of 342) differ
slightly from the all-document counts above.

Reproduce: `python scripts/calibrate_reviewer.py --run reviewer-calibration-jev-1.14-sorter-v4.4.0
--targets data/handoff/sorter-qwen3.7-flash/train.targets.jsonl` (and `--labels`). Cost: about $0.45
for 4.4.0 and $0.16 for 4.4.1 (OpenRouter-reported).
