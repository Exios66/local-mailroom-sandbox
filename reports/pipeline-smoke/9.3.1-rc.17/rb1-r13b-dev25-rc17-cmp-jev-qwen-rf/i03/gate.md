FAIL — wrong_archive_rate 0.400 > 0.02; review_rate 0.583 > 0.05

# Slice gate: `rb1-r13b-dev25-rc17-cmp-jev-qwen-rf` (25 documents)

Run `rb1-r13b-dev25-rc17-cmp-jev-qwen-rf`, dataset `Lucius-Morningstar/mailroom-dataset` @ `cb1e8c988bfd14bd2c6b425d0250a29ab391e8ea` (sha256 `46f13e207bf9f1311e294708be1ce6036d5e07b231616ae9acf23ca30c4d109c`), overlay `9.3.1-rc.17`, finished 2026-12-01T06:08:06.581+00:00 UTC; full report: [rb1-r13b-dev25-rc17-cmp-jev-qwen-rf-i03.report.md](report/rb1-r13b-dev25-rc17-cmp-jev-qwen-rf-i03.report.md).

## Classes

| Class | Gated | n | Review rate | Wrong-archive rate | Scorable / unscorable | Tokens/doc |
|---|---|---|---|---|---|---|
| contract | yes | 6 | 1.000 | — | 0 / 0 | 116098.333 |
| corporate_record | yes | 6 | 0.500 | 0.333 | 3 / 0 | 47166.667 |
| correspondence | yes | 6 | 0.333 | 0.500 | 4 / 0 | 33134.333 |
| insurance_claim | yes | 6 | 0.500 | 0.333 | 3 / 0 | 19447.500 |
| merger_agreement | no | 1 | 0.000 | 0.000 | 1 / 0 | 366963.000 |

Pooled over the gated classes: review rate 0.583 (Wilson 95% upper 0.755, bar 0.05); wrong-archive rate 0.400 (Wilson 95% upper 0.687, bar 0.02); scorable 10, unscorable 0; crashes 0, judge_error 0.
Qualifying archive yield (correct archives over gated documents): 0.250; measured spend over the gated classes $0.0471 (provider-reported cost, else token-price estimate; ungated classes excluded), per qualifying archive $0.0079.

Bars: quality 0.9, wrong-archive max 0.02, review max 0.05; per-class bars apply from n=500 (this slice: 25).

## Audit

Audit trail (ok): span mirror present; 25/25 documents linked to a span, 25/25 to a node log, 11/11 archived documents to an archive; missing: spans 0, nodes 0, archives 0.

## Buckets

| Cause | Count | Document (archive) | Span |
|---|---|---|---|
| judge:partial_exhausted | 8 | DOC-0a262afc80c73247 (no archive) | `5c66b254b9ce90d0` |
|  |  | DOC-0c08bbb73a7c5edd (no archive) | `7111d3dcea323875` |
|  |  | DOC-2aa6196b22606d9c (no archive) | `89ca6fce22ad9739` |
|  |  | DOC-5fc24327995cd03d (no archive) | `a5da410b9b517af0` |
|  |  | DOC-39aa396025b48de0 (no archive) | `39d63543b530e4ed` |
|  |  | DOC-2ca896ed90170095 (no archive) | `91265b0218ee2f7f` |
|  |  | DOC-a3ec1a93f53ef59f (no archive) | `ace7f3f31d09e1cd` |
|  |  | DOC-192ea3aa38d315de (no archive) | `0a2f4a7493ccdc06` |
| extraction:wrong_value | 4 | DOC-15b2776e13be1937 (`data/archive/SANDBOX-sandbox_pipeline_rb1-r13b-dev25-rc17-cmp-jev-qwen-rf-DOC-15b2776e13be1937`) | `54752af535fef55e` |
|  |  | DOC-a4a29801ed53a8b1 (`data/archive/SANDBOX-sandbox_pipeline_rb1-r13b-dev25-rc17-cmp-jev-qwen-rf-DOC-a4a29801ed53a8b1`) | `a443efd24a95f49c` |
|  |  | DOC-d17434cee675cf41 (`data/archive/SANDBOX-sandbox_pipeline_rb1-r13b-dev25-rc17-cmp-jev-qwen-rf-DOC-d17434cee675cf41`) | `32bfc9f30cbd3adb` |
|  |  | DOC-0bdda3ecc67bae80 (no archive) | `c43e2e004cb2e0f6` |
| classification:arbiter_escalated | 2 | DOC-913fb601430e0201 (no archive) | `7cc7d8f49b62a439` |
|  |  | DOC-f6a85152d235f75b (no archive) | `263caef01152c6d6` |
| judge:judge_rejected | 2 | DOC-84f09002a69dc376 (no archive) | `a4cd7888c1a433d8` |
|  |  | DOC-a27cfb1f32664541 (no archive) | `196bc7c46b388ff4` |
| extraction:missing_field | 1 | DOC-320e4e74466e6922 (`data/archive/SANDBOX-sandbox_pipeline_rb1-r13b-dev25-rc17-cmp-jev-qwen-rf-DOC-320e4e74466e6922`) | `097e500a91d54cbf` |
| mechanism:unmapped:guardrail | 1 | DOC-245be46fde113498 (no archive) | `6ed0e8b42772de12` |

## Retry benefit

Re-extracted documents, first attempt against the kept extraction (first attempt vs kept extraction (quality-only counterfactual)).

| Scope | Retried | Scored | First score | Final score | Improved / worse / same | Qualifying | First met bar | Gained | Lost | Cost per qualifying |
|---|---|---|---|---|---|---|---|---|---|---|
| pooled | 13 | 13 | 0.729 | 0.714 | 6 / 6 / 1 | 0 | 1 | 0 | 1 | — |
| contract | 5 | 5 | 0.779 | 0.800 | 3 / 1 / 1 | 0 | 1 | 0 | 1 | — |
| corporate_record | 4 | 4 | 0.678 | 0.694 | 2 / 2 / 0 | 0 | 0 | 0 | 0 | — |
| correspondence | 3 | 3 | 0.659 | 0.546 | 1 / 2 / 0 | 0 | 0 | 0 | 0 | — |
| insurance_claim | 1 | 1 | 0.889 | 0.863 | 0 / 1 / 0 | 0 | 0 | 0 | 0 | — |

## Model calls

161 calls over 25 documents with per-agent usage: 6.44 per document.

| Agent | Calls | Per document | contract | corporate_record | correspondence | insurance_claim | merger_agreement |
|---|---:|---:|---:|---:|---:|---:|---:|
| judge | 54 | 2.16 | 2.17 | 2.50 | 2.67 | 1.33 | 2.00 |
| sorter | 25 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 |
| sorter_reviewer | 25 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 |
| arbiter | 17 | 0.68 | 0.83 | 0.83 | 0.83 | 0.33 | 0.00 |
| contracts_specialist | 11 | 0.44 | 1.83 | 0.00 | 0.00 | 0.00 | 0.00 |
| corporate_records_specialist | 10 | 0.40 | 0.00 | 1.67 | 0.00 | 0.00 | 0.00 |
| correspondence_specialist | 9 | 0.36 | 0.00 | 0.00 | 1.50 | 0.00 | 0.00 |
| insurance_claims_specialist | 5 | 0.20 | 0.00 | 0.00 | 0.00 | 0.83 | 0.00 |
| intake | 4 | 0.16 | 0.00 | 0.17 | 0.00 | 0.33 | 1.00 |
| merger_agreement_specialist | 1 | 0.04 | 0.00 | 0.00 | 0.00 | 0.00 | 1.00 |
| **all** | 161 | 6.44 | 6.83 | 7.17 | 7.00 | 4.83 | 6.00 |

Calls per document by outcome: correct_archive 5.14 (7 docs), review 6.93 (14 docs), wrong_archive 7.00 (4 docs).

## Documents

| Document | Class | Outcome | Score | Labelled | Cause | Archive | Span |
|---|---|---|---|---|---|---|---|
| DOC-b152fb9e1eedb88f | corporate_record | correct_archive | 1.000 | 6 | — | archive (`data/archive/SANDBOX-sandbox_pipeline_rb1-r13b-dev25-rc17-cmp-jev-qwen-rf-DOC-b152fb9e1eedb88f`) | `ff38d329a433baca` |
| DOC-0a262afc80c73247 | corporate_record | review | — | 7 | judge:partial_exhausted | — | `5c66b254b9ce90d0` |
| DOC-24e43ba24aba5657 | corporate_record | correct_archive | 1.000 | 3 | — | archive (`data/archive/SANDBOX-sandbox_pipeline_rb1-r13b-dev25-rc17-cmp-jev-qwen-rf-DOC-24e43ba24aba5657`) | `e7a4c53154cf18c5` |
| DOC-15b2776e13be1937 | corporate_record | wrong_archive | 0.833 | 6 | extraction:wrong_value | archive (`data/archive/SANDBOX-sandbox_pipeline_rb1-r13b-dev25-rc17-cmp-jev-qwen-rf-DOC-15b2776e13be1937`) | `54752af535fef55e` |
| DOC-0c08bbb73a7c5edd | corporate_record | review | — | 6 | judge:partial_exhausted | — | `7111d3dcea323875` |
| DOC-2aa6196b22606d9c | corporate_record | review | — | 9 | judge:partial_exhausted | — | `89ca6fce22ad9739` |
| DOC-5fc24327995cd03d | contract | review | — | 9 | judge:partial_exhausted | — | `a5da410b9b517af0` |
| DOC-39aa396025b48de0 | contract | review | — | 12 | judge:partial_exhausted | — | `39d63543b530e4ed` |
| DOC-2ca896ed90170095 | contract | review | — | 12 | judge:partial_exhausted | — | `91265b0218ee2f7f` |
| DOC-a3ec1a93f53ef59f | contract | review | — | 10 | judge:partial_exhausted | — | `ace7f3f31d09e1cd` |
| DOC-245be46fde113498 | contract | review | — | 5 | mechanism:unmapped:guardrail | — | `6ed0e8b42772de12` |
| DOC-84f09002a69dc376 | contract | review | — | 13 | judge:judge_rejected | — | `a4cd7888c1a433d8` |
| DOC-ac48214468deb8dd | merger_agreement | correct_archive | 1.000 | 15 | — | archive (`data/archive/SANDBOX-sandbox_pipeline_rb1-r13b-dev25-rc17-cmp-jev-qwen-rf-DOC-ac48214468deb8dd`) | `7acd0854f9219cd7` |
| DOC-a27cfb1f32664541 | correspondence | review | — | 7 | judge:judge_rejected | — | `196bc7c46b388ff4` |
| DOC-a4a29801ed53a8b1 | correspondence | wrong_archive | 0.833 | 6 | extraction:wrong_value | archive (`data/archive/SANDBOX-sandbox_pipeline_rb1-r13b-dev25-rc17-cmp-jev-qwen-rf-DOC-a4a29801ed53a8b1`) | `a443efd24a95f49c` |
| DOC-39f0bf8b666ffa71 | correspondence | correct_archive | 1.000 | 7 | — | archive (`data/archive/SANDBOX-sandbox_pipeline_rb1-r13b-dev25-rc17-cmp-jev-qwen-rf-DOC-39f0bf8b666ffa71`) | `6b04df980e1878fc` |
| DOC-8177dbe54b1c38ca | correspondence | correct_archive | 1.000 | 7 | — | archive (`data/archive/SANDBOX-sandbox_pipeline_rb1-r13b-dev25-rc17-cmp-jev-qwen-rf-DOC-8177dbe54b1c38ca`) | `42a79889fec1e27a` |
| DOC-d17434cee675cf41 | correspondence | wrong_archive | 0.600 | 5 | extraction:wrong_value | archive (`data/archive/SANDBOX-sandbox_pipeline_rb1-r13b-dev25-rc17-cmp-jev-qwen-rf-DOC-d17434cee675cf41`) | `32bfc9f30cbd3adb` |
| DOC-192ea3aa38d315de | correspondence | review | — | 7 | judge:partial_exhausted | — | `0a2f4a7493ccdc06` |
| DOC-913fb601430e0201 | insurance_claim | review | — | 14 | classification:arbiter_escalated | — | `7cc7d8f49b62a439` |
| DOC-f6a85152d235f75b | insurance_claim | review | — | 14 | classification:arbiter_escalated | — | `263caef01152c6d6` |
| DOC-407b17da23063e98 | insurance_claim | correct_archive | 0.926 | 14 | — | archive (`data/archive/SANDBOX-sandbox_pipeline_rb1-r13b-dev25-rc17-cmp-jev-qwen-rf-DOC-407b17da23063e98`) | `84a2b06f44a7fbf6` |
| DOC-bbb397133e16676b | insurance_claim | correct_archive | 0.915 | 14 | — | archive (`data/archive/SANDBOX-sandbox_pipeline_rb1-r13b-dev25-rc17-cmp-jev-qwen-rf-DOC-bbb397133e16676b`) | `46e3d878c4a9be86` |
| DOC-0bdda3ecc67bae80 | insurance_claim | review | — | 14 | extraction:wrong_value | — | `c43e2e004cb2e0f6` |
| DOC-320e4e74466e6922 | insurance_claim | wrong_archive | 0.859 | 14 | extraction:missing_field | archive (`data/archive/SANDBOX-sandbox_pipeline_rb1-r13b-dev25-rc17-cmp-jev-qwen-rf-DOC-320e4e74466e6922`) | `097e500a91d54cbf` |
