# SHF-031: free-text fields credited by their facts

Status: design, 2026-12-01. Scoring hotfix (sandbox layer); the raw Dojo score stays beside it.

## Problem

The review-rate work needs a headline that agrees with a careful reader. On the rb1 dev arms
(rc.17 labels), no contract read reached the 0.9 bar even when its contract mean was 0.84. The
alignment audit traced this to four contract fields and two insurance fields whose truth is a
sentence or clause, scored by token overlap:

| Class | Field | Below 0.9 (dev reads) |
| --- | --- | --- |
| contract | `payment_terms` | 100% |
| contract | `termination_notice_period` | 85% |
| contract | `term_length` | 56% |
| contract | `renewal_terms` | (shares SHF-024's span truth) |
| insurance_claim | `subject_matter` | 100% |
| insurance_claim | `damages_description` | 91% |

A prediction such as `"Net 30 days from invoice"` against the truth `"Licensee shall pay each
invoice within thirty (30) days of receipt"` states the one checkable fact and scores about 0.3.
SHF-024 already credits durations quoted from a CUAD clause span. It does not cover payment
terms, notice periods, end-date terms (`"expires on December 31, 2025"`) or insurance prose.

## Rule

A field in scope is credited (the predicted side takes the truth, as SHF-024 does) when:

1. Its truth states at least one **fact**. Facts are extracted the same way from both sides:
   - dates (`December 31, 2025`, ISO, `12/31/2025`)
   - durations (number and unit; number words and `(30)` numerals folded)
   - percentages
   - dollar amounts
   - identifiers of five or more characters containing a digit
   - the word `immediate` / `immediately`, so `60 days` does not stand in for `60 days, or
     immediately on bankruptcy`
   - fractions (`1/3 upon order, 2/3 net 30`)
2. The prediction states every truth fact, and every **trigger** the field's truth names: the
   event a period runs from or the condition it applies to. The same number from another event is
   not the same term (`45 days after quarter end` is not `45 days after invoice`). Triggers are
   scoped per field, so boilerplate binds nothing:
   - `payment_terms`: invoice (also `receipt`, `billing`, `net 30`), quarter, annual or year end,
     monthly or month end, effective date or execution, milestone, royalty, delivery
   - `termination_notice_period`: breach or default, convenience or without cause, insolvency,
     renewal or expiry
   - `renewal_terms`: automatic, mutual agreement, option
   - `term_length` and the insurance fields: none (`commences on the Effective Date` is boilerplate)
3. The prediction states no more than three times as many facts as the truth, so a prediction
   that lists every number in the clause is not credited.

Truth with no facts (pure prose) and empty predictions keep the Dojo score. Other classes and
fields are untouched. The field is named `free_text_facts_match` under `subclass_unscored`. The raw
side keeps the token overlap. The gate's lowest-field diagnosis (`gate_causes._field_scores`)
applies the same rule, as it does for SHF-024. It runs after SHF-024, so a span credit is not
counted twice.

Scope:

- contract: `payment_terms`, `termination_notice_period`, `term_length`, `renewal_terms`
- insurance_claim: `damages_description`, `subject_matter`

The fact set and scope are fingerprinted `value:` targets, so widening either re-validates the fix.

## Validation (offline, no model calls)

Every recorded run is rescored against the rc.17 truth of the 78 dev documents
(`sandbox rescore --dataset-file`, current SHF-013 corrections). The before and after counts of
reads at or above 0.9, per class, go in the PR. Every credited read in a random sample is checked
by hand for false credit. The simulation on pre-rescore data showed:

- contract reads at or above 0.9: 16 → 33 of 128
- insurance: unchanged at 46
- one false credit, which the `immediate` fact removes

### Negative control (2026-12-01)

A credit rule must not credit another document's answer. Every unique (document, field,
prediction) in the local runs is scored against its own rc.18 truth, and each truth is also paired
with up to 20 predictions from other documents of the same class.

| Field | Real pairs credited (before → after the trigger rule) | Shuffled pairs credited (before → after) |
| --- | --- | --- |
| payment_terms | 55 → 40 of 155 | 74 → 16 of 3,100 |
| termination_notice_period | 52 → 44 of 99 | 230 → 193 of 1,980 |
| renewal_terms | 45 → 45 of 79 | 112 → 77 of 1,580 |
| term_length | 61 → 61 of 134 | 34 → 34 of 2,680 |
| damages_description | 85 → 85 of 159 | 0 → 0 of 3,180 |
| subject_matter | 75 → 75 of 256 | 18 → 18 of 5,120 |

The real credits the trigger rule removes omit a trigger their truth states (a quarterly royalty
deadline, a monthly invoice, a breach condition). Most shuffled credits that remain are
coincidences: the other document's prediction states the same short term ("ninety (90) days",
"one year, renewing automatically"), which is a correct answer for this truth too. A stricter rule
that forbids extra durations of the same unit was tried and dropped: it removed 14 real credits,
most of them fuller correct answers to a terse truth ("180 days" against a list of every notice
period). A random sample of 12 credits after the change was checked by hand; none was false.

## Out of scope

- Label repairs (corporate `instrument_kind` "Title (kind)"): the near-gold flow.
- Insurance reads where every field scores 0.63 (likely errored reads): checked separately.
- Upstream: the Dojo free-text scorer should score facts, not overlap; this hotfix retires when
  it does.
