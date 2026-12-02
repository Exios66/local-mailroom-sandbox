# Run report — `rb1-cmp1000-smoke-luna-v441-i01`

| | |
| --- | --- |
| campaign / experiment | `rb1` / `rb1-cmp1000` |
| run_id / iteration | `rb1-cmp1000-smoke-luna-v441` / `i01` |
| status | **done** |
| task / model | `sorter_reviewer` / `openai/gpt-6-luna-decisions` |
| spec_hash | `c8a0fdda17ff218a973e9dc5a6dd283c0ffb74e38756130353956648922d9f1e` |
| started → finished | 2026-12-02T06:09:51.349+00:00 → 2026-12-02T06:09:54.472+00:00 |
| documents ok / failed / total | 25 / 0 / 25 |
| dataset | `Lucius-Morningstar/mailroom-dataset` @ `cb1e8c988bfd14bd2c6b425d0250a29ab391e8ea` (ground_truth/all) |
| source | [rb1-cmp1000-smoke-luna-v441-i01.report.json](rb1-cmp1000-smoke-luna-v441-i01.report.json) |

## Headline (run scorer, from the experiment log)

| metric | value |
| --- | --- |
| error_count | 0 |
| exact_match | 0.9600 |
| n | 25 |
| subclass_corrections_applied | 2 |
| subclass_match | 0.7200 |
| subclass_match_hub_truth | 0.6800 |
| subclass_scored | 25 |

## Subclass by truth class (SHF-013, reviewed corrections applied)

| class | n | correct | accuracy | Hub-truth accuracy |
| --- | --- | --- | --- | --- |
| contract | 5 | 2 | 0.4000 | 0.4000 |
| corporate_record | 5 | 5 | 1.0000 | 0.8000 |
| correspondence | 4 | 3 | 0.7500 | 0.7500 |
| insurance_claim | 4 | 4 | 1.0000 | 1.0000 |
| merger_agreement | 7 | 4 | 0.5714 | 0.5714 |

## Figures

Each figure's data is in [`analysis/rb1-cmp1000-smoke-luna-v441-i01.figure-data.csv`](../analysis/rb1-cmp1000-smoke-luna-v441-i01.figure-data.csv)

![Stacked bars per group: documents archived correct, parked, misarchived, unscored](../figures/rb1-cmp1000-smoke-luna-v441-i01.routing.svg)
![Strip plot of chosen-class probability for right and wrong forced answers](../figures/rb1-cmp1000-smoke-luna-v441-i01.confidence.svg)
![Strip plot of document-form probability on human forms per group, park line at 0.5](../figures/rb1-cmp1000-smoke-luna-v441-i01.form-mass.svg)
![Bar chart of how many documents each park rule fired on](../figures/rb1-cmp1000-smoke-luna-v441-i01.park-reasons.svg)
![Bar chart of subclass accuracy per truth class among archived documents](../figures/rb1-cmp1000-smoke-luna-v441-i01.subclass.svg)
![Scatter of latency against input tokens per document, log scales](../figures/rb1-cmp1000-smoke-luna-v441-i01.latency.svg)

## Cost and serving (serving renderer)

| metric | value |
| --- | --- |
| estimated_cost_usd | 0.105488 |
| cost_per_document | 0.004220 |
| cost_basis | token_price_estimate |
| wall_seconds | 3.123000 |
| prompt_tokens | 1054879 |
| completion_tokens | — |

## Caveats

- Cost basis is `token_price_estimate` (from the serving renderer), not a provider invoice.
- docs/ config is the committed config today; the spec lock in logs/ is authoritative.
