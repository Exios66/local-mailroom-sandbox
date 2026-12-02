# rb1-cmp1000 smoke stage

Plan: [2026-12-01-rb1-cmp1000.md](../../../../../docs/design/plans/2026-12-01-rb1-cmp1000.md). Rebuilt by `sandbox sorter-cmp report --stage smoke`.

| Arm | Run | State | Items | Failed | Billed | Report |
| --- | --- | --- | --- | --- | --- | --- |
| Haiku 5.5 (LLM sorter) | `rb1-cmp1000-smoke-haiku-5.5` | done | 25 | 0 | $0.6594 | [report](rb1-cmp1000-smoke-haiku-5.5.report.md) |
| qwen3.7-flash (LLM sorter) | `rb1-cmp1000-smoke-qwen3.7-flash` | done | 25 | 0 | $0.1311 | [report](rb1-cmp1000-smoke-qwen3.7-flash.report.md) |
| jev-1.14 (decision sorter, 4.4.1) | `rb1-cmp1000-smoke-jev-1.14-v441` | done | 25 | 1 | $0.0359 | [report](rb1-cmp1000-smoke-jev-1.14-v441.report.md) |
| Luna (decision sorter, 4.4.1) | `rb1-cmp1000-smoke-luna-v441` | done | 25 | 0 | $0.1055 | [report](rb1-cmp1000-smoke-luna-v441.report.md) |
| DeepSeek 4.1 Flash (LLM sorter) | `rb1-cmp1000-smoke-deepseek-4.1-flash` | not_started | 0 | 0 | – | – |

Comparisons:

- [rb1-cmp1000-smoke-all-arms.comparison.md](rb1-cmp1000-smoke-all-arms.comparison.md)
- [rb1-cmp1000-smoke-haiku-5.5-vs-jev-1.14-v441.comparison.md](rb1-cmp1000-smoke-haiku-5.5-vs-jev-1.14-v441.comparison.md)
- [rb1-cmp1000-smoke-haiku-5.5-vs-luna-v441.comparison.md](rb1-cmp1000-smoke-haiku-5.5-vs-luna-v441.comparison.md)
- [rb1-cmp1000-smoke-haiku-5.5-vs-qwen3.7-flash.comparison.md](rb1-cmp1000-smoke-haiku-5.5-vs-qwen3.7-flash.comparison.md)
- [rb1-cmp1000-smoke-jev-1.14-v441-vs-luna-v441.comparison.md](rb1-cmp1000-smoke-jev-1.14-v441-vs-luna-v441.comparison.md)
- [rb1-cmp1000-smoke-qwen3.7-flash-vs-jev-1.14-v441.comparison.md](rb1-cmp1000-smoke-qwen3.7-flash-vs-jev-1.14-v441.comparison.md)
- [rb1-cmp1000-smoke-qwen3.7-flash-vs-luna-v441.comparison.md](rb1-cmp1000-smoke-qwen3.7-flash-vs-luna-v441.comparison.md)

Smoke gate: **passed** ([rb1-cmp1000-smoke-gate.md](rb1-cmp1000-smoke-gate.md)).
