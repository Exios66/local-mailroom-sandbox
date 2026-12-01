# rc.17 dev25 comparison v2: `jev-qwen-noretry`

Exploratory dev evidence (25 documents, overlay `9.3.1-rc.17`); machine-readable readout
[comparison-v2.json](comparison-v2.json). It adds `jev-qwen-noretry` (rf plus `judge_max_passes: 1`,
`arbiter_retry_max: 0`, `judge_exhausted_to_arbiter: false`) to [comparison-v1](comparison-v1.md). The no-retry
arm was planned in [diagnosis-v1](diagnosis-v1.md). That budget covers the four gated classes only: the
merger's `confidence.by_class` entry (`judge_max_passes: 2`, `arbiter_retry_max: 1`) overrides the global keys,
so the one merger kept its retries. It took two judge passes and no arbiter call, and archived correctly
(headline 1.0); the merger is outside the gate, so the verdict and the gated rates are unaffected, and its
second judge pass is one of the 117 calls. Gate:
[gate.md](rb1-r13b-dev25-rc17-cmp-jev-qwen-noretry/i01/gate.md).

| Arm | Archived | Correct (>= 0.9) | Wrong | Review | Calls | Provider cost |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| `jev-qwen` (control) | 6 | 2 | 4 | 19 | 163 | $0.09 |
| `jev-qwen-rf` | 11 | 7 | 4 | 14 | 161 | $0.081 |
| `jev-qwen-noretry` | 8 | 5 | 3 | 17 | 117 | $0.066 |

The gate fails: wrong-archive rate 0.429, review rate 0.708, one judge error.

## Failures

1. **Transport, fixed (HF-054).** `DOC-2aa6196b22606d9c` (true score 1.0) parked as `judge_error`:
   `JSONDecodeError: Expecting value: line 9 column 1 (char 44)`. The judge call's 200 body held only OpenRouter
   keep-alive whitespace. The OpenAI SDK raised while reading it, and the vendored retry predicate treated
   that as a hard failure. A mock body reproduces the exact message. HF-054 now retries it like a 5xx.
2. **The judge's first-pass verdict is not repeatable.** On the 21 documents both runs judged, 7 first-pass
   verdicts differ from rf. Four of them change the route:
   - three extractions at or above 0.9 that rf archived now park as `partial`
     (`DOC-…6ffa71` 1.0, `DOC-…16676b` 0.91, `DOC-…7bae80` 0.91);
   - one at 0.53 (`DOC-…d315de`) now archives as `complete`.

   The offline replay had assumed rf's first-pass verdicts, so it predicted 7 correct and 2 wrong; the run
   gave 5 and 3. Removing the retry cut calls by 27% (161 to 117), but which extractions pass is a coin flip at
   the margin.
3. **Unchanged.** The contracts specialist again refuses the Schedule 13D handoff (`DOC-…113498`, guardrail).
   The two Medicare notices park at the reviewer (0.64–0.66 against 0.95).

## Reading

The no-retry budget saves calls, but a single judge pass is a noisy gate. Archive quality is bounded by the
judge's discrimination (diagnosis cause 2) and by specialist recall (cause 3), not by the retry loop. Each arm
is one 25-document sample; differences of one or two documents are within run-to-run judge variance.
