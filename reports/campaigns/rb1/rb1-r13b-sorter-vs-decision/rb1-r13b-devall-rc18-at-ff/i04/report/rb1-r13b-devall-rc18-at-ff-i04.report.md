# Run report — `rb1-r13b-devall-rc18-at-ff-i04`

| | |
| --- | --- |
| campaign / experiment | `rb1` / `rb1-r13b` |
| run_id / iteration | `rb1-r13b-devall-rc18-at-ff` / `i04` |
| status | **done** |
| task / model | `pipeline` / `qwen/qwen3.7-flash` |
| spec_hash | `49e0654308cf21e93b33c110f88f24bdc415ce249196c86aced9e86d02eb971a` |
| started → finished | 2026-12-01T20:32:56.782+00:00 → 2026-12-01T20:51:24.960+00:00 |
| documents ok / failed / total | 76 / 2 / 78 |
| dataset | `Lucius-Morningstar/mailroom-dataset` @ `cb1e8c988bfd14bd2c6b425d0250a29ab391e8ea` (ground_truth/all) |
| source | [rb1-r13b-devall-rc18-at-ff-i04.report.json](rb1-r13b-devall-rc18-at-ff-i04.report.json) |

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

Each figure's data is in [`analysis/rb1-r13b-devall-rc18-at-ff-i04.figure-data.csv`](../analysis/rb1-r13b-devall-rc18-at-ff-i04.figure-data.csv)

![Stacked bars per group: documents archived correct, parked, misarchived, unscored](../figures/rb1-r13b-devall-rc18-at-ff-i04.routing.svg)
![Scatter of latency against input tokens per document, log scales](../figures/rb1-r13b-devall-rc18-at-ff-i04.latency.svg)

## Cost and serving (serving renderer)

| metric | value |
| --- | --- |
| estimated_cost_usd | 0.980724 |
| cost_per_document | 0.012904 |
| cost_basis | token_price_estimate |
| wall_seconds | 1108.178000 |
| prompt_tokens | 12574556 |
| completion_tokens | 520340 |

## Caveats

- 2 of 78 documents failed (ok=false); they are in outputs/ with their error.
- Cost basis is `token_price_estimate` (from the serving renderer), not a provider invoice.
- docs/ config is the committed config today; the spec lock in logs/ is authoritative.
