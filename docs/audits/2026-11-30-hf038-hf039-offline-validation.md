# Offline validation of HF-038 and HF-039 on adjudicated labels

Checked on 2026-11-30 against main `5f464794` (label cut rc.14 pinned, #505) plus the
judge-policy module from #504. This is an offline reading of the stored answers of
`production-slice-0100-r3` against the adjudicated correspondence labels. It makes no model call,
starts no run, and does not show that either patch improves live behaviour. It sets the
baseline that the paired comparison (`config/runs/ab-judge-patches-rc14-{off,on}.yaml`) is
read against.

## Inputs

- Run: `production-slice-0100-r3` (checkpoint `done`, 100/100), `qwen/qwen3.7-flash` for every
  agent including judge and arbiter, label cut rc.13 on v9.3 text (`ff4ca546`). It ran before
  HF-038 and HF-039 existed, so it is the *off* behaviour of both.
- New truth: r3's own 100 dataset rows with rc.14 applied (`staged_overlay.apply_rows`, manifest
  `87066f86…`). It changes `expected_fields` on 13 of the 30 correspondence rows and nothing else.
- Rescore: `sandbox rescore production-slice-0100-r3 --dataset-file <rc.14 rows> --overlays none`
  into a scratch directory (not `data/runtime/runs`).
- Judge and retry diagnostics use **only the 59 dev/calibration documents** of
  `config/splits/runbook-v2/assignments.jsonl`. Heldout and pool documents are dropped before
  counting (critical regression 3). Gate figures are the whole run's operational status, not
  tuning input.
- Quality bar 0.90, the gate's own scorer.

## 1. The adjudicated labels do not move r3's gate

r3 read v9.3 text, which has no correspondence headers. SHF scoring marks a header-derived
truth value that the document text the run read cannot show as `header_unseen` (four documents)
and leaves it pending. It does not count as a miss. So rescoring on rc.14 changes the mean
extraction score by −0.0016 and leaves every gate rate unchanged:

| Class | Qualifying archive yield | Accepted below target (share of archives) | Review rate |
| --- | ---: | ---: | ---: |
| contract | 0.000 | 1.000 | 0.833 |
| corporate_record | 0.357 | 0.500 | 0.286 |
| correspondence | 0.033 | 0.955 | 0.267 |
| insurance_claim | 0.576 | 0.136 | 0.333 |
| merger_agreement | 0.000 | 1.000 | 0.800 |
| **pooled** | **0.263** | **0.561** | **0.400** |

Mergers are reported but not gated. The gate fails (bars: wrong archive ≤ 0.02, review ≤ 0.05).
Provider-reported spend on the 95 gated documents is $0.216, or $0.0086 per qualifying archive
($0.483 for all 100 documents). A high archive rate is not the target: more than half of what
r3 archived misses the quality bar.

The labels' effect can only be measured by a run that reads the header-restored text. Both
paired arms do (`cb1e8c98`).

## 2. What the judge verifies (HF-039's target)

The first verdict the judge gave each document against the quality of the attempt it judged,
on rc.14, dev and calibration only (58 judged documents, 1 never judged):

| Class | n | complete, met | complete, missed | flagged, met | flagged, missed | Below-bar reads caught |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| contract | 12 | 0 | 2 | 2 | 8 | 8/10 |
| corporate_record | 5 | 1 | 1 | 1 | 2 | 2/3 |
| correspondence | 17 | 1 | **6** | 1 | 9 | 9/15 |
| insurance_claim | 21 | 14 | 1 | 4 | 2 | 2/3 |
| merger_agreement | 3 | 0 | 1 | 1 | 1 | 1/2 |

- **11 of 27 `complete` verdicts were given to reads below the bar.** Correspondence accounts for
  six of the 11: on 7 complete verdicts, 6 were wrong. The judge's problem is what it checks,
  not where a threshold sits: it does not verify field support, role identity (sender against
  recipient), dates or provenance against the source. HF-039's class-specific source-grounding
  rules aim at exactly this.
- On insurance claims the judge mostly agrees with quality (14 of 15 complete verdicts met the
  bar). This supports keeping the 0.96 floor and verifying extractions there, not loosening
  routing.
- The judge, arbiter and specialists are all Qwen here, so this says nothing about whether a
  stronger judge model would close the gap.
- No band or numeric threshold is adopted from this table. With 3 to 21 documents per class,
  it describes what to verify. It does not calibrate anything.

## 3. Retry benefit, and what HF-038 changes

Retries measured by extraction quality and qualifying archives (`retry_benefit`, whole run,
operational): 45 documents retried 54 times; mean score 0.796 → 0.803 (+0.007); 13 improved,
16 worse, 16 unchanged. Retries **gained 1** qualifying archive. **11** documents had a first
attempt that already met the bar but did not qualify in the end. The 45 retried documents cost $0.398 in total, all of their calls included; this is not the
marginal cost of the retries.
Verdict changes are not used as the measure.

HF-038 changes one path: a first extraction that is valid but below the confidence band gets a
blind confidence retry before any judge pass. It leaves alone floor-driven rereads (insurance
under 0.96) and hard failures. In dev and calibration, four r3 documents took that path, all
contracts at self-reported confidence 0.85:

| First read | After the blind retry | Then | Outcome |
| ---: | ---: | --- | --- |
| 0.778 | 0.858 | partial, partial (0.690 kept) | review |
| 0.704 | 0.696 | partial, partial (0.588 kept) | review |
| 0.689 | 0.656 | complete | archived below target |
| 1.000 | 1.000 | partial, partial (1.000 kept) | review |

The blind retry improved one of the four and made two worse. None reached a qualifying archive.
The perfect read was parked after the judge flagged it twice. Four documents can rank HF-038
as a candidate worth testing, but cannot show that it helps. The paired run measures it.

## Validation of the prepared patches

- Code on main: `tests/test_class_judge_guidance.py`, `tests/test_judge_first_retry.py`,
  `tests/test_judge_repair_config.py`, `tests/test_pipeline_routing_matrix.py` and
  `tests/test_vendor_hotfixes.py`: 257 passed (`-n 0 --no-cov`). Preflight reports HF-038 and
  HF-039 applied on both paired arms.
- `scripts/judge_policy.py` cannot be run on r3 directly. Activating r3's lock refuses because
  the subclass field list changed after r3 was locked. This audit reads the stored answers
  without activating the lock.

## Next

Run the paired comparison (owner authorization and initials required) and judge it on
qualifying archive yield, accepted-below-target rate, `retry_benefit` and measured spend, with
gates, labels and models unchanged. Whatever it shows, expand only after the correspondence
`complete`-but-below-bar rate falls on header-restored text.
