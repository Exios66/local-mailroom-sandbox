# Completed r3 OpenRouter routing diagnosis and repair gates

Checked on 2026-11-29 against source base `f877eda0a5226acb6067eba9ca994857c9da6c49`.
This is an offline analysis of stored live-origin answers, not a new experiment,
rescore or claim that the prepared repairs improve live model behavior.

## Experiment identity and scope

- Run: `production-slice-0100-r3`, checkpoint `done`, cursor/total 100/100.
- Recorded run source: `f877eda0`, **dirty**. The lock's hotfix/dependency provenance
  is authoritative; a clean commit alone does not reproduce the launch state.
- Provider/engine: `openrouter`, `qwen/qwen3.7-flash`; Decisions reviewer:
  `openai/gpt-6-luna-decisions`. No model, provider, price or credential changes.
- Dataset revision: `ff4ca546d4346991628c2616ae014afc15e9fe04`;
  label overlay `9.3.1-rc.13`, manifest
  `31611c29ccfe5df5702953be0c250625846d030ab4c8f414cbcaaf5e13a18b85`.
- Tuning diagnostic: **59 dev/calibration documents only** under
  `config/splits/runbook-v2/assignments.jsonl`. The other 41 heldout/pool
  predictions are excluded before grouping, examples or threshold analysis.
- Cutoff 0.90 is a diagnostic quality target, not a fitted judge threshold.
  No new threshold or label value is adopted here. The implementation defaults
  below change prospectively; this audit does not certify their live results.

The original full-run offline production gate fails. That operational status is
not permission to use its heldout errors for calibration. The focused analysis
does not claim a confirmatory estimate, confidence interval or archive guarantee.

## Corrected retry diagnosis

Confidence and arbiter retries use independent state counters. Among eligible
documents, four contracts and four insurance claims retry before their first
judge. Three documents in each class subsequently execute an arbiter-ordered
retry. The first reread did **not** consume the arbiter allowance.

The avoidable cost is a blind reread before the first actionable diagnosis.
HF-038 offers a default judge-first route for a valid first read. It neither
increases budgets nor clears an archive floor. Invalid/empty reads, lost windows,
coverage failures, conflicts and transient errors keep their existing handling.
Floor-driven rereads also keep their bounded recovery opportunity: an earlier
judge verdict cannot clear the archive floor, so skipping that reread could
increase reviews. Scripted regressions cover both a retry that reaches the floor
and one that exhausts its allowance and parks.

The earlier provisional claim that no partial verdict ever recovered is also
incorrect: seven eligible documents have an earlier partial ruling followed by
a final complete verdict (one corporate, four correspondence, two insurance).
Recovery of a verdict is not proof of recovery of extraction quality.

## Judge discrimination by class

These are final verdicts compared with stored extraction scores on eligible
documents, not first-pass calibration and not independent evidence of label validity.

| Class | Eligible | Final complete | Complete but score below 0.90 |
| --- | ---: | ---: | ---: |
| contract | 12 | 2 | 2 |
| corporate_record | 5 | 3 | 2 |
| correspondence | 17 | 11 | 10 |
| insurance_claim | 22 | 17 | 3 |
| merger_agreement | 3 | 1 | 1 |

**Every one of these 34 complete rulings has completeness score 1.0.** Moving
a completeness cutoff cannot distinguish the 18 below-target extractions from
the others. Counts for corporate and merger are especially small. Choosing
per-class cutoffs anyway would claim calibration unsupported by these artifacts.

HF-039 prepares class-specific source-grounding rubrics for both verification
methods, without modifying a score, label or route. They cover contract date/role
distinctions, merger party/operative-section identity, corporate entity/filing/date
distinctions, insurance supplied-versus-requested documents and claim facts, and
correspondence outer-message identity/date provenance. They apply only to fields
actually requested by the extraction schema. HF-038 and HF-039 are enabled by
default for new runs; they remain unvalidated live. Frozen locks retain their
recorded settings, and hotfix-code drift prevents executing an old lock under
these changed repairs. Use a fresh run identity and lock for further spend.

## Insurance floor decision

Five eligible insurance reviews carry `below_archive_floor`: two score at least
0.90 and three score below it. These are associated reviews, **not** five archives
that would necessarily pass with the floor removed; other guards may still park them.
Seventeen eligible insurance extractions receive a final complete verdict and
three of those score below 0.90, so judge acceptance alone is not a demonstrated
replacement for the floor.

Retain the model-bound 0.96 floor and its existing bounded retry. HF-038 replaces
confidence-only rereads without discarding floor-driven recovery. Removing or lowering the floor still
requires source-adjudicated dev/calibration evidence and an independently validated
replacement quality rule. No threshold is lowered to reduce the review count.

## Correspondence source-review queue

The existing `correspondence_specialist_condensed_v5`/`v6` candidates already
contain top-message rules. Their lineage records no satisfactory archive-quality
improvement and requires label repair before another prompt mutation. Do not
overwrite or silently promote those stems, or the deployed v3 stem.

Two dev/calibration cases illustrate distinct failure patterns:

| Document | Source-grounded concern | Required review |
| --- | --- | --- |
| `DOC-a27cfb1f32664541` | An outer salutation/sign-off precedes a nested From/Sent/To block. The extraction takes the nested participants and date. | Verify outer-message contacts and the provenance of the labeled sent date against the exact runtime input; do not infer a missing date from the nested header. |
| `DOC-c01e35fbea564c93` | The runtime text contains a signed note and an article URL but no visible outer send date or addressee. | Reconcile the recipient, date and type labels with their evidence and the visible-input contract. A URL alone does not establish a send date or an unseen article's contents. |

Source text hashes, respectively:

- `3da20d8c6c5dd543947b0f302b10a2222aeefec6eefe3a037c77f789b8e12ace`
- `dece70d61bcf9817dcedd30892c2f77216d33c857758616d343deb8c07b48fae`

These are **review requests, not admitted label corrections**. The rc.13 source
audit already checked catalog hashes/evidence; inherited labels and alignment to
the visible input still require case-specific adjudication. Follow the
[near-gold playbook](../gold-labels/NEAR_GOLD_PLAYBOOK.md): independent passes,
dispute review, admission and a new overlay cut. Never mutate rc.13 or rescore it
as if proposed truth had already passed review. No document text is committed here.

## Reproduction and evidence integrity

The credential-free operator record retains `audit.py`, its JSON output and the
source-review queue. That record and the original run artifacts are operator-local,
gitignored evidence and are absent from a fresh checkout. To reproduce this audit,
obtain the credential-free bundle containing those three files from the operator
who retained `production-slice-0100-r3`, together with the run files listed below
and the split assignments. Verify the script and input hashes below before running
it. If that bundle is unavailable, the numerical diagnosis cannot be independently
reproduced from this repository; do not substitute a new draw or a replay.

The script checks completed live-origin state, the locked
dataset digest, unique/matching IDs and explicit split assignments, and refuses
missing/nonfinite eligible scores. It makes no inference or scoring call.

```bash
python -I /path/to/operator-bundle/audit.py /path/to/checkout --run production-slice-0100-r3 --out audit.json
sandbox run gate --run-id production-slice-0100-r3
```

Audit script sha256:
`76c1e1338a1ee0a5e403c559e00be307f13ba3d7740567039ea23b1bdad8b640`.

| Artifact | sha256 |
| --- | --- |
| `spec.lock.json` | `3eef8c3e018d9dabf9427fef5b72320d505f07ef065274bb6248cf6577cc2f14` |
| `dataset.jsonl` | `89b1ba48118868f26183b7dd67d4fe74006b92d8e67226a030b38ff3704063f7` |
| `items.jsonl` | `ab943a6fe49607a67b475771e7b3306d1ee0996dd9c6918f2518eb55b0c9e427` |
| `nodes.jsonl` | `c33202f067deccf8e1494aaced0484a6074b143d1bf49575b0158ae7aab73908` |
| `assignments.jsonl` | `9fa6fa5b4c573656f09974b60b751450100c73c671ba5d69c8debaf67c7e6d9b` |

## Acceptance gates still open

1. Current-head hosted CI and independent code review of HF-038/HF-039.
2. Independent correspondence label adjudication and a new reviewed overlay cut.
3. A separately authorized, small dev/calibration OpenRouter comparison, using new
   immutable locks, the existing Decisions pin, explicit prices and a hard API cap.
4. Demonstrate archive quality and measured per-document cost before claiming live
   improvement, relaxing the insurance floor or expanding the run. The new defaults
   are an operational policy change, not live acceptance; scripted tests cannot close this gate.

Local instruction validation confirms the package declares 0.4.0, Python 3.11+,
OpenRouter as default provider, vendored pipeline ownership, source-bound hotfixes
and the frozen dataset pin above. Provider availability/prices were not re-probed:
this offline diagnosis neither requires nor authorizes a paid availability check.
