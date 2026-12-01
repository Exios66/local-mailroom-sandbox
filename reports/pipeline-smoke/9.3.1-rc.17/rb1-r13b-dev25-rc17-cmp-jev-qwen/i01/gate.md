FAIL — wrong_archive_rate 0.667 > 0.02; review_rate 0.750 > 0.05

# Slice gate: `rb1-r13b-dev25-rc17-cmp-jev-qwen` (25 documents)

Run `rb1-r13b-dev25-rc17-cmp-jev-qwen`, dataset `Lucius-Morningstar/mailroom-dataset` @ `cb1e8c988bfd14bd2c6b425d0250a29ab391e8ea` (sha256 `46f13e207bf9f1311e294708be1ce6036d5e07b231616ae9acf23ca30c4d109c`), overlay `9.3.1-rc.17`, finished 2026-12-01T05:39:08.591+00:00 UTC; full report: [rb1-r13b-dev25-rc17-cmp-jev-qwen-i01.report.md](report/rb1-r13b-dev25-rc17-cmp-jev-qwen-i01.report.md).

## Classes

| Class | Gated | n | Review rate | Wrong-archive rate | Scorable / unscorable | Tokens/doc |
|---|---|---|---|---|---|---|
| contract | yes | 6 | 1.000 | — | 0 / 0 | 108896.333 |
| corporate_record | yes | 6 | 0.833 | 1.000 | 1 / 0 | 48779.500 |
| correspondence | yes | 6 | 0.500 | 0.333 | 3 / 0 | 35637.833 |
| insurance_claim | yes | 6 | 0.667 | 1.000 | 2 / 0 | 18670.833 |
| merger_agreement | no | 1 | 1.000 | — | 0 / 0 | 537791.000 |

Pooled over the gated classes: review rate 0.750 (Wilson 95% upper 0.880, bar 0.05); wrong-archive rate 0.667 (Wilson 95% upper 0.903, bar 0.02); scorable 6, unscorable 0; crashes 0, judge_error 0.
Qualifying archive yield (correct archives over gated documents): 0.083; measured spend over the gated classes $0.0456 (provider-reported cost, else token-price estimate; ungated classes excluded), per qualifying archive $0.0228.

Bars: quality 0.9, wrong-archive max 0.02, review max 0.05; per-class bars apply from n=500 (this slice: 25).

## Audit

Audit trail (ok): span mirror present; 25/25 documents linked to a span, 25/25 to a node log, 6/6 archived documents to an archive; missing: spans 0, nodes 0, archives 0.

## Buckets

| Cause | Count | Document (archive) | Span |
|---|---|---|---|
| judge:partial_exhausted | 8 | DOC-0a262afc80c73247 (no archive) | `4234ef865113bc59` |
|  |  | DOC-2aa6196b22606d9c (no archive) | `54e28f100e4b1705` |
|  |  | DOC-5fc24327995cd03d (no archive) | `8509d88aa65d2172` |
|  |  | DOC-39aa396025b48de0 (no archive) | `458b714e7feabdd9` |
|  |  | DOC-2ca896ed90170095 (no archive) | `3a2db559b61e8d80` |
|  |  | DOC-ac48214468deb8dd (no archive) | `b7cbf8b393f35d74` |
|  |  | DOC-a4a29801ed53a8b1 (no archive) | `c3e3f8345df33e04` |
|  |  | DOC-192ea3aa38d315de (no archive) | `b93fbb3a808e00e4` |
| judge:judge_rejected | 7 | DOC-b152fb9e1eedb88f (no archive) | `60ab9b7a5e761e09` |
|  |  | DOC-24e43ba24aba5657 (no archive) | `8bd061fb59c7b086` |
|  |  | DOC-0c08bbb73a7c5edd (no archive) | `5041cd7936886e9a` |
|  |  | DOC-a3ec1a93f53ef59f (no archive) | `efa48dacbc603814` |
|  |  | DOC-84f09002a69dc376 (no archive) | `63f31fdd69f2e0db` |
|  |  | DOC-a27cfb1f32664541 (no archive) | `1450c2459e32b246` |
|  |  | DOC-0bdda3ecc67bae80 (no archive) | `4717d008aaced020` |
| classification:arbiter_escalated | 3 | DOC-913fb601430e0201 (no archive) | `17ac680810aad11f` |
|  |  | DOC-f6a85152d235f75b (no archive) | `ed55e02921137c56` |
|  |  | DOC-407b17da23063e98 (no archive) | `b87699aca4080e4f` |
| extraction:missing_field | 2 | DOC-15b2776e13be1937 (`data/archive/SANDBOX-sandbox_pipeline_rb1-r13b-dev25-rc17-cmp-jev-qwen-DOC-15b2776e13be1937`) | `2d7aaaddbc7defbd` |
|  |  | DOC-bbb397133e16676b (`data/archive/SANDBOX-sandbox_pipeline_rb1-r13b-dev25-rc17-cmp-jev-qwen-DOC-bbb397133e16676b`) | `e44d344a1ff848fe` |
| extraction:wrong_value | 2 | DOC-d17434cee675cf41 (`data/archive/SANDBOX-sandbox_pipeline_rb1-r13b-dev25-rc17-cmp-jev-qwen-DOC-d17434cee675cf41`) | `5e36b3bbcf18a0d4` |
|  |  | DOC-320e4e74466e6922 (`data/archive/SANDBOX-sandbox_pipeline_rb1-r13b-dev25-rc17-cmp-jev-qwen-DOC-320e4e74466e6922`) | `b7a9a17b35739b58` |
| mechanism:unmapped:guardrail | 1 | DOC-245be46fde113498 (no archive) | `f52ab6ee7b667b73` |

## Retry benefit

Re-extracted documents, first attempt against the kept extraction (first attempt vs kept extraction (quality-only counterfactual)).

| Scope | Retried | Scored | First score | Final score | Improved / worse / same | Qualifying | First met bar | Gained | Lost | Cost per qualifying |
|---|---|---|---|---|---|---|---|---|---|---|
| pooled | 11 | 11 | 0.779 | 0.799 | 2 / 5 / 4 | 0 | 4 | 0 | 4 | — |
| contract | 4 | 4 | 0.791 | 0.765 | 1 / 3 / 0 | 0 | 1 | 0 | 1 | — |
| corporate_record | 2 | 2 | 0.594 | 0.862 | 1 / 0 / 1 | 0 | 1 | 0 | 1 | — |
| correspondence | 3 | 3 | 0.770 | 0.704 | 0 / 1 / 2 | 0 | 0 | 0 | 0 | — |
| insurance_claim | 1 | 1 | 0.909 | 0.889 | 0 / 1 / 0 | 0 | 1 | 0 | 1 | — |
| merger_agreement | 1 | 1 | 1.000 | 1.000 | 0 / 0 / 1 | 0 | 1 | 0 | 1 | — |

## Model calls

163 calls over 25 documents with per-agent usage: 6.52 per document.

| Agent | Calls | Per document | contract | corporate_record | correspondence | insurance_claim | merger_agreement |
|---|---:|---:|---:|---:|---:|---:|---:|
| judge | 54 | 2.16 | 2.17 | 2.17 | 3.00 | 1.00 | 4.00 |
| sorter | 25 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 |
| sorter_reviewer | 25 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 |
| arbiter | 22 | 0.88 | 0.83 | 1.00 | 1.00 | 0.67 | 1.00 |
| contracts_specialist | 10 | 0.40 | 1.67 | 0.00 | 0.00 | 0.00 | 0.00 |
| correspondence_specialist | 9 | 0.36 | 0.00 | 0.00 | 1.50 | 0.00 | 0.00 |
| corporate_records_specialist | 8 | 0.32 | 0.00 | 1.33 | 0.00 | 0.00 | 0.00 |
| insurance_claims_specialist | 4 | 0.16 | 0.00 | 0.00 | 0.00 | 0.67 | 0.00 |
| intake | 4 | 0.16 | 0.00 | 0.17 | 0.00 | 0.33 | 1.00 |
| merger_agreement_specialist | 2 | 0.08 | 0.00 | 0.00 | 0.00 | 0.00 | 2.00 |
| **all** | 163 | 6.52 | 6.67 | 6.67 | 7.50 | 4.67 | 10.00 |

Calls per document by outcome: correct_archive 5.00 (2 docs), review 6.68 (19 docs), wrong_archive 6.50 (4 docs).

## Documents

| Document | Class | Outcome | Score | Labelled | Cause | Archive | Span |
|---|---|---|---|---|---|---|---|
| DOC-b152fb9e1eedb88f | corporate_record | review | — | 6 | judge:judge_rejected | — | `60ab9b7a5e761e09` |
| DOC-0a262afc80c73247 | corporate_record | review | — | 7 | judge:partial_exhausted | — | `4234ef865113bc59` |
| DOC-24e43ba24aba5657 | corporate_record | review | — | 3 | judge:judge_rejected | — | `8bd061fb59c7b086` |
| DOC-15b2776e13be1937 | corporate_record | wrong_archive | 0.750 | 6 | extraction:missing_field | archive (`data/archive/SANDBOX-sandbox_pipeline_rb1-r13b-dev25-rc17-cmp-jev-qwen-DOC-15b2776e13be1937`) | `2d7aaaddbc7defbd` |
| DOC-0c08bbb73a7c5edd | corporate_record | review | — | 6 | judge:judge_rejected | — | `5041cd7936886e9a` |
| DOC-2aa6196b22606d9c | corporate_record | review | — | 9 | judge:partial_exhausted | — | `54e28f100e4b1705` |
| DOC-5fc24327995cd03d | contract | review | — | 9 | judge:partial_exhausted | — | `8509d88aa65d2172` |
| DOC-39aa396025b48de0 | contract | review | — | 12 | judge:partial_exhausted | — | `458b714e7feabdd9` |
| DOC-2ca896ed90170095 | contract | review | — | 12 | judge:partial_exhausted | — | `3a2db559b61e8d80` |
| DOC-a3ec1a93f53ef59f | contract | review | — | 10 | judge:judge_rejected | — | `efa48dacbc603814` |
| DOC-245be46fde113498 | contract | review | — | 5 | mechanism:unmapped:guardrail | — | `f52ab6ee7b667b73` |
| DOC-84f09002a69dc376 | contract | review | — | 13 | judge:judge_rejected | — | `63f31fdd69f2e0db` |
| DOC-ac48214468deb8dd | merger_agreement | review | — | 15 | judge:partial_exhausted | — | `b7cbf8b393f35d74` |
| DOC-a27cfb1f32664541 | correspondence | review | — | 7 | judge:judge_rejected | — | `1450c2459e32b246` |
| DOC-a4a29801ed53a8b1 | correspondence | review | — | 6 | judge:partial_exhausted | — | `c3e3f8345df33e04` |
| DOC-39f0bf8b666ffa71 | correspondence | correct_archive | 1.000 | 7 | — | archive (`data/archive/SANDBOX-sandbox_pipeline_rb1-r13b-dev25-rc17-cmp-jev-qwen-DOC-39f0bf8b666ffa71`) | `302b36d372ff7fc3` |
| DOC-8177dbe54b1c38ca | correspondence | correct_archive | 1.000 | 7 | — | archive (`data/archive/SANDBOX-sandbox_pipeline_rb1-r13b-dev25-rc17-cmp-jev-qwen-DOC-8177dbe54b1c38ca`) | `2c7cd1dbbc0bc53f` |
| DOC-d17434cee675cf41 | correspondence | wrong_archive | 0.600 | 5 | extraction:wrong_value | archive (`data/archive/SANDBOX-sandbox_pipeline_rb1-r13b-dev25-rc17-cmp-jev-qwen-DOC-d17434cee675cf41`) | `5e36b3bbcf18a0d4` |
| DOC-192ea3aa38d315de | correspondence | review | — | 7 | judge:partial_exhausted | — | `b93fbb3a808e00e4` |
| DOC-913fb601430e0201 | insurance_claim | review | — | 14 | classification:arbiter_escalated | — | `17ac680810aad11f` |
| DOC-f6a85152d235f75b | insurance_claim | review | — | 14 | classification:arbiter_escalated | — | `ed55e02921137c56` |
| DOC-407b17da23063e98 | insurance_claim | review | — | 14 | classification:arbiter_escalated | — | `b87699aca4080e4f` |
| DOC-bbb397133e16676b | insurance_claim | wrong_archive | 0.852 | 14 | extraction:missing_field | archive (`data/archive/SANDBOX-sandbox_pipeline_rb1-r13b-dev25-rc17-cmp-jev-qwen-DOC-bbb397133e16676b`) | `e44d344a1ff848fe` |
| DOC-0bdda3ecc67bae80 | insurance_claim | review | — | 14 | judge:judge_rejected | — | `4717d008aaced020` |
| DOC-320e4e74466e6922 | insurance_claim | wrong_archive | 0.886 | 14 | extraction:wrong_value | archive (`data/archive/SANDBOX-sandbox_pipeline_rb1-r13b-dev25-rc17-cmp-jev-qwen-DOC-320e4e74466e6922`) | `b7a9a17b35739b58` |
