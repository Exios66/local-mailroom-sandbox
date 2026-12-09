# Numbering reservations for open work

Hotfix IDs (`HF-*`, `SHF-*`) and [critical-regressions](critical-regressions.md) row numbers are
identities: run locks record hotfix IDs, and PRs cite rows by number. When two open PRs pick the
same number, the second one to land would overwrite the first in `apply_hotfixes()` and in every
lock's `vendor_hotfixes` (an ambiguous lock), or cite the wrong row. This page assigns the numbers
open work uses, so the PR that lands second knows its number before it rebases.

`tests/test_docs_drift.py` guards the result on every head:

- `test_every_hotfix_id_is_registered_once`: no `HF-*` or `SHF-*` ID is registered twice;
- `test_critical_regression_rows_are_numbered_once_in_order`: rows run 1..N, each number once;
- `test_the_reservations_page_lists_every_registered_hotfix_range_it_reserves`: a range below that
  is registered on the head is marked landed, and an open range is not registered, for both
  vendor (`HF-*`) and scoring (`SHF-*`) hotfixes.
- `test_the_next_free_hotfix_ids_follow_every_registered_and_reserved_id`: the next free `HF-*` and
  `SHF-*` IDs below are one past the highest registered or reserved ID.

## Hotfix IDs

IDs need not be consecutive. A range keeps its number when it lands; an open PR whose current ID
collides takes the one assigned here.

| Range | Owner | Status |
| --- | --- | --- |
| `HF-020`–`HF-022` | #425 (and #439, which carries it): corporate schema composition | landed on this branch |
| `HF-023`–`HF-024` | Phase 3 subclass schemas (#438) | landed |
| `HF-025`–`HF-027` | Phase 4 correcting judge (`judge:`) | landed with the Phase 4 PR |
| `HF-028` | #437 specialist handoff check | landed |
| `HF-029` | Phase 5 part 1 evidence check (`job.evidence_check`) | landed with the Phase 5 part 1 PR |
| `HF-030`–`HF-033` | Phase 5 part 2 merger reads (`job.merger`: HF-030 group reads and gap retry, HF-031 per-question correct-mode retry) and head reads (`job.long_document_head`: HF-032 sorter, HF-033 intake) | landed (HF-030, HF-032, HF-033 registered; the per-question correct-mode retry is folded into HF-030 and HF-031 is released unused, not reassigned) |
| `HF-034` | caveat acceptances park per class (`confidence.caveat_acceptance_parks`), from the rc.11 live smokes | landed with its PR |
| `HF-035`–`HF-036` | per-class extraction-confidence archive floor (`confidence.by_class.<class>.archive_min_extraction_confidence`, scoped to `archive_floor_model`), from the pooled flash-run calibration, and its `below_archive_floor` review cause | landed with their PR |
| `HF-037` | per-node confidence bands (`sorter_high`, `sorter_low`, `reviewer_high`, `arbiter_high`, `extraction_low`), so the flash sorter calibration moves only the sorter | landed with its PR |
| `HF-038`–`HF-039` | r3 routing repairs: opt-in judge-first confidence retry and class-specific verification guidance | landed on this branch |
| `HF-040` | r3 call repairs: settled floor reviews skip verification calls (`confidence.skip_settled_verification`) | landed with its PR |
| `HF-041` | judge field contract: both verification calls see the requested fields' definitions and allowed values (`confidence.judge_field_contract`) | landed with its PR |
| `HF-042`–`HF-046` | agent schema delivery gaps: judge field lists and definitions match what the specialist was asked | landed with its PR (HF-042 registered; the rest released unused, not reassigned) |
| `HF-047`–`HF-049` | cost-audit fixes: schema-violation detail on a corporate retry (`confidence.schema_error_detail`), judge length re-ask (`confidence.judge_length_reask`), opt-in floor park after the re-read (`confidence.park_below_floor_after_reread`) | landed with the cost-fixes PR |
| `HF-050`–`HF-051` | cost-fixes PR (2026-12-01), held for review follow-ups | reserved, open |
| `HF-052` | judge reasoning before its verdict (`confidence.judge_reasoning_first`), rc17 judge-park diagnosis | landed with its PR |
| `HF-053` | extraction-gate archive of a judge-partial extraction (`confidence.by_class.<class>.gate_archive_min_accept`), rc17 park diagnosis | landed with its PR |
| `HF-054` | truncated provider body (OpenRouter keep-alive whitespace, no JSON) retried as a transport failure, rc17 noretry judge error | landed with its PR |
| `HF-055` | first-pass judge-score archive of a judge-partial extraction (`confidence.by_class.<class>.judge_archive_min_score`), routing replay | landed with its PR |
| `HF-056` | code defects fail loudly: the transient-error predicate raises `CodeDefect` and the runners stop the run (rc11 `handoff_context` TypeError) | landed with its PR |
| `HF-059` | the judge receives the specialist's cited evidence and confidence (`confidence.judge_specialist_evidence`) | landed with its PR |
| `HF-060` | corporate, correspondence and insurance specialists cite evidence per field (`confidence.specialist_evidence`) | landed with its PR |
| `HF-061` | the judge names the fields it doubts on its existing calls (`confidence.judge_flagged_fields`) | landed with its PR |
| `HF-057` | sorter correspondence catalog types the content, not the carrier (`confidence.correspondence_content_subclass`) | landed with its PR |
| `HF-058` | sorter system prompt's correspondence hard case states the content rule (with the HF-057 switch) | landed with its PR |
| `HF-062` | the decision reviewer's sorter handoff carries the sorter's reasoning (reviewer question set 3.5.0) | landed with its PR |
| `HF-063` | open PR #596 (rb1-cmp1000): Anthropic-compatible structured-output schema for `anthropic/*` models | reserved, open |
| `HF-064` | opt-in core-only extraction (`job.core_fields`): the core schema on every extraction path ([design](design/specs/2026-12-03-core-only-extraction-design.md)) | landed with its PR |
| `SHF-017`–`SHF-018` | #450 (registered there) | landed |
| `SHF-019` | correspondence header truth the text does not show ([design](design/specs/2026-11-27-correspondence-header-truth-design.md)) | landed with its PR |
| `SHF-021` | #484 contract subclass-schema headline | landed with its PR |
| `SHF-023` | scoring embeddings kept off the network (rc.13 production-settings smoke r2) | landed with its PR |
| `SHF-024` | #508 contract durations credited when stated in the CUAD clause span | landed with its PR |
| `SHF-025` | merger `agreement_date` scored as a sandbox schema extension ahead of the Dojo ([spec](gold-labels/MERGER_AGREEMENT_DATE_SPEC.md); upstream Exios66/llm-dojo-scoring#194, Exios66/llm-mailroom#323) | landed with its PR |
| `SHF-026`–`SHF-029` | agent schema delivery gaps: truth outside the subclass schema, canonical subclass keys | landed with its PR (SHF-026 registered; the rest released unused, not reassigned) |
| `SHF-030` | contract party-alias candidate, PR #562; held pending distinct-party identity and rescore provenance | reserved, open |
| `SHF-031` | free-text contract and insurance fields credited by their facts ([design](design/specs/2026-12-01-shf031-free-text-facts-design.md)) | landed with its PR |
| `SHF-032` | corporate amended provisions paired by article and section reference | landed with its PR |
| `SHF-033` | contract and merger party with a trailing `, as <Role>` scored as the truth party (rc.18 contract scoring audit) | landed with its PR |
| `SHF-034` | contract free text that differs from its truth only in filler words (rc.18 contract scoring audit) | landed with its PR |
| `SHF-035` | opt-in core-only extraction (`job.core_fields`): a core row scored on its requested fields ([design](design/specs/2026-12-03-core-only-extraction-design.md)) | landed with its PR |

The next free vendor hotfix ID is `HF-065`. For scoring hotfixes the next free ID is `SHF-036`.
A PR that registers or reserves an ID advances these in the same change
(`test_the_next_free_hotfix_ids_follow_every_registered_and_reserved_id` checks them).

## Critical-regressions rows

Rows must stay consecutive, so a row takes the next free number when its PR lands, not a number
reserved in advance. Phase 4 adds no row (it names its guards on existing rows).

| Row | Landed with | Topic |
| --- | --- | --- |
| 23 | #436 | an overlay field list keeps a label the policy still calls stale |
| 24 | #445 | registered floor history is lost, misidentified or mutates source logs |

This branch keeps main's rows 23–28 and appends the specialist-handoff guards as rows 29 and 30.
Other open work takes the next free rows after its base:

| Open PR | Rows in the integrated stack | Topic |
| --- | --- | --- |
| #425 | 25, 26, 27 | corporate repair (reviewer identity, missing-field admission, applicability) |
| #439 | 26 (inherited), 28 | merger admission and merger money evidence |
| #437 | 29, 30 | specialist handoff refusal; the mock echoing labels |

When another branch lands first, renumber only the unmerged rows and update their citations.
