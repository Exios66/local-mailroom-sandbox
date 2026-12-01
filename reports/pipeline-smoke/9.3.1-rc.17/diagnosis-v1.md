# rc.17 dev25 `jev-qwen-rf`: offline root-cause diagnosis v1

Exploratory dev evidence for run `rb1-r13b-dev25-rc17-cmp-jev-qwen-rf` (commit `97ca1ac1`, overlay
`9.3.1-rc.17`, dataset sha256 `46f13e20…`). No paid calls were made. The diagnosis compares the run's
items, gate, attempt history and span decisions with the gold `expected_fields`, and checks them against the
floor viewer digest (`sandbox floor --run rb1-r13b-dev25-rc17-cmp-jev-qwen-rf`). Scope: the 14 parked and
4 wrong-archived documents. Companion: [comparison-v1.md](comparison-v1.md); gate:
[gate.md](rb1-r13b-dev25-rc17-cmp-jev-qwen-rf/i03/gate.md).

## Where the parks come from (floor viewer)

The floor viewer counts which stage sent each document to review:

- Judgment: 10 documents.
- Classification: 2 documents.
- Extraction: 2 documents (one guardrail, one below the archive floor).

Its edge counts show one fixed loop. Every first judge `partial` goes to the arbiter
(`judge_verify>arbiter` 12), and the arbiter orders a re-extraction every time (`arbiter>retry_extract` 12 of 12).
After one retry the judge is asked again, and it either passes the document or parks it
(`judge_verify>human_review` 11).

## Root causes, ranked by documents affected

1. **The retry loop does not add quality, and it lets wrong extractions through.** The gate's retry-benefit
   block covers 13 re-extracted documents. Their mean score went from 0.729 on the first attempt to 0.714 on the
   kept attempt. Six improved, six got worse, none was newly lifted over the 0.9 bar and one lost the bar. Two of
   the four wrong archives passed only after an arbiter-steered retry:
   - `DOC-d17434cee675cf41`: the judge scored 0.75, then 1.0 after the retry. The true score fell from 0.80
     to 0.60. The arbiter had ordered the specialist to change `intent` from `press_communication` (the gold
     value) to `update`.
   - `DOC-15b2776e13be1937`: the judge scored 0.75, then 1.0. The true score is 0.83.

   The arbiter's instructions also target fields the gold set does not score (`cuad_clauses` metadata,
   `signatories`, `effective_date`, `maturity_date`). In `DOC-0c08bbb73a7c5edd` it reversed a correct
   `record_type` from `rights_instrument` to `other`. In `DOC-0a262afc80c73247` the retry dropped `jurisdiction`.
2. **The judge cannot tell good extractions from bad ones.** Across the 22 judged documents its final score
   correlates only 0.35 with the true score. No threshold helps. On the first visit, a cutoff of 0.95 accepts
   7 correct and 3 wrong; 0.90 accepts 8 correct and 5 wrong; 0.85 accepts 8 correct and 8 wrong. Lowering judge
   cutoffs would raise wrong archives without a real gain. The judge scored all four wrong archives 1.0.
   Example: `DOC-a4a29801ed53a8b1` has `communication_type` = `notice` where gold is `press_release`, and the
   judge still scored it 1.0.
3. **Specialist extraction quality (Qwen 3.7 flash).** Of the 83 failing fields, 39 are missing, 34 partial
   and 10 wrong.
   - Contracts: `payment_terms`, `renewal_terms`, `term_length` and `termination_notice_period` are missing or
     partial in most parked contracts. The mean contract score is 0.70, and no contract was archived.
   - Correspondence: `communication_type` came back as `email` on 4 documents where gold is the content type
     (`notice`, `meeting_request`, `demand`, `press_release`). The served prompt
     (`correspondence_specialist_condensed_v3`) already says "type the content, not the carrier", so the model
     is not following an existing instruction. A field definition is not missing.
4. **Uncalibrated classification cutoffs park correctly classified documents before extraction.** Two Medicare
   Summary Notices (`DOC-913fb601430e0201`, `DOC-f6a85152d235f75b`) were classed correctly by both the sorter (1.00)
   and the classification arbiter (0.95). They were parked because the Jev reviewer gave 0.64–0.66 against a
   0.95 cutoff and the arbiter's 0.95 is below its 0.98 cutoff. The reviewer's own verdict on both was
   `continue_sorter_correct` at 0.86–0.89; the 0.64–0.66 routed on is its `doc_type_probability`, so the
   reviewer agreed with the sorter and still parked the document. Per-class cutoffs need a calibration run before
   they change.
5. **Single cases.**
   - `DOC-245be46fde113498` is a Schedule 13D joint filing agreement. The contracts specialist refused the
     sorter handoff (confidence 0), which triggered the guardrail.
   - `DOC-0bdda3ecc67bae80` fell below the HF-035 archive floor even though the judge scored it complete.

## Gold labels to review (not changed here)

`DOC-d17434cee675cf41` is an "Enron Mentions" news digest email. Its gold labels are `communication_type: demand`,
subclass `demand` and `intent: press_communication`, which looks inconsistent with the text. These values come
from the Hub source labels; the near-gold overlay has no value for these fields, and correspondence source labels
are already known to be noisy. It is a candidate for a source-label repair round
(`.cursor/skills/near-gold-labels/`), not an overlay edit, and should be reviewed before it counts against any arm.

## What this means for the next spend

- A stronger judge (`jev-sonnet`, cap $2.50) addresses cause 2 only. It could cut wrong archives, but it cannot
  lower the review rate, which is limited by cause 3. It is the right paid test only if wrong archives are the
  priority.
- The highest-value change needs no new spend to design: limit or remove the arbiter retry. The existing
  budgets already do it, with no new switch: `judge_max_passes: 1`, `arbiter_retry_max: 0` and
  `judge_exhausted_to_arbiter: false` send a first-pass `partial` in the four gated classes straight to review with no arbiter call and no
  re-extraction (`keep_best_attempt` cannot, because routing never reads it). Replaying the rf run's first-pass
  verdicts under that budget gives 7 correct and 2 wrong archives, 16 sent to review and about 85 calls instead
  of 161. The recorded no-retry arm retains the merger's per-class retry overrides. That is an offline estimate, so the arm `jev-qwen-noretry` measures it ($0.40 cap).
- Specialist recall (cause 3) is tested next by `jev-qwen-noretry-sr`, which adds `reasoning_effort: low` to the
  four class specialists only. The overlay sets reasoning off on purpose, so this arm can burn thinking tokens;
  it runs only after `jev-qwen-noretry` is read.
- Calibrate per-class reviewer and classification-arbiter cutoffs with the dev500 sorter-only Jev run before
  using them to change any routing.

## Root causes and actions

| Cause | Action | Spend |
| --- | --- | --- |
| 1. Retry loop | `jev-qwen-noretry` arm (existing budgets; routing test `test_the_no_retry_budget_parks_a_partial_verdict_without_arbiter_or_re_extraction`) | $0.40 cap |
| 2. Judge discrimination | Leave judge cutoffs; a stronger judge (`jev-sonnet`) only if wrong archives stay high after cause 1 | deferred |
| 3. Specialist recall | `jev-qwen-noretry-sr` arm, after the no-retry arm is read | $0.40 cap |
| 4. Reviewer cutoffs | dev500 sorter-only calibration, gated on the pipeline100 prerequisite | per protocol |
| 5. Disputed gold label | Source-label repair candidate; no label edit here | none |
