# Run report — `rb1-r13b-dev25-rc17-cmp-jev-qwen-noretry-sr-js-i01`

| | |
| --- | --- |
| campaign / experiment | `rb1` / `rb1-r13b` |
| run_id / iteration | `rb1-r13b-dev25-rc17-cmp-jev-qwen-noretry-sr-js` / `i01` |
| status | **done** |
| task / model | `pipeline` / `qwen/qwen3.7-flash` |
| spec_hash | `855ba3e054fb82d3387aa321f61b43137253be86e04bb21f97d2c67abeb95e7a` |
| started → finished | 2026-12-01T07:37:08.663+00:00 → 2026-12-01T07:44:45.523+00:00 |
| documents ok / failed / total | 25 / 0 / 25 |
| dataset | `Lucius-Morningstar/mailroom-dataset` @ `cb1e8c988bfd14bd2c6b425d0250a29ab391e8ea` (ground_truth/all) |
| source | [rb1-r13b-dev25-rc17-cmp-jev-qwen-noretry-sr-js-i01.report.json](rb1-r13b-dev25-rc17-cmp-jev-qwen-noretry-sr-js-i01.report.json) |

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

Each figure's data is in [`analysis/rb1-r13b-dev25-rc17-cmp-jev-qwen-noretry-sr-js-i01.figure-data.csv`](../analysis/rb1-r13b-dev25-rc17-cmp-jev-qwen-noretry-sr-js-i01.figure-data.csv)

![Stacked bars per group: documents archived correct, parked, misarchived, unscored](../figures/rb1-r13b-dev25-rc17-cmp-jev-qwen-noretry-sr-js-i01.routing.svg)
![Scatter of latency against input tokens per document, log scales](../figures/rb1-r13b-dev25-rc17-cmp-jev-qwen-noretry-sr-js-i01.latency.svg)

## Cost and serving (serving renderer)

| metric | value |
| --- | --- |
| estimated_cost_usd | 0.079791 |
| cost_per_document | 0.003192 |
| cost_basis | token_price_estimate |
| wall_seconds | 2133.578000 |
| prompt_tokens | 1147205 |
| completion_tokens | 169754 |

## Caveats

- Cost basis is `token_price_estimate` (from the serving renderer), not a provider invoice.
- docs/ config is the committed config today; the spec lock in logs/ is authoritative.
