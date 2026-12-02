# rb1-cmp1000: what the 1,000-document comparison shows

Interpretation of the full stage. The numbers come from
[`rb1-cmp1000-full-all-arms.comparison.md`](rb1-cmp1000-full-all-arms.comparison.md) and its JSON, and
the figures in [`../figures/`](../figures/) come from `sandbox sorter-cmp report --stage full`. This page
is hand-written: it reads those generated files and does not replace them. Plan:
[2026-12-01-rb1-cmp1000.md](../../../../../docs/design/plans/2026-12-01-rb1-cmp1000.md).

**Setup.** Four arms each read the same 1,000 documents whole, with no truncation and no chunking.

| Arm | System | Read |
| --- | --- | --- |
| Haiku 5.5 | LLM sorter | Production prompt |
| Qwen3.7-Flash | LLM sorter | Production prompt; this is the production sorter model |
| Jev-1.14 | Decision model | Question set 4.4.1 |
| Luna | Decision model | Question set 4.4.1 |

- **Labels:** 9.3.1-rc.18 with the reviewed subclass corrections (SHF-013).
- **Primary review view:** jjb-staging's class-calibrated cutoffs. The tuned view refits each arm's own cutoffs out of fold.
- **Cost:** provider-billed totals on n = 1,000. The one exception is Jev's refused document, which was never billed and counts as $0.

## Findings

1. **Class accuracy is high everywhere, and two arms lead.**
   - Qwen3.7-Flash and Luna reach 99.8% (95% CI 99.3–99.9).
   - Jev-1.14 reaches 98.7% and Haiku 5.5 reaches 98.3%.
   - Against Haiku, the reference arm, Qwen and Luna are both better on class accuracy (+1.5 points, McNemar p = 0.0003). Jev is not distinguishable from Haiku (p = 0.57).
   - All three are non-inferior to Haiku on macro-F1 and unit accuracy.

   ![accuracy](../figures/rb1-cmp1000-full-all-arms.accuracy.svg)

2. **Subclass is where the arms differ.**
   - Subclass accuracy is 84.5–89.0%, with Qwen highest at 89.0%.
   - Merger agreement is the weakest subclass cell for the two LLM sorters: Haiku gets 42% of merger subclasses right and Qwen 69%. The decision models get 71%.
   - Correspondence is the decision models' weakest subclass cell, at 67% for both. This matches the known 4.4.x meeting-request and demand-marker misfires.

   ![subclass](../figures/rb1-cmp1000-full-all-arms.subclass.svg)

3. **Most of Haiku's 17 class errors are contracts read as corporate records (11).**
   - Jev's 13 errors are spread more evenly: 4 insurance claims read as correspondence, 3 correspondence read as contracts, and 3 contracts read as other classes. The rest are its 2 "unknown" abstentions and the refused document.
   - Qwen and Luna each make 2 class errors, both contracts.

   ![confusion](../figures/rb1-cmp1000-full-all-arms.confusion.svg)
   ![class F1](../figures/rb1-cmp1000-full-all-arms.class-f1.svg)

4. **Jev-1.14 ranks its own errors best.**
   - Its confidence separates right answers from wrong ones almost perfectly: AUROC 0.998, AURC 0.0001.
   - That makes Jev the strongest candidate for a gate that decides what a person must see.
   - Qwen and Luna make only 2 errors each, too few to judge their ranking (AUROC 0.76 and 0.85).
   - Haiku's confidence is the least calibrated, with ECE 0.063 against 0.022–0.044 for the others.

   ![risk coverage](../figures/rb1-cmp1000-full-all-arms.risk-coverage.svg)
   ![reliability](../figures/rb1-cmp1000-full-all-arms.reliability.svg)

5. **Staging's cutoffs fit Qwen and do not fit Haiku.**
   - At the staging bands, these arms send the following documents to a person per 1,000:

     | Arm | Sent to a person | Misroutes |
     | --- | --- | --- |
     | Qwen | 7 | 2 |
     | Jev | 26 | 2 |
     | Luna | 65 | 1 |
     | Haiku | 593 | 0 |

   - The 0.95 bands were set for Qwen's confidence scale, so Haiku's 593 reviews measure the mismatch, not Haiku's quality.
   - With cutoffs fitted to Haiku itself (cross-fitted, 5 folds), Haiku sends 10 per 1,000 to a person but lets 14 per 1,000 through with the wrong class. That is the worst misroute rate in either view.
   - Tuned cutoffs barely move Qwen (7 to 0 reviews, still 2 misroutes) and Jev (26 to 21 reviews, 2 to 4 misroutes).
   - Luna gains most among the decision models: 65 to 28 reviews, still 1 misroute.
   - Luna's staging cutoffs were fitted on 270 of these 1,000 documents, including all 59 mergers, so its staging view is partly in-sample. On the other 730 documents it sends 45 per 1,000 to a person (33 of 730) and misroutes 1.4 per 1,000 (1 of 730). Most of the gap from 65 per 1,000 is the mergers, which are not in that subset.

   ![review views](../figures/rb1-cmp1000-full-all-arms.review-views.svg)
   ![routing overlap](../figures/rb1-cmp1000-full-all-arms.routing-overlap.svg)

6. **Review volume, not the API bill, decides the total cost.**
   - All four arms are provider-billed on the same 1,000 documents:

     | Arm | API bill per 1,000 documents |
     | --- | --- |
     | Jev | $0.52 |
     | Qwen | $0.83 |
     | Luna | $1.25 |
     | Haiku | $5.02 |

   - Jev has the lowest total only while a human review costs under $0.016. Above that, Qwen has the lowest total, because it sends the fewest documents to a person.
   - In the tuned view the crossover is $0.015.
   - Haiku and Luna never have the lowest total.

   ![break-even](../figures/rb1-cmp1000-full-all-arms.break-even.svg)
   ![break-even, tuned](../figures/rb1-cmp1000-full-all-arms.break-even-tuned.svg)

7. **Jev has a hard context limit; the other arms read everything.**
   - Jev read up to 165,398 prompt tokens.
   - It refused one 616,016-character contract as over its context. That contract cost the other arms 238,688–305,966 tokens.
   - The refusal is scored as Jev's failure, under the owner's 2026-12-02 decision.
   - A deployment of Jev needs a fallback route for very long documents.

   ![context reach](../figures/rb1-cmp1000-full-all-arms.context-reach.svg)

## At the scale of a large corporate mailroom

These figures project the per-document rates in a straight line. Each billed cost, review rate, review-hour rate and misroute rate measured on 1,000 documents is multiplied out to monthly volume. The band shows 10–50 million documents a month, and the values are read at 25 million.

![scale projection](../figures/rb1-cmp1000-full-all-arms.scale-projection.svg)
![scale total](../figures/rb1-cmp1000-full-all-arms.scale-total.svg)

### At 25M documents a month, staging cutoffs

| Arm | API bill / month | Sent to a person / month | Review hours / month (assumed) | Wrong class sent on / month (95% CI) | Total at $1 a review |
| --- | --- | --- | --- | --- | --- |
| Qwen3.7-Flash | $20.7k | 175k | 96k | 50k (14k–182k) | $196k |
| Jev-1.14 | $13.0k | 650k | 161k | 50k (14k–182k) | $663k |
| Luna | $31.2k | 1.63M | 507k | 25k (4k–141k) | $1.66M |
| Haiku 5.5 | $126k | 14.8M | 3.8M | 0 (0–96k) | $14.95M |

### At 25M documents a month, each arm's tuned cutoffs

| Arm | Sent to a person / month | Wrong class sent on / month | Total at $1 a review |
| --- | --- | --- | --- |
| Qwen3.7-Flash | 0 | 50k | $20.7k |
| Haiku 5.5 | 250k | 350k | $376k |
| Jev-1.14 | 525k | 100k | $538k |
| Luna | 700k | 25k | $731k |

### What the projection says

- **The API bill is the smaller line item.**
  - Projected yearly API bills are about $156k for Jev, $248k for Qwen, $375k for Luna and $1.5M for Haiku.
  - Jev's bill is $93k a year below Qwen's.
  - Jev also sends 475k more documents a month to a person. Above $0.016 a review, the extra review cost outweighs the API saving.
- **Review hours are the dominant cost and the least certain number.**
  - At 160 working hours a month, Qwen's 96k review hours are about 600 full-time reviewers. Jev's are about 1,000, Luna's about 3,200 and Haiku's about 23,600.
  - The minutes per review come from `config/review_cost.yaml`. Those minutes are an assumption with no timing study behind them, and merger reviews dominate them.
- **Misroutes become large absolute numbers.**
  - Two misroutes in 1,000 becomes about 50,000 documents a month filed under the wrong class, with a 95% interval of 14k–182k.
  - That interval comes from 1 or 2 errors in the sample. The 1,000-document run cannot rank Qwen, Jev and Luna on misroutes.
- **Tuning cutoffs per arm trades reviews for misroutes.**
  - Haiku's tuned cutoffs drop its reviews to 10 per 1,000. They also let about 350k wrong-class documents through a month at 25M, the highest of any arm in either view.
  - Fewer reviews are not free once misroutes are priced.

## Simulated reviewer round and refreshed calibration points

[`rb1-cmp1000-review-full.simulated.md`](rb1-cmp1000-review-full.simulated.md) replays every arm's 1,000
answers with the opposite decision model as reviewer, through the pipeline's `decide_review`. Jev-1.14
reviews Haiku, Qwen and Luna; Luna reviews Jev. No model reviews itself. The reviewer's answers are its own
4.4.1 reads of the same documents, so the simulation needs no model calls. It does not show the reviewer
the sorter's answer or reasoning; the paid handoff round (3.5.0 and reviewer v2) measures that.

Each document is sent to a person, sent on with the right class, or sent on with the wrong class (a
misroute). **Saved** means a misroute caught or an unneeded review cleared. **Worse** means a right answer
sent to a person, or a new misroute.

![review outcomes](../figures/rb1-cmp1000-review-full.simulated.outcomes.svg)
![review routing, refreshed cutoffs](../figures/rb1-cmp1000-review-full.simulated.routing.svg)

- **As a routing guard on the documents an arm sends to a person, Jev clears most of them.** At its staging
  cutoffs it takes Haiku from 593 reviews to 24, Luna from 65 to 11 and Qwen from 7 to 1. The cost is 2 new
  misroutes on Haiku and none on Luna or Qwen. Luna reviewing Jev takes 26 reviews to 11 and adds 1 misroute.
- **As a quality gate on every document, the reviewer catches misroutes but flags right answers.** Jev on
  every Qwen answer removes both of Qwen's misroutes and sends 25 right answers to a person: 7 reviews become
  28. At $1 a review plus Jev's $0.52 bill, that costs about $10.76 per misroute avoided. Jev agreed with
  Qwen's wrong class both times. It caught them by low confidence and by parking, not by disagreeing.
- **Luna is the weaker gate.** Luna on every Jev answer sends 54 right answers to a person at its staging
  cutoffs. Jev's reviews go from 26 to 67.
- All misroute changes rest on 0–4 documents, so none of them is significant on 1,000 documents.

### Refreshed calibration points

![calibration refresh](../figures/rb1-cmp1000-review-full.simulated.calibration.svg)

The 4.4.1 answers on these 1,000 documents give each decision model a new set of per-class cutoffs:
`scripts/calibrate_reviewer.py --labels`, 95% target, 5 folds. They are stored in
`reports/reviewer-calibration/rb1-cmp1000-{jev-1.14,luna}-v441.labels.json`.

| Class | Jev staging (3.5.0) | Jev 4.4.1 refreshed | Luna staging (v2) | Luna 4.4.1 refreshed |
| --- | --- | --- | --- | --- |
| Contract | 0.52 | 0.56 | 0.78 | 0.60 |
| Corporate record | 0.66 | 0.57 | 0.96 | 0.63 |
| Correspondence | 0.63 | 0.45 | 0.64 | 0.66 |
| Insurance claim | 0.77 | 0.87 | 0.70 | 0.45 |
| Merger agreement | 0.95 | 0.91 (target not met) | 0.99 | 0.95 (target not met) |

- **Jev now meets the target on contract and corporate record.** It did not on 3.5.0. Merger agreement still
  misses with 59 documents.
- **Luna's cutoffs fall the most**, corporate record from 0.96 to 0.63. Judged out of fold, Luna as a gate on
  every Jev answer drops from 67 reviews to 28 per 1,000, and its false flags from 54 to 21. It lets 2
  misroutes through, against 1 at its staging cutoffs.
- **The refresh trades reviews for misroutes.** Jev as a routing guard on Haiku goes from 24 reviews and 2
  misroutes to 18 and 4. On Luna it goes from 11 and 1 to 7 and 2.
- **These are 4.4.1 points, not replacements for the staging reviewer points.** Staging's cutoffs belong to
  the handoff question sets (Jev 3.5.0, Luna v2), which read a different prompt.
- **The proposal:**
  - Adopt the refreshed points as the 4.4.1 calibration for both models.
  - Before any promotion to jjb-staging, validate them on documents outside this slice: this slice is dev
    data, and the refit is in-sample for the all-document values.
  - Leave merger agreement at its staging cutoff until it has more documents.

## What this supports

- **Qwen3.7-Flash at the staging cutoffs stays the production sorter.** It has the highest class and subclass accuracy and the fewest reviews. It also has the lowest total at any review cost above $0.016.
- **Jev-1.14 is the strongest candidate for an audit gate, not for the primary sorter.** Its confidence ranks its errors best (AUROC 0.998) and it has the lowest API bill. However, its review volume and its context ceiling cost more than it saves as a sorter.
- **Haiku 5.5 is not competitive here.** Its API bill is the highest, its staging review volume is the highest, and its tuned view has the most misroutes. Its staging review volume reflects bands that were not set for it.
- **Luna matches Qwen on class accuracy** but sends more documents to a person: 65 per 1,000 against Qwen's 7 at the staging cutoffs, and 28 against 0 at the tuned cutoffs.
- **The next measurement that would change a decision is a review timing study**, together with a cost for a misroute. Every total above hinges on the cost of one review, and none of them prices a misroute.

## Limits

- The projection is linear. It assumes:
  - the sample's document-length and class mix;
  - no volume discounts, batching or caching;
  - provider rate limits that never bind.
- The 25M volume is illustrative, not a customer figure.
- One run per arm, run one after another. Latency (p50 Jev 410 ms, Luna 511 ms, Haiku 1,463 ms, Qwen 1,975 ms) and wall time also reflect the provider's load at that hour.
- Merger agreement has 59 documents, so per-class rates for it have wide intervals.
- Misroute intervals rest on 0–2 errors, and ranking metrics for Qwen and Luna rest on 2 errors each.
- **Cost basis for Jev.** Jev's 999 read documents carry the provider's charge, and the refused one counts as $0. The per-arm table therefore labels Jev's total `list_price`, and the paired-test section withholds an H5 cost claim for Jev. The break-even and projection figures do use Jev's total, and they say so in their basis.
- The tuned cutoffs shown in the comparison are fitted on all 1,000 documents (in-sample). The tuned counts are out of fold.
- Luna's staging cutoffs (reviewer calibration v2) were fitted on 270 of these documents, including all 59 mergers. The comparison reports the 730-document out-of-sample view as `primary_out_of_sample`. Jev's and Qwen's staging cutoffs come from calibrations that do not overlap this slice.
- One Haiku answer reports a confidence of exactly 0 on a correct merger. It is the dot at the left edge of Haiku's reliability panel.
- Review hours and review cost are assumptions, not measurements.
