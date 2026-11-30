# v93-20261130-dev-entity-expansion

A dev-split expansion round for the two classes whose entity schemas were still open: contract
target fields and merger agreement entity fields. Scope is **expansion** only: every assigned cell
was unlabeled in both the merged release and the pinned staged cut `9.3.1-rc.16` (manifest sha256
`fc25e854`) before the round. No existing label was changed, no `heldout`, calibration or pool
document was read, and nothing here is human gold (`use_as_truth: false`).

Text: Hub revision `ff4ca546d4346991628c2616ae014afc15e9fe04`, each label bound to its document's
`content_sha256`. Checkout: `e0ce2e8d` (the guide and playbook with the rc.13 to rc.16 repair
lessons). `INDEX.json` records the guide, registry and queue hashes, the sha256 of every file here
and which admission command read it.

## Queue

| Class | Documents | Cells | Fields |
| --- | ---: | ---: | --- |
| contract | 25 | 150 | the nine catalog targets (`gl.TARGET_FIELDS`) |
| merger_agreement | 59 | 558 | the 16 direct entity fields (not `merger_consideration`) |

Left out of the queue on purpose:

- 46 open contract cells that carry a `review_rejected` or `gate_reject` row from an earlier round
  (redactions, non-dollar amounts, ambiguous clauses). Relabeling them would repeat a settled hold.
- 328 open contract cells in runtime fields that are not catalog targets (`effective_date` 117,
  `document_name`, `parties`, `term_length`, `renewal_terms`, `cuad_clauses` 37 each,
  `governing_law` 26). The guide requires a tested admission extension before they are labeled.
- The one open corporate gate cell (`DOC-51092450a52e256c` `principal_amount`): a bracketed
  placeholder amount in a form indenture.

## Method

1. **Two independent passes** per batch (`submissions/*-raw-label.jsonl`, `*-raw-check.jsonl`): 3
   contract groups and 21 merger batches, 48 passes. Each pass read the document text only, was
   barred from existing labels and from the other pass, and validated its own file. Contract label
   passes saw CUAD clause offsets as locators (`--cuad-pointers`); check passes did not. Scripts
   retrieved text and formatted output; no value was rule-derived.
2. **Gate.** `gold_labels.py validate`: 50 contract and 118 merger submissions, no rejections.
   A second format check found no value outside the forms the extraction schema asks models for
   (ISO dates, plain dollar figures, bare-number ratios, the 17 registered role tokens, lists of
   strings).
3. **Triage** (`review/*-triage.json`): each cell is `agree`, `dispute`, `one_held` or `both_held`.
   A cell either pass left out as ambiguous, redacted, conditional or relative is held, never
   turned into an absence.
4. **Source review** (`review/REVIEW_BRIEF.md`, packets and decisions in `review/`): a different
   model from the passes read the source for every dispute, every risk-flagged agreement and a
   declared random control sample of ordinary agreements (seed 20261130). Candidates were
   anonymised and shuffled (`*-candidate-key.json` maps them back).
5. **Admission** with `gold_labels.py add` (and `add --missing-fields` for two merger documents
   the catalog already held), from the projections `submissions/devx-*-{new,mf}-*.jsonl`. The raw
   passes are kept beside them unchanged.

| | contract | merger |
| --- | ---: | ---: |
| Cells both passes agreed on | 98 | 523 |
| Disputes | 26 | 12 |
| Held by one or both passes | 26 | 23 |
| Reviewed: disputes | 26 | 12 |
| Reviewed: risk-flagged agreements | 15 | 26 |
| Reviewed: control sample | 12 | 30 |
| Control sample confirmed | 12 of 12 | 30 of 30 |

Risk triggers: a pass confidence below 0.6 (contract) or 0.8 (merger), or a `party_roles` value
containing `other`.

## Admitted

**638 near-gold labels on 78 documents**: 496 populated and 142 documented absences.

| | contract | merger |
| --- | ---: | ---: |
| Documents | 19 | 59 |
| Labels | 111 | 527 |
| Populated | 63 | 433 |
| Documented absence | 48 | 94 |
| Two agreeing passes | 87 | 515 |
| Review: label pass accepted | 8 | 5 |
| Review: check pass adopted | 12 | 5 |
| Review: corrected | 4 | 2 |

One correction is a twin harmonisation: `DOC-1d4c45a28e2a7b73` and `DOC-4c27875ffea162d4` hold the
same text, so the reviewed `effective_time` entry for the second is applied to the first
(`review/devx-merger-decisions-twin-harmonisation.jsonl`). Their other eight shared cells came out
equal from four independent readings.

## Held out (70 cells)

`submissions/devx-contract-held.json` (39) and `submissions/devx-merger-held.json` (31) list every
cell with its reason.

- **`party_roles`, 14 contract cells.** 11 are agreements both passes labelled `other` only because
  the gate needs the literal role word, while the text shows a registered role in substance
  (Seller and Buyer, a consultant and its client, joint-venture partners, mutual cross-licensors).
  A model given the registered option list would answer `supplier`, `customer` or
  `service_provider`, so `other` would score a correct extraction as wrong. They stay unlabeled
  with the substantive role in the review note. Two more have a blank or redacted party, and one
  dispute (mutual cross-licensors, which one role per party cannot express) was rejected.
- **Money, 29 cells** (contract `contract_value` 12, merger fees 16, `per_share_cash_amount` 1): amounts in euros, sterling,
  RMB, kina or Canadian dollars; redacted schedules; fees tiered by circumstance; fees defined as
  "the lesser of" a base amount and an uncomputed REIT cap; and one agreement bundled with an
  amendment that replaces the figures.
- **Dates, 10 cells:** relative outside dates ("twelve months after the date of this Agreement"),
  blank preamble dates, and one date split by underline artifacts in the text.
- **Other, 17 cells:** unsigned or conformed-only execution blocks, a merger sub formed after
  signing, two-step mergers with several effective times, an election-dependent exchange ratio, a
  holding-company structure with no defined Parent (coordinator hold,
  `review/devx-merger-coordinator-holds.json`), and territories stated only for a side licence.

## Effect on the release

`reports/datasets/mailroom-dataset-v9.3-label-repaired/` was rebuilt after the subclass registry and
the judge reference pool. Against the previous commit exactly 638 provenance cells changed, all from
`unlabeled`: 602 to `near_gold_two_pass` and 36 to `near_gold_reviewed`.
`values_moved_by_reviewed_precedence` is empty and `needs_human` stays at 23.

| Dev split (`label_eda.py summary --split dev`) | Before | After |
| --- | ---: | ---: |
| contract, labeled cells | 3,675 of 4,199 (87.5%) | 3,786 (90.2%) |
| merger_agreement, labeled cells | 486 of 1,062 (45.8%) | 1,013 (95.4%) |

These are merged-release counts. The pinned cut `9.3.1-rc.16` is immutable and does not carry
these labels; they reach production only through a new staged cut. The rebuilt registry changes
`subclass_fields_sha256`, so a run lock written against the old registry refuses to resume.

## Known limits

- Of 621 agreed cells, 83 had a source review; the other 538 rest on two agreeing passes that
  cleared the gate. The round is not fully source-verified.
- Merger agreements run 200,000 to 740,000 characters. Passes read the head, the tail and every
  anchor hit, not every character, so an absence means "not found by search".
- `financial_advisors` lists the firms named in either side's brokers and fairness-opinion
  provisions. A few are named only as the acquirer's broker (for example a bank in a "No Brokers"
  exception); reviewers kept them under the field definition and flagged them in their notes.
- Several merger text files hold the agreement twice, or bundle later amendments. Values come
  from the original agreement; an amendment's extra signer is not a signatory.
- `DOC-0a29136832720e65` has corpus subclass `mixed_cash_stock`, but both passes read an all-cash
  agreement and labelled `exchange_ratio` absent. The subclass was not changed.
