# Near-gold label playbook

> **Read first (2026-12-03).** What counts as gold has changed: a label is gold only after a signed gold gate round, and everything else, near-gold included, is silver ([ADR-0003](../adr/0003-gold-and-silver-labels-and-the-gold-gate.md)). This page was checked against that record and the current scripts on 2026-12-03; where they differ, the record wins.

This is the orientation page for an agent joining the long-running label expansion and repair
campaign. It covers how a near-gold label is verified, how it advances into production truth,
the quick commands that show where the data stands, and how to pick the next targets. The
skill [`near-gold-labels`](../../.cursor/skills/near-gold-labels/SKILL.md) is the short
checklist version of this page.

Every label this page produces is **silver**. The names `gold_labels.py`, `data/labels/gold/` and
`gold-overlay` are historical: they hold near-gold records, which are silver until a signed gold
gate round passes them (see [Truth policy](#truth-policy)).

Detailed rules live elsewhere, and this page links to them instead of repeating them:

| Topic | Authority |
| --- | --- |
| How to write a label: ground rules, submission format, gate checks, fields per class | [Labeling guide](LABELING_GUIDE.md), read with its [corrections](LABELING_GUIDE_ERRATA.md) |
| The brief handed to each label or check pass | [Pass brief template](PASS_BRIEF_TEMPLATE.md) |
| Coverage, gaps, row pulls and focus lists | [Label EDA](../label-eda.md) |
| The merged release every staged cut is built from | [Label-repaired release README](../../reports/datasets/mailroom-dataset-v9.3-label-repaired/README.md) |
| Staged production cuts, pins and truth precedence | [Staged label overlay](../staged-label-overlay.md) |
| Scoring fixes that read the labels (SHF-013 subclass corrections, SHF-019 header truth) | [Scoring hotfixes](../scoring-hotfixes.md) |

## Campaign contract before dispatch

Start a new manifest for each repair or expansion campaign. Record the checkout commit,
guide/schema/overlay hashes, exact corpus revision and text hashes, split-assignment hash,
selected document IDs, assigned `(doc_id, field)` keys, scoring role, review/admission rule and
intended output layer. Do not reuse an earlier round's queue size as the current work list.

- **Dev first.** Fix unscorable documents and open scored fields on dev before calibration.
  Calibration is a separately reported scope, and labels or thresholds learned there are in-sample.
  Do not read or manually label heldout text for tuning. Deterministic heldout builder repairs,
  such as the separately scoped CUAD proposal, require their own fixed-rule review and impact
  record; a dev labeling brief does not authorize them. Pool documents are not automatically dev.
- **Expansion versus repair.** An open missing field uses independent passes and `add` or
  `add --missing-fields`. A known field, a mistaken absence or an existing incomplete list uses
  `review` with the applicable superseding decision; never disguise a correction as a new gap.
- **Truth layer and text.** Ordinary EDA reads the committed merged release, while a production
  draw applies its pinned staged cut. The newest pin on 2026-12-03 is `9.3.1-rc.19`
  (mailroom-issues `d78b29b7`, cut from the release at sandbox `bf63fc84`), which the eight
  production slices select; read `config/staged_overlays.yaml` and the run lock rather than
  assuming it stays newest. Stager-only repairs, such as rc.16's party, recipient and date
  repairs, do not rewrite the catalog or the release.
  Compare the candidate cells against both layers before planning work or quoting coverage.
- **Current target path.** Check `gold_labels.target_fields`, the reviewed subclass and request
  schema before writing batches. Correspondence intent repairs use the interim review path;
  insurance fields are not current `gold_labels.py` targets. A runtime field's existence alone
  does not make it a supported catalog target. Propose a tested admission/schema extension first.
- **Header text.** New correspondence header and intent work reads
  `FAMILY_HF_TEXT_REVISION` (`cb1e8c98` at this check), not the headerless v9.3 text. Record both
  the text actually read and any legacy binding retained by the supported lineage-aware review.
  Lineage permits old-to-restored compatibility; it is not evidence that a new header-derived
  label was visible to an old model run. SHF-019 does not remove header-dependent intent.

## Repair lessons and admission checks

Use these lessons in the label, check and review briefs. Passing an automated gate establishes
structural/evidence validity, not the correct identity, field scope or complete list.

| Evidence | Rule carried into future campaigns |
| --- | --- |
| [rc.13 contract pre-promotion audit](../../data/labels/repair-artifacts/v93-20261128-rc13-contract-full-slice/README.md) | Review role-to-party binding, actual signatures, current-agreement dates, complete notice conditions and consideration scope. A nearby word or amount does not establish the requested fact. Withdraw an unsupported value rather than turn uncertainty into an absence. |
| [Source audit](../../data/labels/repair-artifacts/v93-20261128-rc13-source-audit/README.md) | Replay text hashes, stored evidence offsets, the admission gate and catalog-to-overlay equality. Supply absence/default reasons when replaying, including routine urgency. A valid value with an offset bound to the wrong occurrence still needs an evidence correction. |
| [Subsidiary evidence repair](../../data/labels/repair-artifacts/v93-20261128-rc12-subsidiary-evidence/README.md) | Quote complete entries to distinguish a short legal name from a substring in another entity's name. Do not deduplicate distinct entities by substring. |
| [Header alignment](../../data/labels/repair-artifacts/v93-20261129-header-alignment/README.md) | A check parser agreeing with a label parser is parser agreement, not an independent source read. The round identified 68 agreed recipient cells with this limitation; include them as risk-based audit targets, not as newly verified reads. Check top-message identity, whole display names and every addressee. |
| [Intent repair](../../data/labels/repair-artifacts/v93-20261129-correspondence-intent/README.md) | Review proposed corrections even when both passes agree, contradictions of earlier reviews, and controls. Preserve the declared voting/confidence rule; hold review-only third values and protected manual labels rather than silently replacing them. |
| [rc.15/rc.16 stager repairs](../staged-label-overlay.md) | Count each contracting party once only when identity is source-supported; rejoin comma-split header names, remove repeated primary recipients, and hold garbled names. Effective dates need their own support, never a copied expiration date. |
| [Held absence review](../../data/labels/repair-artifacts/v93-20261128-held-absence-fable-review/README.md) | Agreement by additional models cannot clear a human sign-off gate. A reviewed absence over competing populated truth remains queued until the required owner decision. |
| [CUAD/MAUD source-answer findings](../../data/labels/repair-artifacts/v93-20261129-cuad-maud-handoff/README.md) | Verify answer ownership, full-document identity and per-question mapping before reuse. Duplicate text can carry another agreement's answers; external example splits do not establish our document-level dev/heldout boundary. Unimplemented proposals are not admitted truth. |

Before admission, source-review all disputes and risk-triggered agreements: changed protected
truth, blank or redacted templates, weak/ambiguous evidence, low confidence, parser-only checks,
same-text disagreements, and values that are components of a larger schedule or record bundle.
Include a declared sample of ordinary agreements and controls. Keep the review results and
remaining holds in the manifest; do not report an unaudited round as fully source-verified.

### Mislabel catalogue

[`reports/labels/mislabel-catalogue.md`](../../reports/labels/mislabel-catalogue.md) (and its
`.json`) lists every label failure pattern the review and repair records show, per class,
subclass and field: the pattern, how many documents it hit, where the wrong label lived (Hub,
near-gold, interim, an earlier review or a builder rule), the workflow part that let it through
and its repair. It holds no document text or values. `scripts/mislabel_catalogue.py` builds it
from the committed records; rebuild it after a round changes the catalog, the review files or the
release, and `--check` fails when it is stale.

```bash
.venv/bin/python scripts/mislabel_catalogue.py           # rewrite the two files
.venv/bin/python scripts/mislabel_catalogue.py --check   # exit 1 when they are stale
```

What it changed in this workflow:

- The pass brief's [field rules](PASS_BRIEF_TEMPLATE.md#field-rules-from-the-mislabel-catalogue)
  carry one precise instruction per core-field pattern; copy them into every brief.
- `gold_labels.py validate` prints convention flags (`party_role_words`,
  `signatory_not_party_signer`, `list_repeats`, `generic_addressee`, `closed_vocabulary`) that the
  token gate lets through, on bare-bones fields only. A pass resolves each flag or explains it; a
  reviewer reads every explained flag.
- Every single-pass label and every agreement the gate could reach by token matching alone gets a
  source review before admission: the catalogue's largest near-gold rejections were single-pass
  contract cells and parser-agreed header fields.
- Reviewers read the text revision the brief names (for correspondence, the restored header). The
  catalogue's largest reviewed pattern is an earlier review that confirmed headerless values.
- Conventions that a consensus vote or an owner ruling settled are listed in the guide's
  [corrections](LABELING_GUIDE_ERRATA.md#conventions-settled-by-review).
- Open patterns (builder-rule values a reviewed label overruled, held labels a vote settled one
  by one, and interim cells the audit marked only as a wrong value) are listed in the catalogue's
  "Open patterns" table for the owner.

## Truth policy

- **Tiers ([ADR-0003](../adr/0003-gold-and-silver-labels-and-the-gold-gate.md)).** A label is
  **gold** only after it passes a signed gold gate round. The published Hub value is **ground
  truth**. Everything else is **silver**: near-gold, interim and reviewed labels (a model's review,
  or a person's outside a gate round), every staged rc cut, and any label made after rc.19 that
  has not passed a gate. Never call a label gold in a report, figure, PR or release note unless it
  passed a gate round.
- Where the Hub v9.3 ground truth is faulty or missing, reviewed, near-gold and interim labels are
  the working truth that scoring reads. The repairs reach production now through the staged
  overlay; the next official release (v10) adopts them. Being the working truth does not make
  them gold.
- Near-gold labels are machine labels (`use_as_truth: false` in the catalog). Only a signed gate
  round makes one gold, and an agent never writes a person's initials.
- Every label is bound to its document's text by `content_sha256` and to the dataset revision
  (`ff4ca546…` for v9.3). A label whose text changed does not apply.

## The lifecycle at a glance

```text
 1 orient      label_eda.py summary / focus            where production truth is thin
 2 target      label_eda.py queue --tier gate ...      the exact open cells, as a queue
 3 batch       gold_labels.py batch                    document text + target fields
 4 two passes  label pass + check pass (independent)   submission JSONL, never committed raw
 5 validate    gold_labels.py validate                 quote, date and money gate
 6 disputes    gold_labels.py disputes + review file   a reviewer settles disagreements
 7 admit       gold_labels.py add [--missing-fields]   catalog records become near_gold
 8 archive     data/labels/repair-artifacts/<name>/    every pass, review and sha256
 9 rebuild     registry, judge pool, then the release  derived files, the release last
10 stage, pin  stage_label_overlay.py + pin entry      a new rc cut in mailroom-issues
11 advance     slice configs select the new cut        only after the cut lands on its main
```

Steps 1 to 9 happen in this repository, on a feature branch, and end in a PR. Step 10 writes
into a mailroom-issues checkout and needs the owner's go-ahead to push there. Step 11 is a
separate PR after the cache commit is on mailroom-issues main.

## Quick commands: get acquainted with the data

All offline, read-only and free. Run them from the repository root. In a git worktree whose
`.venv` links to another checkout, prefix `PYTHONPATH=src` and use `python -P` so the worktree's
own `src` is imported.

```bash
# where truth stands, per class and tier, and which source won each labelled cell
.venv/bin/python scripts/label_eda.py summary
.venv/bin/python scripts/label_eda.py summary --split dev

# the ranked work list: unscorable documents first, then gate gaps, suite gaps, human queue
.venv/bin/python scripts/label_eda.py focus --split dev
.venv/bin/python scripts/label_eda.py focus --slice slice-0100      # what production scores first

# completeness below 95%, by subclass and field
.venv/bin/python scripts/label_eda.py coverage --class corporate_record --by subclass,field \
    --tier gate --below 0.95

# open gate cells grouped by class, subclass and field
.venv/bin/python scripts/label_eda.py gaps --split dev --tier gate --top 20

# one document: every cell, its votes and evidence, and the raw near-gold and interim records
.venv/bin/python scripts/label_eda.py doc DOC-15b2776e13be1937

# cells a human must settle, and values the reviewed-over-Hub rule chose
.venv/bin/python scripts/label_eda.py rows --needs-human --votes --format json --out data/runtime/eda/needs-human.json
.venv/bin/python scripts/label_eda.py rows --rule reviewed_over_hub --conflict --votes --limit 20

# catalog integrity (the near_gold invariant)
.venv/bin/python scripts/gold_labels.py check
```

`--slice` needs the cached corpus (`.venv/bin/sandbox datasets pull` downloads it once: network,
no spend); every other command reads only committed files. The [Label EDA page](../label-eda.md) lists every filter and
more recipes.

## Choosing the next targets

Label only what moves a production number. `label_eda.py` gives each cell a tier:

| Tier | What it is | Priority |
| --- | --- | --- |
| `gate` | A field of a gated class (contract, corporate record, correspondence, insurance claim) that counts toward `min_labelled` and the headline, including contract entities and corporate subclass fields | First |
| `unit` | Auxiliary contract CUAD fields; an entity-labelled contract uses its schema headline (SHF-021), and a CUAD-only row keeps CUAD F1 | After `gate` |
| `reported` | A merger field (merger is reported, never gated) | After `gate` |
| `unscored` | A field nothing scores, a templated field the gate drops, or a field the subclass registry marks `not_applicable` | Never |

Then rank within the tier:

1. **Unscorable documents** (`focus` section `1_unscorable_docs`): gated documents below
   `min_labelled` stated labels. Each label there adds a scored document.
2. **Production slices before splits.** `--slice slice-0100` first, then `slice-0250` and up.
3. **Dev before calibration.** Never label `heldout` documents for tuning; calibration labels are
   in-sample for calibration and must be reported as such.
4. **Fields with many open cells in one subclass**, so one brief covers a whole batch.

Known traps:

- A contract with an empty CUAD map is scored on its field labels (SHF-016). Production slices
  draw it once it has at least `dataset.task_gt_min_field_labels` field labels after the slice's
  label overlay (#459), so entity labels on it can bring it into production. `focus` counts it
  that way. SHF-021 also makes an entity-labelled contract use its schema headline when CUAD is
  present. The EDA tiers contract entity fields `gate`, under `2_gate_gaps`.
- The reviewed subclass (SHF-013, `data/labels/review/subclass_corrections.jsonl`) decides which
  fields a corporate document has. `label_eda.py --subclass` and `gold_labels.py` both use it.
- `gate_labelled` in the EDA output is computed before the SHF-015 and SHF-019 drops, which can
  only lower it. A document just above the bar may still be unscorable in production.

## Running a labeling round

### Build the queue and batches

`focus --ids-out` writes the document ids with open gate work. For a precise queue, write the
full queue for the corpus, then narrow it to one line per document carrying exactly its open
(unlabeled or disputed) fields. `--out` creates `data/runtime/gold/` if it is missing.

```bash
.venv/bin/python scripts/gold_labels.py queue --corpus <pinned corpus dir> --revision <revision> \
    --out data/runtime/gold/queue.jsonl
.venv/bin/python scripts/label_eda.py queue --queue data/runtime/gold/queue.jsonl --split dev \
    --class corporate_record --tier gate --out data/runtime/gold/focus-queue.jsonl
```

A queue line is
`{"content_sha256", "doc_class", "doc_id", "fields": [...], "filename", "revision", "subclass"}`.
`label_eda.py queue` keeps each document's other keys from the full queue, and names any
document with open cells that the full queue lacks. Then cut batches:

```bash
.venv/bin/python scripts/gold_labels.py batch --queue data/runtime/gold/focus-queue.jsonl \
    --corpus <pinned corpus dir> --doc-class corporate_record --size 10 \
    --max-batch-chars 400000 --out data/runtime/gold/batches
```

The corpus directory holds the `ground_truth_{train,test}.parquet` and `default_{train,test}.parquet`
files of one revision. Batches carry document text: keep them under `data/runtime/` (gitignored)
or a scratch directory, never in a commit.

For a contract round, cut the label batches a second time with `--cuad-pointers` (into their own
`--out` directory). Each document entry then gains `pointers`: for each of its fields that CUAD
annotated, the CUAD category and the character offsets of each span, kept only where the span sits
verbatim at its offsets. Pointers say where to read first. They are not values or quotes, a
category can be broader or narrower than the field (CUAD `Expiration Date` often states a term,
not a date), and a field without a pointer can still be present. Cut the **check** batches without
the flag, so the check pass stays an independent reading.

```bash
.venv/bin/python scripts/gold_labels.py batch --queue data/runtime/gold/focus-queue.jsonl \
    --corpus <pinned corpus dir> --doc-class contract --size 6 --cuad-pointers \
    --max-batch-chars 400000 --out data/runtime/gold/batches-label
```

### Dispatch two independent passes

Each batch gets a **label** pass and a **check** pass by separate agents. Fill in the
[pass brief template](PASS_BRIEF_TEMPLATE.md) once per round and give each agent only its role,
batches, batch name, output file and private work directory.

- **Independence is enforced.** `build` and `add` refuse a check identical to its label, the same
  file in both roles, and a label and check with the same batch and content. Never let a pass
  see the other's output or share a scratch directory: a pass that may have seen its check is
  withdrawn and relabeled.
- **Batch names** follow `<campaign>-g<NN>-<label|check>`, for example `corp-gate-dev-gA-label`.
- **Long documents** (over about 40,000 characters) are read head plus tail plus a search for the
  field anchors. Group them in their own batches so the short ones finish fast.
- **CUAD pointers go to label passes only.** A contract label pass may get batches cut with
  `--cuad-pointers`; its check pass gets the same documents without them.
- Each pass runs `gold_labels.py validate` on its own file and fixes every gate failure before it
  reports.

### Validate, find disputes, review

```bash
C=<pinned corpus dir>
.venv/bin/python scripts/gold_labels.py validate --corpus $C --submissions label/*.jsonl check/*.jsonl
.venv/bin/python scripts/gold_labels.py disputes --corpus $C --label label/*.jsonl \
    --check check/*.jsonl --out disputes.jsonl
```

A reviewer, preferably a different model family from the passes, reads the source around each
disputed field and writes one review line per field (`accept`, `reject`, `correct` with an
`entry`, or `accept_check`), as in the guide's
[Review decisions](LABELING_GUIDE.md#review-decisions). The reviewer reads the same text revision
the passes were briefed on (for correspondence, the restored header) and the brief's
[field rules](PASS_BRIEF_TEMPLATE.md#field-rules-from-the-mislabel-catalogue), and reads every
`CONVENTION` flag a pass explained instead of fixing. Agreement can satisfy mechanical
admission, but does not waive the risk-based source review above. Reviewers read surrounding
source and the requested field definition, not only candidate strings or token matches. Keep
each candidate's evidence with it; shuffle and anonymize candidates when practical to reduce
preference for a named model.

### Admit into the catalog

`$C` and `$REV` below are the campaign's declared corpus directory and full text revision,
selected before dispatch. Do not carry the v9.3 revision into a command that reads restored text.

```bash
# documents the catalog does not hold yet
.venv/bin/python scripts/gold_labels.py add --corpus $C --revision $REV \
    --label label/*.jsonl --check check/*.jsonl --review review.jsonl
# new fields on documents it already holds
.venv/bin/python scripts/gold_labels.py add --corpus $C --revision $REV \
    --missing-fields --label label/*.jsonl --check check/*.jsonl --review review.jsonl
.venv/bin/python scripts/gold_labels.py check
.venv/bin/python scripts/gold_labels.py overlay
```

`add` never rewrites an existing record; one collision refuses the whole call. Split the passes
into a new-document set and a missing-field set when a round has both. To fix an existing label,
use a `review` line with `supersedes`, not a second `add`. If the record was settled by
`data/labels/review/decisions.jsonl`, append the same line to
`data/labels/review/decisions_supersede.jsonl` too, and update that directory's README count. A
full catalog rebuild replays both files, and `tests/test_label_review_decisions.py` fails
otherwise.

`add --missing-fields` requires exact existing source identity; unlike `review`, it does not
accept a changed text hash through lineage. If a restored-text gap conflicts with an old catalog
binding, stop and scope a tested admission-path change or a separately valid repair. Do not
rewrite hashes, force an add, or drop known records to bypass the refusal.

A correction quoting the restored email header (correspondence `sender`, `recipient`,
`additional_recipients`, `communication_date`) is gated on the header-restored corpus: point
`--corpus` at the `ground_truth` and `default` Parquet of `FAMILY_HF_TEXT_REVISION`. `review`
accepts that text for a record read from the v9.3 text (`text_lineage`), and the record keeps its v9.3
`doc_sha`. A full `build` that replays such a line needs the same corpus. A header value also
belongs in `data/labels/review/interim_reviews.jsonl` (basis `original_header`), so the interim
and near-gold layers agree; see the
[header-alignment round](../../data/labels/repair-artifacts/v93-20261129-header-alignment/README.md).

### Archive the round

Copy every pass (raw and admitted), the disputes, the review file and a short README into
`data/labels/repair-artifacts/v93-<YYYYMMDD>-<campaign>/`, with an `INDEX.json` that lists each
file's sha256 and whether the admission command (`add`, `review` or interim review) consumed it.
Preserve raw field payloads and keep any admitted projection separately, with its own hash and
command. The README states what was admitted (populated and documented absences), how disputes
were settled, and what was held out and why. Report evidence-only corrections, value changes and
withdrawals separately, including which truth layers were updated or still disagree. The archive of
`v93-20261128-corporate-subclass-dev` is a worked example.

## Advancing labels into production truth

### Rebuild order

After `gold_labels.py overlay`, rebuild the derived files in this order: the subclass registry,
the judge reference pool, then the release. Each one hashes inputs the one before it writes, so a
file built too early pins stale bytes, and a hosted test catches it.

### Rebuild the subclass registry

The subclass registry records the sha256 of the near-gold overlay and of `LABELING_GUIDE.md`.
After any catalog admission or any edit to the guide, rebuild both registry files and commit them
with the change, or hosted `test_subclass_schemas.py` fails:

```bash
.venv/bin/sandbox schemas build                       # config/extraction/subclass_schemas.json
.venv/bin/python scripts/build_subclass_fields.py     # config/extraction/subclass_extraction_fields.json
.venv/bin/sandbox schemas build --check && .venv/bin/python scripts/build_subclass_fields.py --check
```

In a git worktree, `sandbox` imports the main checkout and writes there. Run
`env PYTHONPATH=src .venv/bin/python -P -m mailroom_sandbox.cli schemas build` from the worktree
instead.

A rebuild changes `subclass_fields_sha256`, so run locks written against the old registry refuse
to resume. Say so in the PR (Critical regressions row 9). When two open branches both touch the
catalog or the guide, the one that lands second rebuilds the registry again after merging.
The `classes` payload, including guide text, is also pinned by SHF-018. Run
`scripts/check_hotfixes.py` after regeneration. If it is stale, inspect the complete field-list
diff and revalidate the hotfix with its scoring regressions, updating its documented pin in the
same change. Never leave it disabled or relax the fingerprint to make a documentation change pass.

### Rebuild the judge reference pool

`config/judge/reference-pool-runbook-v2.jsonl` is built from the interim and near-gold overlays.
After any catalog change, rebuild it, or hosted `test_judge_references.py` fails:

```bash
.venv/bin/python scripts/build_judge_reference_pool.py
```

### Rebuild the release, last

```bash
.venv/bin/python -I reports/datasets/mailroom-dataset-v9.3-label-repaired/build_label_repaired.py \
    --out reports/datasets/mailroom-dataset-v9.3-label-repaired/generated-<YYYYMMDD>
```

Then replace the committed outputs with the generated set (see the release README). The summary's
`inputs_sha256` records the registry's bytes, so a release built before the registry pins a
stale hash. Offline, set `HF_HUB_OFFLINE=1` and point `HF_HUB_CACHE` at a cache that holds the
pinned ground-truth metadata. Before you commit, check:

- `summary.json` `values_moved_by_reviewed_precedence` is empty, or every listed move is
  intended and explained in the PR;
- the provenance diff changes only cells that were unlabeled or that a reviewed label now holds;
- `label_eda.py summary` on the new release shows the gain you expect.

The builder's vote rule (`reviewed_over_hub`): once a reviewed or near-gold source votes, the Hub
and the sources computed from it count for nothing; `cuad_span`, `interim_gate` and
`generated_rule` still count. A reviewed absence over a populated value, and independent evidence
that beats a reviewed label, go to `needs_human.csv` instead of being settled silently.

### Stage and pin a cut

`scripts/stage_label_overlay.py` writes the next `9.3.1-rc.N` into a mailroom-issues checkout from
the builder outputs at a named builder commit. Commit it there, then add a new entry to
`config/staged_overlays.yaml` (never edit an existing one) and verify a fresh pull:

```bash
.venv/bin/python scripts/pull_staged_overlay.py --version 9.3.1-rc.N --root <scratch dir>
```

Compare the new cut with the previous one: every added, removed, withdrawn or changed cell must
match the declared repair scope, with presence, evidence and source changes reported separately.
Protected reviewed, near-gold, owner or Hub values must not move without an explained review.
Rc.16's four unsupported date withdrawals show why an unexplained loss and an intentional
withdrawal cannot be treated alike. Recheck selected IDs/order, eligibility and minimum-label
counts against both cuts before claiming the same draw. The
[staged overlay page](../staged-label-overlay.md#cutting-a-new-version) lists everything the
stager validates.

### Advance the production slices

Only after the cut's commit is on mailroom-issues main and still reachable (a merge commit keeps
it; a squash does not). Then one PR moves the eight production slice configs, their test and the
runbook together. Existing run locks keep their cut, and a resume over a changed cut is refused.

## Verification checklist (before a PR)

- [ ] Every pass validates with no rejections, and each `CONVENTION` flag is fixed or explained;
      the two passes are independent.
- [ ] Every dispute has a review line; `gold_labels.py check` passes.
- [ ] Risk-triggered agreements and declared controls have source review; parser agreement is
      identified honestly. Stored hashes, quote offsets, value support and overlay equality are
      checked with the campaign's exact text and absence/default reasons.
- [ ] No heldout text was read or manually labeled for tuning; any separately approved fixed-rule
      heldout repair has its own impact record. Calibration labels are marked in-sample.
- [ ] The round is archived with sha256 values; no document text is committed outside the
      release's own outputs.
- [ ] Source reads, populated scoring targets and documented absences are reported separately;
      release coverage is not presented as staged-cut coverage or model performance. Catalog,
      interim, builder and staged-only changes have an explicit reconciliation record.
- [ ] The subclass registry is rebuilt (`sandbox schemas build --check` and
      `build_subclass_fields.py --check` pass) after any catalog or `LABELING_GUIDE.md` change.
- [ ] The judge reference pool is rebuilt (`build_judge_reference_pool.py --check` passes).
- [ ] The release is rebuilt last and reproduces the committed outputs, and no protected value
      moved without a reason in the PR.
- [ ] The mislabel catalogue is rebuilt after the release (`scripts/mislabel_catalogue.py --check`
      passes).
- [ ] Focused tests pass with `-n 0 --no-cov`: `tests/test_gold_labels*.py`,
      `tests/test_label_eda.py`, the release-builder and staged-overlay tests your change
      touches.
- [ ] The PR's Critical regressions section is filled (rows 1, 3, 15, 26 and 27 of
      [critical regressions](../critical-regressions.md) and CP-04 to CP-07 of the
      [campaign preparation regressions](../campaign-preparation-regressions.md) usually apply).
- [ ] No report, PR or release note calls a label from this round gold (ADR-0003).

## Never

- Edit `vendor/` to change scoring or truth handling. A scoring fix is an SHF hotfix in
  `src/mailroom_sandbox/scoring_hotfixes.py` with its row in the hotfix guide.
- Launch paid or live work (`sandbox run start`, `--real`, `--live`, Modal deploys) to measure a
  label round. Rescores of finished runs are offline.
- Call a near-gold, interim, reviewed or staged label gold (only a signed gold gate round makes
  gold, ADR-0003), or write a person's initials into a sign-off queue.
- Commit raw document text, batches or unreviewed scratch scripts. Any retained evidence helper
  must be portable, reviewed and listed in the artifact index; never carry a private scratch path.
