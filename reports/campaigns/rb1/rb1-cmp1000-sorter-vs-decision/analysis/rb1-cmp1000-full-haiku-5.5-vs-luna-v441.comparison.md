# rb1-cmp1000 full: Haiku 5.5 (LLM sorter) vs Luna (decision sorter, 4.4.1)

Experiment `rb1-cmp1000` (plan: [2026-12-01-rb1-cmp1000.md](../../../../../docs/design/plans/2026-12-01-rb1-cmp1000.md)), stage **full**, 1000 paired documents, corpus revision `cb1e8c988bfd`, labels 9.3.1-rc.18 with the reviewed subclass corrections (SHF-013). Generated offline by `sandbox sorter-cmp report --stage full` from the finished runs; do not edit.

## Headline

| Arm | Model | n | Failed | Class acc | Macro-F1 | Macro P | Macro R | Subclass acc | Unit acc | ECE | AUROC |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Haiku 5.5 (LLM sorter) | `anthropic/claude-haiku-5.5` | 1000 | 0 | 98.3% | 98.3% | 98.2% | 98.5% | 84.5% | 85.6% | 0.063 | 0.967 |
| Luna (decision sorter, 4.4.1) | `openai/gpt-6-luna-decisions` | 1000 | 0 | 99.8% | 99.8% | 99.8% | 99.8% | 86.1% | 86.1% | 0.044 | 0.852 |

## Speed and cost

| Arm | Latency mean | p50 | p95 | p99 | Max | Run wall | Docs/min | Billed cost | Basis | Billed docs | Per 1k docs | Prompt tokens | Completion tokens |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Haiku 5.5 (LLM sorter) | 1,640 ms | 1,463 ms | 2,664 ms | 4,637 ms | 15,190 ms | 207 s | 291.2 | $5.0203 | provider | 1000/1000 | $5.0203 | 19,151,501 | 166,080 |
| Luna (decision sorter, 4.4.1) | 575 ms | 511 ms | 1,157 ms | 1,497 ms | 2,501 ms | 73 s | 826.2 | $1.2484 | provider | 1000/1000 | $1.2484 | 12,483,864 | 0 |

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
| Haiku 5.5 (LLM sorter) | 98.3% (97.3–98.9) | 84.5% (82.1–86.6) | 85.6% (83.3–87.6) | 59.3% (56.2–62.3) | 0.0% (0.0–0.4) | 100.0% (99.1–100.0) | 0.0006 | 94.7% (contract) | 0.063 | $5.0203 | 19,152 | 4,637 ms |
| Luna (decision sorter, 4.4.1) | 99.8% (99.3–99.9) | 86.1% (83.8–88.1) | 86.1% (83.8–88.1) | 6.5% (5.1–8.2) | 0.1% (0.0–0.6) | 99.9% (99.4–100.0) | 0.0003 | 99.2% (contract) | 0.044 | $1.2484 | 12,484 | 1,497 ms |

Rates with 95% Wilson intervals. To a person, misroutes (auto-routed with the wrong class, per document) and unattended accuracy are at the primary (staging) cutoffs. AURC is the mean class error over every coverage, documents taken by falling confidence (lower is better). Billed / 1k counts an over-context refusal as $0.

## Review at each arm's own tuned cutoffs (cross-fitted)

| Arm | To a person (staging) | Misroutes (staging) | To a person (tuned) | Misroutes (tuned) | Unattended class acc (tuned) | Tuned cutoffs (all 1,000; in-sample) |
| --- | --- | --- | --- | --- | --- | --- |
| Haiku 5.5 (LLM sorter) | 593 | 0 | 10 | 14 | 98.59% | contract 0.55, corporate_record 0.80, correspondence 0.62, insurance_claim 0.90, merger_agreement 0.60 |
| Luna (decision sorter, 4.4.1) | 65 | 1 | 28 | 1 | 99.90% | contract 0.60, corporate_record 0.63, correspondence 0.66, insurance_claim 0.45, merger_agreement 0.95 |

Each arm's cutoffs are fitted on its own answers the way `scripts/calibrate_reviewer.py` fits them: per predicted class, the lowest confidence at which accepted answers reach 95%. The counts are out of fold (5 seeded folds, each scored at cutoffs fitted on the other four), so no document is scored at cutoffs fitted on it. The cutoffs shown are fitted on all documents, as a deployment would set them; scoring them on these documents would be in-sample.

## Who sends what to a person (staging cutoffs)

| Pair (A vs B) | Both | Only A | Only B | Neither | A's extra reviews that catch a B misroute | B's extra reviews that catch an A misroute |
| --- | --- | --- | --- | --- | --- | --- |
| Haiku 5.5 (LLM sorter) vs Luna (decision sorter, 4.4.1) | 46 | 547 | 19 | 388 | 1 | 0 |

## Who sends what to a person (tuned cutoffs, out of fold)

| Pair (A vs B) | Both | Only A | Only B | Neither | A's extra reviews that catch a B misroute | B's extra reviews that catch an A misroute |
| --- | --- | --- | --- | --- | --- | --- |
| Haiku 5.5 (LLM sorter) vs Luna (decision sorter, 4.4.1) | 1 | 9 | 27 | 963 | 0 | 2 |

## Break-even review cost

Total cost per 1,000 documents = billed API cost + documents sent to a person per 1,000 × the cost of one review. The review cost is an assumption, not a measurement; misroutes are not priced.

### Staging cutoffs

| Arm | API / 1k docs | Basis | Reviews / 1k | Misroutes / 1k | At $0.25 | At $1.00 | At $5.00 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| Haiku 5.5 (LLM sorter) | $5.0203 | billed | 593 | 0 | $153.27 | $598.02 | $2,970.02 |
| Luna (decision sorter, 4.4.1) | $1.2484 | billed | 65 | 1 | $17.50 | $66.25 | $326.25 |


Lowest total: Luna (decision sorter, 4.4.1) from $0.0000 a review.

### Tuned cutoffs, out of fold

| Arm | API / 1k docs | Basis | Reviews / 1k | Misroutes / 1k | At $0.25 | At $1.00 | At $5.00 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| Haiku 5.5 (LLM sorter) | $5.0203 | billed | 10 | 14 | $7.52 | $15.02 | $55.02 |
| Luna (decision sorter, 4.4.1) | $1.2484 | billed | 28 | 1 | $8.25 | $29.25 | $141.25 |

- Haiku 5.5 (LLM sorter) and Luna (decision sorter, 4.4.1) cost the same at $0.2096 a review.

Lowest total: Luna (decision sorter, 4.4.1) from $0.0000 a review; Haiku 5.5 (LLM sorter) from $0.2096 a review.

## Human review at the class-calibrated cutoffs

| Arm | To a person | Review rate | Reviews avoided vs all-human | Misroutes | Per 1k | Unattended class acc | Unattended subclass acc | Subclass wrong unattended | Avoidable reviews | Review hours | Hours per 1k | Reasons |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Haiku 5.5 (LLM sorter) | 593/1000 | 59.3% | 40.7% | 0 | 0.0 | 100.0% | 99.5% | 2 | 440 | 151.1 | 151.1 | below_cutoff 593 |
| Luna (decision sorter, 4.4.1) | 65/1000 | 6.5% | 93.5% | 1 | 1.0 | 99.9% | 86.6% | 124 | 51 | 20.3 | 20.3 | below_cutoff 43, contract_park 22 |

A document goes to a person when its arm failed, gave no or an unknown class or no confidence, answered below its predicted class's cutoff, or (decision arms) parked it by the question set's contract. A misroute is a wrong class that continued unattended.

### Out of sample (730 documents)

Every arm without the 270 documents that the primary cutoffs of Luna (decision sorter, 4.4.1) were fitted on.

| Arm | To a person | Review rate | Reviews avoided vs all-human | Misroutes | Per 1k | Unattended class acc | Unattended subclass acc | Subclass wrong unattended | Avoidable reviews | Review hours | Hours per 1k | Reasons |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Haiku 5.5 (LLM sorter) | 409/730 | 56.0% | 44.0% | 0 | 0.0 | 100.0% | 99.7% | 1 | 316 | 88.3 | 121.0 | below_cutoff 409 |
| Luna (decision sorter, 4.4.1) | 33/730 | 4.5% | 95.5% | 1 | 1.4 | 99.9% | 86.9% | 90 | 27 | 6.6 | 9.1 | below_cutoff 19, contract_park 14 |

A document goes to a person when its arm failed, gave no or an unknown class or no confidence, answered below its predicted class's cutoff, or (decision arms) parked it by the question set's contract. A misroute is a wrong class that continued unattended.

### Review change against the reference

| Arm | To a person (arm / reference) | Reduction | Share | Hours saved | Misroutes (arm / ref) |
| --- | --- | --- | --- | --- | --- |
| Luna (decision sorter, 4.4.1) | 65 / 593 | 528 | 89.0% | 130.8 | 1 / 0 |

## Review by truth class (primary cutoffs)

| Class | Haiku 5.5 (LLM sorter) | Luna (decision sorter, 4.4.1) |
| --- | --- | --- |
| contract | 220 / 27 / 0 | 14 / 233 / 1 |
| corporate_record | 73 / 91 / 0 | 7 / 157 / 0 |
| correspondence | 227 / 24 / 0 | 3 / 248 / 0 |
| insurance_claim | 14 / 265 / 0 | 19 / 260 / 0 |
| merger_agreement | 59 / 0 / 0 | 22 / 37 / 0 |

Cells: documents to a person / continued unattended / misroutes among them.

## One cutoff for every class

| Cutoff | Haiku 5.5 (LLM sorter) | Luna (decision sorter, 4.4.1) |
| --- | --- | --- |
| 0.00 | 0 to a person, 17 misroutes | 22 to a person, 2 misroutes |
| 0.50 | 1 to a person, 17 misroutes | 24 to a person, 2 misroutes |
| 0.60 | 2 to a person, 17 misroutes | 31 to a person, 2 misroutes |
| 0.70 | 10 to a person, 14 misroutes | 44 to a person, 2 misroutes |
| 0.80 | 15 to a person, 11 misroutes | 84 to a person, 1 misroutes |
| 0.85 | 97 to a person, 1 misroutes | 119 to a person, 1 misroutes |
| 0.90 | 107 to a person, 1 misroutes | 166 to a person, 1 misroutes |
| 0.95 | 573 to a person, 0 misroutes | 255 to a person, 1 misroutes |
| 0.98 | 1000 to a person, 0 misroutes | 362 to a person, 0 misroutes |
| 0.99 | 1000 to a person, 0 misroutes | 407 to a person, 0 misroutes |

## Class precision, recall and F1

| Class | Support | Haiku 5.5 (LLM sorter) P / R / F1 | Luna (decision sorter, 4.4.1) P / R / F1 |
| --- | --- | --- | --- |
| contract | 247 | 98.3% / 94.7% / 96.5% | 100.0% / 99.2% / 99.6% |
| corporate_record | 164 | 93.6% / 97.6% / 95.5% | 99.4% / 100.0% / 99.7% |
| correspondence | 251 | 99.2% / 100.0% / 99.6% | 99.6% / 100.0% / 99.8% |
| insurance_claim | 279 | 100.0% / 100.0% / 100.0% | 100.0% / 100.0% / 100.0% |
| merger_agreement | 59 | 100.0% / 100.0% / 100.0% | 100.0% / 100.0% / 100.0% |

## Class confusion

**Haiku 5.5 (LLM sorter)** (rows truth, columns predicted)

| Truth \ predicted | contract | corporate_record | correspondence | insurance_claim | merger_agreement |
| --- | --- | --- | --- | --- | --- |
| contract | 234 | 11 | 2 | 0 | 0 |
| corporate_record | 4 | 160 | 0 | 0 | 0 |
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

| Class | Haiku 5.5 (LLM sorter) | Luna (decision sorter, 4.4.1) |
| --- | --- | --- |
| contract | 202/247 (81.8%; 86.3%) | 219/247 (88.7%; 89.4%) |
| corporate_record | 155/164 (94.5%; 96.9%) | 154/164 (93.9%; 93.9%) |
| correspondence | 184/251 (73.3%; 73.3%) | 167/251 (66.5%; 66.5%) |
| insurance_claim | 279/279 (100.0%; 100.0%) | 279/279 (100.0%; 100.0%) |
| merger_agreement | 25/59 (42.4%; 42.4%) | 42/59 (71.2%; 71.2%) |

Cells: correct / scored (accuracy; accuracy given the right class). Most frequent subclass errors:

- Haiku 5.5 (LLM sorter): contract: service → consulting (3); contract: maintenance → license (2); contract: development → distributor (1); corporate_record: indenture → rights_instrument (2); corporate_record: officer_certificate → charter_amendment (1); corporate_record: board_resolution → bylaws (1); correspondence: notice → email (15); correspondence: press_release → email (11); correspondence: letter → email (8); merger_agreement: other → mixed_cash_stock (13); merger_agreement: all_stock → mixed_cash_stock (11); merger_agreement: all_cash → mixed_cash_stock (5)
- Luna (decision sorter, 4.4.1): contract: service → other (2); contract: ip → license (2); contract: supply → manufacturing (2); corporate_record: articles_of_incorporation → charter_amendment (7); corporate_record: officer_certificate → charter_amendment (2); corporate_record: board_resolution → bylaws (1); correspondence: email → meeting_request (17); correspondence: email → notice (14); correspondence: notice → press_release (8); merger_agreement: other → all_stock (6); merger_agreement: other → all_cash (5); merger_agreement: other → mixed_cash_stock (4)

## Paired tests against the reference

| Arm | Δ class acc (95% CI) | Δ macro-F1 (95% CI) | Δ unit acc (95% CI) | McNemar class p | Macro-F1 permutation p | Non-inferior macro-F1 | Non-inferior unit |
| --- | --- | --- | --- | --- | --- | --- | --- |
| Luna (decision sorter, 4.4.1) | +1.5 (+0.7, +2.3) | +1.5 (+0.7, +2.3) | +0.5 (-1.7, +2.8) | 0.0003 | 0.0004 | True | True |

Δ is the arm minus the reference, Haiku 5.5 (LLM sorter). Non-inferiority margins: macro-F1 0.02, unit accuracy 0.04.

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
sorter arms: reference rb1-cmp1000-haiku-5.5, set (all paired), n=1000, revision cb1e8c98
run                                          model                                 acc    mF1    sub   unit fail    ECE  floor  AUROC   p50ms   p95ms     $/1k     $/ok
rb1-cmp1000-haiku-5.5                        anthropic/claude-haiku-5.5           98.3   98.3   84.5   85.6    0  0.063  0.020  0.967    1463    2664  $5.0203  $0.0051
  rb1-cmp1000-haiku-5.5: macro-FPR 0.4  macro-FNR 1.5  accurate cost $5.0203 (provider)  run wall 206.8s
rb1-cmp1000-luna-v441                        openai/gpt-6-luna-decisions          99.8   99.8   86.1   86.1    0  0.044  0.017  0.852     511    1157  $1.2484  $0.0013
  rb1-cmp1000-luna-v441: macro-FPR 0.1  macro-FNR 0.2  accurate cost $1.2484 (provider)  run wall 73.3s
  rb1-cmp1000-haiku-5.5: 119 reviewed subclass correction(s) applied (SHF-013); on the Hub truth sub 75.5 unit 76.6
  rb1-cmp1000-luna-v441: 119 reviewed subclass correction(s) applied (SHF-013); on the Hub truth sub 77.9 unit 77.9
  rb1-cmp1000-haiku-5.5: to a person 918/1000 (91.8), auto-routed acc 100.0, unit 97.6; reasons {'below_high_band': 918}
  rb1-cmp1000-luna-v441: to a person 22/1000 (2.2), auto-routed acc 99.8, unit 86.2; reasons {'document_form': 21, 'subclass_gate': 1}
runtime (compared documents)                 conc  active s   run s  latency s  docs/min  /worker  h/100k  speed-up
  rb1-cmp1000-haiku-5.5                          8     206.1   206.8     1640.0       291     36.6     5.7      1.0x
  rb1-cmp1000-luna-v441                          8      72.6    73.3      575.0       826    104.4     2.0      2.8x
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
rb1-cmp1000-haiku-5.5 review at primary cutoffs: 593/1000 to a person (59.3), 407 unattended (40.7 fewer reviews than all-human), est. 151.1 h (151.1 h/1k)
  unattended class acc 100.0, misroutes 0 (0.0/1k), subclass wrong 2, avoidable reviews 440; reasons {'below_cutoff': 593}
rb1-cmp1000-luna-v441 review at primary cutoffs: 65/1000 to a person (6.5), 935 unattended (93.5 fewer reviews than all-human), est. 20.3 h (20.3 h/1k)
  unattended class acc 99.9, misroutes 1 (1.0/1k), subclass wrong 124, avoidable reviews 51; reasons {'below_cutoff': 43, 'contract_park': 22}
out of sample: 730 documents, leaving out the 270 a primary cutoff set was fitted on (rb1-cmp1000-luna-v441)
  rb1-cmp1000-haiku-5.5: 409/730 to a person (56.0), misroutes 0 (0.0/1k), unattended class acc 100.0
  rb1-cmp1000-luna-v441: 33/730 to a person (4.5), misroutes 1 (1.4/1k), unattended class acc 99.9
review vs reference, rb1-cmp1000-luna-v441: 65 vs 593 to a person (reduction 528, 89.0), misroutes 1 vs 0
rb1-cmp1000-haiku-5.5 one cutoff for every class (cutoff: to a person / misroutes): 0.00: 0/17  0.50: 1/17  0.60: 2/17  0.70: 10/14  0.80: 15/11  0.85: 97/1  0.90: 107/1  0.95: 573/0  0.98: 1000/0  0.99: 1000/0
rb1-cmp1000-luna-v441 one cutoff for every class (cutoff: to a person / misroutes): 0.00: 22/2  0.50: 24/2  0.60: 31/2  0.70: 44/2  0.80: 84/1  0.85: 119/1  0.90: 166/1  0.95: 255/1  0.98: 362/0  0.99: 407/0

rb1-cmp1000-luna-v441 minus rb1-cmp1000-haiku-5.5 (points; 95% paired bootstrap, B=2000, seed 20261118):
  class_accuracy      1.50  [0.70, 2.30]
  class_macro_f1      1.49  [0.72, 2.31]
  unit_accuracy       0.50  [-1.70, 2.80]
  macro-F1 swap permutation p=0.0004; McNemar class b=1 c=16 p=0.0003; McNemar unit b=61 c=66 p=0.7228
  noninferiority_macro_f1  margin -2.0 pts: lower95 0.36, p=0.0005 -> non-inferior (B worse on 1/1000 docs)
  noninferiority_unit      margin -4.0 pts: lower95 -2.63, p=0.0044 -> non-inferior (B worse on 61/1000 docs)
  list-price cost per 1k docs $-3.7719 [$-4.6336, $-2.9572], lower-cost p=0.0005
  stratum never_tuned    n=   2  acc 0.00  mF1 0.00  unit 0.00
  stratum train_untuned  n= 515  acc 1.55  mF1 1.72  unit 1.17
  stratum tuned          n= 483  acc 1.45  mF1 1.35  unit -0.21

H5 confirmatory family (Holm, alpha 0.05):
  rb1-cmp1000-luna-v441:noninferiority_macro_f1                          raw 0.0005  holm 0.0015
  rb1-cmp1000-luna-v441:noninferiority_unit                              raw 0.0044  holm 0.0044
  rb1-cmp1000-luna-v441:lower_cost                                       raw 0.0005  holm 0.0015
  rb1-cmp1000-luna-v441: SUPPORTED
```
