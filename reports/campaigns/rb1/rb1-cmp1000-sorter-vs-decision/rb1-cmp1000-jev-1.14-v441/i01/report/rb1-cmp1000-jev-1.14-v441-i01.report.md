# Run report — `rb1-cmp1000-jev-1.14-v441-i01`

| | |
| --- | --- |
| campaign / experiment | `rb1` / `rb1-cmp1000` |
| run_id / iteration | `rb1-cmp1000-jev-1.14-v441` / `i01` |
| status | **done** |
| task / model | `sorter_reviewer` / `typesafe/jev-1.14` |
| spec_hash | `06f4f1a2565e3777522b7d2c93ef9186534065c6e7e380a47def23d13364e0c4` |
| started → finished | 2026-12-02T06:23:15.720+00:00 → 2026-12-02T06:24:22.618+00:00 |
| documents ok / failed / total | 999 / 1 / 1000 |
| dataset | `Lucius-Morningstar/mailroom-dataset` @ `cb1e8c988bfd14bd2c6b425d0250a29ab391e8ea` (ground_truth/all) |
| source | [rb1-cmp1000-jev-1.14-v441-i01.report.json](rb1-cmp1000-jev-1.14-v441-i01.report.json) |

## Headline (run scorer, from the experiment log)

| metric | value |
| --- | --- |
| error_count | 1 |
| exact_match | 0.9770 |
| n | 1000 |
| subclass_corrections_applied | 119 |
| subclass_match | 0.8490 |
| subclass_match_hub_truth | 0.7800 |
| subclass_scored | 1000 |

## Subclass by truth class (SHF-013, reviewed corrections applied)

| class | n | correct | accuracy | Hub-truth accuracy |
| --- | --- | --- | --- | --- |
| contract | 247 | 217 | 0.8785 | 0.8664 |
| corporate_record | 164 | 152 | 0.9268 | 0.8476 |
| correspondence | 251 | 165 | 0.6574 | 0.4542 |
| insurance_claim | 279 | 273 | 0.9785 | 0.9785 |
| merger_agreement | 59 | 42 | 0.7119 | 0.6780 |

## Figures

Each figure's data is in [`analysis/rb1-cmp1000-jev-1.14-v441-i01.figure-data.csv`](../analysis/rb1-cmp1000-jev-1.14-v441-i01.figure-data.csv)

![Stacked bars per group: documents archived correct, parked, misarchived, unscored](../figures/rb1-cmp1000-jev-1.14-v441-i01.routing.svg)
![Strip plot of chosen-class probability for right and wrong forced answers](../figures/rb1-cmp1000-jev-1.14-v441-i01.confidence.svg)
![Step line of error rate among archived documents against coverage, run routing marked](../figures/rb1-cmp1000-jev-1.14-v441-i01.risk-coverage.svg)
![Strip plot of document-form probability on human forms per group, park line at 0.5](../figures/rb1-cmp1000-jev-1.14-v441-i01.form-mass.svg)
![Bar chart of how many documents each park rule fired on](../figures/rb1-cmp1000-jev-1.14-v441-i01.park-reasons.svg)
![Bar chart of subclass accuracy per truth class among archived documents](../figures/rb1-cmp1000-jev-1.14-v441-i01.subclass.svg)
![Scatter of latency against input tokens per document, log scales](../figures/rb1-cmp1000-jev-1.14-v441-i01.latency.svg)

## Cost and serving (serving renderer)

| metric | value |
| --- | --- |
| estimated_cost_usd | — |
| cost_per_document | — |
| cost_basis | — |
| wall_seconds | 66.898000 |
| prompt_tokens | 12367531 |
| completion_tokens | 897233 |

## Caveats

- 1 of 1000 documents failed (ok=false); they are in outputs/ with their error.
- docs/ config is the committed config today; the spec lock in logs/ is authoritative.
