FAIL — wrong_archive_rate 0.125 > 0.02; review_rate 0.667 > 0.05

# Slice gate: `rb1-r13b-dev25-rc17-cmp-jev-qwen-noretry-sr-iv7` (25 documents)

Run `rb1-r13b-dev25-rc17-cmp-jev-qwen-noretry-sr-iv7`, dataset `Lucius-Morningstar/mailroom-dataset` @ `cb1e8c988bfd14bd2c6b425d0250a29ab391e8ea` (sha256 `46f13e207bf9f1311e294708be1ce6036d5e07b231616ae9acf23ca30c4d109c`), overlay `9.3.1-rc.17`, finished 2026-12-01T07:57:26.695+00:00 UTC; full report: [rb1-r13b-dev25-rc17-cmp-jev-qwen-noretry-sr-iv7-i01.report.md](report/rb1-r13b-dev25-rc17-cmp-jev-qwen-noretry-sr-iv7-i01.report.md).

## Classes

| Class | Gated | n | Review rate | Wrong-archive rate | Scorable / unscorable | Tokens/doc |
|---|---|---|---|---|---|---|
| contract | yes | 6 | 1.000 | — | 0 / 0 | 69178.000 |
| corporate_record | yes | 6 | 0.667 | 0.000 | 2 / 0 | 38358.167 |
| correspondence | yes | 6 | 0.500 | 0.333 | 3 / 0 | 27255.000 |
| insurance_claim | yes | 6 | 0.500 | 0.000 | 3 / 0 | 22919.500 |
| merger_agreement | no | 1 | 0.000 | 0.000 | 1 / 0 | 614853.000 |

Pooled over the gated classes: review rate 0.667 (Wilson 95% upper 0.820, bar 0.05); wrong-archive rate 0.125 (Wilson 95% upper 0.471, bar 0.02); scorable 8, unscorable 0; crashes 0, judge_error 0.
Qualifying archive yield (correct archives over gated documents): 0.292; measured spend over the gated classes $0.0442 (provider-reported cost, else token-price estimate; ungated classes excluded), per qualifying archive $0.0063.

Bars: quality 0.9, wrong-archive max 0.02, review max 0.05; per-class bars apply from n=500 (this slice: 25).

## Audit

Audit trail (ok): span mirror present; 25/25 documents linked to a span, 25/25 to a node log, 9/9 archived documents to an archive; missing: spans 0, nodes 0, archives 0.

## Buckets

| Cause | Count | Document (archive) | Span |
|---|---|---|---|
| judge:partial_exhausted | 11 | DOC-0a262afc80c73247 (no archive) | `45230ec4eafc3c1e` |
|  |  | DOC-15b2776e13be1937 (no archive) | `5dba590d6530a271` |
|  |  | DOC-0c08bbb73a7c5edd (no archive) | `9c66cfff6f2872d8` |
|  |  | DOC-2aa6196b22606d9c (no archive) | `164e1b16d50e75ba` |
|  |  | DOC-5fc24327995cd03d (no archive) | `68bd9949e2e16553` |
|  |  | DOC-39aa396025b48de0 (no archive) | `254a95b40d581c03` |
|  |  | DOC-2ca896ed90170095 (no archive) | `d8a4f2339e453593` |
|  |  | DOC-84f09002a69dc376 (no archive) | `65a196dcf57fc047` |
|  |  | DOC-a27cfb1f32664541 (no archive) | `4d763b13ee16fcee` |
|  |  | DOC-192ea3aa38d315de (no archive) | `88245e804dda7324` |
|  |  | DOC-0bdda3ecc67bae80 (no archive) | `28cfa2d53c46fe9a` |
| judge:judge_rejected | 3 | DOC-a3ec1a93f53ef59f (no archive) | `bb88253bcc41d09f` |
|  |  | DOC-245be46fde113498 (no archive) | `c035d8c4ba763e0a` |
|  |  | DOC-d17434cee675cf41 (no archive) | `5769a8b0ba9cb2e7` |
| classification:arbiter_escalated | 2 | DOC-913fb601430e0201 (no archive) | `6aba937df3fe38ee` |
|  |  | DOC-f6a85152d235f75b (no archive) | `b6c2bfa8257682ef` |
| extraction:wrong_value | 1 | DOC-a4a29801ed53a8b1 (`data/archive/SANDBOX-sandbox_pipeline_rb1-r13b-dev25-rc17-cmp-jev-qwen-noretry-sr-iv7-DOC-a4a29801ed53a8b1`) | `8b1680db0dfa9581` |

## Retry benefit

Re-extracted documents, first attempt against the kept extraction (first attempt vs kept extraction (quality-only counterfactual)).

| Scope | Retried | Scored | First score | Final score | Improved / worse / same | Qualifying | First met bar | Gained | Lost | Cost per qualifying |
|---|---|---|---|---|---|---|---|---|---|---|
| pooled | 2 | 2 | 0.954 | 0.961 | 1 / 0 / 1 | 1 | 2 | 0 | 1 | $0.0621 |
| insurance_claim | 1 | 1 | 0.909 | 0.923 | 1 / 0 / 0 | 0 | 1 | 0 | 1 | — |
| merger_agreement | 1 | 1 | 1.000 | 1.000 | 0 / 0 / 1 | 1 | 1 | 0 | 0 | $0.0595 |

## Model calls

123 calls over 25 documents with per-agent usage: 4.92 per document.

| Agent | Calls | Per document | contract | corporate_record | correspondence | insurance_claim | merger_agreement |
|---|---:|---:|---:|---:|---:|---:|---:|
| judge | 38 | 1.52 | 1.00 | 1.33 | 2.00 | 1.33 | 4.00 |
| sorter | 25 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 |
| sorter_reviewer | 25 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 |
| arbiter | 6 | 0.24 | 0.00 | 0.17 | 0.33 | 0.33 | 1.00 |
| contracts_specialist | 6 | 0.24 | 1.00 | 0.00 | 0.00 | 0.00 | 0.00 |
| corporate_records_specialist | 6 | 0.24 | 0.00 | 1.00 | 0.00 | 0.00 | 0.00 |
| correspondence_specialist | 6 | 0.24 | 0.00 | 0.00 | 1.00 | 0.00 | 0.00 |
| insurance_claims_specialist | 5 | 0.20 | 0.00 | 0.00 | 0.00 | 0.83 | 0.00 |
| intake | 4 | 0.16 | 0.00 | 0.17 | 0.00 | 0.33 | 1.00 |
| merger_agreement_specialist | 2 | 0.08 | 0.00 | 0.00 | 0.00 | 0.00 | 2.00 |
| **all** | 123 | 4.92 | 4.00 | 4.67 | 5.33 | 4.83 | 10.00 |

Calls per document by outcome: correct_archive 5.75 (8 docs), review 4.50 (16 docs), wrong_archive 5.00 (1 docs).

## Documents

| Document | Class | Outcome | Score | Labelled | Cause | Archive | Span |
|---|---|---|---|---|---|---|---|
| DOC-b152fb9e1eedb88f | corporate_record | correct_archive | 1.000 | 6 | — | archive (`data/archive/SANDBOX-sandbox_pipeline_rb1-r13b-dev25-rc17-cmp-jev-qwen-noretry-sr-iv7-DOC-b152fb9e1eedb88f`) | `ac924303f816b11e` |
| DOC-0a262afc80c73247 | corporate_record | review | — | 7 | judge:partial_exhausted | — | `45230ec4eafc3c1e` |
| DOC-24e43ba24aba5657 | corporate_record | correct_archive | 1.000 | 3 | — | archive (`data/archive/SANDBOX-sandbox_pipeline_rb1-r13b-dev25-rc17-cmp-jev-qwen-noretry-sr-iv7-DOC-24e43ba24aba5657`) | `51b0dd9ec2af4969` |
| DOC-15b2776e13be1937 | corporate_record | review | — | 6 | judge:partial_exhausted | — | `5dba590d6530a271` |
| DOC-0c08bbb73a7c5edd | corporate_record | review | — | 6 | judge:partial_exhausted | — | `9c66cfff6f2872d8` |
| DOC-2aa6196b22606d9c | corporate_record | review | — | 9 | judge:partial_exhausted | — | `164e1b16d50e75ba` |
| DOC-5fc24327995cd03d | contract | review | — | 9 | judge:partial_exhausted | — | `68bd9949e2e16553` |
| DOC-39aa396025b48de0 | contract | review | — | 12 | judge:partial_exhausted | — | `254a95b40d581c03` |
| DOC-2ca896ed90170095 | contract | review | — | 12 | judge:partial_exhausted | — | `d8a4f2339e453593` |
| DOC-a3ec1a93f53ef59f | contract | review | — | 10 | judge:judge_rejected | — | `bb88253bcc41d09f` |
| DOC-245be46fde113498 | contract | review | — | 5 | judge:judge_rejected | — | `c035d8c4ba763e0a` |
| DOC-84f09002a69dc376 | contract | review | — | 13 | judge:partial_exhausted | — | `65a196dcf57fc047` |
| DOC-ac48214468deb8dd | merger_agreement | correct_archive | 1.000 | 15 | — | archive (`data/archive/SANDBOX-sandbox_pipeline_rb1-r13b-dev25-rc17-cmp-jev-qwen-noretry-sr-iv7-DOC-ac48214468deb8dd`) | `f9ce02208939d658` |
| DOC-a27cfb1f32664541 | correspondence | review | — | 7 | judge:partial_exhausted | — | `4d763b13ee16fcee` |
| DOC-a4a29801ed53a8b1 | correspondence | wrong_archive | 0.833 | 6 | extraction:wrong_value | archive (`data/archive/SANDBOX-sandbox_pipeline_rb1-r13b-dev25-rc17-cmp-jev-qwen-noretry-sr-iv7-DOC-a4a29801ed53a8b1`) | `8b1680db0dfa9581` |
| DOC-39f0bf8b666ffa71 | correspondence | correct_archive | 1.000 | 7 | — | archive (`data/archive/SANDBOX-sandbox_pipeline_rb1-r13b-dev25-rc17-cmp-jev-qwen-noretry-sr-iv7-DOC-39f0bf8b666ffa71`) | `896762095a1ab1e2` |
| DOC-8177dbe54b1c38ca | correspondence | correct_archive | 1.000 | 7 | — | archive (`data/archive/SANDBOX-sandbox_pipeline_rb1-r13b-dev25-rc17-cmp-jev-qwen-noretry-sr-iv7-DOC-8177dbe54b1c38ca`) | `12b2ecf8f0a20eb8` |
| DOC-d17434cee675cf41 | correspondence | review | — | 5 | judge:judge_rejected | — | `5769a8b0ba9cb2e7` |
| DOC-192ea3aa38d315de | correspondence | review | — | 7 | judge:partial_exhausted | — | `88245e804dda7324` |
| DOC-913fb601430e0201 | insurance_claim | review | — | 14 | classification:arbiter_escalated | — | `6aba937df3fe38ee` |
| DOC-f6a85152d235f75b | insurance_claim | review | — | 14 | classification:arbiter_escalated | — | `b6c2bfa8257682ef` |
| DOC-407b17da23063e98 | insurance_claim | correct_archive | 0.928 | 14 | — | archive (`data/archive/SANDBOX-sandbox_pipeline_rb1-r13b-dev25-rc17-cmp-jev-qwen-noretry-sr-iv7-DOC-407b17da23063e98`) | `dc09f0f6a3873e67` |
| DOC-bbb397133e16676b | insurance_claim | correct_archive | 0.917 | 14 | — | archive (`data/archive/SANDBOX-sandbox_pipeline_rb1-r13b-dev25-rc17-cmp-jev-qwen-noretry-sr-iv7-DOC-bbb397133e16676b`) | `97975de31c8954ef` |
| DOC-0bdda3ecc67bae80 | insurance_claim | review | — | 14 | judge:partial_exhausted | — | `28cfa2d53c46fe9a` |
| DOC-320e4e74466e6922 | insurance_claim | correct_archive | 0.955 | 14 | — | archive (`data/archive/SANDBOX-sandbox_pipeline_rb1-r13b-dev25-rc17-cmp-jev-qwen-noretry-sr-iv7-DOC-320e4e74466e6922`) | `35a8d3c9c1e0c9b5` |
