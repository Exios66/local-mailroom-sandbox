# Core extraction work: checkpoint and remaining steps

**Date:** 2026-12-03
**Branch:** `claude/gallant-knuth-pt23ag` (PR #603), based on `repair/core-extraction`
**Landing branch:** `repair/core-extraction` (branched from `jjb-staging`). All core extraction
schema work and the later experimental runs land there.

This page is the checkpoint for the work on the core extraction pull request: what is done, what
is in progress, and where the instructions for each remaining step are. It is a status page, not
a design. The designs and plans it points to are the authority.

## Where the instructions are

| Topic | Read |
| --- | --- |
| Design pivots | [ADR-0001](../../adr/0001-mailroom-dojo-is-the-source-of-truth.md), [ADR-0002](../../adr/0002-bare-bones-schemas-per-type-and-subclass.md), [ADR-0003](../../adr/0003-gold-and-silver-labels-and-the-gold-gate.md) |
| Opt-in core-only extraction (`job.core_fields: v1`) | [design](../specs/2026-12-03-core-only-extraction-design.md), [plan](2026-12-03-core-only-extraction.md), [field lists](../../extraction/core-fields-v1.md) |
| Sandbox steps S1 to S6 | [alignment plan](2026-12-03-gold-gate-sandbox-alignment.md) |
| Dojo steps G1 to G9 | `docs/plans/2026-12-03-gold-gate-and-subclass-schemas-plan.md` and its design, in `Exios66/mailroom-dojo` |
| Core schema inputs and evidence rules (Dojo) | `docs/plans/2026-12-03-core-extraction-schema-plan.md` and `docs/handoff/2026-12-03-core-schema-inputs.md`, in `Exios66/mailroom-dojo` |
| The rc.19 dev export | [staged label overlay](../../staged-label-overlay.md), section on the dev export |
| Labeling workflow and its known failure patterns | [playbook](../../gold-labels/NEAR_GOLD_PLAYBOOK.md), [guide errata](../../gold-labels/LABELING_GUIDE_ERRATA.md), [mislabel catalogue](../../../reports/labels/mislabel-catalogue.md) |
| Hotfix identity and re-lock rules | [vendor hotfixes](../../vendor-hotfixes.md) (HF-064), [scoring hotfixes](../../scoring-hotfixes.md) (SHF-035) |
| Checks before a PR | [critical regressions](../../critical-regressions.md), [hosted CI](../../ci.md) |

## Completed

### Core-only extraction (this pull request)

- [x] Design approved and plan written.
- [x] Core field list generator and the v1 lists (`config/extraction/core_fields_v1.json`,
  `python -m mailroom_sandbox.core_fields build|check`).
- [x] `job.core_fields` switch; HF-064 sends only the core schema on every extraction path and
  records the fields asked for per document.
- [x] SHF-035 scores a core row on its requested fields; a misclassified core row is scored on
  its true class's core.
- [x] Extraction gate 1.4.0 asks only requested key fields.
- [x] `sandbox rescore --fields core_v1` and `--fields-from`; the paired core report
  (`python -m mailroom_sandbox.job.pair_report core`).
- [x] Step-1 dev spec committed, not launched (`config/runs/core-only-step1-dev.yaml`).
- [x] Critical regressions row 48 and the `core_fields check` CI step.
- [x] Review pass over the automated review threads: 24 fixed with tests or probes, 6 judged not
  valid, 2 duplicates, 1 deferred to an owner decision (now decided, see "In progress").
- [x] Domain review of those fixes (approve with notes); both notes fixed.

### Gold gate alignment, sandbox side

- [x] **S1** Labeling skill and pages checked against ADR-0003; guide corrections held on the
  errata page because the guide's bytes are hash-pinned.
- [x] **S2** Mislabel catalogue built from the review records, convention checks added to
  `gold_labels.py validate`, catalogue check in the CI `checks` job.
- [x] **S3** rc.19 dev export (`scripts/export_staged_dev.py`), row schema 2: a disputed cell is
  exported with a fixed reason token, and `EXPORT.json` names layer `staged/v2`.
- [x] rc.19 export run on the real cut: 900 dev documents; 3,546 cells, of which 228 are flagged
  disputed; 70 unlabeled cells. The export is kept outside the repository.

### Dojo side (in `Exios66/mailroom-dojo`, branch `claude/gallant-knuth-pt23ag`)

- [x] **G1** Label tiers (gold, ground truth, silver), the `staged` layer kind, review rows v2.
- [x] Core schema inputs: merger `agreement_date` in the scoring profile, the near-gold snapshot
  with shortened excerpts and pointers to the full spans, the runbook-v2 split, the field
  evidence report.
- [x] Evidence rules with the owner's rulings: bars scaled to document count, tier weights,
  confirmation by gold or ground truth, and a contract requirement for `urgency`.

## In progress

- [ ] Low-confidence corporate documents on a core run: keep the subclass schema but let every
  requested core field carry a value, and correct every subclass schema mismatch (owner decision
  of 2026-12-03, option b).
- [ ] The skill diagnosis workflow: one report that joins structure checks, context cost,
  behaviour cases and outcome evidence from the mislabel catalogue. Graded behaviour runs cost
  model calls and wait for the owner's go-ahead.

## Remaining, in order

| Step | Repository | What | Instructions |
| --- | --- | --- | --- |
| G2 | Dojo | Schema lineages per class and subclass, field contracts including the ordered `urgency` scale, the admission log | Dojo plan, step G2 |
| G3 | Dojo | The Dojo enforces subclass schemas and reports tiers | Dojo plan, step G3 |
| G4 | Dojo | `import-staged` reads row schema 2, a global disputed flag and list, the `rc19` label set, the coverage ledger | Dojo plan, step G4 |
| G5 | Dojo | Field contracts and generated labeler prompts | Dojo plan, step G5 |
| S4 | Sandbox | Pin the Dojo schemas, `core_fields` v2, re-run the export on the pinned schemas, fold the errata into the guide with the registry rebuild | [alignment plan](2026-12-03-gold-gate-sandbox-alignment.md), step S4 |
| G6 | Dojo | Gate rounds | Dojo plan, step G6 |
| G7 | Dojo | The labeling benchmark | Dojo plan, step G7 |
| G8 | Dojo | Admission reads gold and ground truth; silver by consensus or bypass | Dojo plan, step G8 |
| S5 | Sandbox | The gate round runner and the blind review tool | [alignment plan](2026-12-03-gold-gate-sandbox-alignment.md), step S5 |
| G9, S6 | Both | Round one | Waits for the owner's go-ahead and initials |
| Runs | Sandbox | The step-1 core-only dev run and later experiments | [plan](2026-12-03-core-only-extraction.md); spend gate in `CLAUDE.md`; a person's own initials |

## Decisions already taken

- The relations assistant is dropped from the new framework.
- A disputed pending label is flagged as disputed wherever it is carried.
- `urgency` is a continuum with a definition and flags per level, rated by one method.
- Evidence excerpts are shortened; the full span stays reachable by pointer, without authority
  over the concise version.

## Not verified

- Hosted CI on the current head (Azure Pipelines is pending its first run; CircleCI pipelines
  are suspended).
- No paid or live run has been launched for this work.
