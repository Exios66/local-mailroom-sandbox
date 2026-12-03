---
name: near-gold-labels
description: >-
  Expand, repair, verify and advance near-gold (silver) labels in local-mailroom-sandbox: inspect
  label coverage, find the label gaps that move production scores, run two-pass labeling rounds,
  settle disputes, admit labels to the near-gold catalog, rebuild the label-repaired release and
  stage a production overlay cut. Use for any label expansion or repair task, label coverage or
  EDA question, "where should we label next", gold_labels.py or label_eda.py work, or a new
  near-gold labeling campaign. Labels made here are silver: only a signed gold gate round makes
  gold (ADR-0003).
---

# Near-gold labels

The long-term goal is a fully labeled, trustworthy truth set. Where the Hub v9.3 labels are
faulty or missing, reviewed, near-gold and interim labels are the working truth that production
scoring reads through the staged overlay until v10 adopts them. Full walkthrough:
[`docs/gold-labels/NEAR_GOLD_PLAYBOOK.md`](../../../docs/gold-labels/NEAR_GOLD_PLAYBOOK.md).

**Gold rule ([ADR-0003](../../../docs/adr/0003-gold-and-silver-labels-and-the-gold-gate.md)).** A
label is gold only after it passes a signed gold gate round; the published Hub value is ground
truth. Everything this skill produces is silver: near-gold, interim, reviewed (by a model, or by a
person outside a gate round) and staged rc labels alike. Never call one gold. The names
`gold_labels.py`, `data/labels/gold/` and `gold-overlay` are historical: they hold near-gold
(silver) records.

## 1. Get caught up (5 minutes, offline, free)

```bash
.venv/bin/python scripts/label_eda.py summary --split dev          # coverage by class and tier
.venv/bin/python scripts/label_eda.py focus --split dev            # ranked work list
.venv/bin/python scripts/label_eda.py focus --slice slice-0100     # production's first draw (needs the cached corpus)
.venv/bin/python scripts/label_eda.py gaps --split dev --tier gate --top 20
.venv/bin/python scripts/gold_labels.py check                      # catalog integrity
ls data/labels/repair-artifacts/                                    # earlier rounds, newest last
.venv/bin/python scripts/mislabel_catalogue.py --check            # known label failure patterns are current
```

Read the newest `data/labels/repair-artifacts/*/README.md` and the open PRs that touch
`data/labels/` before starting, so you do not relabel work in flight.
Read the playbook's [campaign contract](../../../docs/gold-labels/NEAR_GOLD_PLAYBOOK.md#campaign-contract-before-dispatch)
and [repair lessons](../../../docs/gold-labels/NEAR_GOLD_PLAYBOOK.md#repair-lessons-and-admission-checks),
and skim the [mislabel catalogue](../../../reports/labels/mislabel-catalogue.md) for the fields you target.
Record source/text revision, split and target IDs, guide/schema/overlay hashes, output layer and
review/admission rule. Dev comes first; calibration is separate and in-sample. Never manually
label heldout text for tuning or silently include pool documents in a dev campaign.

In a git worktree whose `.venv` links to another checkout, run Python as
`PYTHONPATH=src .venv/bin/python -P …` so the worktree's own code is imported.

## 2. Pick targets that move a production number

- `gate` tier first (contract entity fields and the corporate, correspondence and insurance fields
  the gate counts, including corporate subclass fields), then `unit` (auxiliary CUAD fields) and `reported` (merger). Never
  `unscored`.
- Within `gate`: the unscorable documents in `focus`'s `1_unscorable_docs` first, then
  `--slice slice-0100` before larger slices, then dev before calibration. Never label `heldout`
  for tuning.
- A contract with an empty CUAD map is scored on its field labels (SHF-016). Slices draw it
  once it has `dataset.task_gt_min_field_labels` field labels after the overlay (#459), so its
  entity labels count. SHF-021 makes entity-labelled contracts headline and gate on those fields;
  the EDA tiers them `gate`, even when the row also has CUAD labels.

Narrow the full queue to the exact open cells (`--out` creates the directory):

```bash
.venv/bin/python scripts/gold_labels.py queue --corpus <pinned corpus dir> --revision <revision> \
    --out data/runtime/gold/queue.jsonl
.venv/bin/python scripts/label_eda.py queue --queue data/runtime/gold/queue.jsonl --split dev \
    --tier gate --out data/runtime/gold/focus-queue.jsonl
```

## 3. Run a round

1. **Branch.** One feature branch per round (`claude/<round-name>`), never on another round's
   branch.
2. **Queue and batches.** With `C=<pinned corpus dir>` (used in every step below): the narrowed `focus-queue.jsonl` above (one line per document with
   exactly its open fields), then `gold_labels.py batch --queue data/runtime/gold/focus-queue.jsonl
   --corpus $C … --out data/runtime/gold/batches`. Batches hold document text: never
   commit them. Put long documents (over about 40,000 characters) in their own batches.
3. **Two independent passes per batch.** Fill in
   [`PASS_BRIEF_TEMPLATE.md`](../../../docs/gold-labels/PASS_BRIEF_TEMPLATE.md) once, then
   keep its "Field rules from the mislabel catalogue" (only bare-bones fields are targets;
   `merger_consideration` never is), and dispatch a label agent and a check agent per batch group, each with its own output file and
   private work directory. Run them in parallel and in the background. Neither may read the
   other's output.
4. **Validate.**
   `gold_labels.py validate --corpus $C --submissions label/*.jsonl check/*.jsonl`, no rejections,
   and every `CONVENTION` flag fixed or explained in `supplementary.notes`.
   A passing gate does not establish the right party, clause, date or amount scope. Require source
   review for risk-triggered agreements as well as disputes, plus declared controls. Report
   parser-only agreement honestly; two parsers do not constitute an independent source read.
5. **Disputes and review.** `gold_labels.py disputes … --out disputes.jsonl`. A reviewer reads the
   source around each disputed field and writes `accept`, `reject`, `correct` (with `entry`) or
   `accept_check`. Use a different model family from the passes when you can.
6. **Admit.** `gold_labels.py add` for new documents; `add --missing-fields` for new fields on
   documents the catalog holds. Then `gold_labels.py check` and `gold_labels.py overlay`.
7. **Archive.** `data/labels/repair-artifacts/v93-<YYYYMMDD>-<round>/` with a README, `INDEX.json`
   (sha256 of every file and which admission command consumed it) and every pass, dispute and
   review file. Keep raw passes and admitted projections distinct; report populated scoring
   targets, absences, holds, value changes and evidence-only corrections separately.
8. **Catalogue.** After the release rebuild, `scripts/mislabel_catalogue.py` rewrites
   `reports/labels/mislabel-catalogue.md` and its `.json`; a new pattern gets a repair (a brief rule or a
   `validate` convention flag with a test) or an open reason.

## 4. Advance into production truth

Rebuild the derived files in this order. Each one hashes the one before it, so a file built
early pins stale bytes (hosted tests catch each case).

1. **Rebuild the subclass registry** after any catalog admission or `LABELING_GUIDE.md` edit,
   once `gold_labels.py overlay` has run:
   `.venv/bin/sandbox schemas build` and `.venv/bin/python scripts/build_subclass_fields.py`.
   The registry (`config/extraction/subclass_schemas.json`) records the near-gold overlay, interim
   overlay and guide sha256, and `subclass_extraction_fields.json` records the registry's sha256;
   a stale registry fails `test_subclass_schemas.py`. The build reads the corpus, so pull it
   first (`sandbox datasets pull`, network, no spend). Any byte edit to the guide, prose included,
   needs this rebuild. In a git worktree, `sandbox` imports the main checkout: run
   `env PYTHONPATH=src .venv/bin/python -P -m mailroom_sandbox.cli schemas build` instead.
2. **Rebuild the judge reference pool** after any catalog change:
   `.venv/bin/python scripts/build_judge_reference_pool.py`. It is built from the interim and
   near-gold overlays; a stale pool fails hosted `test_judge_references.py`.
3. **Rebuild the release last:**
   `.venv/bin/python -I reports/datasets/mailroom-dataset-v9.3-label-repaired/build_label_repaired.py --out <new dir>`.
   Replace the committed outputs. `summary.json` `values_moved_by_reviewed_precedence` must be
   empty or explained. Its `inputs_sha256` records the registry's bytes, so a release built before
   the registry pins stale bytes (`tests/test_label_repaired_builder.py` checks them). Offline, set
   `HF_HUB_OFFLINE=1` and `HF_HUB_CACHE` to a cache holding the pinned ground-truth metadata.
4. **Re-measure:** `label_eda.py summary` and `focus` on the new release; quote the gain in the
   PR.
5. **PR** with the template, Critical regressions filled, and focused tests
   (`-n 0 --no-cov` on `tests/test_gold_labels*.py`, `tests/test_label_eda.py` and the
   release-builder and staging tests touched). Hosted CI must be green.
6. **Stage a cut** only when the owner asks: `scripts/stage_label_overlay.py` into a
   mailroom-issues checkout, a new pin entry in `config/staged_overlays.yaml` (never edit an
   existing one), then `scripts/pull_staged_overlay.py --version 9.3.1-rc.N --root <scratch>` to
   verify.
7. **Advance slices** in a separate PR, only after the cut's commit is on mailroom-issues main
   by a merge commit.

## Rules that bite

- Near-gold is machine truth (`use_as_truth: false`) and silver, like every reviewed, interim
  or staged label. Gold comes only from a signed gold gate round (ADR-0003): never call any other
  label gold, and never write a person's initials into a sign-off queue.
- Ordinary EDA reads the merged release; production applies its pinned staged cut. Compare both:
  stager-only fixes (rc.16's, for example) do not rewrite the catalog. Read the pins in
  `config/staged_overlays.yaml` (the newest is `9.3.1-rc.19` as of 2026-12-03) instead of
  copying an old campaign's cut, queue counts or targets.
- Use restored text for correspondence headers and intent. Keep whole display names, exclude
  repeated primary recipients, and hold garbled identities. SHF-019 does not hide intent learned
  from a header that an older run never saw.
- Check `target_fields` and the applicable validation/schema path: correspondence intent uses
  interim review, and insurance fields have no ordinary catalog target path yet. Do not expand
  a batch merely because a field exists at runtime.
- Apply the guide's contract checks: source-bound aliases/roles, actual signatures, separate
  agreement/effective/expiration dates, whole-consideration scope and complete notice conditions.
  An unsupported or ambiguous value is held, not automatically a documented absence.
- Never edit `vendor/`, `data/cache/` or `data/runtime/` by hand. Scoring changes are SHF hotfixes
  in `src/mailroom_sandbox/scoring_hotfixes.py`, with a row in `docs/scoring-hotfixes.md`.
- Never launch paid or live work to measure a round. Rescores of finished runs are offline.
- `add` never rewrites a record. Fix an existing label with a `review` line that names what it
  `supersedes`. When `data/labels/review/decisions.jsonl` settled that record, append the line to
  `decisions_supersede.jsonl` too (`tests/test_label_review_decisions.py`).
- No `claude.ai` links, session trailers or "Generated with Claude Code" footers in commits or PR
  text.
- Report what each round admitted, held out and left unresolved, with the commands that showed it.
