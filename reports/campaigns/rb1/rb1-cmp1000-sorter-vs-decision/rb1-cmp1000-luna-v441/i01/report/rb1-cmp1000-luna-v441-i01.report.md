# Run report — `rb1-cmp1000-luna-v441-i01`

| | |
| --- | --- |
| campaign / experiment | `rb1` / `rb1-cmp1000` |
| run_id / iteration | `rb1-cmp1000-luna-v441` / `i01` |
| status | **done** |
| task / model | `sorter_reviewer` / `openai/gpt-6-luna-decisions` |
| spec_hash | `0e827807b246f3ab9cc078ad92ee7c1e473a08d8ca0c5d79b3e54015cb3fd7f3` |
| started → finished | 2026-12-02T06:25:46.963+00:00 → 2026-12-02T06:27:00.307+00:00 |
| documents ok / failed / total | 1000 / 0 / 1000 |
| dataset | `Lucius-Morningstar/mailroom-dataset` @ `cb1e8c988bfd14bd2c6b425d0250a29ab391e8ea` (ground_truth/all) |
| source | [rb1-cmp1000-luna-v441-i01.report.json](rb1-cmp1000-luna-v441-i01.report.json) |

## Headline (run scorer, from the experiment log)

| metric | value |
| --- | --- |
| error_count | 0 |
| exact_match | 0.9760 |
| n | 1000 |
| subclass_corrections_applied | 119 |
| subclass_match | 0.8430 |
| subclass_match_hub_truth | 0.7620 |
| subclass_scored | 1000 |

## Subclass by truth class (SHF-013, reviewed corrections applied)

| class | n | correct | accuracy | Hub-truth accuracy |
| --- | --- | --- | --- | --- |
| contract | 247 | 211 | 0.8543 | 0.8421 |
| corporate_record | 164 | 151 | 0.9207 | 0.8415 |
| correspondence | 251 | 165 | 0.6574 | 0.4064 |
| insurance_claim | 279 | 277 | 0.9928 | 0.9928 |
| merger_agreement | 59 | 39 | 0.6610 | 0.6271 |

## Figures

Each figure's data is in [`analysis/rb1-cmp1000-luna-v441-i01.figure-data.csv`](../analysis/rb1-cmp1000-luna-v441-i01.figure-data.csv)

![Stacked bars per group: documents archived correct, parked, misarchived, unscored](../figures/rb1-cmp1000-luna-v441-i01.routing.svg)
![Strip plot of chosen-class probability for right and wrong forced answers](../figures/rb1-cmp1000-luna-v441-i01.confidence.svg)
![Step line of error rate among archived documents against coverage, run routing marked](../figures/rb1-cmp1000-luna-v441-i01.risk-coverage.svg)
![Strip plot of document-form probability on human forms per group, park line at 0.5](../figures/rb1-cmp1000-luna-v441-i01.form-mass.svg)
![Bar chart of how many documents each park rule fired on](../figures/rb1-cmp1000-luna-v441-i01.park-reasons.svg)
![Bar chart of subclass accuracy per truth class among archived documents](../figures/rb1-cmp1000-luna-v441-i01.subclass.svg)
![Scatter of latency against input tokens per document, log scales](../figures/rb1-cmp1000-luna-v441-i01.latency.svg)

## Cost and serving (serving renderer)

| metric | value |
| --- | --- |
| estimated_cost_usd | 1.248386 |
| cost_per_document | 0.001248 |
| cost_basis | token_price_estimate |
| wall_seconds | 73.344000 |
| prompt_tokens | 12483864 |
| completion_tokens | — |

## Caveats

- Cost basis is `token_price_estimate` (from the serving renderer), not a provider invoice.
- docs/ config is the committed config today; the spec lock in logs/ is authoritative.
