# Run report — `rb1-r13b-dev25-rc17-cmp-jev-qwen-noretry-i02`

| | |
| --- | --- |
| campaign / experiment | `rb1` / `rb1-r13b` |
| run_id / iteration | `rb1-r13b-dev25-rc17-cmp-jev-qwen-noretry` / `i02` |
| status | **done** |
| task / model | `pipeline` / `qwen/qwen3.7-flash` |
| spec_hash | `46598d6b96baab01b7c1d19f8a2f4184481aa28adc0c59c270374031ad031647` |
| started → finished | 2026-12-01T06:39:35.229+00:00 → 2026-12-01T06:42:15.740+00:00 |
| documents ok / failed / total | 25 / 0 / 25 |
| dataset | `Lucius-Morningstar/mailroom-dataset` @ `cb1e8c988bfd14bd2c6b425d0250a29ab391e8ea` (ground_truth/all) |
| source | [rb1-r13b-dev25-rc17-cmp-jev-qwen-noretry-i02.report.json](rb1-r13b-dev25-rc17-cmp-jev-qwen-noretry-i02.report.json) |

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

Each figure's data is in [`analysis/rb1-r13b-dev25-rc17-cmp-jev-qwen-noretry-i02.figure-data.csv`](../analysis/rb1-r13b-dev25-rc17-cmp-jev-qwen-noretry-i02.figure-data.csv)

![Stacked bars per group: documents archived correct, parked, misarchived, unscored](../figures/rb1-r13b-dev25-rc17-cmp-jev-qwen-noretry-i02.routing.svg)
![Scatter of latency against input tokens per document, log scales](../figures/rb1-r13b-dev25-rc17-cmp-jev-qwen-noretry-i02.latency.svg)

## Cost and serving (serving renderer)

| metric | value |
| --- | --- |
| estimated_cost_usd | 0.070068 |
| cost_per_document | 0.002803 |
| cost_basis | token_price_estimate |
| wall_seconds | 160.511000 |
| prompt_tokens | 1144249 |
| completion_tokens | 70683 |

## Caveats

- Cost basis is `token_price_estimate` (from the serving renderer), not a provider invoice.
- docs/ config is the committed config today; the spec lock in logs/ is authoritative.
