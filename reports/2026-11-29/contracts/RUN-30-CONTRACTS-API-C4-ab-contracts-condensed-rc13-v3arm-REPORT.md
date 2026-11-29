# Run report — `ab-contracts-condensed-rc13-v3arm`

Dated cell stem: `RUN-30-CONTRACTS-API-C4-ab-contracts-condensed-rc13-v3arm`. Written automatically under the local-date specialist tree.

| | |
| --- | --- |
| run_id | `ab-contracts-condensed-rc13-v3arm` |
| task / agent | `contracts_specialist` |
| prompt | `contracts_specialist_condensed_v3` |
| engine | `qwen/qwen3.7-flash` |
| GPU shape | — |
| concurrency | **4** |
| n | **30** |
| profile | `openrouter` |
| spec_hash | `3768bce953ed0143d84647606b1c87144dae9a07a2a84e424203f6112fcd518a` |
| dataset fingerprint | `5e04f3527003` |

## Headline results

| metric | value |
| --- | --- |
| docs ok / failed / total | **30 / 0 / 30** |
| **overall_extraction_score** | **0.747487** |
| schema_valid_rate | 1.000000 |
| error_count | 0 |

## Serving / cost (see sibling `-SERVING.md`)

| metric | value |
| --- | --- |
| wall_seconds | 177.808 |
| gpu_seconds | — |
| estimated GPU cost | — |
| **GPU $/doc** | **—** |
| latency p50 / max (s) | 13.076266 / 74.173918 |
| prompt / completion tokens | 532697 / 45530 |
| concurrency speedup (Σlat/wall) | 2.59 |

## Per-document scores

| # | doc id | ok | overall | latency s | prompt tok | compl tok | error |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | `DOC-abff227dccbc26e1` | True | 0.960800 | 11.9 | 6045 | 1267 | None |
| 2 | `DOC-2f92e5c9cfaaa3d1` | True | 0.612300 | 14.1 | 8851 | 1632 | None |
| 3 | `DOC-492ecbf471d29fed` | True | 1.000000 | 14.4 | 10372 | 1699 | None |
| 4 | `DOC-f3e139973869802b` | True | 0.883300 | 18.2 | 23456 | 2157 | None |
| 5 | `DOC-0c5144a5b68c5ee4` | True | 0.666700 | 10.6 | 8991 | 1413 | None |
| 6 | `DOC-f84af6312d06a526` | True | 0.765500 | 10.0 | 8171 | 1319 | None |
| 7 | `DOC-f392f7f81ebb7ccd` | True | 0.772200 | 13.3 | 14254 | 1821 | None |
| 8 | `DOC-30330552a0fb009c` | True | 0.900000 | 12.3 | 27277 | 1507 | None |
| 9 | `DOC-2426a3d7148abdc7` | True | 0.734600 | 12.1 | 8723 | 1602 | None |
| 10 | `DOC-e63259fddf5b43a5` | True | 0.865500 | 11.9 | 16756 | 1616 | None |
| 11 | `DOC-39aa396025b48de0` | True | 0.720000 | 14.7 | 21781 | 1644 | None |
| 12 | `DOC-179c15d2e6fdf398` | True | 0.777400 | 17.6 | 17256 | 1817 | None |
| 13 | `DOC-a41ac47e80ec56c9` | True | 0.596600 | 12.6 | 20101 | 1403 | None |
| 14 | `DOC-e69313c4bb90489c` | True | 0.716200 | 20.8 | 55786 | 1460 | None |
| 15 | `DOC-a3ec1a93f53ef59f` | True | 0.740700 | 16.4 | 19407 | 1402 | None |
| 16 | `DOC-5750e41138d4168c` | True | 0.643900 | 16.2 | 19959 | 2023 | None |
| 17 | `DOC-b90a72cd70752da5` | True | 0.699300 | 11.1 | 8602 | 1430 | None |
| 18 | `DOC-712c3f92a0a56b77` | True | 0.797100 | 18.7 | 40926 | 1614 | None |
| 19 | `DOC-1e0e6ca042300b31` | True | 0.801500 | 14.1 | 38624 | 1654 | None |
| 20 | `DOC-3f2675ac6da6893c` | True | 0.685200 | 9.4 | 7837 | 1329 | None |
| 21 | `DOC-ec437ce8c4b5cdee` | True | 0.839100 | 12.5 | 9187 | 1540 | None |
| 22 | `DOC-1809ac5b1b2a26c2` | True | 0.624800 | 12.8 | 8979 | 1559 | None |
| 23 | `DOC-245be46fde113498` | True | 0 | 4.9 | 4644 | 346 | None |
| 24 | `DOC-d417cfb343d5bf46` | True | 1.000000 | 9.5 | 5269 | 1303 | None |
| 25 | `DOC-9458a1486b686af6` | True | 0.814100 | 11.7 | 8600 | 1531 | None |
| 26 | `DOC-0c455ee16fac294a` | True | 0.827400 | 9.4 | 5592 | 1110 | None |
| 27 | `DOC-c81b05f04e333acb` | True | 0.737800 | 14.3 | 12230 | 1573 | None |
| 28 | `DOC-84f09002a69dc376` | True | 0.790100 | 16.5 | 18752 | 1341 | None |
| 29 | `DOC-4b57f485708ab60b` | True | 0.819400 | 14.5 | 8051 | 1894 | None |
| 30 | `DOC-37c7e0804e25d5ae` | True | 0.633100 | 74.2 | 68218 | 1524 | None |
