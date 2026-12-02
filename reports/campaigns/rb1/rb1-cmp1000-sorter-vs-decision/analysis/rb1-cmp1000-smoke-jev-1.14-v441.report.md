# rb1-cmp1000 smoke: jev-1.14 (decision sorter, 4.4.1)

Experiment `rb1-cmp1000` (plan: [2026-12-01-rb1-cmp1000.md](../../../../../docs/design/plans/2026-12-01-rb1-cmp1000.md)), stage **smoke**, 25 paired documents, corpus revision `cb1e8c988bfd`, labels 9.3.1-rc.18 with the reviewed subclass corrections (SHF-013). Generated offline by `sandbox sorter-cmp report --stage smoke` from the finished runs; do not edit.

> Smoke stage: 25 documents chosen to exercise the plumbing and the longest reads. These figures check that every arm runs, bills and scores; they are not evidence about the arms.

## Headline

| Arm | Model | n | Failed | Class acc | Macro-F1 | Macro P | Macro R | Subclass acc | Unit acc | ECE | AUROC |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| jev-1.14 (decision sorter, 4.4.1) | `typesafe/jev-1.14` | 25 | 1 | 96.0% | 97.8% | 100.0% | 96.0% | 72.0% | 72.0% | 0.036 | – |

## Speed and cost

| Arm | Latency mean | p50 | p95 | p99 | Max | Run wall | Docs/min | Billed cost | Basis | Billed docs | Per 1k docs | Prompt tokens | Completion tokens |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| jev-1.14 (decision sorter, 4.4.1) | 958 ms | 523 ms | 2,401 ms | 3,117 ms | 3,117 ms | 4 s | 392.4 | $0.0359 | list_price | 24/25 | – | 855,192 | 21,554 |

Billed cost is the provider's `usage.cost` when every document reported one, otherwise the list price (`Basis`). Latency is per request; run wall is the run's start to done.

## Context reach

| Arm | Longest document read | Its prompt tokens | Refused over context | Shortest refused |
| --- | --- | --- | --- | --- |
| jev-1.14 (decision sorter, 4.4.1) | 739,511 chars | 165,398 | 1 | 616,016 chars |


Every arm reads whole documents. A document longer than a decision model's context is refused (Decisions API `max_tokens_exceeded`) and scored as a failure; the model's limit lies between its longest document read and its shortest refused.

## Human review at the class-calibrated cutoffs

| Arm | To a person | Review rate | Reviews avoided vs all-human | Misroutes | Per 1k | Unattended class acc | Unattended subclass acc | Subclass wrong unattended | Avoidable reviews | Review hours | Hours per 1k | Reasons |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| jev-1.14 (decision sorter, 4.4.1) | 1/25 | 4.0% | 96.0% | 0 | 0.0 | 100.0% | 75.0% | 6 | 0 | 0.6 | 22.0 | failed 1 |

A document goes to a person when its arm failed, gave no or an unknown class or no confidence, answered below its predicted class's cutoff, or (decision arms) parked it by the question set's contract. A misroute is a wrong class that continued unattended.

### Out of sample (17 documents)

Every arm without the 8 documents that the primary cutoffs of Luna (decision sorter, 4.4.1) were fitted on.

| Arm | To a person | Review rate | Reviews avoided vs all-human | Misroutes | Per 1k | Unattended class acc | Unattended subclass acc | Subclass wrong unattended | Avoidable reviews | Review hours | Hours per 1k | Reasons |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| jev-1.14 (decision sorter, 4.4.1) | 1/17 | 5.9% | 94.1% | 0 | 0.0 | 100.0% | 75.0% | 4 | 0 | 0.6 | 32.4 | failed 1 |

A document goes to a person when its arm failed, gave no or an unknown class or no confidence, answered below its predicted class's cutoff, or (decision arms) parked it by the question set's contract. A misroute is a wrong class that continued unattended.

### Sensitivity cutoffs

| Arm | Set | To a person | Review rate | Misroutes | Unattended class acc | Source |
| --- | --- | --- | --- | --- | --- | --- |
| jev-1.14 (decision sorter, 4.4.1) | reviewer-3.3.0 | 1/25 | 4.0% | 0 | 100.0% | `reports/reviewer-calibration/reviewer-calibration-jev-1.14-v3.3.0.json` |
| jev-1.14 (decision sorter, 4.4.1) | sorter-role-4.4.0 | 1/25 | 4.0% | 0 | 100.0% | `reports/reviewer-calibration/reviewer-calibration-jev-1.14-sorter-v4.4.0.json` |

## Review by truth class (primary cutoffs)

| Class | jev-1.14 (decision sorter, 4.4.1) |
| --- | --- |
| contract | 1 / 4 / 0 |
| corporate_record | 0 / 5 / 0 |
| correspondence | 0 / 4 / 0 |
| insurance_claim | 0 / 4 / 0 |
| merger_agreement | 0 / 7 / 0 |

Cells: documents to a person / continued unattended / misroutes among them.

## One cutoff for every class

| Cutoff | jev-1.14 (decision sorter, 4.4.1) |
| --- | --- |
| 0.00 | 1 to a person, 0 misroutes |
| 0.50 | 1 to a person, 0 misroutes |
| 0.60 | 1 to a person, 0 misroutes |
| 0.70 | 1 to a person, 0 misroutes |
| 0.80 | 2 to a person, 0 misroutes |
| 0.85 | 3 to a person, 0 misroutes |
| 0.90 | 5 to a person, 0 misroutes |
| 0.95 | 6 to a person, 0 misroutes |
| 0.98 | 8 to a person, 0 misroutes |
| 0.99 | 9 to a person, 0 misroutes |

## Class precision, recall and F1

| Class | Support | jev-1.14 (decision sorter, 4.4.1) P / R / F1 |
| --- | --- | --- |
| contract | 5 | 100.0% / 80.0% / 88.9% |
| corporate_record | 5 | 100.0% / 100.0% / 100.0% |
| correspondence | 4 | 100.0% / 100.0% / 100.0% |
| insurance_claim | 4 | 100.0% / 100.0% / 100.0% |
| merger_agreement | 7 | 100.0% / 100.0% / 100.0% |

## Class confusion

**jev-1.14 (decision sorter, 4.4.1)** (rows truth, columns predicted)

| Truth \ predicted | contract | corporate_record | correspondence | insurance_claim | merger_agreement | __failed__ |
| --- | --- | --- | --- | --- | --- | --- |
| contract | 4 | 0 | 0 | 0 | 0 | 1 |
| corporate_record | 0 | 5 | 0 | 0 | 0 | 0 |
| correspondence | 0 | 0 | 4 | 0 | 0 | 0 |
| insurance_claim | 0 | 0 | 0 | 4 | 0 | 0 |
| merger_agreement | 0 | 0 | 0 | 0 | 7 | 0 |

## Subclass accuracy

| Class | jev-1.14 (decision sorter, 4.4.1) |
| --- | --- |
| contract | 2/5 (40.0%; 50.0%) |
| corporate_record | 5/5 (100.0%; 100.0%) |
| correspondence | 2/4 (50.0%; 50.0%) |
| insurance_claim | 4/4 (100.0%; 100.0%) |
| merger_agreement | 5/7 (71.4%; 71.4%) |

Cells: correct / scored (accuracy; accuracy given the right class). Most frequent subclass errors:

- jev-1.14 (decision sorter, 4.4.1): contract: service → maintenance (1); contract: maintenance → license (1); correspondence: meeting_request → notice (1); correspondence: press_release → email (1); merger_agreement: other → mixed_cash_stock (1); merger_agreement: other → all_cash (1)

## Exposure strata

| Stratum | n | Class acc |
| --- | --- | --- |
| train_untuned | 15 | 93.3% |
| tuned | 10 | 100.0% |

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
rb1-cmp1000-smoke-jev-1.14-v441: class precision / recall / F1 (support), macro P 100.0 R 96.0
  contract           P  100.0 R   80.0 F1   88.9 (5)
  corporate_record   P  100.0 R  100.0 F1  100.0 (5)
  correspondence     P  100.0 R  100.0 F1  100.0 (4)
  insurance_claim    P  100.0 R  100.0 F1  100.0 (4)
  merger_agreement   P  100.0 R  100.0 F1  100.0 (7)
  confusion (rows truth, columns predicted):   contract corporate_ correspond insurance_ merger_agr __failed__
  contract                                            4          0          0          0          0          1
  corporate_record                                    0          5          0          0          0          0
  correspondence                                      0          0          4          0          0          0
  insurance_claim                                     0          0          0          4          0          0
  merger_agreement                                    0          0          0          0          7          0
  latency ms: mean 958 p50 523 p90 1989 p95 2401 p99 3117 max 3117
  subclass contract           2/5 (40.0), given class 50.0; top errors service->maintenance 1, maintenance->license 1
  subclass corporate_record   5/5 (100.0), given class 100.0
  subclass correspondence     2/4 (50.0), given class 50.0; top errors meeting_request->notice 1, press_release->email 1
  subclass insurance_claim    4/4 (100.0), given class 100.0
  subclass merger_agreement   5/7 (71.4), given class 71.4; top errors other->mixed_cash_stock 1, other->all_cash 1
rb1-cmp1000-smoke-jev-1.14-v441 review at primary cutoffs: 1/25 to a person (4.0), 24 unattended (96.0 fewer reviews than all-human), est. 0.6 h (22.0 h/1k)
  unattended class acc 100.0, misroutes 0 (0.0/1k), subclass wrong 6, avoidable reviews 0; reasons {'failed': 1}
rb1-cmp1000-smoke-jev-1.14-v441 review at reviewer-3.3.0 cutoffs: 1/25 to a person (4.0), 24 unattended (96.0 fewer reviews than all-human), est. 0.6 h (22.0 h/1k)
  unattended class acc 100.0, misroutes 0 (0.0/1k), subclass wrong 6, avoidable reviews 0; reasons {'failed': 1}
rb1-cmp1000-smoke-jev-1.14-v441 review at sorter-role-4.4.0 cutoffs: 1/25 to a person (4.0), 24 unattended (96.0 fewer reviews than all-human), est. 0.6 h (22.0 h/1k)
  unattended class acc 100.0, misroutes 0 (0.0/1k), subclass wrong 6, avoidable reviews 0; reasons {'failed': 1}
out of sample: 17 documents, leaving out the 8 a primary cutoff set was fitted on (rb1-cmp1000-smoke-luna-v441)
  rb1-cmp1000-smoke-jev-1.14-v441: 1/17 to a person (5.9), misroutes 0 (0.0/1k), unattended class acc 100.0
rb1-cmp1000-smoke-jev-1.14-v441 one cutoff for every class (cutoff: to a person / misroutes): 0.00: 1/0  0.50: 1/0  0.60: 1/0  0.70: 1/0  0.80: 2/0  0.85: 3/0  0.90: 5/0  0.95: 6/0  0.98: 8/0  0.99: 9/0
```
