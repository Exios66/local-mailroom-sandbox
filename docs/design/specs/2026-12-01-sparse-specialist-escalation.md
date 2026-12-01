# Sparse specialist escalation (rc17 review-rate diagnosis)

Where a stronger specialist model would remove the most qwen3.7-flash extraction errors for the
least use. This is evidence for the arms and a design for a per-document hotfix. It changes no code.

## Evidence

The evidence is an offline rescore (current scorer, SHF-030 included) of 525 first-pass extractions
on dev documents, from 17 local runs. The `runbook-v2` held-out and retired held-out ids are
excluded. A document is bad when its class is wrong or its extraction quality is under 0.9. There
was 1 class error, so the errors are extraction errors, not sorting.

| Class | Bad | Share of all bad | Share of specialist tokens |
|---|---|---|---|
| contract | 85% | 35% | 44% |
| correspondence | 70% | 32% | 10% |
| corporate_record | 58% | 17% | 11% |
| insurance_claim | 31% | 14% | 12% |
| merger_agreement | 29% | 2% | 22% |

Within a class, the errors sit in narrow slices:

- **Corporate records.** `rights_instrument` (21 of 21 bad) and `charter_amendment` (19 of 22)
  are bad; `bylaws` (1 of 21) and `indenture` (1 of 12) are good.
- **Insurance claims.** Claims of 4k to 16k characters are bad 34 of 39 times. Under 4k they
  are bad 10 of 103 times.
- **Correspondence.** `memo` (17 of 18), `meeting_request` (15 of 15) and `notice` (11 of 12) are
  worst. The misses are mostly `sender` and `communication_type`; HF-057 and HF-058 target the
  second.
- **Contracts.** Bad in every subclass and length band. The misses are the clause fields
  (`payment_terms`, `term_length`, `termination_notice_period`), then `parties` and
  `dispute_forum`.

By weighted tokens, the judge uses 30% of the spend, the sorter and its reviewer 26%, and the
specialists the rest. The judge is not the error source: its `partial` verdicts are mostly right.

## Arms (class level, existing `agent_models`)

- `rb1-r13b-dev50-rc17-af-xplus-cc`: the corporate and correspondence specialists run on
  qwen3.7-plus. This is about 21% of specialist tokens and holds 49% of the bad documents.
- `rb1-r13b-dev50-rc17-af-xplus`: the same plus contracts. This is about 65% of specialist tokens
  and holds 84% of the bad documents.

Compare each arm with `rb1-r13b-dev50-rc17-af-base` on review rate and wrong archives per class.
Cost is read from billed runs only.

## Per-document escalation (proposed hotfix, not built)

A specialist's model is fixed when the agent is built (`get_llm(agent_name)`). A slice rule needs
a per-call switch:

- **Config.** `confidence.by_class.<class>.specialist_escalation: {model, subclasses, min_chars}`.
  The settings would be corporate `{rights_instrument, charter_amendment}` and insurance
  `min_chars: 4000`.
- **Where it acts.** It wraps `agents.base.BaseAgent._call_structured` for the class's specialist
  only. It picks the model from the routed subclass and the document length before the call.
- **Run record.** The escalated model is named in the run lock. It needs a price in
  `config/api_prices.yaml`. It is checked by the served-model pin check (critical regression 4) and
  counted per call in `served.jsonl`.
- **Archive floors.** HF-035 floors calibrated on flash must not apply to an escalated call
  (`archive_floor_mismatches`).

Build it only if a class-level arm shows that the stronger model fixes the slice. The class-level
arms answer that question at little extra cost for corporate and correspondence.
