# Serving — `ab-contracts-condensed-rc11-v2arm-r2`

Stem `RUN-30-CONTRACTS-BF16-1L4-C4-R2`. Model `qwen/qwen3.7-flash`. TTFT is never inferred.

| metric | value |
| --- | --- |
| run_id | `ab-contracts-condensed-rc11-v2arm-r2` |
| task | `contracts_specialist` |
| model | `qwen/qwen3.7-flash` |
| GPU | — (hosted API; `serving_kind: api`) |
| n | 30 |
| concurrency | 4 |
| wall_seconds | 324.691 |
| cold_boot_seconds | 0.172 |
| gpu_seconds | — |
| estimated_gpu_cost_usd | — |
| **gpu_cost_per_document** | **—** |
| token-proxy cost_usd | 0.037873 |
| latency mean / p50 / p95 / max (s) | 20.064362 / 18.978026 / 26.701567 / 28.094814 |
| latency_sum_seconds | 601.931 |
| latency_sum_over_wall | 1.85 |
| prompt_tokens | 532367 |
| completion_tokens | 44660 |
| total_tokens | 577027 |
| tokens_per_second | 1777.16 |
| slot_utilization | — |
| busy_slot_seconds | — |
| ttft_seconds | — |
| ttft_note | TTFT never inferred (hosted API; do not infer from e2e) |

Machine-readable sibling: same stem with `.serving.json`.
