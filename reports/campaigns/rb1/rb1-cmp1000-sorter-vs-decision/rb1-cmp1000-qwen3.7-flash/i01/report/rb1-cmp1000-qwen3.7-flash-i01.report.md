# Run report — `rb1-cmp1000-qwen3.7-flash-i01`

| | |
| --- | --- |
| campaign / experiment | `rb1` / `rb1-cmp1000` |
| run_id / iteration | `rb1-cmp1000-qwen3.7-flash` / `i01` |
| status | **done** |
| task / model | `isolated` / `qwen/qwen3.7-flash` |
| spec_hash | `50942cc98ba0bd7d9b1b041ebcba0598be7b0ae323a60c5d8425888c61b460ee` |
| started → finished | 2026-12-02T06:30:11.905+00:00 → 2026-12-02T06:35:46.720+00:00 |
| documents ok / failed / total | 1000 / 0 / 1000 |
| dataset | `Lucius-Morningstar/mailroom-dataset` @ `cb1e8c988bfd14bd2c6b425d0250a29ab391e8ea` (ground_truth/all) |
| source | [rb1-cmp1000-qwen3.7-flash-i01.report.json](rb1-cmp1000-qwen3.7-flash-i01.report.json) |

## Headline (run scorer, from the experiment log)

| metric | value |
| --- | --- |
| error_count | 0 |
| exact_match | 0.9980 |
| n | 1000 |
| subclass_corrections_applied | 119 |
| subclass_match | 0.8900 |
| subclass_match_hub_truth | 0.8030 |
| subclass_scored | 1000 |

## Subclass by truth class (SHF-013, reviewed corrections applied)

| class | n | correct | accuracy | Hub-truth accuracy |
| --- | --- | --- | --- | --- |
| contract | 247 | 215 | 0.8704 | 0.8583 |
| corporate_record | 164 | 163 | 0.9939 | 0.8720 |
| correspondence | 251 | 192 | 0.7649 | 0.5179 |
| insurance_claim | 279 | 279 | 1.0000 | 1.0000 |
| merger_agreement | 59 | 41 | 0.6949 | 0.6610 |

## Figures

Each figure's data is in [`analysis/rb1-cmp1000-qwen3.7-flash-i01.figure-data.csv`](../analysis/rb1-cmp1000-qwen3.7-flash-i01.figure-data.csv)

![Stacked bars per group: documents archived correct, parked, misarchived, unscored](../figures/rb1-cmp1000-qwen3.7-flash-i01.routing.svg)
![Strip plot of chosen-class probability for right and wrong forced answers](../figures/rb1-cmp1000-qwen3.7-flash-i01.confidence.svg)
![Step line of error rate among archived documents against coverage, run routing marked](../figures/rb1-cmp1000-qwen3.7-flash-i01.risk-coverage.svg)
![Bar chart of subclass accuracy per truth class among archived documents](../figures/rb1-cmp1000-qwen3.7-flash-i01.subclass.svg)
![Scatter of latency against input tokens per document, log scales](../figures/rb1-cmp1000-qwen3.7-flash-i01.latency.svg)

## Cost and serving (serving renderer)

| metric | value |
| --- | --- |
| estimated_cost_usd | 0.827555 |
| cost_per_document | 0.000828 |
| cost_basis | token_price_estimate |
| wall_seconds | 334.815000 |
| prompt_tokens | 12192288 |
| completion_tokens | 102268 |

## Caveats

- Cost basis is `token_price_estimate` (from the serving renderer), not a provider invoice.
- docs/ config is the committed config today; the spec lock in logs/ is authoritative.
