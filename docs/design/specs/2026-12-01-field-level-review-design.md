# Field-level human review, measured in review hours

**Status:** approved by the owner 2026-12-01, measured on the whole rc.17-labelled dev collection
(78 documents) with a paired `at-base` arm, not the dev50 draw. Plan:
[`docs/design/plans/2026-12-01-field-level-review.md`](../plans/2026-12-01-field-level-review.md).
**Tracker:** rb1-r13b review-rate goal in discussion #343.

## Intent

Most documents that go to human review are not wrong everywhere. Often the judge doubts two or
three fields and the rest are right. Today every such document counts as one full review: a person
re-reads the whole document and re-checks every field. This design sends a person only the fields
the judge flagged, when there are few of them. It also replaces "share of documents sent to review"
with a quantity the owner can weigh: **estimated human review hours**.

A field check still counts against the pipeline, but as less work than a full review.

## Why now

On the rb1-r13b dev50 draw (rc17, same 50 documents), every arm changing models or routing stayed at
34 of 50 documents to review (68%). The reviewed documents are mostly below the 0.9 quality bar:
on `at-base`, 26 of the 34 really are below it. So archiving more is not safe, and the review
rate cannot fall much by routing alone. But the reviews can be made smaller. Across 302
recorded reviews, 50 were already fully correct, and in 152 more every wrong field was mentioned in
the judge's findings. The findings are free text that names almost every field, so they cannot be
used as a flag list. That is why the judge must say which fields it doubts.

## Goals

- The judge returns a structured list of the fields it doubts (`flagged_fields`), in the same calls
  it makes today: no extra model call.
- A reviewed document with a short flag list gets a **field check** instead of a full review. The
  item records the scope and the fields.
- Every run reports estimated review hours (per 100 documents), the full-review rate, the
  field-check rate and the **field-check miss rate**: field checks where a field the judge did not
  flag was wrong, so a person checking only the flagged fields would have let an error through.
- One paid dev50 arm measures it, paired with `at-base`.

## Non-goals

- No change to what archives. The archive/review decision is untouched, so wrong archives cannot
  rise because of the scope change. (The judge prompt does change, see Risks.)
- No reviewer UI. The sandbox records the scope and fields; the human-review tooling in
  Digital-Mailroom consumes them later.
- No `vendor/` edits. This is a sandbox hotfix (HF-061), proposed upstream later.

## Anti-goals (a failure even if it works)

- A field check that hides a wrong document class. A document whose class is unsettled always gets
  a full review.
- A flag list that misses wrong fields most of the time. The miss rate is reported for every run and
  is a promotion gate (below).
- Hours that look precise. The minutes model is an assumption, labelled as one, with a sensitivity
  range in every readout.

## Approaches considered

| | Approach | Trade-off | Verdict |
|---|---|---|---|
| 1 | The judge lists the fields it doubts (structured property on its existing reply) | Changes the judge prompt, so verdicts may shift; no extra call | **Chosen by the owner** |
| 2 | Flags from the specialist's evidence (fields whose cited quote is not found) | No judge change, offline-testable; a missing quote is not a wrong value, so it under-flags | Rejected: misses errors |
| 3 | Turn the arbiter back on for its `fields_to_fix` | An extra call per reviewed document; reverses the no-retry decision | Rejected: cost and calls |

## Design

### HF-061: `confidence.judge_flagged_fields`

- Top-level boolean, default off, locked per run like HF-059.
- Both verification calls (`judge_completeness` and `judge_extraction_correctness`) get one more
  required property in their structured schema: `flagged_fields`, an array of strings. Each item is
  restricted to the field names the judged extraction was asked for (the subclass schema's fields),
  so the model cannot invent a field.
- One added instruction tells the judge to list every requested field that is missing, wrong or not
  supported by the source, and to return an empty list when it finds none. The list is a claim,
  like the findings; it never overrides the verdict or score.
- The document's flags are the union of both calls' lists on the judged attempt the router used.
- Recorded on the attempt history (`judge_flagged_fields`) and on the item (`review_fields`).

### Review scope (recorded, not routed)

A document that went to review gets `review_scope`:

- `fields` when every one of these holds:
  1. the judge verdict is `partial`;
  2. 1 to `K` fields are flagged (`K = 3` by default, `confidence.field_review_max_fields`);
  3. the class is settled (the sorter and the decision reviewer agree, with no class conflict or
     class-level escalation in the review causes);
  4. no extraction error, parse failure or guardrail stop.
- `document` otherwise: incomplete verdicts, empty or long flag lists, class doubts and errors.

### Review hours (`config/review_cost.yaml`)

An assumption model, owner-adjustable, recorded in the run's report with its sha256:

- **Full review:** 3 min setup + reading at 1,500 characters a minute (about 250 words), capped at
  30 min + 1 min per field in the document's schema.
- **Field check:** 1 min setup + 1.5 min per flagged field. The person jumps to the clause through
  the specialist's cited quote (HF-060) instead of reading the document.
- **Archive:** 0 min.

Every readout reports hours per 100 documents at these values, plus at half and at double the
per-field and reading constants, so a conclusion that flips inside that range is reported as not
settled.

### Measurement

- **Offline baseline:** recompute review hours for the recorded runs with every review as a full
  review (no model calls). This gives the hours a field check is measured against.
- **Live arms (as built):** four arms on the rc.18 staged overlay, drawing the same 78 dev documents
  (`config/runs/devall-rc17-labelled.ids`): `rb1-r13b-devall-rc18-at-base` (flags off),
  `rb1-r13b-devall-rc18-at-ff` (`judge_flagged_fields: true`), and two floor variants,
  `rb1-r13b-devall-rc18-at-ff-fl85` and `rb1-r13b-devall-rc18-at-ff-fl85c90`. Caps are 2.50 USD and
  7200 s per arm; the owner starts each one.
- **Reported:** review hours per 100 documents; full-review rate; field-check rate; field-check miss
  rate; wrong archives; verdict shift against `at-base` (partial and complete counts per class);
  cost.

### Promotion gate (pre-registered)

The switch is promoted to the staging overlay default (owner rule: winners become staging defaults)
only if, on the paired devall arms (`at-base` against `at-ff`):

1. review hours per 100 documents fall by at least 30% against `at-base`, holding across the
   half-to-double sensitivity range;
2. the field-check miss rate is at most 10% of field checks;
3. wrong archives do not rise against `at-base`.

Dev evidence, in-sample, one pair. Held-out confirmation comes before any production claim.

**Outcome (2026-12-01):** the gate failed. The field-check miss rate was 0.79 (gate: at most 0.10), and
wrong archives rose from 9 to 13. HF-061 stays off in the overlay. See
`reports/campaigns/rb1/rb1-r13b-sorter-vs-decision/rb1-r13b-devall-rc18-review-load/README.md`.

## Risks

- **Verdict shift.** Asking for flags may change verdicts (more `partial`, or fewer). This is
  measured as a verdict shift per class. If the review rate itself moves, that is reported apart
  from the scope change.
- **Under-flagging.** The judge might flag one field and miss another. The miss rate catches it, and
  the K cap limits how much a short list can hide.
- **Minutes model.** The constants are guesses until timed against real reviewers. The sensitivity
  range keeps a conclusion from resting on one guess.

## Left to the builder

- Where the union of flags is computed (likely the HF-059 judge wrapper, which already sees both
  calls).
- The exact item and report field names, following the existing `review_causes` style.
- Tests: schema property present only with the switch; items restricted to requested fields; scope
  rules; hours model and sensitivity; offline baseline on a fixture run.
