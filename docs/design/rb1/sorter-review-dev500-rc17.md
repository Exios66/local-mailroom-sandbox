# Sorter versus decision sorter, with and without a Jev reviewer

## Scope and status

Prepared on 2026-11-30 from sandbox `efb11c55`, on `jjb-staging`. This is an
exploratory **dev-set** study, not a new preregistration, production cutover or
held-out result. No model call or human spend approval follows from preparation.
Historical 500-document runs and their locks stay unchanged: their production
exclusions and older overlay do not identify this dev-only draw.

The design is a paired 2 × 2 comparison: sorter kind (Qwen versus Jev) and
classification reviewer (absent versus present). Every condition covers the
**same 500 documents**, not disjoint groups of 500. Execute two sorter runs and
two reviewer runs; reuse each saved sorter answer for its with-reviewer condition
rather than paying for another sorter draw.

| Run suffix after `rb1-r13b-dev500-rc17-` | Role | Model | Question set / input | API hard cap |
| --- | --- | --- | --- | ---: |
| `llm-qwen` | Blind LLM sorter | `qwen/qwen3.7-flash` | Code-default sorter; expanded inputs required | $6 |
| `decision-jev` | Blind decision sorter | `typesafe/jev-1.14` | `reviewer_decisions_v4.3.0`, no handoff | $3 |
| `review-qwen` | Classification reviewer of Qwen | `typesafe/jev-1.14` | `reviewer_decisions_v3.2.0`, frozen Qwen handoff | $3 |
| `review-jev` | Classification reviewer of Jev | `typesafe/jev-1.14` | `reviewer_decisions_v3.2.0`, frozen Jev handoff | $3 |

Configs live in [`config/runs/`](../../../config/runs/). Every run has a four-hour
wall ceiling, concurrency 8, endpoint mode and tracing disabled. The **$15 sum
is a ceiling, not an expected bill**. Reviewer-condition cost includes its source
sorter plus its reviewer; the four-run acquisition bill counts each source sorter
only once. Transport retries can increase calls and charges under those ceilings.

The public OpenRouter Decisions catalog was checked on 2026-11-30: the selected
ID resolves to `typesafe/jev-1.14-20261014`, context length 262,144, input-only
price $0.042 per million tokens. These match the committed
[`decision_models.yaml`](../../../config/decision_models.yaml); no catalog,
dependency or vendor refresh is part of this study. Provider identity must still
be verified on actual served-call ledgers. There is no `1.14.1` substitution.

The reviewer is a **separate invocation of the same pinned Jev model**, not an
independently trained model. Correlated failures are an explicit experimental
question; a second call is not proof of independent validation. The reviewer
receives the actual source sorter prediction and document, never expected labels.

Both question sets are candidates, not Jev-calibrated instruments. The 3.2.0
reviewer window is explicitly raised to 1,020,000 characters; the transport still
clamps against the model context with question and handoff reserves. The 4.3.0
sorter uses its model-clamped window. Character/token sizing is a heuristic, not
a tokenizer guarantee. Preserve actual read ranges, truncation notices and errors.
No frozen question set, production default or calibrated cutoff changes here.

## Dataset identity

### Judge-park diagnosis (2026-11-30)

The smoke's 15 judgment parks trace to the in-pipeline judge, not to truncation or caps:
every judge and arbiter call read 100% of its document, and no call reached 90% of its output
cap (judge max 3,147 of 4,096 tokens; one cut reply was recovered by HF-048). The judge runs
with `reasoning_effort: none` and its embedded schema orders `score -> label -> reasoning`, so it
commits a verdict before reasoning; 15 of 27 `partial` verdicts carry reasoning that clears the
extraction, and five parked documents score at least .99 against labels. Each `partial` buys an
arbiter call, a re-extraction and a re-judge (judge plus arbiter were 77 of 167 calls); only two
of eleven retried documents flipped to `complete`. HF-052 (`judge_reasoning_first`) moves the
reasoning ahead of the verdict, and context-fit now gives the judge and arbiter the fitted API
output cap (16,384) so a reasoning-first reply is not cut before its verdict. The unrun
comparison arms and pipeline100 also set `long_document_head: false`: the sorter read only
128k of the 270k-char merger and intake 40k, a cap sized for Modal on a 1M-token API model.
`caveat_acceptance_parks` stays on: of four arbiter-overruled parks, two score below .90.

### Diagnostic pipeline comparison

The first short-merger smoke completed 25 documents without execution errors,
but archived only six; 19 parked (15 judgment, three classification, one
extraction refusal). This does not authorize pipeline100 or dev500 promotion.
Fresh `rb1-r13b-dev25-rc17-cmp-*` configs compare Jev versus the historically
calibrated Luna Decisions reviewer, crossed with Qwen versus an independent
Sonnet judge. All four enable HF-047 and HF-048; other safety gates stay fixed.
The original smoke is not the aligned-fix control. Reviewer treatment includes
its model, versioned questions and frozen historical cutoffs, not model alone.

The Luna artifact is `reports/reviewer-calibration/reviewer-calibration-luna-decisions-v2.json`,
SHA-256 `7e4f66555072045c07f4f97ff538dd8de044f4e4b116a8936c8a4ee3464573ca`.
It supplies class cutoffs .78/.96/.64/.70/.99 for contract/corporate/correspondence/
insurance/merger with `reviewer_decisions_v2`. Its historical raw calibration runs
are not locally available for independent reverification. These cutoffs are not
new rc17 validation. Jev retains candidate 3.2.0 questions and .95 cutoffs.

The Sonnet candidate is `anthropic/claude-sonnet-5.5`, first-party `anthropic`
only, with fallbacks disabled; public endpoint availability was checked on
2026-11-30 local time. Superiority remains an experimental question. Only the
judge changes; Qwen extraction and arbitration remain unchanged. Each Qwen-judge
arm has a $.40 API cap; each Sonnet-judge arm $2.50, totaling $5.80 additional
ceiling, retaining the existing key reserve. Run sequentially with explicit
human spend attestation and no source/config edits during execution.

Spend order (2026-11-30, cost-conservative): `jev-qwen` ran first, locked before HF-052 and
whole-document reads, and is the control: 6 archived (2 at the .90 target), 19 parked (14
judge-partial), 163 calls, $0.09 provider-reported. It reproduces the smoke, so HF-047/048
alone do not touch the judge parks. Next `jev-qwen-rf` ($0.40 cap) adds three changes at once:
HF-052, whole-document reads (`long_document_head: false`) and the fitted verifier output cap. Its
difference from the control is the effect of that bundle and cannot be attributed to HF-052 alone;
separating them needs an arm that changes one at a time. Then `luna-qwen`
(reviewer effect) and `jev-sonnet` (judge effect), both with the fixes, compare against
`jev-qwen-rf`. Read each result before the next. `luna-sonnet` (the interaction cell, which
25 documents cannot estimate) stays deferred; the remaining active ceiling is $3.30.

Revised order (2026-12-01, after [diagnosis-v1](../../../reports/pipeline-smoke/9.3.1-rc.17/diagnosis-v1.md)):
`jev-qwen-rf` ran (7 correct and 4 wrong archives, 14 parked, 161 calls, $0.08). The arbiter retry loop used
76 of its 161 calls, lifted no document over the bar and let two wrong extractions through. Next
`jev-qwen-noretry` (rf plus `judge_max_passes: 1`, `arbiter_retry_max: 0`,
`judge_exhausted_to_arbiter: false`; $0.40 cap) tests removing the loop for the four gated classes. The merger retains its per-class two judge passes
and one arbiter repair, so it is outside that no-retry treatment. Then, after reading it,
`jev-qwen-noretry-sr` adds `reasoning_effort: low` to the four class specialists ($0.40 cap) to test
specialist recall. `luna-qwen` and `jev-sonnet` wait for those results; the readout compares arms on everything
except the declared treatment (HF-052 and these budget keys).

Decision-model routing (2026-12-01). In `jev-qwen-rf`, 10 of the 14 parked documents scored under 0.8, so
those parks were correct; only 2 parked documents reached 0.9, and the 2 Medicare notices were never
extracted. Two opt-in switches let a decision model act where calibration supports it. Both are off unless
a run sets them:

- HF-053 (`confidence.by_class.<class>.gate_archive_min_accept`, plus `extraction_gate.classes`): the Luna
  extraction gate archives a judge-`partial` extraction at its accept cutoff. Only `insurance_claim` has a
  cutoff at 0.90 precision (0.64), and dev25 has no judge-partial insurance claim. So it is evaluated
  where insurance claims are a third of the sample (pipeline100), not on dev25.
- `reviewer.gate_signal: sorter_agreement`: the Jev reviewer's class cutoffs read the probability of the
  verdicts that keep the sorter's class, instead of `doc_type_probability`. The dev500 readout now replays
  that signal from the same review answers (`review-*+agreement` curves). Agreement replaces confidence
  only for applicable same-class answers with verdict probabilities; class changes, missing probabilities
  and existing zero-confidence parks retain their original confidence. No run sets the signal before a
  cutoff is read from those curves.

```bash
.venv/bin/python scripts/pipeline_smoke_comparison.py prepare
# Preflight, inspect frozen identity, then authorize each named config separately.
.venv/bin/python scripts/pipeline_smoke_comparison.py readout --out reports/pipeline-smoke/9.3.1-rc.17/comparison-v1.json
```

The exact dataset SHA-256 is
`46f13e207bf9f1311e294708be1ce6036d5e07b231616ae9acf23ca30c4d109c`.
All four runs must preserve that byte identity, source code/dependency/hotfix
identity and effective confidence settings. Dedicated versioned evidence lives
under [`reports/pipeline-smoke/`](../../../reports/pipeline-smoke/README.md).
Per-type signal curves retain a .90 label-quality target and all selected
denominators. They are not a graph replay or fitted production policy; six per
type and one merger cannot certify risk. Keep gold labels out of model requests.

- Hub text revision: `cb1e8c988bfd14bd2c6b425d0250a29ab391e8ea`,
  `ground_truth`, split `all`; **not** Hub HEAD or an independent HF test draw.
  This pinned amendment restores correspondence headers. The underlying label
  release remains `ff4ca546d4346991628c2616ae014afc15e9fe04`; these are distinct
  identities. New pipeline extraction requires the restored text; all five study
  configs use it to preserve pairing. No older-text or stale-checkout bypass is used.
- Label overlay: `9.3.1-rc.17`, from mailroom-issues commit
  `bd83f30e5a21f3f2f331bf3702d960bfd40dead2`; manifest SHA-256
  `52368803478470b2734abc34c62b0ba211fde1945d3594275ec4e1f5bd2c7c22`.
  This staged merged label master replaces, rather than stacks with, interim and
  near-gold overlays. It is not a claim that every field is human-adjudicated gold.
- Membership: `config/splits/runbook-v2/dev.exclude.ids`, ranked draw, seed 3302,
  limit 500 and `require_task_gt: true`. No calibration, pool or held-out documents.
- Class counts: contract 91, corporate record 68, correspondence 151, insurance
  claim 167, merger agreement 23. The prepared IDs and bytes, not those counts
  alone, identify the sample.

### Offline preparation

Fetch only the pinned cut when absent; do not regenerate or replace a released cut:

```bash
.venv/bin/python scripts/pull_staged_overlay.py --version 9.3.1-rc.17
# Only if the header-restored normalized corpus is not cached (data download, no inference):
.venv/bin/sandbox datasets pull --revision cb1e8c988bfd14bd2c6b425d0250a29ab391e8ea
.venv/bin/python scripts/sorter_review_study.py prepare
```

The preparation command forces Hub-offline mode, disables dotenv/tracing and uses the
existing pinned corpus cache. A missing corpus/cache is a blocker, not permission
to use fixtures or another revision. It writes `dataset.jsonl` and
`preparation.json` under `data/runtime/studies/rb1-r13b-dev500-rc17/headers/`; it does not
create run locks or execute any run. A different existing draw is refused without
deleting it. `--out-dir <new-directory>` selects a separate preparation location.

Initial preparation at the source revision above verified 500 unique dev IDs,
the five requested class counts, and nonempty text/subclass labels. Prepared
dataset SHA-256:
`20d466dc0e122de4e9ced3071f9bed387656ead801a4db584216c2749ed59f87`.
The largest selected document is 505,699 characters, below the configured Jev
window estimate. This is **dataset-preparation evidence only**, not evidence of
successful model reads, accuracy, latency or cost.
Earlier preparations on the unamended text are preserved outside `headers/`;
they are superseded preparation evidence, not run results or the launch corpus.

## Launch order and gates

### Smoke25 prerequisite

Run `scripts/sorter_review_study.py prepare-smoke` before preflighting
`rb1-r13b-dev25-rc17-pipeline-qwen-jev-smoke-short-merger`. It selects six dev
documents from each nonmerger class and the shortest merger within pipeline100
(ties by ID), preserving nested membership and all pipeline100 conditions.
Preparation generates exclusions that retain every original dev exclusion and
exclude the other four parent mergers; preflight hashes those exact bytes.
The earlier five-merger preparation remains preserved and is not executed.
This deliberately length-biased smoke is not a representative population estimate.
The API ceiling is $6 and the wall cap is one hour; only this bounded smoke is
currently authorized. Inspect all 25 outcomes, served identities, errors, routing
and measured spend before separately authorizing pipeline100, then dev500.

The completed short-merger smoke retains its original frozen settings. The unrun
pipeline100 configuration now explicitly enables HF-047 (`schema_error_detail`)
and HF-048 (`judge_length_reask`): actionable corporate retry diagnostics and
output-cap-aware judge re-asks. These switches do not relax archive gates or add
retry rounds. Their live benefit is not established by the baseline smoke; a
fix-enabled smoke needs a fresh run ID and separate spend approval before the
pipeline100 prerequisite can be accepted. HF-049 remains off pending its required
recovery-path A/B. Best-attempt selection and evidence filtering remain off:
the baseline's offline attempt replay failed both adoption checks. This replay
is diagnostic, not a new model measurement or held-out result.

### Pipeline100 prerequisite

Before any dev500 acquisition, complete and inspect
`rb1-r13b-dev100-rc17-pipeline-qwen-jev`. This is a **real connected-pipeline**
dev experiment, not the offline one-pass routing replay below and not a held-out
production gate. It uses Qwen for the chat agents and a separate Jev 1.14
Decisions reviewer on every live class. The reviewer uses the same candidate
3.2.0 questions as the dev500 reviewer arms, with a provisional 0.95 cutoff on
all five classes; the Luna-calibrated cutoffs are deliberately not transferred.
The specialist prompts and safety controls follow the current production100
configuration, but its production draw, reviewer and run ID are
not reused or changed. Contracts condensed v4 remains a candidate prompt.

```bash
.venv/bin/python scripts/sorter_review_study.py prepare-pipeline
```

Preparation checks that the 100 unique dev IDs are nested within the prepared
dev500 draw and use the same pinned text revision and rc.17 overlay. Counts:
contract 18, corporate record 14, correspondence 30, insurance claim 33, merger
agreement 5. Prepared SHA-256:
`d8db5e6a1acfb130c1e90e004ee2afdbb1559002e635ae9369c28595fe69abbc`.
Its separate preparation record includes the parent dev500 digest. No execution
lock or model evidence is produced by this command.
The pipeline preparation lives under
`data/runtime/studies/rb1-r13b-dev100-rc17-pipeline-qwen-jev/headers/`.

The pipeline run uses blind routing, expanded inputs, schema guidance, caveat
parking and the existing Qwen insurance extraction-confidence floor. Its governor
allows 20 calls per document (24 for mergers), four rounds and a $1/document
tripwire. Concurrency is four; the run wall cap is two hours and the API ceiling
is **$6**, separate from the later $15 dev500 acquisition ceiling. These are
maximum authorizations to review, not cost forecasts or permission to spend.
Tracing has no remote sink; retain the local spans, per-call usage and served
ledger. No GPU deployment or GPU budget is needed.

After review/commit and the gates described below:

```bash
run_id=rb1-r13b-dev100-rc17-pipeline-qwen-jev
export SANDBOX_SERVED_LOG="data/runtime/studies/${run_id}/served.jsonl"
.venv/bin/sandbox run preflight --config "config/runs/${run_id}.yaml"
# A human reviews the caps and supplies their own initials before launch.
.venv/bin/sandbox run start --config "config/runs/${run_id}.yaml" --initials <XX>
.venv/bin/python scripts/check_r01_smoke.py \
  --config "config/runs/${run_id}.yaml" --ledger "$SANDBOX_SERVED_LOG" --per-doc 1
.venv/bin/sandbox run gate --run-id "$run_id"
```

Do not proceed until the real run is done with all 100 denominators retained,
served-model/window evidence is checked, technical/judge errors and parked
documents are inspected, and an operator reviews quality, routing and measured
costs. `run gate` uses the unchanged production bars as **dev diagnostics**, not
held-out validation or a certified Jev threshold. Missing evidence, failed checks
or an aborted/capped run keep this prerequisite open; fix/re-smoke under a fresh
ID before authorizing dev500. This launch order is an operator gate, not a new
dependency in the generic `sandbox run start` command. Keep the four dev500 arms
frozen after the prerequisite; any tuning requires a new study/version and no
held-out claim.

### Dev500 acquisition

Review and commit the study changes before creating execution locks; the readout
refuses dirty, unfinished, mock or rescore generations. Verify current-head hosted
gates and hotfix/source identities. Use fresh run IDs; never force an old measured
run to inherit the new labels or source code. Check free disk space first: each
run stores its own copy of the prepared corpus, in addition to answers, ledgers
and logs. Preparation does not establish storage readiness for all four runs.

1. Only after the pipeline100 prerequisite is accepted, preflight and execute
   `llm-qwen` and `decision-jev`, one at a time.
2. Wait for the source sorter to finish before preflighting its reviewer. The
   handoff is frozen at reviewer preflight, not dynamically fetched during replay.
3. Preflight and execute `review-qwen` and `review-jev`, one at a time. Review all
   source errors/missing handoffs; failed documents cannot silently disappear.
4. Verify all four served-call ledgers with `scripts/check_r01_smoke.py` before
   treating the runs as accepted provider/model evidence.

For each suffix, use the matching file and a separate served ledger:

```bash
suffix=llm-qwen
run_id="rb1-r13b-dev500-rc17-${suffix}"
export SANDBOX_SERVED_LOG="data/runtime/studies/rb1-r13b-dev500-rc17/served-${suffix}.jsonl"
.venv/bin/sandbox run preflight --config "config/runs/${run_id}.yaml"
# Only after a human reviews the preflight and explicitly authorizes spend:
.venv/bin/sandbox run start --config "config/runs/${run_id}.yaml" --initials <XX>
.venv/bin/python scripts/check_r01_smoke.py \
  --config "config/runs/${run_id}.yaml" --ledger "$SANDBOX_SERVED_LOG" --per-doc 1
```

`<XX>` belongs to the authorizing human; it is never generated by an agent.
Repeat explicitly in the dependency order above, not as an unattended paid loop.
Offline preflight can check local readiness with `--offline`; that flag is **not**
a restriction on later `start`/`resume` inference. A prepared config, offline test
or credential-presence check does not close a live/human gate.

## Readout and tradeoffs

After all four runs finish:

```bash
.venv/bin/python scripts/sorter_review_study.py readout \
  --out-dir data/runtime/studies/rb1-r13b-dev500-rc17/readout
```

This writes `readout.json`, `readout.md` and `routing-curves.csv`. The readout
checks identical dataset bytes and overlay identity, exact dev pairing, matching
code/dependency/hotfix identities, current scoring fixes, expected models, frozen
question bytes/windows, and each reviewer's locked and returned source handoff.
It retains failures in the denominator and refuses unfinished or reduced samples.
It does not replace the served-provider ledger gate.

Report these together, rather than picking accuracy or review rate in isolation:

- Forced-choice class accuracy/macro-F1, subclass accuracy and subclass-unit
  accuracy, with the existing paired sorter tests/intervals and raw Hub sensitivity.
- Automatic coverage, correct/wrong automatic routes, human-review count and
  technical failures over **all 500**; automatic accuracy and its risk interval
  have the separate accepted-document denominator. Include per-class counts.
- Exploratory cutoff curves at 0.50, 0.70, 0.80, 0.90, 0.95, 0.98, 0.99 and 0.995.
  These are common confidence sweeps, not calibrated per-class production bands.
  Native Decisions form/abstention gates remain binding at every cutoff.
- Reviewer disagreement with a medium/high sorter parks; a sorter below its
  frozen class-specific low band, or with missing/invalid confidence, may be
  corrected by a sufficiently confident reviewer. Resolve these from each lock's
  `effective_confidence`, including HF-037 `sorter_low` overrides, rather than a
  hard-coded global cutoff. The current class lows are 0.90 for contracts,
  mergers and insurance, 0.86 for corporate records and 0.85 for correspondence.
  The readout records the actual locked bands. This uses the vendored
  pure `decide_review` rule. A low/high-band LLM alone may park while its reviewed
  condition can accept agreement. Native decision-sorter abstention is retained
  conservatively rather than implicitly rescued by a second model call.
- At the displayed exploratory 0.95 cutoff, paired McNemar counts/p-values for
  correct automatic routes, wrong automatic routes and human review. These are
  unadjusted exploratory statistics, not a threshold-selection acceptance gate.
- Combined model bill and cost per correct automatic route. Use complete
  provider charges when available, otherwise complete list-price estimates;
  missing charges never become zero or a mixture of provider and list totals.
- Per-document p50/p95 service latency and tokens for both stages. Their sum is
  **sequential service time**, not measured end-to-end latency or hybrid throughput.
  Human-review labor/delay and downstream extraction cost are not measured here.

The presentation's historical Luna comparison motivates these endpoints; its
accuracy, review counts, latency and break-even numbers are not Jev evidence.
For any two conditions with comparable wrong-automatic risk, let `C` be total
model cost and `H` the human-review count over the same 500 documents. If a
candidate saves `H_baseline - H_candidate > 0` reviews, its model-plus-labor
break-even review cost is `(C_candidate - C_baseline) / (H_baseline - H_candidate)`.
A nonpositive numerator means it already saves model cost; no saved reviews
means no positive labor break-even can be inferred. Show the underlying risk
intervals beside this arithmetic; never compare review savings while concealing
worse wrong-automatic rates. Labor cost, error cost and staffing capacity are
assumptions, not measured values. Thresholds selected on these curves need
separate calibration and held-out confirmation before a production claim.

The reviewed conditions are an **offline one-pass routing replay over real saved
calls**, not a fresh full-pipeline measurement. They do not simulate extraction,
sorter retries, the judge or human adjudication. Do not use them to claim a live
reduction in total pipeline cost or review workload. Dev labels and cutoffs are
exposed during exploration: freeze selected thresholds/questions afterward,
calibrate independently, and preserve the sealed H5 held-out protocol.

## Validation and remaining acceptance

Instruction/source check: `AGENTS.md`, `CLAUDE.md`, dispatch and campaign contracts,
the sandbox router and Hugging Face specialty were checked against `efb11c55` on
2026-11-30. The rc.17 manifest and files were pulled and hash-verified. No pins,
vendor bytes, released questions, historical locks or production defaults changed.

Focused guards: `tests/test_sorter_review_study.py` covers pairing, dev sealing,
truth bytes, model/question/window/handoff drift, mock/rescore/dirty/unfinished
refusals, combined charges/latency, zero confidence and failed denominators.
`tests/test_sorter_arms.py` retains the handoff-free standalone sorter contract.
Applicable campaign rows: CP-01/02/03/04/08/09/11/13/14. Critical-regression rows
1–10, 12, 15, 19, 22 and 45 apply through those guards and the existing preflight,
spend, provenance and served-ledger checks. Quality gates are unchanged (row 11).

Remaining acceptance: review/commit, current-head hosted CI, any separately scoped
smoke, human budget approval, live read/window and served-identity evidence, and
the pipeline100 prerequisite and four completed paid comparison runs. No performance
or calibrated-cutoff claim is made.
