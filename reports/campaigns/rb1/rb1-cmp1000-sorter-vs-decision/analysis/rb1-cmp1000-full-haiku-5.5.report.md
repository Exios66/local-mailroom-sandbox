# rb1-cmp1000 full: Haiku 5.5 (LLM sorter)

Experiment `rb1-cmp1000` (plan: [2026-12-01-rb1-cmp1000.md](../../../../../docs/design/plans/2026-12-01-rb1-cmp1000.md)), stage **full**, 1000 paired documents, corpus revision `cb1e8c988bfd`, labels 9.3.1-rc.18 with the reviewed subclass corrections (SHF-013). Generated offline by `sandbox sorter-cmp report --stage full` from the finished runs; do not edit.

## Headline

| Arm | Model | n | Failed | Class acc | Macro-F1 | Macro P | Macro R | Subclass acc | Unit acc | ECE | AUROC |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Haiku 5.5 (LLM sorter) | `anthropic/claude-haiku-5.5` | 1000 | 0 | 98.3% | 98.3% | 98.2% | 98.5% | 84.5% | 85.6% | 0.063 | 0.967 |

## Speed and cost

| Arm | Latency mean | p50 | p95 | p99 | Max | Run wall | Docs/min | Billed cost | Basis | Billed docs | Per 1k docs | Prompt tokens | Completion tokens |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Haiku 5.5 (LLM sorter) | 1,640 ms | 1,463 ms | 2,664 ms | 4,637 ms | 15,190 ms | 207 s | 291.2 | $5.0203 | provider | 1000/1000 | $5.0203 | 19,151,501 | 166,080 |

Billed cost is the provider's `usage.cost` when every document reported one, otherwise the list price (`Basis`). Latency is per request; run wall is the run's start to done.

## Context reach

| Arm | Longest document read | Its prompt tokens | Refused over context | Shortest refused |
| --- | --- | --- | --- | --- |
| Haiku 5.5 (LLM sorter) | 739,511 chars | 247,594 | 0 | – |


Every arm reads whole documents. A document longer than a decision model's context is refused (Decisions API `max_tokens_exceeded`) and scored as a failure; the model's limit lies between its longest document read and its shortest refused.

## Human review at the class-calibrated cutoffs

| Arm | To a person | Review rate | Reviews avoided vs all-human | Misroutes | Per 1k | Unattended class acc | Unattended subclass acc | Subclass wrong unattended | Avoidable reviews | Review hours | Hours per 1k | Reasons |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Haiku 5.5 (LLM sorter) | 593/1000 | 59.3% | 40.7% | 0 | 0.0 | 100.0% | 99.5% | 2 | 440 | 151.1 | 151.1 | below_cutoff 593 |

A document goes to a person when its arm failed, gave no or an unknown class or no confidence, answered below its predicted class's cutoff, or (decision arms) parked it by the question set's contract. A misroute is a wrong class that continued unattended.

### Out of sample (730 documents)

Every arm without the 270 documents that the primary cutoffs of Luna (decision sorter, 4.4.1) were fitted on.

| Arm | To a person | Review rate | Reviews avoided vs all-human | Misroutes | Per 1k | Unattended class acc | Unattended subclass acc | Subclass wrong unattended | Avoidable reviews | Review hours | Hours per 1k | Reasons |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Haiku 5.5 (LLM sorter) | 409/730 | 56.0% | 44.0% | 0 | 0.0 | 100.0% | 99.7% | 1 | 316 | 88.3 | 121.0 | below_cutoff 409 |

A document goes to a person when its arm failed, gave no or an unknown class or no confidence, answered below its predicted class's cutoff, or (decision arms) parked it by the question set's contract. A misroute is a wrong class that continued unattended.

## Review by truth class (primary cutoffs)

| Class | Haiku 5.5 (LLM sorter) |
| --- | --- |
| contract | 220 / 27 / 0 |
| corporate_record | 73 / 91 / 0 |
| correspondence | 227 / 24 / 0 |
| insurance_claim | 14 / 265 / 0 |
| merger_agreement | 59 / 0 / 0 |

Cells: documents to a person / continued unattended / misroutes among them.

## One cutoff for every class

| Cutoff | Haiku 5.5 (LLM sorter) |
| --- | --- |
| 0.00 | 0 to a person, 17 misroutes |
| 0.50 | 1 to a person, 17 misroutes |
| 0.60 | 2 to a person, 17 misroutes |
| 0.70 | 10 to a person, 14 misroutes |
| 0.80 | 15 to a person, 11 misroutes |
| 0.85 | 97 to a person, 1 misroutes |
| 0.90 | 107 to a person, 1 misroutes |
| 0.95 | 573 to a person, 0 misroutes |
| 0.98 | 1000 to a person, 0 misroutes |
| 0.99 | 1000 to a person, 0 misroutes |

## Class precision, recall and F1

| Class | Support | Haiku 5.5 (LLM sorter) P / R / F1 |
| --- | --- | --- |
| contract | 247 | 98.3% / 94.7% / 96.5% |
| corporate_record | 164 | 93.6% / 97.6% / 95.5% |
| correspondence | 251 | 99.2% / 100.0% / 99.6% |
| insurance_claim | 279 | 100.0% / 100.0% / 100.0% |
| merger_agreement | 59 | 100.0% / 100.0% / 100.0% |

## Class confusion

**Haiku 5.5 (LLM sorter)** (rows truth, columns predicted)

| Truth \ predicted | contract | corporate_record | correspondence | insurance_claim | merger_agreement |
| --- | --- | --- | --- | --- | --- |
| contract | 234 | 11 | 2 | 0 | 0 |
| corporate_record | 4 | 160 | 0 | 0 | 0 |
| correspondence | 0 | 0 | 251 | 0 | 0 |
| insurance_claim | 0 | 0 | 0 | 279 | 0 |
| merger_agreement | 0 | 0 | 0 | 0 | 59 |

## Subclass accuracy

| Class | Haiku 5.5 (LLM sorter) |
| --- | --- |
| contract | 202/247 (81.8%; 86.3%) |
| corporate_record | 155/164 (94.5%; 96.9%) |
| correspondence | 184/251 (73.3%; 73.3%) |
| insurance_claim | 279/279 (100.0%; 100.0%) |
| merger_agreement | 25/59 (42.4%; 42.4%) |

Cells: correct / scored (accuracy; accuracy given the right class). Most frequent subclass errors:

- Haiku 5.5 (LLM sorter): contract: service → consulting (3); contract: maintenance → license (2); contract: development → distributor (1); corporate_record: indenture → rights_instrument (2); corporate_record: officer_certificate → charter_amendment (1); corporate_record: board_resolution → bylaws (1); correspondence: notice → email (15); correspondence: press_release → email (11); correspondence: letter → email (8); merger_agreement: other → mixed_cash_stock (13); merger_agreement: all_stock → mixed_cash_stock (11); merger_agreement: all_cash → mixed_cash_stock (5)

## Exposure strata

| Stratum | n | Class acc |
| --- | --- | --- |
| never_tuned | 2 | 100.0% |
| train_untuned | 515 | 98.3% |
| tuned | 483 | 98.3% |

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
rb1-cmp1000-haiku-5.5: class precision / recall / F1 (support), macro P 98.2 R 98.5
  contract           P   98.3 R   94.7 F1   96.5 (247)
  corporate_record   P   93.6 R   97.6 F1   95.5 (164)
  correspondence     P   99.2 R  100.0 F1   99.6 (251)
  insurance_claim    P  100.0 R  100.0 F1  100.0 (279)
  merger_agreement   P  100.0 R  100.0 F1  100.0 (59)
  confusion (rows truth, columns predicted):   contract corporate_ correspond insurance_ merger_agr
  contract                                          234         11          2          0          0
  corporate_record                                    4        160          0          0          0
  correspondence                                      0          0        251          0          0
  insurance_claim                                     0          0          0        279          0
  merger_agreement                                    0          0          0          0         59
  latency ms: mean 1640 p50 1463 p90 2144 p95 2664 p99 4637 max 15190
  subclass contract           202/247 (81.8), given class 86.3; top errors service->consulting 3, maintenance->license 2, development->distributor 1, consulting->other 1
  subclass corporate_record   155/164 (94.5), given class 96.9; top errors indenture->rights_instrument 2, officer_certificate->charter_amendment 1, board_resolution->bylaws 1, articles_of_incorporation->charter_amendment 1
  subclass correspondence     184/251 (73.3), given class 73.3; top errors notice->email 15, press_release->email 11, letter->email 8, email->press_release 8
  subclass insurance_claim    279/279 (100.0), given class 100.0
  subclass merger_agreement   25/59 (42.4), given class 42.4; top errors other->mixed_cash_stock 13, all_stock->mixed_cash_stock 11, all_cash->mixed_cash_stock 5, other->all_cash 4
rb1-cmp1000-haiku-5.5 review at primary cutoffs: 593/1000 to a person (59.3), 407 unattended (40.7 fewer reviews than all-human), est. 151.1 h (151.1 h/1k)
  unattended class acc 100.0, misroutes 0 (0.0/1k), subclass wrong 2, avoidable reviews 440; reasons {'below_cutoff': 593}
out of sample: 730 documents, leaving out the 270 a primary cutoff set was fitted on (rb1-cmp1000-luna-v441)
  rb1-cmp1000-haiku-5.5: 409/730 to a person (56.0), misroutes 0 (0.0/1k), unattended class acc 100.0
rb1-cmp1000-haiku-5.5 one cutoff for every class (cutoff: to a person / misroutes): 0.00: 0/17  0.50: 1/17  0.60: 2/17  0.70: 10/14  0.80: 15/11  0.85: 97/1  0.90: 107/1  0.95: 573/0  0.98: 1000/0  0.99: 1000/0
```
