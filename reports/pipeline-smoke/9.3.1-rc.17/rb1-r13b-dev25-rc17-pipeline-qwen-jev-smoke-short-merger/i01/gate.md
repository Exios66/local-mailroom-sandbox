FAIL — wrong_archive_rate 0.333 > 0.02; review_rate 0.750 > 0.05

# Slice gate: `rb1-r13b-dev25-rc17-pipeline-qwen-jev-smoke-short-merger` (25 documents)

Run `rb1-r13b-dev25-rc17-pipeline-qwen-jev-smoke-short-merger`, dataset `Lucius-Morningstar/mailroom-dataset` @ `cb1e8c988bfd14bd2c6b425d0250a29ab391e8ea` (sha256 `46f13e207bf9f1311e294708be1ce6036d5e07b231616ae9acf23ca30c4d109c`), overlay `9.3.1-rc.17`, finished 2026-12-01T04:35:04.612+00:00 UTC; full report: [rb1-r13b-dev25-rc17-pipeline-qwen-jev-smoke-short-merger-i01.report.md](report/rb1-r13b-dev25-rc17-pipeline-qwen-jev-smoke-short-merger-i01.report.md).

## Classes

| Class | Gated | n | Review rate | Wrong-archive rate | Scorable / unscorable | Tokens/doc |
|---|---|---|---|---|---|---|
| contract | yes | 6 | 1.000 | — | 0 / 0 | 108170.500 |
| corporate_record | yes | 6 | 0.833 | 1.000 | 1 / 0 | 61938.667 |
| correspondence | yes | 6 | 0.500 | 0.333 | 3 / 0 | 36039.167 |
| insurance_claim | yes | 6 | 0.667 | 0.000 | 2 / 0 | 18119.167 |
| merger_agreement | no | 1 | 1.000 | — | 0 / 0 | 349854.000 |

Pooled over the gated classes: review rate 0.750 (Wilson 95% upper 0.880, bar 0.05); wrong-archive rate 0.333 (Wilson 95% upper 0.700, bar 0.02); scorable 6, unscorable 0; crashes 0, judge_error 0.
Qualifying archive yield (correct archives over gated documents): 0.167; measured spend over the gated classes $0.0484 (provider-reported cost, else token-price estimate; ungated classes excluded), per qualifying archive $0.0121.

Bars: quality 0.9, wrong-archive max 0.02, review max 0.05; per-class bars apply from n=500 (this slice: 25).

## Audit

Audit trail (ok): span mirror present; 25/25 documents linked to a span, 25/25 to a node log, 6/6 archived documents to an archive; missing: spans 0, nodes 0, archives 0.

## Buckets

| Cause | Count | Document (archive) | Span |
|---|---|---|---|
| judge:partial_exhausted | 10 | DOC-0a262afc80c73247 (no archive) | `2547d5f7d8718aac` |
|  |  | DOC-24e43ba24aba5657 (no archive) | `e2df3cd45f321312` |
|  |  | DOC-0c08bbb73a7c5edd (no archive) | `82dcae7ece580c31` |
|  |  | DOC-2aa6196b22606d9c (no archive) | `553ba3171a27c135` |
|  |  | DOC-5fc24327995cd03d (no archive) | `77c82cec1952e0d2` |
|  |  | DOC-39aa396025b48de0 (no archive) | `f8eac53e87f2eed6` |
|  |  | DOC-2ca896ed90170095 (no archive) | `5ec76bb84060af0f` |
|  |  | DOC-84f09002a69dc376 (no archive) | `a65364c91b935b34` |
|  |  | DOC-a27cfb1f32664541 (no archive) | `5f1965d98b0eece2` |
|  |  | DOC-192ea3aa38d315de (no archive) | `761ae592644ade92` |
| judge:judge_rejected | 5 | DOC-b152fb9e1eedb88f (no archive) | `f52e9b39748b8fc6` |
|  |  | DOC-a3ec1a93f53ef59f (no archive) | `e9aae83911f70e92` |
|  |  | DOC-ac48214468deb8dd (no archive) | `74aab8a59bc23404` |
|  |  | DOC-a4a29801ed53a8b1 (no archive) | `ef39873b4f3e2098` |
|  |  | DOC-320e4e74466e6922 (no archive) | `1b6a3126aac0b216` |
| classification:arbiter_escalated | 3 | DOC-913fb601430e0201 (no archive) | `33e3ab5f964b006a` |
|  |  | DOC-f6a85152d235f75b (no archive) | `c144ce21790502a2` |
|  |  | DOC-0bdda3ecc67bae80 (no archive) | `a7be7c3ebe797f0a` |
| extraction:missing_field | 1 | DOC-15b2776e13be1937 (`data/archive/SANDBOX-sandbox_pipeline_rb1-r13b-dev25-rc17-pipeline-qwen-jev-smoke-short-merger-DOC-15b2776e13be1937`) | `601f85d51a4fe8af` |
| extraction:wrong_value | 1 | DOC-d17434cee675cf41 (`data/archive/SANDBOX-sandbox_pipeline_rb1-r13b-dev25-rc17-pipeline-qwen-jev-smoke-short-merger-DOC-d17434cee675cf41`) | `75367d1ba94f3389` |
| mechanism:unmapped:guardrail | 1 | DOC-245be46fde113498 (no archive) | `2c9daf8a2265afeb` |

## Retry benefit

Re-extracted documents, first attempt against the kept extraction (first attempt vs kept extraction (quality-only counterfactual)).

| Scope | Retried | Scored | First score | Final score | Improved / worse / same | Qualifying | First met bar | Gained | Lost | Cost per qualifying |
|---|---|---|---|---|---|---|---|---|---|---|
| pooled | 13 | 13 | 0.735 | 0.774 | 4 / 5 / 4 | 0 | 2 | 0 | 2 | — |
| contract | 4 | 4 | 0.775 | 0.833 | 2 / 1 / 1 | 0 | 1 | 0 | 1 | — |
| corporate_record | 5 | 5 | 0.747 | 0.845 | 2 / 2 / 1 | 0 | 1 | 0 | 1 | — |
| correspondence | 3 | 3 | 0.612 | 0.545 | 0 / 1 / 2 | 0 | 0 | 0 | 0 | — |
| insurance_claim | 1 | 1 | 0.886 | 0.875 | 0 / 1 / 0 | 0 | 0 | 0 | 0 | — |

## Model calls

167 calls over 25 documents with per-agent usage: 6.68 per document.

| Agent | Calls | Per document | contract | corporate_record | correspondence | insurance_claim | merger_agreement |
|---|---:|---:|---:|---:|---:|---:|---:|
| judge | 54 | 2.16 | 2.00 | 2.67 | 3.17 | 0.83 | 2.00 |
| sorter | 25 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 |
| sorter_reviewer | 25 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 |
| arbiter | 23 | 0.92 | 0.83 | 1.17 | 1.00 | 0.67 | 1.00 |
| corporate_records_specialist | 11 | 0.44 | 0.00 | 1.83 | 0.00 | 0.00 | 0.00 |
| contracts_specialist | 10 | 0.40 | 1.67 | 0.00 | 0.00 | 0.00 | 0.00 |
| correspondence_specialist | 9 | 0.36 | 0.00 | 0.00 | 1.50 | 0.00 | 0.00 |
| insurance_claims_specialist | 5 | 0.20 | 0.00 | 0.00 | 0.00 | 0.83 | 0.00 |
| intake | 4 | 0.16 | 0.00 | 0.17 | 0.00 | 0.33 | 1.00 |
| merger_agreement_specialist | 1 | 0.04 | 0.00 | 0.00 | 0.00 | 0.00 | 1.00 |
| **all** | 167 | 6.68 | 6.50 | 7.83 | 7.67 | 4.67 | 7.00 |

Calls per document by outcome: correct_archive 5.00 (4 docs), review 6.79 (19 docs), wrong_archive 9.00 (2 docs).

## Documents

| Document | Class | Outcome | Score | Labelled | Cause | Archive | Span |
|---|---|---|---|---|---|---|---|
| DOC-b152fb9e1eedb88f | corporate_record | review | — | 6 | judge:judge_rejected | — | `f52e9b39748b8fc6` |
| DOC-0a262afc80c73247 | corporate_record | review | — | 7 | judge:partial_exhausted | — | `2547d5f7d8718aac` |
| DOC-24e43ba24aba5657 | corporate_record | review | — | 3 | judge:partial_exhausted | — | `e2df3cd45f321312` |
| DOC-15b2776e13be1937 | corporate_record | wrong_archive | 0.750 | 6 | extraction:missing_field | archive (`data/archive/SANDBOX-sandbox_pipeline_rb1-r13b-dev25-rc17-pipeline-qwen-jev-smoke-short-merger-DOC-15b2776e13be1937`) | `601f85d51a4fe8af` |
| DOC-0c08bbb73a7c5edd | corporate_record | review | — | 6 | judge:partial_exhausted | — | `82dcae7ece580c31` |
| DOC-2aa6196b22606d9c | corporate_record | review | — | 9 | judge:partial_exhausted | — | `553ba3171a27c135` |
| DOC-5fc24327995cd03d | contract | review | — | 9 | judge:partial_exhausted | — | `77c82cec1952e0d2` |
| DOC-39aa396025b48de0 | contract | review | — | 12 | judge:partial_exhausted | — | `f8eac53e87f2eed6` |
| DOC-2ca896ed90170095 | contract | review | — | 12 | judge:partial_exhausted | — | `5ec76bb84060af0f` |
| DOC-a3ec1a93f53ef59f | contract | review | — | 10 | judge:judge_rejected | — | `e9aae83911f70e92` |
| DOC-245be46fde113498 | contract | review | — | 5 | mechanism:unmapped:guardrail | — | `2c9daf8a2265afeb` |
| DOC-84f09002a69dc376 | contract | review | — | 13 | judge:partial_exhausted | — | `a65364c91b935b34` |
| DOC-ac48214468deb8dd | merger_agreement | review | — | 15 | judge:judge_rejected | — | `74aab8a59bc23404` |
| DOC-a27cfb1f32664541 | correspondence | review | — | 7 | judge:partial_exhausted | — | `5f1965d98b0eece2` |
| DOC-a4a29801ed53a8b1 | correspondence | review | — | 6 | judge:judge_rejected | — | `ef39873b4f3e2098` |
| DOC-39f0bf8b666ffa71 | correspondence | correct_archive | 1.000 | 7 | — | archive (`data/archive/SANDBOX-sandbox_pipeline_rb1-r13b-dev25-rc17-pipeline-qwen-jev-smoke-short-merger-DOC-39f0bf8b666ffa71`) | `71b5ef35cec48d85` |
| DOC-8177dbe54b1c38ca | correspondence | correct_archive | 1.000 | 7 | — | archive (`data/archive/SANDBOX-sandbox_pipeline_rb1-r13b-dev25-rc17-pipeline-qwen-jev-smoke-short-merger-DOC-8177dbe54b1c38ca`) | `e7dba4290bca8436` |
| DOC-d17434cee675cf41 | correspondence | wrong_archive | 0.600 | 5 | extraction:wrong_value | archive (`data/archive/SANDBOX-sandbox_pipeline_rb1-r13b-dev25-rc17-pipeline-qwen-jev-smoke-short-merger-DOC-d17434cee675cf41`) | `75367d1ba94f3389` |
| DOC-192ea3aa38d315de | correspondence | review | — | 7 | judge:partial_exhausted | — | `761ae592644ade92` |
| DOC-913fb601430e0201 | insurance_claim | review | — | 14 | classification:arbiter_escalated | — | `33e3ab5f964b006a` |
| DOC-f6a85152d235f75b | insurance_claim | review | — | 14 | classification:arbiter_escalated | — | `c144ce21790502a2` |
| DOC-407b17da23063e98 | insurance_claim | correct_archive | 0.926 | 14 | — | archive (`data/archive/SANDBOX-sandbox_pipeline_rb1-r13b-dev25-rc17-pipeline-qwen-jev-smoke-short-merger-DOC-407b17da23063e98`) | `505dde166c018492` |
| DOC-bbb397133e16676b | insurance_claim | correct_archive | 0.920 | 14 | — | archive (`data/archive/SANDBOX-sandbox_pipeline_rb1-r13b-dev25-rc17-pipeline-qwen-jev-smoke-short-merger-DOC-bbb397133e16676b`) | `c78c261a388c2845` |
| DOC-0bdda3ecc67bae80 | insurance_claim | review | — | 14 | classification:arbiter_escalated | — | `a7be7c3ebe797f0a` |
| DOC-320e4e74466e6922 | insurance_claim | review | — | 14 | judge:judge_rejected | — | `1b6a3126aac0b216` |
