# rb1-cmp1000 smoke: all four arms

Experiment `rb1-cmp1000` (plan: [2026-12-01-rb1-cmp1000.md](../../../../../docs/design/plans/2026-12-01-rb1-cmp1000.md)), stage **smoke**, 25 paired documents, corpus revision `cb1e8c988bfd`, labels 9.3.1-rc.18 with the reviewed subclass corrections (SHF-013). Generated offline by `sandbox sorter-cmp report --stage smoke` from the finished runs; do not edit.

> Smoke stage: 25 documents chosen to exercise the plumbing and the longest reads. These figures check that every arm runs, bills and scores; they are not evidence about the arms.

## Headline

| Arm | Model | n | Failed | Class acc | Macro-F1 | Macro P | Macro R | Subclass acc | Unit acc | ECE | AUROC |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Haiku 5.5 (LLM sorter) | `anthropic/claude-haiku-5.5` | 25 | 0 | 100.0% | 100.0% | 100.0% | 100.0% | 60.0% | 72.0% | 0.072 | – |
| qwen3.7-flash (LLM sorter) | `qwen/qwen3.7-flash` | 25 | 0 | 100.0% | 100.0% | 100.0% | 100.0% | 84.0% | 84.0% | 0.021 | – |
| jev-1.14 (decision sorter, 4.4.1) | `typesafe/jev-1.14` | 25 | 1 | 96.0% | 97.8% | 100.0% | 96.0% | 72.0% | 72.0% | 0.036 | – |
| Luna (decision sorter, 4.4.1) | `openai/gpt-6-luna-decisions` | 25 | 0 | 100.0% | 100.0% | 100.0% | 100.0% | 76.0% | 76.0% | 0.023 | – |

## Speed and cost

| Arm | Latency mean | p50 | p95 | p99 | Max | Run wall | Docs/min | Billed cost | Basis | Billed docs | Per 1k docs | Prompt tokens | Completion tokens |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Haiku 5.5 (LLM sorter) | 2,376 ms | 2,331 ms | 4,162 ms | 5,367 ms | 5,367 ms | 8 s | 186.0 | $0.6594 | provider | 25/25 | $26.3757 | 1,583,504 | 4,478 |
| qwen3.7-flash (LLM sorter) | 5,950 ms | 2,875 ms | 14,210 ms | 31,385 ms | 31,385 ms | 32 s | 47.7 | $0.1312 | provider | 25/25 | $5.2472 | 1,099,001 | 2,736 |
| jev-1.14 (decision sorter, 4.4.1) | 958 ms | 523 ms | 2,401 ms | 3,117 ms | 3,117 ms | 4 s | 392.4 | $0.0359 | list_price | 24/25 | – | 855,192 | 21,554 |
| Luna (decision sorter, 4.4.1) | 883 ms | 584 ms | 1,775 ms | 2,226 ms | 2,226 ms | 3 s | 502.1 | $0.1055 | provider | 25/25 | $4.2195 | 1,054,879 | 0 |

Billed cost is the provider's `usage.cost` when every document reported one, otherwise the list price (`Basis`). Latency is per request; run wall is the run's start to done.

## Context reach

| Arm | Longest document read | Its prompt tokens | Refused over context | Shortest refused |
| --- | --- | --- | --- | --- |
| Haiku 5.5 (LLM sorter) | 739,511 chars | 247,594 | 0 | – |
| qwen3.7-flash (LLM sorter) | 739,511 chars | 156,973 | 0 | – |
| jev-1.14 (decision sorter, 4.4.1) | 739,511 chars | 165,398 | 1 | 616,016 chars |
| Luna (decision sorter, 4.4.1) | 739,511 chars | 154,853 | 0 | – |

- jev-1.14 (decision sorter, 4.4.1) refused `DOC-10d9ed3ec90278aa` (616,016 chars); the arms that read it were billed 305,966 prompt tokens (Haiku 5.5 (LLM sorter)), 238,688 prompt tokens (Luna (decision sorter, 4.4.1)), 274,690 prompt tokens (qwen3.7-flash (LLM sorter)).

Every arm reads whole documents. A document longer than a decision model's context is refused (Decisions API `max_tokens_exceeded`) and scored as a failure; the model's limit lies between its longest document read and its shortest refused.

## Human review at the class-calibrated cutoffs

| Arm | To a person | Review rate | Reviews avoided vs all-human | Misroutes | Per 1k | Unattended class acc | Unattended subclass acc | Subclass wrong unattended | Avoidable reviews | Review hours | Hours per 1k | Reasons |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Haiku 5.5 (LLM sorter) | 19/25 | 76.0% | 24.0% | 0 | 0.0 | 100.0% | 100.0% | 0 | 9 | 6.8 | 270.4 | below_cutoff 19 |
| qwen3.7-flash (LLM sorter) | 2/25 | 8.0% | 92.0% | 0 | 0.0 | 100.0% | 82.6% | 4 | 2 | 1.1 | 44.0 | below_cutoff 2 |
| jev-1.14 (decision sorter, 4.4.1) | 1/25 | 4.0% | 96.0% | 0 | 0.0 | 100.0% | 75.0% | 6 | 0 | 0.6 | 22.0 | failed 1 |
| Luna (decision sorter, 4.4.1) | 3/25 | 12.0% | 88.0% | 0 | 0.0 | 100.0% | 72.7% | 6 | 3 | 1.6 | 66.0 | below_cutoff 2, contract_park 1 |

A document goes to a person when its arm failed, gave no or an unknown class or no confidence, answered below its predicted class's cutoff, or (decision arms) parked it by the question set's contract. A misroute is a wrong class that continued unattended.

### Out of sample (17 documents)

Every arm without the 8 documents that the primary cutoffs of Luna (decision sorter, 4.4.1) were fitted on.

| Arm | To a person | Review rate | Reviews avoided vs all-human | Misroutes | Per 1k | Unattended class acc | Unattended subclass acc | Subclass wrong unattended | Avoidable reviews | Review hours | Hours per 1k | Reasons |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Haiku 5.5 (LLM sorter) | 11/17 | 64.7% | 35.3% | 0 | 0.0 | 100.0% | 100.0% | 0 | 7 | 2.8 | 162.7 | below_cutoff 11 |
| qwen3.7-flash (LLM sorter) | 0/17 | 0.0% | 100.0% | 0 | 0.0 | 100.0% | 88.2% | 2 | 0 | 0.0 | 0.0 | – |
| jev-1.14 (decision sorter, 4.4.1) | 1/17 | 5.9% | 94.1% | 0 | 0.0 | 100.0% | 75.0% | 4 | 0 | 0.6 | 32.4 | failed 1 |
| Luna (decision sorter, 4.4.1) | 0/17 | 0.0% | 100.0% | 0 | 0.0 | 100.0% | 76.5% | 4 | 0 | 0.0 | 0.0 | – |

A document goes to a person when its arm failed, gave no or an unknown class or no confidence, answered below its predicted class's cutoff, or (decision arms) parked it by the question set's contract. A misroute is a wrong class that continued unattended.

### Sensitivity cutoffs

| Arm | Set | To a person | Review rate | Misroutes | Unattended class acc | Source |
| --- | --- | --- | --- | --- | --- | --- |
| jev-1.14 (decision sorter, 4.4.1) | reviewer-3.3.0 | 1/25 | 4.0% | 0 | 100.0% | `reports/reviewer-calibration/reviewer-calibration-jev-1.14-v3.3.0.json` |
| jev-1.14 (decision sorter, 4.4.1) | sorter-role-4.4.0 | 1/25 | 4.0% | 0 | 100.0% | `reports/reviewer-calibration/reviewer-calibration-jev-1.14-sorter-v4.4.0.json` |

### Review change against the reference

| Arm | To a person (arm / reference) | Reduction | Share | Hours saved | Misroutes (arm / ref) |
| --- | --- | --- | --- | --- | --- |
| qwen3.7-flash (LLM sorter) | 2 / 19 | 17 | 89.5% | 5.7 | 0 / 0 |
| jev-1.14 (decision sorter, 4.4.1) | 1 / 19 | 18 | 94.7% | 6.2 | 0 / 0 |
| Luna (decision sorter, 4.4.1) | 3 / 19 | 16 | 84.2% | 5.1 | 0 / 0 |

## Review by truth class (primary cutoffs)

| Class | Haiku 5.5 (LLM sorter) | qwen3.7-flash (LLM sorter) | jev-1.14 (decision sorter, 4.4.1) | Luna (decision sorter, 4.4.1) |
| --- | --- | --- | --- | --- |
| contract | 5 / 0 / 0 | 0 / 5 / 0 | 1 / 4 / 0 | 0 / 5 / 0 |
| corporate_record | 3 / 2 / 0 | 0 / 5 / 0 | 0 / 5 / 0 | 0 / 5 / 0 |
| correspondence | 4 / 0 / 0 | 0 / 4 / 0 | 0 / 4 / 0 | 0 / 4 / 0 |
| insurance_claim | 0 / 4 / 0 | 0 / 4 / 0 | 0 / 4 / 0 | 0 / 4 / 0 |
| merger_agreement | 7 / 0 / 0 | 2 / 5 / 0 | 0 / 7 / 0 | 3 / 4 / 0 |

Cells: documents to a person / continued unattended / misroutes among them.

## One cutoff for every class

| Cutoff | Haiku 5.5 (LLM sorter) | qwen3.7-flash (LLM sorter) | jev-1.14 (decision sorter, 4.4.1) | Luna (decision sorter, 4.4.1) |
| --- | --- | --- | --- | --- |
| 0.00 | 0 to a person, 0 misroutes | 0 to a person, 0 misroutes | 1 to a person, 0 misroutes | 1 to a person, 0 misroutes |
| 0.50 | 0 to a person, 0 misroutes | 0 to a person, 0 misroutes | 1 to a person, 0 misroutes | 1 to a person, 0 misroutes |
| 0.60 | 0 to a person, 0 misroutes | 0 to a person, 0 misroutes | 1 to a person, 0 misroutes | 1 to a person, 0 misroutes |
| 0.70 | 0 to a person, 0 misroutes | 0 to a person, 0 misroutes | 1 to a person, 0 misroutes | 1 to a person, 0 misroutes |
| 0.80 | 0 to a person, 0 misroutes | 0 to a person, 0 misroutes | 2 to a person, 0 misroutes | 2 to a person, 0 misroutes |
| 0.85 | 2 to a person, 0 misroutes | 0 to a person, 0 misroutes | 3 to a person, 0 misroutes | 2 to a person, 0 misroutes |
| 0.90 | 2 to a person, 0 misroutes | 0 to a person, 0 misroutes | 5 to a person, 0 misroutes | 2 to a person, 0 misroutes |
| 0.95 | 15 to a person, 0 misroutes | 0 to a person, 0 misroutes | 6 to a person, 0 misroutes | 3 to a person, 0 misroutes |
| 0.98 | 25 to a person, 0 misroutes | 10 to a person, 0 misroutes | 8 to a person, 0 misroutes | 7 to a person, 0 misroutes |
| 0.99 | 25 to a person, 0 misroutes | 11 to a person, 0 misroutes | 9 to a person, 0 misroutes | 8 to a person, 0 misroutes |

## Class precision, recall and F1

| Class | Support | Haiku 5.5 (LLM sorter) P / R / F1 | qwen3.7-flash (LLM sorter) P / R / F1 | jev-1.14 (decision sorter, 4.4.1) P / R / F1 | Luna (decision sorter, 4.4.1) P / R / F1 |
| --- | --- | --- | --- | --- | --- |
| contract | 5 | 100.0% / 100.0% / 100.0% | 100.0% / 100.0% / 100.0% | 100.0% / 80.0% / 88.9% | 100.0% / 100.0% / 100.0% |
| corporate_record | 5 | 100.0% / 100.0% / 100.0% | 100.0% / 100.0% / 100.0% | 100.0% / 100.0% / 100.0% | 100.0% / 100.0% / 100.0% |
| correspondence | 4 | 100.0% / 100.0% / 100.0% | 100.0% / 100.0% / 100.0% | 100.0% / 100.0% / 100.0% | 100.0% / 100.0% / 100.0% |
| insurance_claim | 4 | 100.0% / 100.0% / 100.0% | 100.0% / 100.0% / 100.0% | 100.0% / 100.0% / 100.0% | 100.0% / 100.0% / 100.0% |
| merger_agreement | 7 | 100.0% / 100.0% / 100.0% | 100.0% / 100.0% / 100.0% | 100.0% / 100.0% / 100.0% | 100.0% / 100.0% / 100.0% |

## Class confusion

**Haiku 5.5 (LLM sorter)** (rows truth, columns predicted)

| Truth \ predicted | contract | corporate_record | correspondence | insurance_claim | merger_agreement |
| --- | --- | --- | --- | --- | --- |
| contract | 5 | 0 | 0 | 0 | 0 |
| corporate_record | 0 | 5 | 0 | 0 | 0 |
| correspondence | 0 | 0 | 4 | 0 | 0 |
| insurance_claim | 0 | 0 | 0 | 4 | 0 |
| merger_agreement | 0 | 0 | 0 | 0 | 7 |

**qwen3.7-flash (LLM sorter)** (rows truth, columns predicted)

| Truth \ predicted | contract | corporate_record | correspondence | insurance_claim | merger_agreement |
| --- | --- | --- | --- | --- | --- |
| contract | 5 | 0 | 0 | 0 | 0 |
| corporate_record | 0 | 5 | 0 | 0 | 0 |
| correspondence | 0 | 0 | 4 | 0 | 0 |
| insurance_claim | 0 | 0 | 0 | 4 | 0 |
| merger_agreement | 0 | 0 | 0 | 0 | 7 |

**jev-1.14 (decision sorter, 4.4.1)** (rows truth, columns predicted)

| Truth \ predicted | contract | corporate_record | correspondence | insurance_claim | merger_agreement | __failed__ |
| --- | --- | --- | --- | --- | --- | --- |
| contract | 4 | 0 | 0 | 0 | 0 | 1 |
| corporate_record | 0 | 5 | 0 | 0 | 0 | 0 |
| correspondence | 0 | 0 | 4 | 0 | 0 | 0 |
| insurance_claim | 0 | 0 | 0 | 4 | 0 | 0 |
| merger_agreement | 0 | 0 | 0 | 0 | 7 | 0 |

**Luna (decision sorter, 4.4.1)** (rows truth, columns predicted)

| Truth \ predicted | contract | corporate_record | correspondence | insurance_claim | merger_agreement |
| --- | --- | --- | --- | --- | --- |
| contract | 5 | 0 | 0 | 0 | 0 |
| corporate_record | 0 | 5 | 0 | 0 | 0 |
| correspondence | 0 | 0 | 4 | 0 | 0 |
| insurance_claim | 0 | 0 | 0 | 4 | 0 |
| merger_agreement | 0 | 0 | 0 | 0 | 7 |

## Subclass accuracy

| Class | Haiku 5.5 (LLM sorter) | qwen3.7-flash (LLM sorter) | jev-1.14 (decision sorter, 4.4.1) | Luna (decision sorter, 4.4.1) |
| --- | --- | --- | --- | --- |
| contract | 2/5 (40.0%; 40.0%) | 3/5 (60.0%; 60.0%) | 2/5 (40.0%; 50.0%) | 2/5 (40.0%; 40.0%) |
| corporate_record | 5/5 (100.0%; 100.0%) | 5/5 (100.0%; 100.0%) | 5/5 (100.0%; 100.0%) | 5/5 (100.0%; 100.0%) |
| correspondence | 3/4 (75.0%; 75.0%) | 4/4 (100.0%; 100.0%) | 2/4 (50.0%; 50.0%) | 3/4 (75.0%; 75.0%) |
| insurance_claim | 4/4 (100.0%; 100.0%) | 4/4 (100.0%; 100.0%) | 4/4 (100.0%; 100.0%) | 4/4 (100.0%; 100.0%) |
| merger_agreement | 1/7 (14.3%; 14.3%) | 5/7 (71.4%; 71.4%) | 5/7 (71.4%; 71.4%) | 5/7 (71.4%; 71.4%) |

Cells: correct / scored (accuracy; accuracy given the right class). Most frequent subclass errors:

- Haiku 5.5 (LLM sorter): contract: service → supply (1); contract: collaboration → other (1); contract: maintenance → license (1); correspondence: press_release → email (1); merger_agreement: all_stock → mixed_cash_stock (3); merger_agreement: other → mixed_cash_stock (2); merger_agreement: all_cash → mixed_cash_stock (1)
- qwen3.7-flash (LLM sorter): contract: service → supply (1); contract: maintenance → license (1); merger_agreement: other → mixed_cash_stock (1); merger_agreement: other → all_cash (1)
- jev-1.14 (decision sorter, 4.4.1): contract: service → maintenance (1); contract: maintenance → license (1); correspondence: meeting_request → notice (1); correspondence: press_release → email (1); merger_agreement: other → mixed_cash_stock (1); merger_agreement: other → all_cash (1)
- Luna (decision sorter, 4.4.1): contract: service → other (1); contract: service → maintenance (1); contract: maintenance → license (1); correspondence: meeting_request → notice (1); merger_agreement: other → mixed_cash_stock (1); merger_agreement: other → all_cash (1)

## Paired tests against the reference

| Arm | Δ class acc (95% CI) | Δ macro-F1 (95% CI) | Δ unit acc (95% CI) | McNemar class p | Macro-F1 permutation p | Non-inferior macro-F1 | Non-inferior unit |
| --- | --- | --- | --- | --- | --- | --- | --- |
| qwen3.7-flash (LLM sorter) | +0.0 (+0.0, +0.0) | +0.0 (+0.0, +0.0) | +12.0 (+0.0, +28.0) | 1.0000 | 1.0000 | False | False |
| jev-1.14 (decision sorter, 4.4.1) | -4.0 (-12.0, +0.0) | -2.2 (-10.0, +0.0) | +0.0 (-16.0, +16.0) | 1.0000 | 1.0000 | False | False |
| Luna (decision sorter, 4.4.1) | +0.0 (+0.0, +0.0) | +0.0 (+0.0, +0.0) | +4.0 (-12.0, +20.0) | 1.0000 | 1.0000 | False | False |

Δ is the arm minus the reference, Haiku 5.5 (LLM sorter). Non-inferiority margins: macro-F1 0.02, unit accuracy 0.04.

Cost claim: not made: n = 25, under 1,000 paired documents; no billed cost for: rb1-cmp1000-smoke-jev-1.14-v441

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
sorter arms: reference rb1-cmp1000-smoke-haiku-5.5, set (all paired), n=25, revision cb1e8c98
run                                          model                                 acc    mF1    sub   unit fail    ECE  floor  AUROC   p50ms   p95ms     $/1k     $/ok
rb1-cmp1000-smoke-haiku-5.5                  anthropic/claude-haiku-5.5          100.0  100.0   60.0   72.0    0  0.072  0.120      -    2331    4162 $26.3757  $0.0264
  rb1-cmp1000-smoke-haiku-5.5: macro-FPR 0.0  macro-FNR 0.0  accurate cost $0.6594 (provider)  run wall 8.3s
rb1-cmp1000-smoke-qwen3.7-flash              qwen/qwen3.7-flash                  100.0  100.0   84.0   84.0    0  0.021  0.059      -    2875   14210  $5.2472  $0.0052
  rb1-cmp1000-smoke-qwen3.7-flash: macro-FPR 0.0  macro-FNR 0.0  accurate cost $0.1312 (provider)  run wall 31.6s
rb1-cmp1000-smoke-jev-1.14-v441              typesafe/jev-1.14                    96.0   97.8   72.0   72.0    1  0.036  0.087      -     523    2401  $1.4367  $0.0015
  rb1-cmp1000-smoke-jev-1.14-v441: macro-FPR 0.0  macro-FNR 4.0  accurate cost $0.0359 (list_price)  run wall 3.8s
rb1-cmp1000-smoke-luna-v441                  openai/gpt-6-luna-decisions         100.0  100.0   76.0   76.0    0  0.023  0.057      -     584    1775  $4.2195  $0.0042
  rb1-cmp1000-smoke-luna-v441: macro-FPR 0.0  macro-FNR 0.0  accurate cost $0.1055 (provider)  run wall 3.1s
  rb1-cmp1000-smoke-haiku-5.5: 2 reviewed subclass correction(s) applied (SHF-013); on the Hub truth sub 52.0 unit 64.0
  rb1-cmp1000-smoke-qwen3.7-flash: 2 reviewed subclass correction(s) applied (SHF-013); on the Hub truth sub 76.0 unit 76.0
  rb1-cmp1000-smoke-jev-1.14-v441: 2 reviewed subclass correction(s) applied (SHF-013); on the Hub truth sub 68.0 unit 68.0
  rb1-cmp1000-smoke-luna-v441: 2 reviewed subclass correction(s) applied (SHF-013); on the Hub truth sub 72.0 unit 72.0
  rb1-cmp1000-smoke-haiku-5.5: to a person 23/25 (92.0), auto-routed acc 100.0, unit 100.0; reasons {'below_high_band': 23}
  rb1-cmp1000-smoke-qwen3.7-flash: to a person 7/25 (28.0), auto-routed acc 100.0, unit 88.9; reasons {'below_high_band': 7}
  rb1-cmp1000-smoke-jev-1.14-v441: to a person 0/24 (0.0), auto-routed acc 100.0, unit 75.0; reasons {}
  rb1-cmp1000-smoke-luna-v441: to a person 1/25 (4.0), auto-routed acc 100.0, unit 75.0; reasons {'document_form': 1}
runtime (compared documents)                 conc  active s   run s  latency s  docs/min  /worker  h/100k  speed-up
  rb1-cmp1000-smoke-haiku-5.5                    8       8.1     8.3       59.4       186     25.3     9.0      1.0x
  rb1-cmp1000-smoke-qwen3.7-flash                8      31.4    31.6      148.7        48     10.1    34.9      0.3x
  rb1-cmp1000-smoke-jev-1.14-v441                8       3.7     3.8       23.9       392     60.1     4.2      2.2x
  rb1-cmp1000-smoke-luna-v441                    8       3.0     3.1       22.1       502     68.0     3.3      2.7x
rb1-cmp1000-smoke-haiku-5.5: class precision / recall / F1 (support), macro P 100.0 R 100.0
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
  latency ms: mean 2376 p50 2331 p90 3711 p95 4162 p99 5367 max 5367
  subclass contract           2/5 (40.0), given class 40.0; top errors service->supply 1, collaboration->other 1, maintenance->license 1
  subclass corporate_record   5/5 (100.0), given class 100.0
  subclass correspondence     3/4 (75.0), given class 75.0; top errors press_release->email 1
  subclass insurance_claim    4/4 (100.0), given class 100.0
  subclass merger_agreement   1/7 (14.3), given class 14.3; top errors all_stock->mixed_cash_stock 3, other->mixed_cash_stock 2, all_cash->mixed_cash_stock 1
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
rb1-cmp1000-smoke-jev-1.14-v441: class precision / recall / F1 (support), macro P 100.0 R 96.0
  contract           P  100.0 R   80.0 F1   88.9 (5)
  corporate_record   P  100.0 R  100.0 F1  100.0 (5)
  correspondence     P  100.0 R  100.0 F1  100.0 (4)
  insurance_claim    P  100.0 R  100.0 F1  100.0 (4)
  merger_agreement   P  100.0 R  100.0 F1  100.0 (7)
  confusion (rows truth, columns predicted):   contract corporate_ correspond insurance_ merger_agr __failed__
  contract                                            4          0          0          0          0          1
  corporate_record                                    0          5          0          0          0          0
  correspondence                                      0          0          4          0          0          0
  insurance_claim                                     0          0          0          4          0          0
  merger_agreement                                    0          0          0          0          7          0
  latency ms: mean 958 p50 523 p90 1989 p95 2401 p99 3117 max 3117
  subclass contract           2/5 (40.0), given class 50.0; top errors service->maintenance 1, maintenance->license 1
  subclass corporate_record   5/5 (100.0), given class 100.0
  subclass correspondence     2/4 (50.0), given class 50.0; top errors meeting_request->notice 1, press_release->email 1
  subclass insurance_claim    4/4 (100.0), given class 100.0
  subclass merger_agreement   5/7 (71.4), given class 71.4; top errors other->mixed_cash_stock 1, other->all_cash 1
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
  latency ms: mean 883 p50 584 p90 1440 p95 1775 p99 2226 max 2226
  subclass contract           2/5 (40.0), given class 40.0; top errors service->other 1, service->maintenance 1, maintenance->license 1
  subclass corporate_record   5/5 (100.0), given class 100.0
  subclass correspondence     3/4 (75.0), given class 75.0; top errors meeting_request->notice 1
  subclass insurance_claim    4/4 (100.0), given class 100.0
  subclass merger_agreement   5/7 (71.4), given class 71.4; top errors other->mixed_cash_stock 1, other->all_cash 1
rb1-cmp1000-smoke-haiku-5.5 review at primary cutoffs: 19/25 to a person (76.0), 6 unattended (24.0 fewer reviews than all-human), est. 6.8 h (270.4 h/1k)
  unattended class acc 100.0, misroutes 0 (0.0/1k), subclass wrong 0, avoidable reviews 9; reasons {'below_cutoff': 19}
rb1-cmp1000-smoke-qwen3.7-flash review at primary cutoffs: 2/25 to a person (8.0), 23 unattended (92.0 fewer reviews than all-human), est. 1.1 h (44.0 h/1k)
  unattended class acc 100.0, misroutes 0 (0.0/1k), subclass wrong 4, avoidable reviews 2; reasons {'below_cutoff': 2}
rb1-cmp1000-smoke-jev-1.14-v441 review at primary cutoffs: 1/25 to a person (4.0), 24 unattended (96.0 fewer reviews than all-human), est. 0.6 h (22.0 h/1k)
  unattended class acc 100.0, misroutes 0 (0.0/1k), subclass wrong 6, avoidable reviews 0; reasons {'failed': 1}
rb1-cmp1000-smoke-jev-1.14-v441 review at reviewer-3.3.0 cutoffs: 1/25 to a person (4.0), 24 unattended (96.0 fewer reviews than all-human), est. 0.6 h (22.0 h/1k)
  unattended class acc 100.0, misroutes 0 (0.0/1k), subclass wrong 6, avoidable reviews 0; reasons {'failed': 1}
rb1-cmp1000-smoke-jev-1.14-v441 review at sorter-role-4.4.0 cutoffs: 1/25 to a person (4.0), 24 unattended (96.0 fewer reviews than all-human), est. 0.6 h (22.0 h/1k)
  unattended class acc 100.0, misroutes 0 (0.0/1k), subclass wrong 6, avoidable reviews 0; reasons {'failed': 1}
rb1-cmp1000-smoke-luna-v441 review at primary cutoffs: 3/25 to a person (12.0), 22 unattended (88.0 fewer reviews than all-human), est. 1.6 h (66.0 h/1k)
  unattended class acc 100.0, misroutes 0 (0.0/1k), subclass wrong 6, avoidable reviews 3; reasons {'below_cutoff': 2, 'contract_park': 1}
out of sample: 17 documents, leaving out the 8 a primary cutoff set was fitted on (rb1-cmp1000-smoke-luna-v441)
  rb1-cmp1000-smoke-haiku-5.5: 11/17 to a person (64.7), misroutes 0 (0.0/1k), unattended class acc 100.0
  rb1-cmp1000-smoke-qwen3.7-flash: 0/17 to a person (0.0), misroutes 0 (0.0/1k), unattended class acc 100.0
  rb1-cmp1000-smoke-jev-1.14-v441: 1/17 to a person (5.9), misroutes 0 (0.0/1k), unattended class acc 100.0
  rb1-cmp1000-smoke-luna-v441: 0/17 to a person (0.0), misroutes 0 (0.0/1k), unattended class acc 100.0
review vs reference, rb1-cmp1000-smoke-qwen3.7-flash: 2 vs 19 to a person (reduction 17, 89.5), misroutes 0 vs 0
review vs reference, rb1-cmp1000-smoke-jev-1.14-v441: 1 vs 19 to a person (reduction 18, 94.7), misroutes 0 vs 0
review vs reference, rb1-cmp1000-smoke-luna-v441: 3 vs 19 to a person (reduction 16, 84.2), misroutes 0 vs 0
rb1-cmp1000-smoke-haiku-5.5 one cutoff for every class (cutoff: to a person / misroutes): 0.00: 0/0  0.50: 0/0  0.60: 0/0  0.70: 0/0  0.80: 0/0  0.85: 2/0  0.90: 2/0  0.95: 15/0  0.98: 25/0  0.99: 25/0
rb1-cmp1000-smoke-qwen3.7-flash one cutoff for every class (cutoff: to a person / misroutes): 0.00: 0/0  0.50: 0/0  0.60: 0/0  0.70: 0/0  0.80: 0/0  0.85: 0/0  0.90: 0/0  0.95: 0/0  0.98: 10/0  0.99: 11/0
rb1-cmp1000-smoke-jev-1.14-v441 one cutoff for every class (cutoff: to a person / misroutes): 0.00: 1/0  0.50: 1/0  0.60: 1/0  0.70: 1/0  0.80: 2/0  0.85: 3/0  0.90: 5/0  0.95: 6/0  0.98: 8/0  0.99: 9/0
rb1-cmp1000-smoke-luna-v441 one cutoff for every class (cutoff: to a person / misroutes): 0.00: 1/0  0.50: 1/0  0.60: 1/0  0.70: 1/0  0.80: 2/0  0.85: 2/0  0.90: 2/0  0.95: 3/0  0.98: 7/0  0.99: 8/0

rb1-cmp1000-smoke-qwen3.7-flash minus rb1-cmp1000-smoke-haiku-5.5 (points; 95% paired bootstrap, B=2000, seed 20261118):
  class_accuracy      0.00  [0.00, 0.00]
  class_macro_f1      0.00  [0.00, 0.00]
  unit_accuracy      12.00  [0.00, 28.00]
  macro-F1 swap permutation p=1.0000; McNemar class b=0 c=0 p=1.0000; McNemar unit b=0 c=3 p=0.2500
  noninferiority_macro_f1  margin -2.0 pts: lower95 -13.72, p=1.0000 -> not shown (B worse on 0/25 docs); classes under 29 docs: {'contract': 5, 'corporate_record': 5, 'correspondence': 4, 'insurance_claim': 4}; exempt, under 29: {'merger_agreement': 7}
  noninferiority_unit      margin -4.0 pts: lower95 -11.17, p=0.2112 -> not shown (B worse on 0/25 docs)
  list-price cost per 1k docs $-21.1284 [$-35.5720, $-8.4483], lower-cost p=0.0005
  not a cost comparison yet (n = 25, under 1,000 paired documents; no billed cost for: rb1-cmp1000-smoke-jev-1.14-v441)
  stratum train_untuned  n=  15  acc 0.00  mF1 0.00  unit 13.33
  stratum tuned          n=  10  acc 0.00  mF1 0.00  unit 10.00

rb1-cmp1000-smoke-jev-1.14-v441 minus rb1-cmp1000-smoke-haiku-5.5 (points; 95% paired bootstrap, B=2000, seed 20261118):
  class_accuracy     -4.00  [-12.00, 0.00]
  class_macro_f1     -2.22  [-10.00, 0.00]
  unit_accuracy       0.00  [-16.00, 16.00]
  macro-F1 swap permutation p=1.0000; McNemar class b=1 c=0 p=1.0000; McNemar unit b=2 c=2 p=1.0000
  noninferiority_macro_f1  margin -2.0 pts: lower95 -20.35, p=1.0000 -> not shown (B worse on 1/25 docs); classes under 29 docs: {'contract': 5, 'corporate_record': 5, 'correspondence': 4, 'insurance_claim': 4}; exempt, under 29: {'merger_agreement': 7}
  noninferiority_unit      margin -4.0 pts: lower95 -25.05, p=0.9949 -> not shown (B worse on 2/25 docs)
  list-price cost per 1k docs $-24.9389 [$-43.3523, $-9.9150], lower-cost p=0.0005
  not a cost comparison yet (n = 25, under 1,000 paired documents; no billed cost for: rb1-cmp1000-smoke-jev-1.14-v441)
  stratum train_untuned  n=  15  acc -6.67  mF1 -4.00  unit -6.67
  stratum tuned          n=  10  acc 0.00  mF1 0.00  unit 10.00

rb1-cmp1000-smoke-luna-v441 minus rb1-cmp1000-smoke-haiku-5.5 (points; 95% paired bootstrap, B=2000, seed 20261118):
  class_accuracy      0.00  [0.00, 0.00]
  class_macro_f1      0.00  [0.00, 0.00]
  unit_accuracy       4.00  [-12.00, 20.00]
  macro-F1 swap permutation p=1.0000; McNemar class b=0 c=0 p=1.0000; McNemar unit b=2 c=3 p=1.0000
  noninferiority_macro_f1  margin -2.0 pts: lower95 -13.72, p=1.0000 -> not shown (B worse on 0/25 docs); classes under 29 docs: {'contract': 5, 'corporate_record': 5, 'correspondence': 4, 'insurance_claim': 4}; exempt, under 29: {'merger_agreement': 7}
  noninferiority_unit      margin -4.0 pts: lower95 -23.48, p=0.7404 -> not shown (B worse on 2/25 docs)
  list-price cost per 1k docs $-22.1561 [$-38.4624, $-8.3378], lower-cost p=0.0005
  not a cost comparison yet (n = 25, under 1,000 paired documents; no billed cost for: rb1-cmp1000-smoke-jev-1.14-v441)
  stratum train_untuned  n=  15  acc 0.00  mF1 0.00  unit 0.00
  stratum tuned          n=  10  acc 0.00  mF1 0.00  unit 10.00

H5 confirmatory family (Holm, alpha 0.05):
  rb1-cmp1000-smoke-qwen3.7-flash:noninferiority_macro_f1                raw 1.0000  holm 1.0000
  rb1-cmp1000-smoke-qwen3.7-flash:noninferiority_unit                    raw 0.2112  holm 1.0000
  rb1-cmp1000-smoke-qwen3.7-flash:lower_cost                             raw 0.0005  holm 0.0045
  rb1-cmp1000-smoke-jev-1.14-v441:noninferiority_macro_f1                raw 1.0000  holm 1.0000
  rb1-cmp1000-smoke-jev-1.14-v441:noninferiority_unit                    raw 0.9949  holm 1.0000
  rb1-cmp1000-smoke-jev-1.14-v441:lower_cost                             raw 0.0005  holm 0.0045
  rb1-cmp1000-smoke-luna-v441:noninferiority_macro_f1                    raw 1.0000  holm 1.0000
  rb1-cmp1000-smoke-luna-v441:noninferiority_unit                        raw 0.7404  holm 1.0000
  rb1-cmp1000-smoke-luna-v441:lower_cost                                 raw 0.0005  holm 0.0045
  rb1-cmp1000-smoke-qwen3.7-flash: not supported (noninferiority_macro_f1, noninferiority_unit)
  rb1-cmp1000-smoke-jev-1.14-v441: not supported (noninferiority_macro_f1, noninferiority_unit)
  rb1-cmp1000-smoke-luna-v441: not supported (noninferiority_macro_f1, noninferiority_unit)

cost-quality frontier (ordered by cost per 1k docs):
  not a cost comparison yet (n = 25, under 1,000 paired documents; no billed cost for: rb1-cmp1000-smoke-jev-1.14-v441)
  rb1-cmp1000-smoke-jev-1.14-v441              mF1 97.8 unit 72.0 $1.4367/1k  frontier
  rb1-cmp1000-smoke-luna-v441                  mF1 100.0 unit 76.0 $4.2195/1k  frontier
  rb1-cmp1000-smoke-qwen3.7-flash              mF1 100.0 unit 84.0 $5.2472/1k  frontier
  rb1-cmp1000-smoke-haiku-5.5                  mF1 100.0 unit 72.0 $26.3757/1k  dominated by rb1-cmp1000-smoke-qwen3.7-flash
```
