# rb1-cmp1000 full: qwen3.7-flash (LLM sorter)

Experiment `rb1-cmp1000` (plan: [2026-12-01-rb1-cmp1000.md](../../../../../docs/design/plans/2026-12-01-rb1-cmp1000.md)), stage **full**, 1000 paired documents, corpus revision `cb1e8c988bfd`, labels 9.3.1-rc.18 with the reviewed subclass corrections (SHF-013). Generated offline by `sandbox sorter-cmp report --stage full` from the finished runs; do not edit.

## Headline

| Arm | Model | n | Failed | Class acc | Macro-F1 | Macro P | Macro R | Subclass acc | Unit acc | ECE | AUROC |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| qwen3.7-flash (LLM sorter) | `qwen/qwen3.7-flash` | 1000 | 0 | 99.8% | 99.8% | 99.8% | 99.8% | 89.0% | 89.1% | 0.022 | 0.763 |

## Speed and cost

| Arm | Latency mean | p50 | p95 | p99 | Max | Run wall | Docs/min | Billed cost | Basis | Billed docs | Per 1k docs | Prompt tokens | Completion tokens |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| qwen3.7-flash (LLM sorter) | 2,658 ms | 1,975 ms | 7,031 ms | 10,272 ms | 101,301 ms | 335 s | 179.5 | $0.8276 | provider | 1000/1000 | $0.8276 | 12,192,288 | 102,268 |

Billed cost is the provider's `usage.cost` when every document reported one, otherwise the list price (`Basis`). Latency is per request; run wall is the run's start to done.

## Context reach

| Arm | Longest document read | Its prompt tokens | Refused over context | Shortest refused |
| --- | --- | --- | --- | --- |
| qwen3.7-flash (LLM sorter) | 739,511 chars | 156,973 | 0 | – |


Every arm reads whole documents. A document longer than a decision model's context is refused (Decisions API `max_tokens_exceeded`) and scored as a failure; the model's limit lies between its longest document read and its shortest refused.

## Human review at the class-calibrated cutoffs

| Arm | To a person | Review rate | Reviews avoided vs all-human | Misroutes | Per 1k | Unattended class acc | Unattended subclass acc | Subclass wrong unattended | Avoidable reviews | Review hours | Hours per 1k | Reasons |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| qwen3.7-flash (LLM sorter) | 7/1000 | 0.7% | 99.3% | 2 | 2.0 | 99.8% | 89.2% | 105 | 4 | 3.9 | 3.9 | below_cutoff 7 |

A document goes to a person when its arm failed, gave no or an unknown class or no confidence, answered below its predicted class's cutoff, or (decision arms) parked it by the question set's contract. A misroute is a wrong class that continued unattended.

### Out of sample (730 documents)

Every arm without the 270 documents that the primary cutoffs of Luna (decision sorter, 4.4.1) were fitted on.

| Arm | To a person | Review rate | Reviews avoided vs all-human | Misroutes | Per 1k | Unattended class acc | Unattended subclass acc | Subclass wrong unattended | Avoidable reviews | Review hours | Hours per 1k | Reasons |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| qwen3.7-flash (LLM sorter) | 0/730 | 0.0% | 100.0% | 2 | 2.7 | 99.7% | 89.6% | 74 | 0 | 0.0 | 0.0 | – |

A document goes to a person when its arm failed, gave no or an unknown class or no confidence, answered below its predicted class's cutoff, or (decision arms) parked it by the question set's contract. A misroute is a wrong class that continued unattended.

## Review by truth class (primary cutoffs)

| Class | qwen3.7-flash (LLM sorter) |
| --- | --- |
| contract | 0 / 247 / 2 |
| corporate_record | 0 / 164 / 0 |
| correspondence | 0 / 251 / 0 |
| insurance_claim | 0 / 279 / 0 |
| merger_agreement | 7 / 52 / 0 |

Cells: documents to a person / continued unattended / misroutes among them.

## One cutoff for every class

| Cutoff | qwen3.7-flash (LLM sorter) |
| --- | --- |
| 0.00 | 0 to a person, 2 misroutes |
| 0.50 | 0 to a person, 2 misroutes |
| 0.60 | 0 to a person, 2 misroutes |
| 0.70 | 0 to a person, 2 misroutes |
| 0.80 | 0 to a person, 2 misroutes |
| 0.85 | 0 to a person, 2 misroutes |
| 0.90 | 0 to a person, 2 misroutes |
| 0.95 | 0 to a person, 2 misroutes |
| 0.98 | 475 to a person, 0 misroutes |
| 0.99 | 507 to a person, 0 misroutes |

## Class precision, recall and F1

| Class | Support | qwen3.7-flash (LLM sorter) P / R / F1 |
| --- | --- | --- |
| contract | 247 | 100.0% / 99.2% / 99.6% |
| corporate_record | 164 | 99.4% / 100.0% / 99.7% |
| correspondence | 251 | 99.6% / 100.0% / 99.8% |
| insurance_claim | 279 | 100.0% / 100.0% / 100.0% |
| merger_agreement | 59 | 100.0% / 100.0% / 100.0% |

## Class confusion

**qwen3.7-flash (LLM sorter)** (rows truth, columns predicted)

| Truth \ predicted | contract | corporate_record | correspondence | insurance_claim | merger_agreement |
| --- | --- | --- | --- | --- | --- |
| contract | 245 | 1 | 1 | 0 | 0 |
| corporate_record | 0 | 164 | 0 | 0 | 0 |
| correspondence | 0 | 0 | 251 | 0 | 0 |
| insurance_claim | 0 | 0 | 0 | 279 | 0 |
| merger_agreement | 0 | 0 | 0 | 0 | 59 |

## Subclass accuracy

| Class | qwen3.7-flash (LLM sorter) |
| --- | --- |
| contract | 215/247 (87.0%; 87.8%) |
| corporate_record | 163/164 (99.4%; 99.4%) |
| correspondence | 192/251 (76.5%; 76.5%) |
| insurance_claim | 279/279 (100.0%; 100.0%) |
| merger_agreement | 41/59 (69.5%; 69.5%) |

Cells: correct / scored (accuracy; accuracy given the right class). Most frequent subclass errors:

- qwen3.7-flash (LLM sorter): contract: ip → license (3); contract: development → license (3); contract: maintenance → service (2); corporate_record: board_resolution → bylaws (1); correspondence: notice → email (12); correspondence: meeting_request → email (9); correspondence: press_release → email (8); merger_agreement: other → all_cash (6); merger_agreement: other → all_stock (6); merger_agreement: other → mixed_cash_stock (4)

## Exposure strata

| Stratum | n | Class acc |
| --- | --- | --- |
| never_tuned | 2 | 100.0% |
| train_untuned | 515 | 99.8% |
| tuned | 483 | 99.8% |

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
rb1-cmp1000-qwen3.7-flash: class precision / recall / F1 (support), macro P 99.8 R 99.8
  contract           P  100.0 R   99.2 F1   99.6 (247)
  corporate_record   P   99.4 R  100.0 F1   99.7 (164)
  correspondence     P   99.6 R  100.0 F1   99.8 (251)
  insurance_claim    P  100.0 R  100.0 F1  100.0 (279)
  merger_agreement   P  100.0 R  100.0 F1  100.0 (59)
  confusion (rows truth, columns predicted):   contract corporate_ correspond insurance_ merger_agr
  contract                                          245          1          1          0          0
  corporate_record                                    0        164          0          0          0
  correspondence                                      0          0        251          0          0
  insurance_claim                                     0          0          0        279          0
  merger_agreement                                    0          0          0          0         59
  latency ms: mean 2658 p50 1975 p90 3165 p95 7031 p99 10272 max 101301
  subclass contract           215/247 (87.0), given class 87.8; top errors ip->license 3, development->license 3, maintenance->service 2, marketing->service 2
  subclass corporate_record   163/164 (99.4), given class 99.4; top errors board_resolution->bylaws 1
  subclass correspondence     192/251 (76.5), given class 76.5; top errors notice->email 12, meeting_request->email 9, press_release->email 8, letter->email 6
  subclass insurance_claim    279/279 (100.0), given class 100.0
  subclass merger_agreement   41/59 (69.5), given class 69.5; top errors other->all_cash 6, other->all_stock 6, other->mixed_cash_stock 4, mixed_cash_stock->all_cash 1
rb1-cmp1000-qwen3.7-flash review at primary cutoffs: 7/1000 to a person (0.7), 993 unattended (99.3 fewer reviews than all-human), est. 3.9 h (3.9 h/1k)
  unattended class acc 99.8, misroutes 2 (2.0/1k), subclass wrong 105, avoidable reviews 4; reasons {'below_cutoff': 7}
out of sample: 730 documents, leaving out the 270 a primary cutoff set was fitted on (rb1-cmp1000-luna-v441)
  rb1-cmp1000-qwen3.7-flash: 0/730 to a person (0.0), misroutes 2 (2.7/1k), unattended class acc 99.7
rb1-cmp1000-qwen3.7-flash one cutoff for every class (cutoff: to a person / misroutes): 0.00: 0/2  0.50: 0/2  0.60: 0/2  0.70: 0/2  0.80: 0/2  0.85: 0/2  0.90: 0/2  0.95: 0/2  0.98: 475/0  0.99: 507/0
```
