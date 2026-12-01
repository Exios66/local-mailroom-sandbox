FAIL — wrong_archive_rate 0.250 > 0.02; review_rate 0.667 > 0.05

# Slice gate: `rb1-r13b-dev25-rc17-cmp-jev-qwen-noretry-sr-rv` (25 documents)

Run `rb1-r13b-dev25-rc17-cmp-jev-qwen-noretry-sr-rv`, dataset `Lucius-Morningstar/mailroom-dataset` @ `cb1e8c988bfd14bd2c6b425d0250a29ab391e8ea` (sha256 `46f13e207bf9f1311e294708be1ce6036d5e07b231616ae9acf23ca30c4d109c`), overlay `9.3.1-rc.17`, finished 2026-12-01T07:50:54.446+00:00 UTC; full report: [rb1-r13b-dev25-rc17-cmp-jev-qwen-noretry-sr-rv-i01.report.md](report/rb1-r13b-dev25-rc17-cmp-jev-qwen-noretry-sr-rv-i01.report.md).

## Classes

| Class | Gated | n | Review rate | Wrong-archive rate | Scorable / unscorable | Tokens/doc |
|---|---|---|---|---|---|---|
| contract | yes | 6 | 1.000 | — | 0 / 0 | 71273.667 |
| corporate_record | yes | 6 | 0.667 | 0.500 | 2 / 0 | 39208.333 |
| correspondence | yes | 6 | 0.500 | 0.333 | 3 / 0 | 25579.000 |
| insurance_claim | yes | 6 | 0.500 | 0.000 | 3 / 0 | 22286.167 |
| merger_agreement | no | 1 | 0.000 | 0.000 | 1 / 0 | 366189.000 |

Pooled over the gated classes: review rate 0.667 (Wilson 95% upper 0.820, bar 0.05); wrong-archive rate 0.250 (Wilson 95% upper 0.591, bar 0.02); scorable 8, unscorable 0; crashes 0, judge_error 0.
Qualifying archive yield (correct archives over gated documents): 0.250; measured spend over the gated classes $0.0442 (provider-reported cost, else token-price estimate; ungated classes excluded), per qualifying archive $0.0074.

Bars: quality 0.9, wrong-archive max 0.02, review max 0.05; per-class bars apply from n=500 (this slice: 25).

## Audit

Audit trail (ok): span mirror present; 25/25 documents linked to a span, 25/25 to a node log, 9/9 archived documents to an archive; missing: spans 0, nodes 0, archives 0.

## Buckets

| Cause | Count | Document (archive) | Span |
|---|---|---|---|
| judge:partial_exhausted | 10 | DOC-0a262afc80c73247 (no archive) | `d14b7f4d2c82caec` |
|  |  | DOC-0c08bbb73a7c5edd (no archive) | `e9b408ff5ba562d7` |
|  |  | DOC-2aa6196b22606d9c (no archive) | `39cc8d423b911326` |
|  |  | DOC-2ca896ed90170095 (no archive) | `4f2d664df38cfac0` |
|  |  | DOC-a3ec1a93f53ef59f (no archive) | `0f33a8be25c07bd8` |
|  |  | DOC-84f09002a69dc376 (no archive) | `2395189f3439626e` |
|  |  | DOC-a27cfb1f32664541 (no archive) | `5d8dd0cba91e1d23` |
|  |  | DOC-d17434cee675cf41 (no archive) | `55ec342244850459` |
|  |  | DOC-192ea3aa38d315de (no archive) | `575720bbed30d973` |
|  |  | DOC-f6a85152d235f75b (no archive) | `27ec371ae45fcc46` |
| judge:judge_rejected | 3 | DOC-b152fb9e1eedb88f (no archive) | `e364510708b2b16c` |
|  |  | DOC-5fc24327995cd03d (no archive) | `fec5277f1e1e01ed` |
|  |  | DOC-39aa396025b48de0 (no archive) | `42233d2dfb108a79` |
| extraction:wrong_value | 2 | DOC-a4a29801ed53a8b1 (`data/archive/SANDBOX-sandbox_pipeline_rb1-r13b-dev25-rc17-cmp-jev-qwen-noretry-sr-rv-DOC-a4a29801ed53a8b1`) | `4ea72fda6cfe4e58` |
|  |  | DOC-320e4e74466e6922 (no archive) | `e790148509b397e7` |
| classification:arbiter_escalated | 1 | DOC-0bdda3ecc67bae80 (no archive) | `203dd67108831aa9` |
| extraction:missing_field | 1 | DOC-15b2776e13be1937 (`data/archive/SANDBOX-sandbox_pipeline_rb1-r13b-dev25-rc17-cmp-jev-qwen-noretry-sr-rv-DOC-15b2776e13be1937`) | `9348cece42b484d7` |
| mechanism:unmapped:sorter_low_confidence | 1 | DOC-245be46fde113498 (no archive) | `d2cfeb4a084754a8` |

## Retry benefit

Re-extracted documents, first attempt against the kept extraction (first attempt vs kept extraction (quality-only counterfactual)).

| Scope | Retried | Scored | First score | Final score | Improved / worse / same | Qualifying | First met bar | Gained | Lost | Cost per qualifying |
|---|---|---|---|---|---|---|---|---|---|---|
| pooled | 1 | 1 | 0.866 | 0.886 | 1 / 0 / 0 | 0 | 0 | 0 | 0 | — |
| insurance_claim | 1 | 1 | 0.866 | 0.886 | 1 / 0 / 0 | 0 | 0 | 0 | 0 | — |

## Model calls

117 calls over 25 documents with per-agent usage: 4.68 per document.

| Agent | Calls | Per document | contract | corporate_record | correspondence | insurance_claim | merger_agreement |
|---|---:|---:|---:|---:|---:|---:|---:|
| judge | 36 | 1.44 | 1.00 | 1.50 | 1.83 | 1.33 | 2.00 |
| sorter | 25 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 |
| sorter_reviewer | 25 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 |
| contracts_specialist | 6 | 0.24 | 1.00 | 0.00 | 0.00 | 0.00 | 0.00 |
| corporate_records_specialist | 6 | 0.24 | 0.00 | 1.00 | 0.00 | 0.00 | 0.00 |
| correspondence_specialist | 6 | 0.24 | 0.00 | 0.00 | 1.00 | 0.00 | 0.00 |
| insurance_claims_specialist | 6 | 0.24 | 0.00 | 0.00 | 0.00 | 1.00 | 0.00 |
| intake | 4 | 0.16 | 0.00 | 0.17 | 0.00 | 0.33 | 1.00 |
| arbiter | 2 | 0.08 | 0.00 | 0.00 | 0.17 | 0.17 | 0.00 |
| merger_agreement_specialist | 1 | 0.04 | 0.00 | 0.00 | 0.00 | 0.00 | 1.00 |
| **all** | 117 | 4.68 | 4.00 | 4.67 | 5.00 | 4.83 | 6.00 |

Calls per document by outcome: correct_archive 5.14 (7 docs), review 4.44 (16 docs), wrong_archive 5.00 (2 docs).

## Documents

| Document | Class | Outcome | Score | Labelled | Cause | Archive | Span |
|---|---|---|---|---|---|---|---|
| DOC-b152fb9e1eedb88f | corporate_record | review | — | 6 | judge:judge_rejected | — | `e364510708b2b16c` |
| DOC-0a262afc80c73247 | corporate_record | review | — | 7 | judge:partial_exhausted | — | `d14b7f4d2c82caec` |
| DOC-24e43ba24aba5657 | corporate_record | correct_archive | 1.000 | 3 | — | archive (`data/archive/SANDBOX-sandbox_pipeline_rb1-r13b-dev25-rc17-cmp-jev-qwen-noretry-sr-rv-DOC-24e43ba24aba5657`) | `a028a7fb615c5918` |
| DOC-15b2776e13be1937 | corporate_record | wrong_archive | 0.750 | 6 | extraction:missing_field | archive (`data/archive/SANDBOX-sandbox_pipeline_rb1-r13b-dev25-rc17-cmp-jev-qwen-noretry-sr-rv-DOC-15b2776e13be1937`) | `9348cece42b484d7` |
| DOC-0c08bbb73a7c5edd | corporate_record | review | — | 6 | judge:partial_exhausted | — | `e9b408ff5ba562d7` |
| DOC-2aa6196b22606d9c | corporate_record | review | — | 9 | judge:partial_exhausted | — | `39cc8d423b911326` |
| DOC-5fc24327995cd03d | contract | review | — | 9 | judge:judge_rejected | — | `fec5277f1e1e01ed` |
| DOC-39aa396025b48de0 | contract | review | — | 12 | judge:judge_rejected | — | `42233d2dfb108a79` |
| DOC-2ca896ed90170095 | contract | review | — | 12 | judge:partial_exhausted | — | `4f2d664df38cfac0` |
| DOC-a3ec1a93f53ef59f | contract | review | — | 10 | judge:partial_exhausted | — | `0f33a8be25c07bd8` |
| DOC-245be46fde113498 | contract | review | — | 5 | mechanism:unmapped:sorter_low_confidence | — | `d2cfeb4a084754a8` |
| DOC-84f09002a69dc376 | contract | review | — | 13 | judge:partial_exhausted | — | `2395189f3439626e` |
| DOC-ac48214468deb8dd | merger_agreement | correct_archive | 1.000 | 15 | — | archive (`data/archive/SANDBOX-sandbox_pipeline_rb1-r13b-dev25-rc17-cmp-jev-qwen-noretry-sr-rv-DOC-ac48214468deb8dd`) | `1128d19a062292f3` |
| DOC-a27cfb1f32664541 | correspondence | review | — | 7 | judge:partial_exhausted | — | `5d8dd0cba91e1d23` |
| DOC-a4a29801ed53a8b1 | correspondence | wrong_archive | 0.833 | 6 | extraction:wrong_value | archive (`data/archive/SANDBOX-sandbox_pipeline_rb1-r13b-dev25-rc17-cmp-jev-qwen-noretry-sr-rv-DOC-a4a29801ed53a8b1`) | `4ea72fda6cfe4e58` |
| DOC-39f0bf8b666ffa71 | correspondence | correct_archive | 1.000 | 7 | — | archive (`data/archive/SANDBOX-sandbox_pipeline_rb1-r13b-dev25-rc17-cmp-jev-qwen-noretry-sr-rv-DOC-39f0bf8b666ffa71`) | `8022ae4c92d02f36` |
| DOC-8177dbe54b1c38ca | correspondence | correct_archive | 1.000 | 7 | — | archive (`data/archive/SANDBOX-sandbox_pipeline_rb1-r13b-dev25-rc17-cmp-jev-qwen-noretry-sr-rv-DOC-8177dbe54b1c38ca`) | `d278ff779b762d96` |
| DOC-d17434cee675cf41 | correspondence | review | — | 5 | judge:partial_exhausted | — | `55ec342244850459` |
| DOC-192ea3aa38d315de | correspondence | review | — | 7 | judge:partial_exhausted | — | `575720bbed30d973` |
| DOC-913fb601430e0201 | insurance_claim | correct_archive | 0.950 | 14 | — | archive (`data/archive/SANDBOX-sandbox_pipeline_rb1-r13b-dev25-rc17-cmp-jev-qwen-noretry-sr-rv-DOC-913fb601430e0201`) | `525f4c22b0d69752` |
| DOC-f6a85152d235f75b | insurance_claim | review | — | 14 | judge:partial_exhausted | — | `27ec371ae45fcc46` |
| DOC-407b17da23063e98 | insurance_claim | correct_archive | 0.926 | 14 | — | archive (`data/archive/SANDBOX-sandbox_pipeline_rb1-r13b-dev25-rc17-cmp-jev-qwen-noretry-sr-rv-DOC-407b17da23063e98`) | `c8195d1db14eb5fb` |
| DOC-bbb397133e16676b | insurance_claim | correct_archive | 0.928 | 14 | — | archive (`data/archive/SANDBOX-sandbox_pipeline_rb1-r13b-dev25-rc17-cmp-jev-qwen-noretry-sr-rv-DOC-bbb397133e16676b`) | `870e6e9ea0b37987` |
| DOC-0bdda3ecc67bae80 | insurance_claim | review | — | 14 | classification:arbiter_escalated | — | `203dd67108831aa9` |
| DOC-320e4e74466e6922 | insurance_claim | review | — | 14 | extraction:wrong_value | — | `e790148509b397e7` |
