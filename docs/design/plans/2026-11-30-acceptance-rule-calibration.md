# Acceptance-rule calibration Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or
> superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** An offline report that replays existing per-class routing settings on recorded runs. It
recommends, per class, the settings that avoid the most unnecessary reviews without adding wrong
archives beyond the bounded trade.

**Architecture:** Three focused modules under `src/mailroom_sandbox/job/`:

- an attempt table that reads finished runs, reusing `judge_policy`'s loaders;
- a replay that walks each document's recorded attempts under a candidate policy;
- a chooser that pairs every candidate with today's settings, applies the three qualification tests,
  and cross-checks dev against calibration.

A script writes a markdown report and a JSON digest. No model call, and no setting or lock changes.

**Tech Stack:** Python 3.11, pytest, the gate scorer `pair_report._score`, `rescore.locate`,
`judge_policy._assignments` / `judge_identity`, `routing_audit.effective_thresholds` / `thresholds_for`,
`gold_audit.clopper_pearson_interval`, `sand42_cards.wilson`.

**Spec:** `docs/design/specs/2026-11-30-acceptance-rule-calibration-design.md` (approved 2026-11-30).

## Global Constraints

- Quality bar `0.90` (`judge_policy.QUALITY_BAR`). It is never a parameter the chooser tunes.
- Sets `("dev", "calibration")` only. Heldout and pool documents are dropped on load and counted in
  `skipped`.
- Runs with different judge models or judge reasoning efforts are never pooled: raise `AcceptanceError`.
- Bounded trade: `reviews_avoided >= 2 * wrong_archives_added`, and the class's wrong-archive rate must
  not rise.
- Slice-gate references for the absolute rates: wrong archives `0.02`, reviews `0.05`, with Wilson 95%
  bounds.
- Correspondence attempts on a `dataset.revision` other than `cb1e8c98` are reported but never fitted.
- Attempts judged before HF-041 (`judge_identity(lock)["field_contract"]` false) are flagged
  `pre_hf041`. Candidates that change judge settings are marked `judge_dependent` in the report.
- No machine paths in any output: run paths go through `paths.logical_path`.
- Do not edit `vendor/`, routing code, `config/production/bars.yaml` or `job/gate.py`.
- Tests are focused only: `.venv/bin/python -m pytest -q <file> -n 0 --no-cov`.

## Review Focus

1. **A document seen in several runs with different routing.** Expected: exactly one record is fitted
   (the lock with the latest `created_at`); the others appear only in `sensitivity`. Test in Task 1.
2. **A candidate that needs a step the run never recorded** (a retry beyond the recorded history, or a
   judge verdict on an attempt that was never judged). Expected: the document is `unverifiable`, is
   never counted as correct, and its share is reported. Test in Task 2.
3. **The recorded policy does not reproduce its recorded route.** This happens where the simplified routing
   model is wrong. Expected: the document is `unverifiable` with reason `model_mismatch` for every
   candidate, and the mismatch rate per class is reported. Test in Task 2.
4. **A class with no document in the check set,** or fewer than 10. Expected: the recommendation is
   `inconclusive`, today's values are kept, and nothing raises. Test in Task 4.
5. **An attempt with no confidence or no extraction** (a failed read). Expected: under any policy, the
   replay routes it to retry or review, never to archive. Test in Task 2.

---

### Task 1: Attempt table

**Files:**

- Create: `src/mailroom_sandbox/job/acceptance_table.py`
- Test: `tests/test_acceptance_table.py`

**Interfaces:**

- Produces:
  - `class AcceptanceError(RuntimeError)`.
  - `routing_digest(confidence_block: Mapping, doc_class: str) -> str`: the first 12 hex characters of
    the sha256 of `json.dumps(thresholds_for(block, cls), sort_keys=True)`.
  - `rows_from_arm(arm, sets_by_id, *, run_id, routing, text_revision, pre_hf041, sets=DEFAULT_SETS) -> tuple[list[dict], Counter]`.
    It returns one dict per document. Each dict has these keys:
    - `id`, `class`, `subclass`, `set`, `run_id`, `routing_digest`, `prompts` (the lock's prompt versions), `text_revision`, `pre_hf041`;
    - `final_route` (`"archived"` or `"review"`, from `pred["stage"]`), `final_cause`;
    - `attempts`: a list in recorded order of
      `{"attempt_no", "confidence", "verdict", "quality", "labelled_fields", "has_extraction"}`.

    `quality` is
    `_score(without_fields(row, TEMPLATED_FIELDS[cls]), {**pred, "extracted_data": attempt_extracted})`.
    It is `None` when the attempt is unscorable.
  - `collect(run, *, runs_root=None, assignments=None, sets=DEFAULT_SETS, activate=True) -> dict` with
    keys `run_id`, `created_at`, `judge`, `confidence`, `rows` and `skipped`. It follows the shape of
    `judge_policy._collect`: locate, finished-lock and finished-state checks, `_verify_dataset`, and
    activation in a spawned child process.
  - `pool(runs: Sequence[dict]) -> dict` with keys `documents` (one row per `(id, class)`, from the run
    with the latest `created_at`), `sensitivity` (the dropped rows) and `judge`. It raises
    `AcceptanceError` on mixed judge models or efforts.

- [ ] **Step 1: Write the failing tests.**
  - `test_rows_keep_every_recorded_attempt_in_order`: a fake arm with a 3-attempt history gives
    `[a["attempt_no"] for a in row["attempts"]] == [1, 2, 3]`, and each attempt has a float `quality`.
  - `test_heldout_and_pool_are_dropped`: `skipped == {"set:heldout": 1, "set:pool": 1}`.
  - `test_pool_keeps_the_latest_run_per_document`: two runs with `created_at` `2026-11-20` and
    `2026-11-28` give `documents[0]["run_id"]` equal to the later run's id and `len(sensitivity) == 1`.
  - `test_pool_refuses_mixed_judge_models`: `pytest.raises(AcceptanceError)`.
  - `test_routing_digest_is_per_class`: different `by_class.contract.high` values give different
    digests for `contract`, and the same digest for `insurance`.

  For the fake arms, monkeypatch `pair_report._score` to return a stored `"q"` from the extraction,
  as `tests/test_judge_policy.py` does.
- [ ] **Step 2: Run the tests and confirm they fail.**
  Run: `.venv/bin/python -m pytest -q tests/test_acceptance_table.py -n 0 --no-cov`.
  Expected: `ModuleNotFoundError: mailroom_sandbox.job.acceptance_table`.
- [ ] **Step 3: Implement** the interfaces above. Reuse `judge_policy._assignments`, `judge_identity`
  and `FINISHED_STATES`, plus `attempt_replay._verify_dataset` and `pair_report.load_arm`. Do not
  copy them.
- [ ] **Step 4: Run the tests and confirm they pass.** Same command. Expected: all pass.
- [ ] **Step 5: Commit.** `feat(calibration): attempt table for acceptance-rule replay`.

### Task 2: Policy and replay

**Files:**

- Create: `src/mailroom_sandbox/job/acceptance_replay.py`
- Test: `tests/test_acceptance_replay.py`

**Interfaces:**

- Consumes: the document rows from Task 1.
- Produces:
  - `@dataclass(frozen=True) class Policy` with these fields:
    - `high: float`, `low: float`;
    - `archive_floor: float | None` (`archive_min_extraction_confidence`);
    - `judge_band_high: float | None`, `judge_above_band: bool`;
    - `keep_best_attempt: bool`, `retry_max: int`.

    Methods:
    - `Policy.from_thresholds(block: Mapping) -> Policy`, reading `routing_audit.thresholds_for` output;
    - `knobs(self, today: Policy) -> dict[str, Any]`: only the fields that differ, under their YAML key
      names.
  - `replay_document(doc: Mapping, policy: Policy, *, bar: float = QUALITY_BAR) -> dict` with keys:
    - `route`: `"archived"`, `"review"` or `"unverifiable"`;
    - `attempt_no`, `quality`;
    - `correct`: `quality >= bar` when archived, else `None`;
    - `reason`;
    - `needless_review`: true when routed to review although some recorded attempt that this policy
      would have archived meets the bar.
  - `replay_all(docs, policy, *, today: Policy) -> list[dict]`. It replays the document's recorded policy first. Any document
    whose recorded-policy route differs from `final_route` gets `route="unverifiable"` and
    `reason="model_mismatch"` for every policy.

  The routing model, applied per attempt in recorded order, with `retries` counting re-reads so far:

  ```text
  no confidence or no extraction      -> retry if retries < retry_max else review
  confidence < low                    -> retry if retries < retry_max else review
  judged = not (judge_band_high is not None and not judge_above_band and confidence >= judge_band_high)
  judged and verdict is None          -> unverifiable ("unjudged_step")
  judged and verdict != "complete"    -> retry if retries < retry_max else review
  not judged and confidence < high    -> retry if retries < retry_max else review
  archive_floor and confidence < floor -> retry if retries < retry_max else review
  otherwise                           -> archive; the archived quality is the best-quality-by-confidence
                                         attempt so far when keep_best_attempt, else this attempt's
  retry with no later recorded attempt -> unverifiable ("unrecorded_retry")
  ```

  The model is checked against the vendored router (HF-007 `judge_gate`, HF-035 `after_extraction`,
  and `_attempt_selection` for `keep_best_attempt`). The `model_mismatch` rule is the safety net where
  it is not exact.

- [ ] **Step 1: Write the failing tests,** each built from a hand-written document:
  - `test_today_reproduces_the_recorded_archive`;
  - `test_a_mismatch_with_the_record_is_unverifiable_for_every_policy`;
  - `test_skipping_the_judge_above_the_band_archives_the_first_good_read`: the first attempt has
    confidence 0.98, verdict `partial` and quality 0.95, and the recorded path ends in review. With the
    policy `judge_above_band=False, judge_band_high=0.97`, the result is
    `route == "archived"`, `attempt_no == 1` and `correct is True`.
  - `test_a_retry_the_run_never_made_is_unverifiable`: `retry_max` is raised from 1 to 2 on a document
    whose last recorded attempt was flagged.
  - `test_keep_best_archives_the_better_earlier_read`: attempts have qualities 0.95 and then 0.70, with
    confidences 0.96 and 0.93.
  - `test_a_failed_read_never_archives`: an attempt with `confidence=None` under
    `Policy(high=0.0, low=0.0, ...)` never gives `"archived"`.
  - `test_needless_review_is_flagged`.
  - `test_knobs_lists_only_changed_settings`:
    `today.knobs(today) == {}` and `replace(today, retry_max=0).knobs(today) == {"retry_max": 0}`.
- [ ] **Step 2: Run the tests and confirm they fail.**
  `.venv/bin/python -m pytest -q tests/test_acceptance_replay.py -n 0 --no-cov`.
- [ ] **Step 3: Implement** `Policy`, `replay_document` and `replay_all` as specified.
- [ ] **Step 4: Run the tests and confirm they pass.**
- [ ] **Step 5: Commit.** `feat(calibration): replay recorded attempts under a candidate policy`.

### Task 3: Candidates and the per-class choice

**Files:**

- Create: `src/mailroom_sandbox/job/acceptance_choose.py`
- Test: `tests/test_acceptance_choose.py`

**Interfaces:**

- Consumes: `Policy`, `replay_all` and `replay_document` from Task 2.
- Produces:
  - `candidate_grid(today: Policy, docs: Sequence[Mapping]) -> list[Policy]`. It changes one or two
    fields at a time:
    - `high` and `archive_floor` over the distinct recorded first-attempt confidences in `[0.50, 1.00]`;
    - `judge_band_high` over the same values, with `judge_above_band=False`;
    - `keep_best_attempt` set to the opposite of today;
    - `retry_max` in `range(0, today.retry_max)`; increases are never replayable.

    It never returns `today`, and it never returns duplicates.
  - `paired(today_out: list, cand_out: list) -> dict` with these counts:
    - `review_to_correct`, `review_to_wrong`, `wrong_to_review`, `wrong_to_correct`;
    - `correct_to_wrong`, `correct_to_review`;
    - `unverifiable`, `needless_reviews_today`, `needless_reviews_candidate`;
    - `archives`, `wrong_archives`, for both sides.

    Documents unverifiable on either side are excluded from every count except `unverifiable`.
  - `qualifies(p: dict) -> tuple[bool, list[str]]`. It returns true only if all three tests hold:
    1. `needless_reviews_candidate < needless_reviews_today`;
    2. `reviews_avoided >= 2 * wrong_added`, where
       `reviews_avoided = review_to_correct` and `wrong_added = review_to_wrong + correct_to_wrong`;
    3. `wrong_archives_candidate / archives_candidate <= wrong_archives_today / archives_today`, with
       `0/0` treated as 0.

    The reasons list names each test that failed.
  - `choose_class(docs, today: Policy) -> dict` with keys:
    - `recommendation`: `"change"` or `"keep"`;
    - `policy`, `knobs`, `paired`;
    - `intervals`: Clopper-Pearson for the discordant shares, plus Wilson for the absolute review and
      wrong-archive rates on both sides, against `0.05` and `0.02`;
    - `unverifiable_share`, `mismatch_share`.

    Among qualifying candidates it picks the one with the most correct archives. Ties go to fewer
    knobs, then fewer wrong archives. With no qualifying candidate, the recommendation is `"keep"`.

- [ ] **Step 1: Write the failing tests:**
  - `test_the_bounded_trade_allows_two_avoided_reviews_per_added_wrong_archive`: these counts make
    test 2 pass with 4 avoided reviews and 2 wrong archives added, and fail with 3 and 2.
  - `test_a_rising_wrong_archive_rate_disqualifies`;
  - `test_a_candidate_that_avoids_no_review_does_not_qualify`;
  - `test_ties_go_to_the_fewest_changed_settings`;
  - `test_no_qualifying_candidate_keeps_today`: `choose_class(...)["knobs"] == {}`;
  - `test_the_grid_never_raises_retry_max_or_repeats_today`.
- [ ] **Step 2: Run the tests and confirm they fail.**
  `.venv/bin/python -m pytest -q tests/test_acceptance_choose.py -n 0 --no-cov`.
- [ ] **Step 3: Implement** as specified.
- [ ] **Step 4: Run the tests and confirm they pass.**
- [ ] **Step 5: Commit.** `feat(calibration): paired per-class choice under the bounded trade`.

### Task 4: Out-of-sample check and fit exclusions

**Files:**

- Modify: `src/mailroom_sandbox/job/acceptance_choose.py`
- Test: `tests/test_acceptance_choose.py`

**Interfaces:**

- Produces `calibrate(docs, today_by_class: Mapping[str, Policy], *, min_check: int = 10) -> dict[str, dict]`.
  For each class it runs two directions: `choose_class` on dev and `paired` on calibration, then the
  reverse.
  - The recommendation `"change"` stands only if both directions recommend a change and, on each check
    set, `needless_reviews_candidate <= needless_reviews_today` and the wrong-archive rate does not rise.
  - Otherwise it reports `"withdrawn"` with the failing direction, or `"inconclusive"` when a check set
    has fewer than `min_check` documents.
  - It also reports `excluded`, with counts for `header_unseen` (correspondence on a revision other than
    `cb1e8c98`, dropped before fitting) and `pre_hf041`. Every pick that changes `judge_band_high` or
    `judge_above_band` is flagged `judge_dependent: true`.

- [ ] **Step 1: Write the failing tests:**
  - `test_a_rule_that_reverses_on_the_check_set_is_withdrawn`;
  - `test_a_thin_check_set_is_inconclusive`;
  - `test_header_stripped_correspondence_is_never_fitted`: correspondence documents on revision
    `abc123` give `excluded["header_unseen"] == n`, and the recommendation is `"inconclusive"` or
    `"keep"`;
  - `test_judge_band_picks_are_flagged_judge_dependent`.
- [ ] **Step 2: Run the tests and confirm they fail.**
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run the tests and confirm they pass.**
- [ ] **Step 5: Commit.** `feat(calibration): dev/calibration cross-check and fit exclusions`.

### Task 5: Script, report and digest

**Files:**

- Create: `scripts/acceptance_calibration.py`
- Modify: `src/mailroom_sandbox/job/acceptance_choose.py` (add `report_markdown`)
- Test: `tests/test_acceptance_choose.py`

**Interfaces:**

- Produces:
  - `report_markdown(result: Mapping) -> str`. Per class it gives:
    - a before/after table: correct archives, wrong archives, reviews and needless reviews, with
      intervals;
    - the unverifiable and mismatch shares;
    - the recommendation and why;
    - a combined YAML snippet under `confidence.by_class`, labelled "evidence, not a setting";
    - a "what would change it" line per class: the discordant counts that decided it.
  - The script's command line is
    `scripts/acceptance_calibration.py --run <id> [--run <id> ...] [--runs-root <dir>] [--out-dir reports/acceptance-calibration]`.
    It writes `acceptance_calibration.json` and `README.md` in the output directory and prints the
    digest.

- [ ] **Step 1: Write the failing tests:**
  - `test_report_has_no_machine_paths`: run `report_markdown` on a result whose run paths are under a
    temporary directory, and assert that neither `"/Users"` nor `"/private/tmp"` nor `tmp_path` appears
    in the output;
  - `test_report_snippet_lists_only_changed_classes`.
- [ ] **Step 2: Run the tests and confirm they fail.** Then **implement.** Then **run the tests and
  confirm they pass.**
- [ ] **Step 3: Run the lint gate.** `uvx ruff check src tests scripts` is clean.
- [ ] **Step 4: Commit.** `feat(calibration): acceptance-calibration script and report`.

### Task 6: Run on the recorded runs, document and open the PR

**Files:**

- Create: `reports/acceptance-calibration/README.md` and `reports/acceptance-calibration/acceptance_calibration.json`
  (both generated)
- Modify: `docs/README.md` (index the report), `CHANGELOG.md`, and the design doc's status line

- [ ] **Step 1: Run the script on every finished `task: pipeline` run with at least 20 items in the main
  checkout's run store.** This is offline, with no model call. Check free disk space first; the run
  writes only the two report files. Expected: a digest with one row per class.
- [ ] **Step 2: Read the digest against the design's anti-goals.**
  - No heldout or pool documents are in the counts.
  - The mismatch share is reported per class. If it is above 20% for a class, that class's
    recommendation must say so.
  - Every `judge_dependent` pick is marked as waiting on HF-041 evidence. That evidence comes from the
    validation thread's paired rc.14 run.
- [ ] **Step 3: Run the gates.**
  - `tests/test_portable_paths.py` and the three new test files;
  - `uvx ruff check src tests scripts`;
  - `npx --yes markdownlint-cli2@0.18.1 "docs/**/*.md" "reports/acceptance-calibration/*.md" CHANGELOG.md`.

  All must pass.
- [ ] **Step 4: Commit, push the branch, and open the calibration PR.** Use the template, with
  Critical regressions filled in: this PR moves no setting. The production-config PR is separate and
  follows only once the owner approves the evidence.
