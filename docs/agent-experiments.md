# Experiments with collaborating agents

Start here when preparing, observing, recovering or reviewing a sandbox
experiment. Read the checkout's [AGENTS.md](../AGENTS.md),
[CLAUDE.md](../CLAUDE.md), scoped rules and
[dispatch contract](agent-dispatch.md). Revalidate them on resume and before
handoff. The [experiment workflow](experiments.md) owns design/launch behavior;
[jobs](jobs.md) owns locks and execution. This guide connects those contracts.

## Reusable inputs and ownership

Copy the [experiment brief](../config/subagents/EXPERIMENT_BRIEF_TEMPLATE.md)
and, when delegating, the
[dispatch template](../config/subagents/dispatch.template.yaml) into a durable
task directory. Fill every placeholder. Keep machine paths and capability
snapshots in the gitignored task directory, never committed templates or reports.
Use `data/runtime/agent-tasks/<request-id>/`; Claude's path hook instead needs an
allowed operator directory and explicit `checkpoint --record`, as described in
[the dispatch contract](agent-dispatch.md#durable-handoff).

| Responsibility | Owner and boundary |
| --- | --- |
| Coordination | One coordinator records scope, checkout, task IDs, time allocation, acceptance and next action; it reconciles ambiguous task state before retrying. |
| Run execution | One designated operator owns each run ID, lock generation and start/resume/cancel decision. Observers attach to that run instead of launching it again. |
| Preparation | A bounded writer prepares a new spec/draw. Concurrent writers use separate output paths; worktree delegates start from committed parent HEAD, without uncommitted edits. |
| Observation | Watcher/floor owners record process/session IDs, base, run, printed URL and port. A second observer reuses the server when accessible or chooses a free port. |
| Review | An authorized reviewer checks the exact diff and evidence, including failed denominators, critical rows and open acceptance. Read-only reviewers return findings to the coordinator. |

These responsibilities can belong to one agent. Delegate only when authorized;
never infer a request for parallel agents from this table. Persona guidance in
another package (for example `eval-runner`'s `scripts/run_evals.py`) uses that
package's CLI. Here use `sandbox experiment`, `sandbox run` and `sandbox watch`.
The [roster](../config/subagents/README.md) describes available personas; a
persona does not establish provider availability or permission.

## Structured coordination through MCP

Discover tools in the active harness before choosing a transport. The repository
does not install or promise a dedicated sandbox MCP server. Use purpose-built
tools when available and the verified local CLI otherwise. Keep the same bounded
contract and evidence across both transports.

1. Establish root, branch, HEAD, dirty state, intended base, interpreter, import
   and CLI locations with `sandbox subagents preflight --root <checkout>
   --expected-sha <full-sha> --json`. If `sandbox` is absent, use the verified
   interpreter with `PYTHONPATH="$PWD/src" <python> -m mailroom_sandbox.cli`.
   An installed binary or editable environment from another checkout is not proof.
2. When delegation is authorized, discover the live provider-instance/model
   catalog. Under T3, use `orchestrator_capabilities`; choose app-owned
   `delegate_task` for worktree isolation, cross-provider or explicitly T3-owned
   child work. Use native same-provider delegation only when it supports the
   selected model and isolation. Other harnesses use their discovered equivalent.
3. Export only the needed, credential-free catalog fields into a
   `mailroom.capabilities/v1` envelope: top-level `schema: mailroom.capabilities/v1`,
   `captured_at` in UTC and `catalog` (with its `providers`). Fill
   the dispatch YAML with that instance/model and actual checkout identity.
   Run `sandbox subagents dispatch-check --contract <contract.yaml>
   --capabilities <capabilities.json>`. The snapshot must be at most five minutes
   old. A passing check validates catalog/checkout evidence, not authentication
   or a completed workflow; `workflow_verified` remains false.
4. Include the complete contract and experiment brief in each task prompt;
   delegates may receive no parent history. Record returned `taskId` immediately
   and use a stable `clientRequestId` on retries. Use `task_status`/`task_cancel`
   for lifecycle control; reconcile a timeout before relaunch. Each T3 review
   round uses a fresh `delegate_task` with the original brief, prior findings,
   responses and unresolved objections. A child thread is backing storage, not
   a new review round. Top-level threads require a separate explicit request.
5. Persist state with `sandbox subagents checkpoint --contract <contract.yaml>
   --task-id <id> --state running --next-action <text>`. Update with evidence,
   blockers and unresolved review IDs. Read-only delegates return the record
   content for their coordinator to persist. `done` describes that assignment,
   not campaign/live acceptance. Retry attempts retain their earlier history.

Do not persist raw authenticated responses, credentials, signed URLs or document
text in a capability snapshot, handoff, PR or shared viewer export.

## Prepare, verify and hand over execution

Read the [tool router](../.cursor/skills/sandbox-tool-router/SKILL.md) and one
applicable specialty skill. Inspect the full
[critical regression catalog](critical-regressions.md) and, for rb1, the
[campaign checklist](campaign-preparation-regressions.md) and
[current contract](EXPERIMENT-CAMPAIGN-CONTRACT.md). For each touched row, record
its ID, guard, expected behavior, exact command/test, tested revision, outcome
and remaining acceptance. Give an explicit reason for excluded areas.

Use `sandbox experiment create` for a new design and `sandbox experiment review
--config <experiment.yaml>` to review it. Creation/review do not call providers.
Preflight can fetch pinned Hub data: verify the selector/cache before treating it
as offline. Preserve existing specs, locks, split seals, prompt/question hashes,
overlay hashes and source digests; do not refresh vendor trees or substitute
models to make preflight pass. Check locked row IDs and scored n, not just a
dataset name. New experiment generation uses the CLI's owning templates rather
than copying a historical paid run and changing its name.

Allocate time for preparation, diagnosis and review in the brief. Set an explicit
retry budget, one local test worker, a maximum assignment wall time and checkpoint
cadence. Separate those limits from `job.max_wall_seconds`, GPU
`job.cost_cap_usd` and API `job.api_cost_cap_usd`. Reserve time to inspect failures
and preserve a handoff when a budget expires; never weaken a guard to meet a
deadline. Full suites, coverage, large mock campaigns and benchmarks follow the
[hosted CI policy](ci.md); missing hosted evidence stays pending.

Paid/live execution retains the existing human gates. Prepare a reviewable
preflight and hand the exact config, lock generation, provider/model routes,
finite caps, prices, expected call paths and stop conditions to the operator.
Human initials are never invented by an agent. This guide authorizes no paid
start, deploy, prewarm, held-out unseal or provider fallback. On interruption,
inspect the existing process, checkpoint and lock before an authorized resume;
do not use `--force` to silence drift.

## Attach the watcher, TUI and floor graph

Run the following from the verified checkout/environment. Pin the same run ID
and `MAILROOM_BASE_DIR` as the executor; watcher auto-selection can switch runs.
Watcher has no `--base` flag; floor accepts one. Angle-bracket values below must
be replaced. Viewer attachment makes no inference calls. A normal watcher can
tail Modal logs; `--no-logs` keeps artifact inspection local.

The `scripts/floor_browser.py` launcher re-executes through the checkout's
`.venv/bin/python` when present, even if initially invoked with another Python.
Validate that environment's imports too. A partially installed `.venv` is not
ready; the verified interpreter's `-m mailroom_sandbox.cli floor` path can serve
the same viewer while environment setup remains unresolved.

| Surface | Command | What to inspect |
| --- | --- | --- |
| Terminal Tray TUI | `MAILROOM_BASE_DIR=<base> sandbox watch <run-id> --no-logs` | Progress, spend basis, job events and per-node pipeline floor. Add `--once --no-bell` for a bounded snapshot. |
| Browser watcher | `MAILROOM_BASE_DIR=<base> sandbox watch <run-id> --web --no-logs --no-browser --host 127.0.0.1 --port 8765` | Tray UI; `/api/state` snapshot and `/api/stream` SSE. |
| Interactive command TUI | `sandbox tui` | Full local parser-driven command navigation; executing a command keeps its normal spend gates. This is different from observing a run. |
| Persistent multi-job board | `sandbox board` | Jobs published through beacons, normally on port 8767; periodic service probing is opt-in. |
| Floor and node graph debugger | `sandbox floor <run-id> --base <base> --port 8769` | Run history, graph paths, node visits, document outcomes and DEBUG diagnostics. |
| Existing run outside the base | `sandbox floor --register-run <run-directory> --base <viewer-base> --port 0` | References source artifacts without changing them; writes a registry in the viewer base. |
| Synthetic watcher demo | `sandbox dev --pipeline --no-browser --port 0` | UI wiring only; simulated scores/costs are not model evidence. |
| Synthetic floor demo | `python scripts/floor_browser.py --base <scratch-base> --port 0` | Bundled replay with `debug=1`; creates persistent simulated artifacts inside the scratch base. |

Open the printed watcher URL (normally `http://127.0.0.1:8765/`) or floor URL
(`http://127.0.0.1:8769/floor.template.html`). In the floor, enable **DEBUG**
or append `?debug=1` to the printed URL when it has no query. Select the run and
a document, then click a node to inspect arrivals, hop reasons, repeated visits,
recorded prompts and read ranges. `doc`, `node`, `mode` and `cell` query
parameters can restore a focused view; URL-encode their values. Record active
filters and whether counts cover the whole run or only retained documents.

Missing `nodes.jsonl`, `reads.jsonl` or `prompts.jsonl` means evidence was not
recorded, not that the agent skipped the node or source. Read ranges depend on
`job.trace_reads` and matching working-text identity. String comparison in the
document panel is not the Dojo score. API-eval paths may omit nodes with no audit
entry. Never infer provider/model identity from a viewer's configured fallback.
Use [floor diagnostics](floor.md) and the
[watch guide](pretty-logging/mailroom-watch-web.md) for these limitations.

Use the active harness's browser tools (T3 preview tools when exposed) to open
the printed loopback URL. A remote agent may need a same-port SSH forward for
floor document access; loopback on its machine is a different host. Keep viewers
local and preserve the floor Host/origin checks. No browser tool or shell TTY:
return the URL and use the watcher `--once`/artifact evidence. Do not deploy a
model to inspect logs. Record the viewer session and stop only the processes
you own with Ctrl-C; stopping a viewer does not cancel the experiment.

## Closeout and instruction checks

Return run/task IDs, checkout and tested revision, lock generation/hashes,
denominators, exact evidence paths, regression rows, viewer commands/URLs,
unresolved gates and one next action using the brief's handoff block. Separate
measured results, simulated checks, historical evidence and pending acceptance.
Record instruction sources and the check date. Update canonical instructions
and regenerate project adapters when behavior changes; global and sibling sync
are separate scopes. New failure classes update the catalog, PR template and
guard together. Historical locks, reports and labeling briefs remain immutable.
