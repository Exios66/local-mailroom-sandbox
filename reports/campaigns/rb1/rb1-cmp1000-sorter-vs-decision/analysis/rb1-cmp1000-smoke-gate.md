# rb1-cmp1000 smoke gate: PASSED

Pre-registered in the plan ("Smoke gate"). The full arms may start only while this gate passed and is current: `sandbox sorter-cmp next` re-checks the fingerprinted files, the code since the smoke commit `6f66b579`, and each full lock against its smoke lock.

## Haiku 5.5 (LLM sorter) (`rb1-cmp1000-smoke-haiku-5.5`): pass

| Criterion | Result | Detail |
| --- | --- | --- |
| finished | pass | state done |
| clean_code | pass | locked at commit 6f66b579; no uncommitted code (whole tree dirty=False) |
| documents | pass | 25/25 smoke documents, 0 others |
| no_failures | pass | 0 failed [] |
| valid_answers | pass | 0 answers without a known class or a confidence in [0, 1] [] |
| billed_cost | pass | 25/25 documents read carry the provider's billed cost |
| latency | pass | 25/25 timed |
| served_route | pass | 25 served calls, 0 mismatched, 25 verified (pinned: all must be verified); providers ['Anthropic'] |
| sanity_accuracy | pass | class accuracy 100.0% (floor 60%; a plumbing check) |
| projected_cost | pass | projected $7.01 against 80% of the $10.00 cap |
| projected_wall | pass | projected 229 s against 50% of 10800 s |

Projection (least squares on smoke documents' billed cost and latency against length): full run $7.01, about 4 minutes at the arm's concurrency.

## qwen3.7-flash (LLM sorter) (`rb1-cmp1000-smoke-qwen3.7-flash`): pass

| Criterion | Result | Detail |
| --- | --- | --- |
| finished | pass | state done |
| clean_code | pass | locked at commit 6f66b579; no uncommitted code (whole tree dirty=True) |
| documents | pass | 25/25 smoke documents, 0 others |
| no_failures | pass | 0 failed [] |
| valid_answers | pass | 0 answers without a known class or a confidence in [0, 1] [] |
| billed_cost | pass | 25/25 documents read carry the provider's billed cost |
| latency | pass | 25/25 timed |
| served_route | pass | 25 served calls, 0 mismatched, 25 verified (pinned: all must be verified); providers ['Alibaba'] |
| sanity_accuracy | pass | class accuracy 100.0% (floor 60%; a plumbing check) |
| projected_cost | pass | projected $1.41 against 80% of the $2.00 cap |
| projected_wall | pass | projected 363 s against 50% of 10800 s |

Projection (least squares on smoke documents' billed cost and latency against length): full run $1.41, about 6 minutes at the arm's concurrency.

## jev-1.14 (decision sorter, 4.4.1) (`rb1-cmp1000-smoke-jev-1.14-v441`): pass

| Criterion | Result | Detail |
| --- | --- | --- |
| finished | pass | state done |
| clean_code | pass | locked at commit 6f66b579; no uncommitted code (whole tree dirty=True) |
| documents | pass | 25/25 smoke documents, 0 others |
| no_failures | pass | 0 failed []; 1 over the model's context, allowed and counted as failures ['DOC-10d9ed3ec90278aa'] (shortest refused 616,016 chars; longest read 739,511 chars) |
| valid_answers | pass | 0 answers without a known class or a confidence in [0, 1] [] |
| billed_cost | pass | 24/24 documents read carry the provider's billed cost |
| latency | pass | 25/25 timed |
| served_route | pass | 24 served calls, 0 mismatched, 24 verified (no provider pin); providers ['TypeSafe'] |
| sanity_accuracy | pass | class accuracy 96.0% (floor 60%; a plumbing check) |
| projected_cost | pass | projected $0.53 against 80% of the $1.20 cap |
| projected_wall | pass | projected 61 s against 50% of 10800 s |

Projection (least squares on smoke documents' billed cost and latency against length): full run $0.53, about 1 minutes at the arm's concurrency.

## Luna (decision sorter, 4.4.1) (`rb1-cmp1000-smoke-luna-v441`): pass

| Criterion | Result | Detail |
| --- | --- | --- |
| finished | pass | state done |
| clean_code | pass | locked at commit 6f66b579; no uncommitted code (whole tree dirty=True) |
| documents | pass | 25/25 smoke documents, 0 others |
| no_failures | pass | 0 failed [] |
| valid_answers | pass | 0 answers without a known class or a confidence in [0, 1] [] |
| billed_cost | pass | 25/25 documents read carry the provider's billed cost |
| latency | pass | 25/25 timed |
| served_route | pass | 25 served calls, 0 mismatched, 25 verified (no provider pin); providers ['OpenAI'] |
| sanity_accuracy | pass | class accuracy 100.0% (floor 60%; a plumbing check) |
| projected_cost | pass | projected $1.19 against 80% of the $2.50 cap |
| projected_wall | pass | projected 70 s against 50% of 10800 s |

Projection (least squares on smoke documents' billed cost and latency against length): full run $1.19, about 1 minutes at the arm's concurrency.

## Experiment checks

| Check | Result | Detail |
| --- | --- | --- |
| scorer | pass | the comparison of the 4 finished arms scored 25 paired documents with review at cutoffs |
| one_commit | pass | smoke locks at commits ['6f66b579'] |

Fingerprinted files (sha256):

- `config/calibration/rb1-cmp1000.cutoffs.yaml` `1e6bcee2d3e30209`
- `config/runs/rb1-cmp1000-haiku-5.5.yaml` `986e30cb9bbf2fb3`
- `config/runs/rb1-cmp1000-jev-1.14-v441.yaml` `0ca0f045c900d8e8`
- `config/runs/rb1-cmp1000-luna-v441.yaml` `326a998e616c668a`
- `config/runs/rb1-cmp1000-qwen3.7-flash.yaml` `ea1369ecd3baeb91`
- `config/runs/rb1-cmp1000.exclude.ids` `169519385b6fc06c`
- `config/runs/rb1-cmp1000.ids` `e80c7586cb825c33`
- `config/runs/rb1-cmp1000.luna-calibration-overlap.ids` `0c3b361adcc4eb9d`
- `config/runs/rb1-cmp1000.smoke.exclude.ids` `ab7e70d7601edd6d`
- `config/runs/rb1-cmp1000.smoke.ids` `af967a6f9a92b8aa`
