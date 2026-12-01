# rc.17 dev25 comparison v3: the specialist-reasoning fix arms

Exploratory dev evidence (25 documents, overlay `9.3.1-rc.17`); machine-readable readout
[comparison-v3.json](comparison-v3.json). It compares three single-change arms stacked on
`jev-qwen-noretry-sr` (no-retry plus low reasoning on the four gated specialists) with that base, following
[comparison-v2](comparison-v2.md):

- `-sr-js`: HF-055 archives a first-pass `partial` verdict scoring 0.8 or more when the extraction clears
  the 0.96 floor.
- `-sr-rv`: the reviewer routes on agreement with the sorter instead of its doc-type probability (cutoff 0.6).
- `-sr-iv7`: the insurance-claims specialist prompt v7 (FNOL `supporting_documents` as the bundle's parts).
  v7 was written from dev documents, so this arm is in-sample.

| Arm | Archived | Correct (>= 0.9) | Wrong | Review | Calls | Provider cost |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| `jev-qwen-noretry-sr` (base) | 8 | 8 | 0 | 17 | 122 | $0.081 |
| `-sr-js` | 9 | 6 | 3 | 16 | 130 | $0.081 |
| `-sr-rv` | 9 | 7 | 2 | 16 | 117 | $0.078 |
| `-sr-iv7` | 9 | 8 | 1 | 16 | 123 | $0.104 |

No arm improves on the base: each moves one document out of review and archives at least one wrong
extraction.

## Wrong archives

1. **`-sr-js`, HF-055 at 0.8.** Two insurance claims archived below target (`DOC-…7bae80` 0.895,
   `DOC-…6e6922` 0.845) on a `partial` first pass. The routing replay predicted 18 of 18 good at 0.8; on
   this run the bar admitted two misses. Do not promote HF-055 at 0.8.
2. **`-sr-rv`, reviewer cutoff 0.6.** A corporate record at 0.75 (`DOC-…be1937`) archived once the
   reviewer's doc-type probability stopped gating it.
3. **Every new arm, `DOC-a4a29801ed53a8b1` (correspondence, 0.833).** The only wrong field is
   `communication_type`: gold `press_release`, predicted `notice` in the base (parked for review) and `email`
   in `-sr-iv7` (archived). The gold value follows the corpus marker precedence, which the owner has ruled
   is not the correspondence taxonomy; the content-type label repair re-scores this document.

## Re-scored on the repaired correspondence labels

An offline re-score (`sandbox rescore`, stored answers, no model call) against the 94 dev correspondence
corrections of round `v93-20261201-correspondence-content-type` (content, not carrier) changes three
documents in every arm and no route:

| Arm | Archived | Wrong | Parked but scoring >= 0.9 |
| --- | ---: | ---: | ---: |
| `jev-qwen-noretry-sr` (base) | 8 | 0 | 6 |
| `-sr-js` | 9 | 2 (both insurance) | 3 |
| `-sr-rv` | 9 | 2 | 5 |
| `-sr-iv7` | 9 | 1 | 4 |

- `DOC-a4a29801ed53a8b1` is a notice by content. The base and `-sr-js` typed it `notice` and now score
  1.0; `-sr-rv` and `-sr-iv7` typed it `email` and stay at 0.833. The wrong archive in `-sr-iv7` is a real
  correspondence miss, not a label artifact.
- `DOC-d17434cee675cf41` moves 0.8 to 1.0 and `DOC-a27cfb1f32664541` 0.5 to 0.64 in every arm.
- In the base, 6 of the 17 parked documents score at or above 0.9: the review rate is driven by the
  judge parking good extractions, not by the routing levers these arms changed.

## What is applied

- **No verification retry, every class:** the production slices run one judge pass and no arbiter
  retry, mergers included, since a `by_class` entry overrides the global keys (PR #552).
- **HF-055 at 0.8 and reviewer agreement routing at 0.6 stay out of production:** a test fails a slice
  that sets `judge_archive_min_score` or a reviewer `gate_signal` (PR #552).
- **Correspondence truth by content:** the 94 corrections (SHF-013), and an opt-in sorter catalog and
  reviewer question set that apply the same rule (HF-057, question set 3.3.0), measured on the 201 dev
  correspondence documents before any promotion.
- **Insurance prompt v7:** no promotion from this in-sample arm. Its confirmatory test is the sealed
  held-out pair `rb1-r71i-insurance-property-heldout-{v3,v7}arm` (owner start).

## Provenance exception

The three new arms were locked while non-code files were uncommitted, so their locks record `git.dirty:
true`. The preflight launch gate refuses uncommitted code paths, and each run logged `preflight_ok` at the
locked commit (`10aec17d`). The owner accepted these runs under the recorded `dirty_noncode` exception
(`archive` and `readout --accept-dirty-noncode`); `provenance_exceptions` in the JSON and each archive
README carry it. The base arm's lock is clean.

## Reading

Each arm is one 25-document sample, and the judge's first-pass verdict is not repeatable (comparison-v2),
so a difference of one or two documents is within run-to-run variance; the base's 0 wrong archives may
be partly luck. The review rate (16 to 17 of 25) is still bounded by specialist recall and the judge, not by
these routing levers. `-sr-iv7` is the closest to neutral and its confirmatory test is the sealed held-out
v3/v7 pair.
