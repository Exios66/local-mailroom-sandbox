# Production slices: launch, gate, fix, step up

This runbook covers how a production run is approved. Each run is a CLI-launched pipeline run over a fixed, held-out slice of the Hugging Face mailroom dataset (pin `cb1e8c98`: Hub branch `correspondence-headers-v9.3`, the v9.3 tag with each correspondence email's own header lines restored; 3,302 rows), and it passes the **slice gate**. On the nested ladder (100, 250, 500, full) a slice passes its gate before the next, larger slice runs; `slice-0200.yaml` is gated the same way but sits outside the ladder and has no step-up.

- Design: [`docs/design/specs/2026-11-16-production-slice-gate-design.md`](../design/specs/2026-11-16-production-slice-gate-design.md)
- Tracker: Exios66/local-mailroom-sandbox#305
- Fix backlog: Exios66/local-mailroom-sandbox#306
- Launch readiness: [the 2026-11-28 OpenRouter launch review](../audits/2026-11-28-openrouter-production-launch-review.md)
- Earlier state and next actions: [`production-readiness-handoff.md`](production-readiness-handoff.md) (2026-11-16; its run ids and counts predate the rc.10 draw)

This page is hand-written. It is not generated from `config/runbooks/catalog.yaml`.

## Slices

All slices keep r3's (`config/runs/pipeline-qwen-flash-25-fit-r3.yaml`) agent routes and knobs and other prompts. r3 stays the measured confidence baseline. They differ from r3 in:

- the label source: the pinned staged overlay instead of `interim_labels: true` (below);
- the dataset revision: `cb1e8c98` (Hub branch `correspondence-headers-v9.3`: the `v9.3` labels the overlay is built on, with the correspondence email headers restored) instead of r3's `bc9eab28`. Labels read from the v9.3 text apply through `text_lineage`, and preflight refuses a new live lock on the v9.3 text (`SANDBOX_ALLOW_OLDER_TEXT=1` reproduces an older run on purpose);
- the specialist prompts: since 2026-12-01 the lineage frontrunners `insurance_claims_specialist_condensed_v5`,
  `correspondence_specialist_condensed_v6`, `corporate_records_specialist_condensed_v2` and
  `contracts_specialist_condensed_v4` (promoted on owner sign-off as the best candidates; the paired dev run
  `rb1-r13b-devall-rc18-best` against `rb1-r13b-devall-rc18-at-base` measures them; earlier slice runs used
  correspondence `condensed_v3` instead of r3's `condensed_v2`);
- `job.require_expanded_inputs: true`: preflight fails if a long-context reader is still on the short input budget;
- `job.schema_guide: true`: all five classes receive guide descriptions for retained subclass fields through HF-023/HF-024. Contract (all 15 entity fields since the 2026-11-30 contract runtime-field alignment), corporate record, correspondence and five merger entity fields also receive curated output-schema descriptions (`mailroom_sandbox.schema_guide`), and the judge's field contract (HF-041, PR #510) shows the same text. Contracts were adopted under it (`ab-contracts-condensed-rc13-v3arm`); the other classes are not yet measured with all-class guidance on. Insurance has no curated overrides, so its retained fields use the registry guide text where available. The contract and merger guide text added on 2026-11-30 is not yet measured in a live arm;
- `job.long_document_head: true`: the sorter and intake read a document over 150,000 characters from its head (the sorter also reads its tail) instead of refusing it;
- `confidence.by_class.*.caveat_acceptance_parks: true` on all five live classes, merger agreements included, so an arbiter `accept_with_caveats` parks for review (this is a runtime safety policy, not a change to which classes the production score gate includes);
- `job.governor: {retries: 4, calls: 20, calls_by_class: {merger_agreement: 24}, near_empty_chars: 0, link_duplicates: false}`:
  a per-document call budget. A clean document makes about 4 calls and the deepest budgeted path about 12, so
  only a document whose retries compound reaches 20; it then stops (`governor:call_budget`) instead
  of running on to the hard 40-call ceiling, which ends it as an error row. A stopped document parks for review, or archives with caveats when its latest judge verdict is `complete` and the archive guards hold. The slice budgets allow at most three counted rounds (a sorter retry, a confidence re-read and one
  Boss entry; no arbiter re-read since 2026-12-01), so `retries: 4` never binds; near-empty pre-review and duplicate linking stay off.
  Every slice config and its twin (100, 200, 250, 500, full) also sets `sorter_ceiling: 0.95` and `spend_usd: 1.0`
  (cost audit, 2026-12-01). With the ceiling, a sorter answer at 0.95 or above that the routing would retry
  (merger agreements: sorter bar 0.98) gets the reviewer's second opinion instead of a second sorter call.
  `spend_usd` is a per-document tripwire (`governor:spend_budget`) against runaway spend. Offline estimate
  of the deepest path under the earlier retry budgets on flash (3 specialist reads, 2 judge passes, arbiter, boss, intake, sorter,
  reviewer and one failed call billed at its reservation; 3.5 characters per token, 6k tokens of prompt and
  schema per call): the largest drawn merger costs about $0.17 on slice 100, $0.18 on 250, $0.26 on 500
  and $0.62 on the full slice (1.0M characters, about 288k tokens, past the 256k tier that doubles the
  prompt rate), so the tripwire keeps 1.6x headroom on the full slice. The finished
  `production-slice-0100-r3` run is not touched: its lock keeps the governor it ran with;
- HF-040 (`confidence.skip_settled_verification`, overlay default): an extraction under its archive floor
  whose confidence retry and arbiter repair are both spent parks without another judge, arbiter or boss call;
- HF-038, HF-039 and HF-041 default on through `config/taxonomy.overlay.yaml`: a valid first extraction
  reaches the judge before a blind confidence reread, and both verification methods receive
  class-specific source-grounding guidance and the requested fields' definitions (HF-041). The overlay default budgets stay one confidence retry,
  one arbiter repair and two judge passes (the slices override the verification budget, below); a judge parse failure gets one repair call, then
  parks if it still cannot be parsed. Neither guidance nor a complete verdict clears an
  archive floor. These repairs require fresh locks; see the [r3 audit and open acceptance](../audits/2026-11-29-r3-routing-repair.md);
- `confidence.specialist_field_definitions` (HF-020/HF-021, overlay default on): the corporate specialist's
  request schema describes every factual field: an applicable core field with the vendored or schema-guide
  text, an extension field with the Dojo registry's definition. With the schema guide on, the guide text
  wins, so the specialist reads what the judge's field contract shows;
- no verification retry for every class, merger agreements included (2026-12-01): `confidence.judge_max_passes: 1`,
  `arbiter_retry_max: 0` and `judge_exhausted_to_arbiter: false` at the top level and in the
  `merger_agreement` entry, since a `by_class` entry overrides the global keys. A `partial` or
  `incomplete` judge verdict parks for review; a `complete` one still archives when the archive guards
  hold, and the confidence retry (`retry_max: 1`) is unchanged. In the rc17 dev25 arms the arbiter retry
  loop used 76 of 161 calls, newly qualified no document and let two wrong extractions archive
  ([diagnosis-v1](../../reports/pipeline-smoke/9.3.1-rc.17/diagnosis-v1.md)).
  `tests/test_production_retry_budget.py` resolves each class's effective budget;
- `confidence.by_class.insurance_claim.archive_min_extraction_confidence: 0.96` with `archive_floor_model: qwen/qwen3.7-flash` (HF-035, HF-036): an insurance claim whose extraction confidence is under 0.96 never archives. HF-038 preserves this bounded floor-driven reread because an earlier judge verdict cannot clear the floor; an arbiter can still order its existing repair. Hard extraction failures retain their bounded recovery. A subfloor archive proposal goes to review with the `below_archive_floor` cause, whatever the judge, arbiter or loop governor says. The floor is flash's confidence scale: a run that extracts insurance claims with another model is refused until the floor is recalibrated for it. On seven flash runs, 6 of 9 insurance archives at 0.95 scored under 0.90, against 3 of 45 at 0.97 or 1.0. For the other classes the self-reported confidence does not separate good from bad extractions, so they set no floor;
- `confidence.by_class.insurance_claim.sorter_high: 0.95` (HF-037): the sorter's auto-accept bar, certified on 746 flash sorter calls on dev and calibration documents (`config/runs/calib-sorter-high-flash.yaml`). r3 sets no insurance `sorter_high`; the shared `high` (base 0.98) still sets the reviewer and arbiter bars;
- the draw (size, `sample_seed: 3302`, `draw: ranked`, the exclude list) and the caps.

The settings the slices run with:

- blind routing and the pinned staged label overlay (`dataset.staged_overlay: 9.3.1-rc.19`, which replaces r3's `interim_labels: true`; pull it first with `python scripts/pull_staged_overlay.py --version 9.3.1-rc.19`, see [the staged overlay guide](../staged-label-overlay.md); new preparations use the verified rc.19 cut, which carries the corporate subclass fields, the rc.12 contract and corporate label rounds, the rc.13 full-slice contract round, the rc.14 correspondence header labels and the rc.15 contract parties without defined-term aliases and correspondence intent round, the rc.16 short party names, rejoined header recipient names and unlabeled copied effective dates, and the rc.17 dev label repairs, contract runtime fields, merger `agreement_date` labels and signing-date-only `effective_date` absences, the rc.18 corporate `instrument_kind` schema kinds and reviewed correspondence subclasses, and the rc.19 contract and merger signatories and CUAD term/renewal split; existing run locks retain their approved version);
- the adopted condensed specialist prompts, named in each slice config. Since 2026-11-29 that includes
  the contracts specialist: `contracts_specialist_condensed_v3` replaced the code-default
  `contracts_specialist_v33_simplified`. On a paired 30-contract A/B on rc.13 it scored a mean of 0.747
  against v33's 0.723 (`agreement_date`, which v33 never names, 0.923 against 0.615; 15 wins, 10 ties,
  5 losses). Those 30 contracts were slice-0250 contracts, so the A/B joined the exclusion list and the
  slices redrew without them. v3 is not yet measured on held-out documents. From rc.17 the slices name
  `contracts_specialist_condensed_v4` instead: v3 with one line changed, its `effective_date` rule, which
  now follows the labeling guide (null when the agreement is only dated, made or entered into as of a
  date; that date is the `agreement_date`). v3 filled `effective_date` with that date, which rc.17 scores
  as a false positive. v4 is a lineage candidate with no A/B run; v3 stays frozen;
- the decision reviewer `typesafe/jev-1.14` on question set `reviewer_decisions_v3.5.0` (with HF-062, the
  sorter's reasoning in the handoff), at each class's calibrated cutoff (`reviewer-calibration-jev-1.14-v3.5.0`:
  0.52 / 0.66 / 0.63 / 0.77 / 0.95; promoted 2026-12-01, replacing 3.3.0);
- `qwen/qwen3.7-flash` on OpenRouter;
- `sample_seed: 3302`, with per-class strata.

The 100, 250, 500 and full draws are nested, so a smaller slice is a subset of the next. `slice-0200.yaml` is
not part of that ladder (see below) and is compared only with other runs of itself. Every document listed in `config/production/excluded-ids.txt` (via `dataset.exclude_ids_file`) is dropped before the draw.

The list holds 217 documents (187 before the contracts condensed A/B joined it on 2026-11-29); its header names the run each one came from (`scripts/build_excluded_ids.py`).

Contracts are drawn on either kind of truth (`dataset.task_gt_min_field_labels: 2`). A contract with
CUAD labels qualifies as before. A contract whose CUAD map is empty qualifies when the pinned staged
cut gives it at least 2 field labels, the gate's `min_labelled`. SHF-016 scores such a contract on
those field labels, and the gate counts them. So the contract labels from the label repair and
expansion campaign are measured, not left out of every slice. With `9.3.1-rc.10`, `9.3.1-rc.11`, `9.3.1-rc.12`, `9.3.1-rc.13`, `9.3.1-rc.14`, `9.3.1-rc.15` and `9.3.1-rc.16` alike (the same draw), every CUAD-empty
contract qualifies, with 3 to 9 field labels each. With the 217-id list, 85 remain (6 of the 91 were
A/B contracts): they take 1 of the 18 contract places in slice 100, 7 of 35 in slice 200, 6 of 45 in
slice 250 and 12 of 91 in slice 500, and slice-full gains all 85. No other class changes, and the
100/250/500 slices still nest. Under `9.3.1-rc.17` the same 85 contracts qualify and every slice draws
the same documents in the same order as under rc.16, and so does `9.3.1-rc.18`. Under `9.3.1-rc.19` slices 100, 250, 500 and
full draw the same documents in the same order; slice 200 swaps one merger (see below). The set follows the pinned cut, so a run locked before this change, or on
another cut, refuses resume rather than drawing a different set.

### What rc.19 changes for the next run

The rc.19 cut changes contract and merger truth only; prompts, models and routing stay as under rc.18.
Against rc.18 it changes 199 overlay cell values: 35 dev, 42 calibration and 122 held-out (on 108
documents, from the two deterministic builder rules; no held-out label was read or written by hand):

- **Contract and merger `signatories`.** The signer rule reads every column of a side-by-side
  `By: /s/` block (#591): 116 cells gain a value and 18 gain missed signers. Owner ruling (#593):
  someone who signs only an appended guaranty, acknowledgment, consent or joinder is not a signatory
  (2 corrected labels; the rule stops at an appended instrument).
- **Contract `term_length` and `renewal_terms`.** A CUAD span stating both the initial term and its
  renewal is split between the two fields (28 and 31 cells, one renewal fragment removed), and one dev
  document gains a reviewed term.
- **Two reviewed dev corrections**: one contract `parties`, one `termination_notice_period` (#591).

The drawn documents with changed labels: 7 of slice 100 (4 contracts, 3 mergers), 10 of slice 200, 13
of slice 250, 25 of slice 500 and 161 of the full slice (82, 79). Slices 100, 250, 500 and full draw the
same documents in the same order under rc.18 and rc.19. In slice 200 the new signatories labels lift
three mergers over the label floor (`under_labelled` 27 to 24), and `DOC-5f5d40f6b2c338ac` takes
`DOC-d9157f4ad78024e5`'s place in the merger `other` stratum; the strata counts are unchanged. Contract
and merger scores on rc.19 are not comparable with rc.18 runs on those documents.

The jev-1.14 reviewer cutoffs were calibrated on rc.18 (`reviewer-calibration-jev-1.14-v3.5.0`, whose
lock keeps that cut). rc.19 changes 42 calibration cells, all contract and merger `signatories`,
`term_length` and `renewal_terms`; the cutoffs stay as calibrated until a rerun on rc.19.

### What rc.18 changes for the next run

The rc.18 cut changes truth only, and the draw stays as under rc.17. The slices prepared with it also
run the defaults promoted on 2026-12-01, which change prompts and routing: the judge reasons first
(HF-052), cites and checks specialist evidence (HF-059/HF-060) and re-asks a cut reply with room
(HF-048); a corporate schema violation is named in the retry handoff (HF-047); correspondence is
subclassed by content (HF-057/HF-058); merger and insurance judge-partial extractions at 0.85 or above
archive (HF-055); the insurance arbiter band is 0.95 (HF-037); the reviewer is `typesafe/jev-1.14` on
question set 3.5.0 (with HF-062) at its calibrated cutoffs; and `job.evidence_check` and `job.subclass_field_note` are
on. Against rc.17 the cut changes 199 overlay cells, on 98 dev and 7 calibration documents and no
held-out document:

- **Corporate `instrument_kind`.** 11 dev labels that held the instrument's title ("Specimen Class A Common
  Stock Certificate") now hold the schema kind (`specimen stock`, `registration rights`), which is what a
  specialist reports and the scorer compares.
- **Correspondence `communication_type`.** The 94 reviewed subclass corrections of the intent round
  (#509) are in the cut. A run does not apply the overlay's `subclass` (SHF-013 owns subclass repairs),
  but the `communication_type` derived from it is scored and changes value on 35 of those documents.

The drawn documents with changed labels: 3 of slice 100 (1 corporate record, 2 correspondence), 3 of
slice 200 (correspondence), 6 of slice 250, 8 of slice 500 and 36 of the full slice (10, 26). Every slice
draws the same documents in the same order under rc.17 and rc.18. Corporate and correspondence scores on
rc.18 are not comparable with rc.17 runs on those documents; the other classes are unchanged.

### What rc.17 changes for the next run

The next production run (`production-slice-0100-r4`, and every slice prepared from now on) differs from
an rc.16 preparation in two inputs, and in nothing else:

- **Truth.** rc.17 changes the scored value or presence of 1,374 overlay cells against rc.16 (1,616 counting
  cells whose source or evidence alone changed): 1,305 on 260 dev documents, and one merger
  `effective_date` per document on 43 held-out and 26 calibration mergers. On contracts, 65 dev
  `effective_date` cells become documented absences because the agreement is only dated as of a date, 5
  populated ones become absences, and 13 leave the overlay unlabeled (the Hub has no value there). 43 dev
  mergers gain an `agreement_date`. The held-out and calibration mergers' new `effective_date` absences
  were held as `disputed_unresolved` in rc.16 and have an empty Hub value, so a predicted date there is
  now a false positive. The drawn documents with changed labels: 12 of slice 100 (7 contracts, 5
  mergers), 22 of slice 200 (14, 8) and 279 of the full slice (161, 118).
- **Contracts prompt.** `contracts_specialist_condensed_v4` replaces v3 (see the settings above).

The draw does not change: every slice draws the same documents in the same order under rc.16 and rc.17.
Scores on rc.17 are **not comparable** with scores on rc.16 or earlier cuts, for contracts and mergers
above all: compare a new run with a run on the same cut. `sandbox rescore` re-applies the cut a run locked, so
scoring an older run on rc.17 truth needs `--dataset-file` with rows prepared on rc.17 ([rescore](../rescore.md)),
and the prompt change still stays in the comparison. SHF-026 (on main) also stops
scoring six held-out bylaws cells, whatever the cut.

### The 200-document core slice

`slice-0200.yaml` is the core full-pipeline experiment. It is built to be representative and to carry
the best label coverage the pinned cut allows:

- **Class mix**: each class's share of the eligible pool (3,061 documents under rc.19 after the exclusion list
  and the floor below; 3,058 under rc.18), so 35 contracts, 26 corporate records, 61 correspondence, 69 insurance claims and
  9 merger agreements.
- **Subclass mix**: `sub_buckets` give each subclass its share of its class (largest remainder), so the
  draw holds 50 of the pool's 55 subclasses, against 42 for a plain class-bucket draw of the same size.
  The five left out each hold under half a place (for example `attorney_demand`, 3 documents).
- **Label floor**: `dataset.min_labelled_units: 3` drops, before the draw, every document scored on fewer
  than 3 labels after the pinned overlay (`gate.labelled_count`). Preflight on current main reports 27 such documents
  under rc.16, rc.17 and rc.18 (`under_labelled=27`; 34 was recorded for the earlier cuts) and 24 under rc.19, under 1% of the
  pool, so every drawn document has at least 3 scored labels and the class mix does not move. A floor of
  4 would drop about 225, mostly correspondence, and skew the mix.
- **Label density**: a mean of 8.9 labelled units per document, the same as a plain draw (8.9): the
  floor removes the near-unscorable tail without favouring the most-labelled documents.
- **Short documents stay in**: 9 correspondence documents are under 200 characters (short Enron emails
  and cover notes, as in the pool, where 104 of 938 are). Each has at least 3 labels.

Because its buckets are subclass quotas, it is not a subset of slice 100 or a superset of the others,
so never pair it with a ladder run; compare it with another run of `slice-0200.yaml` (a new `run_id`,
the same draw).

The slices use `dataset.draw: ranked`. Each class bucket is ordered by a per-document hash rather than shuffled, so adding ids to the list keeps the rest of every slice in place. Only the documents that were removed are replaced, and the ladder slices stay nested. The default `shuffle` draw would reshuffle the whole bucket.

| Config (`config/runs/production/`) | Documents | contract / corporate / correspondence / insurance / merger | `api_cost_cap_usd` | `max_wall_seconds` |
|---|---|---|---|---|
| `slice-0100.yaml` | 100 | 18 / 14 / 30 / 33 / 5 | 2 | 7,200 |
| `slice-0200.yaml` (core experiment; subclass strata, does not nest) | 200 | 35 / 26 / 61 / 69 / 9 | 4 | 10,800 |
| `slice-0250.yaml` | 250 | 45 / 34 / 76 / 83 / 12 | 5 | 10,800 |
| `slice-0500.yaml` | 500 | 91 / 68 / 151 / 167 / 23 | 10 | 14,400 |
| `slice-full.yaml` | 3,085 (every remaining row) | 536 / 417 / 945 / 1,045 / 142 | 70 | 86,400 |

Each of 100, 250 and 500 has a `*-modal-host.yaml` twin. A twin differs only in `run_id` and `job.mode: modal`: the Modal `sandbox-job` worker runs the job, and every model call still goes to OpenRouter. The worker gets `OPENROUTER_API_KEY` from its deploy Secret, so deploy it from a shell that has the key set (see "Modal job-host parity" below). A run that never calls OpenRouter has the key removed on the worker.

## Bars

The bars live in [`config/production/bars.yaml`](../../config/production/bars.yaml).

| Bar | Value | Scope |
|---|---|---|
| Correct archive | Dojo score ≥ 0.90 on the labelled fields, without the templated corporate/correspondence `keywords` and `subject_matter` (Exios66/llm-dojo-scoring#164) | per document |
| Wrong-archive rate | ≤ 2% of scorable archives (point estimate) | per slice, pooled over the gated classes |
| Review rate | ≤ 5% of documents (point estimate) | per slice, pooled over the gated classes |
| Crashes | 0 run errors and 0 `judge_error` | per slice, mergers included |

- **Gated classes:** contract, corporate_record, correspondence and insurance_claim.
- **Mergers:** outside the quality, wrong-archive and review-rate bars, so their scores never fail a slice. A merger crash or `judge_error` still fails it, like any other.
- **Contracts and mergers:** scored on CUAD and MAUD units. A contract with an empty CUAD map is scored on its field labels instead (SHF-016), and the gate counts those toward `min_labelled`.
- **Unscorable:** a document with fewer than 2 labelled fields. A gated pool that has archives but none scorable fails the slice. If more than 25% of the pool is unscorable, the gate only warns.
- **Per-class bars:** these apply from the 500-document slice onward. Below that they are diagnostic only.
- **Scorable minimum:** from the 500-document slice onward, a gated class with fewer than 20 scorable archives (`min_scorable_per_class`) fails the slice, because its per-class rates would not be evidence. Corporate records are the class at risk: with `9.3.1-rc.10`, slice 500 has 64 scorable corporate documents of 68.
- **Wilson bounds:** `gate.md` prints the Wilson 95% upper bound next to each rate, for information. The pass rule uses the point estimate.
- **Reporting-only rates:** the pooled block also reports the qualifying archive yield (`correct_archive_rate`: correct archives over gated documents), the measured spend (`cost_usd`) and the spend per qualifying archive. Spend is blank unless every document that ran has a cost. None of these changes the verdict.
- **Retry benefit:** when a document was re-extracted, `gate.json` adds a `retry_benefit` block and `gate.md` a **Retry benefit** table. It scores the first attempt in `extraction_attempt_history` with the gate's scorer and compares it with the kept extraction, pooled and per class. It counts documents improved, worse and unchanged, qualifying archives `gained` (the first attempt was below the quality bar) and `lost` (the first attempt met it), and the spend per qualifying archive. It measures retries by extraction quality and qualifying archives, not by judge verdicts. The first-attempt side covers quality only: routing might still have sent that attempt to review.

## The loop, for slice N

0. **From a git worktree, set the environment first.** A worktree's `.venv` links to the main checkout, so without this every command below would run the main checkout's code and vendored trees. Preflight's `checkout` check now fails in that case (#312):

   ```bash
   export PYTHONPATH="$PWD/src"
   ```

   Then prepare the machine. Each item fails closed, but finding out at preflight wastes the slot:

   - **Install** `pip install -e ".[dev,observability]"`. The run mirrors every span to `data/traces/<run_id>.spans.jsonl.gz`, and the gate audit fails without it; the mirror needs the OpenTelemetry SDK from `[observability]`. Preflight refuses a run without it (`trace_sink`), and `sandbox doctor` reports it as `span-mirror`.
   - **Key.** `OPENROUTER_API_KEY` in the launching shell. Leave `OPENROUTER_BASE_URL` unset: a value that is not OpenRouter turns off the provider pins and the per-call spend guard.
   - **Label cut.** The slices select `9.3.1-rc.19`. Pull it (GitHub access to mailroom-issues), or import a bundle exported from a checkout that has it, then verify:

     ```bash
     python scripts/pull_staged_overlay.py --version 9.3.1-rc.19            # or: --import <bundle>.tar.gz
     python scripts/pull_staged_overlay.py --version 9.3.1-rc.19 --check    # ok: ... manifest 8767d2983bdd
     ```

   - **Doctor and hotfixes.** `sandbox doctor` with no `FAIL`, and `python scripts/check_hotfixes.py`.
   - **Prices.** `python scripts/refresh_api_prices.py --check`, since the sheet's prices are dated.
   - **A fresh run id.** `sandbox run list`. `production-slice-0100`, `production-slice-0100-r2` and `production-slice-0100-r3` are historical runs with different locked code or inputs; the config names `production-slice-0100-r4`, the first slice-100 run on rc.18 (it has not run on rc.15, rc.16 or rc.17). The r3 run is done; its [routing audit](../audits/2026-11-29-r3-routing-repair.md) is diagnostic evidence. Set the config's `run_id` to the next unused `-r<N>` rather than resuming or forcing an old one. Inspect row IDs, labels and prompt locks before claiming a paired comparison (step 6). The naming rules are in [experiment naming](../experiment-naming.md). A run directory that preflight prepared but never started (cursor 0, no ledger row) is safe to re-prepare.
   - **Served-model evidence.** Nothing to set. `run start` writes the served model, provider and pin status of every call to `data/runtime/runs/<run_id>/served.jsonl`, and each pipeline item records its own calls under `pred.served_calls`. A substitution has `status: mismatch` there (and a log warning). `SANDBOX_SERVED_LOG`, when set, receives a copy of every row; `sandbox report build` reads both files and counts a call once.
   - **One commit and one cut for the whole ladder.** A step-up compares runs, so do not change the checkout, the vendor pins or `staged_overlay` between slices.

1. **Preflight** (no spend). Every check must be `ok`. Plain preflight probes the Hub dataset but not the engine; `--live` adds the engine probe, and `--offline` skips the network probes, at the cost of leaving those checks unverified. Before a paid slice, run it with `--live` so a bad key or model id fails here, not on the first document:

   ```bash
   sandbox run preflight --config config/runs/production/slice-0100.yaml --live
   ```

   For slice 100, expect `rows=100`, dataset `sha256=15dcb2dddd13…` and `excluded=217/217`. For slice 200,
   expect `rows=200`, `sha256=6e4a115dd81e…`, `excluded=217/217` and `under_labelled=24 (min_labelled_units 3)`. The
   `vendor_hotfixes` and `scoring_hotfixes` checks list every hotfix as `applied` or `current`;
   `label_overlay` reads `9.3.1-rc.19 (newest pinned), cached and matching its pin`; and
   `code_freshness` reads `HEAD … contains origin main …; no uncommitted code`. If
   `code_freshness` fails, run `git fetch origin main`, update the branch and preflight again; do not
   set `SANDBOX_ALLOW_STALE_CHECKOUT` for a production slice ([guards](../jobs.md)).

2. **Start.** This is the spend gate. Only a human launches it, with their own initials:

   ```bash
   sandbox run start --config config/runs/production/slice-0100.yaml --initials <XX>
   ```

   After launch, check that `dependency_sources` in the run's `spec.lock.json` matches the checkout you launched from.

   **Spend evidence.** `run start` appends a row to `reports/run-ledger.md` (initials, spec hash, cap; the result cell fills in at the end). The run's `events.jsonl` may end with an `api_unreported_charge` warning. That is the call guard charging each request that failed without reporting usage but may still have been billed (a timeout, say, whether or not it was retried) at its worst-case reservation, an upper bound, so the run's cap counts it and a resume keeps it. Add it to the reported cost when you quote a run's spend; it is not a missing bill.

   **When a run stops before it finishes:**
   - **Cap or wall abort** (`api_cost_cap_usd`, `max_wall_seconds`): the run ends `failed`. The cap is part of the spec hash, so it cannot resume with a higher cap. Stop and diagnose before a new run id. `max_wall_seconds` is checked only between documents, so in-flight documents can run on to their own one-hour deadline.
   - **A document exception:** for `task: pipeline`, a document that raises runs again up to `job.max_retries` times (1 on the slices), but only when the failed attempt made no model call: a restart reruns the whole graph, so an attempt that already billed calls becomes an error row instead (`job.retry_billed_documents: true` restores the old retry). A refusal by the API call guard (the run's cap or the 40-call ceiling) is never retried, and no retry starts once a wall, GPU or API cap is reached. The 40-call ceiling covers all of a document's attempts, not each one. A document that still raises becomes an error item row that carries the usage its attempts billed. With `job.fail_fast: false` (the slices) the run goes on. With `fail_fast: true` no new document starts, the documents already in flight finish, and the run fails. The run's gate counts error rows.
   - **A crash or an interrupt** (the checkpoint still says `running` or `paused`): a human resumes it with `sandbox run resume --run-id <id> --initials <XX>`. The resume replays finished items without re-billing them and re-runs the rest, error rows included: a document's new answer replaces its error row, and the error row's billed usage stays in the resume's budget.
   - **A run that ended `failed` or `done` is final.** That includes a `fail_fast` stop, a cap or wall abort, and a run that finished with error rows. `sandbox run resume` returns its stored summary and re-runs nothing, error rows included. Diagnose it, then start a new run id. A document that fails the same way twice is a fix-loop finding, not something to resume past.
   - **Routing switch set:** preflight's `routing_env` check refuses the run while `MAILROOM_JUDGE_VERIFY`, `MAILROOM_JUDGE_HIGH_BAND`, `MAILROOM_LLM_INTAKE`, `MAILROOM_LLM_FREE_ONLY`, `MAILROOM_RELATIONS_LLM` or a `MAILROOM_VISION_*` switch is set in the shell or in the `.env` the vendored pipeline loads. They change which model calls run but are not in the lock; unset them.
   - **Spend guard missing:** `run start` refuses a run with `job.api_cost_cap_usd` when the provider-pin wrappers that guard each API call are not installed (`the per-call API spend guard is not installed`). The warning `provider pins not applied` above it names the cause; fix the install before starting the run.
3. **Gate.** This step is offline and writes only `gate.json` and `gate.md` into the run directory. It exits `0` on pass and `2` on fail. It exits `1`, with a JSON `failed` status, when the run is missing or never started (no `items.jsonl`), or when the gate itself errors (a bad bars file or a scorer failure):

   ```bash
   sandbox run gate --run-id production-slice-0100-r4 --thresholds
   ```

4. **Read the buckets.** Each review and each wrong archive has exactly one primary cause, taken in this precedence order:

   | Order | Cause family | Causes |
   |---|---|---|
   | 1 | mechanism | `judge_error`, `crashed`, `transient` |
   | 2 | input | `input:near_empty` (reviews only: document text under 200 characters) |
   | 3 | classification | `wrong_class`, `reviewer_unknown`, `reviewer_disagreement`, `arbiter_escalated` (the classification arbiter) |
   | 4 | judge | `arbiter_escalated` (the extraction arbiter, which ruled last on the judge lane), `partial_exhausted`, `judge_rejected` |
   | 5 | label | `label_suspect` (a heuristic `intent` label only: never one an interim, staged or near-gold overlay supplied) |
   | 6 | extraction | `missing_field`, `out_of_enum`, `date_format`, `wrong_value`, `cuad_missed`, `cuad_false`, `maud_wrong` |

   A reviewer cause (`reviewer_unknown`, `reviewer_disagreement`, the reviewer's low confidence) is settled when the item records that the classification arbiter accepted a class (`classification_arbiter_decision` is `accept_sorter` or `accept_reviewer`): extraction ran only after that acceptance, so rows 4 to 6 decide first and the reviewer cause names the bucket only when none of them applies. An item without the decision keeps the order in the table, with one exception: the extraction arbiter outranks the reviewer's low-confidence doubt.

   Two mechanism buckets sit outside this order:
   - `mechanism:scorer_error`: a Dojo failure while typing the extraction miss.
   - `mechanism:unmapped:<raw>`: a review none of whose causes maps. It comes last.

   A wrong archive of a near-empty document keeps its classification or extraction cause, because the pipeline was confidently wrong about it.

   When items record per-agent usage, `gate.json` has a `calls` block and `gate.md` a **Model calls** section: calls per document by agent (sorter, specialist, judge, arbiter, ...), per class and per outcome. Read it before attributing a run's cost; a clean judged document is about four Qwen calls (sorter, extraction, judge completeness and accuracy), and parks that ran repairs cost more.

   Every document row in `gate.json` links to three things:
   - `archive`: its archive directory, `data/archive/SANDBOX-sandbox_pipeline_<run_id>-<doc_id>/`. An archived document must have the `<class>` subdirectory of the class it was archived as.
   - `trace_id`: the run's trace id.
   - `span_id`: its own `job.item` span in `data/traces/<run_id>.spans.jsonl.gz`. A node span alone does not count.

   A missing or unreadable link fails the gate. `gate.md` lists every document in its **Documents** table, with class, outcome, score, labelled units, cause, archive link and span id.
5. **Fix the largest fixable bucket.** See "Where a fix lands" below. Record each fix on #306.
6. **Re-run the same slice and compare.** The paired check fails a re-run whose labels differ from the earlier run's (`re-run labels differ`). Pulling a new overlay does not change the labels an earlier run locked. So an earlier run scored on other labels (interim and near-gold, or an older overlay cut) is not a valid pair: first run the slice once on the current overlay as the baseline, then pair re-runs against that run. Give the re-run a new `run_id`, then gate it with the earlier run as its pair:

   ```bash
   sandbox run gate --run-id <rerun> --prev-run-id <earlier>
   ```

   When both runs drew the same documents, the gate runs a paired **re-run** check: both runs are gated on those documents. The fix is kept only if the re-run's pooled wrong-archive rate, review rate, crash count and `judge_error` count are all no higher than the earlier run's. Its reasons are prefixed `re-run:`. The re-run's own gate verdict still applies.
7. **Step up when the slice passes** (the 100/250/500/full ladder only; `slice-0200.yaml` has no step-up). Launch the next slice, then gate it against the slice it contains. The command gates the whole new run first, as in step 3. It then adds the step-up check, which judges only the new documents, and prefixes its reasons `step-up:`. Either check can fail the verdict, so a step-up whose new documents pass can still FAIL on the whole run:

   ```bash
   sandbox run gate --run-id production-slice-0250 --prev-run-id production-slice-0100-r4
   ```

**Judge policy per class.** Every class is judged today (HF-007). To stop judging a class above a band, first run
`python scripts/judge_policy.py --run <finished run> [--run ...]` on runs that judged every document (r3 does). It
uses dev and calibration documents only, scores the attempt the judge first ruled on, and recommends per class.
Set the recommended `confidence.by_class.<class>: {judge_above_band: false, judge_band_high: <band>}` in a new slice
run (fresh `run_id`), then gate it against the earlier run with `--prev-run-id`: the paired re-run check keeps it only
if wrong archives, reviews, crashes and `judge_error` are all no higher.

**Thresholds.** `--thresholds` replays higher judge thresholds. For each candidate threshold, per class and pooled, it shows:

- the documents a higher threshold would send to the judge;
- the wrong archives it could catch and the correct archives it would disturb;
- the projected wrong-archive and review rates, next to the current ones. These assume every caught wrong archive goes to review. A worst-case review rate also assumes the judge rejects every other judged document.

It is an upper bound. A threshold change is adopted only on new documents, and only when it holds the wrong-archive bar.

## Where a fix lands

| Cause | Where |
|---|---|
| Specialist prompt wording | **Here.** Add a new `config/prompts/<agent>_condensed_v<N>.txt` and a lineage entry in `specialist_condensed_lineage.yaml`. Adopt it only after a paired A/B on held-out documents (`scripts/compare_specialist_prompt.py`). |
| Schema descriptions, judge, retries, merge logic | **Upstream** in llm-mailroom, then re-vendor with `/vendor-sync`. Never hand-edit `vendor/**`. |
| Scoring, ground truth, templated labels | **Upstream** in llm-dojo-scoring. |
| Corpus content (stripped attachments, near-empty rows) | **Upstream** in Mailroom-Corpus-EDA. |

A document used by a separate tuning run must never be gated. The fix loop is the one exception: a re-run (step 6) confirms a fix on slice N's own documents, so those documents are tuned on, and because the ladder slices nest they stay in every later ladder slice. That is why a ladder step-up's held-out evidence is its new-document check (step 7); the whole-run numbers of slice N+1 are partly in-sample. `slice-0200.yaml` does not nest, so its fix-loop re-runs compare only with another run of the same config. When you add a tuning run:

1. Add it to the regenerate command in `scripts/build_excluded_ids.py`, then regenerate `config/production/excluded-ids.txt`.
2. Do this **before** the next slice launches. With the ranked draw, the slices that have not run yet keep every document except the newly excluded ones.
3. Never exclude documents from a slice that has already been gated. That would break its nesting with the next slice.

A tuning run that itself excludes the production list would exclude its own documents once they are added. So the correspondence A/B arms exclude the frozen ladder list, `config/production/excluded-ids-ladder.txt`.

## Known limits

- **Sorter accuracy is in-sample.** The sorter prompt lineage was developed on the sorter handoff's train split (2,979 of 3,302 documents). Excluding that split would leave too few documents for the 500 and full slices.
- **The specialist prompts are not fully held out either.** The adopted condensed specialist prompts (corporate v1, correspondence v2, insurance v3) were validated on `gate-train` handoff draws. Those draws' document ids were not recorded, because the compare reports keep only counts. So those documents cannot be excluded, and some may appear in slices.
  - Fully held out: the pipeline-level tuning (the 11 ladder runs), the correspondence v3 A/B, the insurance v4 A/B and the contracts condensed A/B.
  - Partly in-sample: extraction quality on any document a specialist A/B used.
- **Insurance `claim_type`:** the vendored schema description and extract-node handoff still teach the CMS table tokens and override the prompt. The upstream fix is Exios66/llm-mailroom#174 §2 (PR Exios66/llm-mailroom#280). The vendored pin `8cebcd86` describes `claim_type` as the product line, a CMS row being `health`, so this should no longer recur. Report any `extraction:out_of_enum` on a CMS row.
- **`judge_error` from null `choices` (fixed):** OpenRouter sometimes returns a 200 response with `choices: null` when an upstream provider fails. Before llm-mailroom `63f6841`, the judge raised a non-transient `TypeError` on it, and the document parked instead of retrying (Exios66/llm-mailroom#260).
  - It is classed as transient since Exios66/llm-mailroom#261, which is vendored at `63f6841`. `tests/test_judge_second_pass.py` pins the fix.
  - Slices 100 and 100 r2 hit it on long contracts. Runs locked on an earlier pin still can.
- **Card-shaped numbers:** OpenRouter's Decisions endpoint refuses a document holding a 4-4-4-4 digit group (`403 content filter: [CREDIT_CARD]`). That includes the synthetic property-claim IBANs, which appear in 200 insurance claims.
  - The sandbox's Decisions backend masks that shape (`mask_card_numbers`) in the document text of every reviewer and extraction-gate request, and in every string of the extraction-gate handoff (an extracted IBAN field). The sorter handoff carries only class names and is sent unchanged.
  - Unbroken digit runs, such as EDGAR accession numbers and notice ids, are kept.
  - Since llm-mailroom `63f6841` (Exios66/llm-mailroom#271), the vendored reviewer records any other non-transient backend error as an error. Earlier pins recorded it as no answer (Exios66/llm-mailroom#268).
- **Near-empty documents:** some Enron cover notes lost their attachment, leaving only 32 to 56 characters of text (Exios66/Mailroom-Corpus-EDA#63).
  - The reviewer says `unknown` on them, and the gate buckets that review as `input:near_empty`, not as a reviewer fault.
  - They still count against the 5% review budget. With the 217-id list, slice 100 has none, slice 200 has 9, slice 250 has 3, slice 500 has 10 and the full slice has 104.
  - Preflight's `context_plan` warns about them by id.
- **A few corporate records are unscorable.** Corporate rows can carry fewer than 2 labelled fields once the templated `keywords` and `subject_matter` are dropped (Exios66/llm-dojo-scoring#164). The near-gold corporate labels in the staged cut fill most of them.
  - With `9.3.1-rc.10`: slice 100 has 1 of 14 corporate documents unscorable, against 0 in the other classes; slice 250 has 1; slice 500 has 4 of 68; slice-full has 8. With `9.3.1-rc.11`: 0, 0, 0 and 3, on the same draw. These counts come from the 2026-11-28 launch review.
  - The pooled unscorable share stays under the 25% warning, so read the per-class unscorable count in `gate.md` before trusting a corporate pass.
  - Correspondence carries ground truth on only 3 of its 11 fields (Exios66/llm-dojo-scoring#94), but enough to score every slice document.

## Modal job-host parity

0. **Deploy the job worker once per code or vendor change** (a human step; it creates the `sandbox-runs` volume on first deploy). Select the Modal profile first, and load the key into the same shell. The key travels in the deploy Secret, never the image:

   ```bash
   export MODAL_PROFILE=<profile> PYTHONPATH="$PWD/src"
   set -a; . <path-to-openrouter.env>; set +a
   (cd deploy && modal deploy modal_job.py)
   ```

   The subshell leaves you at the repository root for step 1. Keep the key loaded there too: preflight and `sandbox run start` check it in the launching shell. A twin whose worker lacks the key fails before its first document with "this run calls OpenRouter but the worker has no OPENROUTER_API_KEY".
1. Run the `*-modal-host.yaml` twin of a slice that already passed locally.
2. Require the same `dependency_sources` in both run locks. Bundle the same selected snapshots when deploying the job worker, and reject results whose provenance differs.
3. Gate the twin. The verdict must match, and every per-class rate must fall within the local run's paired confidence interval.

## Out of scope here

Stage 2, the self-hosted Modal vLLM ladder under the same gate, gets its own plan once `production-slice-0500` passes on OpenRouter. The Docker VM path follows the same configs once the job host has parity.
