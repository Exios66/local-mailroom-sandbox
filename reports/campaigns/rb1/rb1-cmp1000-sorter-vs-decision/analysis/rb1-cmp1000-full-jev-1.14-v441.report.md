# rb1-cmp1000 full: jev-1.14 (decision sorter, 4.4.1)

Experiment `rb1-cmp1000` (plan: [2026-12-01-rb1-cmp1000.md](../../../../../docs/design/plans/2026-12-01-rb1-cmp1000.md)), stage **full**, 1000 paired documents, corpus revision `cb1e8c988bfd`, labels 9.3.1-rc.18 with the reviewed subclass corrections (SHF-013). Generated offline by `sandbox sorter-cmp report --stage full` from the finished runs; do not edit.

## Headline

| Arm | Model | n | Failed | Class acc | Macro-F1 | Macro P | Macro R | Subclass acc | Unit acc | ECE | AUROC |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| jev-1.14 (decision sorter, 4.4.1) | `typesafe/jev-1.14` | 1000 | 1 | 98.7% | 99.1% | 99.1% | 99.0% | 85.5% | 85.6% | 0.023 | 0.998 |

## Speed and cost

| Arm | Latency mean | p50 | p95 | p99 | Max | Run wall | Docs/min | Billed cost | Basis | Billed docs | Per 1k docs | Prompt tokens | Completion tokens |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| jev-1.14 (decision sorter, 4.4.1) | 525 ms | 410 ms | 1,451 ms | 2,037 ms | 3,490 ms | 67 s | 904.3 | $0.5194 | list_price | 999/1000 | – | 12,367,531 | 897,233 |

Billed cost is the provider's `usage.cost` when every document reported one, otherwise the list price (`Basis`). Latency is per request; run wall is the run's start to done.

## Context reach

| Arm | Longest document read | Its prompt tokens | Refused over context | Shortest refused |
| --- | --- | --- | --- | --- |
| jev-1.14 (decision sorter, 4.4.1) | 739,511 chars | 165,398 | 1 | 616,016 chars |


Every arm reads whole documents. A document longer than a decision model's context is refused (Decisions API `max_tokens_exceeded`) and scored as a failure; the model's limit lies between its longest document read and its shortest refused.

## Human review at the class-calibrated cutoffs

| Arm | To a person | Review rate | Reviews avoided vs all-human | Misroutes | Per 1k | Unattended class acc | Unattended subclass acc | Subclass wrong unattended | Avoidable reviews | Review hours | Hours per 1k | Reasons |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| jev-1.14 (decision sorter, 4.4.1) | 26/1000 | 2.6% | 97.4% | 2 | 2.0 | 99.8% | 86.8% | 127 | 10 | 6.4 | 6.4 | below_cutoff 9, contract_park 14, failed 1, unknown_class 2 |

A document goes to a person when its arm failed, gave no or an unknown class or no confidence, answered below its predicted class's cutoff, or (decision arms) parked it by the question set's contract. A misroute is a wrong class that continued unattended.

### Out of sample (730 documents)

Every arm without the 270 documents that the primary cutoffs of Luna (decision sorter, 4.4.1) were fitted on.

| Arm | To a person | Review rate | Reviews avoided vs all-human | Misroutes | Per 1k | Unattended class acc | Unattended subclass acc | Subclass wrong unattended | Avoidable reviews | Review hours | Hours per 1k | Reasons |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| jev-1.14 (decision sorter, 4.4.1) | 18/730 | 2.5% | 97.5% | 2 | 2.7 | 99.7% | 86.9% | 91 | 6 | 4.0 | 5.5 | below_cutoff 5, contract_park 11, failed 1, unknown_class 1 |

A document goes to a person when its arm failed, gave no or an unknown class or no confidence, answered below its predicted class's cutoff, or (decision arms) parked it by the question set's contract. A misroute is a wrong class that continued unattended.

### Sensitivity cutoffs

| Arm | Set | To a person | Review rate | Misroutes | Unattended class acc | Source |
| --- | --- | --- | --- | --- | --- | --- |
| jev-1.14 (decision sorter, 4.4.1) | reviewer-3.3.0 | 25/1000 | 2.5% | 2 | 99.8% | `reports/reviewer-calibration/reviewer-calibration-jev-1.14-v3.3.0.json` |
| jev-1.14 (decision sorter, 4.4.1) | sorter-role-4.4.0 | 22/1000 | 2.2% | 2 | 99.8% | `reports/reviewer-calibration/reviewer-calibration-jev-1.14-sorter-v4.4.0.json` |

## Review by truth class (primary cutoffs)

| Class | jev-1.14 (decision sorter, 4.4.1) |
| --- | --- |
| contract | 7 / 240 / 0 |
| corporate_record | 3 / 161 / 0 |
| correspondence | 7 / 244 / 2 |
| insurance_claim | 6 / 273 / 0 |
| merger_agreement | 3 / 56 / 0 |

Cells: documents to a person / continued unattended / misroutes among them.

## One cutoff for every class

| Cutoff | jev-1.14 (decision sorter, 4.4.1) |
| --- | --- |
| 0.00 | 17 to a person, 6 misroutes |
| 0.50 | 19 to a person, 4 misroutes |
| 0.60 | 23 to a person, 1 misroutes |
| 0.70 | 29 to a person, 0 misroutes |
| 0.80 | 39 to a person, 0 misroutes |
| 0.85 | 46 to a person, 0 misroutes |
| 0.90 | 55 to a person, 0 misroutes |
| 0.95 | 166 to a person, 0 misroutes |
| 0.98 | 238 to a person, 0 misroutes |
| 0.99 | 283 to a person, 0 misroutes |

## Class precision, recall and F1

| Class | Support | jev-1.14 (decision sorter, 4.4.1) P / R / F1 |
| --- | --- | --- |
| contract | 247 | 98.8% / 98.4% / 98.6% |
| corporate_record | 164 | 98.8% / 100.0% / 99.4% |
| correspondence | 251 | 98.0% / 98.8% / 98.4% |
| insurance_claim | 279 | 100.0% / 97.8% / 98.9% |
| merger_agreement | 59 | 100.0% / 100.0% / 100.0% |

## Class confusion

**jev-1.14 (decision sorter, 4.4.1)** (rows truth, columns predicted)

| Truth \ predicted | contract | corporate_record | correspondence | insurance_claim | merger_agreement | __failed__ | unknown |
| --- | --- | --- | --- | --- | --- | --- | --- |
| contract | 243 | 2 | 1 | 0 | 0 | 1 | 0 |
| corporate_record | 0 | 164 | 0 | 0 | 0 | 0 | 0 |
| correspondence | 3 | 0 | 248 | 0 | 0 | 0 | 0 |
| insurance_claim | 0 | 0 | 4 | 273 | 0 | 0 | 2 |
| merger_agreement | 0 | 0 | 0 | 0 | 59 | 0 | 0 |

## Subclass accuracy

| Class | jev-1.14 (decision sorter, 4.4.1) |
| --- | --- |
| contract | 218/247 (88.3%; 89.7%) |
| corporate_record | 153/164 (93.3%; 93.3%) |
| correspondence | 169/251 (67.3%; 68.1%) |
| insurance_claim | 273/279 (97.8%; 100.0%) |
| merger_agreement | 42/59 (71.2%; 71.2%) |

Cells: correct / scored (accuracy; accuracy given the right class). Most frequent subclass errors:

- jev-1.14 (decision sorter, 4.4.1): contract: ip → license (3); contract: development → license (3); contract: service → consulting (2); corporate_record: articles_of_incorporation → charter_amendment (10); corporate_record: board_resolution → bylaws (1); correspondence: email → meeting_request (17); correspondence: email → notice (13); correspondence: notice → memo (8); merger_agreement: other → all_stock (6); merger_agreement: other → all_cash (5); merger_agreement: other → mixed_cash_stock (4)

## Exposure strata

| Stratum | n | Class acc |
| --- | --- | --- |
| never_tuned | 2 | 100.0% |
| train_untuned | 515 | 98.8% |
| tuned | 483 | 98.6% |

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
rb1-cmp1000-jev-1.14-v441: class precision / recall / F1 (support), macro P 99.1 R 99.0
  contract           P   98.8 R   98.4 F1   98.6 (247)
  corporate_record   P   98.8 R  100.0 F1   99.4 (164)
  correspondence     P   98.0 R   98.8 F1   98.4 (251)
  insurance_claim    P  100.0 R   97.8 F1   98.9 (279)
  merger_agreement   P  100.0 R  100.0 F1  100.0 (59)
  confusion (rows truth, columns predicted):   contract corporate_ correspond insurance_ merger_agr __failed__    unknown
  contract                                          243          2          1          0          0          1          0
  corporate_record                                    0        164          0          0          0          0          0
  correspondence                                      3          0        248          0          0          0          0
  insurance_claim                                     0          0          4        273          0          0          2
  merger_agreement                                    0          0          0          0         59          0          0
  latency ms: mean 525 p50 410 p90 772 p95 1451 p99 2037 max 3490
  subclass contract           218/247 (88.3), given class 89.7; top errors ip->license 3, development->license 3, service->consulting 2, maintenance->license 2
  subclass corporate_record   153/164 (93.3), given class 93.3; top errors articles_of_incorporation->charter_amendment 10, board_resolution->bylaws 1
  subclass correspondence     169/251 (67.3), given class 68.1; top errors email->meeting_request 17, email->notice 13, notice->memo 8, email->letter 7
  subclass insurance_claim    273/279 (97.8), given class 100.0
  subclass merger_agreement   42/59 (71.2), given class 71.2; top errors other->all_stock 6, other->all_cash 5, other->mixed_cash_stock 4, mixed_cash_stock->all_cash 1
rb1-cmp1000-jev-1.14-v441 review at primary cutoffs: 26/1000 to a person (2.6), 974 unattended (97.4 fewer reviews than all-human), est. 6.4 h (6.4 h/1k)
  unattended class acc 99.8, misroutes 2 (2.0/1k), subclass wrong 127, avoidable reviews 10; reasons {'below_cutoff': 9, 'contract_park': 14, 'failed': 1, 'unknown_class': 2}
rb1-cmp1000-jev-1.14-v441 review at reviewer-3.3.0 cutoffs: 25/1000 to a person (2.5), 975 unattended (97.5 fewer reviews than all-human), est. 5.5 h (5.5 h/1k)
  unattended class acc 99.8, misroutes 2 (2.0/1k), subclass wrong 127, avoidable reviews 9; reasons {'below_cutoff': 8, 'contract_park': 14, 'failed': 1, 'unknown_class': 2}
rb1-cmp1000-jev-1.14-v441 review at sorter-role-4.4.0 cutoffs: 22/1000 to a person (2.2), 978 unattended (97.8 fewer reviews than all-human), est. 4.7 h (4.7 h/1k)
  unattended class acc 99.8, misroutes 2 (2.0/1k), subclass wrong 128, avoidable reviews 7; reasons {'below_cutoff': 5, 'contract_park': 14, 'failed': 1, 'unknown_class': 2}
out of sample: 730 documents, leaving out the 270 a primary cutoff set was fitted on (rb1-cmp1000-luna-v441)
  rb1-cmp1000-jev-1.14-v441: 18/730 to a person (2.5), misroutes 2 (2.7/1k), unattended class acc 99.7
rb1-cmp1000-jev-1.14-v441 one cutoff for every class (cutoff: to a person / misroutes): 0.00: 17/6  0.50: 19/4  0.60: 23/1  0.70: 29/0  0.80: 39/0  0.85: 46/0  0.90: 55/0  0.95: 166/0  0.98: 238/0  0.99: 283/0
```
