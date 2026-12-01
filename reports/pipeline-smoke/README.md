# Versioned pipeline smoke evidence

This dedicated log preserves measured pipeline diagnostics separately from the
campaign overview. Layout: `<overlay>/<run-id>/i01/`. Every run uses the rc17
25-document development draw, including only its shortest parent-sample merger.
The original smoke and fresh comparison arms are distinct immutable records.

Each iteration contains the campaign's portable settings, prompt and source locks,
scores, predictions, traces, timing, cost summaries and figures. Additional files
are `performance-log.json` (revision, all runtime parameters, effective per-class
settings, patch identities, source-artifact hashes, per-document attempts and
field scores), `gate.json`, `gate.md`, and the verified `served.jsonl` ledger.
Raw runtime source logs remain under `data/runtime/runs/<run-id>/`; their hashes
in the performance log let local debugging detect changed evidence.

Build the production gate and canonical campaign report, then archive once:

```bash
.venv/bin/sandbox run gate --run-id RUN_ID
.venv/bin/sandbox report build --run RUN_ID
.venv/bin/python scripts/pipeline_smoke_comparison.py archive --run RUN_ID --out reports/pipeline-smoke
```

Existing iteration directories are never overwritten by the archive command.
Use a fresh run ID for changed settings, models, document bytes or overlay.
Do not change old locks or rescore old runs in place. Runtime durations, effective
parameters and provider-reported costs are observations, not cap estimates.

The comparison's aggregate `comparison-v1.json` and narrative live beneath its
overlay folder. Threshold curves are exploratory development diagnostics only;
they neither replay the whole graph nor authorize relaxed production gates.
