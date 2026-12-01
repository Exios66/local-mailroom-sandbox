# rc.17 dev25 comparison v1: the judge-fix bundle (HF-052 and whole-document reads) against the control

Exploratory dev evidence. Same 25 documents (dataset sha256 `46f13e20…`, overlay `9.3.1-rc.17`), the same
Qwen sorter, specialists and judge (`qwen/qwen3.7-flash`), and the same Jev 1.14 reviewer. The treatment is a
bundle: HF-052 (`judge_reasoning_first`), whole-document reads (`long_document_head: false`) and the fitted verifier
output cap, so a difference from the control cannot be attributed to HF-052 alone. Machine-checked
readout: [comparison-v1.json](comparison-v1.json). Arms not run: `luna-qwen` (cancelled at 3/25), `jev-sonnet`,
`luna-sonnet`.

| Run | Archived (correct / wrong) | Review | Gate review rate | Gate wrong-archive rate | Parked with score ≥ 0.9 | Calls | Reported cost |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| [smoke](rb1-r13b-dev25-rc17-pipeline-qwen-jev-smoke-short-merger/i01/gate.md) | 4 / 2 | 19 | 0.750 | 0.333 | 6 of 19 | 167 | $0.0781 |
| [control `jev-qwen`](rb1-r13b-dev25-rc17-cmp-jev-qwen/i01/gate.md) | 2 / 4 | 19 | 0.750 | 0.667 | 5 of 19 | 163 | $0.0897 |
| [`jev-qwen-rf`](rb1-r13b-dev25-rc17-cmp-jev-qwen-rf/i01/gate.md) | 7 / 4 | 14 | 0.583 | 0.400 | 2 of 14 | 161 | $0.0814 |

All three runs fail the production slice gate. The bars are a review rate of at most 0.05 and a wrong-archive rate of at most 0.02.

## Findings

- **The judge fix works as intended.** Judge `partial` verdicts fell from 14 to 8 and `complete` rose from 6
  to 12. Paired against the control: 4 documents moved from review to correct archive, 1 moved from wrong to
  correct archive, 1 moved from review to wrong archive and 14 stayed in review. With n = 25 this is a direction,
  not a significant result.
- **Most remaining parks are now real extraction problems.** Only 2 of the 14 parked documents score at or
  above the 0.9 target, against 5 of 19 in the control. Parked scores range from 0.19 to 0.94.
- **The bottleneck is specialist extraction quality, not the reviewer or the judge.** Mean headline score is
  0.70 for contracts, with 0 of 6 archived, and 0.59 for insurance claims. The Jev reviewer accepted 20 of 25
  documents at about 0.98 confidence. Only 4 parks involve the reviewer, and 2 of those are insurance
  claims that the classification arbiter escalated, both scoring 0.0.
- **Wrong archives are near misses.** Three of the four score between 0.83 and 0.86 against the 0.9 bar; the
  fourth scores 0.60 and is wrong in every run. The judge passes these as `complete`.
- **No cost-direction claim is made.** Calls and reported cost are within noise at 25 documents.

## What this means for spend

- `luna-qwen` swaps only the reviewer, which is not the bottleneck here, so its expected information value is low.
- `jev-sonnet` tests whether a stronger judge catches the 0.83–0.86 near misses. A positive result would lower
  wrong archives but raise the review rate.
- The largest lever is extraction quality for contracts and insurance claims. That needs a specialist-focused
  diagnostic of the missing and wrong fields on the 14 parked documents, which can be done offline from these
  traces, before any further paid arm.
