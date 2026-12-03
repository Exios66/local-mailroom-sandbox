# ADR-0001: mailroom-dojo is the source of truth for extraction schemas and scoring alignment

**Status:** Accepted
**Date:** 2026-12-03
**Deciders:** JJB (owner decisions of 2026-12-03)
**Design:** `docs/plans/2026-12-03-gold-gate-and-subclass-schemas-design.md` in `Exios66/mailroom-dojo`

## Context

This sandbox defined the extraction schemas, the label conventions and the scoring fixes, and
mailroom-dojo (the slimmed-down workspace the project plans to move to) copied them. Two places
defining the same thing drift, and agents worked from whichever document they opened first.

Pre-release **v0.4.2** (commit `9d16343` on `claude/gallant-knuth-pt23ag`, the merge of the
core-only work with `jjb-staging`) is the checkpoint of the state **before** this pivot: full
per-class schemas, with core-only extraction (`job.core_fields: v1`) as an opt-in.

## Decision

- From 2026-12-03, mailroom-dojo defines what is extracted and how it is scored: the schema
  lineages per document type and subclass, the field contracts, the label tiers, the gold gate
  and the labeling benchmark.
- This sandbox follows. It carries pinned copies of those definitions (with the mailroom-dojo
  commit and hashes they came from) and a check that fails on drift.
- Work mailroom-dojo cannot run yet (model review sessions, the blind person-review tool, paid
  pipeline runs) still runs here, and its results are imported there as snapshots.
- Neither repository is patched from the other. Sandbox changes land here, through this
  repository's own pull requests.
- Everything after v0.4.2 that touches extraction fields, labels or scoring follows the
  bare-bones schemas (ADR-0002) and the label tiers (ADR-0003).

## Consequences

- A schema field, a field contract or a gold rule is changed in mailroom-dojo first, then pinned
  here. Do not define a new one in this repository.
- Existing run specs and locks keep what they recorded. v0.4.2 and earlier runs stay comparable
  with each other, and are not comparable with runs on the new schemas.
- The vendored `llm-dojo-scoring` and `llm-mailroom` snapshots and their hotfix registries stay
  as they are until cutover.

## Alternatives considered

- Sandbox first, mailroom-dojo copies: faster for experiments here, but the workspace the project
  is moving to would inherit its definitions instead of owning them.
- Two independent definitions: rejected, they drift.
