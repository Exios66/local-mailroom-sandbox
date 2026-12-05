# Opt-in Core-Only Extraction Implementation Plan

> **Read first (2026-12-03).** This plan built the v0.4.2 checkpoint and is complete. Later work follows [ADR-0001](../../adr/0001-mailroom-dojo-is-the-source-of-truth.md) to [ADR-0003](../../adr/0003-gold-and-silver-labels-and-the-gold-gate.md), not this plan.
>
> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A pipeline run can opt in (`job.core_fields: v1`) to asking every specialist for only the core entity fields and being scored on exactly the fields each document was asked for, with a paired report against today's schema.

**Architecture:** A generator builds `config/extraction/core_fields_v1.json` from the label registry and a reviewed choice file. HF-064 extends HF-023's schema choice so every extraction path sends the core, and records the per-document requested field set on the stored result. SHF-035 scores a core row on that set only. The extraction gate asks only about requested fields, `sandbox rescore` can score any stored run on a core field set, and the pair report compares the two arms.

**Tech Stack:** Python 3.11, pydantic (run spec), PyYAML, pytest; the vendored `llm-mailroom` and `llm-dojo-scoring` are read-only.

**Spec:** [`docs/design/specs/2026-12-03-core-only-extraction-design.md`](../specs/2026-12-03-core-only-extraction-design.md)

## Global Constraints

- Never edit `vendor/**`; pipeline changes are `HF-*` in `src/mailroom_sandbox/vendor_hotfixes.py`, scoring changes `SHF-*` in `src/mailroom_sandbox/scoring_hotfixes.py`, each with its doc row in the same commit.
- IDs: this plan uses `HF-064` and `SHF-035` (the next free IDs in `docs/numbering-reservations.md`); reserve them there in Task 3 and Task 6, and move "next free" to `HF-065` / `SHF-036`.
- Do not edit `config/extraction/subclass_extraction_fields.json` (SHF-026 pins its `classes`).
- When a task changes the source of a function an `HF-*` or `SHF-*` target pins, re-pin that target's sha in the same commit and say so in the commit body.
- Full-schema runs must score exactly as before: every new behaviour is a no-op unless the row or lock carries the core marker.
- Tests: focused, `-n 0 --no-cov`, e.g. `.venv/bin/python -m pytest -q tests/test_core_fields.py -n 0 --no-cov`. Coverage floor stays 84. `ruff check src tests scripts` clean.
- No machine paths in any committed file; no paid or live command (`sandbox run start`, `--real`, `--live`, `modal`).
- Commits follow `.gitmessage`; no `Claude-Session` trailer, no claude.ai link, no tool footer.
- Thresholds are provisional (owner, 2026-12-03): they live in the choice file, never in code.

## Review Focus

1. A document whose sorter subclass is unknown, `other` or low-confidence in a core run: it must get the class core (no add-on) plus merger `agreement_date` on mergers, never the full class schema. Pinned in Task 3.
2. A core-run prediction that carries a key it was not asked for (an enrichment back-fill such as `claim_type`, or a model returning extra keys): it must not score, not even as a hit. Pinned in Task 6.
3. A core row whose truth has none of its requested fields: the extraction score is unscored (`None`), not 0.0, and it is counted under "no core truth" in the report. Pinned in Task 6 and Task 9.
4. A stored full-schema row re-scored after this change, with SHF-035 on: byte-identical extraction payload to the pre-change score. Pinned in Task 6.
5. Rescoring a full-schema run on a core run's per-document field sets when the two runs do not share every document: refused, naming the missing ids (no silent subset). Pinned in Task 8.

---

### Task 1: Core field list generator

**Files:**

- Create: `src/mailroom_sandbox/core_fields.py`
- Create: `config/extraction/core_fields_choice_v1.yaml`
- Create (generated): `config/extraction/core_fields_v1.json`
- Test: `tests/test_core_fields.py`
- Modify: `.circleci/config.yml` and `azure-pipelines.yml` (the `checks` job: add `python -m mailroom_sandbox.core_fields check`)

**Interfaces:**

- Produces:
  - `SCHEMA = "mailroom.core_fields/v1"`, `DEFAULT_OUT = REPO_ROOT / "config/extraction/core_fields_v1.json"`, `DEFAULT_CHOICE = REPO_ROOT / "config/extraction/core_fields_choice_v1.yaml"`
  - `field_evidence(registry: Mapping, doc_class: str) -> dict[str, FieldEvidence]` where `FieldEvidence` is a frozen dataclass: `field, type, scope ("class" | "subclass:<key>"), labelled, valued, dev_valued, dominant_share: float | None, within_subclass_share: float | None, within_subclass_unchecked: bool`
  - `rule_failures(ev: FieldEvidence, rules: Mapping) -> list[str]` (codes: `type`, `descriptive`, `too_little_truth`, `near_constant`, `fixed_by_subclass`, `not_scored`)
  - `build(registry_path: Path = REGISTRY, choice_path: Path = DEFAULT_CHOICE) -> dict` (refuses a chosen field with failures: `ValueError` naming class, field, codes)
  - `read_core_fields(path: Path = DEFAULT_OUT) -> tuple[dict, str]` (the lists and the sha256 of the same bytes)
  - `core_field_names(lists: Mapping, doc_class: str, subclass: str | None, *, confident: bool) -> frozenset[str]` (class core, plus the subclass add-on only when `confident` and the subclass is listed; minus the subclass's existing not-applicable drops)
  - `main(argv) -> int` with `build` and `check`

- [ ] **Step 1: Write the failing tests** in `tests/test_core_fields.py` using a synthetic registry dict built in the test (two classes, three subclasses):
  - `test_valued_not_labelled_decides`: a field with `labeled=36`, `valued_by_set` summing to 4 fails with `too_little_truth`.
  - `test_near_constant_fails`: `dominant.share=0.93` gives `near_constant`; `0.89` passes.
  - `test_fixed_by_subclass_fails`: a class field whose subclasses have dominant shares 1.0 (600 docs), 1.0 (200), 0.68 (300) gives within-subclass share `(600+200+0.68*300)/1100` and fails `fixed_by_subclass`.
  - `test_missing_subclass_dominant_is_marked`: a class field with no subclass `dominant` and class share 0.02 passes with `within_subclass_unchecked=True`.
  - `test_descriptive_and_free_text_fail`: `keywords` gives `descriptive`; a `free_text` field gives `type`.
  - `test_not_applicable_subclass_does_not_break_class_field`: `jurisdiction` dropped as not applicable on one subclass is still a class field, and `core_field_names(..., "subsidiary_list", confident=True)` excludes it.
  - `test_choice_with_failing_field_is_refused`: `build` raises `ValueError` naming the field and its codes.
  - `test_output_is_stable_and_check_detects_drift`: two builds give identical bytes; changing the registry bytes makes `check` return a non-empty list.
  - `test_fallback_gets_no_addon`: `core_field_names(lists, "corporate_record", "indenture", confident=False)` has no `trustee`.
- [ ] **Step 2: Run** `.venv/bin/python -m pytest -q tests/test_core_fields.py -n 0 --no-cov`. Expected: fail at import (`core_fields` missing).
- [ ] **Step 3: Implement `core_fields.py`.** Rules come from the choice file's `rules:` block with exactly these keys and defaults: `types: [name, date, money, id, label, "entity_list:name"]`, `descriptive: [intent, keywords, subject_matter]`, `class_valued_min: 30`, `class_dev_valued_min: 10`, `subclass_valued_min: 15`, `subclass_dev_valued_min: 8`, `near_constant_max: 0.90`. Field type comes from the subclass entries (class entries carry none). `valued` sums `valued_by_set`; `dev_valued` is its `dev`. Within-subclass share is the document-weighted mean over the subclasses that offer the field and have `dominant`; a subclass without `dominant` is left out of the mean, and only when no offering subclass has one (zero total weight) is the field marked `within_subclass_unchecked` and judged on the class share only. Output keys sorted, `json.dumps(..., indent=1, sort_keys=True) + "\n"`, with `registry_sha256` and `choice_sha256`.
- [ ] **Step 4: Write `core_fields_choice_v1.yaml`** with the `rules:` block above and `classes:` exactly as the spec's table: insurance_claim `[claim_number, policy_number, insured_party, date_of_loss, claimed_amount]`; correspondence `[sender, recipient, communication_date]`; contract `[parties, document_name, agreement_date, signatories]`; corporate_record `[entity_name, jurisdiction, effective_date]` with `add: {subsidiary_list: subsidiaries, indenture: trustee, officer_certificate: certifying_officer, rights_instrument: instrument_kind, articles_of_incorporation: registered_agent, powers_of_attorney: principal}`; merger_agreement `[parties, agreement_date, per_share_cash_amount, target_termination_fee, outside_date]`. Each entry has a one-line `reason`. Run `python -m mailroom_sandbox.core_fields build`; if a field fails on the committed registry, remove it from the choice, and record it and its codes in the commit body.
- [ ] **Step 5: Run the tests and `python -m mailroom_sandbox.core_fields check`.** Expected: PASS, exit 0. Then the mutation check: set `near_constant_max` to `1.01` in a test-local rules dict and confirm `test_near_constant_fails` goes red; restore.
- [ ] **Step 6: Add the `check` line to both CI `checks` jobs and commit** (`feat(extraction): core field list generator and v1 list`).

### Task 2: Run-spec switch and activation

**Files:**

- Modify: `src/mailroom_sandbox/job/spec.py` (the job model near `subclass_schemas`, the validators near `_subclass_schemas_in_pipeline`, the lock core near `subclass_fields_sha256`)
- Modify: `src/mailroom_sandbox/runtime.py:690-700`
- Modify: `src/mailroom_sandbox/subclass_extraction.py` (`activate`, `deactivate`, new `core_active`)
- Test: `tests/test_core_extraction.py` (new), `tests/test_job_spec.py`

**Interfaces:**

- Consumes: `core_fields.read_core_fields() -> (lists, sha)`.
- Produces:
  - `JobSpec.core_fields: Literal["v1"] | None = None`; lock core key `core_fields_sha256` (only when set).
  - `subclass_extraction.activate(lists=None, *, sha256, guide, note=False, core: Mapping | None = None)`; `subclass_extraction.core_lists() -> Mapping | None`.
  - `runtime` passes `core=` after checking `core_fields_sha256` against `read_core_fields()`'s sha (`RuntimeError` on mismatch, the same text shape as the subclass-list check).

- [ ] **Step 1: Write failing tests:**
  - `test_core_fields_only_for_pipeline`: a `task: classify` spec with `job.core_fields: v1` raises `ValueError` containing `job.core_fields`.
  - `test_core_fields_refused_with_merger_subclass_fields`: `job.merger.subclass_fields: true` plus `core_fields` raises.
  - `test_core_fields_refuses_untraced_slots`: any of `archive_gate`, `field_review`, `closed_field_resolver` in a non-`baseline` mode, or `gate_key_fields` set, raises with the slot's name.
  - `test_core_fields_hashed_only_when_set`: the lock core of an unchanged pipeline YAML is byte-identical to before; with the switch it gains `job.core_fields` and `core_fields_sha256`.
  - `test_activation_refuses_sha_mismatch`: `activate(..., core=...)` through runtime with a wrong locked sha raises `RuntimeError`.
- [ ] **Step 2: Run** `.venv/bin/python -m pytest -q tests/test_core_extraction.py tests/test_job_spec.py -n 0 --no-cov -k core_fields`. Expected: FAIL.
- [ ] **Step 3: Implement** the field, the three validators, the hash rule (add `core_fields` to the "hashed only when set" handling for `None`), and the activation path.
- [ ] **Step 4: Run the same command.** Expected: PASS, and `tests/test_job_spec.py` passes in full.
- [ ] **Step 5: Commit** (`feat(job): opt-in job.core_fields switch`).

### Task 3: HF-064, the core schema on the choice path and the fallback

**Files:**

- Modify: `src/mailroom_sandbox/subclass_extraction.py` (`record_choice`, new `core_schema`, `_record_requested`)
- Modify: `src/mailroom_sandbox/vendor_hotfixes.py` (register `HF-064` in `HOTFIXES`; re-pin HF-023/HF-024/HF-027 targets whose source changes)
- Modify: `docs/vendor-hotfixes.md` (HF-064 row), `docs/numbering-reservations.md`
- Test: `tests/test_core_extraction.py`

**Interfaces:**

- Consumes: `core_fields.core_field_names`, `subclass_extraction.core_lists()`, `_restrict`, `_confident`, `low_band`, `schema_extensions.field_types`.
- Produces:
  - `core_schema(base: Mapping, doc_class: str, names: frozenset[str]) -> dict`: `_restrict(base, names)`, then the class's schema-extension fields in `names` added the way `_narrow` adds them (merger `agreement_date` after `signatories`).
  - `REQUESTED_KEY = "schema_fields_requested"`, `CORE_KEY = "core_fields"` (in `schema_extensions`, beside `RECORD_KEY`).
  - `_record_requested(doc_class: str | None, schema: Mapping | None) -> None`: writes `scope[REQUESTED_KEY] = sorted extraction fields of schema` (properties minus `confidence`, `reasoning`) and `scope[CORE_KEY] = "v1"` when core is active; clears both at every set-up.

- [ ] **Step 1: Write failing tests** with a fake state and the vendored `SPECIALIST_SCHEMAS`:
  - `test_confident_subclass_gets_core_plus_addon`: corporate `indenture`, confidence 0.99 gives exactly `{entity_name, jurisdiction, effective_date, trustee}` plus metadata keys.
  - `test_fallback_gets_class_core`: insurance with subclass `""`, then `other`, then confidence 0.1: each sends exactly the five insurance core fields (Review Focus 1).
  - `test_merger_fallback_gets_agreement_date`: merger, subclass unknown: `agreement_date` is in the sent schema.
  - `test_requested_record_written_and_cleared`: after a core set-up the scope holds `schema_fields_requested` and `core_fields: "v1"`; a following non-core set-up leaves neither.
  - `test_review_drop_lists_every_noncore_field`: the pending review record's dropped set equals the class fields minus the core, so the HF-042 judge list excludes them.
  - `test_field_note_fires_on_core_fallback`: with `note=True`, a core fallback produces a non-empty `field_note`.
  - `test_core_off_is_unchanged`: with core inactive, `record_choice` gives the same `_PENDING` value as before the change for the three cases above.
- [ ] **Step 2: Run** `.venv/bin/python -m pytest -q tests/test_core_extraction.py -n 0 --no-cov -k "core or fallback or requested or review"`. Expected: FAIL.
- [ ] **Step 3: Implement.** In `record_choice`, when `core_lists()` is set: compute `confident = sub not in FALLBACK_SUBCLASSES and listed and _confident(...)`, `names = core_field_names(..., confident=confident)`, `schema = core_schema(base, doc_class, names)`, reason `core:subclass` or `core:fallback:<why>`; always set `_PENDING` (core is never `base`). Call `_record_requested` next to `_record_extensions`.
- [ ] **Step 4: Register HF-064** (targets: `record_choice`, `core_schema`, `_record_requested`; summary from the spec, section 3), re-pin changed targets, add the doc row, reserve the ID. Run `.venv/bin/python -m pytest -q tests/test_core_extraction.py tests/test_subclass_extraction.py tests/test_judge_requested_field_list.py tests/test_vendor_hotfixes.py tests/test_docs_drift.py -n 0 --no-cov`. Expected: PASS.
- [ ] **Step 5: Commit** (`feat(extraction): HF-064 core schema on the choice and fallback paths`).

### Task 4: HF-064, the remaining extraction paths

**Files:**

- Modify: `src/mailroom_sandbox/vendor_hotfixes.py:1228-1290` (corporate wrappers), `src/mailroom_sandbox/merger_extract.py:328` (`_retry`)
- Test: `tests/test_core_extraction.py`

**Interfaces:**

- Consumes: `core_schema`, `core_lists()`, `_restrict`.
- Produces: `subclass_extraction.core_restrict(schema: Mapping, doc_class: str) -> dict`, which returns `schema` unchanged when core is inactive, else restricts it to the document's recorded requested fields.

- [ ] **Step 1: Write failing tests:**
  - `test_corporate_composer_request_is_core`: a core run's corporate `request_schema` (via the HF wrapper) carries only the requested fields plus empty-only transport slots.
  - `test_merger_retry_is_core`: `_retry` with `fields=["exchange_ratio", "outside_date"]` in a core run sends only `outside_date` (and any MAUD questions unchanged).
  - `test_every_path_sends_only_core` (the path enumeration): drive choice, fallback, chunked windows, corporate composer, merger gap retry, `retry_extract` re-choice and an HF-027 field retry with a recording fake specialist; assert no call's `json_schema` property set exceeds `requested ∪ {confidence, reasoning, cuad_clauses, maud_clauses}`.
  - `test_clause_tracks_unchanged`: a core contract still sends `cuad_clauses`, and merger group reads still send `maud_clauses`.
- [ ] **Step 2: Run** with `-k "composer or merger_retry or every_path or clause"`. Expected: FAIL.
- [ ] **Step 3: Implement** `core_restrict` and call it at the two sites; keep `cuad_clauses` and `maud_clauses` in `core_schema` when the class schema has them (clause tracks, spec section 3).
- [ ] **Step 4: Mutation check:** make the fallback branch return `base`; confirm `test_every_path_sends_only_core` and `test_fallback_gets_class_core` go red; restore. Re-pin changed targets. Run the Task 3 command plus `tests/test_corporate_extraction.py tests/test_merger_reads_hotfix.py`. Expected: PASS.
- [ ] **Step 5: Commit** (`feat(extraction): HF-064 core schema on composer and merger retry paths`).

### Task 5: Persist the requested-fields record

**Files:**

- Modify: `src/mailroom_sandbox/eval/runners.py:2161-2165`
- Test: `tests/test_core_extraction.py`

**Interfaces:**

- Consumes: `schema_extensions.REQUESTED_KEY`, `CORE_KEY`.
- Produces: the stored pipeline result carries `schema_fields_requested: list[str]` and `core_fields: "v1"` when the scope has them.

- [ ] **Step 1: Write a failing test** `test_runner_copies_requested_record`: a scope with both keys produces a result with both; a scope without them produces a result without them (no key, not `None`).
- [ ] **Step 2: Run it.** Expected: FAIL.
- [ ] **Step 3: Implement** beside the `EXTENSIONS_REQUESTED` copy; re-pin SHF-025's `_run_pipeline_doc` target.
- [ ] **Step 4: Run** it with `tests/test_scoring_hotfixes.py`. Expected: PASS.
- [ ] **Step 5: Commit** (`feat(eval): store the requested field set on pipeline results`).

### Task 6: SHF-035, score only requested fields on core rows

**Files:**

- Modify: `src/mailroom_sandbox/scoring_hotfixes.py` (new functions; register `SHF-035`; add it to `EXTRACTION_FIXES`)
- Modify: `src/mailroom_sandbox/eval/scoring.py` (`score_extraction_row`, `_score_extraction_row_once`: new keyword `fields_requested: Any = None`, `core_marker: Any = None`)
- Modify: `src/mailroom_sandbox/eval/runners.py` (pass both from the result), `src/mailroom_sandbox/job/gate.py` (`labelled_count`, `scored_fields` callers: core rows count only requested fields)
- Modify: `docs/scoring-hotfixes.md` (SHF-035 row), `docs/numbering-reservations.md`
- Test: `tests/test_scoring_hotfixes_core.py`

**Interfaces:**

- Consumes: the stored `schema_fields_requested` and `core_fields`.
- Produces: `scoring_hotfixes.score_requested_fields(doc_type: str, expected: Mapping | None, predicted: Mapping | None, record: Any, marker: Any) -> tuple[dict, dict, dict[str, str]]`. A no-op (same dicts, no notes) unless `marker == "v1"` and `record` is a list; otherwise both sides keep only `record ∪ CLAUSE_FIELDS` where `CLAUSE_FIELDS = {"cuad_clauses", "maud_clauses", "cuad_clause_labels", "maud_clause_labels"}`; dropped labelled fields are named `not_requested` in the notes.

- [ ] **Step 1: Write failing tests:**
  - `test_core_row_drops_unrequested`: an insurance row labelled on `insurer` and `claim_number`, requested `[claim_number, ...]`: `insurer` leaves both sides and is named `not_requested`.
  - `test_backfill_not_scored`: a prediction with `claim_type` back-filled and a truth labelling `claim_type`: not scored (Review Focus 2).
  - `test_no_core_truth_is_unscored`: requested fields all unlabelled gives an overall extraction score of `None` (Review Focus 3).
  - `test_full_row_unchanged`: a row without `core_fields` scores to an identical payload with SHF-035 on and off (Review Focus 4).
  - `test_clause_unit_kept`: a core contract row labelled only on CUAD keeps its CUAD unit score.
  - `test_gate_counts_only_requested`: `gate.labelled_count` on a core row counts only requested labelled fields.
- [ ] **Step 2: Run** `.venv/bin/python -m pytest -q tests/test_scoring_hotfixes_core.py -n 0 --no-cov`. Expected: FAIL.
- [ ] **Step 3: Implement.** Apply `score_requested_fields` in `_score_extraction_row_once` after the SHF-025 block and before SHF-022, on the headline only (the raw side follows the Dojo pin, as SHF-025's does). Thread the two keywords from `score_extraction_row` and the runner.
- [ ] **Step 4: Register SHF-035** (targets: `score_requested_fields`, `_score_extraction_row_once`, `score_extraction_row`, `gate.labelled_count`), re-pin SHF-025 and SHF-026 targets whose source changed, add the doc row and reservation. Run the new tests plus `tests/test_scoring_hotfixes.py tests/test_gate.py tests/test_docs_drift.py`. Expected: PASS.
- [ ] **Step 5: Commit** (`feat(scoring): SHF-035 scores a core row on its requested fields`).

### Task 7: Extraction gate asks only requested key fields

**Files:**

- Modify: `src/mailroom_sandbox/decision_backends.py:535-553` (`gate_questions`) and its call site
- Create: `config/decisions/extraction_gate_v1.4.0.yaml` (1.3.0 plus `requested_key_fields: true` and a `class_scope` template `"Key fields: {fields}."`), with an entry in `config/decisions/LINEAGE.yaml`
- Modify: `src/mailroom_sandbox/job/spec.py` (a core run refuses an extraction-gate question set without `requested_key_fields`)
- Test: `tests/test_extraction_gate.py`

**Interfaces:**

- Produces: `gate_questions(qset, doc_type, subclass=None, requested: frozenset[str] | None = None) -> dict`; with `requested` and the flag, field questions are only those in `requested`, and `class_scope` is formatted with the sorted requested key fields.

- [ ] **Step 1: Write failing tests:** `test_gate_questions_follow_requested` (insurance core: no `field__insurer`, scope text names exactly the requested key fields); `test_gate_questions_unchanged_without_requested` (1.3.0 output byte-identical); `test_core_run_refuses_old_gate` (spec validation).
- [ ] **Step 2: Run** `.venv/bin/python -m pytest -q tests/test_extraction_gate.py -n 0 --no-cov`. Expected: FAIL.
- [ ] **Step 3: Implement;** the call site reads the requested record from the call-guard scope.
- [ ] **Step 4: Run** the same command. Expected: PASS.
- [ ] **Step 5: Commit** (`feat(decisions): extraction gate 1.4.0 asks only requested key fields`).

### Task 8: `sandbox rescore` on a core field set

**Files:**

- Modify: `src/mailroom_sandbox/rescore.py` (parser near line 608, the per-row scoring call)
- Modify: `docs/rescore.md`, and regenerate `docs/cli-reference.md` with its generator
- Test: `tests/test_rescore.py`

**Interfaces:**

- Produces: `--fields core_v1` (per-document set from `core_field_names` with the stored run's own predicted subclass and confidence, marker `"v1"`), and `--fields-from RUN` (each document's stored `schema_fields_requested` from another run). Both pass `fields_requested` and `core_marker="v1"` to `score_extraction_row`.

- [ ] **Step 1: Write failing tests:** `test_rescore_fields_core_v1` (a stored full-schema item scored on the core set only); `test_rescore_fields_from_run` (uses the other run's per-document record, so a fallback in that run drops the add-on here too); `test_fields_from_refuses_unshared_documents` (Review Focus 5: names the missing ids, exits non-zero).
- [ ] **Step 2: Run** `.venv/bin/python -m pytest -q tests/test_rescore.py -n 0 --no-cov -k fields`. Expected: FAIL.
- [ ] **Step 3: Implement;** the derived run records which option was used in `rescore.json`.
- [ ] **Step 4: Run** the same command and the CLI-reference check. Expected: PASS.
- [ ] **Step 5: Commit** (`feat(rescore): score a stored run on a core field set`).

### Task 9: Paired core comparison report

**Files:**

- Modify: `src/mailroom_sandbox/job/pair_report.py` (a core mode)
- Test: `tests/test_pair_report.py`

**Interfaces:**

- Consumes: `load_arm`, SHF-035 via `score_extraction_row`, arm B's per-document `schema_fields_requested`.
- Produces: `core_pair_report(arm_a: Path, arm_b: Path, *, seed: int = 0) -> dict` with sections `fields` (per class, subclass and field: accuracy in each arm, paired per-document delta with a bootstrap 95% interval), `no_core_truth` (count and ids), `adherence` (valid extraction share per arm, flips), `cost` (tokens, cost, latency per document per arm), `confidence` (extraction confidence distribution and its correlation with field scores), `routing` (judge verdicts, extraction-gate verdicts, review rate, wrong archives), `relations` (documents whose relations inputs differ: the `keywords` and `subject_matter` values the scan reads from the stored extraction, `basis: inputs`; the relations output itself is not stored, so it is not compared); and a markdown renderer. Arm A is scored on arm B's per-document field sets.

- [ ] **Step 1: Write failing tests** on two synthetic run directories (`tmp_path`): `test_core_pair_scores_arm_a_on_arm_b_sets`; `test_core_pair_counts_no_core_truth`; `test_core_pair_sections_present` (every section key above exists, `routing` values are `None` where the arm recorded nothing, never 0).
- [ ] **Step 2: Run** `.venv/bin/python -m pytest -q tests/test_pair_report.py -n 0 --no-cov -k core`. Expected: FAIL.
- [ ] **Step 3: Implement,** reusing the existing pair-report scoring and bootstrap helpers.
- [ ] **Step 4: Run** the same command. Expected: PASS.
- [ ] **Step 5: Commit** (`feat(report): paired core-field comparison`).

### Task 10: Docs, critical regression row and the step-1 run spec

**Files:**

- Modify: `docs/jobs.md` (the switch), `docs/critical-regressions.md` (new last row: "a core run sends or scores a non-core field", naming Tasks 3, 4 and 6's tests), `docs/README.md` (link this plan), `CHANGELOG.md`
- Create: `config/runs/core-only-step1-dev.yaml` (a copy of the current dev pipeline spec with `job.core_fields: v1`, `job.subclass_field_note: true`, no `extraction_gate` block, every paid-run cap set; not launched. A run that wants gate verdicts adds `extraction_gate: {questions: extraction_gate_v1.4.0, ...}`)

- [ ] **Step 1: Write the docs and the spec.**
- [ ] **Step 2: Run** `sandbox run preflight --config config/runs/core-only-step1-dev.yaml` only if it is offline (it prints the lock and the caps; it starts nothing). Expected: exit 0 with `core_fields_sha256` in the lock. If preflight needs the network, record "not run" in the commit body.
- [ ] **Step 3: Run the gates** in one script: `ruff check src tests scripts deploy reports notebooks`, `python scripts/sync_requirements.py --check`, `python reports/dashboard/build_hub.py --check`, `python -m mailroom_sandbox.core_fields check`, and every test file this plan touched with `-n 0 --no-cov`. Expected: every exit 0.
- [ ] **Step 4: Commit** (`docs(extraction): core-only switch, regression row and step-1 spec`).

Out of this plan: step 2 of the spec (core prompt overlays). It gets its own plan after step 1's numbers, because those prompts are written against what step 1 shows.
