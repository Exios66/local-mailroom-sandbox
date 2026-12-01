# Run report — `rb1-r13b-dev25-rc17-pipeline-qwen-jev-smoke-short-merger-i01`

| | |
| --- | --- |
| campaign / experiment | `rb1` / `rb1-r13b` |
| run_id / iteration | `rb1-r13b-dev25-rc17-pipeline-qwen-jev-smoke-short-merger` / `i01` |
| status | **done** |
| task / model | `pipeline` / `qwen/qwen3.7-flash` |
| spec_hash | `0a77e0ca5b2ab269016627e8fdb9485a17b804ec153b57464da4f328a13bd0f2` |
| started → finished | 2026-12-01T04:31:10.881+00:00 → 2026-12-01T04:35:04.614+00:00 |
| documents ok / failed / total | 25 / 0 / 25 |
| dataset | `Lucius-Morningstar/mailroom-dataset` @ `cb1e8c988bfd14bd2c6b425d0250a29ab391e8ea` (ground_truth/all) |
| source | [rb1-r13b-dev25-rc17-pipeline-qwen-jev-smoke-short-merger-i01.report.json](rb1-r13b-dev25-rc17-pipeline-qwen-jev-smoke-short-merger-i01.report.json) |

## Headline (run scorer, from the experiment log)

| metric | value |
| --- | --- |
| accuracy | 1.0000 |
| doc_type_accuracy | 1.0000 |
| error_count | 0 |
| exact_match | 1.0000 |
| f1_macro | 1.0000 |
| n | 25 |
| schema_valid_rate | 1.0000 |
| subclass_corrections_applied | 1 |

## Figures

Each figure's data is in [`analysis/rb1-r13b-dev25-rc17-pipeline-qwen-jev-smoke-short-merger-i01.figure-data.csv`](../analysis/rb1-r13b-dev25-rc17-pipeline-qwen-jev-smoke-short-merger-i01.figure-data.csv)

![Stacked bars per group: documents archived correct, parked, misarchived, unscored](../figures/rb1-r13b-dev25-rc17-pipeline-qwen-jev-smoke-short-merger-i01.routing.svg)
![Scatter of latency against input tokens per document, log scales](../figures/rb1-r13b-dev25-rc17-pipeline-qwen-jev-smoke-short-merger-i01.latency.svg)

## Cost and serving (serving renderer)

| metric | value |
| --- | --- |
| estimated_cost_usd | 0.082651 |
| cost_per_document | 0.003306 |
| cost_basis | token_price_estimate |
| wall_seconds | 233.733000 |
| prompt_tokens | 1602719 |
| completion_tokens | 92740 |

## Caveats

- Cost basis is `token_price_estimate` (from the serving renderer), not a provider invoice.
- docs/ config is the committed config today; the spec lock in logs/ is authoritative.
