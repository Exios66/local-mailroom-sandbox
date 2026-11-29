# Run report — `ab-contracts-condensed-rc11-v2arm-r2`

Dated cell stem: `RUN-30-CONTRACTS-BF16-1L4-C4-R2`. Written automatically under the local-date specialist tree.

| | |
| --- | --- |
| run_id | `ab-contracts-condensed-rc11-v2arm-r2` |
| task / agent | `contracts_specialist` |
| prompt | `contracts_specialist_condensed_v2` |
| engine | `qwen/qwen3.7-flash` |
| GPU shape | — (hosted API; `serving_kind: api`) |
| concurrency | **4** |
| n | **30** |
| profile | `openrouter` |
| spec_hash | `ee9566a837dd82bee3719c6930e69594b00e054e8102822a7f593e86998fb43c` |
| dataset fingerprint | `489c60682e4b` |

## Provenance

`contracts_specialist_condensed_v2` is a **candidate prompt, not a promoted one**. 9 of these 30
contracts were read while writing v2, so the headline is **in-sample for those 9**; the other 21 were
not used to author it. There is no held-out or billed ≥1,000-document comparison.

Which 9 were read is not recorded per document. 18 of the 30 also ran in the rc.11 live smokes v2 was written from, so treat any of these as possibly in-sample: `DOC-2f92e5c9cfaaa3d1`, `DOC-f3e139973869802b`, `DOC-492ecbf471d29fed`, `DOC-f84af6312d06a526`, `DOC-e63259fddf5b43a5`, `DOC-39aa396025b48de0`, `DOC-a41ac47e80ec56c9`, `DOC-a3ec1a93f53ef59f`, `DOC-b90a72cd70752da5`, `DOC-5750e41138d4168c`, `DOC-1e0e6ca042300b31`, `DOC-3f2675ac6da6893c`, `DOC-1809ac5b1b2a26c2`, `DOC-245be46fde113498`, `DOC-0c455ee16fac294a`, `DOC-c81b05f04e333acb`, `DOC-84f09002a69dc376`, `DOC-4b57f485708ab60b`. Source of record:
`config/prompts/specialist_condensed_lineage.yaml`.

## Headline results

| metric | value |
| --- | --- |
| docs ok / failed / total | **30 / 0 / 30** |
| **overall_extraction_score** | **0.785753** |
| schema_valid_rate | 1.000000 |
| error_count | 0 |

## Serving / cost (see sibling `-SERVING.md`)

| metric | value |
| --- | --- |
| wall_seconds | 324.691 |
| gpu_seconds | — |
| estimated GPU cost | — |
| **GPU $/doc** | **—** |
| latency p50 / max (s) | 18.978026 / 28.094814 |
| prompt / completion tokens | 532367 / 44660 |
| concurrency speedup (Σlat/wall) | 1.85 |

## Per-document scores

| # | doc id | ok | overall | latency s | prompt tok | compl tok | error |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | `DOC-abff227dccbc26e1` | True | 0.960500 | 13.9 | 6034 | 1232 | None |
| 2 | `DOC-2f92e5c9cfaaa3d1` | True | 0.591900 | 16.5 | 8840 | 1399 | None |
| 3 | `DOC-f3e139973869802b` | True | 0.902900 | 17.1 | 23445 | 1402 | None |
| 4 | `DOC-492ecbf471d29fed` | True | 0.833300 | 20.1 | 10361 | 1250 | None |
| 5 | `DOC-0c5144a5b68c5ee4` | True | 0.705600 | 14.3 | 8980 | 1336 | None |
| 6 | `DOC-f392f7f81ebb7ccd` | True | 0.663500 | 18.1 | 14243 | 1686 | None |
| 7 | `DOC-f84af6312d06a526` | True | 0.923100 | 18.1 | 8160 | 1223 | None |
| 8 | `DOC-30330552a0fb009c` | True | 0.592600 | 24.8 | 27266 | 1453 | None |
| 9 | `DOC-2426a3d7148abdc7` | True | 0.823500 | 18.6 | 8712 | 1319 | None |
| 10 | `DOC-e63259fddf5b43a5` | True | 0.769200 | 21.1 | 16745 | 1533 | None |
| 11 | `DOC-39aa396025b48de0` | True | 0.638300 | 26.7 | 21770 | 1767 | None |
| 12 | `DOC-179c15d2e6fdf398` | True | 0.750000 | 20.5 | 17245 | 1707 | None |
| 13 | `DOC-a41ac47e80ec56c9` | True | 0.782600 | 16.5 | 20090 | 1309 | None |
| 14 | `DOC-e69313c4bb90489c` | True | 0.750000 | 25.6 | 55775 | 1759 | None |
| 15 | `DOC-a3ec1a93f53ef59f` | True | 0.692300 | 17.1 | 19396 | 1374 | None |
| 16 | `DOC-b90a72cd70752da5` | True | 0.833300 | 17.2 | 8591 | 1402 | None |
| 17 | `DOC-5750e41138d4168c` | True | 0.750000 | 28.1 | 19948 | 2112 | None |
| 18 | `DOC-712c3f92a0a56b77` | True | 0.705900 | 24.4 | 40915 | 1839 | None |
| 19 | `DOC-1e0e6ca042300b31` | True | 0.857100 | 25.2 | 38613 | 1651 | None |
| 20 | `DOC-ec437ce8c4b5cdee` | True | 0.814800 | 17.6 | 9176 | 1525 | None |
| 21 | `DOC-3f2675ac6da6893c` | True | 0.909100 | 17.7 | 7826 | 1347 | None |
| 22 | `DOC-1809ac5b1b2a26c2` | True | 0.823500 | 17.7 | 8968 | 1086 | None |
| 23 | `DOC-d417cfb343d5bf46` | True | 0.833300 | 13.5 | 5258 | 1126 | None |
| 24 | `DOC-245be46fde113498` | True | 0.800000 | 18.2 | 4633 | 845 | None |
| 25 | `DOC-9458a1486b686af6` | True | 0.823500 | 19.6 | 8589 | 1649 | None |
| 26 | `DOC-0c455ee16fac294a` | True | 0.833300 | 19.4 | 5581 | 1195 | None |
| 27 | `DOC-c81b05f04e333acb` | True | 0.814800 | 25.4 | 12219 | 2062 | None |
| 28 | `DOC-84f09002a69dc376` | True | 0.709700 | 20.7 | 18741 | 1799 | None |
| 29 | `DOC-4b57f485708ab60b` | True | 0.923100 | 23.8 | 8040 | 1669 | None |
| 30 | `DOC-37c7e0804e25d5ae` | True | 0.761900 | 24.3 | 68207 | 1604 | None |
