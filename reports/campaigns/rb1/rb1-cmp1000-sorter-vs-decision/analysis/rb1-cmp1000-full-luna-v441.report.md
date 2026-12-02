# rb1-cmp1000 full: Luna (decision sorter, 4.4.1)

Experiment `rb1-cmp1000` (plan: [2026-12-01-rb1-cmp1000.md](../../../../../docs/design/plans/2026-12-01-rb1-cmp1000.md)), stage **full**, 1000 paired documents, corpus revision `cb1e8c988bfd`, labels 9.3.1-rc.18 with the reviewed subclass corrections (SHF-013). Generated offline by `sandbox sorter-cmp report --stage full` from the finished runs; do not edit.

## Headline

| Arm | Model | n | Failed | Class acc | Macro-F1 | Macro P | Macro R | Subclass acc | Unit acc | ECE | AUROC |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Luna (decision sorter, 4.4.1) | `openai/gpt-6-luna-decisions` | 1000 | 0 | 99.8% | 99.8% | 99.8% | 99.8% | 86.1% | 86.1% | 0.044 | 0.852 |

## Speed and cost

| Arm | Latency mean | p50 | p95 | p99 | Max | Run wall | Docs/min | Billed cost | Basis | Billed docs | Per 1k docs | Prompt tokens | Completion tokens |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Luna (decision sorter, 4.4.1) | 575 ms | 511 ms | 1,157 ms | 1,497 ms | 2,501 ms | 73 s | 826.2 | $1.2484 | provider | 1000/1000 | $1.2484 | 12,483,864 | 0 |

Billed cost is the provider's `usage.cost` when every document reported one, otherwise the list price (`Basis`). Latency is per request; run wall is the run's start to done.

## Context reach

| Arm | Longest document read | Its prompt tokens | Refused over context | Shortest refused |
| --- | --- | --- | --- | --- |
| Luna (decision sorter, 4.4.1) | 739,511 chars | 154,853 | 0 | – |


Every arm reads whole documents. A document longer than a decision model's context is refused (Decisions API `max_tokens_exceeded`) and scored as a failure; the model's limit lies between its longest document read and its shortest refused.

## Human review at the class-calibrated cutoffs

| Arm | To a person | Review rate | Reviews avoided vs all-human | Misroutes | Per 1k | Unattended class acc | Unattended subclass acc | Subclass wrong unattended | Avoidable reviews | Review hours | Hours per 1k | Reasons |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Luna (decision sorter, 4.4.1) | 65/1000 | 6.5% | 93.5% | 1 | 1.0 | 99.9% | 86.6% | 124 | 51 | 20.3 | 20.3 | below_cutoff 43, contract_park 22 |

A document goes to a person when its arm failed, gave no or an unknown class or no confidence, answered below its predicted class's cutoff, or (decision arms) parked it by the question set's contract. A misroute is a wrong class that continued unattended.

### Out of sample (730 documents)

Every arm without the 270 documents that the primary cutoffs of Luna (decision sorter, 4.4.1) were fitted on.

| Arm | To a person | Review rate | Reviews avoided vs all-human | Misroutes | Per 1k | Unattended class acc | Unattended subclass acc | Subclass wrong unattended | Avoidable reviews | Review hours | Hours per 1k | Reasons |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Luna (decision sorter, 4.4.1) | 33/730 | 4.5% | 95.5% | 1 | 1.4 | 99.9% | 86.9% | 90 | 27 | 6.6 | 9.1 | below_cutoff 19, contract_park 14 |

A document goes to a person when its arm failed, gave no or an unknown class or no confidence, answered below its predicted class's cutoff, or (decision arms) parked it by the question set's contract. A misroute is a wrong class that continued unattended.

## Review by truth class (primary cutoffs)

| Class | Luna (decision sorter, 4.4.1) |
| --- | --- |
| contract | 14 / 233 / 1 |
| corporate_record | 7 / 157 / 0 |
| correspondence | 3 / 248 / 0 |
| insurance_claim | 19 / 260 / 0 |
| merger_agreement | 22 / 37 / 0 |

Cells: documents to a person / continued unattended / misroutes among them.

## One cutoff for every class

| Cutoff | Luna (decision sorter, 4.4.1) |
| --- | --- |
| 0.00 | 22 to a person, 2 misroutes |
| 0.50 | 24 to a person, 2 misroutes |
| 0.60 | 31 to a person, 2 misroutes |
| 0.70 | 44 to a person, 2 misroutes |
| 0.80 | 84 to a person, 1 misroutes |
| 0.85 | 119 to a person, 1 misroutes |
| 0.90 | 166 to a person, 1 misroutes |
| 0.95 | 255 to a person, 1 misroutes |
| 0.98 | 362 to a person, 0 misroutes |
| 0.99 | 407 to a person, 0 misroutes |

## Class precision, recall and F1

| Class | Support | Luna (decision sorter, 4.4.1) P / R / F1 |
| --- | --- | --- |
| contract | 247 | 100.0% / 99.2% / 99.6% |
| corporate_record | 164 | 99.4% / 100.0% / 99.7% |
| correspondence | 251 | 99.6% / 100.0% / 99.8% |
| insurance_claim | 279 | 100.0% / 100.0% / 100.0% |
| merger_agreement | 59 | 100.0% / 100.0% / 100.0% |

## Class confusion

**Luna (decision sorter, 4.4.1)** (rows truth, columns predicted)

| Truth \ predicted | contract | corporate_record | correspondence | insurance_claim | merger_agreement |
| --- | --- | --- | --- | --- | --- |
| contract | 245 | 1 | 1 | 0 | 0 |
| corporate_record | 0 | 164 | 0 | 0 | 0 |
| correspondence | 0 | 0 | 251 | 0 | 0 |
| insurance_claim | 0 | 0 | 0 | 279 | 0 |
| merger_agreement | 0 | 0 | 0 | 0 | 59 |

## Subclass accuracy

| Class | Luna (decision sorter, 4.4.1) |
| --- | --- |
| contract | 219/247 (88.7%; 89.4%) |
| corporate_record | 154/164 (93.9%; 93.9%) |
| correspondence | 167/251 (66.5%; 66.5%) |
| insurance_claim | 279/279 (100.0%; 100.0%) |
| merger_agreement | 42/59 (71.2%; 71.2%) |

Cells: correct / scored (accuracy; accuracy given the right class). Most frequent subclass errors:

- Luna (decision sorter, 4.4.1): contract: service → other (2); contract: ip → license (2); contract: supply → manufacturing (2); corporate_record: articles_of_incorporation → charter_amendment (7); corporate_record: officer_certificate → charter_amendment (2); corporate_record: board_resolution → bylaws (1); correspondence: email → meeting_request (17); correspondence: email → notice (14); correspondence: notice → press_release (8); merger_agreement: other → all_stock (6); merger_agreement: other → all_cash (5); merger_agreement: other → mixed_cash_stock (4)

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
rb1-cmp1000-luna-v441: class precision / recall / F1 (support), macro P 99.8 R 99.8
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
  latency ms: mean 575 p50 511 p90 770 p95 1157 p99 1497 max 2501
  subclass contract           219/247 (88.7), given class 89.4; top errors service->other 2, ip->license 2, supply->manufacturing 2, service->consulting 2
  subclass corporate_record   154/164 (93.9), given class 93.9; top errors articles_of_incorporation->charter_amendment 7, officer_certificate->charter_amendment 2, board_resolution->bylaws 1
  subclass correspondence     167/251 (66.5), given class 66.5; top errors email->meeting_request 17, email->notice 14, notice->press_release 8, email->press_release 7
  subclass insurance_claim    279/279 (100.0), given class 100.0
  subclass merger_agreement   42/59 (71.2), given class 71.2; top errors other->all_stock 6, other->all_cash 5, other->mixed_cash_stock 4, mixed_cash_stock->all_cash 1
rb1-cmp1000-luna-v441 review at primary cutoffs: 65/1000 to a person (6.5), 935 unattended (93.5 fewer reviews than all-human), est. 20.3 h (20.3 h/1k)
  unattended class acc 99.9, misroutes 1 (1.0/1k), subclass wrong 124, avoidable reviews 51; reasons {'below_cutoff': 43, 'contract_park': 22}
out of sample: 730 documents, leaving out the 270 a primary cutoff set was fitted on (rb1-cmp1000-luna-v441)
  rb1-cmp1000-luna-v441: 33/730 to a person (4.5), misroutes 1 (1.4/1k), unattended class acc 99.9
rb1-cmp1000-luna-v441 one cutoff for every class (cutoff: to a person / misroutes): 0.00: 22/2  0.50: 24/2  0.60: 31/2  0.70: 44/2  0.80: 84/1  0.85: 119/1  0.90: 166/1  0.95: 255/1  0.98: 362/0  0.99: 407/0
```
