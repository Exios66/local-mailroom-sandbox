# Field-level review (HF-061) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** The judge names the fields it doubts. A reviewed document with a short, class-settled
flag list is recorded as a field check instead of a full review. Every run reports estimated review
hours, measured on the whole rc.17-labelled dev collection.

**Architecture:**

- HF-061 is a sandbox vendor hotfix layered on the judge's model call, the same seam HF-059 uses
  (`vendor_hotfixes._with_model_call`). With `confidence.judge_flagged_fields` on:
  - it adds a `flagged_fields` property to each verification schema, an enum of the requested
    field names;
  - it collects each reply's list;
  - a wrapper on `graph.build_graph.judge_verify_node` puts the union on the verdict update.
- Scope and minutes are computed offline from the stored item (`review_scope.py`), so they also
  apply to recorded runs as a full-review baseline.

**Tech Stack:** Python 3.11+, the vendored llm-mailroom graph (unedited), pydantic run specs,
pytest.

**Spec:** [`docs/design/specs/2026-12-01-field-level-review-design.md`](../specs/2026-12-01-field-level-review-design.md),
approved by the owner on 2026-12-01. Owner amendment: measure on **the whole best-labelled
collection of dev documents** (the 78 rc.17-labelled dev documents), not the dev50 draw, with a
paired `at-base` arm on the same documents.

## Global Constraints

- No `vendor/` edits. The hotfix is registered in `src/mailroom_sandbox/vendor_hotfixes.py` with a
  row in `docs/vendor-hotfixes.md`, as `HF-061`. The next free ID becomes `HF-062` in
  `docs/numbering-reservations.md`.
- `confidence.judge_flagged_fields` is a top-level boolean, default off, locked per run (like
  HF-059). It is invalid under `by_class`.
- `confidence.field_review_max_fields` is a non-negative integer, `K = 3` by default.
- Minutes model (`config/review_cost.yaml`), stated as an assumption:
  - full review = 3 min + `min(chars / 1500, 30)` min + 1 min per schema field;
  - field check = 1 min + 1.5 min per flagged field;
  - archive = 0 min.
  - Sensitivity at ×0.5 and ×2 of the reading and per-field constants.
- The flag list never changes a verdict, score, route or archive decision.
- No extra model call.
- No paid run without the owner's initials at `sandbox run start`.
- No machine paths in committed files.

## Review Focus

1. **The judge returns a field that was not requested, or a malformed list.** The schema enum
   prevents it on structured routes. The collector drops unknown names and non-strings, and never
   raises.
2. **Only the completeness call ran** (the accuracy call runs only after a `complete`
   completeness label). The union then is the completeness call's list. An empty union on a
   `partial` verdict means the scope is `document`, never a zero-field check.
3. **A judge parse failure or re-ask (HF-002, HF-013, HF-048).** Flags come only from the reply
   that parsed. A `judge_error` verdict has no flags and is a full review.
4. **A document that never reached the judge** (classification escalation, near-empty extraction,
   errors). It has no `judge_flagged_fields`, so its scope is `document`.
5. **A switch-off run.** The schemas and verdict update are byte-identical to today, and recorded
   runs re-score unchanged.

---

### Task 1: Spec keys and the HF-061 hotfix (flags on the verdict)

**Files:**

- Modify: `src/mailroom_sandbox/job/spec.py`: `_THRESHOLD_FLAG` and `_THRESHOLD_TOP_ONLY` gain
  `judge_flagged_fields`; `_THRESHOLD_COUNT` gains `field_review_max_fields`.
- Modify: `src/mailroom_sandbox/vendor_hotfixes.py`: new HF-061 section after HF-059, plus its
  `HOTFIXES` entry.
- Modify: `docs/vendor-hotfixes.md` (HF-061 row) and `docs/numbering-reservations.md` (HF-061
  landed, next free `HF-062`).
- Test: `tests/test_judge_flagged_fields.py`

**Interfaces:**

- Produces:
  - `FLAGGED_FIELDS_KEY = "judge_flagged_fields"`
  - `requested_judge_fields(doc_type: str) -> list[str]`: names parsed with `_JUDGE_FIELD_LINE`
    from `CompletenessJudge._field_list(doc_type)`, so HF-024 and HF-042 scoping applies.
  - `clean_flags(value: Any, allowed: Sequence[str]) -> list[str]`: requested names only, in
    order, deduplicated.
  - The state key `judge_flagged_fields: list[str]` on `judge_verify_node`'s update when the
    switch is on.
  - `judge_flagged_fields` on the attempt recorded by `attempt_history.record_verdict` (copied
    from the update).

- [ ] **Step 1: Write the failing tests** in `tests/test_judge_flagged_fields.py`:
  - `test_spec_accepts_the_switch_top_level_only`: `_check_thresholds("confidence", {"judge_flagged_fields": True, "field_review_max_fields": 3})` passes. The switch under a `by_class` entry raises `ValueError`.
  - `test_switch_off_leaves_the_schema_and_verdict_unchanged`: with the vendored judge's `_call_structured` stubbed to record `json_schema`, the schema has no `flagged_fields`, and the `judge_verify_node` update has no `judge_flagged_fields` key.
  - `test_switch_on_adds_an_enum_of_requested_fields`: the recorded schema has `flagged_fields` as a required array whose `items.enum == requested_judge_fields(doc_type)`.
  - `test_the_verdict_carries_the_union_of_both_calls`: the completeness reply flags `["term_length"]`, the label is `complete`, and the accuracy reply flags `["parties", "term_length"]`. The update's `judge_flagged_fields == ["term_length", "parties"]`.
  - `test_unknown_names_and_bad_lists_are_dropped`: `clean_flags(["parties", "made_up", 3, "parties"], ["parties"]) == ["parties"]`, and `clean_flags("parties", ["parties"]) == []`.
  - `test_a_parse_failure_has_no_flags`: the completeness reply fails to parse, so the verdict is `judge_error` or `incomplete` with `judge_flagged_fields == []`.

- [ ] **Step 2: Run** `.venv/bin/python -m pytest -q -n 0 --no-cov tests/test_judge_flagged_fields.py`.
  Expected: FAIL (`AttributeError: requested_judge_fields`).

- [ ] **Step 3: Implement.**
  - Wrap `CompletenessJudge.judge_completeness` and `judge_extraction_correctness` through
    `_with_model_call`. The `through` callback:
    - adds the property and its required entry to `kwargs["json_schema"]`;
    - appends one instruction to the system prompt: "Also return flagged_fields: every requested
      field that is missing, wrong or not supported by the source; an empty list when none. The
      list never changes your score or label.";
    - stores `clean_flags(reply.get("flagged_fields"), allowed)` in a contextvar list.
  - Wrap `graph.build_graph.judge_verify_node`. It resets the contextvar, calls the original and,
    when the switch is on and the update has a `judge_verdict` other than `skipped`, sets
    `judge_flagged_fields` to the order-preserving union, and copies it onto the last entry of the
    update's `extraction_attempt_history`.
  - Register `HF-061` with fingerprints on both judge methods and `judge_verify_node`.
  - The switch reads `routing._thresholds_for({}).get(FLAGGED_FIELDS_KEY) is True`, as
    `_judge_reasoning_first` does.

- [ ] **Step 4: Run** the step 2 command, plus `tests/test_node_thresholds.py`,
  `tests/test_judge_specialist_evidence.py` and `tests/test_docs_drift.py`. Expected: PASS, and
  `scripts/check_hotfixes.py` reports `HF-061 applied`.

- [ ] **Step 5: Commit** `feat(judge): HF-061 judge names the fields it doubts`.

### Task 2: Review scope and review minutes

**Files:**

- Create: `config/review_cost.yaml` (the constants above, with a comment saying they are an
  assumption).
- Create: `src/mailroom_sandbox/review_scope.py`
- Modify: `src/mailroom_sandbox/eval/runners.py`:
  - `REVIEW_OUTCOME_FIELDS` gains `judge_flagged_fields`;
  - `_pipeline_item` writes `review_scope` and `review_fields` on reviewed items.
- Test: `tests/test_review_scope.py`

**Interfaces:**

- Consumes: the item's `pred` (`review_causes`, `judge_verdict`, `judge_flagged_fields`,
  `doc_type`, `classification_arbiter_decision`, `error`), the document's length, and its schema
  field count.
- Produces:
  - `review_scope(pred: Mapping, *, max_fields: int = 3) -> tuple[str, list[str]]`: `("archive", [])`, `("fields", flags)` or `("document", [])`.
  - `review_minutes(scope: str, *, chars: int, schema_fields: int, flagged: int, cost: Mapping, factor: float = 1.0) -> float`.
  - `load_review_cost(path: Path | None = None) -> dict`, which includes `sha256`.
  - `CLASS_DOUBT_CAUSES: frozenset[str]` = the classification cause tokens:
    - `classification_arbiter_escalated`
    - `reviewer_low_confidence`
    - `reviewer_disagreement`
    - `reviewer_ineligible_label`
    - `sorter_low_confidence`
    - `class_conflict`

- [ ] **Step 1: Write the failing tests:**
  - `test_partial_with_one_to_k_flags_and_a_settled_class_is_a_field_check`: returns `("fields", ["parties", "term_length"])`.
  - `test_document_scope_for_incomplete_empty_or_long_lists_class_doubt_and_errors`: one case per rule:
    - an `incomplete` verdict;
    - `[]` flags;
    - four flags with K = 3;
    - `classification_arbiter_escalated` in the causes;
    - `error` set;
    - no `judge_flagged_fields` key.
  - `test_archived_documents_cost_nothing`: an archive route gives `("archive", [])` and 0 minutes.
  - `test_minutes_follow_the_yaml`: a 15,000-character document with 12 schema fields gives 3 + 10 + 12 = 25 min for a full review. Two flags give 1 + 3 = 4 min. Reading is capped at 30 min.
  - `test_sensitivity_scales_reading_and_per_field_only`: `factor=2` gives 3 + 20 + 24 = 47 for that full review.
  - `test_pipeline_item_records_scope_and_fields`: a reviewed `_pipeline_item` fixture carries `review_scope` and `review_fields`.

- [ ] **Step 2: Run** `.venv/bin/python -m pytest -q -n 0 --no-cov tests/test_review_scope.py`.
  Expected: FAIL (`ModuleNotFoundError: mailroom_sandbox.review_scope`).

- [ ] **Step 3: Implement** `review_scope.py`. A document is reviewed when the item's route is
  not an archive, using the same predicate the paired comparison uses: an archived item has
  `stage == "archived"`, any other stage is a review. Schema field count comes from
  `subclass_extraction` requested fields for the class and subclass, or the class model's
  content fields on a fallback.

- [ ] **Step 4: Run** the step 2 command, plus `tests/test_pipeline_concurrency.py` and
  `tests/test_job_runner.py`. Expected: PASS.

- [ ] **Step 5: Commit** `feat(review): field-check scope and review minutes per item`.

### Task 3: Review-hours readout and the offline baseline

**Files:**

- Create: `scripts/review_hours.py`. CLI: `review_hours.py RUN [RUN ...] [--pair BASE ARM] [--json]`.
  It reads `items.jsonl` and `doc_texts`/`dataset.jsonl`, and prints per run:
  - documents;
  - archive, full-review and field-check counts;
  - field-check miss rate (a field check where a scored field not in `review_fields` is below 0.9);
  - hours per 100 documents at ×0.5, ×1 and ×2;
  - wrong archives (wrong class, or overall extraction score below 0.9);
  - the `review_cost.yaml` sha256.

  With `--pair`, it reports the same values on the shared document set and the change.
- Test: `tests/test_review_hours.py`

**Interfaces:**

- Consumes: `review_scope`, `review_minutes`, `load_review_cost` (Task 2).
- Produces: `summarize(items: list[dict], texts: Mapping[str, int], cost: Mapping) -> dict`, with
  the keys listed above.

- [ ] **Step 1: Write the failing tests:**
  - `test_summary_counts_and_hours_on_a_fixture_run`: three items (archive, full review, field check), with hours worked by hand from the YAML.
  - `test_miss_rate_counts_an_unflagged_wrong_field`: a field check whose unflagged field scored 0.5 counts as a miss.
  - `test_a_recorded_run_without_flags_is_all_full_reviews`: the offline baseline.
  - `test_pair_reports_only_shared_documents`

- [ ] **Step 2: Run** `.venv/bin/python -m pytest -q -n 0 --no-cov tests/test_review_hours.py`. Expected: FAIL.
- [ ] **Step 3: Implement** `summarize` and the CLI.
- [ ] **Step 4: Run** the tests. Then run the offline baseline on recorded runs:
  `.venv/bin/python scripts/review_hours.py rb1-r13b-dev50-rc17-at-base rb1-r13b-devm30-rc17-af-base`.
  Expected: every review is `document` scope, and hours print without error.
- [ ] **Step 5: Commit** `feat(review): review-hours readout and offline baseline`.

### Task 4: The paired arms on the whole labelled dev collection

> **As built:** the ID lists are `config/runs/devall-rc17-labelled.ids` and
> `config/runs/devall-rc17-labelled.exclude.ids`. The arms run on the rc.18 overlay as
> `config/runs/rb1-r13b-devall-rc18-at-{base,ff,ff-fl85,ff-fl85c90}.yaml`. The paired test also allows
> the archive-floor settings of the two floor arms to differ. The file names below are the plan as
> written.

**Files:**

- Create: `config/splits/runbook-v2/dev-rc17-labelled.ids`: the 78 document IDs with rc.17 truth
  (the set the rc.17 rescore used; 12 per class for four classes and 30 mergers).
- Create: `config/splits/runbook-v2/dev-rc17-labelled.exclude.ids`: every other corpus ID, so the
  existing `exclude_ids_file` draw yields exactly the 78.
- Create: `config/runs/rb1-r13b-devall-rc17-at-base.yaml`: the current `at-base` arm with:
  - the new exclude file;
  - `limit: 78`;
  - class quotas 12/12/12/12/30;
  - all promoted toggles from the staging overlay (evidence handoff, merger 0.85, insurance
    `arbiter_high` 0.95);
  - `job.max_wall_seconds`, and `job.api_cost_cap_usd: 1.50`.
- Create: `config/runs/rb1-r13b-devall-rc17-at-ff.yaml`: the same file plus
  `confidence.judge_flagged_fields: true` and a new `run_id`.
- Test: `tests/test_judge_flagged_fields.py::test_the_ff_arm_differs_from_its_base_only_by_the_switch`, using the run-config diff pattern from `tests/test_judge_specialist_evidence.py`.

- [ ] **Step 1: Write the failing test.** The two configs differ only in `run_id`,
  `confidence.judge_flagged_fields` and `trace`, and the ID file has 78 lines.
- [ ] **Step 2: Run it.** Expected: FAIL (file not found).
- [ ] **Step 3: Write the files.** Then run `sandbox run preflight --config <each>`. Expected: the
  lock report draws exactly the 78 IDs, the staged overlay is `9.3.1-rc.17`, and the caps are
  present.
- [ ] **Step 4: Run** the test. Expected: PASS.
- [ ] **Step 5: Commit** `feat(runs): paired field-flag arms on the labelled dev collection`.
- [ ] **Step 6 (owner):** start both arms with the owner's initials. The agent never starts a paid
  run itself.

### Task 5: Readout and promotion decision

> **As built:** the readout is
> `scripts/review_hours.py --pair rb1-r13b-devall-rc18-at-base rb1-r13b-devall-rc18-at-ff`. The gate
> failed: the miss rate was 0.79 and wrong archives went from 9 to 13, so the overlay keeps
> `judge_flagged_fields: false`. Readout:
> `reports/campaigns/rb1/rb1-r13b-sorter-vs-decision/rb1-r13b-devall-rc18-review-load/README.md`.

- [ ] Run `scripts/review_hours.py --pair rb1-r13b-devall-rc17-at-base rb1-r13b-devall-rc17-at-ff`
  and the paired comparison, after both arms finish.
- [ ] Report against the pre-registered gate:
  - review hours per 100 documents down by at least 30%, holding at ×0.5 and ×2;
  - field-check miss rate at most 10%;
  - wrong archives not up;
  - the verdict shift per class reported separately.
- [ ] If the gate passes, open a small PR stacked on staging that sets
  `confidence.judge_flagged_fields: true` in `config/taxonomy.overlay.yaml`, with the evidence
  comment. Post the readout on #343 either way.
