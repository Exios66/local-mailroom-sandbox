# rb1-cmp1000 smoke: Haiku 5.5 (LLM sorter) vs Luna (decision sorter, 4.4.1)

Experiment `rb1-cmp1000` (plan: [2026-12-01-rb1-cmp1000.md](../../../../../docs/design/plans/2026-12-01-rb1-cmp1000.md)), stage **smoke**, 25 paired documents, corpus revision `cb1e8c988bfd`, labels 9.3.1-rc.18 with the reviewed subclass corrections (SHF-013). Generated offline by `sandbox sorter-cmp report --stage smoke` from the finished runs; do not edit.

> Smoke stage: 25 documents chosen to exercise the plumbing and the longest reads. These figures check that every arm runs, bills and scores; they are not evidence about the arms.

## Headline

| Arm | Model | n | Failed | Class acc | Macro-F1 | Macro P | Macro R | Subclass acc | Unit acc | ECE | AUROC |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Haiku 5.5 (LLM sorter) | `anthropic/claude-haiku-5.5` | 25 | 0 | 100.0% | 100.0% | 100.0% | 100.0% | 60.0% | 72.0% | 0.075 | – |
| Luna (decision sorter, 4.4.1) | `openai/gpt-6-luna-decisions` | 25 | 0 | 100.0% | 100.0% | 100.0% | 100.0% | 76.0% | 76.0% | 0.023 | – |

## Speed and cost

| Arm | Latency mean | p50 | p95 | p99 | Max | Run wall | Docs/min | Billed cost | Basis | Billed docs | Per 1k docs | Prompt tokens | Completion tokens |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Haiku 5.5 (LLM sorter) | 2,324 ms | 2,140 ms | 4,593 ms | 6,349 ms | 6,349 ms | 8 s | 185.8 | $0.6594 | provider | 25/25 | $26.3756 | 1,583,504 | 4,538 |
| Luna (decision sorter, 4.4.1) | 752 ms | 611 ms | 1,627 ms | 1,892 ms | 1,892 ms | 3 s | 577.0 | $0.1055 | provider | 25/25 | $4.2195 | 1,054,879 | 0 |

Billed cost is the provider's `usage.cost` when every document reported one, otherwise the list price (`Basis`). Latency is per request; run wall is the run's start to done.

## Context reach

| Arm | Longest document read | Its prompt tokens | Refused over context | Shortest refused |
| --- | --- | --- | --- | --- |
| Haiku 5.5 (LLM sorter) | 739,511 chars | 247,594 | 0 | – |
| Luna (decision sorter, 4.4.1) | 739,511 chars | 154,853 | 0 | – |


Every arm reads whole documents. A document longer than a decision model's context is refused (Decisions API `max_tokens_exceeded`) and scored as a failure; the model's limit lies between its longest document read and its shortest refused.

## Decision table

| Arm | Class acc | Subclass acc | Unit acc | To a person | Misroutes | Unattended class acc | AURC | Worst-class recall | ECE | Billed / 1k docs | Prompt tokens / doc | p99 latency |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Haiku 5.5 (LLM sorter) | 100.0% (86.7–100.0) | 60.0% (40.7–76.6) | 72.0% (52.4–85.7) | 76.0% (56.6–88.5) | 0.0% (0.0–13.3) | 100.0% (61.0–100.0) | 0.0000 | 100.0% (merger_agreement) | 0.075 | $26.3756 | 63,340 | 6,349 ms |
| Luna (decision sorter, 4.4.1) | 100.0% (86.7–100.0) | 76.0% (56.6–88.5) | 76.0% (56.6–88.5) | 12.0% (4.2–30.0) | 0.0% (0.0–13.3) | 100.0% (85.1–100.0) | 0.0000 | 100.0% (merger_agreement) | 0.023 | $4.2195 | 42,195 | 1,892 ms |

Rates with 95% Wilson intervals. To a person, misroutes (auto-routed with the wrong class, per document) and unattended accuracy are at the primary (staging) cutoffs. AURC is the mean class error over every coverage, documents taken by falling confidence (lower is better). Billed / 1k counts an over-context refusal as $0.

## Review at each arm's own tuned cutoffs (cross-fitted)

| Arm | To a person (staging) | Misroutes (staging) | To a person (tuned) | Misroutes (tuned) | Unattended class acc (tuned) | Tuned cutoffs (all 1,000; in-sample) |
| --- | --- | --- | --- | --- | --- | --- |
| Haiku 5.5 (LLM sorter) | 19 | 0 | 2 | 0 | 100.00% | contract 0.80, corporate_record 0.93, correspondence 0.90, insurance_claim 0.95, merger_agreement 0.93 |
| Luna (decision sorter, 4.4.1) | 3 | 0 | 4 | 0 | 100.00% | contract 0.99, corporate_record 1.00, correspondence 0.97, insurance_claim 0.72, merger_agreement 0.96 |

Each arm's cutoffs are fitted on its own answers the way `scripts/calibrate_reviewer.py` fits them: per predicted class, the lowest confidence at which accepted answers reach 95%. The counts are out of fold (5 seeded folds, each scored at cutoffs fitted on the other four), so no document is scored at cutoffs fitted on it. The cutoffs shown are fitted on all documents, as a deployment would set them; scoring them on these documents would be in-sample.

## Who sends what to a person (staging cutoffs)

| Pair (A vs B) | Both | Only A | Only B | Neither | A's extra reviews that catch a B misroute | B's extra reviews that catch an A misroute |
| --- | --- | --- | --- | --- | --- | --- |
| Haiku 5.5 (LLM sorter) vs Luna (decision sorter, 4.4.1) | 3 | 16 | 0 | 6 | 0 | 0 |

## Who sends what to a person (tuned cutoffs, out of fold)

| Pair (A vs B) | Both | Only A | Only B | Neither | A's extra reviews that catch a B misroute | B's extra reviews that catch an A misroute |
| --- | --- | --- | --- | --- | --- | --- |
| Haiku 5.5 (LLM sorter) vs Luna (decision sorter, 4.4.1) | 1 | 1 | 3 | 20 | 0 | 0 |

## Break-even review cost

Total cost per 1,000 documents = billed API cost + documents sent to a person per 1,000 × the cost of one review. The review cost is an assumption, not a measurement; misroutes are not priced.

### Staging cutoffs

| Arm | API / 1k docs | Basis | Reviews / 1k | Misroutes / 1k | At $0.25 | At $1.00 | At $5.00 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| Haiku 5.5 (LLM sorter) | $26.3756 | billed | 760 | 0 | $216.38 | $786.38 | $3,826.38 |
| Luna (decision sorter, 4.4.1) | $4.2195 | billed | 120 | 0 | $34.22 | $124.22 | $604.22 |


Lowest total: Luna (decision sorter, 4.4.1) from $0.0000 a review.

### Tuned cutoffs, out of fold

| Arm | API / 1k docs | Basis | Reviews / 1k | Misroutes / 1k | At $0.25 | At $1.00 | At $5.00 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| Haiku 5.5 (LLM sorter) | $26.3756 | billed | 80 | 0 | $46.38 | $106.38 | $426.38 |
| Luna (decision sorter, 4.4.1) | $4.2195 | billed | 160 | 0 | $44.22 | $164.22 | $804.22 |

- Haiku 5.5 (LLM sorter) and Luna (decision sorter, 4.4.1) cost the same at $0.2770 a review.

Lowest total: Luna (decision sorter, 4.4.1) from $0.0000 a review; Haiku 5.5 (LLM sorter) from $0.2770 a review.

Not a cost comparison: n = 25 < 1000.

## Human review at the class-calibrated cutoffs

| Arm | To a person | Review rate | Reviews avoided vs all-human | Misroutes | Per 1k | Unattended class acc | Unattended subclass acc | Subclass wrong unattended | Avoidable reviews | Review hours | Hours per 1k | Reasons |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Haiku 5.5 (LLM sorter) | 19/25 | 76.0% | 24.0% | 0 | 0.0 | 100.0% | 100.0% | 0 | 9 | 6.8 | 270.4 | below_cutoff 19 |
| Luna (decision sorter, 4.4.1) | 3/25 | 12.0% | 88.0% | 0 | 0.0 | 100.0% | 72.7% | 6 | 3 | 1.6 | 66.0 | below_cutoff 2, contract_park 1 |

A document goes to a person when its arm failed, gave no or an unknown class or no confidence, answered below its predicted class's cutoff, or (decision arms) parked it by the question set's contract. A misroute is a wrong class that continued unattended.

### Out of sample (17 documents)

Every arm without the 8 documents that the primary cutoffs of Luna (decision sorter, 4.4.1) were fitted on.

| Arm | To a person | Review rate | Reviews avoided vs all-human | Misroutes | Per 1k | Unattended class acc | Unattended subclass acc | Subclass wrong unattended | Avoidable reviews | Review hours | Hours per 1k | Reasons |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Haiku 5.5 (LLM sorter) | 11/17 | 64.7% | 35.3% | 0 | 0.0 | 100.0% | 100.0% | 0 | 7 | 2.8 | 162.7 | below_cutoff 11 |
| Luna (decision sorter, 4.4.1) | 0/17 | 0.0% | 100.0% | 0 | 0.0 | 100.0% | 76.5% | 4 | 0 | 0.0 | 0.0 | – |

A document goes to a person when its arm failed, gave no or an unknown class or no confidence, answered below its predicted class's cutoff, or (decision arms) parked it by the question set's contract. A misroute is a wrong class that continued unattended.

### Review change against the reference

| Arm | To a person (arm / reference) | Reduction | Share | Hours saved | Misroutes (arm / ref) |
| --- | --- | --- | --- | --- | --- |
| Luna (decision sorter, 4.4.1) | 3 / 19 | 16 | 84.2% | 5.1 | 0 / 0 |

## Review by truth class (primary cutoffs)

| Class | Haiku 5.5 (LLM sorter) | Luna (decision sorter, 4.4.1) |
| --- | --- | --- |
| contract | 5 / 0 / 0 | 0 / 5 / 0 |
| corporate_record | 3 / 2 / 0 | 0 / 5 / 0 |
| correspondence | 4 / 0 / 0 | 0 / 4 / 0 |
| insurance_claim | 0 / 4 / 0 | 0 / 4 / 0 |
| merger_agreement | 7 / 0 / 0 | 3 / 4 / 0 |

Cells: documents to a person / continued unattended / misroutes among them.

## One cutoff for every class

| Cutoff | Haiku 5.5 (LLM sorter) | Luna (decision sorter, 4.4.1) |
| --- | --- | --- |
| 0.00 | 0 to a person, 0 misroutes | 1 to a person, 0 misroutes |
| 0.50 | 0 to a person, 0 misroutes | 1 to a person, 0 misroutes |
| 0.60 | 0 to a person, 0 misroutes | 1 to a person, 0 misroutes |
| 0.70 | 0 to a person, 0 misroutes | 1 to a person, 0 misroutes |
| 0.80 | 0 to a person, 0 misroutes | 2 to a person, 0 misroutes |
| 0.85 | 3 to a person, 0 misroutes | 2 to a person, 0 misroutes |
| 0.90 | 3 to a person, 0 misroutes | 2 to a person, 0 misroutes |
| 0.95 | 16 to a person, 0 misroutes | 3 to a person, 0 misroutes |
| 0.98 | 25 to a person, 0 misroutes | 7 to a person, 0 misroutes |
| 0.99 | 25 to a person, 0 misroutes | 8 to a person, 0 misroutes |

## Class precision, recall and F1

| Class | Support | Haiku 5.5 (LLM sorter) P / R / F1 | Luna (decision sorter, 4.4.1) P / R / F1 |
| --- | --- | --- | --- |
| contract | 5 | 100.0% / 100.0% / 100.0% | 100.0% / 100.0% / 100.0% |
| corporate_record | 5 | 100.0% / 100.0% / 100.0% | 100.0% / 100.0% / 100.0% |
| correspondence | 4 | 100.0% / 100.0% / 100.0% | 100.0% / 100.0% / 100.0% |
| insurance_claim | 4 | 100.0% / 100.0% / 100.0% | 100.0% / 100.0% / 100.0% |
| merger_agreement | 7 | 100.0% / 100.0% / 100.0% | 100.0% / 100.0% / 100.0% |

## Class confusion

**Haiku 5.5 (LLM sorter)** (rows truth, columns predicted)

| Truth \ predicted | contract | corporate_record | correspondence | insurance_claim | merger_agreement |
| --- | --- | --- | --- | --- | --- |
| contract | 5 | 0 | 0 | 0 | 0 |
| corporate_record | 0 | 5 | 0 | 0 | 0 |
| correspondence | 0 | 0 | 4 | 0 | 0 |
| insurance_claim | 0 | 0 | 0 | 4 | 0 |
| merger_agreement | 0 | 0 | 0 | 0 | 7 |

**Luna (decision sorter, 4.4.1)** (rows truth, columns predicted)

| Truth \ predicted | contract | corporate_record | correspondence | insurance_claim | merger_agreement |
| --- | --- | --- | --- | --- | --- |
| contract | 5 | 0 | 0 | 0 | 0 |
| corporate_record | 0 | 5 | 0 | 0 | 0 |
| correspondence | 0 | 0 | 4 | 0 | 0 |
| insurance_claim | 0 | 0 | 0 | 4 | 0 |
| merger_agreement | 0 | 0 | 0 | 0 | 7 |

## Subclass accuracy

| Class | Haiku 5.5 (LLM sorter) | Luna (decision sorter, 4.4.1) |
| --- | --- | --- |
| contract | 2/5 (40.0%; 40.0%) | 2/5 (40.0%; 40.0%) |
| corporate_record | 5/5 (100.0%; 100.0%) | 5/5 (100.0%; 100.0%) |
| correspondence | 3/4 (75.0%; 75.0%) | 3/4 (75.0%; 75.0%) |
| insurance_claim | 4/4 (100.0%; 100.0%) | 4/4 (100.0%; 100.0%) |
| merger_agreement | 1/7 (14.3%; 14.3%) | 5/7 (71.4%; 71.4%) |

Cells: correct / scored (accuracy; accuracy given the right class). Most frequent subclass errors:

- Haiku 5.5 (LLM sorter): contract: service → supply (1); contract: collaboration → other (1); contract: maintenance → license (1); correspondence: press_release → email (1); merger_agreement: all_stock → mixed_cash_stock (3); merger_agreement: other → mixed_cash_stock (2); merger_agreement: all_cash → mixed_cash_stock (1)
- Luna (decision sorter, 4.4.1): contract: service → other (1); contract: service → maintenance (1); contract: maintenance → license (1); correspondence: meeting_request → notice (1); merger_agreement: other → mixed_cash_stock (1); merger_agreement: other → all_cash (1)

## Paired tests against the reference

| Arm | Δ class acc (95% CI) | Δ macro-F1 (95% CI) | Δ unit acc (95% CI) | McNemar class p | Macro-F1 permutation p | Non-inferior macro-F1 | Non-inferior unit |
| --- | --- | --- | --- | --- | --- | --- | --- |
| Luna (decision sorter, 4.4.1) | +0.0 (+0.0, +0.0) | +0.0 (+0.0, +0.0) | +4.0 (-12.0, +20.0) | 1.0000 | 1.0000 | False | False |

Δ is the arm minus the reference, Haiku 5.5 (LLM sorter). Non-inferiority margins: macro-F1 0.02, unit accuracy 0.04.

Cost claim: not made: n = 25, under 1,000 paired documents

Exposure strata of each pair are in the JSON (`strata`).

## Limits

- The jev and Luna cutoffs were calibrated in the reviewer role (question sets 3.5.0 and 2.0.0), not as stand-alone sorters on 4.4.1; the LLM sorter bands were set for the production sorter model (qwen3.7-flash), not Haiku. Review figures measure how those production targets transfer, not a fresh calibration.
- Luna's primary cutoffs were fitted on 270 of these documents, all 59 merger agreements among them; `primary_out_of_sample` repeats every arm's review on the other 730, which hold no merger agreement.
- 483 of the 900 dev documents were read by earlier prompt or question-set work (`tuned`); the strata table reports never-tuned, train-untuned and tuned documents separately.
- The arms run one after another, so latency and wall time also reflect the provider's load at that hour.
- merger_agreement has 59 documents: its per-class figures have wide intervals.
- Every arm reads whole documents. A document longer than a decision model's context window is refused (Decisions API `max_tokens_exceeded`) and scored as that arm's failure, not read in part.
- The 4.4.x correspondence meeting-request and demand markers are known to misfire; correspondence subclass is the decision arms' weakest field.
- Review hours use the assumed constants in config/review_cost.yaml, not a measurement.
- A cost direction is stated only from provider-billed costs on 1,000 paired documents (COST_CLAIM_MIN_DOCS).

## Full digest

```text
sorter arms: reference rb1-cmp1000-smoke-haiku-5.5, set (all paired), n=25, revision cb1e8c98
run                                          model                                 acc    mF1    sub   unit fail    ECE  floor  AUROC   p50ms   p95ms     $/1k     $/ok
rb1-cmp1000-smoke-haiku-5.5                  anthropic/claude-haiku-5.5          100.0  100.0   60.0   72.0    0  0.075  0.110      -    2140    4593 $26.3756  $0.0264
  rb1-cmp1000-smoke-haiku-5.5: macro-FPR 0.0  macro-FNR 0.0  accurate cost $0.6594 (provider)  run wall 8.3s
rb1-cmp1000-smoke-luna-v441                  openai/gpt-6-luna-decisions         100.0  100.0   76.0   76.0    0  0.023  0.057      -     611    1627  $4.2195  $0.0042
  rb1-cmp1000-smoke-luna-v441: macro-FPR 0.0  macro-FNR 0.0  accurate cost $0.1055 (provider)  run wall 2.7s
  rb1-cmp1000-smoke-haiku-5.5: 2 reviewed subclass correction(s) applied (SHF-013); on the Hub truth sub 52.0 unit 64.0
  rb1-cmp1000-smoke-luna-v441: 2 reviewed subclass correction(s) applied (SHF-013); on the Hub truth sub 72.0 unit 72.0
  rb1-cmp1000-smoke-haiku-5.5: to a person 23/25 (92.0), auto-routed acc 100.0, unit 100.0; reasons {'below_high_band': 23}
  rb1-cmp1000-smoke-luna-v441: to a person 1/25 (4.0), auto-routed acc 100.0, unit 75.0; reasons {'document_form': 1}
runtime (compared documents)                 conc  active s   run s  latency s  docs/min  /worker  h/100k  speed-up
  rb1-cmp1000-smoke-haiku-5.5                    8       8.1     8.3       58.1       186     25.8     9.0      1.0x
  rb1-cmp1000-smoke-luna-v441                    8       2.6     2.7       18.8       577     79.8     2.9      3.1x
rb1-cmp1000-smoke-haiku-5.5: class precision / recall / F1 (support), macro P 100.0 R 100.0
  contract           P  100.0 R  100.0 F1  100.0 (5)
  corporate_record   P  100.0 R  100.0 F1  100.0 (5)
  correspondence     P  100.0 R  100.0 F1  100.0 (4)
  insurance_claim    P  100.0 R  100.0 F1  100.0 (4)
  merger_agreement   P  100.0 R  100.0 F1  100.0 (7)
  confusion (rows truth, columns predicted):   contract corporate_ correspond insurance_ merger_agr
  contract                                            5          0          0          0          0
  corporate_record                                    0          5          0          0          0
  correspondence                                      0          0          4          0          0
  insurance_claim                                     0          0          0          4          0
  merger_agreement                                    0          0          0          0          7
  latency ms: mean 2324 p50 2140 p90 3075 p95 4593 p99 6349 max 6349
  subclass contract           2/5 (40.0), given class 40.0; top errors service->supply 1, collaboration->other 1, maintenance->license 1
  subclass corporate_record   5/5 (100.0), given class 100.0
  subclass correspondence     3/4 (75.0), given class 75.0; top errors press_release->email 1
  subclass insurance_claim    4/4 (100.0), given class 100.0
  subclass merger_agreement   1/7 (14.3), given class 14.3; top errors all_stock->mixed_cash_stock 3, other->mixed_cash_stock 2, all_cash->mixed_cash_stock 1
rb1-cmp1000-smoke-luna-v441: class precision / recall / F1 (support), macro P 100.0 R 100.0
  contract           P  100.0 R  100.0 F1  100.0 (5)
  corporate_record   P  100.0 R  100.0 F1  100.0 (5)
  correspondence     P  100.0 R  100.0 F1  100.0 (4)
  insurance_claim    P  100.0 R  100.0 F1  100.0 (4)
  merger_agreement   P  100.0 R  100.0 F1  100.0 (7)
  confusion (rows truth, columns predicted):   contract corporate_ correspond insurance_ merger_agr
  contract                                            5          0          0          0          0
  corporate_record                                    0          5          0          0          0
  correspondence                                      0          0          4          0          0
  insurance_claim                                     0          0          0          4          0
  merger_agreement                                    0          0          0          0          7
  latency ms: mean 752 p50 611 p90 1239 p95 1627 p99 1892 max 1892
  subclass contract           2/5 (40.0), given class 40.0; top errors service->other 1, service->maintenance 1, maintenance->license 1
  subclass corporate_record   5/5 (100.0), given class 100.0
  subclass correspondence     3/4 (75.0), given class 75.0; top errors meeting_request->notice 1
  subclass insurance_claim    4/4 (100.0), given class 100.0
  subclass merger_agreement   5/7 (71.4), given class 71.4; top errors other->mixed_cash_stock 1, other->all_cash 1
rb1-cmp1000-smoke-haiku-5.5 review at primary cutoffs: 19/25 to a person (76.0), 6 unattended (24.0 fewer reviews than all-human), est. 6.8 h (270.4 h/1k)
  unattended class acc 100.0, misroutes 0 (0.0/1k), subclass wrong 0, avoidable reviews 9; reasons {'below_cutoff': 19}
rb1-cmp1000-smoke-luna-v441 review at primary cutoffs: 3/25 to a person (12.0), 22 unattended (88.0 fewer reviews than all-human), est. 1.6 h (66.0 h/1k)
  unattended class acc 100.0, misroutes 0 (0.0/1k), subclass wrong 6, avoidable reviews 3; reasons {'below_cutoff': 2, 'contract_park': 1}
out of sample: 17 documents, leaving out the 8 a primary cutoff set was fitted on (rb1-cmp1000-smoke-luna-v441)
  rb1-cmp1000-smoke-haiku-5.5: 11/17 to a person (64.7), misroutes 0 (0.0/1k), unattended class acc 100.0
  rb1-cmp1000-smoke-luna-v441: 0/17 to a person (0.0), misroutes 0 (0.0/1k), unattended class acc 100.0
review vs reference, rb1-cmp1000-smoke-luna-v441: 3 vs 19 to a person (reduction 16, 84.2), misroutes 0 vs 0
rb1-cmp1000-smoke-haiku-5.5 one cutoff for every class (cutoff: to a person / misroutes): 0.00: 0/0  0.50: 0/0  0.60: 0/0  0.70: 0/0  0.80: 0/0  0.85: 3/0  0.90: 3/0  0.95: 16/0  0.98: 25/0  0.99: 25/0
rb1-cmp1000-smoke-luna-v441 one cutoff for every class (cutoff: to a person / misroutes): 0.00: 1/0  0.50: 1/0  0.60: 1/0  0.70: 1/0  0.80: 2/0  0.85: 2/0  0.90: 2/0  0.95: 3/0  0.98: 7/0  0.99: 8/0

rb1-cmp1000-smoke-luna-v441 minus rb1-cmp1000-smoke-haiku-5.5 (points; 95% paired bootstrap, B=2000, seed 20261118):
  class_accuracy      0.00  [0.00, 0.00]
  class_macro_f1      0.00  [0.00, 0.00]
  unit_accuracy       4.00  [-12.00, 20.00]
  macro-F1 swap permutation p=1.0000; McNemar class b=0 c=0 p=1.0000; McNemar unit b=2 c=3 p=1.0000
  noninferiority_macro_f1  margin -2.0 pts: lower95 -13.72, p=1.0000 -> not shown (B worse on 0/25 docs); classes under 29 docs: {'contract': 5, 'corporate_record': 5, 'correspondence': 4, 'insurance_claim': 4}; exempt, under 29: {'merger_agreement': 7}
  noninferiority_unit      margin -4.0 pts: lower95 -23.48, p=0.7404 -> not shown (B worse on 2/25 docs)
  list-price cost per 1k docs $-22.1561 [$-38.4694, $-8.3391], lower-cost p=0.0005
  not a cost comparison yet (n = 25, under 1,000 paired documents)
  stratum train_untuned  n=  15  acc 0.00  mF1 0.00  unit 0.00
  stratum tuned          n=  10  acc 0.00  mF1 0.00  unit 10.00

H5 confirmatory family (Holm, alpha 0.05):
  rb1-cmp1000-smoke-luna-v441:noninferiority_macro_f1                    raw 1.0000  holm 1.0000
  rb1-cmp1000-smoke-luna-v441:noninferiority_unit                        raw 0.7404  holm 1.0000
  rb1-cmp1000-smoke-luna-v441:lower_cost                                 raw 0.0005  holm 0.0015
  rb1-cmp1000-smoke-luna-v441: not supported (noninferiority_macro_f1, noninferiority_unit)
```
