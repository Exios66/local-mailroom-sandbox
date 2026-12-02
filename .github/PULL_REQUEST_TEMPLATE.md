## Summary

<!--
Executive summary, in your own words: what changed and why.
Do not paste the requester's prompt, direct quotes, names, handles or credentials,
and do not use a "User description" section.
-->

## Changes

-

## Validation

<!-- Commands, tests, hosted checks, and what remains unverified. -->

-

## Critical regressions

<!--
Check the diff against docs/critical-regressions.md. For each row it touches, name the
guard that covers it and its output from this head, or say why it does not apply.
Use row IDs in the evidence below; checking a box alone is not verification.
For rb1, also cite applicable CP-* IDs, patch state and remaining live/human gates
from docs/campaign-preparation-regressions.md and the current campaign contract.
-->

- [ ] Ground truth is present and scored n is reported (1)
- [ ] Document selection matches spec and lock; no silent drift (2)
- [ ] No tuning/evaluation leakage; in-sample numbers labeled (3)
- [ ] Served model and provider match the pins; no alias substitution (4)
- [ ] Spend caps and prices intact; nothing paid launched by an agent (5)
- [ ] Locked code and vendor revisions ran; `vendor/` unedited (6)
- [ ] Credentials routed correctly; no secrets or requester details in text (7)
- [ ] No mock or replay output cited as evidence (8)
- [ ] Resume/retry cannot reuse or corrupt a measurement (9)
- [ ] Offline paths stay offline; the suite stays network-free (10)
- [ ] No quality gate loosened (coverage 84, lint, snapshots, CLI reference) (11)
- [ ] Explicit numeric confidence of zero stays zero (12)
- [ ] A Decisions response is charged once (13)
- [ ] High specialist confidence still receives the required judge check (14)
- [ ] Derived reports preserve truth identity and terminal-state evidence (15)
- [ ] Maintenance preserves local work and the prior generation on failure (16)
- [ ] Routing loops and truncation retries remain bounded (17)
- [ ] Decisions retries respect transport budgets and the absolute deadline (18)
- [ ] Schema and transport use the same provider input window (19)
- [ ] Viewer selection, graph paths and counts describe the same documents (20)
- [ ] Shared viewer exports restore filters and clear foreign selections (21)
- [ ] Routing changes and caveat/governor archives remain marked and scored (22)
- [ ] Overlay fields obey stale-label policy and report dropped labels (23)
- [ ] Registered floor history keeps source identity and source bytes (24)
- [ ] Label reviews record the actual reviewer model (25)
- [ ] Missing-label completion preserves existing truth and document ownership (26)
- [ ] Label targets match the subclass's runtime/scoring schema (27)
- [ ] Money values retain the source currency and unit (28)
- [ ] Wrong specialist handoffs can refuse; empty types are not filled from routing (29)
- [ ] Mock handoffs cannot echo unrestricted ground truth (30)
- [ ] Merger entity-schema headlines retain MAUD as secondary where applicable (31)
- [ ] Contract entity-schema headlines retain CUAD as secondary where applicable (32)
- [ ] Repeated subsidiary jurisdictions do not become false positives (33)
- [ ] Merger section locators retain valid clauses and reject contents entries (34)
- [ ] Scoring is independent of provider credentials and makes no provider calls (35)
- [ ] Calibration guards inspect the effective model override (36)
- [ ] Judge-first diagnosis preserves recoverable retries and archive floors (37)
- [ ] Settled verification skips no call that can still recover the document (38)
- [ ] Unlocked shell routing switches cannot change a locked run (39)
- [ ] Whole-document retries cannot silently re-bill completed work (40)
- [ ] Judges receive the requested fields' actual definitions and vocabulary (41)
- [ ] Schema extensions preserve raw scores and unrequested/unlabelled fields (42)
- [ ] Mock runs make no paid calls even when credentials are present (43)
- [ ] API caps price individual calls, tiers and cache splits conservatively (44)
- [ ] Sorter/reviewer comparisons pair the handoff, both stages and routing policy (45)
- [ ] Code defects stop execution; concurrent entry points preserve runtime settings (46)
- [ ] Archives and offline preparations preserve generation and draw ownership (47)

| Row / CP ID | Guard and expected behavior | Tested revision; command; outcome | Evidence / remaining acceptance |
| --- | --- | --- | --- |
| <!-- ID or excluded area with reason --> | | | |

## Docs

<!--
tests/test_docs_drift.py fails when one of these is missing; tick what this PR touched.
-->

- [ ] A new or moved page is linked from `docs/README.md` (old paths added to `_STALE_DOC_PATHS`)
- [ ] A new or retired hotfix has its row in `docs/vendor-hotfixes.md` or `docs/scoring-hotfixes.md`
- [ ] A new top-level `sandbox` command is in the README CLI block
- [ ] A new top-level directory is in the `docs/setting-up/LAYOUT.md` table
- [ ] Applicable instructions/templates were checked at the final revision; source/date and unresolved claims are recorded
- [ ] Canonical agent changes were regenerated with project-only sync and verified; global/sibling scope is explicit

## Risks / follow-ups

<!-- Known limitations, follow-up issues/PRs, and rollback notes. -->

-
