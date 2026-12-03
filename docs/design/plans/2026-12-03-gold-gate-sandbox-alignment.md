# Plan: aligning the sandbox with mailroom-dojo's bare-bones schemas and gold gate

> **For agentic workers:** REQUIRED SUB-SKILL: use superpowers:subagent-driven-development
> (recommended) or superpowers:executing-plans to build this plan step by step. Each step is one
> pull request. Read [the decision records](../../adr/README.md) first.

**Goal:** the sandbox follows mailroom-dojo's schemas, label tiers and gold gate, and provides the
parts mailroom-dojo cannot run yet: a repaired labeling workflow, the rc.19 export, the gate
round's model review and a blind person-review tool.

**Architecture:** mailroom-dojo defines; the sandbox pins a copy (commit and hashes) and fails on
drift. Sandbox results go back as files mailroom-dojo imports. Nothing is patched across
repositories.

**Spec:** `docs/plans/2026-12-03-gold-gate-and-subclass-schemas-design.md` in
`Exios66/mailroom-dojo` (approved 2026-12-03), and its plan beside it (steps G1 to G9 there).
Sandbox records: [ADR-0001](../../adr/0001-mailroom-dojo-is-the-source-of-truth.md),
[ADR-0002](../../adr/0002-bare-bones-schemas-per-type-and-subclass.md),
[ADR-0003](../../adr/0003-gold-and-silver-labels-and-the-gold-gate.md).

## Global constraints

- Pre-release v0.4.2 (`9d16343`) is the checkpoint before this work. `core_fields` v1, its locks
  and every existing run spec stay unchanged and comparable.
- No paid or live work without the owner's go-ahead. Round one's model review is Claude agent
  sessions, with no API spend. Initials belong to a person.
- Never hand-edit `vendor/`. A pipeline fix is an `HF-*` row and a scoring fix an `SHF-*` row,
  with its doc row in the same change. Next free ids: `HF-065`, `SHF-036` (`HF-063` is reserved).
- No machine paths, no document text in committed catalogues or reports, no session links.
- Do not call a label gold unless it passed a signed gate round.
- **Label only the bare-bones fields (owner direction, 2026-12-03).** For every document type and
  subclass, contract and merger agreement included, labeling, review and extraction use the
  refined, slimmed-down schema: the few strongest-signal fields of the effective schema, and
  nothing else. A field outside it is not a labeling target, whatever older tooling lists. This
  settles the `merger_consideration` question from S1: it is derived and outside the schema, so
  it is not labelled. S4 cuts the label tooling's target lists (`TARGET_FIELDS`) down to the
  pinned schemas.
- Each PR fills the template's Critical regressions section against
  `docs/critical-regressions.md`. Row 48 extends to subclass schemas in S4.
- Local checks are focused, single-worker and without coverage. Bulk work uses code mode.

## Review focus

1. A document whose subclass has no pinned schema: the class core is used with a recorded note,
   never the full schema and never an error mid-run (S4).
2. A run lock made on `core_fields: v1`: it still verifies and scores exactly as before after v2
   lands (S4).
3. A reviewer session that returns a malformed verdict or none: the cell is `unsure` and goes to
   a person; it is never counted as an accept (S5).
4. The person-review tool reopened mid-round: decisions already made are kept, and the tool never
   shows the model's verdict or the queue a cell came from (S5).
5. An rc.19 cache whose bytes differ from the pinned manifest: the export refuses (S3).

## Steps

### S1: doctor the labeling skill and its documents

Files: `.cursor/skills/near-gold-labels/SKILL.md`, `.claude/skills/near-gold-labels/`,
`docs/gold-labels/NEAR_GOLD_PLAYBOOK.md`, `LABELING_GUIDE.md`, `PASS_BRIEF_TEMPLATE.md`,
`tests/test_skills.py`, `tests/test_docs_drift.py`.

1. Run the Claude skill doctor over the near-gold-labels skill and keep its report in the PR.
2. With one script (code mode), check every path, command, flag, count and step the four
   documents name against `scripts/gold_labels.py`, `scripts/label_eda.py` and the files on
   disk. Each mismatch is a finding with its evidence.
3. Fix the document or the procedure, whichever is wrong. State the new gold rule (ADR-0003) in
   each, and remove the "under repair" note once its page is clean.
4. Re-run the doctor and the script until both are clean.

Acceptance: the doctor's before and after reports; the script's findings list empty; a
docs-drift test that fails when a command named in these pages does not exist.

### S2: the mislabel catalogue and workflow repair

Files: `scripts/mislabel_catalogue.py` (new, with tests), `reports/labels/mislabel-catalogue.json`
and `.md` (generated), the brief template and labeling guide (repairs).

The catalogue lists failure patterns per class, subclass and field from: Hub values rc.19 or a
reviewed decision corrected; near-gold and interim candidates a later review overturned; the
rc.18 and rc.19 audit findings; `SHF-*` rows that exist because a convention was unclear. Each
entry holds the pattern, the count and the source file, never document text. For each pattern,
name the workflow part that let it through, repair it, and add a planted synthetic case that the
repaired check or brief catches. The patterns feed mailroom-dojo's field contracts (G5).

Acceptance: the catalogue is byte-identical across runs; every pattern has a repair or a written
reason for none, and a planted case that fails before the repair and passes after.

### S3: the rc.19 dev export

Files: `scripts/export_staged_dev.py` (new, with tests), `docs/staged-label-overlay.md`.

Reads the pinned rc.19 cut through `mailroom_sandbox.staged_overlay` (refusing bytes that differ
from `config/staged_overlays.yaml`), keeps dev-split documents of `config/splits/runbook-v2`, and
writes one JSONL (`document_id`, class, subclass with reviewed corrections applied,
`content_sha256`, and value and presence for each field of the pinned effective schema) plus the
cut's `MANIFEST.json`. The owner or a session with access to the cut runs it; the output is the
input to mailroom-dojo's `import-staged` (G4).

Acceptance: review focus 5; cell counts per class, subclass and field in the script's digest; the
export is deterministic.

### S4: pinned schemas, `core_fields` v2, and extraction and scoring on subclass schemas

Files: `config/extraction/dojo_schemas/` (the pinned copy, with a header naming the mailroom-dojo
commit and each file's hash), `src/mailroom_sandbox/core_fields.py` (`build --version v2`,
`check`), `config/extraction/core_fields_v2.json`, `vendor_hotfixes.py` (HF-064 sends the
effective subclass schema), `scoring_hotfixes.py` (SHF-035 scores it), `rescore.py`,
`job/pair_report.py`, `schema_guide.py` (descriptions generated from the pinned contracts),
`docs/extraction/core-fields-v2.md`, `docs/critical-regressions.md` (row 48),
`docs/vendor-hotfixes.md`, `docs/scoring-hotfixes.md`, `CHANGELOG.md`, tests.

Acceptance: the label tooling's target fields for new rounds equal the pinned effective schemas
(a test fails on any extra field, `merger_consideration` included); `core_fields check` fails when the pinned copy and the generated list differ; review
focus 1 and 2; a misclassified document is scored on its true subclass's schema; a mock pilot
(`sandbox pilot --mock`) on `core_fields: v2` sends and scores only schema fields; every
bare-bones field has a `schema_guide` description and a labeling-guide entry.

### S5: the gate round runner and the blind review tool

Files: `scripts/gate_round.py` (new: `briefs` turns mailroom-dojo's cell list into per-session
briefs using the pinned reviewer prompts; `collect` validates verdicts and writes review v2
rows), `scripts/gate_review.py` (new: a terminal tool that shows one cell at a time, the document
and the candidate value only, and records `keep`, `correct` or `unsure` with the reviewer's id
and initials to an append-only log), tests, `docs/gold-labels/GATE_ROUND.md` (the runbook).

Acceptance: review focus 3 and 4; a brief contains no label source, tier or earlier verdict; the
exported rows validate against mailroom-dojo's review v2 shape (a pinned schema file); a dry run
over a synthetic cell list completes with no model call.

### S6: round one (waits for the owner's go-ahead)

Run the model review sessions over mailroom-dojo's cell list, then the person review of the
disagreement and audit queues, and export both. mailroom-dojo imports, computes the outcome, and
the owner signs (G9). Evidence: sessions run and cells per verdict; the person-review log's
counts; the export's hashes.

## Not in this plan

- The definitions themselves (schemas, contracts, tiers, the gate's rules and the benchmark):
  mailroom-dojo's plan.
- A paid reviewer from another model family: a later round, through the spend gate.
