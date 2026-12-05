# rb1-cmp1000 full: qwen3.7-flash (LLM sorter) vs Luna (decision sorter, 4.4.1)

Experiment `rb1-cmp1000` (plan: [2026-12-01-rb1-cmp1000.md](../../../../../docs/design/plans/2026-12-01-rb1-cmp1000.md)), stage **full**, 1000 paired documents, corpus revision `cb1e8c988bfd`, labels 9.3.1-rc.18 with the reviewed subclass corrections (SHF-013). Generated offline by `sandbox sorter-cmp report --stage full` from the finished runs; do not edit.

## Headline

| Arm | Model | n | Failed | Class acc | Macro-F1 | Macro P | Macro R | Subclass acc | Unit acc | ECE | AUROC |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| qwen3.7-flash (LLM sorter) | `qwen/qwen3.7-flash` | 1000 | 0 | 99.8% | 99.8% | 99.8% | 99.8% | 89.0% | 89.1% | 0.022 | 0.763 |
| Luna (decision sorter, 4.4.1) | `openai/gpt-6-luna-decisions` | 1000 | 0 | 99.8% | 99.8% | 99.8% | 99.8% | 86.1% | 86.1% | 0.044 | 0.852 |

## Speed and cost

| Arm | Latency mean | p50 | p95 | p99 | Max | Run wall | Docs/min | Billed cost | Basis | Billed docs | Per 1k docs | Prompt tokens | Completion tokens |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| qwen3.7-flash (LLM sorter) | 2,658 ms | 1,975 ms | 7,031 ms | 10,272 ms | 101,301 ms | 335 s | 179.5 | $0.8276 | provider | 1000/1000 | $0.8276 | 12,192,288 | 102,268 |
| Luna (decision sorter, 4.4.1) | 575 ms | 511 ms | 1,157 ms | 1,497 ms | 2,501 ms | 73 s | 826.2 | $1.2484 | provider | 1000/1000 | $1.2484 | 12,483,864 | 0 |

Billed cost is the provider's `usage.cost` when every document reported one, otherwise the list price (`Basis`). Latency is per request; run wall is the run's start to done.

## Context reach

| Arm | Longest document read | Its prompt tokens | Refused over context | Shortest refused |
| --- | --- | --- | --- | --- |
| qwen3.7-flash (LLM sorter) | 739,511 chars | 156,973 | 0 | – |
| Luna (decision sorter, 4.4.1) | 739,511 chars | 154,853 | 0 | – |


Every arm reads whole documents. A document longer than a decision model's context is refused (Decisions API `max_tokens_exceeded`) and scored as a failure; the model's limit lies between its longest document read and its shortest refused.

## Decision table

| Arm | Class acc | Subclass acc | Unit acc | To a person | Misroutes | Unattended class acc | AURC | Worst-class recall | ECE | Billed / 1k docs | Prompt tokens / doc | p99 latency |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| qwen3.7-flash (LLM sorter) | 99.8% (99.3–99.9) | 89.0% (86.9–90.8) | 89.1% (87.0–90.9) | 0.7% (0.3–1.4) | 0.2% (0.1–0.7) | 99.8% (99.3–99.9) | 0.0006 | 99.2% (contract) | 0.022 | $0.8276 | 12,192 | 10,272 ms |
| Luna (decision sorter, 4.4.1) | 99.8% (99.3–99.9) | 86.1% (83.8–88.1) | 86.1% (83.8–88.1) | 6.5% (5.1–8.2) | 0.1% (0.0–0.6) | 99.9% (99.4–100.0) | 0.0003 | 99.2% (contract) | 0.044 | $1.2484 | 12,484 | 1,497 ms |

Rates with 95% Wilson intervals. To a person, misroutes (auto-routed with the wrong class, per document) and unattended accuracy are at the primary (staging) cutoffs. AURC is the mean class error over every coverage, documents taken by falling confidence (lower is better). Billed / 1k counts an over-context refusal as $0.

## Review at each arm's own tuned cutoffs (cross-fitted)

| Arm | To a person (staging) | Misroutes (staging) | To a person (tuned) | Misroutes (tuned) | Unattended class acc (tuned) | Tuned cutoffs (all 1,000; in-sample) |
| --- | --- | --- | --- | --- | --- | --- |
| qwen3.7-flash (LLM sorter) | 7 | 2 | 0 | 2 | 99.80% | contract 0.95, corporate_record 0.95, correspondence 0.95, insurance_claim 0.95, merger_agreement 0.95 |
| Luna (decision sorter, 4.4.1) | 65 | 1 | 28 | 1 | 99.90% | contract 0.60, corporate_record 0.63, correspondence 0.66, insurance_claim 0.45, merger_agreement 0.95 |

Each arm's cutoffs are fitted on its own answers the way `scripts/calibrate_reviewer.py` fits them: per predicted class, the lowest confidence at which accepted answers reach 95%. The counts are out of fold (5 seeded folds, each scored at cutoffs fitted on the other four), so no document is scored at cutoffs fitted on it. The cutoffs shown are fitted on all documents, as a deployment would set them; scoring them on these documents would be in-sample.

## Who sends what to a person (staging cutoffs)

| Pair (A vs B) | Both | Only A | Only B | Neither | A's extra reviews that catch a B misroute | B's extra reviews that catch an A misroute |
| --- | --- | --- | --- | --- | --- | --- |
| Luna (decision sorter, 4.4.1) vs qwen3.7-flash (LLM sorter) | 3 | 62 | 4 | 931 | 1 | 0 |

## Who sends what to a person (tuned cutoffs, out of fold)

| Pair (A vs B) | Both | Only A | Only B | Neither | A's extra reviews that catch a B misroute | B's extra reviews that catch an A misroute |
| --- | --- | --- | --- | --- | --- | --- |
| Luna (decision sorter, 4.4.1) vs qwen3.7-flash (LLM sorter) | 0 | 28 | 0 | 972 | 1 | 0 |

## Break-even review cost

Total cost per 1,000 documents = billed API cost + documents sent to a person per 1,000 × the cost of one review. The review cost is an assumption, not a measurement; misroutes are not priced.

### Staging cutoffs

| Arm | API / 1k docs | Basis | Reviews / 1k | Misroutes / 1k | At $0.25 | At $1.00 | At $5.00 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| Luna (decision sorter, 4.4.1) | $1.2484 | billed | 65 | 1 | $17.50 | $66.25 | $326.25 |
| qwen3.7-flash (LLM sorter) | $0.8276 | billed | 7 | 2 | $2.58 | $7.83 | $35.83 |


Lowest total: qwen3.7-flash (LLM sorter) from $0.0000 a review.

### Tuned cutoffs, out of fold

| Arm | API / 1k docs | Basis | Reviews / 1k | Misroutes / 1k | At $0.25 | At $1.00 | At $5.00 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| Luna (decision sorter, 4.4.1) | $1.2484 | billed | 28 | 1 | $8.25 | $29.25 | $141.25 |
| qwen3.7-flash (LLM sorter) | $0.8276 | billed | 0 | 2 | $0.83 | $0.83 | $0.83 |


Lowest total: qwen3.7-flash (LLM sorter) from $0.0000 a review.

## Human review at the class-calibrated cutoffs

| Arm | To a person | Review rate | Reviews avoided vs all-human | Misroutes | Per 1k | Unattended class acc | Unattended subclass acc | Subclass wrong unattended | Avoidable reviews | Review hours | Hours per 1k | Reasons |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| qwen3.7-flash (LLM sorter) | 7/1000 | 0.7% | 99.3% | 2 | 2.0 | 99.8% | 89.2% | 105 | 4 | 3.9 | 3.9 | below_cutoff 7 |
| Luna (decision sorter, 4.4.1) | 65/1000 | 6.5% | 93.5% | 1 | 1.0 | 99.9% | 86.6% | 124 | 51 | 20.3 | 20.3 | below_cutoff 43, contract_park 22 |

A document goes to a person when its arm failed, gave no or an unknown class or no confidence, answered below its predicted class's cutoff, or (decision arms) parked it by the question set's contract. A misroute is a wrong class that continued unattended.

### Out of sample (730 documents)

Every arm without the 270 documents that the primary cutoffs of Luna (decision sorter, 4.4.1) were fitted on.

| Arm | To a person | Review rate | Reviews avoided vs all-human | Misroutes | Per 1k | Unattended class acc | Unattended subclass acc | Subclass wrong unattended | Avoidable reviews | Review hours | Hours per 1k | Reasons |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| qwen3.7-flash (LLM sorter) | 0/730 | 0.0% | 100.0% | 2 | 2.7 | 99.7% | 89.6% | 74 | 0 | 0.0 | 0.0 | – |
| Luna (decision sorter, 4.4.1) | 33/730 | 4.5% | 95.5% | 1 | 1.4 | 99.9% | 86.9% | 90 | 27 | 6.6 | 9.1 | below_cutoff 19, contract_park 14 |

A document goes to a person when its arm failed, gave no or an unknown class or no confidence, answered below its predicted class's cutoff, or (decision arms) parked it by the question set's contract. A misroute is a wrong class that continued unattended.

### Review change against the reference

| Arm | To a person (arm / reference) | Reduction | Share | Hours saved | Misroutes (arm / ref) |
| --- | --- | --- | --- | --- | --- |
| Luna (decision sorter, 4.4.1) | 65 / 7 | -58 | -828.6% | -16.4 | 1 / 2 |

## Review by truth class (primary cutoffs)

| Class | qwen3.7-flash (LLM sorter) | Luna (decision sorter, 4.4.1) |
| --- | --- | --- |
| contract | 0 / 247 / 2 | 14 / 233 / 1 |
| corporate_record | 0 / 164 / 0 | 7 / 157 / 0 |
| correspondence | 0 / 251 / 0 | 3 / 248 / 0 |
| insurance_claim | 0 / 279 / 0 | 19 / 260 / 0 |
| merger_agreement | 7 / 52 / 0 | 22 / 37 / 0 |

Cells: documents to a person / continued unattended / misroutes among them.

## One cutoff for every class

| Cutoff | qwen3.7-flash (LLM sorter) | Luna (decision sorter, 4.4.1) |
| --- | --- | --- |
| 0.00 | 0 to a person, 2 misroutes | 22 to a person, 2 misroutes |
| 0.50 | 0 to a person, 2 misroutes | 24 to a person, 2 misroutes |
| 0.60 | 0 to a person, 2 misroutes | 31 to a person, 2 misroutes |
| 0.70 | 0 to a person, 2 misroutes | 44 to a person, 2 misroutes |
| 0.80 | 0 to a person, 2 misroutes | 84 to a person, 1 misroutes |
| 0.85 | 0 to a person, 2 misroutes | 119 to a person, 1 misroutes |
| 0.90 | 0 to a person, 2 misroutes | 166 to a person, 1 misroutes |
| 0.95 | 0 to a person, 2 misroutes | 255 to a person, 1 misroutes |
| 0.98 | 475 to a person, 0 misroutes | 362 to a person, 0 misroutes |
| 0.99 | 507 to a person, 0 misroutes | 407 to a person, 0 misroutes |

## Class precision, recall and F1

| Class | Support | qwen3.7-flash (LLM sorter) P / R / F1 | Luna (decision sorter, 4.4.1) P / R / F1 |
| --- | --- | --- | --- |
| contract | 247 | 100.0% / 99.2% / 99.6% | 100.0% / 99.2% / 99.6% |
| corporate_record | 164 | 99.4% / 100.0% / 99.7% | 99.4% / 100.0% / 99.7% |
| correspondence | 251 | 99.6% / 100.0% / 99.8% | 99.6% / 100.0% / 99.8% |
| insurance_claim | 279 | 100.0% / 100.0% / 100.0% | 100.0% / 100.0% / 100.0% |
| merger_agreement | 59 | 100.0% / 100.0% / 100.0% | 100.0% / 100.0% / 100.0% |

## Class confusion

**qwen3.7-flash (LLM sorter)** (rows truth, columns predicted)

| Truth \ predicted | contract | corporate_record | correspondence | insurance_claim | merger_agreement |
| --- | --- | --- | --- | --- | --- |
| contract | 245 | 1 | 1 | 0 | 0 |
| corporate_record | 0 | 164 | 0 | 0 | 0 |
| correspondence | 0 | 0 | 251 | 0 | 0 |
| insurance_claim | 0 | 0 | 0 | 279 | 0 |
| merger_agreement | 0 | 0 | 0 | 0 | 59 |

**Luna (decision sorter, 4.4.1)** (rows truth, columns predicted)

| Truth \ predicted | contract | corporate_record | correspondence | insurance_claim | merger_agreement |
| --- | --- | --- | --- | --- | --- |
| contract | 245 | 1 | 1 | 0 | 0 |
| corporate_record | 0 | 164 | 0 | 0 | 0 |
| correspondence | 0 | 0 | 251 | 0 | 0 |
| insurance_claim | 0 | 0 | 0 | 279 | 0 |
| merger_agreement | 0 | 0 | 0 | 0 | 59 |

## Subclass accuracy

| Class | qwen3.7-flash (LLM sorter) | Luna (decision sorter, 4.4.1) |
| --- | --- | --- |
| contract | 215/247 (87.0%; 87.8%) | 219/247 (88.7%; 89.4%) |
| corporate_record | 163/164 (99.4%; 99.4%) | 154/164 (93.9%; 93.9%) |
| correspondence | 192/251 (76.5%; 76.5%) | 167/251 (66.5%; 66.5%) |
| insurance_claim | 279/279 (100.0%; 100.0%) | 279/279 (100.0%; 100.0%) |
| merger_agreement | 41/59 (69.5%; 69.5%) | 42/59 (71.2%; 71.2%) |

Cells: correct / scored (accuracy; accuracy given the right class). Most frequent subclass errors:

- qwen3.7-flash (LLM sorter): contract: ip → license (3); contract: development → license (3); contract: maintenance → service (2); corporate_record: board_resolution → bylaws (1); correspondence: notice → email (12); correspondence: meeting_request → email (9); correspondence: press_release → email (8); merger_agreement: other → all_cash (6); merger_agreement: other → all_stock (6); merger_agreement: other → mixed_cash_stock (4)
- Luna (decision sorter, 4.4.1): contract: service → other (2); contract: ip → license (2); contract: supply → manufacturing (2); corporate_record: articles_of_incorporation → charter_amendment (7); corporate_record: officer_certificate → charter_amendment (2); corporate_record: board_resolution → bylaws (1); correspondence: email → meeting_request (17); correspondence: email → notice (14); correspondence: notice → press_release (8); merger_agreement: other → all_stock (6); merger_agreement: other → all_cash (5); merger_agreement: other → mixed_cash_stock (4)

## Paired tests against the reference

| Arm | Δ class acc (95% CI) | Δ macro-F1 (95% CI) | Δ unit acc (95% CI) | McNemar class p | Macro-F1 permutation p | Non-inferior macro-F1 | Non-inferior unit |
| --- | --- | --- | --- | --- | --- | --- | --- |
| Luna (decision sorter, 4.4.1) | +0.0 (+0.0, +0.0) | +0.0 (+0.0, +0.0) | -3.0 (-4.9, -1.0) | 1.0000 | 1.0000 | True | False |

Δ is the arm minus the reference, qwen3.7-flash (LLM sorter). Non-inferiority margins: macro-F1 0.02, unit accuracy 0.04.

Cost claim: the billed costs qualify for a cost comparison.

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
sorter arms: reference rb1-cmp1000-qwen3.7-flash, set (all paired), n=1000, revision cb1e8c98
run                                          model                                 acc    mF1    sub   unit fail    ECE  floor  AUROC   p50ms   p95ms     $/1k     $/ok
rb1-cmp1000-qwen3.7-flash                    qwen/qwen3.7-flash                   99.8   99.8   89.0   89.1    0  0.022  0.010  0.763    1975    7031  $0.8276  $0.0008
  rb1-cmp1000-qwen3.7-flash: macro-FPR 0.1  macro-FNR 0.2  accurate cost $0.8276 (provider)  run wall 334.8s
rb1-cmp1000-luna-v441                        openai/gpt-6-luna-decisions          99.8   99.8   86.1   86.1    0  0.044  0.017  0.852     511    1157  $1.2484  $0.0013
  rb1-cmp1000-luna-v441: macro-FPR 0.1  macro-FNR 0.2  accurate cost $1.2484 (provider)  run wall 73.3s
  rb1-cmp1000-qwen3.7-flash: 119 reviewed subclass correction(s) applied (SHF-013); on the Hub truth sub 80.3 unit 80.4
  rb1-cmp1000-luna-v441: 119 reviewed subclass correction(s) applied (SHF-013); on the Hub truth sub 77.9 unit 77.9
  rb1-cmp1000-qwen3.7-flash: to a person 294/1000 (29.4), auto-routed acc 99.9, unit 89.4; reasons {'below_high_band': 294}
  rb1-cmp1000-luna-v441: to a person 22/1000 (2.2), auto-routed acc 99.8, unit 86.2; reasons {'document_form': 21, 'subclass_gate': 1}
runtime (compared documents)                 conc  active s   run s  latency s  docs/min  /worker  h/100k  speed-up
  rb1-cmp1000-qwen3.7-flash                      8     334.2   334.8     2657.8       180     22.6     9.3      1.0x
  rb1-cmp1000-luna-v441                          8      72.6    73.3      575.0       826    104.4     2.0      4.6x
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
rb1-cmp1000-qwen3.7-flash review at primary cutoffs: 7/1000 to a person (0.7), 993 unattended (99.3 fewer reviews than all-human), est. 3.9 h (3.9 h/1k)
  unattended class acc 99.8, misroutes 2 (2.0/1k), subclass wrong 105, avoidable reviews 4; reasons {'below_cutoff': 7}
rb1-cmp1000-luna-v441 review at primary cutoffs: 65/1000 to a person (6.5), 935 unattended (93.5 fewer reviews than all-human), est. 20.3 h (20.3 h/1k)
  unattended class acc 99.9, misroutes 1 (1.0/1k), subclass wrong 124, avoidable reviews 51; reasons {'below_cutoff': 43, 'contract_park': 22}
out of sample: 730 documents, leaving out the 270 a primary cutoff set was fitted on (rb1-cmp1000-luna-v441)
  rb1-cmp1000-qwen3.7-flash: 0/730 to a person (0.0), misroutes 2 (2.7/1k), unattended class acc 99.7
  rb1-cmp1000-luna-v441: 33/730 to a person (4.5), misroutes 1 (1.4/1k), unattended class acc 99.9
review vs reference, rb1-cmp1000-luna-v441: 65 vs 7 to a person (reduction -58, -828.6), misroutes 1 vs 2
rb1-cmp1000-qwen3.7-flash one cutoff for every class (cutoff: to a person / misroutes): 0.00: 0/2  0.50: 0/2  0.60: 0/2  0.70: 0/2  0.80: 0/2  0.85: 0/2  0.90: 0/2  0.95: 0/2  0.98: 475/0  0.99: 507/0
rb1-cmp1000-luna-v441 one cutoff for every class (cutoff: to a person / misroutes): 0.00: 22/2  0.50: 24/2  0.60: 31/2  0.70: 44/2  0.80: 84/1  0.85: 119/1  0.90: 166/1  0.95: 255/1  0.98: 362/0  0.99: 407/0

rb1-cmp1000-luna-v441 minus rb1-cmp1000-qwen3.7-flash (points; 95% paired bootstrap, B=2000, seed 20261118):
  class_accuracy      0.00  [0.00, 0.00]
  class_macro_f1      0.00  [0.00, 0.00]
  unit_accuracy      -3.00  [-4.90, -1.00]
  macro-F1 swap permutation p=1.0000; McNemar class b=0 c=0 p=1.0000; McNemar unit b=63 c=33 p=0.0029
  noninferiority_macro_f1  margin -2.0 pts: lower95 -0.37, p=0.0005 -> non-inferior (B worse on 0/1000 docs)
  noninferiority_unit      margin -4.0 pts: lower95 -5.71, p=0.4987 -> not shown (B worse on 63/1000 docs)
  list-price cost per 1k docs $0.4208 [$0.3439, $0.4738], lower-cost p=1.0000
  stratum never_tuned    n=   2  acc 0.00  mF1 0.00  unit 0.00
  stratum train_untuned  n= 515  acc 0.00  mF1 0.00  unit -2.91
  stratum tuned          n= 483  acc 0.00  mF1 0.00  unit -3.11

H5 confirmatory family (Holm, alpha 0.05):
  rb1-cmp1000-luna-v441:noninferiority_macro_f1                          raw 0.0005  holm 0.0015
  rb1-cmp1000-luna-v441:noninferiority_unit                              raw 0.4987  holm 0.9973
  rb1-cmp1000-luna-v441:lower_cost                                       raw 1.0000  holm 1.0000
  rb1-cmp1000-luna-v441: not supported (noninferiority_unit, lower_cost)
```
