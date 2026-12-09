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
(2·P·R ÷ (P + R)) over the 179 rows that carry counts; one corporate record has none (see the diagnosis below).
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
leaves out 2 unscored documents. The rest of the gap is a different field basis: the run records judge
legacy archives on the full schema, the pair report on the core fields. The diagnosis below traces it;
on the same fields the rates are about equal (16.5% against 15.9%).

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

## Follow-up diagnosis (offline, 2026-12-09)

A read-only pass over both stored runs on the same commit, with no model calls. Document ids are dataset
ids; no document text or values are quoted.

**Did every document get its class's core schema?** Yes, apart from sorting errors. 175 of 180 core-arm
requests match the expected set exactly: the true class's v2 core, plus the true subclass's add-on minus
its excludes, plus the class's clause track. By class: insurance 40/40, correspondence 40/40,
contract 39/40, corporate record 39/40, merger 17/20. The five others:

| Cause | n | Effect |
| --- | ---: | --- |
| Wrong class | 1 | a consulting contract sorted as a corporate record (0.95) was asked for the corporate core, so no contract field |
| Wrong subclass, corporate | 1 | true `other` sorted as articles of incorporation; asked for three extra fields that are not scored for it |
| Wrong subclass, merger | 2 | true `other` sorted as `all_stock`; `per_share_cash_amount` excluded, one field short |
| No request record | 1 | escalated by the reviewer and sent to review before extraction in both arms; never extracted, unpaired |

No document fell back for low confidence, none was in an unlisted class, every scored row carries the v2
marker with a request class equal to its sorted class, and no reply had a key outside its request.

**The contract loss.** The −0.054 comes from 6 of 40 documents that score lower under core; one
scores higher (+0.056) and the rest tie. The misclassified contract alone contributes −0.025; without it the class delta is −0.029. The
other five are single-field differences in documents both arms extracted:

| How core lost | n | Fields |
| --- | ---: | --- |
| Not requested (the misclassified contract) | 1 | all three |
| Requested, not returned | 2 | `signatories` |
| Returned, partly right | 3 | one each of `signatories`, `agreement_date`, `parties` |

The descriptions of `signatories` and `agreement_date` (schema and prompt lines) are word-for-word the same
in both arms, and contract subclasses add or exclude nothing in v2. What differs is the request size (6
properties against 19) and the core prompt's closing field note, which lists the fields not requested and
asks the model to leave that content out. The noise check below rules out run-to-run sampling noise as the
cause.

**The wrong-archive counts.** The run scores (`eval/archive_correctness.py`) judge an archive on the arm's
own fields, so arm A is judged on its full schema. The pair report (`gate.doc_status`) judges both arms on
the core arm's requested fields and counts only scorable archives (at least two labelled fields). In arm A,
21 archives fall under 0.90 only because of non-core fields. Two others are under 0.90 on the core fields
but not on the full set, which gives 34 − 21 + 2 = 15. For the core arm both bases give the same 17. On the
same fields the wrong-archive rates are about equal: 15 of 91 (16.5%) against 17 of 107 (15.9%).

**The empty micro F1.** `aggregate_extraction` reports micro F1 only when every scored row carries event
counts. One corporate record (a subsidiary list) has no truth for its only core field, `entity_name`, so the
run recorded "event counts on 179 of 180 scored rows" and left the value empty. Arm A asks it for the full
schema, so it has counts there. Over the 179 counted rows the core arm's micro F1 is 0.938.

## Micro F1 by class (offline, 2026-12-09)

Field-level micro F1 per class from the same two runs. Basis (a) scores both arms on the core run's
requested fields per document, as the pair report does; basis (b) scores each arm on its own fields, as
each run scored itself, and is **not** like-for-like. Intervals are paired bootstraps (documents resampled
within each class, 2,000 draws, seed 0); * marks an interval that excludes 0. Each delta is the point
difference of the two pooled F1 values shown; the interval is the bootstrap's.

Basis (a), shared core fields (counts are correct / wrong / missed):

| Class | Docs | Core counts | Core F1 | Legacy counts | Legacy F1 | Core − legacy F1 (95% interval) |
| --- | ---: | --- | ---: | --- | ---: | --- |
| Contract | 40 | 81 / 15 / 15 | 0.844 | 87 / 11 / 9 | 0.897 | −0.053 (−0.100 to −0.015) * |
| Corporate record | 38–39 | 101 / 3 / 14 | 0.922 | 97 / 4 / 14 | 0.915 | +0.007 (−0.013 to +0.034) |
| Correspondence | 40 | 98 / 0 / 21 | 0.903 | 98 / 0 / 21 | 0.903 | 0.000 (−0.032 to +0.031) |
| Insurance claim | 40 | 278 / 0 / 2 | 0.996 | 277 / 0 / 3 | 0.995 | +0.002 (−0.004 to +0.007) |
| Merger agreement | 19 | 82 / 0 / 0 | 1.000 | 81 / 0 / 1 | 0.994 | +0.006 (0.000 to +0.019) |
| All classes | 177–178 | 640 / 18 / 52 | 0.948 | 640 / 15 / 48 | 0.953 | −0.005 (−0.015 to +0.004) |

The contract loss is in recall (−0.062, −0.112 to −0.021 *); precision −0.044 (−0.098 to +0.003). No
other class changes significantly in precision, recall or F1.

Basis (b), each arm on its own fields (not like-for-like):

| Class | Core counts | Core F1 | Legacy counts | Legacy F1 | Core − legacy F1 (95% interval) |
| --- | --- | ---: | --- | ---: | --- |
| Contract | 81 / 15 / 15 | 0.844 | 280 / 35 / 92 | 0.815 | +0.029 (−0.024 to +0.078) |
| Corporate record | 101 / 3 / 14 | 0.922 | 188 / 16 / 51 | 0.849 | +0.074 (+0.024 to +0.125) * |
| Correspondence | 98 / 0 / 21 | 0.903 | 212 / 38 / 64 | 0.806 | +0.097 (+0.034 to +0.154) * |
| Insurance claim | 278 / 0 / 2 | 0.996 | 459 / 194 / 93 | 0.762 | +0.235 (+0.212 to +0.256) * |
| Merger agreement | 82 / 0 / 0 | 1.000 | 256 / 6 / 21 | 0.950 | +0.050 (+0.031 to +0.072) * |
| All classes | 640 / 18 / 52 | 0.948 | 1,395 / 289 / 321 | 0.821 | +0.128 (+0.105 to +0.149) * |

Basis (b) says the legacy arm does worse on the fields core never asks for. It does not say core extracts
the shared fields better: basis (a) shows it does not. The core run's own whole-run figure (0.938, above)
has 66 misses where this table has 52 (legacy: 344 against 321). The cause, traced row by row:
the run totals score every row with event counts, so a document that went to review before extraction has
empty output and every truth label counts as missed, while this table keeps only documents with stored
extracted data. The never-extracted merger agreement gives 14 misses in both arms, and the corporate record
never extracted in the legacy arm gives 9 more there: 66 − 14 = 52 and 344 − 14 − 9 = 321. Correct and wrong
counts are the same in both tallies, and no other row contributes.

Documents without counts are left out, not counted as zero: the corporate record with no core truth (no
counts on basis (a) in either arm, or on basis (b) in the core arm), one document never extracted in either
arm, and one more never extracted in the legacy arm. Contract counts cover only `agreement_date`,
`parties` and `signatories`; CUAD is scored separately as clause presence.

## Fully correct documents (offline, 2026-12-09)

A document counts as fully correct when every scored field is right, with no wrong, missed or
hallucinated value; a partly right field counts as not correct. 177 documents are compared: two never
extracted (one in both arms, one in the legacy arm) and the corporate record with no core truth are left
out. The test is McNemar's exact test on the paired outcomes.

Shared core fields (the headline; paired columns are both / core only / legacy only / neither):

| Class | n | Core | Legacy | Paired | p |
| --- | ---: | ---: | ---: | --- | ---: |
| Contract | 40 | 22 (55.0%) | 29 (72.5%) | 22 / 0 / 7 / 11 | 0.016 |
| Corporate record | 38 | 23 (60.5%) | 22 (57.9%) | 21 / 2 / 1 / 14 | 1.0 |
| Correspondence | 40 | 25 (62.5%) | 24 (60.0%) | 23 / 2 / 1 / 14 | 1.0 |
| Insurance claim | 40 | 38 (95.0%) | 37 (92.5%) | 36 / 2 / 1 / 1 | 1.0 |
| Merger agreement | 19 | 19 (100%) | 18 (94.7%) | 18 / 1 / 0 / 0 | 1.0 |
| All classes | 177 | 127 (71.8%) | 130 (73.4%) | 120 / 7 / 10 / 40 | 0.63 |

Each arm on its own fields (not like-for-like: legacy is asked for many more fields per document):

| Class | n | Core | Legacy | Paired | p |
| --- | ---: | ---: | ---: | --- | ---: |
| Contract | 40 | 22 | 4 | 3 / 19 / 1 / 17 | 4.0e-5 |
| Corporate record | 38 | 23 | 7 | 7 / 16 / 0 / 15 | 3.1e-5 |
| Correspondence | 40 | 25 | 7 | 7 / 18 / 0 / 15 | 7.6e-6 |
| Insurance claim | 40 | 38 | 0 | 0 / 38 / 0 / 2 | 7.3e-12 |
| Merger agreement | 19 | 19 | 3 | 3 / 16 / 0 / 0 | 3.1e-5 |
| All classes | 177 | 127 (71.8%) | 21 (11.9%) | 20 / 107 / 1 / 49 | 6.7e-31 |

On the same fields the two arms deliver about the same number of fully correct documents, and contracts
are worse under core (seven fully correct only under legacy, including the misclassified contract; none
only under core). As configured, core delivers far more fully correct documents because it asks for fewer
fields; that is a statement about the configuration, not about extraction quality on the same fields.

## Noise check: unchanged legacy rerun (offline scoring, 2026-12-09)

Arm A was run again unchanged as `core-only-eval180-dev-arm-a-r2` (same spec hash, paused at 107 and
resumed; 180/180, 0 errors, $1.00 including $0.031 the provider did not report inline). All three runs are
scored on the core run's requested fields, paired bootstrap 2,000 draws, seed 0, McNemar exact test for
documents; 177 documents are scored in all three.

**Run-to-run noise (legacy rerun minus legacy), micro F1 on the core fields:**

| Class | Difference (95% interval) |
| --- | --- |
| Contract | −0.009 (−0.033 to +0.010) |
| Corporate record | −0.011 (−0.067 to +0.028) |
| Correspondence | −0.005 (−0.041 to +0.027) |
| Insurance claim | −0.004 (−0.011 to +0.002) |
| Merger agreement | +0.000 |
| All classes | −0.005 (−0.017 to +0.004) |

No class moves significantly. Fully correct documents: 130 against 128 of 177 (p = 0.79); contracts 29
against 28 (one document flips, p = 1); every other class p ≥ 0.63.

**The contract loss is larger than the noise.**

| Contracts | Micro F1 difference (95% interval) | Fully correct (of 40) |
| --- | --- | --- |
| Core minus legacy | −0.053 (−0.100 to −0.015) | 22 against 29, p = 0.016 |
| Core minus legacy rerun | −0.044 (−0.085 to −0.014) | 22 against 28, p = 0.031 |
| Legacy rerun minus legacy (noise) | −0.009 (−0.033 to +0.010) | 28 against 29, p = 1 |

Every discordant contract favours legacy (7 against the first run, 6 against the rerun, none the other way).
The loss is in recall: core minus rerun −0.062 (−0.122 to −0.011); precision −0.026, not significant.

**Core against the rerun, other classes:** corporate record +0.021 (−0.014 to +0.076), correspondence
+0.005 (−0.031 to +0.045), insurance claim +0.005 (+0.000 to +0.011), merger agreement +0.006 (+0.000 to
+0.019), all classes +0.001 (−0.010 to +0.012); fully correct 127 against 128 (p = 1). Only contracts
differ, as against the first run.

**Human review rate (gate basis, all 180 documents):**

| Run | Sent to review |
| --- | --- |
| Legacy | 86 (47.8%) |
| Legacy rerun | 94 (52.2%) |
| Core | 69 (38.3%) |

Between the legacy runs: 4.4 points, p = 0.20. Core against legacy: 37 documents reviewed only under
legacy, 20 only under core, p = 0.033; against the rerun 45 and 20, p = 0.003. The lower review rate holds
against both legacy runs.

**Wrong archives (pair basis, scorable archives):** legacy 15 of 91, legacy rerun 12 of 81, core 17 of
107. Core archives more documents correctly (90 against 76 and 69) at a similar wrong-archive rate (13 to
16%).

**Own fields (not like-for-like):** the two legacy runs agree within 0.004 micro F1; core's gain is +0.128
against the first run and +0.132 against the rerun.

**Reading:** the contract regression and the lower human review rate are real effects beyond run-to-run
noise; every other per-class difference is within it.

## Open questions

1. Whether the result holds on documents not used in tuning. A held-out check is the owner's call.
2. Report fixes: show both wrong-archive bases side by side, and report micro F1 over the counted rows with
   the count left out instead of leaving it empty.
