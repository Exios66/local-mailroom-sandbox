# rb1-cmp1000 full: Haiku 5.5 (LLM sorter) vs jev-1.14 (decision sorter, 4.4.1)

Experiment `rb1-cmp1000` (plan: [2026-12-01-rb1-cmp1000.md](../../../../../docs/design/plans/2026-12-01-rb1-cmp1000.md)), stage **full**, 1000 paired documents, corpus revision `cb1e8c988bfd`, labels 9.3.1-rc.18 with the reviewed subclass corrections (SHF-013). Generated offline by `sandbox sorter-cmp report --stage full` from the finished runs; do not edit.

## Headline

| Arm | Model | n | Failed | Class acc | Macro-F1 | Macro P | Macro R | Subclass acc | Unit acc | ECE | AUROC |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Haiku 5.5 (LLM sorter) | `anthropic/claude-haiku-5.5` | 1000 | 0 | 98.3% | 98.3% | 98.2% | 98.5% | 84.5% | 85.6% | 0.063 | 0.967 |
| jev-1.14 (decision sorter, 4.4.1) | `typesafe/jev-1.14` | 1000 | 1 | 98.7% | 99.1% | 99.1% | 99.0% | 85.5% | 85.6% | 0.023 | 0.998 |

## Speed and cost

| Arm | Latency mean | p50 | p95 | p99 | Max | Run wall | Docs/min | Billed cost | Basis | Billed docs | Per 1k docs | Prompt tokens | Completion tokens |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Haiku 5.5 (LLM sorter) | 1,640 ms | 1,463 ms | 2,664 ms | 4,637 ms | 15,190 ms | 207 s | 291.2 | $5.0203 | provider | 1000/1000 | $5.0203 | 19,151,501 | 166,080 |
| jev-1.14 (decision sorter, 4.4.1) | 525 ms | 410 ms | 1,451 ms | 2,037 ms | 3,490 ms | 67 s | 904.3 | $0.5194 | list_price | 999/1000 | – | 12,367,531 | 897,233 |

Billed cost is the provider's `usage.cost` when every document reported one, otherwise the list price (`Basis`). Latency is per request; run wall is the run's start to done.

## Context reach

| Arm | Longest document read | Its prompt tokens | Refused over context | Shortest refused |
| --- | --- | --- | --- | --- |
| Haiku 5.5 (LLM sorter) | 739,511 chars | 247,594 | 0 | – |
| jev-1.14 (decision sorter, 4.4.1) | 739,511 chars | 165,398 | 1 | 616,016 chars |

- jev-1.14 (decision sorter, 4.4.1) refused `DOC-10d9ed3ec90278aa` (616,016 chars); the arms that read it were billed 305,966 prompt tokens (Haiku 5.5 (LLM sorter)).

Every arm reads whole documents. A document longer than a decision model's context is refused (Decisions API `max_tokens_exceeded`) and scored as a failure; the model's limit lies between its longest document read and its shortest refused.

## Decision table

| Arm | Class acc | Subclass acc | Unit acc | To a person | Misroutes | Unattended class acc | AURC | Worst-class recall | ECE | Billed / 1k docs | Prompt tokens / doc | p99 latency |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Haiku 5.5 (LLM sorter) | 98.3% (97.3–98.9) | 84.5% (82.1–86.6) | 85.6% (83.3–87.6) | 59.3% (56.2–62.3) | 0.0% (0.0–0.4) | 100.0% (99.1–100.0) | 0.0006 | 94.7% (contract) | 0.063 | $5.0203 | 19,152 | 4,637 ms |
| jev-1.14 (decision sorter, 4.4.1) | 98.7% (97.8–99.2) | 85.5% (83.2–87.5) | 85.6% (83.3–87.6) | 2.6% (1.8–3.8) | 0.2% (0.1–0.7) | 99.8% (99.3–99.9) | 0.0001 | 97.8% (insurance_claim) | 0.023 | $0.5194 | 12,368 | 2,037 ms |

Rates with 95% Wilson intervals. To a person, misroutes (auto-routed with the wrong class, per document) and unattended accuracy are at the primary (staging) cutoffs. AURC is the mean class error over every coverage, documents taken by falling confidence (lower is better). Billed / 1k counts an over-context refusal as $0.

## Review at each arm's own tuned cutoffs (cross-fitted)

| Arm | To a person (staging) | Misroutes (staging) | To a person (tuned) | Misroutes (tuned) | Unattended class acc (tuned) | Tuned cutoffs (all 1,000; in-sample) |
| --- | --- | --- | --- | --- | --- | --- |
| Haiku 5.5 (LLM sorter) | 593 | 0 | 10 | 14 | 98.59% | contract 0.55, corporate_record 0.80, correspondence 0.62, insurance_claim 0.90, merger_agreement 0.60 |
| jev-1.14 (decision sorter, 4.4.1) | 26 | 2 | 21 | 4 | 99.59% | contract 0.56, corporate_record 0.57, correspondence 0.45, insurance_claim 0.87, merger_agreement 0.91 |

Each arm's cutoffs are fitted on its own answers the way `scripts/calibrate_reviewer.py` fits them: per predicted class, the lowest confidence at which accepted answers reach 95%. The counts are out of fold (5 seeded folds, each scored at cutoffs fitted on the other four), so no document is scored at cutoffs fitted on it. The cutoffs shown are fitted on all documents, as a deployment would set them; scoring them on these documents would be in-sample.

## Who sends what to a person (staging cutoffs)

| Pair (A vs B) | Both | Only A | Only B | Neither | A's extra reviews that catch a B misroute | B's extra reviews that catch an A misroute |
| --- | --- | --- | --- | --- | --- | --- |
| Haiku 5.5 (LLM sorter) vs jev-1.14 (decision sorter, 4.4.1) | 24 | 569 | 2 | 405 | 2 | 0 |

## Who sends what to a person (tuned cutoffs, out of fold)

| Pair (A vs B) | Both | Only A | Only B | Neither | A's extra reviews that catch a B misroute | B's extra reviews that catch an A misroute |
| --- | --- | --- | --- | --- | --- | --- |
| Haiku 5.5 (LLM sorter) vs jev-1.14 (decision sorter, 4.4.1) | 1 | 9 | 20 | 970 | 0 | 0 |

## Break-even review cost

Total cost per 1,000 documents = billed API cost + documents sent to a person per 1,000 × the cost of one review. The review cost is an assumption, not a measurement; misroutes are not priced.

### Staging cutoffs

| Arm | API / 1k docs | Basis | Reviews / 1k | Misroutes / 1k | At $0.25 | At $1.00 | At $5.00 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| Haiku 5.5 (LLM sorter) | $5.0203 | billed | 593 | 0 | $153.27 | $598.02 | $2,970.02 |
| jev-1.14 (decision sorter, 4.4.1) | $0.5194 | billed; 1 over-context refusal(s) at $0 | 26 | 2 | $7.02 | $26.52 | $130.52 |


Lowest total: jev-1.14 (decision sorter, 4.4.1) from $0.0000 a review.

### Tuned cutoffs, out of fold

| Arm | API / 1k docs | Basis | Reviews / 1k | Misroutes / 1k | At $0.25 | At $1.00 | At $5.00 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| Haiku 5.5 (LLM sorter) | $5.0203 | billed | 10 | 14 | $7.52 | $15.02 | $55.02 |
| jev-1.14 (decision sorter, 4.4.1) | $0.5194 | billed; 1 over-context refusal(s) at $0 | 21 | 4 | $5.77 | $21.52 | $105.52 |

- Haiku 5.5 (LLM sorter) and jev-1.14 (decision sorter, 4.4.1) cost the same at $0.4092 a review.

Lowest total: jev-1.14 (decision sorter, 4.4.1) from $0.0000 a review; Haiku 5.5 (LLM sorter) from $0.4092 a review.

## Human review at the class-calibrated cutoffs

| Arm | To a person | Review rate | Reviews avoided vs all-human | Misroutes | Per 1k | Unattended class acc | Unattended subclass acc | Subclass wrong unattended | Avoidable reviews | Review hours | Hours per 1k | Reasons |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Haiku 5.5 (LLM sorter) | 593/1000 | 59.3% | 40.7% | 0 | 0.0 | 100.0% | 99.5% | 2 | 440 | 151.1 | 151.1 | below_cutoff 593 |
| jev-1.14 (decision sorter, 4.4.1) | 26/1000 | 2.6% | 97.4% | 2 | 2.0 | 99.8% | 86.8% | 127 | 10 | 6.4 | 6.4 | below_cutoff 9, contract_park 14, failed 1, unknown_class 2 |

A document goes to a person when its arm failed, gave no or an unknown class or no confidence, answered below its predicted class's cutoff, or (decision arms) parked it by the question set's contract. A misroute is a wrong class that continued unattended.

### Sensitivity cutoffs

| Arm | Set | To a person | Review rate | Misroutes | Unattended class acc | Source |
| --- | --- | --- | --- | --- | --- | --- |
| jev-1.14 (decision sorter, 4.4.1) | reviewer-3.3.0 | 25/1000 | 2.5% | 2 | 99.8% | `reports/reviewer-calibration/reviewer-calibration-jev-1.14-v3.3.0.json` |
| jev-1.14 (decision sorter, 4.4.1) | sorter-role-4.4.0 | 22/1000 | 2.2% | 2 | 99.8% | `reports/reviewer-calibration/reviewer-calibration-jev-1.14-sorter-v4.4.0.json` |

### Review change against the reference

| Arm | To a person (arm / reference) | Reduction | Share | Hours saved | Misroutes (arm / ref) |
| --- | --- | --- | --- | --- | --- |
| jev-1.14 (decision sorter, 4.4.1) | 26 / 593 | 567 | 95.6% | 144.7 | 2 / 0 |

## Review by truth class (primary cutoffs)

| Class | Haiku 5.5 (LLM sorter) | jev-1.14 (decision sorter, 4.4.1) |
| --- | --- | --- |
| contract | 220 / 27 / 0 | 7 / 240 / 0 |
| corporate_record | 73 / 91 / 0 | 3 / 161 / 0 |
| correspondence | 227 / 24 / 0 | 7 / 244 / 2 |
| insurance_claim | 14 / 265 / 0 | 6 / 273 / 0 |
| merger_agreement | 59 / 0 / 0 | 3 / 56 / 0 |

Cells: documents to a person / continued unattended / misroutes among them.

## One cutoff for every class

| Cutoff | Haiku 5.5 (LLM sorter) | jev-1.14 (decision sorter, 4.4.1) |
| --- | --- | --- |
| 0.00 | 0 to a person, 17 misroutes | 17 to a person, 6 misroutes |
| 0.50 | 1 to a person, 17 misroutes | 19 to a person, 4 misroutes |
| 0.60 | 2 to a person, 17 misroutes | 23 to a person, 1 misroutes |
| 0.70 | 10 to a person, 14 misroutes | 29 to a person, 0 misroutes |
| 0.80 | 15 to a person, 11 misroutes | 39 to a person, 0 misroutes |
| 0.85 | 97 to a person, 1 misroutes | 46 to a person, 0 misroutes |
| 0.90 | 107 to a person, 1 misroutes | 55 to a person, 0 misroutes |
| 0.95 | 573 to a person, 0 misroutes | 166 to a person, 0 misroutes |
| 0.98 | 1000 to a person, 0 misroutes | 238 to a person, 0 misroutes |
| 0.99 | 1000 to a person, 0 misroutes | 283 to a person, 0 misroutes |

## Class precision, recall and F1

| Class | Support | Haiku 5.5 (LLM sorter) P / R / F1 | jev-1.14 (decision sorter, 4.4.1) P / R / F1 |
| --- | --- | --- | --- |
| contract | 247 | 98.3% / 94.7% / 96.5% | 98.8% / 98.4% / 98.6% |
| corporate_record | 164 | 93.6% / 97.6% / 95.5% | 98.8% / 100.0% / 99.4% |
| correspondence | 251 | 99.2% / 100.0% / 99.6% | 98.0% / 98.8% / 98.4% |
| insurance_claim | 279 | 100.0% / 100.0% / 100.0% | 100.0% / 97.8% / 98.9% |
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

**jev-1.14 (decision sorter, 4.4.1)** (rows truth, columns predicted)

| Truth \ predicted | contract | corporate_record | correspondence | insurance_claim | merger_agreement | __failed__ | unknown |
| --- | --- | --- | --- | --- | --- | --- | --- |
| contract | 243 | 2 | 1 | 0 | 0 | 1 | 0 |
| corporate_record | 0 | 164 | 0 | 0 | 0 | 0 | 0 |
| correspondence | 3 | 0 | 248 | 0 | 0 | 0 | 0 |
| insurance_claim | 0 | 0 | 4 | 273 | 0 | 0 | 2 |
| merger_agreement | 0 | 0 | 0 | 0 | 59 | 0 | 0 |

## Subclass accuracy

| Class | Haiku 5.5 (LLM sorter) | jev-1.14 (decision sorter, 4.4.1) |
| --- | --- | --- |
| contract | 202/247 (81.8%; 86.3%) | 218/247 (88.3%; 89.7%) |
| corporate_record | 155/164 (94.5%; 96.9%) | 153/164 (93.3%; 93.3%) |
| correspondence | 184/251 (73.3%; 73.3%) | 169/251 (67.3%; 68.1%) |
| insurance_claim | 279/279 (100.0%; 100.0%) | 273/279 (97.8%; 100.0%) |
| merger_agreement | 25/59 (42.4%; 42.4%) | 42/59 (71.2%; 71.2%) |

Cells: correct / scored (accuracy; accuracy given the right class). Most frequent subclass errors:

- Haiku 5.5 (LLM sorter): contract: service → consulting (3); contract: maintenance → license (2); contract: development → distributor (1); corporate_record: indenture → rights_instrument (2); corporate_record: officer_certificate → charter_amendment (1); corporate_record: board_resolution → bylaws (1); correspondence: notice → email (15); correspondence: press_release → email (11); correspondence: letter → email (8); merger_agreement: other → mixed_cash_stock (13); merger_agreement: all_stock → mixed_cash_stock (11); merger_agreement: all_cash → mixed_cash_stock (5)
- jev-1.14 (decision sorter, 4.4.1): contract: ip → license (3); contract: development → license (3); contract: service → consulting (2); corporate_record: articles_of_incorporation → charter_amendment (10); corporate_record: board_resolution → bylaws (1); correspondence: email → meeting_request (17); correspondence: email → notice (13); correspondence: notice → memo (8); merger_agreement: other → all_stock (6); merger_agreement: other → all_cash (5); merger_agreement: other → mixed_cash_stock (4)

## Paired tests against the reference

| Arm | Δ class acc (95% CI) | Δ macro-F1 (95% CI) | Δ unit acc (95% CI) | McNemar class p | Macro-F1 permutation p | Non-inferior macro-F1 | Non-inferior unit |
| --- | --- | --- | --- | --- | --- | --- | --- |
| jev-1.14 (decision sorter, 4.4.1) | +0.4 (-0.6, +1.4) | +0.7 (-0.2, +1.6) | +0.0 (-2.4, +2.3) | 0.5716 | 0.1254 | True | True |

Δ is the arm minus the reference, Haiku 5.5 (LLM sorter). Non-inferiority margins: macro-F1 0.02, unit accuracy 0.04.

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
sorter arms: reference rb1-cmp1000-haiku-5.5, set (all paired), n=1000, revision cb1e8c98
run                                          model                                 acc    mF1    sub   unit fail    ECE  floor  AUROC   p50ms   p95ms     $/1k     $/ok
rb1-cmp1000-haiku-5.5                        anthropic/claude-haiku-5.5           98.3   98.3   84.5   85.6    0  0.063  0.020  0.967    1463    2664  $5.0203  $0.0051
  rb1-cmp1000-haiku-5.5: macro-FPR 0.4  macro-FNR 1.5  accurate cost $5.0203 (provider)  run wall 206.8s
rb1-cmp1000-jev-1.14-v441                    typesafe/jev-1.14                    98.7   99.1   85.5   85.6    1  0.023  0.013  0.998     410    1451  $0.5194  $0.0005
  rb1-cmp1000-jev-1.14-v441: macro-FPR 0.3  macro-FNR 1.0  accurate cost $0.5194 (list_price)  run wall 66.9s
  rb1-cmp1000-haiku-5.5: 119 reviewed subclass correction(s) applied (SHF-013); on the Hub truth sub 75.5 unit 76.6
  rb1-cmp1000-jev-1.14-v441: 119 reviewed subclass correction(s) applied (SHF-013); on the Hub truth sub 78.5 unit 78.6
  rb1-cmp1000-haiku-5.5: to a person 918/1000 (91.8), auto-routed acc 100.0, unit 97.6; reasons {'below_high_band': 918}
  rb1-cmp1000-jev-1.14-v441: to a person 16/999 (1.6), auto-routed acc 99.4, unit 86.5; reasons {'doc_type': 2, 'document_form': 8, 'margin': 4, 'subclass_gate': 5, 'subclass_not_this_class': 1, 'unknown_max': 4}
runtime (compared documents)                 conc  active s   run s  latency s  docs/min  /worker  h/100k  speed-up
  rb1-cmp1000-haiku-5.5                          8     206.1   206.8     1640.0       291     36.6     5.7      1.0x
  rb1-cmp1000-jev-1.14-v441                      8      66.3    66.9      524.6       904    114.3     1.8      3.1x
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
rb1-cmp1000-haiku-5.5 review at primary cutoffs: 593/1000 to a person (59.3), 407 unattended (40.7 fewer reviews than all-human), est. 151.1 h (151.1 h/1k)
  unattended class acc 100.0, misroutes 0 (0.0/1k), subclass wrong 2, avoidable reviews 440; reasons {'below_cutoff': 593}
rb1-cmp1000-jev-1.14-v441 review at primary cutoffs: 26/1000 to a person (2.6), 974 unattended (97.4 fewer reviews than all-human), est. 6.4 h (6.4 h/1k)
  unattended class acc 99.8, misroutes 2 (2.0/1k), subclass wrong 127, avoidable reviews 10; reasons {'below_cutoff': 9, 'contract_park': 14, 'failed': 1, 'unknown_class': 2}
rb1-cmp1000-jev-1.14-v441 review at reviewer-3.3.0 cutoffs: 25/1000 to a person (2.5), 975 unattended (97.5 fewer reviews than all-human), est. 5.5 h (5.5 h/1k)
  unattended class acc 99.8, misroutes 2 (2.0/1k), subclass wrong 127, avoidable reviews 9; reasons {'below_cutoff': 8, 'contract_park': 14, 'failed': 1, 'unknown_class': 2}
rb1-cmp1000-jev-1.14-v441 review at sorter-role-4.4.0 cutoffs: 22/1000 to a person (2.2), 978 unattended (97.8 fewer reviews than all-human), est. 4.7 h (4.7 h/1k)
  unattended class acc 99.8, misroutes 2 (2.0/1k), subclass wrong 128, avoidable reviews 7; reasons {'below_cutoff': 5, 'contract_park': 14, 'failed': 1, 'unknown_class': 2}
review vs reference, rb1-cmp1000-jev-1.14-v441: 26 vs 593 to a person (reduction 567, 95.6), misroutes 2 vs 0
rb1-cmp1000-haiku-5.5 one cutoff for every class (cutoff: to a person / misroutes): 0.00: 0/17  0.50: 1/17  0.60: 2/17  0.70: 10/14  0.80: 15/11  0.85: 97/1  0.90: 107/1  0.95: 573/0  0.98: 1000/0  0.99: 1000/0
rb1-cmp1000-jev-1.14-v441 one cutoff for every class (cutoff: to a person / misroutes): 0.00: 17/6  0.50: 19/4  0.60: 23/1  0.70: 29/0  0.80: 39/0  0.85: 46/0  0.90: 55/0  0.95: 166/0  0.98: 238/0  0.99: 283/0

rb1-cmp1000-jev-1.14-v441 minus rb1-cmp1000-haiku-5.5 (points; 95% paired bootstrap, B=2000, seed 20261118):
  class_accuracy      0.40  [-0.60, 1.40]
  class_macro_f1      0.74  [-0.19, 1.64]
  unit_accuracy       0.00  [-2.40, 2.30]
  macro-F1 swap permutation p=0.1254; McNemar class b=12 c=16 p=0.5716; McNemar unit b=72 c=72 p=1.0000
  noninferiority_macro_f1  margin -2.0 pts: lower95 -1.17, p=0.0024 -> non-inferior (B worse on 12/1000 docs)
  noninferiority_unit      margin -4.0 pts: lower95 -3.31, p=0.0171 -> non-inferior (B worse on 72/1000 docs)
  list-price cost per 1k docs $-4.5009 [$-5.4485, $-3.6216], lower-cost p=0.0005
  not a cost comparison yet (no billed cost for: rb1-cmp1000-jev-1.14-v441)
  stratum never_tuned    n=   2  acc 0.00  mF1 0.00  unit 0.00
  stratum train_untuned  n= 515  acc 0.58  mF1 1.15  unit 0.58
  stratum tuned          n= 483  acc 0.21  mF1 0.38  unit -0.62

H5 confirmatory family (Holm, alpha 0.05):
  rb1-cmp1000-jev-1.14-v441:noninferiority_macro_f1                      raw 0.0024  holm 0.0047
  rb1-cmp1000-jev-1.14-v441:noninferiority_unit                          raw 0.0171  holm 0.0171
  rb1-cmp1000-jev-1.14-v441:lower_cost                                   raw 0.0005  holm 0.0015
  rb1-cmp1000-jev-1.14-v441: undecided: the tests pass on list-price cost, which is not a cost comparison yet (no billed cost for: rb1-cmp1000-jev-1.14-v441)
```
