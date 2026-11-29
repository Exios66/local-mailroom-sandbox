# rc.13 offline failure audit (2026-11-28)

## Status

This audit describes saved evidence only; it launches and authorizes no new run.
A confirmation run needs a fresh identity and an owner launch (preflight, then
start with the owner's initials) after these repairs land. Offline regressions are
not live acceptance, and the remaining findings below are explicitly open.

## Scope and provenance

- Original run: `live-smoke-rc13-coverage`, checkpoint `done`, 58 saved item rows.
  The source lock reports commit `f1efa081` and a dirty working tree; it is not
  evidence from the subsequently repaired main revision.
- Merged repair: PR #486, main commit `863bbbc3369f31df1348add64ea1d817e7cf971f`.
  Its tree matches tested head `6f6ae6a0a79926654a558f84e162e1ead3277a3f`.
  The locator/caveat follow-up described here lands with this audit, after #486;
  its acceptance is the change's own hosted CI.
- Dataset revision: `ff4ca546d4346991628c2616ae014afc15e9fe04`; staged overlay
  `9.3.1-rc.13`, manifest
  `31611c29ccfe5df5702953be0c250625846d030ab4c8f414cbcaaf5e13a18b85`.
  Locked dataset SHA-256:
  `0fc9192615eb43b36a7f439c693de3b569be3e0b9ccdc3211aec78ecb60005e7`.
  No label cut, row selection, vendor snapshot or completed lock changed.
- Experiment assignments: 31 development, 27 calibration, zero sealed holdout.
  The Hub split is separately 57 train / 1 test; a Hub test row is not thereby a
  sealed evaluation row. This is diagnostic/tuning evidence, not held-out proof.
- The audit reads `items`, `served`, `reads`, `nodes`, checkpoint, dataset and
  lock artifacts plus the saved terminal log. Those run artifacts and the
  credential-free digest built from them
  (`data/runtime/agent-tasks/rc13-offline-failure-audit.json`, 58 document
  records and the evidence hashes) are gitignored runtime state, not part of
  this repository. The per-document scores and flags below are transcribed from
  them and cannot be re-checked from a fresh checkout.

## Transport is not quality

All 58 items have `ok: true`; 53 archived and five parked for review. That field
means the runner completed the item, not that classification, every extraction
mechanism, or the answer was correct.

All 438 recorded served responses are `verified`, with no recorded model/provider
mismatch: 381 Qwen 3.7 Flash responses on Alibaba and 57 dated Luna Decisions
responses on OpenAI. The judge, boss and arbiter were also assigned Qwen in this
run, not a stronger independently validated judge. The successful-response ledger
does not certify that every attempt succeeded: the log contains four empty-choice
502 retries and one connection-error retry, followed by completed items. Existing
bounded retry handling remains necessary; flawless future transport is unverified.

Reported item costs sum to **$0.33282899**. The budget also persisted **$0.022287**
in conservative failed-request reservations (`api_unreported_charge`), bringing
reported item costs plus those holds to $0.35511599. Holds are not independently
verified additional provider charges. Omitting them from a budget account would
understate the guarded exposure; describing them as actual billing would overstate
the measured cost. Existing API-budget and call-guard regressions cover persistence
and resume accounting.

## Failure matrix

| Finding | Saved evidence | Repair / current state | Remaining acceptance |
| --- | --- | --- | --- |
| Long-document routing refused before classification | `DOC-4ab4ecd86ecf275d`, 723,032 working-text characters, parked `unknown` | #486 enables sorter/intake head reads; full specialist input limits remain | Patched classifier and specialist behavior is not live-validated |
| Merger group requests failed before model calls | Nine group-failure warnings across three extraction passes; both processed mergers retain `_maud_group_failed` | #486 adds schema titles/descriptions; group/gap regressions pass | No fresh live proof; missed sections remain distinct from request errors |
| Valid merger sections unlocated | Long consideration/conduct titles were rejected solely for exceeding eight words; short title/term aliases were missing | Additional locator patch keeps nominal headings, rejects citation sentences and packed contents page suffixes; exact aliases added | Seven formerly missing question lookups recover offline in three saved texts; not an extraction or score gain |
| Caveat archives despite partial judge verdicts | 29 archived documents carry `arbiter_caveats`; all 29 have non-complete judge verdicts | #486 enables conservative caveat parking for four classes; the follow-up extends the same HF-034 setting to merger agreements in the seven slices and coverage spec | Parking is containment, not improved extraction; the fifth-class configuration change is offline-tested, not live-validated |
| Distinct jurisdictions penalized for repeats | `DOC-c40a11ac7f2c7b5b`, stored headline 0.6361 | SHF-022 merged with raw-score preservation | Original stored score is not rewritten and is not a current-patch score |
| Wrong headline interpretation | Stored merger/CUAD values can differ from entity-schema scores | SHF-020/021 merged earlier; scores and diagnostics retain separate semantics | Historical thresholds/counts below are descriptive only, not a newly computed production gate |
| Primary-class mismatch | Two saved mismatches: the length refusal and `DOC-16075386cdd1bfd0` | Length path repaired offline; the latter source begins with an agents' compliance certificate although truth labels a contract | Source/label ownership review required; do not force a contract prediction using expected truth |
| Subclass mismatch | Nine saved mismatches, including the two primary-class mismatches | Three contract and four correspondence boundary cases remain after separating those two | Review source/label contracts before prompt changes; no label or routing substitution performed |
| Nonempty values against documented absence | 17 saved documents have `n_hallucinated > 0` | Recorded as quality/label findings, not erased or counted as transport failures | Field-level source adjudication needed; a scored conflict alone does not establish which side is wrong |
| Human review / retry exhaustion | Five parked documents; three extraction-retry cases, one length refusal, one reviewer/arbiter confidence park | Existing conservative routes retained | Do not lower cutoffs or remove parks to improve a completion statistic |
| Ambient tracing setup for a none sink | `score_config_fetch_failed` at startup | #486 applies imports under the locked trace sink | Offline trace-isolation regression is evidence; future live execution remains unverified |

The three repaired alias families are exact `Consideration` / `Required Actions`
headings and the company-only definitions `Superior Company Proposal` /
`Superior Company Acquisition Proposal`. Parent acquisition proposals are not
silently treated as company proposals.

Five question lookups remain unlocated in `DOC-b11bea400a1f6bed`: absence of
litigation, accuracy of target representations, compliance with covenants,
intervening event and specific performance. That agreement distributes closing
conditions across separately titled clauses; it has no literal intervening-event
term. These need source-aware review, not an unconditional whole-document fallback
or guessed synonym. Unlocated does not establish that an answer exists or is absent.
The previously mentioned `DOC-4c27875ffea162d4` data mismatch is not in these 58
locked rows and is not counted as an observed failure in this run.

## Offline regression evidence

The locator repair was reproduced first: two nominal-heading regressions failed
on the merged source while citation controls passed. Two configuration regressions
also failed before extending merger caveat parking. After the locator repair:

```text
PYTHONPATH=src SANDBOX_SKIP_DOTENV=1 HF_HUB_OFFLINE=1 <shared-python> -m pytest \
  tests/test_merger_sections.py tests/test_merger_extract.py \
  tests/test_merger_reads_hotfix.py -q -n 0 --no-cov
76 passed
```

The focused docs/budget additions pass with the locator files (91 tests), and
the two configuration checks plus the scripted caveat-route file pass (13 tests).
Pinned Ruff and Markdown lint pass. These checks do not establish live acceptance.

This uses the shared virtualenv with imports explicitly selected from the clean
fix checkout. It is a focused local regression, not a pipeline evaluation.
Original source artifacts are hash-checked for immutability; no new predictions
are generated. Full-suite/coverage acceptance for this additional patch remains
hosted work, separate from #486's already-passing checks.

Critical-regression coverage: rows 2/3 preserve selection and experiment cohorts;
row 5 retains failed-call reservations; rows 6/9 preserve source provenance and
completed locks; row 8 separates offline evidence from live claims; row 11 keeps
gates/cutoffs unchanged; new row 34 covers section lookup and contents/citation
rejection. No vendor, model/provider, credential-routing or spend-policy change.

Instruction check: relevant `AGENTS.md`, `CLAUDE.md`, code-mode, dispatch and
maintenance rules and the router/OpenRouter skill were compared with source,
run locks and merged PR evidence on November 28, 2026. Package version remains
0.4.0; that is not a publication claim. Current remote prices, service health,
newer label availability and model catalogs were not probed for this offline
audit and are not asserted as verified.

## Every saved document

Flags are diagnostic, not a new gate: `class` / `sub` are stored primary/subclass
mismatches; `caveat` marks historical caveat archival; `absent` marks a stored
nonempty-vs-documented-absence score; `review` is a historical park. `-` means none
of those flags, not a perfect extraction. Scores are the original stored headline,
including pre-repair scoring semantics. In those original scores, 35 documents
fall below 0.8; 0.8 is only a diagnostic reference, not a production threshold.

| Document | Expected class | Stage | Stored score | Flags |
| --- | --- | --- | --- | --- |
| `DOC-122e8818e9a49a0a` | corporate_record | archived | 0.7143 | - |
| `DOC-6d17fda455311945` | corporate_record | archived | 0.9902 | caveat |
| `DOC-0f56fe8db6df01bd` | corporate_record | archived | 0.8750 | - |
| `DOC-c40a11ac7f2c7b5b` | corporate_record | archived | 0.6361 | - |
| `DOC-7eb0c4c573a4595d` | corporate_record | archived | 0.8571 | absent |
| `DOC-69a70aad5c9fa382` | corporate_record | archived | 1.0000 | - |
| `DOC-a195b29d1b417e2f` | corporate_record | archived | 0.8706 | absent |
| `DOC-ef2f0660ed8b6f24` | corporate_record | archived | 1.0000 | - |
| `DOC-d267c99237fe2aad` | corporate_record | archived | 0.7500 | caveat, absent |
| `DOC-3c8bbbc8a8800cb4` | corporate_record | archived | 0.8670 | caveat |
| `DOC-b1aba7df0380a1b2` | contract | archived | 0.6000 | - |
| `DOC-7593cad0a956d743` | corporate_record | archived | 0.9197 | - |
| `DOC-c2faaaca9b224295` | contract | archived | 0.8351 | caveat |
| `DOC-66fe097617455eab` | corporate_record | review | 0.9614 | review, absent |
| `DOC-f7811cfcb5ceca4b` | corporate_record | review | 0.7877 | review, absent |
| `DOC-7da1948cb71d4784` | corporate_record | archived | 0.5426 | - |
| `DOC-e3afd3d853d33152` | contract | archived | 0.8182 | - |
| `DOC-9c716f372d196795` | contract | archived | 0.7586 | caveat |
| `DOC-dbfa4f9eb3f16433` | contract | archived | 0.7407 | caveat, absent |
| `DOC-46288536cdb50f9c` | contract | archived | 0.6667 | caveat |
| `DOC-7251775bb4a97b4b` | contract | archived | 0.6957 | absent |
| `DOC-9af76b3fef33b81f` | contract | archived | 0.7692 | caveat |
| `DOC-25f822c661011bfe` | contract | archived | 0.7059 | sub, caveat |
| `DOC-a9b6d938448397ba` | contract | archived | 0.9412 | absent |
| `DOC-b1f4f7eaa602b6a9` | contract | archived | 0.8800 | - |
| `DOC-279dc2953674597e` | contract | archived | 0.8462 | - |
| `DOC-2b510409d3b9a4a6` | contract | archived | 0.6897 | sub, caveat |
| `DOC-a7ea445212692b88` | contract | archived | 0.7333 | caveat, absent |
| `DOC-a56e38e855378380` | contract | archived | 0.7143 | caveat, absent |
| `DOC-5a81b8611e5a352c` | contract | archived | 0.6250 | caveat, absent |
| `DOC-695b0f6b7052fcb2` | contract | archived | 0.7407 | caveat, absent |
| `DOC-29f09728179ec9b8` | contract | archived | 0.6087 | caveat |
| `DOC-3ce2fb9a704b18e6` | contract | archived | 0.7429 | caveat |
| `DOC-dfb4e69a3ab10dc9` | contract | archived | 0.7692 | - |
| `DOC-16075386cdd1bfd0` | contract | review | 0.0000 | class, sub, review |
| `DOC-c9d4c4f8ff433527` | contract | archived | 0.7059 | caveat, absent |
| `DOC-f45b328fd8a54c8b` | contract | archived | 0.9524 | sub, caveat |
| `DOC-be1eccde5bae9c82` | contract | archived | 0.6667 | caveat |
| `DOC-dfd20f94bb76b6e4` | contract | archived | 0.7500 | caveat, absent |
| `DOC-dbe52fd78e44b0ef` | contract | archived | 0.8000 | caveat |
| `DOC-67a58cedb39a4e4f` | contract | archived | 0.8387 | caveat |
| `DOC-4503d1cb388eb0dd` | correspondence | archived | 0.5000 | caveat |
| `DOC-04b2290377b80295` | insurance_claim | archived | 0.8458 | caveat |
| `DOC-4ab4ecd86ecf275d` | merger_agreement | review | 0.0000 | class, sub, review |
| `DOC-7b30996a8b012214` | merger_agreement | archived | 0.2778 | caveat |
| `DOC-b11bea400a1f6bed` | merger_agreement | archived | 0.1250 | caveat |
| `DOC-70886d6a5e7a1a50` | correspondence | archived | 0.2727 | absent |
| `DOC-e8e65ba616a3c604` | insurance_claim | archived | 0.9406 | - |
| `DOC-619bf3b85f3b951e` | insurance_claim | archived | 0.9757 | - |
| `DOC-fe9cdbe2da2d6e72` | correspondence | archived | 0.6667 | - |
| `DOC-4ed3e884e9eb0978` | insurance_claim | archived | 0.9265 | - |
| `DOC-3c12b0f104d2869f` | insurance_claim | archived | 0.9341 | - |
| `DOC-f3742e4778b4d648` | insurance_claim | review | 0.0000 | review |
| `DOC-44a3458cdc6e9f86` | correspondence | archived | 0.4836 | absent |
| `DOC-50d447dc3ab8616f` | correspondence | archived | 0.6169 | sub, caveat |
| `DOC-eaabf08bbd6514eb` | correspondence | archived | 0.5833 | sub, caveat |
| `DOC-0c79bb3e79bac077` | correspondence | archived | 0.7143 | sub |
| `DOC-f7af031d61f7d7f5` | correspondence | archived | 0.8000 | sub, caveat, absent |

## Closure order

1. Land the additional locator/caveat fixes only after normal current-head review/CI.
2. Adjudicate the suspected class/label and absence conflicts through the near-gold
   workflow; preserve immutable evidence and independent review requirements.
3. Review remaining unlocated merger sections and the seven class-boundary cases;
   distinguish unsupported section layouts from legitimately absent terms.
4. Address remaining extraction/judge quality using offline evidence first. A
   stronger judge is a separately reviewed configuration, not an automatic model
   substitution or proof of improvement.
5. A future confirmation needs an owner launch, a fresh identity and renewed
   source/route/price/budget/spend checks. Do not resume the completed smoke or
   scale to 100 documents to discover known defects.
