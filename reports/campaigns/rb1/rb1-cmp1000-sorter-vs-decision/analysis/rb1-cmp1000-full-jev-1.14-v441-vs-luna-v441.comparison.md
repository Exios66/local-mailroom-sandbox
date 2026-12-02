# rb1-cmp1000 full: jev-1.14 (decision sorter, 4.4.1) vs Luna (decision sorter, 4.4.1)

Experiment `rb1-cmp1000` (plan: [2026-12-01-rb1-cmp1000.md](../../../../../docs/design/plans/2026-12-01-rb1-cmp1000.md)), stage **full**, 1000 paired documents, corpus revision `cb1e8c988bfd`, labels 9.3.1-rc.18 with the reviewed subclass corrections (SHF-013). Generated offline by `sandbox sorter-cmp report --stage full` from the finished runs; do not edit.

## Headline

| Arm | Model | n | Failed | Class acc | Macro-F1 | Macro P | Macro R | Subclass acc | Unit acc | ECE | AUROC |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| jev-1.14 (decision sorter, 4.4.1) | `typesafe/jev-1.14` | 1000 | 1 | 98.7% | 99.1% | 99.1% | 99.0% | 85.5% | 85.6% | 0.023 | 0.998 |
| Luna (decision sorter, 4.4.1) | `openai/gpt-6-luna-decisions` | 1000 | 0 | 99.8% | 99.8% | 99.8% | 99.8% | 86.1% | 86.1% | 0.044 | 0.852 |

## Speed and cost

| Arm | Latency mean | p50 | p95 | p99 | Max | Run wall | Docs/min | Billed cost | Basis | Billed docs | Per 1k docs | Prompt tokens | Completion tokens |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| jev-1.14 (decision sorter, 4.4.1) | 525 ms | 410 ms | 1,451 ms | 2,037 ms | 3,490 ms | 67 s | 904.3 | $0.5194 | list_price | 999/1000 | – | 12,367,531 | 897,233 |
| Luna (decision sorter, 4.4.1) | 575 ms | 511 ms | 1,157 ms | 1,497 ms | 2,501 ms | 73 s | 826.2 | $1.2484 | provider | 1000/1000 | $1.2484 | 12,483,864 | 0 |

Billed cost is the provider's `usage.cost` when every document reported one, otherwise the list price (`Basis`). Latency is per request; run wall is the run's start to done.

## Context reach

| Arm | Longest document read | Its prompt tokens | Refused over context | Shortest refused |
| --- | --- | --- | --- | --- |
| jev-1.14 (decision sorter, 4.4.1) | 739,511 chars | 165,398 | 1 | 616,016 chars |
| Luna (decision sorter, 4.4.1) | 739,511 chars | 154,853 | 0 | – |

- jev-1.14 (decision sorter, 4.4.1) refused `DOC-10d9ed3ec90278aa` (616,016 chars); the arms that read it were billed 238,688 prompt tokens (Luna (decision sorter, 4.4.1)).

Every arm reads whole documents. A document longer than a decision model's context is refused (Decisions API `max_tokens_exceeded`) and scored as a failure; the model's limit lies between its longest document read and its shortest refused.

## Decision table

| Arm | Class acc | Subclass acc | Unit acc | To a person | Misroutes | Unattended class acc | AURC | Worst-class recall | ECE | Billed / 1k docs | Prompt tokens / doc | p99 latency |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| jev-1.14 (decision sorter, 4.4.1) | 98.7% (97.8–99.2) | 85.5% (83.2–87.5) | 85.6% (83.3–87.6) | 2.6% (1.8–3.8) | 0.2% (0.1–0.7) | 99.8% (99.3–99.9) | 0.0001 | 97.8% (insurance_claim) | 0.023 | $0.5194 | 12,368 | 2,037 ms |
| Luna (decision sorter, 4.4.1) | 99.8% (99.3–99.9) | 86.1% (83.8–88.1) | 86.1% (83.8–88.1) | 6.5% (5.1–8.2) | 0.1% (0.0–0.6) | 99.9% (99.4–100.0) | 0.0003 | 99.2% (contract) | 0.044 | $1.2484 | 12,484 | 1,497 ms |

Rates with 95% Wilson intervals. To a person, misroutes (auto-routed with the wrong class, per document) and unattended accuracy are at the primary (staging) cutoffs. AURC is the mean class error over every coverage, documents taken by falling confidence (lower is better). Billed / 1k counts an over-context refusal as $0.

## Review at each arm's own tuned cutoffs (cross-fitted)

| Arm | To a person (staging) | Misroutes (staging) | To a person (tuned) | Misroutes (tuned) | Unattended class acc (tuned) | Tuned cutoffs (all 1,000; in-sample) |
| --- | --- | --- | --- | --- | --- | --- |
| jev-1.14 (decision sorter, 4.4.1) | 26 | 2 | 21 | 4 | 99.59% | contract 0.56, corporate_record 0.57, correspondence 0.45, insurance_claim 0.87, merger_agreement 0.91 |
| Luna (decision sorter, 4.4.1) | 65 | 1 | 28 | 1 | 99.90% | contract 0.60, corporate_record 0.63, correspondence 0.66, insurance_claim 0.45, merger_agreement 0.95 |

Each arm's cutoffs are fitted on its own answers the way `scripts/calibrate_reviewer.py` fits them: per predicted class, the lowest confidence at which accepted answers reach 95%. The counts are out of fold (5 seeded folds, each scored at cutoffs fitted on the other four), so no document is scored at cutoffs fitted on it. The cutoffs shown are fitted on all documents, as a deployment would set them; scoring them on these documents would be in-sample.

## Who sends what to a person (staging cutoffs)

| Pair (A vs B) | Both | Only A | Only B | Neither | A's extra reviews that catch a B misroute | B's extra reviews that catch an A misroute |
| --- | --- | --- | --- | --- | --- | --- |
| jev-1.14 (decision sorter, 4.4.1) vs Luna (decision sorter, 4.4.1) | 11 | 15 | 54 | 920 | 1 | 0 |

## Who sends what to a person (tuned cutoffs, out of fold)

| Pair (A vs B) | Both | Only A | Only B | Neither | A's extra reviews that catch a B misroute | B's extra reviews that catch an A misroute |
| --- | --- | --- | --- | --- | --- | --- |
| jev-1.14 (decision sorter, 4.4.1) vs Luna (decision sorter, 4.4.1) | 5 | 16 | 23 | 956 | 0 | 0 |

## Break-even review cost

Total cost per 1,000 documents = billed API cost + documents sent to a person per 1,000 × the cost of one review. The review cost is an assumption, not a measurement; misroutes are not priced.

### Staging cutoffs

| Arm | API / 1k docs | Basis | Reviews / 1k | Misroutes / 1k | At $0.25 | At $1.00 | At $5.00 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| jev-1.14 (decision sorter, 4.4.1) | $0.5194 | billed; 1 over-context refusal(s) at $0 | 26 | 2 | $7.02 | $26.52 | $130.52 |
| Luna (decision sorter, 4.4.1) | $1.2484 | billed | 65 | 1 | $17.50 | $66.25 | $326.25 |


Lowest total: jev-1.14 (decision sorter, 4.4.1) from $0.0000 a review.

### Tuned cutoffs, out of fold

| Arm | API / 1k docs | Basis | Reviews / 1k | Misroutes / 1k | At $0.25 | At $1.00 | At $5.00 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| jev-1.14 (decision sorter, 4.4.1) | $0.5194 | billed; 1 over-context refusal(s) at $0 | 21 | 4 | $5.77 | $21.52 | $105.52 |
| Luna (decision sorter, 4.4.1) | $1.2484 | billed | 28 | 1 | $8.25 | $29.25 | $141.25 |


Lowest total: jev-1.14 (decision sorter, 4.4.1) from $0.0000 a review.

## Human review at the class-calibrated cutoffs

| Arm | To a person | Review rate | Reviews avoided vs all-human | Misroutes | Per 1k | Unattended class acc | Unattended subclass acc | Subclass wrong unattended | Avoidable reviews | Review hours | Hours per 1k | Reasons |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| jev-1.14 (decision sorter, 4.4.1) | 26/1000 | 2.6% | 97.4% | 2 | 2.0 | 99.8% | 86.8% | 127 | 10 | 6.4 | 6.4 | below_cutoff 9, contract_park 14, failed 1, unknown_class 2 |
| Luna (decision sorter, 4.4.1) | 65/1000 | 6.5% | 93.5% | 1 | 1.0 | 99.9% | 86.6% | 124 | 51 | 20.3 | 20.3 | below_cutoff 43, contract_park 22 |

A document goes to a person when its arm failed, gave no or an unknown class or no confidence, answered below its predicted class's cutoff, or (decision arms) parked it by the question set's contract. A misroute is a wrong class that continued unattended.

### Out of sample (730 documents)

Every arm without the 270 documents that the primary cutoffs of Luna (decision sorter, 4.4.1) were fitted on.

| Arm | To a person | Review rate | Reviews avoided vs all-human | Misroutes | Per 1k | Unattended class acc | Unattended subclass acc | Subclass wrong unattended | Avoidable reviews | Review hours | Hours per 1k | Reasons |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| jev-1.14 (decision sorter, 4.4.1) | 18/730 | 2.5% | 97.5% | 2 | 2.7 | 99.7% | 86.9% | 91 | 6 | 4.0 | 5.5 | below_cutoff 5, contract_park 11, failed 1, unknown_class 1 |
| Luna (decision sorter, 4.4.1) | 33/730 | 4.5% | 95.5% | 1 | 1.4 | 99.9% | 86.9% | 90 | 27 | 6.6 | 9.1 | below_cutoff 19, contract_park 14 |

A document goes to a person when its arm failed, gave no or an unknown class or no confidence, answered below its predicted class's cutoff, or (decision arms) parked it by the question set's contract. A misroute is a wrong class that continued unattended.

### Sensitivity cutoffs

| Arm | Set | To a person | Review rate | Misroutes | Unattended class acc | Source |
| --- | --- | --- | --- | --- | --- | --- |
| jev-1.14 (decision sorter, 4.4.1) | reviewer-3.3.0 | 25/1000 | 2.5% | 2 | 99.8% | `reports/reviewer-calibration/reviewer-calibration-jev-1.14-v3.3.0.json` |
| jev-1.14 (decision sorter, 4.4.1) | sorter-role-4.4.0 | 22/1000 | 2.2% | 2 | 99.8% | `reports/reviewer-calibration/reviewer-calibration-jev-1.14-sorter-v4.4.0.json` |

### Review change against the reference

| Arm | To a person (arm / reference) | Reduction | Share | Hours saved | Misroutes (arm / ref) |
| --- | --- | --- | --- | --- | --- |
| Luna (decision sorter, 4.4.1) | 65 / 26 | -39 | -150.0% | -13.8 | 1 / 2 |

## Review by truth class (primary cutoffs)

| Class | jev-1.14 (decision sorter, 4.4.1) | Luna (decision sorter, 4.4.1) |
| --- | --- | --- |
| contract | 7 / 240 / 0 | 14 / 233 / 1 |
| corporate_record | 3 / 161 / 0 | 7 / 157 / 0 |
| correspondence | 7 / 244 / 2 | 3 / 248 / 0 |
| insurance_claim | 6 / 273 / 0 | 19 / 260 / 0 |
| merger_agreement | 3 / 56 / 0 | 22 / 37 / 0 |

Cells: documents to a person / continued unattended / misroutes among them.

## One cutoff for every class

| Cutoff | jev-1.14 (decision sorter, 4.4.1) | Luna (decision sorter, 4.4.1) |
| --- | --- | --- |
| 0.00 | 17 to a person, 6 misroutes | 22 to a person, 2 misroutes |
| 0.50 | 19 to a person, 4 misroutes | 24 to a person, 2 misroutes |
| 0.60 | 23 to a person, 1 misroutes | 31 to a person, 2 misroutes |
| 0.70 | 29 to a person, 0 misroutes | 44 to a person, 2 misroutes |
| 0.80 | 39 to a person, 0 misroutes | 84 to a person, 1 misroutes |
| 0.85 | 46 to a person, 0 misroutes | 119 to a person, 1 misroutes |
| 0.90 | 55 to a person, 0 misroutes | 166 to a person, 1 misroutes |
| 0.95 | 166 to a person, 0 misroutes | 255 to a person, 1 misroutes |
| 0.98 | 238 to a person, 0 misroutes | 362 to a person, 0 misroutes |
| 0.99 | 283 to a person, 0 misroutes | 407 to a person, 0 misroutes |

## Class precision, recall and F1

| Class | Support | jev-1.14 (decision sorter, 4.4.1) P / R / F1 | Luna (decision sorter, 4.4.1) P / R / F1 |
| --- | --- | --- | --- |
| contract | 247 | 98.8% / 98.4% / 98.6% | 100.0% / 99.2% / 99.6% |
| corporate_record | 164 | 98.8% / 100.0% / 99.4% | 99.4% / 100.0% / 99.7% |
| correspondence | 251 | 98.0% / 98.8% / 98.4% | 99.6% / 100.0% / 99.8% |
| insurance_claim | 279 | 100.0% / 97.8% / 98.9% | 100.0% / 100.0% / 100.0% |
| merger_agreement | 59 | 100.0% / 100.0% / 100.0% | 100.0% / 100.0% / 100.0% |

## Class confusion

**jev-1.14 (decision sorter, 4.4.1)** (rows truth, columns predicted)

| Truth \ predicted | contract | corporate_record | correspondence | insurance_claim | merger_agreement | __failed__ | unknown |
| --- | --- | --- | --- | --- | --- | --- | --- |
| contract | 243 | 2 | 1 | 0 | 0 | 1 | 0 |
| corporate_record | 0 | 164 | 0 | 0 | 0 | 0 | 0 |
| correspondence | 3 | 0 | 248 | 0 | 0 | 0 | 0 |
| insurance_claim | 0 | 0 | 4 | 273 | 0 | 0 | 2 |
| merger_agreement | 0 | 0 | 0 | 0 | 59 | 0 | 0 |

**Luna (decision sorter, 4.4.1)** (rows truth, columns predicted)

| Truth \ predicted | contract | corporate_record | correspondence | insurance_claim | merger_agreement |
| --- | --- | --- | --- | --- | --- |
| contract | 245 | 1 | 1 | 0 | 0 |
| corporate_record | 0 | 164 | 0 | 0 | 0 |
| correspondence | 0 | 0 | 251 | 0 | 0 |
| insurance_claim | 0 | 0 | 0 | 279 | 0 |
| merger_agreement | 0 | 0 | 0 | 0 | 59 |

## Subclass accuracy

| Class | jev-1.14 (decision sorter, 4.4.1) | Luna (decision sorter, 4.4.1) |
| --- | --- | --- |
| contract | 218/247 (88.3%; 89.7%) | 219/247 (88.7%; 89.4%) |
| corporate_record | 153/164 (93.3%; 93.3%) | 154/164 (93.9%; 93.9%) |
| correspondence | 169/251 (67.3%; 68.1%) | 167/251 (66.5%; 66.5%) |
| insurance_claim | 273/279 (97.8%; 100.0%) | 279/279 (100.0%; 100.0%) |
| merger_agreement | 42/59 (71.2%; 71.2%) | 42/59 (71.2%; 71.2%) |

Cells: correct / scored (accuracy; accuracy given the right class). Most frequent subclass errors:

- jev-1.14 (decision sorter, 4.4.1): contract: ip → license (3); contract: development → license (3); contract: service → consulting (2); corporate_record: articles_of_incorporation → charter_amendment (10); corporate_record: board_resolution → bylaws (1); correspondence: email → meeting_request (17); correspondence: email → notice (13); correspondence: notice → memo (8); merger_agreement: other → all_stock (6); merger_agreement: other → all_cash (5); merger_agreement: other → mixed_cash_stock (4)
- Luna (decision sorter, 4.4.1): contract: service → other (2); contract: ip → license (2); contract: supply → manufacturing (2); corporate_record: articles_of_incorporation → charter_amendment (7); corporate_record: officer_certificate → charter_amendment (2); corporate_record: board_resolution → bylaws (1); correspondence: email → meeting_request (17); correspondence: email → notice (14); correspondence: notice → press_release (8); merger_agreement: other → all_stock (6); merger_agreement: other → all_cash (5); merger_agreement: other → mixed_cash_stock (4)

## Paired tests against the reference

| Arm | Δ class acc (95% CI) | Δ macro-F1 (95% CI) | Δ unit acc (95% CI) | McNemar class p | Macro-F1 permutation p | Non-inferior macro-F1 | Non-inferior unit |
| --- | --- | --- | --- | --- | --- | --- | --- |
| Luna (decision sorter, 4.4.1) | +1.1 (+0.5, +1.8) | +0.8 (+0.3, +1.3) | +0.5 (-1.0, +2.0) | 0.0010 | 0.0010 | True | True |

Δ is the arm minus the reference, jev-1.14 (decision sorter, 4.4.1). Non-inferiority margins: macro-F1 0.02, unit accuracy 0.04.

Cost claim: not made: no billed cost for: rb1-cmp1000-jev-1.14-v441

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
sorter arms: reference rb1-cmp1000-jev-1.14-v441, set (all paired), n=1000, revision cb1e8c98
run                                          model                                 acc    mF1    sub   unit fail    ECE  floor  AUROC   p50ms   p95ms     $/1k     $/ok
rb1-cmp1000-jev-1.14-v441                    typesafe/jev-1.14                    98.7   99.1   85.5   85.6    1  0.023  0.013  0.998     410    1451  $0.5194  $0.0005
  rb1-cmp1000-jev-1.14-v441: macro-FPR 0.3  macro-FNR 1.0  accurate cost $0.5194 (list_price)  run wall 66.9s
rb1-cmp1000-luna-v441                        openai/gpt-6-luna-decisions          99.8   99.8   86.1   86.1    0  0.044  0.017  0.852     511    1157  $1.2484  $0.0013
  rb1-cmp1000-luna-v441: macro-FPR 0.1  macro-FNR 0.2  accurate cost $1.2484 (provider)  run wall 73.3s
  rb1-cmp1000-jev-1.14-v441: 119 reviewed subclass correction(s) applied (SHF-013); on the Hub truth sub 78.5 unit 78.6
  rb1-cmp1000-luna-v441: 119 reviewed subclass correction(s) applied (SHF-013); on the Hub truth sub 77.9 unit 77.9
  rb1-cmp1000-jev-1.14-v441: to a person 16/999 (1.6), auto-routed acc 99.4, unit 86.5; reasons {'doc_type': 2, 'document_form': 8, 'margin': 4, 'subclass_gate': 5, 'subclass_not_this_class': 1, 'unknown_max': 4}
  rb1-cmp1000-luna-v441: to a person 22/1000 (2.2), auto-routed acc 99.8, unit 86.2; reasons {'document_form': 21, 'subclass_gate': 1}
runtime (compared documents)                 conc  active s   run s  latency s  docs/min  /worker  h/100k  speed-up
  rb1-cmp1000-jev-1.14-v441                      8      66.3    66.9      524.6       904    114.3     1.8      1.0x
  rb1-cmp1000-luna-v441                          8      72.6    73.3      575.0       826    104.4     2.0      0.9x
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
rb1-cmp1000-jev-1.14-v441 review at primary cutoffs: 26/1000 to a person (2.6), 974 unattended (97.4 fewer reviews than all-human), est. 6.4 h (6.4 h/1k)
  unattended class acc 99.8, misroutes 2 (2.0/1k), subclass wrong 127, avoidable reviews 10; reasons {'below_cutoff': 9, 'contract_park': 14, 'failed': 1, 'unknown_class': 2}
rb1-cmp1000-jev-1.14-v441 review at reviewer-3.3.0 cutoffs: 25/1000 to a person (2.5), 975 unattended (97.5 fewer reviews than all-human), est. 5.5 h (5.5 h/1k)
  unattended class acc 99.8, misroutes 2 (2.0/1k), subclass wrong 127, avoidable reviews 9; reasons {'below_cutoff': 8, 'contract_park': 14, 'failed': 1, 'unknown_class': 2}
rb1-cmp1000-jev-1.14-v441 review at sorter-role-4.4.0 cutoffs: 22/1000 to a person (2.2), 978 unattended (97.8 fewer reviews than all-human), est. 4.7 h (4.7 h/1k)
  unattended class acc 99.8, misroutes 2 (2.0/1k), subclass wrong 128, avoidable reviews 7; reasons {'below_cutoff': 5, 'contract_park': 14, 'failed': 1, 'unknown_class': 2}
rb1-cmp1000-luna-v441 review at primary cutoffs: 65/1000 to a person (6.5), 935 unattended (93.5 fewer reviews than all-human), est. 20.3 h (20.3 h/1k)
  unattended class acc 99.9, misroutes 1 (1.0/1k), subclass wrong 124, avoidable reviews 51; reasons {'below_cutoff': 43, 'contract_park': 22}
out of sample: 730 documents, leaving out the 270 a primary cutoff set was fitted on (rb1-cmp1000-luna-v441)
  rb1-cmp1000-jev-1.14-v441: 18/730 to a person (2.5), misroutes 2 (2.7/1k), unattended class acc 99.7
  rb1-cmp1000-luna-v441: 33/730 to a person (4.5), misroutes 1 (1.4/1k), unattended class acc 99.9
review vs reference, rb1-cmp1000-luna-v441: 65 vs 26 to a person (reduction -39, -150.0), misroutes 1 vs 2
rb1-cmp1000-jev-1.14-v441 one cutoff for every class (cutoff: to a person / misroutes): 0.00: 17/6  0.50: 19/4  0.60: 23/1  0.70: 29/0  0.80: 39/0  0.85: 46/0  0.90: 55/0  0.95: 166/0  0.98: 238/0  0.99: 283/0
rb1-cmp1000-luna-v441 one cutoff for every class (cutoff: to a person / misroutes): 0.00: 22/2  0.50: 24/2  0.60: 31/2  0.70: 44/2  0.80: 84/1  0.85: 119/1  0.90: 166/1  0.95: 255/1  0.98: 362/0  0.99: 407/0

rb1-cmp1000-luna-v441 minus rb1-cmp1000-jev-1.14-v441 (points; 95% paired bootstrap, B=2000, seed 20261118):
  class_accuracy      1.10  [0.50, 1.80]
  class_macro_f1      0.76  [0.33, 1.25]
  unit_accuracy       0.50  [-1.00, 2.00]
  macro-F1 swap permutation p=0.0010; McNemar class b=0 c=11 p=0.0010; McNemar unit b=28 c=33 p=0.6089
  noninferiority_macro_f1  margin -2.0 pts: lower95 0.18, p=0.0005 -> non-inferior (B worse on 0/1000 docs)
  noninferiority_unit      margin -4.0 pts: lower95 -1.74, p=0.0005 -> non-inferior (B worse on 28/1000 docs)
  list-price cost per 1k docs $0.7290 [$0.6536, $0.8097], lower-cost p=1.0000
  not a cost comparison yet (no billed cost for: rb1-cmp1000-jev-1.14-v441)
  stratum never_tuned    n=   2  acc 0.00  mF1 0.00  unit 0.00
  stratum train_untuned  n= 515  acc 0.97  mF1 0.57  unit 0.58
  stratum tuned          n= 483  acc 1.24  mF1 0.96  unit 0.41

H5 confirmatory family (Holm, alpha 0.05):
  rb1-cmp1000-luna-v441:noninferiority_macro_f1                          raw 0.0005  holm 0.0015
  rb1-cmp1000-luna-v441:noninferiority_unit                              raw 0.0005  holm 0.0015
  rb1-cmp1000-luna-v441:lower_cost                                       raw 1.0000  holm 1.0000
  rb1-cmp1000-luna-v441: not supported (lower_cost)
```
