# Experiment naming: run ids, configs and report files

A run id names one paid or offline run, its runtime directory (`data/runtime/runs/<run_id>/`), its
ledger row and its report files. Every report path below contains either the run id or a stem that
only one run can own, so a new run never overwrites another run's report. The first line of every
dated report names its run id, so `grep -rl` on the run id finds a run's files (see
[Finding a run](#finding-a-run)).

## Run ids

`spec.py` accepts `[A-Za-z0-9][A-Za-z0-9._-]{0,63}`: at most 64 characters. Build the id from
lowercase parts, most general first:

```text
<kind>-<subject>-<labels>-<arm>[-r<N>]
```

| Part | Meaning | Examples |
| --- | --- | --- |
| `kind` | What the run is for | `ab` (paired prompt or model A/B), `calib`, `live-smoke`, `production-slice`, `pipeline`, `runbook-pi` |
| `subject` | The agent, class or study | `contracts-condensed`, `sorter-high-flash`, `qwen-flash-25-fit` |
| `labels` | The label cut the run scores against | `rc13` (`staged_overlay: 9.3.1-rc.13`); leave it out only where the kind fixes the labels |
| `arm` | One arm of a comparison; the baseline arm is named after its prompt too | `v33arm` (the deployed baseline), `v3arm` |
| `-r<N>` | A re-run of the same spec with a new id | `-r2` |

Examples: `ab-contracts-condensed-rc13-v3arm`, `production-slice-0100-r3`,
`calib-sorter-high-flash`.

Rules:

- **Never reuse a run id for a different spec.** Preflight refuses a changed spec on an existing
  id (`drift_refused`). Do not `--force` it; that would replace the locked evidence. Give the run a
  new id (`-r<N>`) instead.
- **One config file per arm.** The config is `config/runs/<run_id without -r<N>>.yaml`, or
  `config/runs/production/<slice>.yaml` for the slices. A re-run keeps the file and changes only
  its `run_id` to the next `-r<N>`; the ledger row records which id ran. Every arm of an A/B has
  its own file.
- **Name the label cut.** A run on another cut cannot be paired with this one, so the id says which
  cut it used. An arm re-scored on a newer cut keeps its id; `sandbox rescore` writes
  `<run_id>.rescore-<label>` (for example `.rescore-rc13`).

## Report files

Runs that belong to no ticket land under `reports/<local date>/<class folder>/`
(`job/dated_reports.py`), with a stem by engine:

| Engine | Stem | Example |
| --- | --- | --- |
| Hosted API (`engine.kind: openrouter`) | `RUN-<n>-<CLASS>-API-C<concurrency>-<run_id>` | `RUN-30-CONTRACTS-API-C4-ab-contracts-condensed-rc13-v3arm` |
| GPU cell (Modal or local vLLM) | `RUN-<n>-<CLASS>-<QUANT>-<replicas>L4-C<concurrency>[-R<N>\|-RETRY\|-C<k>K]` | `RUN-30-CONTRACTS-AWQ-1L4-C16-R2` |

Each stem has three files: `<stem>-REPORT.md`, `<stem>-SERVING.md` and `<stem>.serving.json`. The
machine-readable serving export is also written as
`reports/serving/<local date>/<class folder>/<run_id>.serving.json`.

A GPU stem names a cell, not a run. When another run already owns a report with that stem on that
day, the new run writes `<stem>-<run_id>` instead. A run that rewrites its own report keeps the stem.

Reports written before 2026-11-29 used the GPU stem for API runs too (for example
`reports/2026-11-28/contracts/RUN-30-CONTRACTS-BF16-1L4-C4-R2-REPORT.md`). Their first line names the
run id.

## Finding a run

```bash
grep '<run_id>' reports/run-ledger.md                 # who signed it, the config, the result
ls data/runtime/runs/<run_id>/                        # lock, items, events (local, gitignored)
find reports -name '*<run_id>*'                       # API reports and serving exports
grep -rl --include='*-REPORT.md' '`<run_id>`' reports/  # any dated report, GPU cells included
```
