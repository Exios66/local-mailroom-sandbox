# Acceptance-rule calibration from recorded runs (approach A)

**Status.** Approved by the owner 2026-11-30, with the bounded trade below. Implemented
(`scripts/acceptance_calibration.py`); the first run on 20 recorded runs recommends no class change
([report](../../../reports/acceptance-calibration/README.md)).

**Goal.** More documents properly archived on the OpenRouter production route. The rules are calibrated
from runs already collected, and adopted only through routing settings the pipeline already has.

## Intent

The owner's priorities, in order:

1. **Avoid unnecessary human review.** Never park a document whose read is good enough to archive.
2. **Avoid wrong archives.** This is a close second.
3. A document whose every read is bad may still go to review.

The methods should be corrected from the failures the earlier experiments recorded. The owner also
requires that the change fit the current pipeline without disrupting it. Further calibration runs are
acceptable later, but this work starts from data already collected.

## What failed, from the recorded runs

From r3 (`production-slice-0100-r3`), scored offline against the rc.14 labels:

- Only 26% of documents ended in an archive that meets the bar, and 56% of archives missed it.
- **Repairs damaged good reads.** Of 45 retried documents, 13 improved and 16 got worse, and 11
  documents whose first read already met the bar did not end in a qualifying archive.
- **The judge's verdicts were unreliable.** It gave 11 of 27 first "complete" verdicts to reads below
  the bar. Its partial verdicts on good reads triggered re-reads that scored lower:
  `judge-vs-gate-shadow-0050` shows 6 of 12 re-reads lower and 2 higher. HF-041 (#510) now gives the
  judge the field definitions, but that is not yet measured.
- **Self-reported confidence separates poorly.** That is why the per-class archive floors exist (HF-035).

## Goals

- A per-class recommendation for the **routing settings that already exist**. For each one: what it
  would have done on the recorded documents, with intervals.
- An offline replay that counts, per class:
  - reviews avoided (`unnecessary review`: a document parked or reviewed although a recorded attempt
    the rule would have archived meets the bar);
  - wrong archives added or removed;
  - qualifying archives gained;
  - documents the replay cannot judge.
- A single production-config PR the owner can approve or reject, measured live by the next paid run
  the owner starts.

## Non-goals

- **Changing the 0.90 quality bar.** That bar defines a correct archive. Moving it changes the
  measurement, not the outcomes. A per-class bar, if wanted, is a separate gate-set decision.
- New routing code, vendor changes or new hotfixes in this phase.
- Model, prompt or provider changes.
- Paid or live runs started by an agent.

## Anti-goals (a failure even if the numbers look better)

- A rule fitted or checked on heldout or pool documents.
- A rule that only looks better because a document's path changed in a way the replay could not see.
  Those documents are counted apart and never assumed correct.
- Any change to an existing run lock, or a resumed run that silently picks up new settings.
- Any statement about cost direction before a billed comparison of at least 1,000 documents.

## Fit with the current pipeline (no disruption)

**Phase 1 changes nothing.** It reads finished runs and writes a report. No setting, lock or route
moves.

**Adoption uses only existing settings.** It touches per-class `confidence.by_class.<class>` keys that
preflight already validates and the run lock already records:

- `high`, `low`;
- `judge_band_high` with `judge_above_band`;
- `archive_min_extraction_confidence` (HF-035);
- `keep_best_attempt`;
- `retry_max`, `arbiter_retry_max` and `judge_max_passes`;
- `judge_complete_archives`, `arbiter_accept_archives` and `caveat_acceptance_parks`.

No new code path runs in the graph. A class that gets no recommendation keeps today's values.

**Locks protect running work.** These keys are in the spec hash. Every slice needs a fresh preflight
before its next start, and a lock from before the change refuses to resume (Critical regressions row
9). Historical runs and their reports are untouched.

**Rollback** is reverting the config values in one commit.

**The production PR has its own checks:**

- `tests/test_production_slices.py`;
- the `test_judge_patches_pair` parity tests, for the paired rc.14 arms that copy slice-0100;
- `tests/test_autoresearch_estimate.py`, the documented-differences test;
- an offline `sandbox run preflight` of every production slice;
- the PR template's Critical regressions section.

## Data

**Finished `task: pipeline` runs** in the local run store. About 1,000 document-runs from 20 runs, all
on `qwen/qwen3.7-flash` through OpenRouter. They include `production-slice-0100`, `-r2` and `-r3`,
`judge-vs-gate-shadow-0050`, the `live-smoke-rc11-*` and `rc13` runs, and the `ab-pipeline-*` runs.

**Rules for the data:**

- **Dev and calibration documents only.** Heldout and pool documents are dropped on load; the
  `judge_policy` loader already refuses heldout.
- **One record per document per configuration.** A document seen in several runs with the same routing
  configuration counts once; `judge_policy` already deduplicates. Runs with different judge models or
  efforts are never pooled.
- **Each recorded attempt is scored** with the gate scorer against each run's recorded dataset labels, so
  every attempt in a document's history has a quality, not only the final one.
- **Correspondence on header-stripped text** (`dataset.revision` other than `cb1e8c98`) is reported but
  not used to fit a correspondence rule. Header fields there are `header_unseen`. Correspondence's rule
  waits for header-restored reads: the paired `ab-judge-patches-rc14` run, or later production slices.
- **Judge verdicts recorded before HF-041** are marked as such. A rule that depends on the judge's
  verdict is fitted only if it also holds on the HF-041 runs, once those exist. Until then, rules that
  depend on confidence and attempt history are preferred: their signal did not change meaning.

## Method

1. **Attempt table.** One row per recorded attempt, with:
   - document id, set, class and subclass;
   - run id, routing configuration digest, prompt versions and text revision;
   - attempt number, extraction confidence, judge verdict, and the final route and cause;
   - the attempt's score and labelled-field count.

   The table builds on `job/attempt_replay.py`, `job/routing_audit.py` and `job/judge_policy.py`
   rather than new readers.
2. **Candidate rules,** each expressed only in the settings listed above. Examples:
   - a per-class archive threshold on first-read confidence;
   - keep the best attempt instead of the last;
   - cap repairs where they hurt on the record;
   - skip the judge above a band where it only disturbs good reads.
3. **Replay.** Apply each candidate to each document's recorded history, in recorded order.
   - If the rule archives at an attempt that was recorded, its quality is known.
   - If the rule would take a step that was never recorded (a retry that did not happen, or a judge
     call that was skipped), the document is `unverifiable` and reported apart.
4. **Choose per class, paired against today's settings on the same documents.**
   - Each document moves one of four ways: review to correct archive (a review avoided), review to wrong
     archive, wrong archive to review, or wrong to correct archive.
   - A candidate qualifies for a class only if, on these documents, it passes all three tests:
     - it removes unnecessary reviews;
     - each wrong archive it adds is paid for by at least two unnecessary reviews it avoids (the bounded
       trade);
     - the class's wrong-archive rate (wrong archives over all archives) does not rise.
   - The rate test holds the line on wrong archives even when the trade is used: archiving more good
     reads lowers the rate, while archiving bad ones raises it.
   - Candidates that move wrong archives back to a repair or to review are scored the same way, so a
     rule may also tighten a class.
   - Among qualifying candidates, pick the one with the most qualifying archives. Prefer the one that
     changes the fewest settings, and keep today's values when none qualifies.
   - The report gives the net counts with paired intervals. It also gives the absolute wrong-archive and
     review rates with Wilson bounds, against the slice gate's 2% and 5%.
   - About 100 to 200 recorded documents per class cannot show a wrong-archive rate under 2%: 0 of 100
     still has an upper bound of about 3.7%. That is why the decision is paired and relative to today,
     not an absolute ceiling.
5. **Check out of sample.**
   - Fit on dev and check on calibration, or the reverse.
   - Report both numbers.
   - A recommendation stands only if the check set agrees in direction, within its interval.
6. **Report.** A markdown report and a JSON digest under `reports/`. They give per-class before and
   after counts with intervals, the unverifiable share, the recommended YAML snippet, and what would
   change it.

## Decided

- **Approach A** (owner, 2026-11-30): calibrate from collected data first; more calibration runs later
  if needed.
- **Priorities** (owner): unnecessary reviews first, wrong archives a close second.
- **Fit** (owner): no disruption to the OpenRouter production routes.
- **Bounded trade** (owner, 2026-11-30): some room to trade is allowed, but both edges must harden, with
  far fewer reviews and fewer wrong archives. Each added wrong archive must be paid for by at least two
  avoided unnecessary reviews, and no class's wrong-archive rate may rise (method step 4).

## Proposed, for the owner to confirm

- **One record per document per class.** When a document appears in runs with different routing
  configurations, its most recent run is the one fitted. The others are reported only as a sensitivity
  check, so one document never counts twice.
- **Merger agreements** stay reported and ungated, as in the slice gate.
- **The calibration PR and the production-config PR are separate,** so the evidence can be reviewed
  before any setting moves.

## Left to the builder

The module and script names (a sibling of `scripts/judge_policy.py` is the expected shape), the table
format, the candidate grid, and the report layout. The report must follow the repository's figure and
report rules (`experiment-figures`) and commit no machine paths.

## Merge-review corrections (2026-11-30)

The quality bar is propagated through both fit/check directions. Report columns and intervals use
one paired population. Numeric zero confidence outranks missing confidence. A quality-labelled
review is counted as potentially avoidable only when the reached extraction also meets the low
band, archive floor and structural guards; a judge disposition remains a separate condition.
New archive floors are explored only with an existing calibrated model binding, which is included
in emitted YAML. Legacy routing uses legacy defaults rather than today's overlay. Missing dataset
digests and refused locked activation fail closed; subclass field lists affect scoring too.
Judge prompt selection joins model/effort in the pooling identity.

The committed numerical report is historical and unverified after these fixes. Its original
measurement date and dataset/label provenance cannot be recovered without the source runs, which
are absent here. It must be regenerated before this PR is accepted or any recommendation adopted.
New outputs record UTC generation time and each run's dataset/overlay provenance. Critical rows
1–3, 6, 9, 11 and 12 apply; the focused acceptance tests cover these corrections. CP-03/04/08/14
remain applicable. No live or human acceptance gate is closed by these offline patches.
