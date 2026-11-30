# Acceptance-rule calibration

> Historical output, invalidated during review on 2026-11-30. Do not use these numbers or
> recommendations for policy adoption. The source run artifacts and exact dataset/label
> provenance are unavailable in this checkout, so this output has not been regenerated
> after the correctness fixes. Its original generation time is unknown. The numbers below
> preserve the original record, not current-head validation.

Offline replay of recorded attempts (dev and calibration only), quality bar 0.90, judge `qwen/qwen3.7-flash` at reasoning effort `none`. 116 pooled documents; 109 older duplicate rows kept for sensitivity. Today's settings: `config/runs/production/slice-0100.yaml`. Nothing here moves a setting.

| run | rows used | set aside |
|---|---|---|
| `ab-pipeline-correcting-judge` (read unactivated) | 0 | no_attempt_history 27, sealed_in_another_split 3, set:heldout 14, set:pool 6 |
| `ab-pipeline-governor` (read unactivated) | 0 | no_attempt_history 27, sealed_in_another_split 3, set:heldout 14, set:pool 6 |
| `ab-pipeline-governor-r3` (read unactivated) | 0 | no_attempt_history 27, sealed_in_another_split 3, set:heldout 14, set:pool 6 |
| `judge-audit-0026` | 0 | no_attempt_history 11, sealed_in_another_split 5, set:heldout 7, set:pool 3 |
| `judge-vs-gate-shadow-0050` (read unactivated) | 28 | no_attempt_history 1, sealed_in_another_split 3, set:heldout 12, set:pool 6 |
| `live-smoke-rc11-0025` (read unactivated) | 10 | no_attempt_history 1, sealed_in_another_split 1, set:heldout 9, set:pool 4 |
| `live-smoke-rc11-0025-fix1` (read unactivated) | 10 | no_attempt_history 1, sealed_in_another_split 1, set:heldout 9, set:pool 4 |
| `live-smoke-rc11-0050` (read unactivated) | 24 | no_attempt_history 1, sealed_in_another_split 3, set:heldout 16, set:pool 6 |
| `live-smoke-rc11-0050-r2` (read unactivated) | 24 | no_attempt_history 1, sealed_in_another_split 3, set:heldout 16, set:pool 6 |
| `live-smoke-rc11-heldout50` (read unactivated) | 25 | sealed_in_another_split 6, set:heldout 13, set:pool 6 |
| `live-smoke-rc13-coverage` (read unactivated) | 55 | no_attempt_history 2, sealed_in_another_split 1 |
| `pipeline-qwen-flash-25` | 0 | no_attempt_history 25 |
| `pipeline-qwen-flash-25-e1-contract-chunk` | 0 | no_attempt_history 20 |
| `pipeline-qwen-flash-25-e1-contract-control` | 0 | no_attempt_history 20 |
| `pipeline-qwen-flash-25-fit` | 0 | no_attempt_history 25 |
| `pipeline-qwen-flash-25-fit-r2` | 0 | no_attempt_history 25 |
| `pipeline-qwen-flash-25-fit-r3` | 0 | no_attempt_history 25 |
| `production-slice-0100` | 0 | no_attempt_history 50, sealed_in_another_split 9, set:heldout 29, set:pool 12 |
| `production-slice-0100-r2` | 0 | no_attempt_history 50, sealed_in_another_split 12, set:heldout 28, set:pool 10 |
| `production-slice-0100-r3` (read unactivated) | 49 | no_attempt_history 1, sealed_in_another_split 9, set:heldout 29, set:pool 12 |

A run read unactivated had its lock refused only because the subclass field list changed after it was written; that list shapes extraction prompts, not scoring. `sealed_in_another_split` drops a document that any committed split holds as heldout or pool.

Limits of the replay. The arbiter's decision is read off the record (a flagged attempt followed by another was sent back; on the last one the final route says accept or escalate), so the model-mismatch check cannot catch an arbiter the replay models wrongly. HF-040's settled-verification skip, a source-verified judge clearance (HF-014) and hollow or coverage-floor reads are not modelled; a document they routed shows up as a mismatch or as unverifiable.

## contract

**keep**: no candidate met the bounded trade (21 tried).

Dev fit, today vs candidate (verifiable documents; Wilson 95% on rates):

| | today | candidate |
|---|---|---|
| correct archives | 0 | — |
| wrong archives | 6 | — |
| reviews | 24 | — |
| needless reviews | 4 | — |
| review rate | [0.627, 0.905] | — |
| wrong-archive rate | [0.610, 1.000] | — |

Unverifiable share 9.1%, model-mismatch share 0.0%.

Excluded: header_unseen 0. Marked: routed under other settings 51 (checked under their own, replayed under today's), pre-HF-041 verdicts 51.

What would change it: a candidate avoiding at least two reviews per added wrong archive, with no rise in the wrong-archive rate.

## corporate_record

**inconclusive**: a set is thinner than the check minimum (dev 7, calibration 12).

Excluded: header_unseen 0. Marked: routed under other settings 19 (checked under their own, replayed under today's), pre-HF-041 verdicts 19.

What would change it: more dev and calibration documents for this class.

## correspondence

**inconclusive**: a set is thinner than the check minimum (dev 3, calibration 5).

Excluded: header_unseen 12. Marked: routed under other settings 20 (checked under their own, replayed under today's), pre-HF-041 verdicts 8.

What would change it: more dev and calibration documents for this class.

## insurance_claim

**inconclusive**: a set is thinner than the check minimum (dev 7, calibration 14).

Excluded: header_unseen 0. Marked: routed under other settings 21 (checked under their own, replayed under today's), pre-HF-041 verdicts 21.

What would change it: more dev and calibration documents for this class.

## merger_agreement

**inconclusive**: a set is thinner than the check minimum (dev 2, calibration 3).

Excluded: header_unseen 0. Marked: routed under other settings 5 (checked under their own, replayed under today's), pre-HF-041 verdicts 5.

What would change it: more dev and calibration documents for this class.

## Snippet

```yaml
# evidence, not a setting: no class changes
```
