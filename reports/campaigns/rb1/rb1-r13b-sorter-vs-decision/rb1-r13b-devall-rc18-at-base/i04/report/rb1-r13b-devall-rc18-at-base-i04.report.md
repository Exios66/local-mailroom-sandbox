# Run report — `rb1-r13b-devall-rc18-at-base-i04`

| | |
| --- | --- |
| campaign / experiment | `rb1` / `rb1-r13b` |
| run_id / iteration | `rb1-r13b-devall-rc18-at-base` / `i04` |
| status | **done** |
| task / model | `pipeline` / `qwen/qwen3.7-flash` |
| spec_hash | `28d531689d33669ffe4fe8e2e444bc577e376c0f81d37a6777b2a3919de2a78f` |
| started → finished | 2026-12-01T20:32:56.763+00:00 → 2026-12-01T20:51:09.606+00:00 |
| documents ok / failed / total | 76 / 2 / 78 |
| dataset | `Lucius-Morningstar/mailroom-dataset` @ `cb1e8c988bfd14bd2c6b425d0250a29ab391e8ea` (ground_truth/all) |
| source | [rb1-r13b-devall-rc18-at-base-i04.report.json](rb1-r13b-devall-rc18-at-base-i04.report.json) |

## Headline (run scorer, from the experiment log)

| metric | value |
| --- | --- |
| accuracy | 0.9744 |
| doc_type_accuracy | 0.9744 |
| error_count | 2 |
| exact_match | 0.9744 |
| f1_macro | 0.9818 |
| n | 78 |
| schema_valid_rate | 1.0000 |
| subclass_corrections_applied | 10 |

## Figures

Each figure's data is in [`analysis/rb1-r13b-devall-rc18-at-base-i04.figure-data.csv`](../analysis/rb1-r13b-devall-rc18-at-base-i04.figure-data.csv)

![Stacked bars per group: documents archived correct, parked, misarchived, unscored](../figures/rb1-r13b-devall-rc18-at-base-i04.routing.svg)
![Scatter of latency against input tokens per document, log scales](../figures/rb1-r13b-devall-rc18-at-base-i04.latency.svg)

## Cost and serving (serving renderer)

| metric | value |
| --- | --- |
| estimated_cost_usd | 1.117433 |
| cost_per_document | 0.014703 |
| cost_basis | token_price_estimate |
| wall_seconds | 1092.843000 |
| prompt_tokens | 12827896 |
| completion_tokens | 506217 |

## Caveats

- 2 of 78 documents failed (ok=false); they are in outputs/ with their error.
- Cost basis is `token_price_estimate` (from the serving renderer), not a provider invoice.
- docs/ config is the committed config today; the spec lock in logs/ is authoritative.
