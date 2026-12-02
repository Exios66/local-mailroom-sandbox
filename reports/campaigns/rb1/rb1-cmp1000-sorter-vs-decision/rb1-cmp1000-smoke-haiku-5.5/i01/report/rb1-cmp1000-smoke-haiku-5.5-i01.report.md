# Run report — `rb1-cmp1000-smoke-haiku-5.5-i01`

| | |
| --- | --- |
| campaign / experiment | `rb1` / `rb1-cmp1000` |
| run_id / iteration | `rb1-cmp1000-smoke-haiku-5.5` / `i01` |
| status | **done** |
| task / model | `isolated` / `anthropic/claude-haiku-5.5` |
| spec_hash | `29b538a7b0b3e05761e7a642ce787a3081892bdd84fad2d36595c99d4d376122` |
| started → finished | 2026-12-02T06:21:18.477+00:00 → 2026-12-02T06:21:26.729+00:00 |
| documents ok / failed / total | 25 / 0 / 25 |
| dataset | `Lucius-Morningstar/mailroom-dataset` @ `cb1e8c988bfd14bd2c6b425d0250a29ab391e8ea` (ground_truth/all) |
| source | [rb1-cmp1000-smoke-haiku-5.5-i01.report.json](rb1-cmp1000-smoke-haiku-5.5-i01.report.json) |

## Headline (run scorer, from the experiment log)

| metric | value |
| --- | --- |
| error_count | 0 |
| exact_match | 1.0000 |
| n | 25 |
| subclass_corrections_applied | 2 |
| subclass_match | 0.6000 |
| subclass_match_hub_truth | 0.5200 |
| subclass_scored | 25 |

## Subclass by truth class (SHF-013, reviewed corrections applied)

| class | n | correct | accuracy | Hub-truth accuracy |
| --- | --- | --- | --- | --- |
| contract | 5 | 2 | 0.4000 | 0.4000 |
| corporate_record | 5 | 5 | 1.0000 | 0.8000 |
| correspondence | 4 | 3 | 0.7500 | 0.5000 |
| insurance_claim | 4 | 4 | 1.0000 | 1.0000 |
| merger_agreement | 7 | 1 | 0.1429 | 0.1429 |

## Figures

Each figure's data is in [`analysis/rb1-cmp1000-smoke-haiku-5.5-i01.figure-data.csv`](../analysis/rb1-cmp1000-smoke-haiku-5.5-i01.figure-data.csv)

![Stacked bars per group: documents archived correct, parked, misarchived, unscored](../figures/rb1-cmp1000-smoke-haiku-5.5-i01.routing.svg)
![Strip plot of chosen-class probability for right and wrong forced answers](../figures/rb1-cmp1000-smoke-haiku-5.5-i01.confidence.svg)
![Bar chart of subclass accuracy per truth class among archived documents](../figures/rb1-cmp1000-smoke-haiku-5.5-i01.subclass.svg)
![Scatter of latency against input tokens per document, log scales](../figures/rb1-cmp1000-smoke-haiku-5.5-i01.latency.svg)

## Cost and serving (serving renderer)

| metric | value |
| --- | --- |
| estimated_cost_usd | 0.659389 |
| cost_per_document | 0.026376 |
| cost_basis | token_price_estimate |
| wall_seconds | 8.252000 |
| prompt_tokens | 1583504 |
| completion_tokens | 4538 |

## Caveats

- Cost basis is `token_price_estimate` (from the serving renderer), not a provider invoice.
- docs/ config is the committed config today; the spec lock in logs/ is authoritative.
