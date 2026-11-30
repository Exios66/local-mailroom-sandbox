# Recent main repairs and rc.16 integration audit

## Summary

Checked on 2026-11-30 against `main` at `d6c4885e700f4b14a4151ef921fc7c70a2ebfe83`,
which matched the remote branch at audit start. The scope is the 38 first-parent changes from
`25caf956` (SHF-020, #482) through `d6c4885e` (rc.16, #525). The advertised scoring,
routing and core wiring repairs are present and pass the focused checks below. This is code,
configuration and deterministic integration evidence; it does not establish improved live
quality, review rate, latency or cost.

One integration defect remained: label EDA still treated contract entity labels as secondary
`unit` work after SHF-021 made them drive the headline and gate. The accompanying patch ranks
those gaps as `gate` work and directs sparse entity-labelled contracts to missing entity fields.
CUAD-only rows retain their CUAD diagnosis. No scoring hotfix, vendor pin, label cut, run lock,
model route, spend cap or gate threshold is changed.

## Changes

The repair sweep followed implementations and their callers, rather than treating merged titles
as proof:

| Repair surface | Current behavior and verification |
| --- | --- |
| SHF-020 / SHF-021 (#482, #484) | Entity-labelled mergers and contracts use schema headlines; MAUD and CUAD remain secondary. Unit-only rows retain their original basis. Scorer, gate counts and miss diagnosis agree. `test_scoring_hotfixes_shf020.py`, `test_scoring_hotfixes_shf021.py`, `test_gate_causes.py`. |
| SHF-022 / SHF-023 / SHF-024 (#486, #489, #508) | Repeated subsidiary jurisdictions fold without forgiving a different jurisdiction; scoring stays off the provider network; a duration stated in the CUAD span receives credit without accepting the wrong initial or renewal period. Corresponding `test_scoring_hotfixes_shf02*.py` files pass. |
| Long inputs and mergers (#486, #487) | Group and gap-read schemas have structured-output titles/descriptions. Long head reads, actual clause headings versus contents entries, and missing-section handling are covered by `test_merger_extract.py`, `test_merger_reads_hotfix.py`, `test_merger_sections.py`, `test_long_document_head.py`. |
| Floors, confidence bands and overrides (#490, #492, #493) | Insurance's archive floor remains authoritative; effective model overrides cannot hide behind a calibrated route; node-specific bands do not move unrelated gates. `test_archive_floor.py`, `test_routing_calibration.py`, `test_arbiter_floor_route_differential.py`. |
| HF-038 / HF-039 / HF-040 / HF-041 (#501, #504, #507, #510, #516) | Judge-first routing preserves recoverable floor retries; both verification methods receive class guidance and field contracts; settled reviews skip only verification that cannot recover them; per-class judge controls and lock isolation remain intact. Dedicated judge, settled-floor and configuration tests pass. |
| Retry and call limits (#502) | Billed failed documents are not restarted by default; zero-call failures can retry; counts span attempts. Production governor caps remain 20 calls, 24 for mergers. `test_pipeline_concurrency.py`, `test_production_slices.py`, graph routing matrix. |
| Runtime field guidance (#512) | All five classes select guide descriptions for retained subclass fields; curated descriptions and corporate entity extensions reach the specialist and judge. `test_schema_guide.py`, `test_corporate_extraction.py`, `test_subclass_extraction.py`, `test_subclass_schemas.py`. |
| Reporting and floor (#491, #495, #500, #506, #514) | Reports retain run identity and API serving metadata; retry benefit, yield and spend stay separate; traces preserve review causes, classification decisions and staged-label provenance. Report, gate, node-trace and floor regressions pass, including the 71-check floor self-test. |
| Freshness and portability (#498, #515) | Older cuts/text and stale code require explicit reproduction opt-outs. Machine paths remain guarded. `test_launch_gate.py`, `test_portable_paths.py`. |
| Prompt and experiment configurations (#488, #494, #496, #499, #507, #513, #516, #519) | Production selects contract condensed v3 and insurance condensed v3; insurance v7 remains a candidate. Paired configs and the 200-document core draw validate. These checks do not promote an unmeasured candidate or certify a planned comparison. |
| Label repairs and promotion (#503, #505, #509, #521–#525) | Exact cache bytes, header-text lineage, party and recipient repairs, withdrawn dates, production selection and scoring are verified below. |

All 40 registered pipeline hotfixes report `applied`; all 23 scoring hotfixes report `current`.
The active Dojo source is the vendored `0.30.1` package at `7d69bbda9d1f2bfee1e3d78b5bca0a97dcb8df1e`.
The pipeline snapshot remains `8cebcd86521755a8b77502f7c1e22609ef19ae21`.
These are source identities, not claims about the latest published release.

## Validation

### Actual rc.16 cache and source

The local rc.16 cache was initially absent. The supported pull command installed the exact
pinned cut; it did not refresh vendor files or alter pins. The cache source is mailroom-issues
`82307717f3e95852c3df14ff7a3e2f878519c792`, merged in
[cache PR #259](https://github.com/LLM-Mailroom-Services/mailroom-issues/pull/259) as
`564f9bb5c82da83fbc53962e325677d95b588f77`.

- Manifest: `fc25e8544687a7f0183e08152764b8978ce51b3f300c388621954955f77fa9d5`;
  all 16 manifest-bound files verify.
- Source: the exact four cached dataset shards at the production text revision
  `cb1e8c988bfd14bd2c6b425d0250a29ab391e8ea`, fetched with `hf download --revision`.
  Normalization checks their document text hashes.
- Application: 3,302 source documents, 3,301 overlay records, 22,004 applied delta fields,
  1,132 Hub overrides and **zero stale rows**. Applied delta fields are not total corpus coverage.
- Rc.15 comparison: exactly 73 label cells change: 45 contract party lists, 24 correspondence
  additional-recipient lists and four effective dates. All four withdrawn dates remain empty
  after application; the overlay does not restore them from Hub truth.
- Runtime field audit: no populated scored overlay field lacks its applicable request-schema
  property after SHF-013's reviewed subclass corrections. Annotation metadata, subclass labels,
  CUAD/MAUD auxiliaries and intentionally unscored filing metadata are separate consumers.
- `sandbox schemas build --check`: zero mismatches; 63 pending-annotation fields repaired to
  scored, with six labelled fields the Dojo marks not applicable reported explicitly.

The real preparation path, supplied the already-cached immutable shards, reproduces all five
production draws under both cuts. No live run directory or frozen lock is written:

| Draw | Rows | Ordered IDs rc.15 versus rc.16 | Documents with changed truth |
| --- | ---: | --- | ---: |
| 100 | 100 | Identical | 1 |
| 200 core | 200 | Identical | 8 |
| 250 | 250 | Identical | 1 |
| 500 | 500 | Identical | 6 |
| Full | 3,085 | Identical | 63 |

The three Modal-host twins select the same rc.16 cut and differ only in their expected host/id
settings, as checked by `test_production_slices.py`.

Five bounded probes use actual overlaid rows and **synthetic exact-truth predictions** through
`eval.runners._score_pipeline_extraction`. They are integration checks, never model evidence.
Corrupting one scored field lowers each headline:

| Class | Corrupted field | Exact-truth headline | Corrupted headline |
| --- | --- | ---: | ---: |
| Contract | `parties` | 1.0 | 0.9091 |
| Corporate record | `certifying_officer` | 1.0 | 0.9106 |
| Correspondence | `additional_recipients` | 1.0 | 0.8571 |
| Insurance claim | `claim_number` | 1.0 | 0.9375 |
| Merger agreement | `parties` | 1.0 | 0.8750 |

On the restored correspondence text, sender, recipient and communication date remain in the
scored field set. The old v9.3-text probe appropriately excluded unseen header truth instead.
Label improvements affect evaluation and field guidance; blind-routing tests ensure expected
labels are not handed to the graph as model answers.

### Regression evidence

Five focused single-worker, no-coverage pytest batches pass: **1,342 passed, 6 skipped**.
The skipped tests require a normalized corpus JSONL cache that this checkout did not have;
the independent pinned-parquet preparation check above verifies the actual draws. Batch evidence
is retained under `data/runtime/agent-tasks/repair-audit-20261130/`:

- `scoring-label-tests.log`: 170 passed, 4 skipped; SHF-020–024, staging, application and slices.
- `routing-wiring-tests.log`: 474 passed; judges, floors, environment switches, concurrency and schemas.
- `functionality-tests.log`: 389 passed, 1 skipped; graph matrix, mergers, traces, reports and gate.
- `audit-fix-tests.log`: 251 passed, 1 skipped; EDA repair, hotfix fingerprints, retry benefit and floor.
- `preflight-tests.log`: 58 passed; launch freshness, routing calibration and portable paths.
- `floor-selftest.log`: **71/71 pass**.

After the documentation corrections, a final EDA/docs-drift/portable-path batch passes
**39 tests, 1 skipped** (overlapping earlier coverage). Ruff, Markdown lint and `git diff --check`
also pass. The remote main SHA was rechecked at handoff and remains `d6c4885e`.

Each pytest invocation names those test files and uses `-n 0 --no-cov`. Exact commands and
credential-free evidence references are retained in the task handoff. The rc.16 metadata/probe
and draw scripts are retained there as `mailroom_rc16_audit.py` and `mailroom_rc16_draw.py`, with
`rc16-evidence.json` and `rc16-draw-evidence.json` containing their results and ordered-ID digests.
No full local suite, coverage sweep, mock campaign or paid run was launched.

All six CircleCI status contexts pass on the audited base SHA: lint, checks, test,
notebook-regressions, coverage and no-session-links
([workflow](https://app.circleci.com/workflow/2f464532-9a5a-4747-8d78-d5d6816c599f)).
A separate [Dependabot updater job](https://github.com/Exios66/local-mailroom-sandbox/actions/runs/46436299277)
failed during `update_files`; this is not a passing updater check and remains outside this patch.
Hosted checks have not run on the accompanying uncommitted audit correction.

## Critical regressions

The patch extends regression 32's guard: `test_focus_prioritizes_missing_entity_labels_even_with_many_cuad_categories`
uses the real gate counter to show that many CUAD categories cannot conceal sparse entity truth.
The existing EDA tests preserve corpus/overlay refusal and CUAD-only fallback.

Rows 1 and 27: actual cache application and runtime-schema audit find no empty-truth substitution
or missing populated request fields. Row 2: both-cut ordered-ID checks preserve selection.
Row 3: no labels are admitted, tuned or promoted; the schema audit only checks existing published
properties. Rows 4–7: routes, budgets, source selection and credentials are unchanged; current
hotfix fingerprints and dedicated routing regressions pass. Row 8: synthetic probes are labelled
as such. Row 9: no resume or historical artifact is changed. Row 10: cached preparation and
regressions make no model calls; explicit cache retrieval is recorded separately. Row 11: gate
thresholds and the hosted coverage requirement are unchanged. Other rows are not changed by the
EDA prioritization patch; the related recent repair surfaces are included in the sweep above.

## Docs

Corrected the EDA guide, near-gold skill and playbook to reflect SHF-021. Corrected the current
API-eval example in `AGENTS.md` from rc.10 to rc.16, the gate module overview, and the production
runbook's all-five-class schema guidance. Historical experiment reports and immutable cuts remain
unchanged. Instruction checks used current schemas, configs, pins, vendored source metadata and
the source revisions above on 2026-11-30.

## Risks / follow-ups

The repair series is integrated, but live acceptance remains open for judge-first/class/field
contract changes, all-class schema guidance and the insurance v7 candidate. The earlier r3
results remain evidence of failures, not proof that the repairs improve them. A newly authorized
comparison needs fresh locks, the pinned restored text and rc.16, unchanged gates, and human
spend initials. This audit does not authorize or launch it.

Rc.16 intentionally leaves four unsupported dates unlabelled and queues eight garbled header
names rather than inventing repairs. Existing locks retain their approved cuts. The EDA reads
the committed merged release for ordinary coverage; production preparation uses the staged cut,
so stager-only withdrawals can differ from ordinary EDA coverage. Use the production gate and
locked prepared rows for exact acceptance denominators.

## 2026-11-30 labeling guidance follow-through

Reconciled the labeling guide, campaign playbook, pass template and canonical near-gold skill
against the rc.13 source/pre-promotion audits, header alignment, intent review, held-absence
review, CUAD/MAUD ownership findings and rc.15/rc.16 stager repairs. The update distinguishes
absence from unread or ambiguous evidence; binds roles, dates and amounts to the requested fact;
requires complete, source-supported identity lists; and carries risk-triggered agreement review
into new campaign briefs. A parser check is identified as parser agreement, not a second read.

Campaign manifests now name dev/calibration scope, exact text and split identity, targets,
guide/schema/overlay hashes, admission rule and output layer. Heldout manual tuning remains
excluded. Existing-field repair, missing-field expansion and interim intent review have distinct
paths; runtime fields without a catalog admission path do not become targets by documentation.
Legacy header bindings do not authorize `add --missing-fields` to bypass exact source checks.
The playbook distinguishes merged-release coverage from stager-only repairs and requires an
explained delta for deliberate withdrawals, not a blanket assertion that a cut removes no cells.

Regenerated both schema artifacts and rebuilt the release from the already-cached v9.3 source
JSONL (`8a5f0ce26067cef4fa958f5aa53035d6dbd63d0eba9455b3c1f8b5ab509ad45f`) and pinned metadata.
Every non-guide field-list property is identical to the audited base, and all three release CSVs
are byte-identical. Only guide text/hashes, derived registry identity and the release summary's
registry-input hash change. The release README's current figures now match its summary:
45,821 / 50,233 labelled target cells (91.2%), 4,411 unlabelled and one disputed. This is merged
annotation coverage, not rc.16 scored-field coverage or a model measurement.

SHF-018 correctly became stale when guide text changed inside its fingerprinted `classes`
payload. After the non-guide equivalence check, its existing target pin was revalidated from
`96dfcbec…` to `42b5b2f9…`. The target, scope and scoring behavior remain unchanged; the guard is
not weakened. New schema and hotfix identities require appropriately fresh run locks. Existing
locks and immutable staged cuts are preserved.

Validation: 526 focused tests pass across label admission/review, subclass schemas and field lists,
curated guidance, release rebuilding, staging, SHF-018 equivalence/fingerprints and contract/merger
headlines. Generated checks and the unchanged judge reference pool verify. All 40 pipeline and
23 scoring hotfixes pass the offline check. Ruff and Markdown lint pass; local reference/anchor
checks and byte comparisons are retained in
`data/runtime/agent-tasks/label-guidance-20261130/` with exact commands and source-diff identity.
Critical regression rows 1, 3, 7, 9, 15, 25–28 and 32 apply: schema/target guards, split restrictions,
current hotfix checks, untouched historical locks and label CSVs, actual reviewer provenance and
unchanged money/field scoring gates cover the update. No labels were admitted or altered, no cut
was staged, and no live run was launched. Hosted CI for this local patch remains unverified.

Open default-selection work (#528, head `0877cdd2` when checked) is separate and has not been
imported into this branch. Recheck its current state and overlapping documentation before a PR
handoff. Existing source-review and owner holds remain open; this guidance update does not claim
to resolve them or to have source-audited a new campaign.

Final artifact verification after the last prose edit: 82 focused schema, field-list, release
and hotfix-fingerprint tests pass (overlapping the 526-test batch); catalog integrity reports
`ok`, all three CSVs remain byte-identical, and 31 local reference/anchor checks pass.
