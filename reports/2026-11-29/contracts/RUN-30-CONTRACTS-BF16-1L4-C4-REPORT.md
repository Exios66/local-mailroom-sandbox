# Run report — `ab-contracts-condensed-rc11-v33arm`

Dated cell stem: `RUN-30-CONTRACTS-BF16-1L4-C4`. Written automatically under the local-date specialist tree.

| | |
| --- | --- |
| run_id | `ab-contracts-condensed-rc11-v33arm` |
| task / agent | `contracts_specialist` |
| prompt | `contracts_specialist_v1` |
| engine | `qwen/qwen3.7-flash` |
| GPU shape | — |
| concurrency | **4** |
| n | **30** |
| profile | `openrouter` |
| spec_hash | `bc1add36f946e1af6e6c1957110a76af32e8068b579f7ba1bc84336a8089a02f` |
| dataset fingerprint | `489c60682e4b` |

## Headline results

| metric | value |
| --- | --- |
| docs ok / failed / total | **30 / 0 / 30** |
| **overall_extraction_score** | **0.717580** |
| schema_valid_rate | 1.000000 |
| error_count | 0 |

## Serving / cost (see sibling `-SERVING.md`)

| metric | value |
| --- | --- |
| wall_seconds | 233.908 |
| gpu_seconds | — |
| estimated GPU cost | — |
| **GPU $/doc** | **—** |
| latency p50 / max (s) | 12.317580 / 28.184458 |
| prompt / completion tokens | 557117 / 41385 |
| concurrency speedup (Σlat/wall) | 1.83 |

## Per-document scores

| # | doc id | ok | overall | latency s | prompt tok | compl tok | error |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | `DOC-abff227dccbc26e1` | True | 0.677400 | 11.3 | 6859 | 1393 | None |
| 2 | `DOC-492ecbf471d29fed` | True | 0.800000 | 11.6 | 11186 | 1238 | None |
| 3 | `DOC-2f92e5c9cfaaa3d1` | True | 0.694400 | 11.8 | 9665 | 1591 | None |
| 4 | `DOC-f3e139973869802b` | True | 0.733300 | 12.1 | 24270 | 1178 | None |
| 5 | `DOC-f84af6312d06a526` | True | 0.765500 | 9.1 | 8985 | 1011 | None |
| 6 | `DOC-f392f7f81ebb7ccd` | True | 0.567200 | 11.5 | 15068 | 1784 | None |
| 7 | `DOC-0c5144a5b68c5ee4` | True | 0.665300 | 13.1 | 9805 | 1578 | None |
| 8 | `DOC-30330552a0fb009c` | True | 0.900000 | 12.5 | 28091 | 1643 | None |
| 9 | `DOC-2426a3d7148abdc7` | True | 0.818000 | 11.6 | 9537 | 1321 | None |
| 10 | `DOC-e63259fddf5b43a5` | True | 0.700000 | 11.4 | 17570 | 1223 | None |
| 11 | `DOC-179c15d2e6fdf398` | True | 0.570800 | 13.1 | 18070 | 1692 | None |
| 12 | `DOC-39aa396025b48de0` | True | 0.659700 | 14.5 | 22595 | 2045 | None |
| 13 | `DOC-a41ac47e80ec56c9` | True | 0.509200 | 9.7 | 20915 | 1242 | None |
| 14 | `DOC-e69313c4bb90489c` | True | 0.590400 | 13.7 | 56600 | 1361 | None |
| 15 | `DOC-a3ec1a93f53ef59f` | True | 0.733300 | 9.9 | 20221 | 1046 | None |
| 16 | `DOC-5750e41138d4168c` | True | 0.671500 | 15.5 | 20773 | 1998 | None |
| 17 | `DOC-712c3f92a0a56b77` | True | 0.710900 | 14.1 | 41740 | 1557 | None |
| 18 | `DOC-b90a72cd70752da5` | True | 0.687400 | 12.2 | 9416 | 1415 | None |
| 19 | `DOC-1e0e6ca042300b31` | True | 0.545500 | 15.9 | 39438 | 1698 | None |
| 20 | `DOC-ec437ce8c4b5cdee` | True | 0.892100 | 19.2 | 10001 | 1557 | None |
| 21 | `DOC-1809ac5b1b2a26c2` | True | 0.607600 | 21.5 | 9793 | 1117 | None |
| 22 | `DOC-245be46fde113498` | True | 0.866700 | 7.7 | 5458 | 584 | None |
| 23 | `DOC-3f2675ac6da6893c` | True | 0.592600 | 28.2 | 8651 | 1389 | None |
| 24 | `DOC-d417cfb343d5bf46` | True | 1.000000 | 23.5 | 6083 | 1021 | None |
| 25 | `DOC-9458a1486b686af6` | True | 0.916700 | 10.0 | 9414 | 1229 | None |
| 26 | `DOC-0c455ee16fac294a` | True | 0.861100 | 8.9 | 6406 | 962 | None |
| 27 | `DOC-4b57f485708ab60b` | True | 0.700000 | 12.0 | 8865 | 1151 | None |
| 28 | `DOC-84f09002a69dc376` | True | 0.718100 | 14.9 | 19566 | 1726 | None |
| 29 | `DOC-c81b05f04e333acb` | True | 0.737800 | 25.5 | 13044 | 1278 | None |
| 30 | `DOC-37c7e0804e25d5ae` | True | 0.634900 | 22.9 | 69032 | 1357 | None |
