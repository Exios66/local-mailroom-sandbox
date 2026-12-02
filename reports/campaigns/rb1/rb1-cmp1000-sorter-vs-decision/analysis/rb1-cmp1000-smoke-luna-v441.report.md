# rb1-cmp1000 smoke: Luna (decision sorter, 4.4.1)

Experiment `rb1-cmp1000` (plan: [2026-12-01-rb1-cmp1000.md](../../../../../docs/design/plans/2026-12-01-rb1-cmp1000.md)), stage **smoke**, 25 paired documents, corpus revision `cb1e8c988bfd`, labels 9.3.1-rc.18 with the reviewed subclass corrections (SHF-013). Generated offline by `sandbox sorter-cmp report --stage smoke` from the finished runs; do not edit.

> Smoke stage: 25 documents chosen to exercise the plumbing and the longest reads. These figures check that every arm runs, bills and scores; they are not evidence about the arms.

## Headline

| Arm | Model | n | Failed | Class acc | Macro-F1 | Macro P | Macro R | Subclass acc | Unit acc | ECE | AUROC |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Luna (decision sorter, 4.4.1) | `openai/gpt-6-luna-decisions` | 25 | 0 | 100.0% | 100.0% | 100.0% | 100.0% | 76.0% | 76.0% | 0.023 | – |

## Speed and cost

| Arm | Latency mean | p50 | p95 | p99 | Max | Run wall | Docs/min | Billed cost | Basis | Billed docs | Per 1k docs | Prompt tokens | Completion tokens |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Luna (decision sorter, 4.4.1) | 752 ms | 611 ms | 1,627 ms | 1,892 ms | 1,892 ms | 3 s | 577.0 | $0.1055 | provider | 25/25 | $4.2195 | 1,054,879 | 0 |

Billed cost is the provider's `usage.cost` when every document reported one, otherwise the list price (`Basis`). Latency is per request; run wall is the run's start to done.

## Context reach

| Arm | Longest document read | Its prompt tokens | Refused over context | Shortest refused |
| --- | --- | --- | --- | --- |
| Luna (decision sorter, 4.4.1) | 739,511 chars | 154,853 | 0 | – |


Every arm reads whole documents. A document longer than a decision model's context is refused (Decisions API `max_tokens_exceeded`) and scored as a failure; the model's limit lies between its longest document read and its shortest refused.

## Human review at the class-calibrated cutoffs

| Arm | To a person | Review rate | Reviews avoided vs all-human | Misroutes | Per 1k | Unattended class acc | Unattended subclass acc | Subclass wrong unattended | Avoidable reviews | Review hours | Hours per 1k | Reasons |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Luna (decision sorter, 4.4.1) | 3/25 | 12.0% | 88.0% | 0 | 0.0 | 100.0% | 72.7% | 6 | 3 | 1.6 | 66.0 | below_cutoff 2, contract_park 1 |

A document goes to a person when its arm failed, gave no or an unknown class or no confidence, answered below its predicted class's cutoff, or (decision arms) parked it by the question set's contract. A misroute is a wrong class that continued unattended.

### Out of sample (17 documents)

Every arm without the 8 documents that the primary cutoffs of Luna (decision sorter, 4.4.1) were fitted on.

| Arm | To a person | Review rate | Reviews avoided vs all-human | Misroutes | Per 1k | Unattended class acc | Unattended subclass acc | Subclass wrong unattended | Avoidable reviews | Review hours | Hours per 1k | Reasons |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Luna (decision sorter, 4.4.1) | 0/17 | 0.0% | 100.0% | 0 | 0.0 | 100.0% | 76.5% | 4 | 0 | 0.0 | 0.0 | – |

A document goes to a person when its arm failed, gave no or an unknown class or no confidence, answered below its predicted class's cutoff, or (decision arms) parked it by the question set's contract. A misroute is a wrong class that continued unattended.

## Review by truth class (primary cutoffs)

| Class | Luna (decision sorter, 4.4.1) |
| --- | --- |
| contract | 0 / 5 / 0 |
| corporate_record | 0 / 5 / 0 |
| correspondence | 0 / 4 / 0 |
| insurance_claim | 0 / 4 / 0 |
| merger_agreement | 3 / 4 / 0 |

Cells: documents to a person / continued unattended / misroutes among them.

## One cutoff for every class

| Cutoff | Luna (decision sorter, 4.4.1) |
| --- | --- |
| 0.00 | 1 to a person, 0 misroutes |
| 0.50 | 1 to a person, 0 misroutes |
| 0.60 | 1 to a person, 0 misroutes |
| 0.70 | 1 to a person, 0 misroutes |
| 0.80 | 2 to a person, 0 misroutes |
| 0.85 | 2 to a person, 0 misroutes |
| 0.90 | 2 to a person, 0 misroutes |
| 0.95 | 3 to a person, 0 misroutes |
| 0.98 | 7 to a person, 0 misroutes |
| 0.99 | 8 to a person, 0 misroutes |

## Class precision, recall and F1

| Class | Support | Luna (decision sorter, 4.4.1) P / R / F1 |
| --- | --- | --- |
| contract | 5 | 100.0% / 100.0% / 100.0% |
| corporate_record | 5 | 100.0% / 100.0% / 100.0% |
| correspondence | 4 | 100.0% / 100.0% / 100.0% |
| insurance_claim | 4 | 100.0% / 100.0% / 100.0% |
| merger_agreement | 7 | 100.0% / 100.0% / 100.0% |

## Class confusion

**Luna (decision sorter, 4.4.1)** (rows truth, columns predicted)

| Truth \ predicted | contract | corporate_record | correspondence | insurance_claim | merger_agreement |
| --- | --- | --- | --- | --- | --- |
| contract | 5 | 0 | 0 | 0 | 0 |
| corporate_record | 0 | 5 | 0 | 0 | 0 |
| correspondence | 0 | 0 | 4 | 0 | 0 |
| insurance_claim | 0 | 0 | 0 | 4 | 0 |
| merger_agreement | 0 | 0 | 0 | 0 | 7 |

## Subclass accuracy

| Class | Luna (decision sorter, 4.4.1) |
| --- | --- |
| contract | 2/5 (40.0%; 40.0%) |
| corporate_record | 5/5 (100.0%; 100.0%) |
| correspondence | 3/4 (75.0%; 75.0%) |
| insurance_claim | 4/4 (100.0%; 100.0%) |
| merger_agreement | 5/7 (71.4%; 71.4%) |

Cells: correct / scored (accuracy; accuracy given the right class). Most frequent subclass errors:

- Luna (decision sorter, 4.4.1): contract: service → other (1); contract: service → maintenance (1); contract: maintenance → license (1); correspondence: meeting_request → notice (1); merger_agreement: other → mixed_cash_stock (1); merger_agreement: other → all_cash (1)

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
rb1-cmp1000-smoke-luna-v441 review at primary cutoffs: 3/25 to a person (12.0), 22 unattended (88.0 fewer reviews than all-human), est. 1.6 h (66.0 h/1k)
  unattended class acc 100.0, misroutes 0 (0.0/1k), subclass wrong 6, avoidable reviews 3; reasons {'below_cutoff': 2, 'contract_park': 1}
out of sample: 17 documents, leaving out the 8 a primary cutoff set was fitted on (rb1-cmp1000-smoke-luna-v441)
  rb1-cmp1000-smoke-luna-v441: 0/17 to a person (0.0), misroutes 0 (0.0/1k), unattended class acc 100.0
rb1-cmp1000-smoke-luna-v441 one cutoff for every class (cutoff: to a person / misroutes): 0.00: 1/0  0.50: 1/0  0.60: 1/0  0.70: 1/0  0.80: 2/0  0.85: 2/0  0.90: 2/0  0.95: 3/0  0.98: 7/0  0.99: 8/0
```
