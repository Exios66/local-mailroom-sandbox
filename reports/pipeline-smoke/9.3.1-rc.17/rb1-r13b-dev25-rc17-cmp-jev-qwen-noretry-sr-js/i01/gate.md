FAIL — wrong_archive_rate 0.375 > 0.02; review_rate 0.667 > 0.05

# Slice gate: `rb1-r13b-dev25-rc17-cmp-jev-qwen-noretry-sr-js` (25 documents)

Run `rb1-r13b-dev25-rc17-cmp-jev-qwen-noretry-sr-js`, dataset `Lucius-Morningstar/mailroom-dataset` @ `cb1e8c988bfd14bd2c6b425d0250a29ab391e8ea` (sha256 `46f13e207bf9f1311e294708be1ce6036d5e07b231616ae9acf23ca30c4d109c`), overlay `9.3.1-rc.17`, finished 2026-12-01T07:44:45.520+00:00 UTC; full report: [rb1-r13b-dev25-rc17-cmp-jev-qwen-noretry-sr-js-i01.report.md](report/rb1-r13b-dev25-rc17-cmp-jev-qwen-noretry-sr-js-i01.report.md).

## Classes

| Class | Gated | n | Review rate | Wrong-archive rate | Scorable / unscorable | Tokens/doc |
|---|---|---|---|---|---|---|
| contract | yes | 6 | 1.000 | — | 0 / 0 | 69010.333 |
| corporate_record | yes | 6 | 0.667 | 0.000 | 2 / 0 | 40814.500 |
| correspondence | yes | 6 | 0.500 | 0.333 | 3 / 0 | 26678.000 |
| insurance_claim | yes | 6 | 0.500 | 0.667 | 3 / 0 | 21921.333 |
| merger_agreement | no | 1 | 0.000 | 0.000 | 1 / 0 | 366414.000 |

Pooled over the gated classes: review rate 0.667 (Wilson 95% upper 0.820, bar 0.05); wrong-archive rate 0.375 (Wilson 95% upper 0.694, bar 0.02); scorable 8, unscorable 0; crashes 0, judge_error 0.
Qualifying archive yield (correct archives over gated documents): 0.208; measured spend over the gated classes $0.0411 (provider-reported cost, else token-price estimate; ungated classes excluded), per qualifying archive $0.0082.

Bars: quality 0.9, wrong-archive max 0.02, review max 0.05; per-class bars apply from n=500 (this slice: 25).

## Audit

Audit trail (ok): span mirror present; 25/25 documents linked to a span, 25/25 to a node log, 9/9 archived documents to an archive; missing: spans 0, nodes 0, archives 0.

## Buckets

| Cause | Count | Document (archive) | Span |
|---|---|---|---|
| judge:partial_exhausted | 11 | DOC-0a262afc80c73247 (no archive) | `4682d8e9c07fdc38` |
|  |  | DOC-15b2776e13be1937 (no archive) | `5ee6fffbf348ff24` |
|  |  | DOC-0c08bbb73a7c5edd (no archive) | `f3f440c37825be97` |
|  |  | DOC-2aa6196b22606d9c (no archive) | `328deb8d92828aa2` |
|  |  | DOC-39aa396025b48de0 (no archive) | `1365106d527ea069` |
|  |  | DOC-2ca896ed90170095 (no archive) | `63a39ddb0ff68ff6` |
|  |  | DOC-a3ec1a93f53ef59f (no archive) | `002a140e8ac7a019` |
|  |  | DOC-84f09002a69dc376 (no archive) | `9a3ee0e3977b455f` |
|  |  | DOC-a27cfb1f32664541 (no archive) | `62ce880bbba7cfd3` |
|  |  | DOC-d17434cee675cf41 (no archive) | `f0d53e6fcc90690f` |
|  |  | DOC-192ea3aa38d315de (no archive) | `f0ec0def809a5842` |
| classification:arbiter_escalated | 3 | DOC-913fb601430e0201 (no archive) | `695c32cad3dd7187` |
|  |  | DOC-f6a85152d235f75b (no archive) | `23b24a3d1a505f16` |
|  |  | DOC-407b17da23063e98 (no archive) | `dfecf148c99d99e0` |
| extraction:wrong_value | 2 | DOC-a4a29801ed53a8b1 (`data/archive/SANDBOX-sandbox_pipeline_rb1-r13b-dev25-rc17-cmp-jev-qwen-noretry-sr-js-DOC-a4a29801ed53a8b1`) | `6a02f5e6510828c3` |
|  |  | DOC-0bdda3ecc67bae80 (`data/archive/SANDBOX-sandbox_pipeline_rb1-r13b-dev25-rc17-cmp-jev-qwen-noretry-sr-js-DOC-0bdda3ecc67bae80`) | `9b39e8a6bb640196` |
| judge:judge_rejected | 2 | DOC-5fc24327995cd03d (no archive) | `d993efbbec78cde7` |
|  |  | DOC-245be46fde113498 (no archive) | `16cd62fa5d5221bd` |
| extraction:missing_field | 1 | DOC-320e4e74466e6922 (`data/archive/SANDBOX-sandbox_pipeline_rb1-r13b-dev25-rc17-cmp-jev-qwen-noretry-sr-js-DOC-320e4e74466e6922`) | `6f409db90eaeaa5d` |

## Retry benefit

Re-extracted documents, first attempt against the kept extraction (first attempt vs kept extraction (quality-only counterfactual)).

| Scope | Retried | Scored | First score | Final score | Improved / worse / same | Qualifying | First met bar | Gained | Lost | Cost per qualifying |
|---|---|---|---|---|---|---|---|---|---|---|
| pooled | 2 | 2 | 0.890 | 0.870 | 0 / 1 / 1 | 0 | 0 | 0 | 0 | — |
| insurance_claim | 2 | 2 | 0.890 | 0.870 | 0 / 1 / 1 | 0 | 0 | 0 | 0 | — |

## Model calls

119 calls over 25 documents with per-agent usage: 4.76 per document.

| Agent | Calls | Per document | contract | corporate_record | correspondence | insurance_claim | merger_agreement |
|---|---:|---:|---:|---:|---:|---:|---:|
| judge | 35 | 1.40 | 1.00 | 1.67 | 1.83 | 1.00 | 2.00 |
| sorter | 25 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 |
| sorter_reviewer | 25 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 |
| arbiter | 6 | 0.24 | 0.00 | 0.17 | 0.33 | 0.50 | 0.00 |
| contracts_specialist | 6 | 0.24 | 1.00 | 0.00 | 0.00 | 0.00 | 0.00 |
| corporate_records_specialist | 6 | 0.24 | 0.00 | 1.00 | 0.00 | 0.00 | 0.00 |
| correspondence_specialist | 6 | 0.24 | 0.00 | 0.00 | 1.00 | 0.00 | 0.00 |
| insurance_claims_specialist | 5 | 0.20 | 0.00 | 0.00 | 0.00 | 0.83 | 0.00 |
| intake | 4 | 0.16 | 0.00 | 0.17 | 0.00 | 0.33 | 1.00 |
| merger_agreement_specialist | 1 | 0.04 | 0.00 | 0.00 | 0.00 | 0.00 | 1.00 |
| **all** | 119 | 4.76 | 4.00 | 5.00 | 5.17 | 4.67 | 6.00 |

Calls per document by outcome: correct_archive 5.17 (6 docs), review 4.31 (16 docs), wrong_archive 6.33 (3 docs).

## Documents

| Document | Class | Outcome | Score | Labelled | Cause | Archive | Span |
|---|---|---|---|---|---|---|---|
| DOC-b152fb9e1eedb88f | corporate_record | correct_archive | 1.000 | 6 | — | archive (`data/archive/SANDBOX-sandbox_pipeline_rb1-r13b-dev25-rc17-cmp-jev-qwen-noretry-sr-js-DOC-b152fb9e1eedb88f`) | `01d8e1f379e125e6` |
| DOC-0a262afc80c73247 | corporate_record | review | — | 7 | judge:partial_exhausted | — | `4682d8e9c07fdc38` |
| DOC-24e43ba24aba5657 | corporate_record | correct_archive | 1.000 | 3 | — | archive (`data/archive/SANDBOX-sandbox_pipeline_rb1-r13b-dev25-rc17-cmp-jev-qwen-noretry-sr-js-DOC-24e43ba24aba5657`) | `a92cf06715f23c46` |
| DOC-15b2776e13be1937 | corporate_record | review | — | 6 | judge:partial_exhausted | — | `5ee6fffbf348ff24` |
| DOC-0c08bbb73a7c5edd | corporate_record | review | — | 6 | judge:partial_exhausted | — | `f3f440c37825be97` |
| DOC-2aa6196b22606d9c | corporate_record | review | — | 9 | judge:partial_exhausted | — | `328deb8d92828aa2` |
| DOC-5fc24327995cd03d | contract | review | — | 9 | judge:judge_rejected | — | `d993efbbec78cde7` |
| DOC-39aa396025b48de0 | contract | review | — | 12 | judge:partial_exhausted | — | `1365106d527ea069` |
| DOC-2ca896ed90170095 | contract | review | — | 12 | judge:partial_exhausted | — | `63a39ddb0ff68ff6` |
| DOC-a3ec1a93f53ef59f | contract | review | — | 10 | judge:partial_exhausted | — | `002a140e8ac7a019` |
| DOC-245be46fde113498 | contract | review | — | 5 | judge:judge_rejected | — | `16cd62fa5d5221bd` |
| DOC-84f09002a69dc376 | contract | review | — | 13 | judge:partial_exhausted | — | `9a3ee0e3977b455f` |
| DOC-ac48214468deb8dd | merger_agreement | correct_archive | 1.000 | 15 | — | archive (`data/archive/SANDBOX-sandbox_pipeline_rb1-r13b-dev25-rc17-cmp-jev-qwen-noretry-sr-js-DOC-ac48214468deb8dd`) | `2d12d46f5e2383ea` |
| DOC-a27cfb1f32664541 | correspondence | review | — | 7 | judge:partial_exhausted | — | `62ce880bbba7cfd3` |
| DOC-a4a29801ed53a8b1 | correspondence | wrong_archive | 0.833 | 6 | extraction:wrong_value | archive (`data/archive/SANDBOX-sandbox_pipeline_rb1-r13b-dev25-rc17-cmp-jev-qwen-noretry-sr-js-DOC-a4a29801ed53a8b1`) | `6a02f5e6510828c3` |
| DOC-39f0bf8b666ffa71 | correspondence | correct_archive | 1.000 | 7 | — | archive (`data/archive/SANDBOX-sandbox_pipeline_rb1-r13b-dev25-rc17-cmp-jev-qwen-noretry-sr-js-DOC-39f0bf8b666ffa71`) | `58b86e4d44116187` |
| DOC-8177dbe54b1c38ca | correspondence | correct_archive | 1.000 | 7 | — | archive (`data/archive/SANDBOX-sandbox_pipeline_rb1-r13b-dev25-rc17-cmp-jev-qwen-noretry-sr-js-DOC-8177dbe54b1c38ca`) | `0805449f16820b8b` |
| DOC-d17434cee675cf41 | correspondence | review | — | 5 | judge:partial_exhausted | — | `f0d53e6fcc90690f` |
| DOC-192ea3aa38d315de | correspondence | review | — | 7 | judge:partial_exhausted | — | `f0ec0def809a5842` |
| DOC-913fb601430e0201 | insurance_claim | review | — | 14 | classification:arbiter_escalated | — | `695c32cad3dd7187` |
| DOC-f6a85152d235f75b | insurance_claim | review | — | 14 | classification:arbiter_escalated | — | `23b24a3d1a505f16` |
| DOC-407b17da23063e98 | insurance_claim | review | — | 14 | classification:arbiter_escalated | — | `dfecf148c99d99e0` |
| DOC-bbb397133e16676b | insurance_claim | correct_archive | 0.918 | 14 | — | archive (`data/archive/SANDBOX-sandbox_pipeline_rb1-r13b-dev25-rc17-cmp-jev-qwen-noretry-sr-js-DOC-bbb397133e16676b`) | `3e241b217a5c49a7` |
| DOC-0bdda3ecc67bae80 | insurance_claim | wrong_archive | 0.895 | 14 | extraction:wrong_value | archive (`data/archive/SANDBOX-sandbox_pipeline_rb1-r13b-dev25-rc17-cmp-jev-qwen-noretry-sr-js-DOC-0bdda3ecc67bae80`) | `9b39e8a6bb640196` |
| DOC-320e4e74466e6922 | insurance_claim | wrong_archive | 0.845 | 14 | extraction:missing_field | archive (`data/archive/SANDBOX-sandbox_pipeline_rb1-r13b-dev25-rc17-cmp-jev-qwen-noretry-sr-js-DOC-320e4e74466e6922`) | `6f409db90eaeaa5d` |
