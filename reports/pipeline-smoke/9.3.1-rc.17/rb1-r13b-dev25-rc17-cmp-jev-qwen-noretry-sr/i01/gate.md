FAIL — review_rate 0.708 > 0.05

# Slice gate: `rb1-r13b-dev25-rc17-cmp-jev-qwen-noretry-sr` (25 documents)

Run `rb1-r13b-dev25-rc17-cmp-jev-qwen-noretry-sr`, dataset `Lucius-Morningstar/mailroom-dataset` @ `cb1e8c988bfd14bd2c6b425d0250a29ab391e8ea` (sha256 `46f13e207bf9f1311e294708be1ce6036d5e07b231616ae9acf23ca30c4d109c`), overlay `9.3.1-rc.17`, finished 2026-12-01T06:52:49.869+00:00 UTC; full report: [rb1-r13b-dev25-rc17-cmp-jev-qwen-noretry-sr-i01.report.md](report/rb1-r13b-dev25-rc17-cmp-jev-qwen-noretry-sr-i01.report.md).

## Classes

| Class | Gated | n | Review rate | Wrong-archive rate | Scorable / unscorable | Tokens/doc |
|---|---|---|---|---|---|---|
| contract | yes | 6 | 1.000 | — | 0 / 0 | 68736.833 |
| corporate_record | yes | 6 | 0.500 | 0.000 | 3 / 0 | 42238.500 |
| correspondence | yes | 6 | 0.833 | 0.000 | 1 / 0 | 25634.000 |
| insurance_claim | yes | 6 | 0.500 | 0.000 | 3 / 0 | 25263.167 |
| merger_agreement | no | 1 | 0.000 | 0.000 | 1 / 0 | 366541.000 |

Pooled over the gated classes: review rate 0.708 (Wilson 95% upper 0.851, bar 0.05); wrong-archive rate 0.000 (Wilson 95% upper 0.354, bar 0.02); scorable 7, unscorable 0; crashes 0, judge_error 0.
Qualifying archive yield (correct archives over gated documents): 0.292; measured spend over the gated classes $0.0466 (provider-reported cost, else token-price estimate; ungated classes excluded), per qualifying archive $0.0067.

Bars: quality 0.9, wrong-archive max 0.02, review max 0.05; per-class bars apply from n=500 (this slice: 25).

## Audit

Audit trail (ok): span mirror present; 25/25 documents linked to a span, 25/25 to a node log, 8/8 archived documents to an archive; missing: spans 0, nodes 0, archives 0.

## Buckets

| Cause | Count | Document (archive) | Span |
|---|---|---|---|
| judge:partial_exhausted | 13 | DOC-0a262afc80c73247 (no archive) | `d372b8c559f72667` |
|  |  | DOC-0c08bbb73a7c5edd (no archive) | `ea7b0beb2fecbdc5` |
|  |  | DOC-2aa6196b22606d9c (no archive) | `6b653170d130e2a9` |
|  |  | DOC-39aa396025b48de0 (no archive) | `7c57140ac568d410` |
|  |  | DOC-2ca896ed90170095 (no archive) | `eaca8ab4e30e9cbb` |
|  |  | DOC-a3ec1a93f53ef59f (no archive) | `358f4123115a78b1` |
|  |  | DOC-84f09002a69dc376 (no archive) | `350182a529e37c6c` |
|  |  | DOC-a27cfb1f32664541 (no archive) | `cfb2a2d3fede7d56` |
|  |  | DOC-a4a29801ed53a8b1 (no archive) | `514bce41dd6ce210` |
|  |  | DOC-8177dbe54b1c38ca (no archive) | `4b9b2fa43064ad23` |
|  |  | DOC-d17434cee675cf41 (no archive) | `bdec4db9112248e3` |
|  |  | DOC-192ea3aa38d315de (no archive) | `332c3a0beecd944b` |
|  |  | DOC-0bdda3ecc67bae80 (no archive) | `1266e0745d0e7d4f` |
| classification:arbiter_escalated | 1 | DOC-f6a85152d235f75b (no archive) | `00eeb92d5392bf90` |
| extraction:missing_field | 1 | DOC-245be46fde113498 (no archive) | `31f19f3d72c9a518` |
| extraction:wrong_value | 1 | DOC-320e4e74466e6922 (no archive) | `962e04e7e81b1b8d` |
| judge:judge_rejected | 1 | DOC-5fc24327995cd03d (no archive) | `73f73dae6e7b0148` |

## Retry benefit

Re-extracted documents, first attempt against the kept extraction (first attempt vs kept extraction (quality-only counterfactual)).

| Scope | Retried | Scored | First score | Final score | Improved / worse / same | Qualifying | First met bar | Gained | Lost | Cost per qualifying |
|---|---|---|---|---|---|---|---|---|---|---|
| pooled | 2 | 2 | 0.918 | 0.876 | 0 / 2 / 0 | 0 | 2 | 0 | 2 | — |
| insurance_claim | 2 | 2 | 0.918 | 0.876 | 0 / 2 / 0 | 0 | 2 | 0 | 2 | — |

## Model calls

122 calls over 25 documents with per-agent usage: 4.88 per document.

| Agent | Calls | Per document | contract | corporate_record | correspondence | insurance_claim | merger_agreement |
|---|---:|---:|---:|---:|---:|---:|---:|
| judge | 37 | 1.48 | 0.83 | 2.00 | 1.67 | 1.33 | 2.00 |
| sorter | 25 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 |
| sorter_reviewer | 25 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 |
| insurance_claims_specialist | 7 | 0.28 | 0.00 | 0.00 | 0.00 | 1.17 | 0.00 |
| contracts_specialist | 6 | 0.24 | 1.00 | 0.00 | 0.00 | 0.00 | 0.00 |
| corporate_records_specialist | 6 | 0.24 | 0.00 | 1.00 | 0.00 | 0.00 | 0.00 |
| correspondence_specialist | 6 | 0.24 | 0.00 | 0.00 | 1.00 | 0.00 | 0.00 |
| arbiter | 5 | 0.20 | 0.00 | 0.17 | 0.33 | 0.33 | 0.00 |
| intake | 4 | 0.16 | 0.00 | 0.17 | 0.00 | 0.33 | 1.00 |
| merger_agreement_specialist | 1 | 0.04 | 0.00 | 0.00 | 0.00 | 0.00 | 1.00 |
| **all** | 122 | 4.88 | 3.83 | 5.33 | 5.00 | 5.17 | 6.00 |

Calls per document by outcome: correct_archive 5.25 (8 docs), review 4.71 (17 docs).

## Documents

| Document | Class | Outcome | Score | Labelled | Cause | Archive | Span |
|---|---|---|---|---|---|---|---|
| DOC-b152fb9e1eedb88f | corporate_record | correct_archive | 1.000 | 6 | — | archive (`data/archive/SANDBOX-sandbox_pipeline_rb1-r13b-dev25-rc17-cmp-jev-qwen-noretry-sr-DOC-b152fb9e1eedb88f`) | `7d88098f4d095c4f` |
| DOC-0a262afc80c73247 | corporate_record | review | — | 7 | judge:partial_exhausted | — | `d372b8c559f72667` |
| DOC-24e43ba24aba5657 | corporate_record | correct_archive | 1.000 | 3 | — | archive (`data/archive/SANDBOX-sandbox_pipeline_rb1-r13b-dev25-rc17-cmp-jev-qwen-noretry-sr-DOC-24e43ba24aba5657`) | `aa6925b26235d43f` |
| DOC-15b2776e13be1937 | corporate_record | correct_archive | 0.917 | 6 | — | archive (`data/archive/SANDBOX-sandbox_pipeline_rb1-r13b-dev25-rc17-cmp-jev-qwen-noretry-sr-DOC-15b2776e13be1937`) | `9496c3ef4ee959b0` |
| DOC-0c08bbb73a7c5edd | corporate_record | review | — | 6 | judge:partial_exhausted | — | `ea7b0beb2fecbdc5` |
| DOC-2aa6196b22606d9c | corporate_record | review | — | 9 | judge:partial_exhausted | — | `6b653170d130e2a9` |
| DOC-5fc24327995cd03d | contract | review | — | 9 | judge:judge_rejected | — | `73f73dae6e7b0148` |
| DOC-39aa396025b48de0 | contract | review | — | 12 | judge:partial_exhausted | — | `7c57140ac568d410` |
| DOC-2ca896ed90170095 | contract | review | — | 12 | judge:partial_exhausted | — | `eaca8ab4e30e9cbb` |
| DOC-a3ec1a93f53ef59f | contract | review | — | 10 | judge:partial_exhausted | — | `358f4123115a78b1` |
| DOC-245be46fde113498 | contract | review | — | 5 | extraction:missing_field | — | `31f19f3d72c9a518` |
| DOC-84f09002a69dc376 | contract | review | — | 13 | judge:partial_exhausted | — | `350182a529e37c6c` |
| DOC-ac48214468deb8dd | merger_agreement | correct_archive | 1.000 | 15 | — | archive (`data/archive/SANDBOX-sandbox_pipeline_rb1-r13b-dev25-rc17-cmp-jev-qwen-noretry-sr-DOC-ac48214468deb8dd`) | `c086bb2fcb3126c3` |
| DOC-a27cfb1f32664541 | correspondence | review | — | 7 | judge:partial_exhausted | — | `cfb2a2d3fede7d56` |
| DOC-a4a29801ed53a8b1 | correspondence | review | — | 6 | judge:partial_exhausted | — | `514bce41dd6ce210` |
| DOC-39f0bf8b666ffa71 | correspondence | correct_archive | 1.000 | 7 | — | archive (`data/archive/SANDBOX-sandbox_pipeline_rb1-r13b-dev25-rc17-cmp-jev-qwen-noretry-sr-DOC-39f0bf8b666ffa71`) | `5332ff9a6501659e` |
| DOC-8177dbe54b1c38ca | correspondence | review | — | 7 | judge:partial_exhausted | — | `4b9b2fa43064ad23` |
| DOC-d17434cee675cf41 | correspondence | review | — | 5 | judge:partial_exhausted | — | `bdec4db9112248e3` |
| DOC-192ea3aa38d315de | correspondence | review | — | 7 | judge:partial_exhausted | — | `332c3a0beecd944b` |
| DOC-913fb601430e0201 | insurance_claim | correct_archive | 0.954 | 14 | — | archive (`data/archive/SANDBOX-sandbox_pipeline_rb1-r13b-dev25-rc17-cmp-jev-qwen-noretry-sr-DOC-913fb601430e0201`) | `38f693525eb25caf` |
| DOC-f6a85152d235f75b | insurance_claim | review | — | 14 | classification:arbiter_escalated | — | `00eeb92d5392bf90` |
| DOC-407b17da23063e98 | insurance_claim | correct_archive | 0.926 | 14 | — | archive (`data/archive/SANDBOX-sandbox_pipeline_rb1-r13b-dev25-rc17-cmp-jev-qwen-noretry-sr-DOC-407b17da23063e98`) | `3920d78d1b93fbb5` |
| DOC-bbb397133e16676b | insurance_claim | correct_archive | 0.925 | 14 | — | archive (`data/archive/SANDBOX-sandbox_pipeline_rb1-r13b-dev25-rc17-cmp-jev-qwen-noretry-sr-DOC-bbb397133e16676b`) | `f08f9e1cfb14dd67` |
| DOC-0bdda3ecc67bae80 | insurance_claim | review | — | 14 | judge:partial_exhausted | — | `1266e0745d0e7d4f` |
| DOC-320e4e74466e6922 | insurance_claim | review | — | 14 | extraction:wrong_value | — | `962e04e7e81b1b8d` |
