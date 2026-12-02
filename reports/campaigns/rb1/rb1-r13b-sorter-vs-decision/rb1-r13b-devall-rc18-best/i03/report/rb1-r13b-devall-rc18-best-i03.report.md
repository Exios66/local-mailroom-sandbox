# Run report — `rb1-r13b-devall-rc18-best-i03`

| | |
| --- | --- |
| campaign / experiment | `rb1` / `rb1-r13b` |
| run_id / iteration | `rb1-r13b-devall-rc18-best` / `i03` |
| status | **done** |
| task / model | `pipeline` / `qwen/qwen3.7-flash` |
| spec_hash | `b75b371fb6b51847858e44724cda37363b922eccceaaca3c6447877ec7dc5ad1` |
| started → finished | 2026-12-02T00:58:12.564+00:00 → 2026-12-02T01:19:01.538+00:00 |
| documents ok / failed / total | 78 / 0 / 78 |
| dataset | `Lucius-Morningstar/mailroom-dataset` @ `cb1e8c988bfd14bd2c6b425d0250a29ab391e8ea` (ground_truth/all) |
| source | [rb1-r13b-devall-rc18-best-i03.report.json](rb1-r13b-devall-rc18-best-i03.report.json) |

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

Each figure's data is in [`analysis/rb1-r13b-devall-rc18-best-i03.figure-data.csv`](../analysis/rb1-r13b-devall-rc18-best-i03.figure-data.csv)

![Stacked bars per group: documents archived correct, parked, misarchived, unscored](../figures/rb1-r13b-devall-rc18-best-i03.routing.svg)
![Scatter of latency against input tokens per document, log scales](../figures/rb1-r13b-devall-rc18-best-i03.latency.svg)

## Cost and serving (serving renderer)

| metric | value |
| --- | --- |
| estimated_cost_usd | 1.168930 |
| cost_per_document | 0.014986 |
| cost_basis | token_price_estimate |
| wall_seconds | 1248.974000 |
| prompt_tokens | 12832145 |
| completion_tokens | 526884 |

## Caveats

- Cost basis is `token_price_estimate` (from the serving renderer), not a provider invoice.
- docs/ config is the committed config today; the spec lock in logs/ is authoritative.
