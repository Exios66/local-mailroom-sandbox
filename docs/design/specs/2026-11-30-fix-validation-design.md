# Fix validation on the OpenRouter production route (pre-registered)

Status: pre-registered 2026-11-30, before either arm runs. Nothing here is a measured result.

## Question

Do the recent judge and specialist fixes measurably change production-route outcomes on
documents they were not designed from? The fixes under test:

| Fix | Switch | PR |
| --- | --- | --- |
| HF-038 judge before a blind confidence retry | `confidence.judge_before_confidence_retry` | #501 |
| HF-039 class-specific judge guidance | `confidence.judge_class_guidance` | #501 |
| HF-041 judge field contract | `confidence.judge_field_contract` | #510 |
| Corporate specialist field definitions | `confidence.specialist_field_definitions` | #510 |
| Guide descriptions for every class | `job.schema_guide` | #512 |

Two more changes are held fixed in both arms rather than tested in the pair:

- **SHF-024 (#508)** changes scoring only. The readout masks it on both arms and reports how
  far it moves the result, at no cost.
- **The header-restored correspondence text (`cb1e8c98`)** is the dataset revision of both arms.
  A paired test needs one text revision, so this pair does not estimate the repair's effect. The
  readout reports `header_unseen_labels` (SHF-019 drops) per arm, which should be near 0 on the
  restored text.

## Why not the existing arms

- **`ab-judge-patches-rc14-{off,on}`** isolates only HF-038 and HF-039. Both arms run HF-041,
  the specialist definitions and the schema guide, because those are overlay or production
  defaults.
  - Its draw is slice-0100's half draw: 11 heldout and 6 pool documents (runbook-v2), plus 3
    mergers.
  - All 50 documents are in `production-slice-0100-r3`, whose dev/calibration documents HF-038
    and HF-039 were designed from.
  - 49 of the 50 are `judge-vs-gate-shadow-0050`, which HF-041 was designed from. A result
    there is in-sample.
  - At 50 documents (about 32 dev/calibration) the minimum detectable rate change is about 0.2.
  - The held-out seal did not catch the heldout and pool documents. `heldout_seal.leak_errors`
    checks only draws whose exclusion file sits in a split directory (next to `heldout.ids`).
    This draw excludes through `config/production/excluded-ids.txt`.
  - Do not use these arms for validation.
- **`judge-contract-calib-0040-{off,on,deepseek}`** isolates HF-041 cleanly on 40 calibration
  documents. It stays a directional screen for that one fix.

## Design

`config/runs/fix-validation-0300-{off,on}.yaml`:

- **Arms.** ON is production slice-0100's route with all five switches on. OFF is the same route
  with all five off. The two arms differ only in those switches (`tests/test_fix_validation.py`).
  Everything else is shared: models, routes, prompts, reviewer, confidence bands, archive floors,
  the governor, HF-040, the staged overlay 9.3.1-rc.14, text `cb1e8c98` and the scorer.
- **Draw.** 300 runbook-v2 dev and calibration documents. The class mix follows slice-0100's
  gated classes: contract 57, corporate record 44, correspondence 95, insurance claim 104.
  There are no mergers, which are never gated and cost about ten times as much.
  - Seed 5302, ranked.
  - Exclusions (`config/runs/fix-validation-0300.exclude.txt`, 1,708 ids): every heldout and
    pool document, the production tuning list, r3's 100 documents and the HF-041 screen's 40.
  - Offline preflight drew the same 300 rows in both arms (dataset sha256 `9e8d214dc13b`,
    exclusion sha256 `01c53c8c13e3`): 129 dev, 171 calibration, none heldout or pool.
- **Size.** Planning values come from the 30 dev/calibration documents that r3 and shadow-0050
  share.
  - Paired discordance: 0.07 (correct archive), 0.33 (review), 0.27 (wrong archive).
  - Paired final-score difference: SD 0.10.
  - At 300 pairs (80% power, two-sided 0.05), the minimum detectable change is about 0.09 for a
    rate at 0.30 discordance and about 0.02 in mean score over the scorable documents.
  - Per-class results are descriptive only; their minimum detectable change is two to three
    times larger.
- **Cost.** These are list prices from `config/api_prices.yaml` (checked 2026-11-25), not
  measured charges.
  - r3 and shadow-0050 spent $0.0010–0.0013 per correspondence document, $0.0012–0.0015 per
    insurance claim, $0.0041–0.0058 per contract and $0.0053–0.0115 per corporate record.
  - At this mix that is about $0.7–1.1 per arm, before HF-041's longer judge prompts.
  - The cap is `job.api_cost_cap_usd` 3.5 per arm, so at most $7 for the pair. The wall limit
    is `max_wall_seconds` 10800.
  - 300 documents is well under 1,000, so the readout reports measured spend and makes no claim
    about cost direction.

## Metrics

Primary metrics are paired per document over the gated classes, using the gate's own outcome for
each document:

1. `correct_archive`: archived at or above the 0.90 quality bar, over all documents.
2. `review`: parked for review, over all documents.
3. `wrong_archive`: archived below the bar or as the wrong class, over all documents. The gate's
   ratio (wrong archives over scorable archives, Wilson bound) is reported beside it, but not
   tested, because its denominator differs between arms.
4. `mean_score`: the final prediction's score on documents with at least 2 labels in both arms,
   archived or not. A crash scores 0.

Secondary metrics are descriptive and carry no decision weight:

- Judge catches, disturbs, passes and confirms per arm. This compares the first verdict with the
  judged attempt's score against 0.90 (`judge_policy.records_from_arm`), and is never pooled
  across arms.
- Per-class rates.
- The SHF-024-masked verdict.
- Measured spend and calls.
- Gate pass or fail. Both arms are expected to fail the 0.05 review and 0.02 wrong-archive bars.

## Test and decision rule

- **Tests.** The three rates use an exact McNemar test. The score uses a two-sided sign-flip
  permutation test (10,000 permutations, seed 0). Holm adjusts across the four primary metrics,
  at alpha 0.05.
- **Verdict** (`fix_validation.verdict`):
  - `improves`: at least one primary metric is significant in its better direction (correct up,
    review down, wrong down, score up) and none is significant in its worse direction.
  - `regresses`: at least one is significantly worse and none significantly better.
  - `mixed`: both.
  - `no_measurable_change`: none significant. Report the minimum detectable changes above.
- **Actions.**
  - `improves`: keep the defaults.
  - `regresses` or `mixed`: open attribution with the HF-041 screen and a dev/calibration
    rebuild of the HF-038/039 pair before changing any default.
  - `no_measurable_change`: keep the fixes as correctness fixes, and claim no live improvement.
- **What the pair cannot do.** It tests the bundle and does not attribute an effect to a single
  fix.
- **Out of scope.** No routing threshold, `confidence.by_class` value or `config/production/bars.yaml`
  bar changes on this evidence. The acceptance-rule calibration and the label-repair work own
  those.

## Commands

Owner only, from one commit, the two arms back to back:

```bash
sandbox run preflight --config config/runs/fix-validation-0300-off.yaml
sandbox run preflight --config config/runs/fix-validation-0300-on.yaml
sandbox run start --config config/runs/fix-validation-0300-off.yaml --initials <XX>
sandbox run start --config config/runs/fix-validation-0300-on.yaml --initials <XX>
```

Readout, offline:

```bash
sandbox run gate --run-id fix-validation-0300-off
sandbox run gate --run-id fix-validation-0300-on
python scripts/fix_validation_readout.py --out data/runtime/replays/fix-validation-0300.readout.json
sandbox run routing --run-id fix-validation-0300-off
sandbox run routing --run-id fix-validation-0300-on
python scripts/judge_policy.py --run fix-validation-0300-off
python scripts/judge_policy.py --run fix-validation-0300-on
python scripts/ladder_pair_report.py fix-validation-0300-off fix-validation-0300-on
```

The readout refuses arms that differ in dataset bytes, text revision, overlay, exclusion list or
scoring hotfixes, or that hold a document outside dev/calibration.

Readout provenance guard (2026-11-30): missing dataset, revision, overlay, exclusion or scoring
identity is a refusal, even when both arms omit it. The stored dataset bytes must match their
lock and the checkpoint must be final (`done` or `failed`). Empty or unequal gated populations
are refused. `tests/test_fix_validation.py` covers missing identity, changed bytes and unfinished
checkpoints; these are critical-regression rows 1, 2, 6 and 9. Failed rows remain in the paired
denominator, and these offline checks do not establish a new live result.
