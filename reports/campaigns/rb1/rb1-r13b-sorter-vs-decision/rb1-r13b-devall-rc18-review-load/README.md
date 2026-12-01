# Devall rc.18 review-load readout: field flags and archive floors

Three pipeline arms on the 78 rc.17-labelled dev documents, scored against the rc.18 overlay,
with the production configuration and the calibrated jev reviewer (cutoffs 0.62 / 0.69 / 0.58 /
0.66 / 0.93). The comparison uses the 74 documents that every arm finished without an error.

| Arm | Run | Change from baseline |
| --- | --- | --- |
| Baseline | `rb1-r13b-devall-rc18-at-base` | none (HF-061 off) |
| Field flags | `rb1-r13b-devall-rc18-at-ff` | HF-061 on: the judge names the fields it doubts |
| Flags + floors | `rb1-r13b-devall-rc18-at-ff-fl85c90` | HF-061 on, HF-035 floors 0.85 (contract, corporate), 0.90 (correspondence) |

## Executive summary

- **Field-level review fails its pre-registered gate; it is not promoted.**
  - Hours drop 80% under the assumed minutes model (gate: at least 30%).
  - The field-check miss rate is 0.79, against a gate of at most 0.10.
  - Misarchives rise from 9 to 13 (gate: no rise).
  - The judge flagged 16 of the 105 fields that scored below 0.9 on field-checked documents.
  - A field check would therefore archive most of the wrong fields unreviewed, so the hours saving is not real.
  - The staging overlay now leaves `judge_flagged_fields` off.
- **The floor arm's drop from 9 to 4 misarchives is run-to-run variance, not the floors.**
  - The floors never fired. Specialists report extraction confidence of 0.95 or 1.0 on 33 of 36 documents in this arm, above both floors.
  - The arm has 2 floor parks, the same as the baseline.
  - Every one of the 7 documents that changed between baseline and floor arm changed because the judge verdict (complete or partial) or the extraction itself differed between runs.
  - Floors at 0.85 or 0.90 are therefore not promoted. Self-reported extraction confidence does not separate good extractions from bad ones.
- **Most misarchives come from correspondence the judge calls complete.**
  - Baseline misarchives are 5 correspondence, 3 merger and 1 insurance.
  - Two of the merger misarchives score 0.886 and 0.900, just under the 0.9 bar.
- **Single runs of 78 documents cannot resolve a difference of a few misarchives.**
  - The baseline and flag arms differ by 4 misarchives with no change to routing logic.
  - That is the scale of run-to-run judge variance, so a decision on any arm needs replicates or more documents.
- **Parked documents, scored post hoc:**

  | Arm | Parked | Review needed | Review avoidable |
  | --- | --- | --- | --- |
  | Baseline | 28 | 20 | 8 |
  | Field flags | 31 | 22 | 9 |
  | Flags + floors | 32 | 22 | 10 |

  - Avoidable parks are mostly `judge_partial` with retries exhausted.
- **Cost:** the token-price estimates are $1.12, $0.98 and $0.96 per arm for this generation, which are not billed totals. No cost direction is claimed (n is below 1,000).

## Figures

![Routing](review-load.outcomes.svg)

![Review hours](review-load.hours.svg)

![Judge flags](review-load.flags.svg)

Data: `review-load.figure-data.csv`. Reproduce:
`python scripts/review_hours.py rb1-r13b-devall-rc18-at-base rb1-r13b-devall-rc18-at-ff rb1-r13b-devall-rc18-at-ff-fl85c90 --figures <dir> --labels "Baseline,Field flags,Flags + floors" --parked`.

## Run integrity

- **The three arms ran at the same time in one checkout.** This broke two things:
  - **Shared inbox.** The runs share `data/pipeline/inbox`, so one run deleted another's input file. That caused 2 `FileNotFoundError` documents each in the baseline and flag arms; they are excluded from the comparison.
  - **Cancel ignored.** `sandbox run cancel` records a request, but the whole-run `pipeline` task never reads it, so the two arms meant to wait ran to completion.
  - Both are harness defects and are fixed separately.
- The baseline and floor arms have no infrastructure errors on the 74 documents.

## Next

1. **Misarchives.** Work on the judge's complete verdict for correspondence, the class with the most misarchives. Possible levers are its field contract and the HF-055 judge-score archive.
2. **Confidence signal.** Replace the self-reported extraction confidence as a routing signal, for example with the extraction gate's probabilities (recorded in these runs) under per-class HF-053.
3. **Replicates.** Before deciding on any arm, run the baseline twice, or use more dev documents, to measure run-to-run variance.

## Further findings from the same runs

These are pooled over the three arms on the 74 clean documents (222 document-runs) unless noted.

1. **Run-to-run noise is large.** The floors never fired, so the field-flags arm and the flags-plus-floors arm ran the same effective configuration. Between those two runs:

   | Measure | Differs on | Rate |
   | --- | --- | --- |
   | Archive-or-park decision | 11 of 74 documents | 15% |
   | Judge verdict | 21 of 74 documents | 28% |
   | Misarchive status | 11 documents | — |
   | Extraction score crossing the 0.9 bar | 9 documents | — |

   - All three arms made the same archive decision on only 58 of 74 documents.
   - A single 78-document run therefore cannot rank arms that differ by a few misarchives.
2. **The judge's "complete" verdict is reliable everywhere except correspondence.**

   | Class | Complete verdicts with a score of 0.9 or more |
   | --- | --- |
   | Insurance | 23 of 23 |
   | Merger | 63 of 68 |
   | Correspondence | 6 of 18 |

3. **Correspondence misses are mostly truth-definition and label issues, not reading errors.**
   - **`communication_type` and `intent`.** These are derived from the Hub subclass, which types the content: an email forwarding a press release is `press_release`, with intent `press_communication`. The specialist answers by carrier instead (`email`, `update`). This is the same content-versus-carrier rule HF-057 gave the sorter. The specialist has no such rule. Fixable by giving the specialist the content rule, or by deriving the field from the routed subclass.
   - **`sender` and `recipient`.** Several near-gold labels hold first names only ("Paul", "Stephanie", "Kate", "Aftab") where the model extracted the full name. The full name scores 0.5. These labels should be repaired, or the scoring should credit a name that contains the labelled one.
   - **`action_items`.** Paraphrases of the same request score 0.
4. **The extraction gate (advisory HF-053) does not separate good from bad extractions here.** The pooled AUROC is 0.59.
   - Contracts: the gate rejects 35 of 36, which matches the judge, since contracts nearly always park.
   - Insurance: every score sits at the 0.9 bar, so there is nothing to separate.
   - Correspondence: accept probability does not track quality.
   - As an archive veto, a threshold of 0.7 catches 9 of 17 misarchives but parks 26 good archives.
   - As a rescue for judge-only parks, it archives more wrong documents than it saves at every threshold tested.
   - **Not promoted.**
5. **The calibrated jev reviewer holds up on dev, which is outside the calibration set.**
   - Its class answer was right on all 222 document-runs.
   - Only 3 correspondence answers fell below their cutoff, and those caused 2 reviewer parks; the reviewer was right on both.
   - The earlier 0.95 placeholder cutoffs parked 8 to 10 documents per 50-document run.
6. **A hidden archive risk in merger subclass.** 24 of 83 archived mergers have the wrong consideration subclass, 23 of them with an extraction score of 0.9 or more, so the misarchive measure does not count them.
   - In 21 of the 24 the label is `other` (consideration with a CVR, units or similar) while sorter and reviewer agree on `all_stock`, `mixed_cash_stock` or `all_cash`.
   - Either those labels are too broad or both models miss the extra consideration. They need a near-gold check before either side is trusted.
7. **Final subclass accuracy by class:**

   | Class | Right |
   | --- | --- |
   | Corporate record | 32 of 32 |
   | Contract | 33 of 36 |
   | Insurance | 35 of 36 |
   | Correspondence | 23 of 36 |
   | Merger | 63 of 90 |

   The contract number is the scorer's normalized match; the raw labels are title case.
