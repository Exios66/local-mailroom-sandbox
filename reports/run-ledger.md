# Run ledger

Every paid run that passed the spend gate: who signed it (initials), when (UTC), the run and its
locked spec, and how it ended. Appended by `sandbox run start` / `sandbox run resume`; the result
cell is filled when the run reaches a terminal state (✓ done, ✗ failed; blank = still open).
Do not edit rows by hand. Parse with `mailroom_sandbox.job.ledger.rows()`.

| signed_utc | initials | action | run_id | config | spec | rows | api_cap_usd | result |
|---|---|---|---|---|---|---|---|---|
| 2026-11-01T08:42:40Z | JB | start | extraction-gate-specialist-insurance-claim-qwen | config/runs/extraction-gate-specialist-insurance-claim-qwen.yaml | 295e169d5f81 | 60 | 0.05 | ✓ |
| 2026-11-01T08:43:07Z | JB | start | extraction-gate-specialist-correspondence-qwen | config/runs/extraction-gate-specialist-correspondence-qwen.yaml | d31affa9a548 | 60 | 0.05 | ✓ |
| 2026-11-01T08:44:03Z | JB | start | extraction-gate-specialist-corporate-record-qwen | config/runs/extraction-gate-specialist-corporate-record-qwen.yaml | b7db57702771 | 40 | 0.1 | ✓ |
| 2026-11-01T08:44:34Z | JB | start | extraction-gate-specialist-contract-qwen | config/runs/extraction-gate-specialist-contract-qwen.yaml | b994376771b9 | 40 | 0.1 | ✓ |
| 2026-11-01T08:45:18Z | JB | start | extraction-gate-specialist-merger-agreement-qwen | config/runs/extraction-gate-specialist-merger-agreement-qwen.yaml | cf1410a4e705 | 20 | 0.2 | ✓ |
| 2026-11-01T08:47:51Z | JB | start | extraction-gate-luna-v1.0.0-baseline | config/runs/extraction-gate-luna-v1.0.0-baseline.yaml | b6cf7cc75817 | 220 | 0.35 | ✓ |
| 2026-11-01T09:21:06Z | JB | start | specialist-condensed-v1-insurance-claim-qwen-ab | config/runs/specialist-condensed-v1-insurance-claim-qwen-ab.yaml | f507ed9d3263 | 60 | 0.05 | ✓ |
| 2026-11-01T09:21:34Z | JB | start | specialist-condensed-v1-correspondence-qwen-ab | config/runs/specialist-condensed-v1-correspondence-qwen-ab.yaml | e47e16848120 | 60 | 0.05 | ✓ |
| 2026-11-01T09:21:54Z | JB | start | specialist-condensed-v1-corporate-record-qwen-ab | config/runs/specialist-condensed-v1-corporate-record-qwen-ab.yaml | 694f6d3c5b2c | 40 | 0.08 | ✓ |
| 2026-11-01T09:22:26Z | JB | start | extraction-gate-specialist-contract-qwen-r2 | config/runs/extraction-gate-specialist-contract-qwen-r2.yaml | 23ea98503707 | 40 | 0.1 | ✓ |
| 2026-11-01T09:23:09Z | JB | start | extraction-gate-specialist-merger-agreement-qwen-r2 | config/runs/extraction-gate-specialist-merger-agreement-qwen-r2.yaml | b97c5429d3e9 | 10 | 0.15 | ✓ |
| 2026-11-01T09:23:22Z | JB | start | specialist-condensed-v2-insurance-claim-qwen-ab | config/runs/specialist-condensed-v2-insurance-claim-qwen-ab.yaml | 2eda831fe1d6 | 60 | 0.05 | ✓ |
| 2026-11-01T09:23:49Z | JB | start | specialist-condensed-v2-correspondence-qwen-ab | config/runs/specialist-condensed-v2-correspondence-qwen-ab.yaml | f089112a0146 | 60 | 0.05 | ✓ |
| 2026-11-01T09:24:38Z | JB | start | extraction-gate-specialist-insurance-claim-qwen-r2 | config/runs/extraction-gate-specialist-insurance-claim-qwen-r2.yaml | 38df9f926989 | 240 | 0.1 | ✓ |
| 2026-11-01T09:26:08Z | JB | start | extraction-gate-specialist-correspondence-qwen-r2 | config/runs/extraction-gate-specialist-correspondence-qwen-r2.yaml | b4d8ca466d3d | 240 | 0.1 | ✓ |
| 2026-11-01T09:27:12Z | JB | start | extraction-gate-specialist-corporate-record-qwen-r2 | config/runs/extraction-gate-specialist-corporate-record-qwen-r2.yaml | c5660df14491 | 160 | 0.15 | ✓ |
| 2026-11-01T09:29:17Z | JB | start | specialist-condensed-v3-insurance-claim-qwen-ab | config/runs/specialist-condensed-v3-insurance-claim-qwen-ab.yaml | 0fc01e19c6c5 | 60 | 0.05 | ✓ |
| 2026-11-01T09:31:11Z | JB | start | extraction-gate-luna-v1.1.0-baseline | config/runs/extraction-gate-luna-v1.1.0-baseline.yaml | 9e0cf931bac9 | 220 | 0.5 | ✓ |
| 2026-11-01T09:31:33Z | JB | start | extraction-gate-luna-v1.1.0-r2 | config/runs/extraction-gate-luna-v1.1.0-r2.yaml | 49e01f82d137 | 690 | 0.6 | ✓ |
| 2026-11-01T09:47:34Z | JB | start | extraction-gate-specialist-insurance-claim-qwen-r3 | config/runs/extraction-gate-specialist-insurance-claim-qwen-r3.yaml | 93186912f7e4 | 686 | 0.3 | ✓ |
| 2026-11-01T09:47:34Z | JB | start | extraction-gate-luna-v1.2.0-rereview | config/runs/extraction-gate-luna-v1.2.0-rereview.yaml | 020ed35827a9 | 880 | 0.6 | ✓ |
| 2026-11-01T18:20:07Z | JB | start | extraction-gate-luna-v1.2.0-r3 | config/runs/extraction-gate-luna-v1.2.0-r3.yaml | 07da15f0519a | 686 | 0.35 | ✓ |
| 2026-11-01T18:27:18Z | JB | start | extraction-gate-luna-v1.3.0 | config/runs/extraction-gate-luna-v1.3.0.yaml | f6743d5a3496 | 1596 | 1.1 | ✓ |
| 2026-11-02T01:12:59Z | JB | start | reviewer-validation-qwen-flash-test | config/runs/reviewer-validation-qwen-flash-test.yaml | 8b72aee96e7a | 323 | 0.6 | ✓ |
| 2026-11-02T01:52:32Z | JB | start | reviewer-calibration-luna-decisions-v3.1.0-train-half | config/runs/reviewer-calibration-luna-decisions-v3.1.0-train-half.yaml | e8c4238bca96 | 1491 | 1.5 | ✓ |
| 2026-11-07T03:06:42Z | JJB | start | sorter-condensed-v1-qwen-train-prime-smoke | config/runs/sorter-condensed-v1-qwen-train-prime-smoke.yaml | 1ca5b12be687 | 10 | 0.1 | ✓ |
| 2026-11-07T03:07:07Z | JJB | start | sorter-v15-qwen-train-prime-smoke | config/runs/sorter-v15-qwen-train-prime-smoke.yaml | 264a40111ce1 | 10 | 0.1 | ✓ |
| 2026-11-07T03:13:51Z | JJB | start | sorter-condensed-v1-qwen-train-heldout-markers | config/runs/sorter-condensed-v1-qwen-train-heldout-markers.yaml | a3a0f85b9d3f | 61 | 0.05 | ✓ |
| 2026-11-07T03:14:15Z | JJB | start | sorter-condensed-v2-qwen-train-heldout-markers | config/runs/sorter-condensed-v2-qwen-train-heldout-markers.yaml | 5e8c1176b66f | 61 | 0.05 | ✓ |
| 2026-11-07T03:17:11Z | JJB | start | sorter-condensed-v1-qwen-train-heldout-markers-2 | config/runs/sorter-condensed-v1-qwen-train-heldout-markers-2.yaml | c57b20543538 | 58 | 0.05 | ✓ |
| 2026-11-07T03:17:32Z | JJB | start | sorter-condensed-v3-qwen-train-heldout-markers-2 | config/runs/sorter-condensed-v3-qwen-train-heldout-markers-2.yaml | f31743908491 | 58 | 0.05 | ✓ |
| 2026-11-07T03:27:48Z | JJB | start | sorter-condensed-v4-qwen-train-heldout-markers | config/runs/sorter-condensed-v4-qwen-train-heldout-markers.yaml | 98ebbc033b1d | 61 | 0.05 | ✓ |
| 2026-11-07T03:29:55Z | JJB | start | sorter-v15-qwen-train-prime-sample | config/runs/sorter-v15-qwen-train-prime-sample.yaml | f3470da7b616 | 275 | 0.65 | ✓ |
| 2026-11-07T03:29:55Z | JJB | start | sorter-condensed-v1-qwen-train-prime-sample | config/runs/sorter-condensed-v1-qwen-train-prime-sample.yaml | 2d645e24aa5e | 275 | 0.55 | ✓ |
| 2026-11-16T00:15:16Z | JJB | start | pipeline-qwen-flash-25 | config/runs/pipeline-qwen-flash-25.yaml | 02b02353c834 | 25 | 1.25 | ✓ |
| 2026-11-16T02:30:16Z | JJB | start | pipeline-qwen-flash-25-fit | config/runs/pipeline-qwen-flash-25-fit.yaml | a5182b187921 | 25 | 1.25 | ✓ |
| 2026-11-16T02:38:28Z | JJB | start | pipeline-qwen-flash-25-fit-r2 | config/runs/pipeline-qwen-flash-25-fit-r2.yaml | a5182b187921 | 25 | 1.25 | ✓ |
| 2026-11-16T03:39:15Z | JJB | start | pipeline-qwen-flash-25-e1-contract-control | config/runs/pipeline-qwen-flash-25-e1-contract-control.yaml | 71a3bf385a1c | 20 | 0.6 | ✓ |
| 2026-11-16T03:39:35Z | JJB | start | pipeline-qwen-flash-25-e1-contract-chunk | config/runs/pipeline-qwen-flash-25-e1-contract-chunk.yaml | deeded0da47c | 20 | 0.6 | ✓ |
| 2026-11-16T03:45:19Z | JJB | start | pipeline-qwen-flash-25-e1-contract-control | config/runs/pipeline-qwen-flash-25-e1-contract-control.yaml | 71a3bf385a1c | 20 | 0.6 | ✓ |
| 2026-11-16T03:48:37Z | JJB | start | pipeline-qwen-flash-25-e1-contract-chunk | config/runs/pipeline-qwen-flash-25-e1-contract-chunk.yaml | deeded0da47c | 20 | 0.6 | ✓ |
| 2026-11-16T06:41:44Z | JJB | start | pipeline-qwen-flash-25-fit-r3 | config/runs/pipeline-qwen-flash-25-fit-r3.yaml | c7bc24b5799d | 25 | 1.25 | ✓ |
| 2026-11-16T06:44:56Z | JJB | start | pipeline-qwen-flash-25-e2-corporate-control | config/runs/pipeline-qwen-flash-25-e2-corporate-control.yaml | 567d4aa61aff | 18 | 0.4 | ✓ |
| 2026-11-16T06:47:57Z | JJB | start | pipeline-qwen-flash-25-e2-corporate-judge | config/runs/pipeline-qwen-flash-25-e2-corporate-judge.yaml | dee6a8dea965 | 18 | 0.4 | ✓ |
| 2026-11-16T06:49:46Z | JJB | start | pipeline-qwen-flash-25-e2-corporate-judge | config/runs/pipeline-qwen-flash-25-e2-corporate-judge.yaml | dee6a8dea965 | 18 | 0.4 |   |
| 2026-11-16T06:50:01Z | JJB | start | pipeline-qwen-flash-25-e2-corporate-rejudge | config/runs/pipeline-qwen-flash-25-e2-corporate-rejudge.yaml | 66add8583f25 | 18 | 0.4 | ✓ |
| 2026-11-16T06:52:31Z | JJB | start | pipeline-qwen-flash-25-e2-corporate-rejudge | config/runs/pipeline-qwen-flash-25-e2-corporate-rejudge.yaml | 66add8583f25 | 18 | 0.4 |   |
| 2026-11-16T06:53:48Z | JJB | start | pipeline-qwen-flash-25-e3-mix-control | config/runs/pipeline-qwen-flash-25-e3-mix-control.yaml | 55b260a68d0d | 45 | 1.75 | ✓ |
| 2026-11-17T08:44:43Z | JJB | start | ar-mailroom-v1-r00-baseline | reports/autoresearch/mailroom-v1/specs/ar-mailroom-v1-r00-baseline.yaml | e33ad5c85fbd | 25 | 1.0 | ✓ |
| 2026-11-17T08:48:06Z | JJB | start | ar-mailroom-v1-replicate | reports/autoresearch/mailroom-v1/specs/ar-mailroom-v1-replicate.yaml | 48cd02fcedaf | 25 | 1.0 | ✓ |
| 2026-11-17T08:51:16Z | JJB | start | ar-mailroom-v1-r01-merger-agreement-deepseek-v4.1-flash | reports/autoresearch/mailroom-v1/specs/ar-mailroom-v1-r01-merger-agreement-deepseek-v4.1-flash.yaml | 731afcc51eef | 25 | 1.0 | ✓ |
| 2026-11-17T08:54:06Z | JJB | start | ar-mailroom-v1-r02-merger-prompt-maud-v2 | reports/autoresearch/mailroom-v1/specs/ar-mailroom-v1-r02-merger-prompt-maud-v2.yaml | 7f4e57bc108d | 25 | 1.0 | ✓ |
| 2026-11-17T16:13:04Z | JJB | start | ar-mailroom-v2-r00-baseline | reports/autoresearch/mailroom-v2/specs/ar-mailroom-v2-r00-baseline.yaml | e0399c1b03f4 | 75 | 3.0 | ✓ |
| 2026-11-17T16:19:31Z | JJB | start | ar-mailroom-v2-replicate | reports/autoresearch/mailroom-v2/specs/ar-mailroom-v2-replicate.yaml | 41f48bce2b08 | 75 | 3.0 | ✓ |
| 2026-11-17T16:25:19Z | JJB | start | ar-mailroom-v2-r01-merger-agreement-deepseek-v4.1-flash | reports/autoresearch/mailroom-v2/specs/ar-mailroom-v2-r01-merger-agreement-deepseek-v4.1-flash.yaml | ccbe5d4685fc | 75 | 3.0 | ✓ |
| 2026-11-17T16:31:40Z | JJB | start | ar-mailroom-v2-r02-merger-prompt-maud-v2 | reports/autoresearch/mailroom-v2/specs/ar-mailroom-v2-r02-merger-prompt-maud-v2.yaml | 52ce0f9d885b | 75 | 3.0 | ✓ |
| 2026-11-17T16:38:28Z | JJB | start | ar-mailroom-v2-r03-merger-agreement-window-400k | reports/autoresearch/mailroom-v2/specs/ar-mailroom-v2-r03-merger-agreement-window-400k.yaml | dd4b4258162c | 75 | 3.0 | ✓ |
| 2026-11-17T16:44:57Z | JJB | start | ar-mailroom-v2-r04-insurance-claims-deepseek-v4.1-flash | reports/autoresearch/mailroom-v2/specs/ar-mailroom-v2-r04-insurance-claims-deepseek-v4.1-flash.yaml | 3306f8677302 | 75 | 3.0 | ✓ |
| 2026-11-17T16:48:47Z | JJB | start | ar-mailroom-v2-r05-ins-prompt-v5 | reports/autoresearch/mailroom-v2/specs/ar-mailroom-v2-r05-ins-prompt-v5.yaml | 529e8bd70549 | 75 | 3.0 | ✓ |
| 2026-11-17T16:52:26Z | JJB | start | ar-mailroom-v2-r06-ins-prompt-v4 | reports/autoresearch/mailroom-v2/specs/ar-mailroom-v2-r06-ins-prompt-v4.yaml | eae22df4913b | 75 | 3.0 | ✓ |
| 2026-11-17T16:54:03Z | JJB | start | ar-mailroom-v2-r07-extraction-gate-v1.3.0 | reports/autoresearch/mailroom-v2/specs/ar-mailroom-v2-r07-extraction-gate-v1.3.0.yaml | 3626a56387a3 | 75 | 3.0 | ✗ |
| 2026-11-19T04:59:13Z | JJB | start | rb1-r01-smoke-qwen3.7-flash | config/runs/rb1-r01-smoke-qwen3.7-flash.yaml | 8ba05f572500 | 10 | 0.09 | ✗ |
| 2026-11-22T03:46:07Z | JJB | start | sand214-30-contracts-specialist-awq-1l4-windows | config/runs/sand214-30-contracts-specialist-awq-1l4-windows.yaml | 38603971f1e3 | 30 | - | ✓ |
| 2026-11-22T04:10:57Z | JJB | start | sand214-30-merger-specialist-awq-1l4-windows | config/runs/sand214-30-merger-specialist-awq-1l4-windows.yaml | 3bad2758de0c | 30 | - | ✓ |
| 2026-11-22T04:51:44Z | JJB | start | sand214-30-contracts-specialist-awq-1l4-windows-r2 | config/runs/sand214-30-contracts-specialist-awq-1l4-windows-r2.yaml | c75f8e4e2793 | 30 | - | ✓ |
| 2026-11-22T18:12:57Z | JJB | start | sand214-30-contracts-specialist-awq-1l4-windows-c28k | config/runs/sand214-30-contracts-specialist-awq-1l4-windows-c28k.yaml | 948d6080e32f | 30 | - |   |
| 2026-11-22T18:13:27Z | JJB | start | sand214-30-contracts-specialist-awq-1l4-windows-c28k | config/runs/sand214-30-contracts-specialist-awq-1l4-windows-c28k.yaml | 948d6080e32f | 30 | - |   |
| 2026-11-22T18:14:26Z | JJB | start | sand214-30-contracts-specialist-awq-1l4-windows-c28k | config/runs/sand214-30-contracts-specialist-awq-1l4-windows-c28k.yaml | 948d6080e32f | 30 | - |   |
| 2026-11-24T00:51:44Z | JJB | start | sorter-vs-decision-smoke-llm-deepseek-v4.1-flash | config/runs/sorter-vs-decision-smoke-llm-deepseek-v4.1-flash.yaml | db91be0dad1a | 5 | 3.0 | ✗ |
| 2026-11-24T00:51:51Z | JJB | start | sorter-vs-decision-smoke-decision-luna | config/runs/sorter-vs-decision-smoke-decision-luna.yaml | 2eefbd0c39dc | 5 | 2.0 | ✓ |
| 2026-11-24T00:54:31Z | JJB | start | sorter-vs-decision-smoke-llm-deepseek-v4.1-flash | config/runs/sorter-vs-decision-smoke-llm-deepseek-v4.1-flash.yaml | db91be0dad1a | 5 | 3.0 | ✓ |
| 2026-11-24T00:57:12Z | JJB | start | sorter-vs-decision-smoke-llm-deepseek-v4.1-flash | config/runs/sorter-vs-decision-smoke-llm-deepseek-v4.1-flash.yaml | db91be0dad1a | 5 | 3.0 | ✓ |
| 2026-11-24T00:59:49Z | JJB | start | sorter-vs-decision-smoke-llm-deepseek-v4.1-flash | config/runs/sorter-vs-decision-smoke-llm-deepseek-v4.1-flash.yaml | db91be0dad1a | 5 | 3.0 | ✓ |
| 2026-11-24T01:04:57Z | JJB | start | sorter-vs-decision-smoke-llm-qwen3.7-flash | config/runs/sorter-vs-decision-smoke-llm-qwen3.7-flash.yaml | af4f39f05f83 | 5 | 1.0 | ✓ |
| 2026-11-24T01:09:59Z | JJB | start | sorter-vs-decision-500-decision-luna | config/runs/sorter-vs-decision-500-decision-luna.yaml | 911495e1db93 | 500 | 5.0 | ✓ |
| 2026-11-24T01:09:59Z | JJB | start | sorter-vs-decision-500-llm-qwen3.7-flash | config/runs/sorter-vs-decision-500-llm-qwen3.7-flash.yaml | aed6bd904510 | 500 | 6.0 | ✓ |
| 2026-11-27T05:26:25Z | JJB | start | ab-pipeline-governor | config/runs/ab-pipeline-governor.yaml | bd4eb366120a | 50 | 1.5 | ✓ |
| 2026-11-27T05:26:27Z | JJB | start | ab-pipeline-correcting-judge | config/runs/ab-pipeline-correcting-judge.yaml | 5cb59555b0d6 | 50 | 6.84 | ✓ |
| 2026-11-27T19:15:58Z | JJB | start | ab-pipeline-governor-r3 | config/runs/ab-pipeline-governor-r3.yaml | 730850c2fae9 | 50 | 2.0 | ✓ |
| 2026-11-28T05:43:54Z | JJB | start | live-smoke-rc11-0025 | config/runs/live-smoke-rc11-0025.yaml | 415436fd649f | 25 | 0.75 | ✓ |
| 2026-11-28T06:12:55Z | JJB | start | live-smoke-rc11-0025-fix1 | config/runs/live-smoke-rc11-0025-fix1.yaml | d41d7bd65659 | 25 | 0.75 | ✓ |
| 2026-11-28T06:48:14Z | JJB | start | live-smoke-rc11-0050 | config/runs/live-smoke-rc11-0050.yaml | 9a72fd785543 | 50 | 1.0 | ✓ |
| 2026-11-28T07:23:08Z | JJB | start | ab-contracts-condensed-rc11-v1arm | config/runs/ab-contracts-condensed-rc11-v1arm.yaml | f3dd6e1a860b | 30 | 0.4 | ✗ |
| 2026-11-28T07:23:15Z | JJB | start | ab-contracts-condensed-rc11-v2arm | config/runs/ab-contracts-condensed-rc11-v2arm.yaml | ee9566a837dd | 30 | 0.4 | ✗ |
| 2026-11-28T07:28:10Z | JJB | start | ab-contracts-condensed-rc11-v1arm-r2 | config/runs/ab-contracts-condensed-rc11-v1arm.yaml | f3dd6e1a860b | 30 | 0.4 | ✓ |
| 2026-11-28T07:30:36Z | JJB | start | ab-contracts-condensed-rc11-v2arm-r2 | config/runs/ab-contracts-condensed-rc11-v2arm.yaml | ee9566a837dd | 30 | 0.4 | ✓ |
| 2026-11-29T18:25:57Z | JJB | start | calib-sorter-high-flash | config/runs/calib-sorter-high-flash.yaml | ec1cff6006fe | 476 | 3.0 | ✓ |
| 2026-11-29T19:38:44Z | JJB | start | ab-contracts-condensed-rc11-v33arm | config/runs/ab-contracts-condensed-rc11-v33arm.yaml | bc1add36f946 | 30 | 0.4 | ✓ |
| 2026-11-29T19:48:01Z | JJB | start | ab-contracts-condensed-rc13-v3arm | config/runs/ab-contracts-condensed-rc13-v3arm.yaml | 3768bce953ed | 30 | 0.4 | ✓ |
| 2026-11-29T21:45:28Z | JJB | start | production-slice-0100-r3 | config/runs/production/slice-0100.yaml | 4fe33d43fdc6 | 100 | 2.0 | ✓ |
| 2026-11-30T02:32:08Z | JJB | start | judge-vs-gate-shadow-0050 | config/runs/judge-vs-gate-shadow-0050.yaml | fbe91acc8385 | 50 | 1.0 | ✓ |
| 2026-11-30T07:06:35Z | JJB | start | fix-validation-0300-off | config/runs/fix-validation-0300-off.yaml | 8cf0cc98990d | 300 | 3.5 | ✓ |
| 2026-11-30T07:06:35Z | JJB | start | fix-validation-0300-on | config/runs/fix-validation-0300-on.yaml | d0795cce1518 | 300 | 3.5 | ✓ |
| 2026-11-30T07:11:12Z | JJB | start | fix-validation-0300-off | config/runs/fix-validation-0300-off.yaml | 8cf0cc98990d | 300 | 3.5 | ✓ |
| 2026-11-30T07:25:21Z | JJB | start | fix-validation-0300-on | config/runs/fix-validation-0300-on.yaml | d0795cce1518 | 300 | 3.5 | ✓ |
| 2026-12-01T04:31:10Z | JJB | start | rb1-r13b-dev25-rc17-pipeline-qwen-jev-smoke-short-merger | config/runs/rb1-r13b-dev25-rc17-pipeline-qwen-jev-smoke-short-merger.yaml | 0a77e0ca5b2a | 25 | 6.0 | ✓ |
| 2026-12-01T05:35:33Z | JJB | start | rb1-r13b-dev25-rc17-cmp-jev-qwen | config/runs/rb1-r13b-dev25-rc17-cmp-jev-qwen.yaml | 09c24d74164b | 25 | 0.4 | ✓ |
| 2026-12-01T06:04:01Z | JJB | start | rb1-r13b-dev25-rc17-cmp-jev-qwen-rf | config/runs/rb1-r13b-dev25-rc17-cmp-jev-qwen-rf.yaml | 6721880b9f06 | 25 | 0.4 | ✓ |
| 2026-12-01T06:08:12Z | JJB | start | rb1-r13b-dev25-rc17-cmp-luna-qwen | config/runs/rb1-r13b-dev25-rc17-cmp-luna-qwen.yaml | d99a809d790b | 25 | 0.4 |   |
| 2026-12-01T06:39:34Z | JJB | start | rb1-r13b-dev25-rc17-cmp-jev-qwen-noretry | config/runs/rb1-r13b-dev25-rc17-cmp-jev-qwen-noretry.yaml | 46598d6b96ba | 25 | 0.4 | ✓ |
| 2026-12-01T19:46:03Z | JJB | start | reviewer-calibration-jev-1.14-v3.3.0-sorter | config/runs/reviewer-calibration-jev-1.14-v3.3.0-sorter.yaml | 9b6ce6b25453 | 1000 | 1.0 | ✓ |
| 2026-12-01T19:54:06Z | JJB | start | reviewer-calibration-jev-1.14-v3.3.0 | config/runs/reviewer-calibration-jev-1.14-v3.3.0.yaml | 4a28f0999123 | 1000 | 1.5 | ✓ |
| 2026-12-01T20:32:55Z | JJB | start | rb1-r13b-devall-rc18-at-ff-fl85c90 | config/runs/rb1-r13b-devall-rc18-at-ff-fl85c90.yaml | 0f87a58522c1 | 78 | 2.5 | ✓ |
| 2026-12-01T20:32:55Z | JJB | start | rb1-r13b-devall-rc18-at-base | config/runs/rb1-r13b-devall-rc18-at-base.yaml | 28d531689d33 | 78 | 2.5 | ✓ |
| 2026-12-01T20:32:55Z | JJB | start | rb1-r13b-devall-rc18-at-ff | config/runs/rb1-r13b-devall-rc18-at-ff.yaml | 49e0654308cf | 78 | 2.5 | ✓ |
| 2026-12-01T21:17:36Z | JJB | start | reviewer-calibration-jev-1.14-v3.5.0 | config/runs/reviewer-calibration-jev-1.14-v3.5.0.yaml | 04f44626d44d | 1000 | 1.5 | ✓ |
| 2026-12-01T21:25:37Z | JJB | start | reviewer-calibration-jev-1.14-sorter-v4.4.0 | config/runs/reviewer-calibration-jev-1.14-sorter-v4.4.0.yaml | 5d7153600c37 | 1000 | 1.0 | ✓ |
| 2026-12-01T21:29:42Z | JJB | start | reviewer-calibration-jev-1.14-sorter-v4.4.1-correspondence | config/runs/reviewer-calibration-jev-1.14-sorter-v4.4.1-correspondence.yaml | f606510765c0 | 355 | 0.4 | ✓ |
| 2026-12-01T23:03:05Z | JJB | start | rb1-r13b-devall-rc18-best | config/runs/rb1-r13b-devall-rc18-best.yaml | b75b371fb6b5 | 78 | 2.5 | ✗ |
| 2026-12-02T00:58:11Z | JJB | start | rb1-r13b-devall-rc18-best | config/runs/rb1-r13b-devall-rc18-best.yaml | b75b371fb6b5 | 78 | 2.5 | ✓ |
| 2026-12-02T05:40:25Z | JJB | start | rb1-cmp1000-smoke-haiku-5.5 | config/runs/rb1-cmp1000-smoke-haiku-5.5.yaml | 29b538a7b0b3 | 25 | 1.0 | ✗ |
| 2026-12-02T05:52:54Z | JJB | start | rb1-cmp1000-smoke-haiku-5.5 | config/runs/rb1-cmp1000-smoke-haiku-5.5.yaml | 29b538a7b0b3 | 25 | 1.0 | ✓ |
| 2026-12-02T05:53:14Z | JJB | start | rb1-cmp1000-smoke-qwen3.7-flash | config/runs/rb1-cmp1000-smoke-qwen3.7-flash.yaml | 0fa6993c3a6d | 25 | 0.3 | ✓ |
| 2026-12-02T05:53:58Z | JJB | start | rb1-cmp1000-smoke-jev-1.14-v441 | config/runs/rb1-cmp1000-smoke-jev-1.14-v441.yaml | 7a6d98b77a77 | 25 | 0.2 | ✓ |
| 2026-12-02T05:54:13Z | JJB | start | rb1-cmp1000-smoke-luna-v441 | config/runs/rb1-cmp1000-smoke-luna-v441.yaml | c8a0fdda17ff | 25 | 0.4 | ✓ |
| 2026-12-02T06:08:34Z | JJB | start | rb1-cmp1000-smoke-haiku-5.5 | config/runs/rb1-cmp1000-smoke-haiku-5.5.yaml | 29b538a7b0b3 | 25 | 1.0 | ✓ |
| 2026-12-02T06:08:53Z | JJB | start | rb1-cmp1000-smoke-qwen3.7-flash | config/runs/rb1-cmp1000-smoke-qwen3.7-flash.yaml | 0fa6993c3a6d | 25 | 0.3 | ✓ |
| 2026-12-02T06:09:36Z | JJB | start | rb1-cmp1000-smoke-jev-1.14-v441 | config/runs/rb1-cmp1000-smoke-jev-1.14-v441.yaml | 7a6d98b77a77 | 25 | 0.2 | ✓ |
| 2026-12-02T06:09:50Z | JJB | start | rb1-cmp1000-smoke-luna-v441 | config/runs/rb1-cmp1000-smoke-luna-v441.yaml | c8a0fdda17ff | 25 | 0.4 | ✓ |
| 2026-12-02T06:21:17Z | JJB | start | rb1-cmp1000-smoke-haiku-5.5 | config/runs/rb1-cmp1000-smoke-haiku-5.5.yaml | 29b538a7b0b3 | 25 | 1.0 | ✓ |
| 2026-12-02T06:21:37Z | JJB | start | rb1-cmp1000-smoke-qwen3.7-flash | config/runs/rb1-cmp1000-smoke-qwen3.7-flash.yaml | 0fa6993c3a6d | 25 | 0.3 | ✓ |
| 2026-12-02T06:22:21Z | JJB | start | rb1-cmp1000-smoke-jev-1.14-v441 | config/runs/rb1-cmp1000-smoke-jev-1.14-v441.yaml | 7a6d98b77a77 | 25 | 0.2 | ✓ |
| 2026-12-02T06:22:34Z | JJB | start | rb1-cmp1000-smoke-luna-v441 | config/runs/rb1-cmp1000-smoke-luna-v441.yaml | c8a0fdda17ff | 25 | 0.4 | ✓ |
| 2026-12-02T06:23:14Z | JJB | start | rb1-cmp1000-jev-1.14-v441 | config/runs/rb1-cmp1000-jev-1.14-v441.yaml | 06f4f1a2565e | 1000 | 1.2 | ✓ |
| 2026-12-02T06:25:45Z | JJB | start | rb1-cmp1000-luna-v441 | config/runs/rb1-cmp1000-luna-v441.yaml | 0e827807b246 | 1000 | 2.5 | ✓ |
| 2026-12-02T06:30:10Z | JJB | start | rb1-cmp1000-qwen3.7-flash | config/runs/rb1-cmp1000-qwen3.7-flash.yaml | 50942cc98ba0 | 1000 | 2.0 | ✓ |
| 2026-12-02T06:36:46Z | JJB | start | rb1-cmp1000-haiku-5.5 | config/runs/rb1-cmp1000-haiku-5.5.yaml | 8d545c8c3490 | 1000 | 10.0 | ✓ |
