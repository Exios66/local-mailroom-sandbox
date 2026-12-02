# Run report — `rb1-r13b-devall-rc18-at-ff-fl85c90-i04`

| | |
| --- | --- |
| campaign / experiment | `rb1` / `rb1-r13b` |
| run_id / iteration | `rb1-r13b-devall-rc18-at-ff-fl85c90` / `i04` |
| status | **done** |
| task / model | `pipeline` / `qwen/qwen3.7-flash` |
| spec_hash | `0f87a58522c1783dfa84892e1f8f8c5d8f9c97f2997bdafbf48bbffcd38a8912` |
| started → finished | 2026-12-01T20:32:56.732+00:00 → 2026-12-01T20:51:59.618+00:00 |
| documents ok / failed / total | 78 / 0 / 78 |
| dataset | `Lucius-Morningstar/mailroom-dataset` @ `cb1e8c988bfd14bd2c6b425d0250a29ab391e8ea` (ground_truth/all) |
| source | [rb1-r13b-devall-rc18-at-ff-fl85c90-i04.report.json](rb1-r13b-devall-rc18-at-ff-fl85c90-i04.report.json) |

## Headline (run scorer, from the experiment log)

| metric | value |
| --- | --- |
| accuracy | 1.0000 |
| doc_type_accuracy | 1.0000 |
| error_count | 0 |
| exact_match | 1.0000 |
| f1_macro | 1.0000 |
| n | 78 |
| schema_valid_rate | 1.0000 |
| subclass_corrections_applied | 10 |

## Figures

Each figure's data is in [`analysis/rb1-r13b-devall-rc18-at-ff-fl85c90-i04.figure-data.csv`](../analysis/rb1-r13b-devall-rc18-at-ff-fl85c90-i04.figure-data.csv)

![Stacked bars per group: documents archived correct, parked, misarchived, unscored](../figures/rb1-r13b-devall-rc18-at-ff-fl85c90-i04.routing.svg)
![Scatter of latency against input tokens per document, log scales](../figures/rb1-r13b-devall-rc18-at-ff-fl85c90-i04.latency.svg)

## Cost and serving (serving renderer)

| metric | value |
| --- | --- |
| estimated_cost_usd | 0.956579 |
| cost_per_document | 0.012264 |
| cost_basis | token_price_estimate |
| wall_seconds | 1142.886000 |
| prompt_tokens | 12628464 |
| completion_tokens | 559759 |

## Caveats

- Cost basis is `token_price_estimate` (from the serving renderer), not a provider invoice.
- docs/ config is the committed config today; the spec lock in logs/ is authoritative.
