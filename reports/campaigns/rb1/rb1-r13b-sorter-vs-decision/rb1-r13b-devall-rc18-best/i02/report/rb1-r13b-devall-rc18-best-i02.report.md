# Run report — `rb1-r13b-devall-rc18-best-i02`

| | |
| --- | --- |
| campaign / experiment | `rb1` / `rb1-r13b` |
| run_id / iteration | `rb1-r13b-devall-rc18-best` / `i02` |
| status | **failed** |
| task / model | `pipeline` / `qwen/qwen3.7-flash` |
| spec_hash | `b75b371fb6b51847858e44724cda37363b922eccceaaca3c6447877ec7dc5ad1` |
| started → finished | 2026-12-01T23:03:06.385+00:00 → 2026-12-01T23:20:14.349+00:00 |
| documents ok / failed / total | 78 / 0 / 78 |
| dataset | `Lucius-Morningstar/mailroom-dataset` @ `cb1e8c988bfd14bd2c6b425d0250a29ab391e8ea` (ground_truth/all) |
| source | [rb1-r13b-devall-rc18-best-i02.report.json](rb1-r13b-devall-rc18-best-i02.report.json) |

## Headline (run scorer, from the experiment log)

Not recorded: no experiment-log record matches this generation. Nothing is recomputed here.

## Figures

Each figure's data is in [`analysis/rb1-r13b-devall-rc18-best-i02.figure-data.csv`](../analysis/rb1-r13b-devall-rc18-best-i02.figure-data.csv)

![Stacked bars per group: documents archived correct, parked, misarchived, unscored](../figures/rb1-r13b-devall-rc18-best-i02.routing.svg)
![Scatter of latency against input tokens per document, log scales](../figures/rb1-r13b-devall-rc18-best-i02.latency.svg)

## Cost and serving (serving renderer)

| metric | value |
| --- | --- |
| estimated_cost_usd | — |
| cost_per_document | — |
| cost_basis | — |
| wall_seconds | 1027.964000 |
| prompt_tokens | 1049367 |
| completion_tokens | 156129 |

## Caveats

- Archived generation (archive-20261202T005754Z-741c0468): superseded by a forced re-lock of the same run_id.
- Run state is `failed`, not `done`: results are partial.
- No experiment-log record matches this generation: headline scores are not recorded (never recomputed here).
- docs/ config is the committed config today; the spec lock in logs/ is authoritative.
