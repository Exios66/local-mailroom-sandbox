# Jev as an aid to the extraction judge — design

Status: draft for owner review · 2026-11-30 · no run has been launched and none is authorized by
this document.

## Intent

The pipeline emulates the intake of a corporate mailroom (the American Family Insurance pain
points, profile `amfam-v1`). Its targets are lower cost, fewer documents sent to a person and
fewer misarchives. The extraction judge is where those three meet, and it is the weakest point in
the saved evidence:

- In `production-slice-0100-r3`, all 34 final `complete` rulings on the tuning documents carry
  completeness 1.0, and 18 of them score below the 0.90 diagnostic target
  ([r3 audit](../../audits/2026-11-29-r3-routing-repair.md)). No cutoff on the judge's own number
  separates them.
- The specialist's self-reported confidence ranks below chance (AUROC 0.357,
  [SAND-214 learnings](../../audits/2026-11-21-sand214-window-learnings.md)).
- The Decisions extraction gate's per-field support answers do carry signal on Luna: key-field
  AUROC 0.865 (insurance), 0.891 (corporate), 0.844 (contract, corrected truth)
  ([gate vetting](../../EXTRACTION_GATE_VETTING.md)). Its whole-document verdict does not
  (pooled AUROC 0.41).

The change gives the judge an independent, per-field second opinion from a decision model, and
uses the same opinion as a backstop when the judge accepts an extraction the opinion doubts. The
judge still rules. A stronger judge model later reads the same evidence.

`typesafe/jev-1.14` is the preferred decision model (list price $0.042 per 1M input tokens against
Luna's $0.10). Its 262,144-token window cannot hold the largest documents, so
`openai/gpt-6-luna-decisions` (1,050,000 tokens) takes every document Jev cannot read whole.

**Open for the owner: which merger agreements go to Luna.** By the current window estimate Jev
holds about 1,032,576 characters, so at the 0.8 margin only documents over about 826,000
characters leave Jev. The merger agreements in the saved audits run 260,000 to 723,000 characters
and would all go to Jev. The design below routes by fit and adds an optional class list that
forces named classes to the fallback; whether `merger_agreement` is on that list is the owner's
decision (see Stage 1).

## Goals

1. A toggle that sends each gate request to Jev when the document fits Jev's window and to Luna
   otherwise, with the choice recorded per document.
2. Evidence, measured before anything reads it, on whether Jev's per-field support separates good
   extractions from bad among the judge's `complete` rulings.
3. The judge reads the gate's per-field support as evidence (new hotfix, off by default).
4. A backstop that adds scrutiny when the judge rules `complete` and field support is low.

## Non-goals

- Jev as sorter, sorter reviewer, classification tie-breaker or intake form check. These were
  considered and deferred; the sorter and its Luna reviewer are unchanged.
- Replacing the judge, or changing the correcting-judge design
  ([spec](2026-11-26-correcting-judge-design.md)). This composes with `judge: mode: verify` and
  must not block `mode: correct`.
- Debugging the hotfixed OpenRouter deployment. That is a separate task that follows this one.
- A vendor refresh. The upstream `decision_slots` (`judge_check`, `archive_gate`) are not in the
  vendored snapshot and are not used here.

## Anti-goals

The change fails, even if it runs, when any of these happens:

- A threshold, floor or cutoff is lowered to reduce the review count.
- A Luna-fitted cutoff is applied to a Jev answer, or the reverse. Cutoffs are per model, per
  class, per question set.
- A document is read cut-off by Jev while Luna could have read it whole, or a document is served
  by a model other than the one the record names.
- Held-out or pool documents are used to fit a floor or to decide a stage gate.
- The judge sees anything derived from the document's labels.
- The gate's whole-document verdict (`accept` / `retry_extraction` / `human_review`) reaches the
  judge or the backstop.

## Constraints

- No edit under `vendor/`. Pipeline behavior changes are hotfixes in
  `src/mailroom_sandbox/vendor_hotfixes.py` with a row in
  [vendor hotfixes](../../vendor-hotfixes.md) and the next free ID in
  [numbering reservations](../../numbering-reservations.md) (`HF-042` and `HF-043` at the time of
  writing).
- Every new setting is off by default, locked in the run lock, hashed only when set, and checked
  by preflight. A run spec without the new keys locks and executes exactly as today.
- Every Decisions model needs a row in `config/decision_models.yaml`; a moving alias or a chat
  model is refused, as today.
- Jev has never been called from this repo: the R01 smoke ledger is missing and the R13b Jev arm
  is unrun. The 0.25 tokens-per-character estimate was measured on Luna only.
- Paid work is launched by the owner only (`sandbox run preflight`, then `sandbox run start` with
  the owner's initials). Local checks are focused, single-worker, without coverage; the full suite
  and coverage run in hosted CI. The coverage floor is not lowered.
- Each change is checked against [critical regressions](../../critical-regressions.md): rows on
  silent wrong models, costs and cohorts apply directly.

## Approaches considered

| | Approach | Trade-off |
| --- | --- | --- |
| A | **Evidence into the judge.** The gate's per-field support goes into the judge's prompt. | Can cut both misarchives and needless retries, but only if the judge uses the evidence. Needs a hotfix. |
| B | **Check after the judge.** A vendored decision point on the judge node adds scrutiny when the judge says `complete` and field support is low. | Mostly configuration. Cuts misarchives; can only raise the review count. |
| C | **Upstream decision slots** (`judge_check`, `archive_gate`). | Cleanest long term; blocked on a vendor refresh. |

**Chosen by the owner: A in two stages, then B as a backstop.** C is left for the vendor refresh.

## Design

Three stages. Each has an exit gate; the next stage is not built into a paid run until the gate
passes.

### Stage 1: the model toggle, record only

The extraction gate already runs after every extraction and retry (`_review_extraction`), is
advisory and fail-open, and writes its answer to state and the item record. Stage 1 changes which
model answers and what the record keeps. It never changes a route.

```yaml
extraction_gate:
  model: typesafe/jev-1.14                     # primary
  fallback_model: openai/gpt-6-luna-decisions  # new, optional
  fit_margin: 0.8                              # new, optional; only with fallback_model
  fallback_classes: []                         # new, optional; classes always sent to the fallback
  questions: extraction_gate_v1.3.0
```

- **Choice by fit, not by class.** A request goes to `model` when the masked document, in
  characters, is at most `fit_margin` times the primary's window for that request (the existing
  window arithmetic, reserving the questions and handoff actually sent). Otherwise it goes to
  `fallback_model`. A short merger agreement can therefore use Jev.
- **No cut-off read on the primary** when a fallback is configured. Truncation can still happen on
  the fallback, at the question set's own cap, and is reported as `truncated` as today.
- **`fit_margin` (my call: default 0.8).** The tokens-per-character estimate is unverified for
  Jev's tokenizer; the margin keeps requests away from the window edge until a Jev measurement
  exists. It is a locked setting in (0, 1].
- **Forced classes.** A document whose sorter class is in `fallback_classes` goes to the fallback
  whatever its length.
- **No fallback on error (my call).** A refusal or error from the primary keeps today's fail-open
  record and is not re-sent to the fallback. Nothing in this repo shows what a Jev length refusal
  looks like, so matching one would be a guess; this is revisited after the first Jev
  measurement.
- **Record (`HF-042`).** The vendored gate call keeps only seven keys of the answer and drops the
  rest. A hotfix on that call keeps, in state and the item record: `served_model`,
  `model_choice` (`primary` / `fallback`), `choice_reason` (`fits` / `over_window` /
  `forced_class`), `truncated`, `fields_asked` and the document and window character counts.
  `model` stays the configured id of the lane that answered. The hotfix is installed only when
  `fallback_model` or `judge_aid` is set.
- **Preflight** records both lanes under `decision_windows`, refuses a fallback whose window is
  not larger than the primary's, prices the estimate per document with the model that document
  would get, and prints how many documents go to each model.
- **Without `fallback_model`** nothing changes, including the lock hash.
- The mock gate applies the same choice so the split is testable without spend.

**Evidence run (owner launch).** Two sources, tuning documents only (runbook-v2 `dev` and
`calibration`):

1. The gate task over saved specialist extractions, Jev primary with Luna fallback, on the same
   documents Luna already answered, so the two models pair by document.
2. A judged pipeline run with the gate recording, so gate answers can be joined to judge rulings.

**Exit gate (my call, to be confirmed by the owner before the run).** The gate is decided on
source 1, which needs no judge and has enough documents per class. Per class, Jev's
`key_field_score` must rank extractions scoring at least 0.90 above the rest with AUROC at least
0.75 and a bootstrap 95% interval that excludes 0.5, on at least 20 extractions on each side of
0.90. A class that misses stays out of stages 2 and 3. Correspondence and merger agreements are
expected to miss on today's evidence. The report also gives Jev against Luna on the paired
documents, measured tokens per character for Jev, and cost per document.

Source 2 is descriptive only. In r3 the final `complete` rulings on tuning documents were 17
insurance (3 below 0.90), 3 corporate, 2 contract and 1 merger, so a run of that size cannot carry
a per-class test. Its size and budget are set by the owner at preflight.

### Stage 2: the judge reads the evidence (`HF-043`)

```yaml
judge_aid:
  mode: evidence          # off (default) | evidence | evidence_backstop
  classes: [insurance_claim, corporate_record]   # required; no default list
```

- Requires an `extraction_gate` block. Preflight refuses `judge_aid` without one, and refuses a
  class that has no passing stage-1 result recorded for the gate's primary model and question set
  (the result file and its hash are named in the spec and locked).
- **What the judge gets.** One short block after the extracted fields: for each key field the
  gate asked about, the field name and the probability that the extracted value is supported by
  the document; a field the gate did not answer or refused is listed as not checked. The block
  states that it is an independent, advisory check and that the judge must verify against the
  source. It contains numbers and field names only: no document text, no gate verdict, no label.
- **Same attempt only.** The block is built from the gate record of the extraction the judge is
  ruling on. A retry overwrites that record, so a stale answer never reaches a later ruling.
- **Fail open.** A missing, skipped, errored or timed-out gate answer leaves the judge's prompt
  exactly as today, and the item records `judge_aid: unavailable` with the reason.
- **Where it hooks.** A second hotfix (`HF-043`) over the judge's completeness and correctness
  calls, installed so that HF-039 and HF-041 still apply. It does not change a route, a score or a threshold.
- **Record.** Each judged item records whether the block was sent, the values in it and the model
  that produced them, so a ruling can be compared with and without the aid.

**Exit gate.** A paired A/B on tuning documents (aid off against `evidence`, same documents, same
locks otherwise), read with `sandbox pain-points --baseline`: the aid must not raise the
classification or extraction pain-point mean, and must lower the count of `complete` rulings on
extractions below 0.90. Cost and calls per document are reported beside it.

### Stage 3: the backstop

`judge_aid.mode: evidence_backstop` adds one vendored decision point on the judge node. Its
backend is a sandbox function that makes **no model call**: it reads the gate record already in
state.

- **Fires when** the judge's ruling is `complete`, the class is listed, the gate answer is usable,
  and `key_field_score` is below that class's floor.
- **Does** send the document to the arbiter (more scrutiny) with the cause `low_field_support`. It
  never removes a check, never overrides a park, and never touches a retry or verification the
  router already proposed; the vendored mechanism enforces that.
- **Floors** come from the stage-1 result, per class and per model, chosen at a stated precision
  target and written with their provenance. There is no default floor; preflight refuses a listed
  class without one. A document answered by the fallback model uses the fallback model's floor,
  and is skipped when that model has none.
- **Kept-best attempts (my call).** With `confidence.keep_best_attempt` the archived extraction
  can be an earlier attempt than the one whose gate record is in state. Preflight refuses
  `evidence_backstop` together with that setting until the attempt history carries each attempt's
  gate record.
- **Fail open.** An unusable gate answer means no hint.
- **Reported** per run: how often it fired, what the arbiter then did, and the reviews it added.

**Exit gate.** A paired A/B (`evidence` against `evidence_backstop`): misarchives and
`fabricated` / `low_recall` archives must fall, with the added reviews and their
`necessary_review` share stated. The owner decides whether the trade is acceptable; nothing here
sets that bar.

## What a run costs

One gate call per extraction attempt, as today when the gate is on. The Luna gate measured $0.87
for 1,596 documents. At list price a Jev call costs 42% of a Luna call for the same tokens; a
document sent to the fallback is billed at Luna's price. The backstop adds no model call, but each firing adds an arbiter
call. Measured figures replace these after the stage-1 run.

## Left to the builder

- How the judge hotfix reaches the current attempt's gate record (the judge methods take no state).
- The exact wording of the evidence block, frozen by content and hash like a prompt.
- How the backstop's hint to the arbiter (a valid destination of the judge route in the vendored
  graph) interacts with the decision-point note in [vendor hotfixes](../../vendor-hotfixes.md).
- Where the stage-1 report lives and which existing gate calibration command it extends.
- Tests, documentation rows (`docs/jobs.md`, `docs/decision-model-inputs.md`, vendor hotfixes,
  numbering reservations, critical regressions, CHANGELOG) and run-config templates. Templates are
  written but not launched.
