# Opt-in core-only extraction: design

> **Read first (2026-12-03).** This design describes the v0.4.2 checkpoint. mailroom-dojo is now the source of truth for the schemas and their scoring, and subclass schemas, label tiers and the gold gate follow its design. See [ADR-0001](../../adr/0001-mailroom-dojo-is-the-source-of-truth.md) to [ADR-0003](../../adr/0003-gold-and-silver-labels-and-the-gold-gate.md); where they differ from this page, they win.

Status: approved by the owner (2026-12-03), thresholds provisional. Replaces the scoring-only draft
`2026-12-02-core-extraction-fields-design.md` for the sandbox.

## Intent and why

The owner wants extraction to start from bare-bones, refined and very condensed entity schemas:
for each document class (and, where a subclass has fields of its own, each subclass) the few
fields with the strongest signal that are simplest to extract. The lean workspace
(`mailroom-dojo`) adopts this as its starting schema
(its `docs/plans/2026-12-03-core-extraction-schema-design.md`). The sandbox **keeps its current
framework and improves it**: a pipeline run can opt in to asking each specialist for **only**
the core fields and being scored on only those. That gives the first measured evidence for
core-only extraction (for the workspace's admission gate and for the carrier conversation that
prompted this), long before the workspace's engine exists.

Owner decisions (2026-12-03): core-only is **opt-in** per run spec, not the default; the core
field lists are the ones in the workspace design; thresholds that choose fields are provisional
until the workspace's threshold method sets them; prompts change in a second step (section 7),
so the first comparison isolates the schema and the second isolates the prompt.

## Goals

1. A committed core field list, `config/extraction/core_fields_v1.json`, built by a deterministic
   generator from the label registry (`config/extraction/subclass_schemas.json`) with the
   workspace design's evidence rules, plus a reviewed choice file naming the core per class and at
   most one add-on per subclass, each with a reason.
2. An opt-in run-spec switch that makes **every** extraction path of a pipeline run send only the
   core fields, and records per document exactly which fields were requested.
3. Scoring that scores, per document, exactly the fields that document was asked for, so an
   unrequested field is never a miss and an unrequested back-filled value is never a hit.
4. Downstream nodes that read extraction fields behave correctly when non-core fields are absent.
5. A paired comparison: today's schema against core-only on the same draw, scored on the core
   fields, with every effect reported.

## Non-goals

- Changing the default extraction, the deployed pipeline, the vendored repositories or what is
  imported into Digital-Mailroom.
- Launching any run. Paid runs go through `sandbox run preflight` and `sandbox run start` with a
  person's initials.
- The workspace's admission gate or threshold method (separate designs).
- New labels.

## Anti-goals (a failure even if it works)

- A core run where any path quietly sends the full schema, or scores a field it never asked for.
- A core run whose routing (judge, extraction gate, review) changes because a node expects
  fields that were not requested, and nobody can see it in the report.
- A full-schema run whose score moves because this change landed.
- Any edit under `vendor/`.

## Constraints

- `CLAUDE.md`: pipeline fixes are `HF-*` hotfixes in `src/mailroom_sandbox/vendor_hotfixes.py`,
  scoring fixes are `SHF-*` in `src/mailroom_sandbox/scoring_hotfixes.py`, each with its doc row;
  number reservations follow `docs/numbering-reservations.md`; focused local tests only
  (`-n 0 --no-cov`); coverage floor 84; no machine paths; check the diff against
  `docs/critical-regressions.md` (entries 27, 31, 41 and 42 touch this area) and fill the PR
  template's Critical regressions section.
- `config/extraction/subclass_extraction_fields.json` is **not** edited: SHF-018 pins its
  `classes`, and `job.subclass_schemas` (always on for pipeline runs) stays as it is. The core list
  is a separate file.

## Approaches considered

| Approach | Trade-off | Outcome |
|:--|:--|:--|
| **A. Run-spec switch on top of HF-023's schema choice, a requested-fields record, a scoring hotfix** | Reuses the sandbox's own seams; several hotfixes to keep in step | **Chosen** (the one sensible way) |
| B. A prompt overlay telling the model to skip fields | The model still sees and is validated against the full schema; not core-only | Rejected |
| C. Change `llm-mailroom` upstream first, then refresh `vendor/` | The right long-term home; too slow for experiments, and the sandbox's rule is hotfix first | Rejected for now |

## Design

### 1. Core field list and generator

`python -m mailroom_sandbox.core_fields build | check`:

- **Evidence rules** (the workspace design's, thresholds provisional and kept in the choice
  file): simple type (`name`, `date`, `money`, `id`, `label`, `entity_list:name`); not
  `intent`, `keywords`, `subject_matter`; class field `valued >= 30` with `>= 10` in dev,
  subclass field `valued >= 15` with `>= 8` in dev; `dominant_share < 0.90`; class field
  not fixed by subclass (document-weighted within-subclass dominant share `< 0.90`).
  `valued` sums the registry's `valued_by_set`. Class fields are those every subclass offers,
  not counting a subclass where the Dojo marks the field `not_applicable` (corporate
  `jurisdiction` on `subsidiary_list`); the existing subclass drops still apply in core mode, so
  such a subclass is not asked for the field.
- **Missing dominant shares.** The registry writes `dominant` only for a subclass with at least 20
  values, so "fixed by subclass" cannot be checked for six proposed fields (contract `parties`,
  `document_name`; merger `parties`, `agreement_date`, `target_termination_fee`, `outside_date`).
  The generator stays network-free and reads only committed files: such a field passes on its
  class-level share and is marked `within_subclass_unchecked` in the output and the summary.
  The registry builder gains a no-minimum per-subclass dominant share on its next rebuild, which
  removes the mark.
- **Choice file** `config/extraction/core_fields_choice_v1.yaml`: the core per class and add-ons per
  subclass, each with a reason. The generator refuses a chosen field that fails a rule.
- **Output** `config/extraction/core_fields_v1.json` (sorted, stable): per class `core`, per
  subclass `add`, each field with its type and counts, plus `registry_sha256` and the choice file's
  sha. `check` fails when either input changed without a rebuild.
- **Proposed v1** (as in the workspace design, re-derived by the generator; a field that fails
  is dropped and reported):

| Class | Core |
|:--|:--|
| insurance_claim | claim_number, policy_number, insured_party, date_of_loss, claimed_amount |
| correspondence | sender, recipient, communication_date |
| contract | parties, document_name, agreement_date, signatories |
| corporate_record | entity_name, jurisdiction, effective_date; add-ons: subsidiary_list `subsidiaries`, indenture `trustee`, officer_certificate `certifying_officer`, rights_instrument `instrument_kind`, articles_of_incorporation `registered_agent`, powers_of_attorney `principal` |
| merger_agreement | parties, agreement_date, per_share_cash_amount, target_termination_fee, outside_date |

**Re-synced to mailroom-dojo (2026-12-05, owner decision).** mailroom-dojo is the source of the
core schemas, so the committed choice now follows its v1 class cores (main 81ad5be): insurance_claim
adds `insurer` and `date_filed` (core@v3); corporate_record's core is `entity_name` alone (core@v3),
and its family fields `jurisdiction`, `signatories` and `effective_date` are add-ons on the eight
member subclasses of its governing and certified record families (a subclass add may now name a class
field); subsidiary_list, certificate_of_formation and other take the core alone, and the six old
corporate add-ons (`instrument_kind` among them) are gone. Correspondence is unchanged; contract and
merger_agreement keep the table above until mailroom-dojo's MAUD and CUAD build replaces their
placeholder cores. The table above is the original proposal.

Both `agreement_date` fields are already scored in the sandbox: contract's is in the live
contract schema (`eval/extraction_scope.LIVE_SCHEMA_FIELDS`), merger's is the SHF-025 schema
extension (`schema_extensions.EXTENSIONS`).

### 2. Run-spec switch

`job.core_fields: v1` (absent by default). Valid only for `task: pipeline`. The lock hashes the
core list (`core_fields_sha256`) next to `subclass_fields_sha256`, and activation refuses a sha
mismatch, as HF-023 does. It is refused together with `job.merger.subclass_fields` (two
narrowings of the merger schema); the builder may lift that refusal if it shows they compose.

### 3. Every extraction path sends only the core (one new HF, extending HF-023's choice)

When the switch is on, the schema sent is the class schema restricted to the class core plus
the confident subclass's add-on (`fields_only`/`_restrict`, keeping strict `required` and the
trace keys `confidence` and `reasoning`). Each path the search found:

| Path | Today | Core mode |
|:--|:--|:--|
| Confident subclass (`choose_schema`) | narrowed by `drop`/`add` | class core plus the subclass add-on |
| Fallback (unknown, other, unlisted subclass, low or missing confidence) | full class schema | class core, no add-on |
| Corporate composer (`_composed_elsewhere`, HF wrappers build `request_schema` from the Dojo registry) | wider than the class schema | `request_schema` restricted to the same core set |
| Merger gap retry and dropped-field call (`merger_extract._retry`, class schema on purpose) | full class schema | restricted to `gap_targets` or `disagreement_fields` intersected with the core |
| Merger per-question MAUD retry and group reads (`job.merger.question_groups`) | `fields_only` on the original read; group reads send only `maud_clauses` | unchanged: the clause track (below) |
| Chunked multi-window read (`extract_chunked`) | HF-023's instance swap covers every window | same swap, so core |
| `retry_extract`, the arbiter's `retry_extraction`, HF-027 field retries | re-choose with the same state | re-choose, so core; HF-027 already filters to requested fields |

**Merger `agreement_date` on a fallback.** It is a sandbox schema extension, not in the vendored
class schema, and HF-023 never asks for it on a fallback today. Core mode adds it to the core
schema on every path itself.

**Clause tracks stay as they are.** `cuad_clauses` (contracts) and `maud_clauses` (mergers) are
not entity fields. In core mode both are still requested and scored exactly as today, and are
reported as their own units, outside the core-field headline; a row labelled only on clauses is
scored on clauses, as today. This matches the workspace design, where MAUD stays a separate
track.

A test enumerates these paths and fails when a core run's specialist call carries a non-core
field.

### 4. Requested-fields record

Generalize `schema_extensions_requested` into a per-document `schema_fields_requested` (the full
list of extraction fields in the schema actually sent, fallbacks and composer included), written
at set-up and persisted on the stored result alongside the existing record. The old record stays
as it is, so old rows re-score identically.

### 5. Scoring only what was requested (one new SHF)

When a row carries `schema_fields_requested` **and** the run was a core run, drop every field not
in it from both truth and prediction before `suite.score`, after SHF-018 and SHF-025. This also
removes values the pipeline back-fills without being asked (`enrich_extraction` writes
`record_type`, `communication_type`, `claim_type`, `cms_source_table`, `intent`). The
labelled-field count the gate uses (`gate.labelled_count`, `scored_fields`) counts only requested
fields for such rows. A row with no core truth is unscored, not zero. Full-schema runs are
untouched: the SHF is a no-op without the core marker, and a test shows a full-schema row scores
the same before and after.

For comparison, `sandbox rescore` gains `--fields core_v1`: it scores any stored run (including
today's full-schema runs) on the core fields only, using the same drop. That gives arm A of every
comparison **without a model call**.

### 6. Downstream nodes

| Reader | Effect of absent non-core fields | Core mode |
|:--|:--|:--|
| Judge expected-field list (HF-024, HF-042) | expects every field not in the review's `drop`, rules partial | the review record lists every non-core field as dropped |
| Extraction gate (decision model, `extraction_gate_v1.3.0.yaml`) | key fields include non-core ones; "empty although stated" pushes `key_field_score` toward 0 | a question-set version whose key fields are the run's requested fields; a core run refuses an older gate version |
| Confidence (`_evidence_confidence`) and the judge band | counts against the narrowed schema already | unchanged; reported per arm |
| Enrichment back-fills | unrequested keys appear in predictions | left in the stored output; removed from scoring (section 5) |
| `relations.py` (`keywords`, `subject_matter`) | reads empty values | reported as a known effect; the relations inputs (`keywords`, `subject_matter` from the stored extraction) are compared between arms, since the relations output is not stored |
| Report, archive, conflict check, closed-field resolver | list or skip what exists | unchanged |
| Decision slots the search could not trace (`gate_key_fields`, `field_review`, the closed-field resolver slot, `archive_gate`) | unknown | the builder traces each before any core run; until then a core run refuses a spec that enables an untraced slot |

### 7. Paired comparison report

On one draw (dev): arm A is today's schema, arm B is the same spec with `job.core_fields: v1`.
Both arms are scored per document on **the field set arm B requested for that document** (so
an arm-B fallback that dropped the add-on does not score the add-on in arm A either). Arm A is a
stored full-schema run rescored that way when one exists with the same draw, snapshot,
hotfixes, model and prompt set (stored runs are gitignored runtime state, so this checkout has
none); otherwise arm A is a fresh run, which needs the spend gate. The report (extending
`job/pair_report.py`) shows, per class and subclass:

- per-field accuracy on the core fields in each arm, and the paired per-document delta with a
  bootstrap interval;
- schema adherence and pipeline failures;
- tokens, cost and latency per document;
- the extraction confidence distribution and how well it tracks field scores;
- routing outcomes: judge verdicts, the extraction gate's verdicts, review rate, wrong archives;
- relations input differences (what the scan reads from each arm's extraction; the output is not stored).

**Two steps, one change each.** Step 1: arm B keeps today's prompt set and adds the existing
subclass field note (`job.subclass_field_note`, built by `subclass_extraction.field_note` from the
schema sent and the class schema, so it also fires on a core fallback),
so the comparison measures the schema alone. Step 2: a core prompt variant per class, an overlay
that names only the core fields (and the clause track where the class has one), compared as its
own arm against step 1's arm B, so the comparison measures the prompt alone. Each run records
the prompt set, the overlay and each prompt's hash.

The first core run's spec and its preflight are prepared for the owner; launching it needs a
person's initials.

### 8. Tests and docs

- New: `tests/test_core_fields.py` (rules, choice validation, stable output, `check`), path
  enumeration (section 3), the requested-fields record, the SHF (core row drops unrequested
  fields; full-schema row unchanged; back-filled values not scored), the rescore `--fields` option,
  the gate's requested-field key list, spec validation and lock hashing. One deliberate mutation
  (let the fallback send the full schema) turns a test red.
- Updated: tests the search named that pin field sets or hotfix sources
  (`test_subclass_extraction.py`, `test_judge_requested_field_list.py`,
  `test_corporate_extraction.py`, `test_merger_reads_hotfix.py`, `test_scoring_hotfixes*.py`,
  `test_extraction_gate.py`) only where the new hotfixes change a pinned source.
- Docs: rows in `docs/vendor-hotfixes.md` and `docs/scoring-hotfixes.md`, the switch in
  `docs/jobs.md`, the rescore option in `docs/rescore.md`, a new critical-regressions entry
  ("a core run scores or sends a non-core field"), and `docs/README.md`.

## Left to the builder

- Module layout and helper names; the exact HF and SHF numbers (reserved per
  `docs/numbering-reservations.md`).
- How the gate's question-set version takes the requested fields (a templated key-field list or a
  generated version per core list).
- Whether the comparison report is a new command or an option of the existing pair report.

## Calls made without the owner (correct if wrong)

- The switch name `job.core_fields`, and refusing it together with `job.merger.subclass_fields`.
- Enrichment back-fills stay in stored output and are only excluded from scoring.
- A core run refuses an extraction-gate version or a decision slot not yet adapted to requested
  fields, rather than running with it.
- Arm A comes from rescoring a matching stored full-schema run where one exists (no spend), scored
  on arm B's per-document requested fields.
- Corporate `jurisdiction` counts as a class field; existing not-applicable drops still apply.
- Fields whose within-subclass share the registry cannot give pass on their class-level share,
  marked `within_subclass_unchecked`, until the registry builder records it.
- CUAD and MAUD clause tracks keep running and are reported separately from the core headline.
- Core mode adds merger `agreement_date` on every path, fallbacks included.
