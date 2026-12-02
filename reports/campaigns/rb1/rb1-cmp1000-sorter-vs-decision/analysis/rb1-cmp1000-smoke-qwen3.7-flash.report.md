# rb1-cmp1000 smoke: qwen3.7-flash (LLM sorter)

Experiment `rb1-cmp1000` (plan: [2026-12-01-rb1-cmp1000.md](../../../../../docs/design/plans/2026-12-01-rb1-cmp1000.md)), stage **smoke**, 25 paired documents, corpus revision `cb1e8c988bfd`, labels 9.3.1-rc.18 with the reviewed subclass corrections (SHF-013). Generated offline by `sandbox sorter-cmp report --stage smoke` from the finished runs; do not edit.

> Smoke stage: 25 documents chosen to exercise the plumbing and the longest reads. These figures check that every arm runs, bills and scores; they are not evidence about the arms.

## Headline

| Arm | Model | n | Failed | Class acc | Macro-F1 | Macro P | Macro R | Subclass acc | Unit acc | ECE | AUROC |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| qwen3.7-flash (LLM sorter) | `qwen/qwen3.7-flash` | 25 | 0 | 100.0% | 100.0% | 100.0% | 100.0% | 84.0% | 84.0% | 0.021 | – |

## Speed and cost

| Arm | Latency mean | p50 | p95 | p99 | Max | Run wall | Docs/min | Billed cost | Basis | Billed docs | Per 1k docs | Prompt tokens | Completion tokens |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| qwen3.7-flash (LLM sorter) | 5,950 ms | 2,875 ms | 14,210 ms | 31,385 ms | 31,385 ms | 32 s | 47.7 | $0.1312 | provider | 25/25 | $5.2472 | 1,099,001 | 2,736 |

Billed cost is the provider's `usage.cost` when every document reported one, otherwise the list price (`Basis`). Latency is per request; run wall is the run's start to done.

## Context reach

| Arm | Longest document read | Its prompt tokens | Refused over context | Shortest refused |
| --- | --- | --- | --- | --- |
| qwen3.7-flash (LLM sorter) | 739,511 chars | 156,973 | 0 | – |


Every arm reads whole documents. A document longer than a decision model's context is refused (Decisions API `max_tokens_exceeded`) and scored as a failure; the model's limit lies between its longest document read and its shortest refused.

## Human review at the class-calibrated cutoffs

| Arm | To a person | Review rate | Reviews avoided vs all-human | Misroutes | Per 1k | Unattended class acc | Unattended subclass acc | Subclass wrong unattended | Avoidable reviews | Review hours | Hours per 1k | Reasons |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| qwen3.7-flash (LLM sorter) | 2/25 | 8.0% | 92.0% | 0 | 0.0 | 100.0% | 82.6% | 4 | 2 | 1.1 | 44.0 | below_cutoff 2 |

A document goes to a person when its arm failed, gave no or an unknown class or no confidence, answered below its predicted class's cutoff, or (decision arms) parked it by the question set's contract. A misroute is a wrong class that continued unattended.

### Out of sample (17 documents)

Every arm without the 8 documents that the primary cutoffs of Luna (decision sorter, 4.4.1) were fitted on.

| Arm | To a person | Review rate | Reviews avoided vs all-human | Misroutes | Per 1k | Unattended class acc | Unattended subclass acc | Subclass wrong unattended | Avoidable reviews | Review hours | Hours per 1k | Reasons |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| qwen3.7-flash (LLM sorter) | 0/17 | 0.0% | 100.0% | 0 | 0.0 | 100.0% | 88.2% | 2 | 0 | 0.0 | 0.0 | – |

A document goes to a person when its arm failed, gave no or an unknown class or no confidence, answered below its predicted class's cutoff, or (decision arms) parked it by the question set's contract. A misroute is a wrong class that continued unattended.

## Review by truth class (primary cutoffs)

| Class | qwen3.7-flash (LLM sorter) |
| --- | --- |
| contract | 0 / 5 / 0 |
| corporate_record | 0 / 5 / 0 |
| correspondence | 0 / 4 / 0 |
| insurance_claim | 0 / 4 / 0 |
| merger_agreement | 2 / 5 / 0 |

Cells: documents to a person / continued unattended / misroutes among them.

## One cutoff for every class

| Cutoff | qwen3.7-flash (LLM sorter) |
| --- | --- |
| 0.00 | 0 to a person, 0 misroutes |
| 0.50 | 0 to a person, 0 misroutes |
| 0.60 | 0 to a person, 0 misroutes |
| 0.70 | 0 to a person, 0 misroutes |
| 0.80 | 0 to a person, 0 misroutes |
| 0.85 | 0 to a person, 0 misroutes |
| 0.90 | 0 to a person, 0 misroutes |
| 0.95 | 0 to a person, 0 misroutes |
| 0.98 | 10 to a person, 0 misroutes |
| 0.99 | 11 to a person, 0 misroutes |

## Class precision, recall and F1

| Class | Support | qwen3.7-flash (LLM sorter) P / R / F1 |
| --- | --- | --- |
| contract | 5 | 100.0% / 100.0% / 100.0% |
| corporate_record | 5 | 100.0% / 100.0% / 100.0% |
| correspondence | 4 | 100.0% / 100.0% / 100.0% |
| insurance_claim | 4 | 100.0% / 100.0% / 100.0% |
| merger_agreement | 7 | 100.0% / 100.0% / 100.0% |

## Class confusion

**qwen3.7-flash (LLM sorter)** (rows truth, columns predicted)

| Truth \ predicted | contract | corporate_record | correspondence | insurance_claim | merger_agreement |
| --- | --- | --- | --- | --- | --- |
| contract | 5 | 0 | 0 | 0 | 0 |
| corporate_record | 0 | 5 | 0 | 0 | 0 |
| correspondence | 0 | 0 | 4 | 0 | 0 |
| insurance_claim | 0 | 0 | 0 | 4 | 0 |
| merger_agreement | 0 | 0 | 0 | 0 | 7 |

## Subclass accuracy

| Class | qwen3.7-flash (LLM sorter) |
| --- | --- |
| contract | 3/5 (60.0%; 60.0%) |
| corporate_record | 5/5 (100.0%; 100.0%) |
| correspondence | 4/4 (100.0%; 100.0%) |
| insurance_claim | 4/4 (100.0%; 100.0%) |
| merger_agreement | 5/7 (71.4%; 71.4%) |

Cells: correct / scored (accuracy; accuracy given the right class). Most frequent subclass errors:

- qwen3.7-flash (LLM sorter): contract: service → supply (1); contract: maintenance → license (1); merger_agreement: other → mixed_cash_stock (1); merger_agreement: other → all_cash (1)

## Exposure strata

| Stratum | n | Class acc |
| --- | --- | --- |
| train_untuned | 15 | 100.0% |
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
rb1-cmp1000-smoke-qwen3.7-flash: class precision / recall / F1 (support), macro P 100.0 R 100.0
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
  latency ms: mean 5950 p50 2875 p90 13913 p95 14210 p99 31385 max 31385
  subclass contract           3/5 (60.0), given class 60.0; top errors service->supply 1, maintenance->license 1
  subclass corporate_record   5/5 (100.0), given class 100.0
  subclass correspondence     4/4 (100.0), given class 100.0
  subclass insurance_claim    4/4 (100.0), given class 100.0
  subclass merger_agreement   5/7 (71.4), given class 71.4; top errors other->mixed_cash_stock 1, other->all_cash 1
rb1-cmp1000-smoke-qwen3.7-flash review at primary cutoffs: 2/25 to a person (8.0), 23 unattended (92.0 fewer reviews than all-human), est. 1.1 h (44.0 h/1k)
  unattended class acc 100.0, misroutes 0 (0.0/1k), subclass wrong 4, avoidable reviews 2; reasons {'below_cutoff': 2}
out of sample: 17 documents, leaving out the 8 a primary cutoff set was fitted on (rb1-cmp1000-smoke-luna-v441)
  rb1-cmp1000-smoke-qwen3.7-flash: 0/17 to a person (0.0), misroutes 0 (0.0/1k), unattended class acc 100.0
rb1-cmp1000-smoke-qwen3.7-flash one cutoff for every class (cutoff: to a person / misroutes): 0.00: 0/0  0.50: 0/0  0.60: 0/0  0.70: 0/0  0.80: 0/0  0.85: 0/0  0.90: 0/0  0.95: 0/0  0.98: 10/0  0.99: 11/0
```
