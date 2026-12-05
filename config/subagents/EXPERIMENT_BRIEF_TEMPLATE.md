# Experiment assignment and handoff

Copy into a durable task directory and fill every placeholder. This brief
accompanies the dispatch contract (`config/subagents/dispatch.template.yaml` in the
checkout); it is not a run spec. Follow the agent experiment guide
(`docs/agent-experiments.md`). Paths here are relative to the checkout root, so they
still resolve after the brief is copied elsewhere.
Preserve historical completed briefs and immutable experiment artifacts.

## Assignment

- Request/task ID and durable record: `<request-id; task-id once returned; record>`
- Objective, hypothesis and bounded write scope: `<objective; hypothesis; paths or read-only>`
- Coordinator, executor, observer and reviewer responsibilities: `<roles; one run owner>`
- Checkout, branch, starting SHA, intended base and dirty state: `<identity>`
- Interpreter, imported package and CLI paths; preflight result: `<actual locations and evidence>`
- Harness/provider instance/model and capability check date: `<discovered identity; readiness limits>`
- Instructions, specialty skill and owning source revisions: `<paths; revisions; check date>`
- Prior findings, responses and unresolved objections: `<details or none>`

## Time, resources and authority

- Assignment wall-time limit, checkpoint cadence and retry budget: `<seconds; cadence; attempts>`
- Allocated preparation, execution, diagnosis and review time: `<allocation within total>`
- Local workers: `1`; hosted verification job and tested head: `<job or pending>`
- Run `job.max_wall_seconds`, GPU cap and API cap: `<finite values or not applicable with reason>`
- Spend/live authority and human gate status: `<absent by default; no invented initials>`
- Stop conditions and recovery owner: `<deadline; drift; code defect; cap; ownership ambiguity>`

## Frozen experiment identity

- Design/config, run IDs, engine mode, lock generation and spec/prompt/question hashes: `<identity>`
- Source/dependency digests and hotfix fingerprints: `<dependency_sources; HF/SHF evidence>`
- Dataset revision, split, overlay hashes, source and prepared byte hashes: `<identity>`
- Selection seed, strata, limits, exclusions, `require_task_gt` and locked row IDs: `<evidence>`
- Tuning exposure, held-out seal and split audit: `<evidence; leave held-out sealed>`
- Effective provider/model routes and observed served identity: `<planned; observed or unverified>`
- Scored denominator by task/class; headline and secondary metrics: `<n; definitions; label tier>`
- Baseline/comparator identity and permitted differences: `<paired selection; changed lever only>`

## Acceptance and regression evidence

Read every row in `docs/critical-regressions.md`.
For rb1 also read the campaign checklist (`docs/campaign-preparation-regressions.md`)
and current contract. Add one line per applicable row; explain excluded areas.
Keep prepared patches and offline evidence separate from live/human acceptance.

| Row / CP ID | Expected behavior and guard | Exact command/test; tested revision | Outcome and evidence path | Remaining acceptance |
| --- | --- | --- | --- | --- |
| `<ID>` | `<guard>` | `<command; SHA and dirty patch identity>` | `<measured/simulated/pending; artifact>` | `<open gate or none>` |

## Observation and recovery

- Shared run-store base, selected run and process/task owner: `<base; run; owner>`
- Watcher terminal snapshot and browser command/printed URL: `<commands; port; session>`
- Floor command/printed URL, DEBUG document/node/filter selection: `<commands; selection; session>`
- Trace availability and limitations: `<nodes; reads; prompts; missing/partial evidence>`
- Checkpoint state and last confirmed progress: `<state; cursor; timestamp>`
- Failure classification, retries consumed and recovery action: `<class; count; resume or blocked>`

## Handoff

- State: `<prepared/running/completed/blocked; assignment versus campaign acceptance>`
- Tested revision/patch identity and exact commands with outcomes: `<evidence>`
- Run/lock generation and artifact references, without secrets/document text: `<paths and hashes>`
- Instruction/template check scope, source revision/date and corrections: `<audit boundary>`
- Measured, simulated, historical and pending results: `<explicit categories>`
- Current-head hosted gates, unresolved review IDs and live/human gates: `<status>`
- Owned viewer/process cleanup or transfer: `<session IDs; keep/stop; new owner>`
- Blockers, remaining risks and next action: `<one concrete next step>`
