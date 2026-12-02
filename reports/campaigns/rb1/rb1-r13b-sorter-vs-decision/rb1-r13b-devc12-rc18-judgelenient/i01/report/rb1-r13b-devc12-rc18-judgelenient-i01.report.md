# Run report — `rb1-r13b-devc12-rc18-judgelenient-i01`

| | |
| --- | --- |
| campaign / experiment | `rb1` / `rb1-r13b` |
| run_id / iteration | `rb1-r13b-devc12-rc18-judgelenient` / `i01` |
| status | **done** |
| task / model | `pipeline` / `qwen/qwen3.7-flash` |
| spec_hash | `d9343a3898059ba525189a33e3a7905cce8c7444b5561e2f801d1673dcf346e9` |
| started → finished | 2026-12-02T03:24:07.639+00:00 → 2026-12-02T03:29:20.370+00:00 |
| documents ok / failed / total | 12 / 0 / 12 |
| dataset | `Lucius-Morningstar/mailroom-dataset` @ `cb1e8c988bfd14bd2c6b425d0250a29ab391e8ea` (ground_truth/all) |
| source | [rb1-r13b-devc12-rc18-judgelenient-i01.report.json](rb1-r13b-devc12-rc18-judgelenient-i01.report.json) |

## Headline (run scorer, from the experiment log)

| metric | value |
| --- | --- |
| accuracy | 1.0000 |
| doc_type_accuracy | 1.0000 |
| error_count | 0 |
| exact_match | 1.0000 |
| f1_macro | 1.0000 |
| n | 12 |
| schema_valid_rate | 1.0000 |
| subclass_corrections_applied | 0 |

## Figures

Each figure's data is in [`analysis/rb1-r13b-devc12-rc18-judgelenient-i01.figure-data.csv`](../analysis/rb1-r13b-devc12-rc18-judgelenient-i01.figure-data.csv)

![Stacked bars per group: documents archived correct, parked, misarchived, unscored](../figures/rb1-r13b-devc12-rc18-judgelenient-i01.routing.svg)
![Scatter of latency against input tokens per document, log scales](../figures/rb1-r13b-devc12-rc18-judgelenient-i01.latency.svg)

## Cost and serving (serving renderer)

| metric | value |
| --- | --- |
| estimated_cost_usd | 0.096102 |
| cost_per_document | 0.008008 |
| cost_basis | token_price_estimate |
| wall_seconds | 312.731000 |
| prompt_tokens | 1269482 |
| completion_tokens | 140266 |

## Caveats

- Cost basis is `token_price_estimate` (from the serving renderer), not a provider invoice.
- docs/ config is the committed config today; the spec lock in logs/ is authoritative.
