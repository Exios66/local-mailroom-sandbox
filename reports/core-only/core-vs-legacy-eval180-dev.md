# Core-only vs legacy extraction on 180 dev documents

2026-12-09. Core-only extraction (`core_fields: v2`, with the subclass field note) does **not** raise
extraction quality on the fields both arms extract. Scored on the same core fields, 178 paired
documents come out about even. Contracts are the one class with a significant change, and it is a
loss. On the fields each arm asked for, core-only gives far fewer wrong values and hallucinations;
legacy asks for more fields, so those counts are not a like-for-like quality gain. Core-only is faster,
uses fewer tokens and sends fewer documents to human review. Its reply stays inside the requested fields on every
document.

The machine-readable copy is [core-vs-legacy-eval180-dev.json](core-vs-legacy-eval180-dev.json).
Numbers are copied from the two run records and the core pair report. Nothing here was re-scored.

## Setup

| | Core arm (B) | Legacy arm (A) |
| --- | --- | --- |
| Run id | `core-only-eval180-dev` | `core-only-eval180-dev-arm-a` |
| Spec | `config/runs/core-only-eval180-dev.yaml` | `config/runs/core-only-eval180-dev-arm-a.yaml` |
| Extraction schema | core v2 with the dojo subclass schemas, field note on | full class schema, note off |
| Code | `jjb-staging` `b3c8e396` | same |
| Draw | runbook-v2 `dev-look1`: 40 each of contract, corporate record, correspondence, insurance claim, plus 20 mergers | same draw, same seed |
| Specialists and sorter | `qwen/qwen3.7-flash` | same |
| Decision reviewer | `openai/gpt-6-luna-decisions`, question set 3.1.0, luna v3.1.0 train-half cutoffs | same |
| Labels | rc.19 staged overlay (silver) | same |
| Caps | $5, 7200 s | same |

The pair report found no confound: `spec_mismatch`, `field_set_mismatch` and `label_mismatch` are all
empty. The runs went through the spend gate on the owner's machine.

**Tier and split.** rc.19 labels are silver (ADR-0003), so every score here is a silver score.
`dev-look1` documents were used in earlier tuning looks, so the results are in-sample. No held-out
document was read.

## Headline: paired core-field quality (core minus legacy)

Both arms are scored on the same core fields, per document. The interval is the pair report's 95%
interval.

| Class | n | Core − legacy | 95% interval | Reading |
| --- | ---: | ---: | --- | --- |
| Contract | 40 | **−0.054** | −0.119 to −0.008 | significant loss |
| Corporate record | 38 | +0.015 | −0.009 to +0.044 | no significant change |
| Correspondence | 40 | −0.004 | −0.062 to +0.050 | no significant change |
| Insurance claim | 40 | +0.001 | −0.010 to +0.012 | no significant change |
| Merger agreement | 19 | +0.011 | 0.000 to +0.032 | no significant change (interval touches 0) |
| All classes, document-weighted | 177 | about −0.008 | not computed | see note |

The pair report has no all-class row. The −0.008 is the document-weighted mean of the class rows; it
has no interval because the report does not export per-document deltas.

Where the contract loss comes from (per field, core minus legacy):

| Field | n | Δ |
| --- | ---: | ---: |
| `signatories` | 27 | −0.080 |
| `agreement_date` | 31 | −0.043 |
| `parties` | 38 | −0.013 |

Clause tracks, which are not in the core mean:

| Track | Core − legacy | 95% interval |
| --- | ---: | --- |
| CUAD presence F1 (contracts) | −0.007 | −0.053 to +0.044 |
| MAUD accuracy (mergers) | −0.029 | −0.074 to +0.015 |

Neither is significant. The 10-document smoke pair showed larger clause-track drops (CUAD −0.229, MAUD
−0.115). They did not hold up at this size.

## Each arm on its own fields

Each arm here is scored on the fields it asked for: core fields for B, the full schema for A. These
rows describe each arm. They are **not** a like-for-like comparison; the paired table above is.

| Metric | Core arm (B) | Legacy arm (A) |
| --- | ---: | ---: |
| Documents ok / errors | 180 / 0 | 180 / 0 |
| Extraction F1, micro | 0.938 ¹ | 0.815 |
| Extraction F1, mean | 0.896 | 0.817 |
| Field counts: correct / wrong / missed | 640 / 18 / 66 | 1,395 / 289 / 344 |
| Precision (correct ÷ correct + wrong) | 0.973 | 0.828 |
| Recall (correct ÷ correct + missed) | 0.907 | 0.802 |
| `extraction_overall` | 0.923 | 0.869 |
| Hallucinations | 8 | 29 |
| Schema adherence | 1.000 | 0.994 (1 document with an extra key) |
| Parse errors | 0 | 0 |
| Reply inside the requested fields (`reply_core_only_rate`) | 1.000 (179 of 179 recorded replies) | n/a |
| Class accuracy | 0.994 | 1.000 |
| Subclass accuracy | 0.822 | 0.822 |
| Routing accuracy | 0.617 | 0.522 |
| Archived / sent to human review | 111 / 69 | 94 / 86 |
| Wrong archives (run record) | 17 | 34 |
| Reviewer: decided / accepted / escalated | 180 / 177 / 3 | 180 / 177 / 3 |
| Specialist and sorter calls (qwen3.7-flash) | 720 | 710 |
| Reviewer calls (luna) | 180 | 180 |
| Reported cost | $0.928 + $0.027 ² | $0.973 |

¹ The core run left `extraction_f1_micro` empty. 0.938 is computed from its own counts
(2·P·R ÷ (P + R)). Why the field is empty is not yet explained.
² A $0.027 luna charge that OpenRouter did not report inline, found from the key's usage. Both
arms together cost about $1.91.

## Routing and cost, paired

| Metric (178 paired documents) | Core arm | Legacy arm | Core − legacy (95% interval) |
| --- | ---: | ---: | --- |
| Sent to human review | 37.6% | 47.2% | |
| Wrong archives ÷ archives | 17 / 107 (15.9%) | 15 / 91 (16.5%) | |
| Tokens per document | | | about −2.5k (−4.6k to −0.4k) |
| Wall time per document | | | about −6.9 s (−8.2 s to −5.7 s) |
| Cost per document | | | about the same |

**The two wrong-archive counts disagree.** The run records give 17 (core) vs 34 (legacy) over 180
documents. The pair report gives 17 of 107 vs 15 of 91 over the 178 paired documents. The pair report
leaves out 2 unscored documents, but that does not explain 34 against 15. The two likely count
"wrong" differently. The wrong-archive comparison stays unresolved until that is traced: this report
draws no conclusion on it, only that core sends fewer documents to review.

## How to read this

- **Quality on shared fields: no gain.** Overall the arms are within about a point of each other on the
  core fields, and four of five classes show no significant change. Core-only is not a quality win by
  itself.
- **Contracts lose.** `signatories` and `agreement_date` lose ground under core-only. Look at these
  before switching contracts to core-only: the core prompt, the field note, or the subclass schema
  may drop context the full schema gave.
- **Core-only is cleaner and faster, at the same cost.** It returns far fewer wrong values (18 vs 289) and hallucinations
  (8 vs 29), stays inside its requested fields every time, and is faster with fewer tokens. Part of
  the legacy arm's wrong and missed counts sits on fields core does not ask for at all, so these rows
  show the cost of asking for more fields, not a better extractor on the same fields.
- **Routing moves.** Core sends about 10 points fewer documents to review, and its routing accuracy is
  higher (0.617 vs 0.522). The judge and archive bars were calibrated on full-schema runs, so a
  recalibration on core runs comes before any routing conclusion.

## Open questions

1. Why the contract `signatories` and `agreement_date` lose ground under core-only.
2. Why the core run's `extraction_f1_micro` is empty.
3. Why the wrong-archive counts in the run records (17 vs 34) disagree with the pair report (17 vs 15).
4. Whether the result holds on documents not used in tuning. A held-out check is the owner's call.
