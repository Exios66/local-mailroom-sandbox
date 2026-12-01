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
