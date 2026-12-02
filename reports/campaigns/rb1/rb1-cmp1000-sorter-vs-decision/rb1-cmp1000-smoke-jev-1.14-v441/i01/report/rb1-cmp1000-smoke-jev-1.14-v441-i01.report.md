# Run report — `rb1-cmp1000-smoke-jev-1.14-v441-i01`

| | |
| --- | --- |
| campaign / experiment | `rb1` / `rb1-cmp1000` |
| run_id / iteration | `rb1-cmp1000-smoke-jev-1.14-v441` / `i01` |
| status | **done** |
| task / model | `sorter_reviewer` / `typesafe/jev-1.14` |
| spec_hash | `7a6d98b77a7720188ad8625b24f1fd2d7d17f88608dd7ba519cd528c5cf3333e` |
| started → finished | 2026-12-02T06:09:37.549+00:00 → 2026-12-02T06:09:41.361+00:00 |
| documents ok / failed / total | 24 / 1 / 25 |
| dataset | `Lucius-Morningstar/mailroom-dataset` @ `cb1e8c988bfd14bd2c6b425d0250a29ab391e8ea` (ground_truth/all) |
| source | [rb1-cmp1000-smoke-jev-1.14-v441-i01.report.json](rb1-cmp1000-smoke-jev-1.14-v441-i01.report.json) |

## Headline (run scorer, from the experiment log)

| metric | value |
| --- | --- |
| error_count | 1 |
| exact_match | 0.9600 |
| n | 25 |
| subclass_corrections_applied | 2 |
| subclass_match | 0.7200 |
| subclass_match_hub_truth | 0.6800 |
| subclass_scored | 25 |

## Subclass by truth class (SHF-013, reviewed corrections applied)

| class | n | correct | accuracy | Hub-truth accuracy |
| --- | --- | --- | --- | --- |
| contract | 5 | 2 | 0.4000 | 0.4000 |
| corporate_record | 5 | 5 | 1.0000 | 0.8000 |
| correspondence | 4 | 2 | 0.5000 | 0.5000 |
| insurance_claim | 4 | 4 | 1.0000 | 1.0000 |
| merger_agreement | 7 | 5 | 0.7143 | 0.7143 |

## Figures

Each figure's data is in [`analysis/rb1-cmp1000-smoke-jev-1.14-v441-i01.figure-data.csv`](../analysis/rb1-cmp1000-smoke-jev-1.14-v441-i01.figure-data.csv)

![Stacked bars per group: documents archived correct, parked, misarchived, unscored](../figures/rb1-cmp1000-smoke-jev-1.14-v441-i01.routing.svg)
![Strip plot of chosen-class probability for right and wrong forced answers](../figures/rb1-cmp1000-smoke-jev-1.14-v441-i01.confidence.svg)
![Strip plot of document-form probability on human forms per group, park line at 0.5](../figures/rb1-cmp1000-smoke-jev-1.14-v441-i01.form-mass.svg)
![Bar chart of subclass accuracy per truth class among archived documents](../figures/rb1-cmp1000-smoke-jev-1.14-v441-i01.subclass.svg)
![Scatter of latency against input tokens per document, log scales](../figures/rb1-cmp1000-smoke-jev-1.14-v441-i01.latency.svg)

## Cost and serving (serving renderer)

| metric | value |
| --- | --- |
| estimated_cost_usd | — |
| cost_per_document | — |
| cost_basis | — |
| wall_seconds | 3.812000 |
| prompt_tokens | 855192 |
| completion_tokens | 21554 |

## Caveats

- 1 of 25 documents failed (ok=false); they are in outputs/ with their error.
- docs/ config is the committed config today; the spec lock in logs/ is authoritative.
