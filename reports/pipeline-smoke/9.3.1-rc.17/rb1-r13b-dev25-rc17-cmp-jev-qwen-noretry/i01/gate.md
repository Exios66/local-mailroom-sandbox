FAIL — wrong_archive_rate 0.429 > 0.02; review_rate 0.708 > 0.05; 1 judge_error document(s)

# Slice gate: `rb1-r13b-dev25-rc17-cmp-jev-qwen-noretry` (25 documents)

Run `rb1-r13b-dev25-rc17-cmp-jev-qwen-noretry`, dataset `Lucius-Morningstar/mailroom-dataset` @ `cb1e8c988bfd14bd2c6b425d0250a29ab391e8ea` (sha256 `46f13e207bf9f1311e294708be1ce6036d5e07b231616ae9acf23ca30c4d109c`), overlay `9.3.1-rc.17`, finished 2026-12-01T06:42:15.737+00:00 UTC; full report: [rb1-r13b-dev25-rc17-cmp-jev-qwen-noretry-i01.report.md](report/rb1-r13b-dev25-rc17-cmp-jev-qwen-noretry-i01.report.md).

## Classes

| Class | Gated | n | Review rate | Wrong-archive rate | Scorable / unscorable | Tokens/doc |
|---|---|---|---|---|---|---|
| contract | yes | 6 | 1.000 | — | 0 / 0 | 64363.833 |
| corporate_record | yes | 6 | 0.667 | 0.000 | 2 / 0 | 34290.167 |
| correspondence | yes | 6 | 0.500 | 0.667 | 3 / 0 | 23911.333 |
| insurance_claim | yes | 6 | 0.667 | 0.500 | 2 / 0 | 18861.167 |
| merger_agreement | no | 1 | 0.000 | 0.000 | 1 / 0 | 366373.000 |

Pooled over the gated classes: review rate 0.708 (Wilson 95% upper 0.851, bar 0.05); wrong-archive rate 0.429 (Wilson 95% upper 0.750, bar 0.02); scorable 7, unscorable 0; crashes 0, judge_error 1.
Qualifying archive yield (correct archives over gated documents): 0.167; measured spend over the gated classes $0.0314 (provider-reported cost, else token-price estimate; ungated classes excluded), per qualifying archive $0.0079.

Bars: quality 0.9, wrong-archive max 0.02, review max 0.05; per-class bars apply from n=500 (this slice: 25).

## Audit

Audit trail (ok): span mirror present; 25/25 documents linked to a span, 25/25 to a node log, 8/8 archived documents to an archive; missing: spans 0, nodes 0, archives 0.

## Buckets

| Cause | Count | Document (archive) | Span |
|---|---|---|---|
| judge:partial_exhausted | 10 | DOC-0a262afc80c73247 (no archive) | `24a2df4be1822597` |
|  |  | DOC-15b2776e13be1937 (no archive) | `5ecacf75af248b59` |
|  |  | DOC-0c08bbb73a7c5edd (no archive) | `5d91bed7c5bb7324` |
|  |  | DOC-2ca896ed90170095 (no archive) | `5ec3616df73a6fc4` |
|  |  | DOC-84f09002a69dc376 (no archive) | `98eb4cd2817c3d50` |
|  |  | DOC-a27cfb1f32664541 (no archive) | `42909b31af6c467b` |
|  |  | DOC-39f0bf8b666ffa71 (no archive) | `b85d555a6ccafff3` |
|  |  | DOC-d17434cee675cf41 (no archive) | `8ddeb07be7dfa1de` |
|  |  | DOC-bbb397133e16676b (no archive) | `85dc5bae6871e48f` |
|  |  | DOC-0bdda3ecc67bae80 (no archive) | `a6d6e8b64f808753` |
| judge:judge_rejected | 3 | DOC-5fc24327995cd03d (no archive) | `349216571a589f83` |
|  |  | DOC-39aa396025b48de0 (no archive) | `7533b73a25834f88` |
|  |  | DOC-a3ec1a93f53ef59f (no archive) | `b9cc610a01285c35` |
| classification:arbiter_escalated | 2 | DOC-913fb601430e0201 (no archive) | `ff23655b55cafae7` |
|  |  | DOC-f6a85152d235f75b (no archive) | `7139189a721f7c77` |
| extraction:missing_field | 2 | DOC-245be46fde113498 (no archive) | `d0fd478a5011b493` |
|  |  | DOC-320e4e74466e6922 (`data/archive/SANDBOX-sandbox_pipeline_rb1-r13b-dev25-rc17-cmp-jev-qwen-noretry-DOC-320e4e74466e6922`) | `42dfff99ac511ff9` |
| extraction:wrong_value | 2 | DOC-a4a29801ed53a8b1 (`data/archive/SANDBOX-sandbox_pipeline_rb1-r13b-dev25-rc17-cmp-jev-qwen-noretry-DOC-a4a29801ed53a8b1`) | `2cc692f8bed52c81` |
|  |  | DOC-192ea3aa38d315de (`data/archive/SANDBOX-sandbox_pipeline_rb1-r13b-dev25-rc17-cmp-jev-qwen-noretry-DOC-192ea3aa38d315de`) | `e06930d5cc7fc133` |
| mechanism:judge_error | 1 | DOC-2aa6196b22606d9c (no archive) | `ab7f506529b28ba1` |

## Model calls

117 calls over 25 documents with per-agent usage: 4.68 per document.

| Agent | Calls | Per document | contract | corporate_record | correspondence | insurance_claim | merger_agreement |
|---|---:|---:|---:|---:|---:|---:|---:|
| judge | 35 | 1.40 | 1.00 | 1.17 | 2.00 | 1.33 | 2.00 |
| sorter | 25 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 |
| sorter_reviewer | 25 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 |
| contracts_specialist | 6 | 0.24 | 1.00 | 0.00 | 0.00 | 0.00 | 0.00 |
| corporate_records_specialist | 6 | 0.24 | 0.00 | 1.00 | 0.00 | 0.00 | 0.00 |
| correspondence_specialist | 6 | 0.24 | 0.00 | 0.00 | 1.00 | 0.00 | 0.00 |
| arbiter | 5 | 0.20 | 0.00 | 0.17 | 0.33 | 0.33 | 0.00 |
| insurance_claims_specialist | 4 | 0.16 | 0.00 | 0.00 | 0.00 | 0.67 | 0.00 |
| intake | 4 | 0.16 | 0.00 | 0.17 | 0.00 | 0.33 | 1.00 |
| merger_agreement_specialist | 1 | 0.04 | 0.00 | 0.00 | 0.00 | 0.00 | 1.00 |
| **all** | 117 | 4.68 | 4.00 | 4.50 | 5.33 | 4.67 | 6.00 |

Calls per document by outcome: correct_archive 5.20 (5 docs), review 4.41 (17 docs), wrong_archive 5.33 (3 docs).

## Documents

| Document | Class | Outcome | Score | Labelled | Cause | Archive | Span |
|---|---|---|---|---|---|---|---|
| DOC-b152fb9e1eedb88f | corporate_record | correct_archive | 1.000 | 6 | — | archive (`data/archive/SANDBOX-sandbox_pipeline_rb1-r13b-dev25-rc17-cmp-jev-qwen-noretry-DOC-b152fb9e1eedb88f`) | `522965c3721060d5` |
| DOC-0a262afc80c73247 | corporate_record | review | — | 7 | judge:partial_exhausted | — | `24a2df4be1822597` |
| DOC-24e43ba24aba5657 | corporate_record | correct_archive | 1.000 | 3 | — | archive (`data/archive/SANDBOX-sandbox_pipeline_rb1-r13b-dev25-rc17-cmp-jev-qwen-noretry-DOC-24e43ba24aba5657`) | `a451796f43e6d0ee` |
| DOC-15b2776e13be1937 | corporate_record | review | — | 6 | judge:partial_exhausted | — | `5ecacf75af248b59` |
| DOC-0c08bbb73a7c5edd | corporate_record | review | — | 6 | judge:partial_exhausted | — | `5d91bed7c5bb7324` |
| DOC-2aa6196b22606d9c | corporate_record | review | — | 9 | mechanism:judge_error | — | `ab7f506529b28ba1` |
| DOC-5fc24327995cd03d | contract | review | — | 9 | judge:judge_rejected | — | `349216571a589f83` |
| DOC-39aa396025b48de0 | contract | review | — | 12 | judge:judge_rejected | — | `7533b73a25834f88` |
| DOC-2ca896ed90170095 | contract | review | — | 12 | judge:partial_exhausted | — | `5ec3616df73a6fc4` |
| DOC-a3ec1a93f53ef59f | contract | review | — | 10 | judge:judge_rejected | — | `b9cc610a01285c35` |
| DOC-245be46fde113498 | contract | review | — | 5 | extraction:missing_field | — | `d0fd478a5011b493` |
| DOC-84f09002a69dc376 | contract | review | — | 13 | judge:partial_exhausted | — | `98eb4cd2817c3d50` |
| DOC-ac48214468deb8dd | merger_agreement | correct_archive | 1.000 | 15 | — | archive (`data/archive/SANDBOX-sandbox_pipeline_rb1-r13b-dev25-rc17-cmp-jev-qwen-noretry-DOC-ac48214468deb8dd`) | `7cfa26eba2e869a5` |
| DOC-a27cfb1f32664541 | correspondence | review | — | 7 | judge:partial_exhausted | — | `42909b31af6c467b` |
| DOC-a4a29801ed53a8b1 | correspondence | wrong_archive | 0.833 | 6 | extraction:wrong_value | archive (`data/archive/SANDBOX-sandbox_pipeline_rb1-r13b-dev25-rc17-cmp-jev-qwen-noretry-DOC-a4a29801ed53a8b1`) | `2cc692f8bed52c81` |
| DOC-39f0bf8b666ffa71 | correspondence | review | — | 7 | judge:partial_exhausted | — | `b85d555a6ccafff3` |
| DOC-8177dbe54b1c38ca | correspondence | correct_archive | 1.000 | 7 | — | archive (`data/archive/SANDBOX-sandbox_pipeline_rb1-r13b-dev25-rc17-cmp-jev-qwen-noretry-DOC-8177dbe54b1c38ca`) | `1720f51449d01e87` |
| DOC-d17434cee675cf41 | correspondence | review | — | 5 | judge:partial_exhausted | — | `8ddeb07be7dfa1de` |
| DOC-192ea3aa38d315de | correspondence | wrong_archive | 0.535 | 7 | extraction:wrong_value | archive (`data/archive/SANDBOX-sandbox_pipeline_rb1-r13b-dev25-rc17-cmp-jev-qwen-noretry-DOC-192ea3aa38d315de`) | `e06930d5cc7fc133` |
| DOC-913fb601430e0201 | insurance_claim | review | — | 14 | classification:arbiter_escalated | — | `ff23655b55cafae7` |
| DOC-f6a85152d235f75b | insurance_claim | review | — | 14 | classification:arbiter_escalated | — | `7139189a721f7c77` |
| DOC-407b17da23063e98 | insurance_claim | correct_archive | 0.930 | 14 | — | archive (`data/archive/SANDBOX-sandbox_pipeline_rb1-r13b-dev25-rc17-cmp-jev-qwen-noretry-DOC-407b17da23063e98`) | `270be0ba15655d43` |
| DOC-bbb397133e16676b | insurance_claim | review | — | 14 | judge:partial_exhausted | — | `85dc5bae6871e48f` |
| DOC-0bdda3ecc67bae80 | insurance_claim | review | — | 14 | judge:partial_exhausted | — | `a6d6e8b64f808753` |
| DOC-320e4e74466e6922 | insurance_claim | wrong_archive | 0.855 | 14 | extraction:missing_field | archive (`data/archive/SANDBOX-sandbox_pipeline_rb1-r13b-dev25-rc17-cmp-jev-qwen-noretry-DOC-320e4e74466e6922`) | `42dfff99ac511ff9` |
