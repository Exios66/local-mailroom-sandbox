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
2. The prediction states every truth fact.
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

## Out of scope

- Label repairs (corporate `instrument_kind` "Title (kind)"): the near-gold flow.
- Insurance reads where every field scores 0.63 (likely errored reads): checked separately.
- Upstream: the Dojo free-text scorer should score facts, not overlap; this hotfix retires when
  it does.
