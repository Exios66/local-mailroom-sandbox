# Jobs (DMR-027) — spec-driven, locked, resumable runs

The `sandbox run` system runs **pipeline evals as locked jobs**: every input —
prompt version(s) for any pipeline agent, the HF dataset (full mailroom-dataset
or a subset), the vLLM/Modal engine spec, and the OTEL trace sink — is
resolved, validated, prepared, and pinned at **preflight**; the job then runs
per item with crash-safe checkpoints, resumes after a pause or crash (a `failed`
or `done` run is final; start a new run id), and can be polled. Serving metrics from local, Modal, and API runs are captured and
compared.

```text
data/runtime/runs/<run_id>/
├── spec.lock.json       # immutable preflight manifest (the commit point)
├── prompt.lock.json     # per-agent resolved prompt + sha256 / Langfuse version
├── dataset.jsonl        # prepared subset (byte-identical per spec; hashed)
├── items.jsonl          # per-item results, appended (progress truth); a resume atomically rewrites it to replace an error row
├── checkpoint.json      # atomic mirror (state/cursor/remote)
├── events.jsonl         # lifecycle journal (poll/pause/resume/fail)
├── reads.jsonl          # pipeline runs: one offsets-only record per LLM call (job.trace_reads)
├── prompts.jsonl        # pipeline runs: each distinct prompt text once, then one row per call (job.trace_reads)
├── doc_texts/           # pipeline runs: each document's working text + index.jsonl (run store; see Read ranges)
└── run.lock             # advisory local-filesystem writer flock
```

## Spec

`config/runs/examples/example.yaml` is the template. Key blocks:

```yaml
schema: sandbox.run/v1
run_id: <optional; auto ><task>-<model>-<utc>   # paid runs: name it, docs/experiment-naming.md
task: sorter                # primary: specialist | pipeline (whole-run)
                            # per-item: sorter (resumable row-by-row)
                            # whole-run: pipeline | extract | chained | local_vs_api
                            #   | isolated (sorter spec) | ANY registered agent name
                            #   (e.g. judge, contracts_specialist — DMR-056: every
                            #   AgentSpec in eval/agents.py is a whole-run task; a
                            #   bogus task is rejected at spec parse, never "locks
                            #   prepared then dies")
target: null                # level 2 of specialist/pipeline: contract | merger_agreement
                            #   | corporate_record | correspondence | insurance_claim
                            #   (or the specialist name); unset = all five / every class.
                            #   `sandbox run … --target X` overrides it. Hashed only when set.
profile: vllm-local         # ollama | vllm-local | vllm-remote | modal-vllm | openrouter

prompt:                     # ALL pipeline agents: local variants + Langfuse + code
  default: {source: code-default}
  agents:
    judge: {source: local, file: judge_local_v0}
    sorter: {source: langfuse, name: mailroom-sorter, version: 9}   # integer pin
  versions:                 # eval-environment prompt versions (any _v0 / _v1 / mutation key)
    correspondence_specialist: correspondence_specialist_v3   # one role: `prompt.agents` OR `versions`

dataset:                    # full mailroom-dataset OR a subset
  provider: huggingface     # or file:/…/x.jsonl (offline)
  repo: Lucius-Morningstar/mailroom-dataset
  config: ground_truth      # labels + doc_text joined on filename
  split: all                # train+test (3,302 rows). `test` cannot back 40/100-per-class.
  revision: ed7576b676343e0b402ec5412cded301e629bdee     # pinned (no floating)
  strata:
    buckets:
      - {doc_class: contract, count: 40}          # or 20 / 100; merger max 152
      - {doc_class: corporate_record, count: 40}
      - {doc_class: correspondence, count: 40}
      - {doc_class: insurance_claim, count: 40}
      - {doc_class: merger_agreement, count: 40}
  limit: 200
  sample_seed: 42
  # OR name a registry entry (config/datasets.yaml) instead of the fields above:
  #   dataset: {name: pipeline-even100-shuffled2, limit: 50}
  # A file entry's local_path expands ${VAR} / ${VAR:-default} from the environment
  # (the CLI loads .env first; an unset MAILROOM_BASE_DIR resolves via the CLI's own
  # data directory); an optional sha256 pins the exact file and preflight refuses a
  # different one. The lock records the source sha always, the entry's `pull` only
  # when the entry sets one, and `name` only for named datasets; a sha-pin mismatch
  # is raised by prepare_subset and surfaces as a failed preflight `dataset` check.
  # $SANDBOX_DATASETS_REGISTRY selects a different registry file.

engine:
  kind: modal-vllm            # modal-vllm | vllm-local | vllm-remote
  model: Qwen/Qwen3-8B
  vllm: {max_model_len: 16384, gpu_memory_utilization: 0.90,
         max_num_seqs: 6, enable_prefix_caching: true, enforce_eager: true,
         quantization: "", revision: "", max_inputs: 4}
  # max_inputs: requests one Modal container admits at once (@modal.concurrent).
  # Default 0 serves one request at a time; preflight refuses a live modal-vllm
  # run with job.concurrency > 1 and max_inputs 0, since the GPU bills while
  # the other requests queue. Mock runs are not checked.
  # DMR-056: 16384 default — L4-bf16 8B-class rows cannot hold 32768 (v0.29.0
  # raises at boot when the KV pool can't fit one request); AWQ rows set 32768.
  modal: {app: sandbox-vllm, gpu: L4, image_tag: v0.29.0,
          scaledown_seconds: 120, max_containers: 1, min_containers: 0,
          prewarm: true}  # attended; restore 600 unattended (DMR-076)

job:
  mode: endpoint            # endpoint | modal
  mock: false
  max_retries: 2
  fail_fast: false
  concurrency: 4            # default JobSpec value — efficient conservative
                            # vs Modal vLLM continuous batching (docs: 4-16);
                            # set 1 explicitly for serial/CPU-Ollama runs
                            # — bounded to [1, 64] at spec validation
  cost_cap_usd: 1.00        # USD; estimated GPU spend (every warm Modal app) is
                            # checked before each document; the run then fails
                            # loud. An in-flight document is not interrupted and
                            # can take spend past the cap
  max_wall_seconds: 1800    # seconds (>= 60); checked the same way, before each
                            # document. The run then aborts and its fleet is torn down
  api_cost_cap_usd: 0.25    # USD; OpenRouter token spend (SAND-089), priced at the
                            # highest input/output price among the run's API models
                            # and checked before each document. Required when any
                            # agent bills tokens; every such model needs a price
                            # (config/api_prices.yaml, the built-in fallback
                            # SANDBOX_MODEL_PRICES in job/metrics.py, or both
                            # SANDBOX_TOKEN_PRICE_IN_PER_M and _OUT_PER_M) or the run
                            # is refused. Paid runs need max_wall_seconds, plus
                            # cost_cap_usd when they warm a Modal GPU and
                            # api_cost_cap_usd when they bill API tokens. `experiment
                            # create` fills unset ceilings from a recommendation.
  blind_routing:            # task: pipeline only; unset = true. The dataset labels
                            # (expected class and fields) stay out of the graph's
                            # state, so it neither routes on them nor scores itself
                            # against them mid-run (llm-mailroom #207); the sandbox
                            # scores afterwards against the full locked row. false is
                            # oracle routing: allowed only with job.mock (preflight
                            # refuses it for a live run, and a live override of a
                            # mock oracle lock is refused). Hashed only when true;
                            # an omitted pipeline value resolves to true and hashes
                            # the same as an explicit true. Other tasks resolve it to
                            # false (unhashed) and always run blind
  pipeline_handoff: false   # specialist tasks only. true sends each document the extract
                            # node's handoff (sorter-class line + the vendored
                            # doc_inventories note, no subclass) and applies the node's
                            # inventory normalization, so an isolated A/B sees what the
                            # pipeline's specialist sees (llm-mailroom #174). Hashed only when true
  trace_reads: true         # pipeline tasks: record which character ranges of each document
                            # every LLM call read (reads.jsonl + doc_texts/ in the run store;
                            # offsets only, no spans/Langfuse). Must be a boolean. Never
                            # hashed: it does not change what the run does

reviewer:                   # optional decision reviewer (SAND-085); see docs/experiments.md
  backend: api              # jev | local | api | mock
  model: openai/gpt-6-luna  # pinned: jev-X.Y.Z, the in-house model, or an OpenRouter id
  classes: {contract: 0.90, correspondence: 0.90}   # class -> cutoff in [0, 1]

extraction_gate:            # optional pipeline extraction gate (task: pipeline; Decisions-API model)
  model: openai/gpt-6-luna-decisions
  questions: extraction_gate_v1.3.0

decision_slots:             # optional llm-mailroom decision slots (task: pipeline). Every key but
                            # `resolver` is written verbatim to the runtime taxonomy's
                            # decision_slots: block and validated by the vendored mailroom at
                            # preflight (an older vendor without graph/decision_slots.py refuses a
                            # non-baseline block: re-vendor). archive_gate, judge_replacement,
                            # arbiter_veto, judge_check and boss_check need the extraction_gate
                            # block; reference: llm-mailroom
                            # docs/pipeline-reference-llm-mailroom/decision-slots.md. Caps count
                            # per process from a fresh ledger each run: a resume restarts them,
                            # and with job.concurrency > 1 which documents hit a cap depends on
                            # thread order. Mock runs never exercise the gate slots (the mock gate
                            # answers no field_support, so they record `unavailable`).
  archive_gate: {mode: enforce, park_cap: 0.10}
  closed_field_resolver: {mode: resolve, min_probability: 0.9, release_cap: 0.03}
  resolver:                 # needed when closed_field_resolver is not baseline; question set
    model: openai/gpt-6-luna-decisions   # frozen by content in the lock
    questions: closed_field_resolver_v1.0.0
                            # Each document exports decision_slot_outcomes / _marks,
                            # closed_field_resolutions and judge_source; `sandbox run gate`
                            # adds a decision_slots section (Dojo analysis.risk_coverage:
                            # per-slot rates and the gate key_field_score risk-coverage curve).

confidence:                 # optional run-scoped routing thresholds, merged over the
                            # vendored + overlay `confidence` block. Locked; hashed
                            # only when set. Calibrate per model: self-reported
                            # confidence scales differ by model. Evidence comes
                            # from `sandbox run routing`.
  arbiter_retry_max: 1      # global keys: high, low, judge_band_high (<= 1.01),
  judge_max_passes: 2       #   retry_max, arbiter_retry_max, judge_max_passes,
                            #   transient_retry_max, arbiter_full_source_min_confidence
                            #   (HF-014 floor, [0, 1]; unset: each class's `low`),
                            #   and the true/false flags judge_rejudge_retry,
                            #   judge_complete_archives, arbiter_accept_archives,
                            #   judge_clears_low_confidence, judge_exhausted_to_arbiter,
                            #   arbiter_full_source
  judge_rejudge_retry: false  # llm-mailroom #241, ships false: true re-judges a retry
                            # whose earlier attempt was judged, while judge passes remain
  judge_complete_archives: false  # llm-mailroom #309 archive checks (need the vendor refresh: the
                            # current vendored mailroom ignores them, so preflight refuses them); false keeps the checks on, true lets a
                            # judge `complete` (and an unjudged retry it doubted) archive as before;
                            # arbiter_accept_archives does the same for accept_with_caveats.
                            # judge_check / boss_check / arbiter_veto matter only where these are true.
  by_class:
    contract: {high: 0.95}  # live doc classes only; unknown classes fail preflight
    corporate_record: {judge_rejudge_retry: true}   # per-class override (E2 treatment arm)

trace:
  sink: langfuse            # langfuse | phoenix | otlp | none
  otlp: true
  environment: pilot
  tags: [sandbox, job]
```

## Dataset identity

See the [named-dataset reference](datasets/named-datasets.md) for registry
fields, examples, path/cache rules and the LM Studio demo's prerequisites.

A registry key is an alias for source and selection fields, not a content hash.
Preflight writes the exact normalized subset to the run's `dataset.jsonl` and
records its SHA-256, row count and actual class/subclass distribution at
`spec.lock.json` → `dataset.sha256`, `rows` and `strata_actual`. Those rows are
the evidence for which documents executed. A `limit` applies after filtering
and canonical sorting; shuffling source lines alone does not define the draw.

For local inputs, `dataset.metadata.sha256` is the hash of the original source
bytes read and parsed by preparation, which can differ from the prepared
subset's hash. `dataset.metadata.name` and `.pull` are recorded only when
supplied. For Hub inputs, inspect the requested and resolved revision alongside
repo/config/split. A local input's metadata identifies it as `source: local`
and `revision: offline`; the lock's top-level revision fields are not proof
that a local file came from that Hub revision.

Local-file `spec_hash` uses the filename and source-byte SHA-256 when the file
exists, plus `limit`, `sample_seed`, `strata` and `exclude_expected`.
`require_task_gt: true` is also hashed for both local and Hub datasets, because
it filters out rows with no task ground truth before selection. Its false
default is omitted, preserving unfiltered hashes. `task_gt_min_field_labels` (a
contract with an empty CUAD map qualifies on that many field labels after the spec's
label overlay) is hashed only when set, and the lock's `dataset.selection` records it
with how many rows qualified and were drawn. A filter change must refuse
resume with `drift_refused`; relocking preserves the previous generation.
`dataset.exclude_ids_file` (repo-relative text file, one document `id` per line, `#`
comments and blank lines ignored) drops those rows before any draw, so nested slices
stay nested. Its content sha256 is hashed as `exclude_ids_sha256` only when set; a set
but missing file fails preflight, and the `dataset` check reports `excluded=<matched>/<listed>`.
`dataset.min_labelled_units` (an integer of at least 1) drops, before the task-GT filter
and the draw, every row scored on fewer than that many labelled units once the
spec's label overlay is applied (`gate.labelled_count`). It is hashed only when set; the
`dataset` check appends `under_labelled=<n> (min_labelled_units <m>)` and the lock's
`dataset.selection` records the floor and how many rows it dropped.
The registry name, declared SHA pin and pull
recipe are not hashed. Same-named identical files hash alike across checkout
paths. Missing files still hash without source bytes; this does not mean they
can pass preflight. Older path-based local-file locks drift under this scheme.
Filename portability alone does not change Hub-dataset hashes; the task-GT
filter fix changes hashes for previously filtered specs of either provider.
Inspect drift before choosing `--force`,
which archives an eligible generation and creates a replacement lock.

`sandbox hf download` populates raw Hub snapshots. `sandbox datasets pull`
materializes the normalized corpus JSONL used by the default offline sampler.
`sandbox datasets prepare` cleans fixtures, while run preflight locks a
specific run's subset. These are separate operations. See the
[Hugging Face skill](../.cursor/skills/huggingface/SKILL.md) for pins and cache paths.

## CLI

```bash
sandbox run preflight --config <run.yaml> [--offline] [--live] [--dry-run]
sandbox run start      --config <run.yaml> [--mock|--local] [--job-mode endpoint|modal] [--watch]
sandbox run status     --run-id <id> [--watch] [--json]
sandbox run resume     --config <run.yaml> --run-id <id> [--force]
sandbox run cancel     --run-id <id>
sandbox run list
sandbox run routing    --run-id <id> [--quality-target 0.7]   # offline routing audit
sandbox run gate       --run-id <id> [--prev-run-id <id>] [--bars <yaml>] [--thresholds] [--json]  # offline slice gate; writes gate.json/gate.md; exit 0 pass, 2 fail, 1 error

sandbox prompts list                       # every pipeline agent prompt (local + Langfuse)
sandbox prompts show <agent> [--variant X]
sandbox metrics compare --runs a,b[,c]     # local / Modal / API comparison
sandbox metrics compare --log
```

Exit codes: `0` done · `1` failed · `2` paused · `3` drift/busy/foreign-store refusal.

Three preflight guards keep a run's lock honest about what ran (SAND-104, #312):

- **Unknown keys fail.** Every run-spec section rejects keys it does not know, so a typo, or an older checkout that predates a key such as `dataset.exclude_ids_file`, fails validation instead of silently drawing a different slice.
- **The `checkout` check.** It fails when the imported `mailroom_sandbox` code lives in a different git checkout from the one the run is launched from. That happens in a worktree whose `.venv` links to the main checkout. Fix it with `export PYTHONPATH="$PWD/src"`, or set `SANDBOX_ALLOW_FOREIGN_CHECKOUT=1` to accept it deliberately. A cwd outside any git checkout passes. The lock records the code's checkout as `package: {path, commit}`, next to the cwd's `git` snapshot.
- **The launch freshness checks** (`job/launch_gate.py`). When preflight (or `run start`) writes a new lock for a non-mock run, two checks must pass. Resuming an existing lock skips them: it keeps the code and labels it locked.
  - `label_overlay`: a run that scores extraction fields (`pipeline`, `specialist`, `*_specialist`) must set `dataset.staged_overlay` to the newest cut pinned in `config/staged_overlays.yaml` (now `9.3.1-rc.19`), and that cut must be cached and match its pin. An unset or older overlay fails with the version to set. The newest pin is read at preflight, so pinning a later cut makes it the required cut at once; `tests/test_production_slices.py` fails until every production slice selects it.
  - `code_freshness`: the imported checkout has no uncommitted changes under `src/`, `vendor/`, `pyproject.toml` or `uv.lock`, and contains the current `origin/main` (read with `git ls-remote`; `--offline` compares with the local `origin/main` ref). Otherwise run `git fetch origin main` and merge or rebase onto it, so every merged hotfix and fix is in the run.

  To reproduce an older experiment on purpose, set `SANDBOX_ALLOW_OLDER_OVERLAY=1` or `SANDBOX_ALLOW_STALE_CHECKOUT=1`; the check then passes and names the variable. An uncached newest cut always fails.

`sandbox run gate` has its own exit codes: `0` pass, `2` a FAIL verdict, and `1` with a JSON `failed` status when the gate cannot judge the run (the run is missing or never started, the bars file is invalid, or the scorer fails). The slice loop it gates (preflight → start → gate → fix → re-run → step up) is in [`docs/runbooks/production-slices.md`](runbooks/production-slices.md).

**Routing audit.** `sandbox run routing` reads a finished store and reports, per
class:

- how often each escalation fired: `retry_classify`, judge, arbiter, re-extraction, review;
- **yield**: whether a retry ever changed the class answer or improved the judge verdict;
- **discrimination**: the scored quality of judged vs unjudged and parked vs archived documents;
- judge/arbiter input cost at the vendored 16k window and at full coverage.

It lists findings, such as a judge that never passes, retries with no yield, a
`high` above the sorter's confidence ceiling, or low-quality classes that skipped
the judge. It also suggests a `judge_band_high` from the recorded
`extraction_confidence` once five or more scored documents carry one. These are
evidence, not settings. Apply them through the run's locked `confidence` block,
then confirm with the next run's audit. Preflight's `context_plan` prices the
longest document of each class three ways: a clean pass, one judged pass, and
the worst-case loop the thresholds allow (four judge calls per pass and node run: each judge asked once more
after a parse failure; transient re-runs are not priced). Each figure includes the intake read of
the class's costliest document whose intake gate fires; the plan's `intake` block
counts every gated document (`docs_gated`, `calls`, `input_usd`). It prices windows HF-010 would refuse on an API
route, so it errs high there, and a gated document on an unpriced intake model makes the envelope null.
Item records carry `pred.intake` (`gate_fired`, `read_failed`, `prior_sent`, ...); `gate_fired` is true when a prep
is present or the gate would have fired although the call raised.

A matching repeated preflight validates the committed dataset hash, prompt lock,
checkpoint and spec identity and leaves all generation artifacts byte-identical,
including remote call identity. Missing/drifted artifacts fail rather than being
silently rebuilt. It does not repeat live probes for an existing generation.
Preflight shares the endpoint runner's local filesystem writer lock and returns
`busy_refused` immediately when that lock is held. A worker's Volume copy of
`run.lock` is separate: Modal Volumes do not support distributed file locks.
Remote reset protection uses the checkpoint's call ID and a result-path
completion check, never the local flock or a diagnostic call graph.

`--force` is a generation reset. It refuses a running local checkpoint or a
remote call whose completion cannot be proven, even if the local writer lock
is free. For Modal SDK 1.6.4, a nonblocking `FunctionCall.get(timeout=0)` result,
remote execution timeout, terminated-result error or expired output with no
unfinished inputs permits reset. Pending polls, transport/lookup failures and
ambiguous exceptions refuse reset. A terminal-looking checkpoint or call graph
alone is insufficient. Cancel and wait for a paused endpoint or a proven
terminal remote call first. An eligible reset
archives the lock, dataset, items, prompts, checkpoint, events, cold-boot
measurement, worker-local experiment log and cancellation controls together in a unique archive directory.
It does not terminate remote work or bypass foreign-store ownership guards.

Each execution process restores the locked profile, engine model, explicit
`agent_models`, complete `agent_knobs` map and frozen prompt texts/selections.
Existing eval runners' subsequent activations obey that policy too. CLI
`--model`/`--agent-model` selections become lock/spec identity at start;
`agent_models: {judge: model-id}` can also be specified in YAML. Empty maps
preserve legacy spec hashes. Run-id-only resume refuses runtime overrides that
differ from the lock; use a config and a safe explicit reset for new choices.
Provider endpoint URLs and credentials remain operator environment settings.

For a running row-resumable `sorter` endpoint task, `run cancel`
writes `cancel.request.json` without waiting for the runner's lock and reports
`cancel_requested`. Prepared, paused and terminal local runs report their
current state without creating a pending token. The runner marks `running`
before the first provider submission, so a first-row cancellation still drains
and pauses correctly. A separate short `cancel.lock` serializes control writes
and generation resets without taking the runner lock. The runner checks before
each submission, drains all
submitted calls, persists their results, then acknowledges the token in
`cancel.ack.json` and writes `paused`. The checkpoint remains `running` while
calls drain. Resume ignores an acknowledged token, skips completed indices and
runs the remaining rows; a newer token cannot be erased by an older
acknowledgement. A provider call already submitted can still finish, so pause
latency includes its duration. A whole-run `pipeline` task follows the same
protocol: no document starts after the request, the documents in flight finish
and are saved, then the token the run stopped on is acknowledged (a newer one stays
pending) and the run is `paused` (a resume
replays the saved documents, as described below). Before this, `run cancel` reported
`cancel_requested` for a pipeline run that went on starting and billing documents. The
other whole-run delegates (`specialist`, `extract`, `chained`, `isolated`, agent-name tasks and
the serving comparisons) never read a request, so `run cancel` refuses them while they run: it
exits 1, writes no token and says to stop the process instead (it used to report
`cancel_requested` while the run went on). `CANCELLABLE_TASKS` in `job/runner.py` lists the tasks
that read one. Remote `FunctionCall.cancel` behavior is unchanged.

A resumed `pipeline`, `specialist`, `isolated` or agent-name task replays the
documents an earlier attempt persisted in `items.jsonl`. Each is scored again
from its stored answer, with no model call and no new spend, so run scores still
cover every locked document and only the rest run and are billed (S1,
`docs/design/specs/2026-11-26-correcting-judge-design.md`). A document whose
stored item has no answer (`pred` not an object) or failed (`error` set: a
timeout, a 5xx, a guard refusal) runs again, as before, so a resume can recover it.
The new row replaces the error row in `items.jsonl` (`RunStore.replace_item`), and
the error row's billed usage is kept as an `api_usage_of_failed_document` event. Only a
crashed or paused run resumes this way; a `failed` or `done` run returns its stored
summary. An answer that failed to parse
is a billed answer and is replayed.
`extract`, `chained`, `local_vs_api` and `sorter_vs_modernbert` persist nothing
mid-run, so they still run whole.

A recovered valid JSONL final record may lack LF; the next append supplies its
separator. Completed per-item summaries and score error counts cover all stored
indices, including earlier invocations. Quality metrics continue to score only
successful predictions, with their own explicit denominator.

API-evals terminal reuse validates the requested spec/prompt/dataset lock and
requires an exact run ID (or exact legacy experiment name) and spec hash in the
record. Substring matches and stale scores cannot satisfy a changed request.
New records also stamp `run_task` from the immutable lock before append,
retaining the evaluator's `task` (`isolated` delegates to `sorter`; `chained`
to `extract`). Both fields are validated: a foreign scorer task cannot pass
by carrying a correct run-task stamp. Legacy records require exact task,
full prompt SHA, dataset fingerprint, bounded time and an unreset legacy lock.
Matching reuse still needs no API key; missing matching evidence fails loudly.

## Preflight

The sandbox `.env` and `config/.env` load before prompt resolution, endpoint
probes, trace credential checks or knob capture, without activating the runtime.
Explicit environment values take precedence. Cold execution still restores
locked prompts/models/knobs rather than later ambient generation settings.

1. **prompt** — resolves every agent override (local file sha256, Langfuse
   pushed integer version id, or code default). Unknown agents fail closed.
2. **dataset** — pinned-revision parquet (`default`+`ground_truth` joined on
   `filename`), `content_sha256 == sha256(doc_text)` verified per row, then
   deterministic subsetting (sorted by filename/id, per-stratum sub-seed
   draws, union, re-sort, `limit`). `file://` paths short-circuit all Hub
   calls. Idempotent: same spec → byte-identical `dataset.jsonl`.
   `pipeline`, `specialist` and `*_specialist` runs also get an advisory
   **context_plan** (`report["context_plan"]`), including on a repeat preflight
   of an existing generation. It never fails preflight. It runs on the taxonomy
   the run would activate (overlay plus the same run `agent_knobs` snapshot the
   lock freezes) over the rows the runner executes (`target` applied), and
   reports three things. First, specialist chunk windows per extraction pass,
   counted with the vendored paragraph-aware splitter; an isolated specialist
   run on Modal, vLLM or another self-hosted route chunks only when it has a
   `chunk_chars` knob, otherwise it is one truncated pass. On an API route
   (OpenRouter or any hosted provider) a specialist never chunks (HF-009): it
   ignores `chunk_chars`, reads the whole document in one `extract` call, and
   a document over its input budget fails with `WholeDocumentTooLong`. The
   pipeline sends that failure to review; an isolated evaluation records an
   item error. Second, for `pipeline` runs, how much of each class's longest
   document the judge and the arbiter each see on their own windows: the
   vendored `JUDGE_SOURCE_CHARS` / `SOURCE_CHARS`. Without context fit,
   `agents.judge.max_input_chars` does not change them. On a context-fitted
   route each agent's window becomes the larger of its own final budget (run
   knobs included) and the vendored value: a run override can raise a window
   but never lower it below the vendored 16k, and the judge and arbiter
   budgets apply independently. Third, rows under
   200 characters. Overlay specialist budgets
   are sized for a 16k-token L4 window. **Context fit** (`context_fit` in
   `config/taxonomy.overlay.yaml`) resizes specialists, `judge` and `arbiter`
   on an `openrouter` route to the model's `context_length` from
   `config/api_prices.yaml`. It also raises the chunk cap and the judge/arbiter
   source windows. API specialists refuse input beyond their budgets
   (`WholeDocumentTooLong`, HF-009). On an API route, sorter and intake refuse
   input that needs more than one window (HF-010). Judge and arbiter
   source excerpts are outside those hotfixes and can still truncate long
   input to their fitted windows; intake failures keep the clerk output. On
   an engine of `qwen/qwen3.5-9b` the fitted windows are 2,487,552 characters (judge, which the
   profile serves on `deepseek/deepseek-v4-flash`, a 1,048,576-token context) and
   600,115 (extraction and classification arbiters, on qwen), above the specialist's
   570,624, so any document that passes extraction reaches all three whole;
   `tests/test_openrouter_full_source.py` checks a 250k-character document
   end to end and that Modal/vLLM stays at 16,000. A document longer than the
   arbiter window but inside the specialist budget (another model) is still
   excerpted for the arbiter. An acceptance from an excerpted reading parks only while the
   extraction is still unsure — confidence missing or under the class `low` band with no
   source-verified judge verdict — and archives at or above the band. An acceptance from a
   whole-source reading archives (HF-014) even below that band when the extraction confidence
   reaches `confidence.arbiter_full_source_min_confidence`; unset, that floor is the class's
   own `low` band, where the vendored route already archives, so HF-014 changes no route until
   a run lowers it (for
   example to 0.5). The floor can only lower the bar: one above `low` changes
   nothing, because the vendored route already archives at `low`. Modal,
   vLLM, Ollama and LM Studio routes keep the 16k posture and the vendored
   chunking.
   The plan reports what was fitted under `context_fit`, and run `agent_knobs`
   still win. Preflight also records `expanded_inputs`: each context-fit reader,
   its live `max_input_chars`, and whether that length was swapped on. An API
   reader the run calls that is still on the short Modal/L4 budget, or whose
   model has no `context_length` in `config/api_prices.yaml`, fails preflight
   by default: HF-009 would otherwise reject every longer document mid-run.
   An isolated task counts only its own readers (`sorter`: intake, sorter and
   sorter reviewer; an agent task such as `judge`: that agent); `pipeline` and
   the other multi-agent tasks count every reader.
   Two cases stay ok. One is a specialist or other reader's input-budget gap when the run YAML sets
   that reader's `max_input_chars` in `agent_knobs` (a posture default does not
   count). The knob never excuses a short judge or arbiter source window, nor a
   judge or arbiter whose model has no `context_length`: that reader would also
   keep the 16k source excerpt. The other is a decision-model task
   (`sorter_reviewer`, `extraction_gate`) on a non-chat reviewer backend, which
   calls no reader. `job.require_expanded_inputs` or `--require-expanded-inputs`
   fails the first case too. A fitted specialist's output cap is raised only
   when the model's window still holds the run's own `max_input_chars` beside it. A Modal or local route has nothing to swap.
   `sandbox run preflight --agent-knob NAME.key=value` sets the same generation
   parameters a run YAML's `agent_knobs` block does, including `max_input_chars`.
   The check uses the provider and model recorded for each reader, including when
   context fit is turned off, so an OpenRouter route on a local profile is still
   required to be wide. One `--agent-knob` overrides that key only. On a
   posture-managed run with no YAML knobs, the posture's other budgets stay. A new lock freezes that fit
   (`context_fit.sha256`). The digest covers the fitted windows, the chunk cap,
   whether chunking is enabled, and the overlap. Resume, including
   `sandbox run resume --run-id`, refuses before any document when the price
   sheet or overlay would change any of those. The digest also covers a fitted
   specialist's raised output cap (`context_fit.output_tokens`). An OpenRouter
   lock taken before that cap existed is refused on resume only when its fitted
   specialist output cap now rises (the digest changes), and then needs `--force`
   to re-lock; one whose digest still matches resumes as it is. A lock without the key
   still resumes when its spec hash matches, on the live fit. A lock without a
   frozen `effective_confidence` resumes on the retry budgets it started with
   (`routing_audit.legacy_thresholds`), not on keys a later overlay added. Re-preflighting a slice whose YAML now sets
   `require_expanded_inputs` changes `spec_hash`, so a `--config` resume returns
   `drift_refused` until `--force` archives that generation and re-locks. Production
   slices set `job.require_expanded_inputs`. Input limits apply on Modal/vLLM only: on an
   API route every reader, the sorter and intake included, keeps the model's fitted room
   (the 600,000-character sorter/intake pin was dropped on 2026-12-01 because it failed
   longer documents with `WholeDocumentTooLong`). The
   published API caps were estimated on the older chunked posture, so a
   whole-document reader can spend more than `api_cost_cap_usd` and should be
   re-measured before a paid slice.
   See
   [the Qwen-25 failure-mode audit](audits/2026-11-15-pipeline-qwen-flash-25-failure-modes.md).
3. **engine** — vLLM field/range guards (DMR-022 flags, v0.29.0 rules) +
   optional live `/v1/models` probe (`data[0].id == spec.model`) with `--live`.
   `run start --job-mode modal` probes the engine before firing (DMR-048).
4. **modal** — GPU/image/`max_containers` guards.
5. **trace sink** — OTLP contract resolved (Langfuse `/api/public/otel`,
   Basic auth + `x-langfuse-ingestion-version: 4`; Phoenix `/v1/traces`;
   generic `OTEL_EXPORTER_OTLP_ENDPOINT`).
6. **lock** — `spec.lock.json` written LAST (the commit point) with
   `spec_hash` over the behavioral core. Resume refuses on drift unless
   `--force`. The lock also pins `revision_resolved` + `prompt_text_sha`; a
   prompt-text change refuses (DMR-049), and `dataset.sha256` is re-verified
   at worker start and at resume — drift refuses (exit 3) unless `--force`
   re-locks and archives the old generation.

The engine step also refuses a live `modal-vllm` run whose `job.concurrency` is
above 1 while `engine.vllm.max_inputs` is 0 (mock runs are not checked). The
reviewer gets its own checks: `local` must be in-house and a different model from
the sorter, `api` needs an OpenRouter `sorter_reviewer` route, and `jev` is refused
for mock runs and Modal jobs. A mock run with a `decisions` reviewer needs no key: it
registers an offline stub that agrees with the sorter's handoff and answers as
`mock:<model>`, as the extraction gate and closed-field resolver stubs do, so it never
reaches the Decisions API.

## Loop governor (`job.governor`)

Phase 2 of the [correcting-judge design](design/specs/2026-11-26-correcting-judge-design.md) gives a
`task: pipeline` run one budget per document across every node, so a document stops at a recorded outcome
instead of looping until the hard call ceiling (40) refuses it. It is off unless the job sets it, and it is
refused for any other task. `governor: true` takes every default; a mapping sets fields:

```yaml
job:
  governor:
    retries: 3                 # counted rounds: classify and extraction retries, boss entries. An arbiter ruling is not one until the judge has passed the extraction
    calls: 30                  # model calls per document (1-39, below the hard ceiling of 40)
    calls_by_class: {merger_agreement: 36}
    spend_usd: null            # off until the pilot measures cost per type
    sorter_ceiling: null       # L2: a classify retry at or above it goes to the second opinion
    near_empty_chars: 64       # L5: shorter known text goes to review before any model call (0: off)
    link_duplicates: true      # L4: exact or near copies of archived documents are linked, not escalated
    near_duplicate_jaccard: 0.9
```

Before each step that would add a round, the governor checks, in order: a second boss entry
(`boss_repeat`), the retry budget (`retry_budget`), the call budget (`call_budget`) and the spend budget
(`spend_budget`). A second re-extraction counts as a round; a node re-run for a transient error does not.
An arbiter ruling on an extraction the judge has not passed does not count either: that ruling is what
keeps a partial extraction out of the review queue, and the call and spend budgets still limit it, except in judge mode correct, where the pass-through arbiter makes no model call and returns before those checks. A ruling on an
extraction the judge already passed does count when the budget checks run. In judge mode correct any arbiter proposal returns before the counter, so that pass-through ruling is not counted. A spent retry budget archives the extraction the judge already passed instead of paying
for another call. The default of 3 counted rounds is one classify retry, one confidence re-extraction
and one arbiter-ordered re-extraction. The 50-document pilot's default of 2 parked 20 of 50 documents
at 6–10 model calls, 18 of them on the way into that ruling.
A stopped document goes to human review. It is archived with caveats (`archive_with_caveats`) only when its
latest recorded extraction attempt has a `complete` judge verdict and the judge tail's own archive guards hold
(no lost chunks, confidence at the low band or a source-verified verdict, no unadjudicated matter conflict);
a stopped boss entry is never archived. Transient provider errors keep their own limit
(`transient_retry_max`) and still count toward the call and spend budgets. With L1, every HTTP attempt on
the chat, LangChain and Decisions paths counts, a failed one included (a request the guard refused never
went out and does not count). A successful reply that carries no usage is the exception: it is not counted,
because a missing usage block cannot be told from a cache hit that made no request. Cost is reserved only
for guarded (OpenRouter) requests while a budget is armed. The call budget is checked before each round, so a round that starts below it
can still end above it; the hard ceiling stays the backstop. The mechanics are vendor hotfixes HF-018 and
HF-019 ([vendor hotfixes](vendor-hotfixes.md)).

L4 links a near copy only when every archived value that differs from the new extraction appears in the new
document's text: a re-scan read differently. When one does not, the documents differ where the fields do
(template siblings with other parties or dates) and the conflict goes to the Boss as before. L5 reads the
text the materializer would: non-empty inline `doc_text` or `text`, else a text fixture; a binary or missing
source is left to the pipeline.

Each item that the governor touched records it, and a run without the governor gets none of these keys:

- `governor_stop`: `{reason, outcome, node, proposed, calls, retries, spend_usd}` for the first stop
  (`near_empty` stops at `node: intake` with no model call);
- `duplicate_of`: `{doc_id, kind, similarity}` when HF-019 linked a duplicate (`kind` exact or near);
- `governor_skips`: `{classify_retry: n}` when L2 skipped a sorter retry.

The gate report adds a `governor` block (stops by reason and outcome, duplicates by kind, skipped sorter retries
and the documents), and a review the governor sent is typed `governor:<reason>` (`input:near_empty` for L5).

The block is part of the hashed spec when set (not when absent), and HF-018 and HF-019 are in every lock's
`vendor_hotfixes`, so a run locked before this change refuses resume until `--force` (a generation reset; see
[Checkpoint / resume](#checkpoint--resume)). The near-duplicate index is in-process: near copies are found among
the documents this process has seen in the run.

## Subclass extraction schemas (`job.subclass_schemas`)

Phase 3 of the [correcting-judge design](design/specs/2026-11-26-correcting-judge-design.md) (X1,
"narrow and extend"). **Always on for `task: pipeline`**: subclass schemas are used whenever one is
available. Leaving `job.subclass_schemas` unset turns it on for pipeline runs and off for every other task.
An explicit `false` on a pipeline run is refused, and `true` on another task is refused. Every extraction is
sent the schema of the document's **predicted** subclass instead of the whole class schema.
This applies to all five classes: contract (by `contract_subtype`), merger agreement, corporate record,
correspondence and insurance claim (by `doc_subclass`).

The schemas come from a committed file, `config/extraction/subclass_extraction_fields.json`. It is derived
from the label registry `config/extraction/subclass_schemas.json` by `python scripts/build_subclass_fields.py`
(`--check` fails when stale, and `tests/test_subclass_fields.py` checks it too). Every subclass of every class
has an entry:

- **drop**: class fields the vendored Dojo never scores as a value for the subclass (status
  `not_applicable`, `absent_from_dojo` or `documented_absent`), unless a dev, calibration or pool label gives
  the field a value there (the registry's `valued_by_set`). The scorer counts a labeled value, so dropping
  that field would turn a hit into a miss. Today the drops are:
  - contract, every subclass: `maud_clauses` and `merger_consideration`;
  - merger agreement, every subclass: `intent`, `keywords` and `subject_matter`;
  - insurance claim: `cms_source_table` on `auto` and `property`, plus `adjuster` and `denial_reasons` on
    the CMS subclasses and `property`;
  - corporate record: `filing_number` on four subclasses, plus `jurisdiction` and `signatories` on
    `subsidiary_list`.

  Held-out labels never keep a field. The one held-out `filing_number` value on `bylaws` is therefore not
  asked for. SHF-018 does not score a miss on it when the prediction disagrees: the field is named under
  `subclass_unscored` and the raw score still counts it. A dropped field both sides agree on, including
  both empty, stays and is not named. An insurance list item stays when the claim text is missing or the
  prediction states that item. A subclass's own `output_schema_fields` in
  the registry, when present, replaces the class's.
- **add**: fields outside the class schema with dev, calibration or pool labels and an extraction status.
  Today there are none: the corporate entity fields have no labels yet, and correspondence `content_topic`
  and `sentiment_label` are label tasks, not extraction fields.
- **guide**: the labeling-guide text. It replaces a kept or added field's description only when
  `job.schema_guide` is on for the field's class (`true` guides all five classes; a list such as
  `[contract]` guides only those), and never a description `schema_guide` curates. Unset, it is on
  for every `task: pipeline` run (the judge audits against these definitions through HF-041) and every
  isolated specialist task, off for tasks that send no specialist schema, and on for an unlocked
  (ad-hoc) activation; a lock without the key stays off. `schema_guide: false` keeps the vendored text
  and the YAML's earlier spec_hash: every committed pipeline and specialist YAML written before the
  default changed (2026-12-01) says so, outside `examples/` and `production/`. `schema_guide`
  curates contract, corporate-record and correspondence descriptions and five merger entity fields
  (`parties`, `effective_date`, `governing_law`, `financial_advisors`, `legal_counsel`); insurance
  claims have none, so under `true` they get this registry text only (today the merger subclasses
  carry it and the insurance subclasses do not). In contracts and correspondence every registry guide
  entry names a curated field, so the curated text is what the model sees; the curated merger text
  also reaches the merger `other` subclass, which has no registry list. Corporate records use the
  dedicated composer's Dojo schema, which carries the curated text only.

Held-out labels never shape a list: only the `dev`, `calibration` and `pool` counts are read.

The class schema is kept when the predicted subclass is missing, `unknown`, `other` or not listed, or
when `classification_confidence` is missing or below the class's `low` band. The sorter reports no
separate subclass confidence.

For pipeline runs the switch and the file's sha256 are hashed into `spec_hash`. At activation the runtime
refuses a field list whose sha differs from the locked one, so re-run preflight after rebuilding it. HF-023
applies the choice: one specialist instance serves one document's extraction and every chunk window, and it
alone is given the narrowed schema. HF-024 keeps the review consistent with it: the judge's expected-field list and the
extraction the judge, the arbiter and the retry summary read leave out the dropped fields (and list the added
ones). The next document, and a fallback extraction, see the class schema. A confidence that is missing, NaN or not
a number falls back.
A corporate specialist whose `extract` another hotfix wraps (a dedicated corporate schema composer) keeps that
hotfix's schema; the other classes are unaffected. HF-023 changes the hotfix set, so a run whose lock records a
set from before it is refused on resume; re-lock it with `--force`, and the new pipeline lock turns subclass
schemas on. A lock from before the hotfix layer records no set and has no `subclass_schemas` key, so when it
resumes it runs with class schemas. Preflight resumes it only while it has no checkpoint, and a direct run
refuses it once work has started. An ad-hoc pipeline eval
with no lock uses the committed field lists.

### Subclass field note (`job.subclass_field_note`)

The promoted specialist prompts are frozen, class-level text written before subclass schemas. Some of them
name fields a subclass schema no longer requests. The MAUD merger prompt, for example, sends consideration
and exchange-ratio language to `subject_matter` or `keywords`, which every non-fallback merger subclass drops (all but `other`). The strict
schema stops a dropped field from being written, but not its content from moving into a field that is still
requested (for mergers, `maud_clauses`).

`job.subclass_field_note: true` (pipeline runs only; off by default and hashed only when set) appends a short
block after the system prompt of a specialist that was sent a narrowed subclass schema. The block names the
class and subclass, lists the fields the subclass does not request ("leave that content out; never move it
into another field"), and lists any fields it adds.

- The promoted prompt stays the head of the system prompt, byte for byte. LangChain specialists append the
  note after `augmented_system_prompt()`, and legacy `agents` specialists after `system_prompt()`.
- The note is built from the two schemas only, so it follows the committed field lists.
- A fallback to the class schema, and a subclass whose requested fields equal the class's, get no note.
- A corporate specialist whose `extract` another hotfix wraps (a dedicated corporate schema composer, as in #425)
  keeps that hotfix's schema and gets no note, as HF-023 leaves it alone.
- No hotfix ID is taken: the note rides on HF-023's per-instance wrapper.

Adoption is an A/B: `config/runs/sx-note-s1-on.yaml` is the Phase 4 stage 1 baseline
`config/runs/p4-s1-verify-gov-off.yaml` with only the note on
(`test_the_note_ab_arm_differs_from_its_baseline_only_in_the_note`). Plan:
[`docs/design/plans/2026-11-27-subclass-field-note.md`](design/plans/2026-11-27-subclass-field-note.md).

## Core-only extraction (`job.core_fields`)

`job.core_fields: v1` or `v2` (pipeline runs only; off by default and hashed only when set, so every existing run YAML
keeps its spec hash) makes every extraction path of the run ask a specialist for only the core fields of its
class, and scores each document on only the fields it was asked for. It is an experiment switch: the default
extraction, the deployed pipeline and the vendored repositories are unchanged. Design:
[`docs/design/specs/2026-12-03-core-only-extraction-design.md`](design/specs/2026-12-03-core-only-extraction-design.md);
plan: [`docs/design/plans/2026-12-03-core-only-extraction.md`](design/plans/2026-12-03-core-only-extraction.md).

```yaml
job:
  core_fields: v2            # the list in config/extraction/core_fields_v2.json (v1: the frozen checkpoint)
  subclass_field_note: true  # optional; step 1 of the comparison adds the existing note
  core_subclass_schemas: false  # optional; default (unset) asks for the subclass schema, false the class core only
```

**Subclass schemas on or off.** The v2 list carries mailroom-dojo's derived subclass schemas (all 54 on dojo
`develop`, checked 2026-12-09): a confidently sorted document is asked for its subclass's schema (the class core
plus its add-on, minus its excludes), any other document for its class core. That is the default. With
`job.core_subclass_schemas: false` every document is asked for its class core alone; the subclass names stay
listed, so the confident path (merger choice, guide text) is unchanged and only the fields change. Today the two
differ for nine corporate subclasses (the `governing_records` family's `jurisdiction`, `effective_date` and
`signatories`) and for `all_stock` mergers (which drop `per_share_cash_amount`). The switch needs
`job.core_fields`, is hashed only when set, and the lock's list sha is still taken of the committed list.
`sandbox rescore --fields core_v2` re-scopes with the subclass schemas on.

**What a core run does.**

- The field list is `config/extraction/core_fields_<version>.json`, built by `python -m mailroom_sandbox.core_fields build`
  from the label registry and the reviewed choice file `config/extraction/core_fields_choice_<version>.yaml`.
  The thresholds that choose fields live in the choice file, never in code. A released list is frozen by sha256
  (`core_fields.FROZEN`; v1 and v2 both are): `build` writes nothing for it and `check` compares its bytes with
  the pin, so an edit to its choice file or the registry has no effect. A correction is a new version.
- HF-064 sends the class schema restricted to the class core plus the confident subclass's add-on (minus its
  excludes) on every path (choice, fallback, corporate composer, merger retries, chunked reads, retries), or the
  class core alone on every path with `job.core_subclass_schemas: false`; a fallback gets the class core alone,
  never the full class schema. The class's one clause track (`cuad_clauses`, `maud_clauses`) and the merger
  `agreement_date` stay requested. See [HF-064](vendor-hotfixes.md).
- Downstream of extraction, every reader sees the requested fields only: the judge's expected-field list, the
  fields the judge, the arbiter and the retry summary see (HF-024, HF-042), the judge's field contract and
  flagged-field enum (HF-041, HF-061) and the evidence confidence (computed on the schema sent). With
  `job.subclass_field_note`, every specialist, the corporate composer included, ends its prompt with the list
  of fields its prompt names but the run does not ask for, so that content is left out rather than moved into
  a requested field. On the native specialists (insurance, correspondence, corporate) the note follows the
  skill reference `_call_llm` appends, which tables every class field, so the prompt never ends on fields the
  note says not to fill; a full-schema run's subclass note keeps its place.
- A stored core result whose specialist returned at least one parsed reply also carries `schema_fields_replied`:
  the top-level keys of the specialist's own structured replies (every chunk window and retry since the
  set-up; a parse failure adds none), recorded before the pipeline pads the reply to the full class schema or
  back-fills fields. A document whose every reply failed to parse has no record and is left out of the reply
  scores. The run scores add `reply_recorded_docs` (the documents with a record), `reply_core_only_docs`,
  `reply_core_only_rate` and `reply_unrequested_keys` (each unrequested key with the number of documents whose
  reply carried it), so form adherence is read on what the model returned. `extra_schema_key_docs` still reads
  the padded result against the full class schema.
- Each stored result carries `schema_fields_requested` (the extraction fields of the schema chosen for the
  document: the scope it is scored on, recorded before a `fields_only` retry narrows a later call),
  `core_fields` (the list version) and `schema_fields_class` (the extraction class the request was set up for). SHF-035 reads
  them and scores the row on those fields only: an unrequested label is neither a miss nor a false positive, a
  back-filled value (`record_type`, `communication_type`, `claim_type`, `cms_source_table`, `intent`) is not
  scored, and a row whose labels are all unrequested is unscored, not zero. A misclassified row (its stored class
  is not its true class) is scored on its true class's class core instead, so a sorter error is scored, never
  unscored: a label its extraction did not fill is a miss, as on a full row (a field both classes share, such as
  `parties` or `agreement_date`, can still match). A full-schema row scores exactly as before. See [SHF-035](scoring-hotfixes.md).
- The lock records `core_fields_sha256` (next to `subclass_fields_sha256`); activation refuses a run whose list
  bytes differ from the locked sha.
- Core-run headlines are not comparable with full-schema headlines of the same documents. Compare them on the same
  requested fields: `sandbox rescore --fields core_v1` (or `core_v2`) or `--fields-from`
  ([rescore](rescore.md#scoring-on-a-core-field-set)), or the paired report below.

**Refusals.** The spec is refused (at validation, before any spend) when:

- the task is not `pipeline`;
- `job.merger.subclass_fields` is also set (two narrowings of the merger schema);
- `decision_slots` sets `archive_gate`, `field_review` or `closed_field_resolver` to anything but `baseline`, or
  sets a `gate_key_fields` key: those slots read per-field support and are not yet adapted to requested fields;
- an `extraction_gate:` block names a question set without `requested_key_fields: true`: a gate that still asks
  every key field would read each unrequested one as "empty although stated". Use `extraction_gate_v1.4.0` or later,
  which asks only the requested key fields (a spec with no `extraction_gate` block is unaffected).

Activation also refuses a core-list sha mismatch. A core run is a paid run like any other: the caps
(`job.max_wall_seconds`, `job.api_cost_cap_usd` or `job.cost_cap_usd`) and the spend gate apply unchanged.

**Step 1 spec.** `config/runs/core-only-step1-dev.yaml` is `config/runs/verification/live-dev-rc17.yaml` (the
current dev pipeline spec: rc.17 labels, the 30 fixed dev documents of `live-dev-rc17.ids`) with only
`job.core_fields: v2` (the mailroom-dojo-aligned list; v1 stays the checkpoint), `job.subclass_field_note: true`,
`dataset.staged_overlay: 9.3.1-rc.19` (the newest
pinned cut, which preflight requires; the base's rc.17 no longer passes it), the decision reviewer, the run id and
the tags changed. Every chat node runs `qwen/qwen3.7-flash` (the plumbing smoke test every experiment starts with)
and the decision reviewer is the OpenAI Decisions model, `openai/gpt-6-luna-decisions`, on question set 3.1.0 at
the cutoffs of `reviewer-calibration-luna-decisions-v3.1.0-train-half` (the base runs 3.5.0 on
`typesafe/jev-1.14`, whose cutoffs are jev's; luna has no 3.5.0 calibration).
Its full-schema arm A is `config/runs/core-only-step1-dev-arm-a.yaml`: the same spec without `job.core_fields` and with the note off (both arms keep the same specialist prompts; only the core arm adds the note), checked by `tests/test_core_extraction.py`. Both lists are frozen (`core_fields.FROZEN`, ADR-0002): `build` rewrites neither and `check` compares their bytes with the pinned sha256, so stored v2 rows always score on the list they ran with; a change is a new version. It is not launched; a
person launches it through the spend gate with their own initials.

### Paired core report (`job/pair_report.py core`)

Compares a full-schema run (arm A) with a core run (arm B) of the same draw from their stored run directories,
with no model call and no spend. It lists every locked setting (`spec_core`, plus the lock's resolved
`prompt_text_sha`) the two arms differ in outside the core
switch (`job.core_fields` and its sha, `job.subclass_field_note`, `job.core_subclass_schemas`, trace tags) under `spec_mismatch` and warns about
them, since a different reviewer, model, prompt or label cut would otherwise be credited to the schema:

```bash
python -m mailroom_sandbox.job.pair_report core ARM_A ARM_B [--seed N] [--out PATH] [--json]
```

`ARM_A` and `ARM_B` are run directories (`data/runtime/runs/<run_id>`). Both arms are rescored from their stored
answers with the current scorer (arm B's stored scores are not reused, so a scorer change can move arm B's
figures), each on the field set arm B recorded for each document, so a fallback that dropped an add-on does not
score the add-on in arm A either. The report prints as markdown (or JSON with `--json`, or to `--out`); `--seed` (default 0) seeds
the paired bootstrap intervals, 2,000 resamples per statistic, and the same seed gives the same report.

Sections: per class and subclass the per-field accuracy of each arm with the paired per-document delta and its
interval (`fields`, with `core_mean`; the clause tracks `cuad_clauses` and `maud_clauses` are separate rows, outside
`fields` and `core_mean`), `no_core_truth` (paired documents with no scored core field; a document arm B
misclassified is scored in both arms on its true class's core, so it is scored in arm B, not counted here), `adherence` (schema
validity and pipeline failures), `cost` (tokens, USD and latency per document), `confidence`, `routing` (judge
verdicts, extraction gate verdicts, review rate, wrong archives and outcomes by the gate's own definition) and
`relations`; plus `unpaired`, `label_mismatch` (documents whose class, subclass or expected fields differ between
the arms, left out), `field_set_mismatch` and `exclusion_mismatch`. A figure with no
measurement is shown as unmeasured (`None`), never as 0.

- **`relations` compares inputs.** The relations output is not stored on an item, so the section compares what the
  scan reads from the stored extraction, the `keywords` and `subject_matter` values (an empty value equals an empty
  value), and says `basis: "inputs"`. A difference there is a difference in what the relations scan would be given,
  not a measured difference in its output.
- **`unpaired`** lists every document not scored by both arms as `{id, arm, reason}`, never filled with 0.
  Reasons: `missing` (no dataset row in that arm), `crashed` (the gate's own outcome: no item, a failed or errored
  item, or a prediction carrying an error) and `unscored` (an item with no extracted data). Crashed documents also
  count in `adherence`.

The report refuses (`refused: <message>` on stderr, exit 1, nothing written) when SHF-035 is not current; arm A
carries the core marker (it must be a full-schema run); arm B has a scored result with no `core_fields` request
record (it is not a core run); no document was scored by both arms; every paired document has different labels in
the two arms; or a run directory lacks `dataset.jsonl` or `items.jsonl`.

## Correcting judge (`judge:`)

Phase 4 of the [correcting-judge design](design/specs/2026-11-26-correcting-judge-design.md) (plan:
[`docs/design/plans/2026-11-26-phase4-correcting-judge.md`](design/plans/2026-11-26-phase4-correcting-judge.md)).
A top-level `judge:` section on a `task: pipeline` run changes how the judge rules; it is refused for any other
task, and without it the judge is today's and nothing is recorded.

```yaml
judge:
  mode: correct                 # verify: today's judge plus the record; correct: a judge that rules on fixes
  model: qwen/qwen3.7-plus      # correct mode only (default)
  models_by_class:              # correct mode only (default)
    merger_agreement: deepseek/deepseek-v4.1-flash-1017
  references: train_pool        # off (default) or train_pool; catalog is refused until a catalog source exists
  reference_pool: config/judge/reference-pool-runbook-v2.jsonl   # only with train_pool
  max_examples: 2               # 0-2 labeled examples of the same class and subclass
  max_example_chars: 3000
  max_attempt_chars: 4000       # earlier extraction attempts of this document
  field_definitions: specialist  # specialist (default): the definitions the specialist read; guide: the curated text
```

**`field_definitions`** chooses the ruling prompt's field definitions. `specialist` (the default for new locks) shows
each requested field's description from the request schema the specialist was sent, so the switches that
shaped that schema (`job.schema_guide`, the subclass field-list guide, `confidence.specialist_field_definitions`
for corporate records) shape what the judge reads too, and a field the specialist got no definition for gets
none. `guide` is the earlier behaviour: the curated `schema_guide` text whatever the specialist read, plus the
subclass field-list guide, with no definition for CUAD/MAUD, intent, corporate extension or insurance fields. A
lock from before the key keeps `guide`; in `mode: correct` the key is part of the locked `judge:` section, so it is
hashed. A `mode: verify` section leaves it out (only the correcting judge reads it), so a verify spec keeps its hash.

Quote `"off"` in YAML: a bare `off` parses as false (the spec reads false as `off` too).

**`mode: verify`** keeps the vendored judge, arbiter and retry, and records each verdict and the extraction
before the judge (HF-025). It runs on the pipeline's own judge model, so `model`, `models_by_class` and
`references` are refused with it, and it adds no preflight price or route check.

**`mode: correct`** replaces each judge pass with one ruling (one call, one re-ask on a parse failure). The
prompt puts the whole document first, then the extraction (requested fields only: the class schema after the
subclass drops, without `confidence` or `reasoning`), the field definitions, this document's earlier attempts
and, with `train_pool`, up to two labeled examples. The judge rules `accept` (with fixes), `retry_fields`
(naming fields) or `human_review`, mapped to the vendored verdicts `complete`, `partial` and `incomplete`.
The safety rules:

- A fix is applied only when `judge_fixes.verify_fix` checks it: the field was requested and is a target
  field of the class, the value is not blank (a fix never erases a field), the quote is found in the document,
  and the located text supports the value under the gate's value rules. Nothing in the check calls a model.
- An accept that leaves a wrong field unfixed becomes a retry on the first ruling and a person on the second.
  Its verified fixes are still applied before the retry.
- A retry asks the specialist for the named fields only and keeps every other extraction field (HF-027), then
  returns to the judge for its second, final ruling. A second ruling never retries; a retry with no fields goes
  to a person. A re-read that fails (unparseable, guardrail-failed, unsupported or schema-invalid) goes to a
  person without a second ruling; a transient-error loop or a Boss conflict keeps the vendored route.
- After fixes are applied the matter conflict check runs again; a conflict a fix created is parked for a person,
  never archived.
- The arbiter makes no call; the judge's ruling is final (HF-026), and the pass-through is not a governor
  round. Rulings and the retry count toward the governor's call and spend budgets.
- A document longer than the judge model's context, or a reply that does not parse twice, goes to review
  (`judge_input_too_long`, `judge_parse_error`).

So every document ends within two rulings and one field retry.

**References.** `train_pool` reads the committed pool `config/judge/reference-pool-runbook-v2.jsonl`, built by
`python scripts/build_judge_reference_pool.py` (`--check` fails when stale): the truth labels of the runbook-v2
`calibration` and `pool` documents only, merged in the scorer's own order (`gold_labels.apply_near_gold`), so an
example never shows a value the run is not scored against: interim truth labels (`use_as_truth`, not `disputed`),
then the near-gold overlay `data/labels/gold-overlay` (checked against its manifest) on fields interim does not
give and over an interim gate gap fill (SHF-010; an `original_header` fill and an interim correction stand). Hub
ground truth is not read (it needs the dataset); no overlay label carries a Hub value, so a Hub-labelled field is
left out rather than shown wrong. A row's subclass is stored, and looked up, as its canonical token
(`endorsement`, not the Hub's `Endorsement`), so a contract's `contract_subtype` finds its examples. At most two
240-character evidence quotes are kept per field, and an example
shows only the fields the judge is asked about. Preflight refuses a train_pool draw that holds a calibration or
pool document, or one sharing a leak component (thread, matter or text) with the pool, and the judged document is
never its own example. A label change (#425, #439) makes `--check` fail until the pool is rebuilt and re-locked.

**Preflight and lock.** In correct mode preflight refuses a judge model with no price in
`config/api_prices.yaml`, no provider pin in `config/provider_pins.yaml`, no OpenRouter route, or a missing pool
file. The spend cap prices the judge models. The section, with the pool's sha256, is hashed into `spec_hash`
(absent, the hash is unchanged); activation refuses a pool whose bytes differ from the lock. HF-025 to HF-027
are in every lock's `vendor_hotfixes`, so a run locked before this refuses resume until `--force`.

**Record and reports.** Each judged item records `judge_rulings` (pass, ruling, score, reason, checked fixes,
retry and wrong fields, model), `before_judge`, `judge_corrected` and `judge_conflict`. The gate report adds a
`judge` block (rulings, applied fixes and their accuracy against the headline truth, skipping a label SHF-015
drops as stale, retries, scores before and `after judge`,
calls, judge-related calls and cost per judged document, cached prompt tokens, review and wrong-archive rates,
crashes, matter conflicts and governor stops), and the routing audit a `judge` section.
`gate_compare.judge_compare(baseline_dir, judge_dir, bars, stage=...)` applies the design's success rules to two
runs of the same documents: judge-related calls per judged document cut by at least half, cost per judged
document no higher by class, the paired score delta at most 2 points below (bootstrap interval; gating from
stage 2), no more wrong archives, and no crash from the hard call ceiling.

**Stages.** The stage configs are `config/runs/p4-s1-*.yaml` (dev-look1, 300 documents: verify with the governor
off and on, correct with and without references) and `config/runs/p4-s2-*.yaml` (dev, 900 documents: verify and
correct with references); each header states its cap arithmetic. Run the R01 smoke
`config/runs/rb1-r01-smoke-qwen3.7-plus.yaml` first. Every stage is paid and needs a person's initials.

## Attempt hygiene (Phase 5 part 1)

Two opt-in switches for the OpenRouter route, where every document is read in one call, so the
chunk-merge fixes never run. Neither adds a model call. Design:
[`docs/design/specs/2026-11-27-phase5-attempt-hygiene-design.md`](design/specs/2026-11-27-phase5-attempt-hygiene-design.md).

### Keep the best-judged attempt (`confidence.keep_best_attempt`)

`confidence.keep_best_attempt: true`, globally or under `confidence.by_class.<class>`, turns on the
vendored #254 selection. The report and the review handoff use the best-judged extraction attempt
instead of the latest:

- candidates have a judge verdict and passed the schema and quality gate;
- they rank `complete` > `partial` > `incomplete`, then by confidence, and a tie keeps the latest;
- a Boss conflict pins the latest;
- an archived document never takes an earlier attempt that is still unsure or below the coverage
  floor.

Routing never reads the flag. Only a real boolean is accepted. It is refused with `judge: mode: correct`,
whose verified fixes are not in the attempt history. The routing audit reports it per class, and an
older lock that never set it reads as unknown.

### Evidence check (`job.evidence_check`)

`job.evidence_check: true` turns on HF-029. A one-call read's `cuad_clauses` and `claim_checklist`
items (`"<Category>: <quoted span>"`) are checked against the whole document with the vendored
single-window evidence test. `action_items` and `denial_reasons` are not checked: they are summaries, so
a whole-item quote test drops true ones.

- a string item is dropped only when it has a checkable quote and neither it nor a reasoning quote for
  its field is in the document; short (unverifiable) and non-string items stay;
- drops are recorded under `_evidence_dropped`, which the judge, the arbiter and the correcting judge
  never see (they strip `_` keys);
- a chunked read keeps its `chunking.merge` policy;
- a drop that would leave the extraction empty is skipped (`_evidence_skipped: "would_empty"`), so the
  check never fails a read or adds a retry;
- an error inside the check is logged and the read passes through unfiltered;
- on a judge-ordered field-only retry (HF-027), the fields carried over from the previous extraction
  keep their part of its `_evidence_dropped` record, and the re-read fields get a fresh one;
- a read that was also given page images (a scanned document) is left alone and marked
  `_evidence_skipped: "pages"`, since a clause read from an image has no quote in the text layer.

The check itself makes no model call, but a filtered extraction can draw a different judge ruling,
and so a bounded retry or arbiter call; the run's budgets and caps still bound it. HF-029 marks itself
stale (not applied) if the vendored evidence fields or the 12-character span minimum change. Preflight
also refuses `keep_best_attempt` arriving from the taxonomy overlay or `config/components.yaml` with
`judge: mode: correct`.

Pipeline runs only; hashed only when set. The gate report counts the check per document
(`evidence_dropped` per field, `evidence_skipped` with its reason for a read left unfiltered) and in an
`evidence_check` block: items dropped per field and per class, skipped reads by reason and the
documents involved. A run without drops has no such block. The record never changes a score.

## Merger reads and long-document head reads (Phase 5 part 2)

Design: [`design/specs/2026-11-27-phase5-merger-maud-design.md`](design/specs/2026-11-27-phase5-merger-maud-design.md);
plan: [`design/plans/2026-11-27-phase5-merger-maud.md`](design/plans/2026-11-27-phase5-merger-maud.md). Every
switch is off unless set and hashed only when set.

### Merger reads (`job.merger`, HF-030; pipeline runs)

```yaml
job:
  merger: {subclass_fields: true, question_groups: true, gap_retry: true}   # groups: 1..3, default 3
```

- `subclass_fields` asks each merger subclass only for its valid fields (the committed
  `config/extraction/merger_tables.json`, from `scripts/build_merger_tables.py`); `question_groups` and
  `gap_retry` require it.
- `question_groups`: after the one whole-document read, the MAUD questions are re-asked in up to three groups,
  each from the sections the locator (`merger_sections`, rules in `config/extraction/merger_section_rules.json`)
  finds for its questions. The owning group's valid answer wins, then the main read's; entity fields always stay
  the main read's. A question whose section is not found keeps the main answer (`_maud_section_missed`); a
  failed group read keeps the main answers (`_maud_group_failed`). Nothing is read from the whole document again.
  The locator takes a numbered heading's first occurrence, skips table-of-contents lines, and tries each key's
  titles in their listed order; `tests/test_merger_tables.py` locks the rules file's digest, and the run's spec
  hash carries it (`merger_section_rules_sha256`). `python scripts/check_merger_sections.py` reports, offline,
  how many calibration-set mergers each key is found in and under which headings. It does not read a run's drawn set.
- `gap_retry`: one targeted retry per document, from sections only, for missing or invalid MAUD items and empty
  required entity fields: the subclass's own amount field or fields (none for an unknown or `other` subclass), or
  the dropped consideration field after a subclass disagreement. A re-extraction repeats the group reads but
  never a second retry (`retry_skipped: once_per_document`).
- With `question_groups`, a correct-mode judge retry that names `maud_clauses` re-asks only the questions its
  fixes or reason name, from their sections; naming none re-asks every question from sections.
- `confidence.by_class.merger_agreement.judge_max_passes: 0` skips the merger judge: HF-030's route rule sends
  an in-band extraction to the report and a low one to a person. The vendored routers ignore 0, so preflight
  refuses it without `question_groups`.

Each read is recorded under `_merger_reads` (group calls and characters, retry calls, targets). Preflight
prints a `merger_reads` block: the switches, the merger judge settings and the estimated whole-document-read
equivalents per drawn merger (sorter + intake shares + 1 + group excerpts + one gap retry, as fractions of
the document).

### Long-document head reads (`job.long_document_head`, HF-032 and HF-033; pipeline, sorter and isolated runs)

An API-routed read of a document over 150,000 characters is cut: the sorter sends its first 120,000 and last
8,000 characters in one window (HF-032) instead of being refused by HF-010, and intake reads its first 40,000
(HF-033). A head-read intake never replaces the document's text (`clean_refused: head_read`), so extraction
still reads the whole document. Each cut is recorded as `head_read` (agent, characters sent, document
characters) on the item, including on sorter-only (`task: isolated`) items.

### The offline merger entity check

`python scripts/merger_entity_check.py --run <run> --labels <jsonl> [--baseline <run>]` scores a finished run's
17 merger entity fields (the pinned 16 and `agreement_date`) and the consideration with the suite scorer against interim, near-gold or gold labels,
next to MAUD accuracy; it is never the headline score. An unlabelled field reads `unlabelled`, never 0; a
document whose text changed since labelling is not scored. A null label is not scored either, but a value read
where it says the field is absent is counted (`filled_on_null`, per field and in total). Near-gold numbers stay unverified until a human
spot check is recorded (`python scripts/merger_spot_check.py --labels <jsonl> --seed <n>`, then
`--record <sheet>`); under 0.90 agreement the digest says not to cite them. Each label file keeps its own
spot check, so an unchecked file never borrows a checked one's of the same name. The check never writes the run
or the baseline.

The confirming arms are `config/runs/p5-s2-merger-reads.yaml` (the stage-1 baseline plus the switches) and the
paired sorter check `config/runs/p5-s2-head-sorter-{off,on}.yaml` on the 79 dev documents over 150,000
characters (`config/splits/runbook-v2/dev-long.*`, from `scripts/build_long_dev_ids.py`, local only).

### Measuring both offline

```bash
python scripts/replay_attempt_hygiene.py --run p4-s1-verify-gov-off
```

The replay reads a finished pipeline run and never writes it. In a fresh child process (so a Python
caller's own runtime is left alone), it activates the run's lock with `keep_best_attempt` forced on and scores the latest, the selected and the filtered extraction of every
document with the gate's own scorer. Contracts also get CUAD false and missed clauses before and after
the filter. It prints a digest with the design's adoption bars and writes the full result to
`data/runtime/replays/<run_id>.attempt_replay.json`. Activation rewrites the shared
`data/runtime/taxonomy.yaml` (as preflight does), so do not replay while a run is being prepared in
the same checkout. The digest counts documents with an attempt history; with none (items stored
before pipeline items kept it), bar A reads "no evidence" rather than not met, so run stage 1 from a
checkout that includes this change. The replay cannot see page images, so it filters a scanned
document that live HF-029 would leave alone.

A correct-mode run is refused (its attempt history does not hold the judge's fixes), and so are a run
whose checkpoint still says `running`, a `dataset.jsonl` that no longer matches the lock's digest, and an
`--out` inside the source run. A failed or aborted document is skipped and counted, since the gate scores
it 0 whatever it extracted. A human-entered extraction is scored but never filtered, because HF-029 only
sees the specialist's read.

Its numbers are an offline estimate. Selection is exact, because routing never reads the flag. The
filter is not: the run's judge rated the unfiltered extraction. Launch the confirming arm
`config/runs/p5-s1-evidence-on.yaml` (a person's initials at the spend gate) only when
`bars.evidence_meets_confirming_arm` is true.

## Read ranges (`job.trace_reads`)

A `task: pipeline` run records which character ranges of each document's working
text (the text after intake) every LLM or decision call contained, so the
[floor viewer's DOCUMENT panel](floor.md#document-panel-what-each-agent-read) can
show whether the agent that had to extract a value ever saw it. It is on by
default; set `job.trace_reads: false` to turn it off. The key must be a boolean and
is never hashed, because recording does not change routes, scores or costs. With it
on, each pipeline item in `items.jsonl` gains a small `reads` block of counts
(`read_calls`, `read_errors`, `read_ms`) and nothing else about the item moves.

The recorder reads the value from the run's lock, not from the YAML. Because the key
is not hashed, editing it on an already prepared run does not change the lock: a
re-preflight still says `prepared` and adds a `trace_reads` check naming the value
the lock keeps. To apply the new value, re-lock with `preflight --force`, which
archives the whole generation (finished items, `reads.jsonl` and `doc_texts/`
included). A lock written before the key existed counts as `true`.

- `prompts.jsonl` records what each request sent, under the same switch. Each distinct text
  (system prompt, output schema with its `job.schema_guide` descriptions, Decisions questions,
  the handoff, a user message) gets one `{"kind": "text", sha256, role, chars, text}` row the
  first time it is seen; every request then gets a `{"kind": "call", doc, node, agent, model,
  call_path, parts}` row whose parts name those texts by hash. A user message is kept as its
  first and last 3,000 characters, because it carries the document. A Decisions request records
  its questions and closed-field handoff, never its document. A resume reads the hashes already
  in the file and does not write a text twice. The floor's node card lists these prompts
  ([floor](floor.md)).
- `reads.jsonl` gets one line per call:
  `{doc, call, agent, node, ts, basis, ranges, request_chars, matched_chars, doc_chars}`
  plus `unplaced_pieces`, `skipped` when matching was skipped, `ranges_approx` when more
  than 64 disjoint matches forced the smallest gaps closed (a merged range then also spans
  unread text, so the ranges locate approximately what was read — `matched_chars` stays
  exact), and, on working-basis
  calls, `text_hash` (sha1 of the working text's UTF-8 bytes, first 16 hex characters). `ranges` are
  half-open `[start, end)` offsets into the working text. There is no text in it.
- `doc_texts/<sha1(doc)[:16]>.txt` holds each document's working text. The last write
  wins: a resumed document replaces the file (atomic rename, bytes written as UTF-8
  with no newline translation). `doc_texts/index.jsonl` maps the document id to the file
  name and to the same `text_hash`, one line per document: a rewrite with different text
  replaces the line, and a line lost in a crash is added again on the next write. The
  floor digest recomputes the hash from the stored file and withholds the bands when it
  differs from the records' (an attempt that rewrote the text and died before reading).
  `debug.reads` also carries that stored file's own `text_hash`, which the document panel
  compares against the tag of the text the endpoint serves (refetching once per digest
  generation on a mismatch, then keeping the response with its bands withheld).
  Where the text goes: into the run store (`data/runtime/runs/<run_id>/doc_texts/`), and
  from there to the floor server's loopback endpoint for the document you select. A
  remote Modal job also copies `doc_texts/` to the Modal volume with the rest of the run
  directory and pulls it back (the same volume already holds `dataset.jsonl`, which has the
  same text). No code path puts it into Langfuse or other trace spans, `items.jsonl`,
  `nodes.jsonl`, logs, the floor digest or its export, or git.
- A call made before intake finished is matched against the dataset row's raw text
  and marked `basis: "raw"`. A document above the matcher's size limit is not
  matched (`skipped: "size"`).
- A request is recorded once the call guard lets it go out (`job.api_cost_cap_usd` and the
  per-document call ceiling): a call the guard refuses never shows as read, and a retry
  inside one logical call counts once. Calls on a route with no guard are recorded when
  the call returns or fails.
- Chat agents record only the document-bearing part of the request: the user message
  plus a system prompt passed as a plain string. `request_chars` and `matched_chars`
  are measured over that portion, not the full request on the wire. Decision requests
  mask card numbers, which show up as small gaps in the ranges.
- `unplaced_pieces` counts the request's blank-line pieces of at least 12 non-whitespace
  characters that could not be placed — not in the document, the per-request uniqueness
  budget spent, or the piece's gap too large to scan — so such a request is shown as
  partly measured rather than fully covered. A capped call (`ranges_approx`) keeps
  `matched_chars` exact but its merged ranges span unread text.
- A pipeline run's `nodes.jsonl` now also carries records for documents that reach
  `classification_arbiter`, which was not tracked before, whether or not
  `job.trace_reads` is on. That node runs on the `arbiter` agent, so its records
  name `arbiter` and that agent's model, and its chat reads are recorded as `arbiter`.
- Remote (Modal) runs upload and pull `reads.jsonl` and `doc_texts/`, but the job
  worker records them only after it is next deployed. Until then a remote run shows
  "not recorded". Unverified: that redeploy is a paid, live step.
- Run stores made before this feature show "not recorded for this run".

## Checkpoint / resume

- `items.jsonl` is the progress source of truth; `checkpoint.json` is the
  atomic mirror. On every load the torn tail is truncated and the cursor is
  recomputed from items (self-healing).
- `run_job` appends one `items.jsonl` row per item (index, expected,
  predicted, ok/error, latency, ts), then writes the checkpoint.
- Ctrl-C → `paused`; errors retry up to `max_retries`; `fail_fast` marks
  `failed` (with `concurrency > 1` it stops *scheduling* new rows; in-flight
  rows finish and persist — their GPU work is already spent). `task: pipeline`
  applies both per document: a document that raises runs again up to `max_retries`
  times (never after an API call guard refusal or once a wall, GPU or API cap is
  reached; the per-document call ceiling counts every attempt's calls), and one
  that still raises is an error row carrying its billed usage. A retry restarts the
  whole graph, so by default only an attempt that made no model call runs
  again; one that made calls is an error row at once rather than paying for its
  completed sorter, extraction and judge calls twice. `job.retry_billed_documents:
  true` restores the retry of billed attempts (hashed only when set). A document
  the graph parked because the provider stayed unreachable (`transient_error`
  still set when it reached review, the vendored `transient_exhausted` cause) is
  not a pipeline decision: it raises `ProviderUnavailable` and follows the same
  rules, so an outage becomes error rows (`error_count` in the scores), never
  human-review parks. Without `fail_fast` the run goes on. Resuming a run that crashed or was paused re-runs
  its error rows, and the answer replaces the row (`RunStore.replace_item`), its
  billed usage kept as an `api_usage_of_failed_document` event. A `failed` or
  `done` run is final: `resume` returns its summary and re-runs nothing.
- A run with `job.api_cost_cap_usd` refuses to start when the provider-pin
  wrappers that guard each API call are not installed (`provider_pins.spend_guard_missing`).
- Every provider-pin ledger row of a run is written to the run store's
  `served.jsonl` (archived with its generation, pulled back from Modal), with or
  without `SANDBOX_SERVED_LOG`; a pipeline item records its own calls under
  `pred.served_calls`. `resume` of a
  per-item task never re-runs completed rows: it skips by completed **index**, so concurrent
  runs whose items completed out of order resume exactly (the old
  contiguous-cursor skip would silently drop rows).
- **`concurrency: N`** (job block, `[1, 64]`) runs N rows in parallel so a
  vLLM endpoint's continuous batching fills up — offline evals are a
  throughput workload (Modal `vllm_throughput` exemplar). Workers only
  compute; every RunStore write and progress event happens on the main
  thread, and each row runs in a copied context so the pipeline's
  contextvar run limits and trace state stay per-doc isolated.   Recommended:
  4-16 against a Modal-hosted vLLM (JobSpec default is **4** — the efficient
  conservative sweet spot); set `concurrency: 1` explicitly for CPU Ollama or
  per-item latency-sensitive runs.
- **Modal mode**: immutable lock content identifies the complete generation,
  including its UUID, prompt text and dataset bytes. A new upload uses
  `/runs/.generations/<lock_sha256>/<run_id>` on `sandbox-runs`, with no
  `--force`; mismatched legacy directories are left untouched. An exactly
  matching original `/runs/<run_id>` directory remains resumable. Deploy the
  updated worker before dispatching this protocol; old worker images do not
  understand the new path/expectation payload.
- Spawn expectations and worker progress/terminal values carry the exact
  generation identity. The worker reloads its mounted view before checking
  the expectation, validates before activation, and commits terminal artifacts
  before publishing terminal state. Dict keys include lock content identity.
  Stamped runs reject unstamped/stale terminal caches. Old-format worker
  progress needs a matching legacy lock and a heartbeat after lock creation.
- Terminal pulls validate the fetched lock, dataset, prompt, checkpoint and
  transferable JSON/JSONL in staging before changing local artifacts. Malformed
  diagnostic `nodes.jsonl` rows are skipped with a warning in the staging copy,
  matching `RunStore.iter_nodes`; corrupt results, lifecycle records or generation
  identity still refuse the pull. The remote source remains unchanged. Local
  immutable files and writer/control lock inodes stay intact. Finalization
  imports only matching run/spec/generation/task records; a refused pull makes
  status/watch fail instead of reporting completion.
- Resume attaches to a known matching live call. Re-fire requires an expired
  cooldown and result-path proof of termination; unknown status fails closed.
  These checks are not a distributed dispatch lease. Two independent clients
  without a shared recorded call ID can still race to dispatch the same
  generation, as in the baseline worker. Serialize control operations for one
  run across clients; different runs remain independent. This proposal adds
  no atomic lease or unsafe stale-owner takeover. Interrupted no-force uploads
  can require operator recovery after confirming no live writer.

## Remote GPU (Modal)

```bash
# build/deploy the worker once (installs the sandbox package + dojo + otel)
cd deploy && modal deploy modal_job.py
# run
sandbox run start --job-mode modal --config <run.yaml> --watch
```

For long Modal **endpoint** evals against `sandbox-vllm`, use the full mailroom watch
TUI (in-tray + postage + `modal app logs -f`) in a second pane or browser tab —
see **[pretty-logging/mailroom-themed-logging.md](pretty-logging/mailroom-themed-logging.md)**. `sandbox run … --watch`
only streams job progress lines, not vLLM dispatch logs.

The worker runs the same checkout code on a CPU container against the
Modal-hosted `sandbox-vllm` endpoint (the GPU is the serve app), or against
OpenRouter for an `engine.kind: openrouter` run (#308). For that, deploy the
worker with `OPENROUTER_API_KEY` exported: it travels in the deploy Secret, and
the worker removes it from any run that never calls OpenRouter. Preflight and
`sandbox run start` also need the key in the launching shell for an OpenRouter engine or a
non-mock `decisions` reviewer, even when a different shell deployed the worker. The `decisions`
reviewer is supported in modal mode; the `api` and `jev` reviewers are not. It emits
OTEL job/item spans to the locked sink. In-container vLLM (GPU job) is a
documented follow-up.

- `run start --job-mode modal` probes `/v1/models` first (skipped for
  mock/`--offline`) — a stale `VLLM_BASE_URL` fails fast as
  `engine_unreachable` (DMR-048).
- Whole-run tasks (`pipeline`/`extract`/`chained`/agent names) score the
  LOCKED dataset rows when preflight prepared any (Hub or local) — a Hub
  spec + `task: pipeline` runs the connected graph on live corpus rows
  (DMR-056); an empty lock falls back to the runners' fixture defaults.
- Worker failures land in the state dict with `error`, `traceback_tail`, and
  runtime `diagnostics`; `SANDBOX_DEBUG=1` enables DEBUG logging in the
  container — export it BEFORE `modal deploy` (it travels through the deploy
  Secret; DMR-056); `modal run modal_job.py --debug` prints the app config
  (DMR-053).
- Whole-run records are stamped `prompt_version` (the lock's LOCAL variant
  stem), `spec_hash`, `dataset_fingerprint`, `run_id`; delegated runs used to
  mislabel every record `mailroom-default` (DMR-053).

## Metrics: local vs Modal vs API

`job/metrics.py` builds dojo-compatible serving records from run stores:

- per-item (`items.jsonl`): `latency_ms`, and when the live OpenAI-compatible
  response exposes usage — `prompt_tokens`, `completion_tokens`, `llm_calls`;
  `ttft_ms` only when recorded (never inferred from e2e);
- per-run: n, mean e2e/ttft, prompt/completion tokens, tokens/s, `model`
  price from `price_for` / sandbox champion table, `estimated_cost_usd` +
  `cost_per_document` when the price table knows the model;
- Modal / vLLM GPU attribution: `gpu_seconds` × configurable L4 rate
  (default ≈ `$0.80/hr`, env `MODAL_GPU_USD_PER_HOUR` /
  `MODAL_GPU_USD_PER_SEC`) → `estimated_gpu_cost_usd` +
  `gpu_cost_per_document`. Prefer `MODAL_BILLED_GPU_SECONDS` when you have a
  warm billed window; else sum of ok-item `latency_ms` (busy-time lower bound).
  Missing tokens/GPU seconds omit the $ fields (loud warning) — never silent `$0`;
- `sandbox metrics compare` buckets by profile (`local`/`modal`/`api`),
  aggregates each bucket, computes deltas vs API (latency, ttft, throughput,
  token $, GPU $), runs dojo `compare_serving` pairwise (local↔api,
  modal↔api, local↔modal), and prints a markdown table.
- Regenerate a committed serving artifact from a live run store (no Modal spend
  on regen — reads `data/runtime/runs/<run_id>/` only):

  ```bash
  sandbox metrics serving-record --run run-20-correspondence-awq-c8
  # → reports/serving/run-20-correspondence-awq-c8.serving.json
  ```

  Wall clock comes from item `ts` spans when present; pass `--wall-seconds` when
  the store lacks timestamps (historical runs). Measured run stores are not
  committed — reproducing byte-identical committed JSON requires the original
  `items.jsonl` + lock under `data/runtime/runs/`.
- Offline Grant-style parity (no Modal secret):
  `sandbox metrics compare --fixture`. Adapter
  (`mailroom_sandbox.eval.serving_parity`) converts `latency_ms`/`ttft_ms`,
  stamps champion token $ for `Qwen/Qwen3-8B`, and checks sandbox rows
  against `get_suite("local_vs_api")`. Dojo still remaps identity
  `serving_kind=modal` → `local` (two-bucket suite); GPU $ stays sandbox-only.

### Sorter vs ModernBERT

```bash
sandbox eval sorter_vs_modernbert --mock
sandbox metrics compare --sorter-vs-modernbert
sandbox metrics compare --sorter-vs-modernbert --runs <sorter-run>,<modernbert-run>
```

Fixtures: `data/fixtures/serving/sorter_vs_modernbert.json`. Compares
accuracy / F1 / latency / `$/doc` between the LLM sorter and the trained
ModernBERT ingest classifier (mailroom-ml / Corpus-EDA).

Live feeder (no weight copies into the sandbox):

```bash
export MAILROOM_ML_SRC=/path/to/mailroom-ml
export MODERNBERT_MODEL_PATH=$MAILROOM_ML_SRC/artifacts/run2-published
sandbox modernbert status
sandbox modernbert eval --sample 50 --json
sandbox eval sorter_vs_modernbert --local   # live ModernBERT + sorter fixture/log
```

### Cost extrapolation

```bash
# Pre-flight (no Modal spend) — specialist 5×30 suite defaults (scaledown 120)
sandbox metrics estimate-suite
sandbox metrics estimate-suite --scaledown-seconds 600 --json  # unattended what-if

# Post-run (needs items.jsonl + lock)
sandbox metrics extrapolate --run run-30-contracts-specialist \
  --corpus-size 3302 --docs-per-day 10000
```

See [`docs/runbooks/README.md`](runbooks/README.md) for the Modal L4 Qwen specialist
suite (singular 1×L4 / 1-container) and improved configs. Catalog:
[`config/runbooks/catalog.yaml`](../config/runbooks/catalog.yaml). CLI:
`sandbox runbook show l4-qwen3-8b`.

### AWQ vs FP16 isolation (issue #21) — config only, do not run

[`config/runs/legacy/run-20-correspondence-fp16-c8.yaml`](../config/runs/legacy/run-20-correspondence-fp16-c8.yaml)
is the FP16 twin of `run-20-correspondence-awq-c8`: same seed-42 correspondence
draw (fingerprint `285f423d3708`), same local prompt, concurrency 8, targeting
`Qwen/Qwen3-8B` (non-AWQ). The live quality compare is **blocked until
spend/auth go**. Do not `modal deploy` / `sandbox run start` this YAML from the
diagnosis PR.

When an operator is cleared to run it: `sandbox runbook show improved-correspondence-fp16-c8`.
Confirm the lock fingerprint is `285f423d3708` before scoring. Diagnosis of the
AWQ floor (no GPU):
[`docs/archive/extraction-quality-diagnosis.md`](archive/extraction-quality-diagnosis.md).

TTFT is only populated when a run records it (never inferred from e2e).
Document-pipeline eval traces follow the locked `trace.sink`: `langfuse` or
`phoenix` sets the vendored pipeline's SDK to that sink, while `otlp` and
`none` turn the pipeline SDK off (`otel.pipeline_provider`). Job, preflight and
item spans travel over OTEL (job spans only).

## Tests

The job surface is covered by network-free suites. The commands below are a
test map: choose a focused file for local investigation, with one worker and
no coverage. Full-suite and coverage verification belong to hosted CI; see
[CI gates and resource policy](../.circleci/README.md).

```bash
uv run pytest tests/test_job_spec.py
uv run pytest tests/test_job_checkpoint.py
uv run pytest tests/test_job_preflight.py
uv run pytest tests/test_job_runner.py
uv run pytest tests/test_job_otel.py
uv run pytest tests/test_job_remote.py
uv run pytest tests/test_job_metrics.py
uv run pytest tests/test_job_cli.py
uv run pytest tests/test_corpus.py
uv run pytest tests/test_prompt_registry.py
uv run pytest tests/test_api_budget.py
```

### Generation integrity

New locked generations carry a unique ID alongside the existing spec hash.
Initial operator generation knobs and resolved prompt bytes are frozen at
preflight. Every execution entry checks dataset, prompt and checkpoint identity
before activation; resume uses the frozen prompt even if its local stem changes.
A missing or damaged artifact refuses execution. An eligible explicit force reset
archives the old generation; API result reuse requires successful evidence from
the current generation and task. Complete old-format evidence retains a narrow
compatibility path; unproven historical records cannot silently become current.

## Dependency provenance

New run locks freeze both family source choices in `dependency_sources`. Status
reports those original choices; preflight reuse and execution refuse dependency
drift, including edits/additions/deletions under installed or vendored source
roots whose version/commit metadata stayed fixed. Source digests include resources
and executable modes, ignore generated bytecode, and use relative paths so matching
worker copies stay portable. Select release caches before process startup and bundle the same snapshots
into remote job images. See [stable dependency snapshots](dependency-snapshots.md)
for selection, verification and recovery. Older locks remain readable.
