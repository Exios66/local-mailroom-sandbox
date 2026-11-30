# CUAD and MAUD source answers: findings and approved next steps (2026-11-29)

This archive hands off four approved tasks, so another agent can pick them up. Each one
reduces how much the labels depend on interpretation, by using the answers the CUAD and MAUD
source datasets already give. None of the four has started. Nothing here changes a label, a
release or a cut.

The work so far is on main:

- **#483**: CUAD clause pointers for contract label passes (`gold_labels.py batch --cuad-pointers`).
  The [playbook](../../../../docs/gold-labels/NEAR_GOLD_PLAYBOOK.md) and the
  [pass brief template](../../../../docs/gold-labels/PASS_BRIEF_TEMPLATE.md) say how label passes
  use them.
- **rc.13** is the production label cut (#481).

Read `CLAUDE.md`, `AGENTS.md` and the near-gold skill (`.cursor/skills/near-gold-labels/SKILL.md`)
first. Their rules apply to every task below:

- Never label heldout documents.
- Never commit document text.
- Never edit `vendor/`.
- Merge only on green CircleCI.
- Keep requester details out of PR text.

## Contents

| Path | What it is |
|---|---|
| `maud/scripts/profile_maud.py` | Profiles MAUD: splits, questions, sub-questions, answers. |
| `maud/scripts/match_compare.py` | Matches MAUD contracts to our 152 mergers, measures how much excerpt text is verbatim, and compares Hub answers with MAUD's. |
| `maud/scripts/check_anomalies.py` | Duplicate-text and excerpt-ownership probes. |
| `maud/results/match.json` | Per-contract match: name, `doc_id`, hash and normalised-text equality, excerpt coverage. |
| `maud/results/hub_vs_maud.json` | Hub `maud_clause_labels` against MAUD answers, with per-key sub-question attribution. |
| `maud/results/maud_questions.json` | All 92 MAUD questions: category, sub-questions, answer counts, multi-label flag. |
| `maud/results/maud_missing_questions.json` | The questions the Hub does not fully carry, with per-contract coverage. |
| `maud/results/maud_contract_splits.json` | The MAUD split of each contract. It is per example, so every contract is in all three splits. |
| `maud/results/*_digest.txt` | Short printed digests of the two runs. |
| `party-roles/{proto,derive}.py`, `party-roles/report.json` | The `party_roles`-from-CUAD-`Parties` trial that was **not admitted** (see below). |

The scripts are scratch scripts kept as evidence. They find the repository checkout from their own
location and read the rc.13 cut from `MAILROOM_RC13_CUT` (the
`mailroom-issues/…/v9.3.1-rc.13/master/mailroom_dataset_v9.3.1-rc.13` prefix). They also expect the
MAUD download in a scratch `data/` directory and the Hub cache
`data/cache/Lucius-Morningstar__mailroom-dataset__ff4ca546d434/`. MAUD itself is not committed, because it is 152 MB and contains document text. Fetch
it from Hugging Face `theatticusproject/maud`, revision
`37d5c3b95d18dcd8404cc5ce3fd5069be062392f`. It is licensed CC BY 4.0, which requires attribution.
Run anything that reads it with `python -I`.

## Findings

### CUAD on contracts

- 509 of 600 contracts carry `cuad_clause_labels`, which covers 41 categories. All 13,753 spans
  sit exactly at their offsets in `doc_text`.
- The label-repaired builder
  (`reports/datasets/mailroom-dataset-v9.3-label-repaired/build_label_repaired.py`, the
  `generated_derived` source) already derives these fields from CUAD on every split:
  - `document_name`, `parties`, `effective_date`, `agreement_date`, `governing_law`;
  - `term_length`, `renewal_terms`, `expiration_date`, `termination_notice_period`,
    `dispute_forum`, `cuad_clauses`.
- **Party roles.** CUAD's `Parties` spans almost never contain the role word. In the trial, 96
  of the 99 derived roles were `other`. Its party lists also repeat aliases ("DIALOG",
  "Dialog Semiconductor (UK) Ltd.") and pick up stray tokens. 155 of the 186 candidate cells are
  heldout. Nothing was admitted.
- **Pointer counts.** On the rc.13 dev and calibration queue (209 documents, 640 open cells),
  pointers cover 186 fields on 98 documents. Most CUAD `Expiration Date` spans state a relative
  term ("five (5) years from the Effective Date"), which is why the cell is a documented absence
  of a calendar date. The `generated_derived` date absences that have a CUAD span are blank
  templates ("September ___, 2019"). Both are right as labelled.

### MAUD on mergers

- MAUD is the source of our 152 merger documents. `contract_N` names match one to one. The 100
  full texts MAUD publishes equal our `doc_text` after whitespace normalisation, though only 2
  match byte for byte.
- **Hub answers agree with MAUD.** On the 151 matched documents, 2,471 of 2,472 Hub answers
  equal a MAUD answer under the same `text_type`. The one miss is contract_41,
  "Superior Offer Definition".
- **Collapsed keys.** 14 Hub keys each collapse several MAUD questions into one answer, with
  "MAE Definition" covering 39. Dojo's 12 `uncertain` flags in `maud_schema.py` do not match
  this. 8 flagged keys are collapsed; 4 flagged keys map one to one (Breach of Meeting Covenant,
  Breach of No Shop, Compliance with Covenant, Limitations on FTR); and 6 collapsed keys are not
  flagged (matching rights COR and FTR, Board determination (no-shop), Knowledge Definition,
  Ordinary course, Superior Offer).
- **Coverage.** 84 of MAUD's 92 questions are not fully carried by the Hub, and 41 are never
  carried. Most are answered for 147 to 151 agreements; Absence of Litigation has only 13.
- **No offsets.** Excerpts are several spans joined with `<omitted>` and `(Page N)` markers, with
  no character offsets. 86.4% of the 11,100 pieces are verbatim in our text, and the median
  per-contract character coverage is 99.8%. Offsets must be recovered by searching.
- **Split leak.** MAUD's split is per example, so it cannot be reused next to ours.

### Two document defects

- **`DOC-4c27875ffea162d4` (contract_149, dev)** has exactly the same `doc_text` and
  `content_sha256` (`7a84e0d4d211…`) as `DOC-1d4c45a28e2a7b73` (contract_148, dev), the
  Kimco Realty / Weingarten Realty merger.
  - None of MAUD's contract_149 excerpts occur in it.
  - Its `maud_clause_labels` belong to the real contract_149 and differ from contract_148's on 10
    of 17 keys.
  - In rc.13 its `maud_clauses` cell is `disputed_unresolved`. Its `parties`, `acquirer`,
    `target` and `legal_counsel` cells are Kimco/Weingarten, derived from the duplicated text.
  - It is listed in `config/splits/runbook-v2/dev.ids` and `dev-long.ids`.
- **contract_88 (MAUD side).** Our text equals MAUD's own contract_88 text, but only 24% of
  MAUD's contract_88 excerpt characters occur in it. Its longest excerpt pieces are found in our
  contract_35. Treat MAUD's contract_88 answers as unreliable.

## Approved next steps

The owner approved all four on 2026-11-29. Each is its own PR; review it against
`docs/critical-regressions.md`.

### A. Fill heldout contract cells from CUAD with fixed builder rules (no labelling)

Fixed rules in the label-repaired builder may fill heldout contract cells from CUAD's answers.
No agent reads or labels heldout text.

1. List the heldout contract cells that are still empty in the rc.13 provenance CSV, by field,
   where CUAD has a span for that field (the categories are `gold_labels.CUAD_POINTER_CATEGORIES`).
   Fields the builder already derives are not gaps.
2. Write one rule per field. A rule that cannot ground its value in a span leaves the cell
   empty; it never guesses.
   - **`party_roles`:** take a role only when the text next to the party name defines it
     (`("Licensor")`, `hereinafter "Distributor"`), mapped to the closed vocabulary. Never emit
     `other` by default, because the trial showed that gives no information. Merge aliases into
     one party.
3. Tag the source `generated_derived`, so the existing source weighting and stager rules apply.
4. Rebuild the release offline. Check that only heldout cells, and only the intended fields,
   move. Test each rule on fixture text.
5. Heldout scores will change. Say so in the PR. Moving production to a new cut is a separate,
   later step.

### B. Draft the merger deal-point field expansion (proposal first)

Scored merger fields are owned by llm-dojo-scoring (`schemas/doc_classes.py`, `maud_schema.py`).
The order is: proposal, then an upstream Dojo PR, then a vendor refresh with `/vendor-sync`, then
sandbox wiring. Never edit `vendor/`.

Proposed short list, all MAUD questions with closed answer sets. A field that names several
questions keeps one answer per question as a structured value (for example
`{initial, additional, number_of_additional}`), so it never collapses independent answers into one;
collapsing them is what makes today's `maud_clauses` keys ambiguous. Each answer is scored on its own.

| Field | MAUD question(s) | Answers |
|---|---|---|
| `matching_rights_period_cor` | Initial matching rights period (COR); Additional … for modifications (COR); Number of additional … (COR) | "2 business days or less", "3 business days", "4 business days", …; "Continuous matching right"/"None" |
| `matching_rights_period_ftr` | The same three questions for FTR | as above |
| `tail_period_length` | Tail Period Length | "within 6/9/12 months", "12 months or longer", "Other" |
| `tail_acquisition_proposal` | Acquisition Proposal Timing; … publicly disclosed; … still pending | 8, 2 and 2 values |
| `acquisition_threshold` | Definition includes stock deals; Definition includes asset deals | "Less than 50%", "50%", "Greater than 50% …", "All or substantially all" |
| `mae_carveout_relational_language` | Relational language (MAE carveout) (Dropdown); Relational language (MAE) applies to | "Resulting from"/"Relating to"/…; all/some carveouts |
| `fiduciary_exception_standard` | Fiduciary exception: Board determination standard (no-shop); COR standard (superior offer) | 9–10 values |
| `bringdown_standard_general` | Accuracy of Target "General" R&W: Bringdown Standard; … Bringdown Timing | 4 and 2 values |

MAUD has no termination-fee amount or trigger question, so a termination fee field cannot come
from it; leave it out or label it near-gold separately. Truth would come from the MAUD answers,
joined by contract name. Skip contract_149 until its text is fixed (C), and treat contract_88 as
suspect. Fetch the answer CSVs at the pinned revision and keep the `data_type` (main / abridged
/ rare) so it can be checked. The proposal should also fix Dojo's `uncertain` flags to match the
collapsed-key list above.

### C. Ask the dataset source to fix contract_149's text

The Hub dataset is `Lucius-Morningstar/mailroom-dataset`, revision `ff4ca546`. Draft for the
issue or discussion:

> `contract_149_merger_agreement.txt` (DOC-4c27875ffea162d4) has the same text as
> `contract_148_merger_agreement.txt` (DOC-1d4c45a28e2a7b73): identical content_sha256, the
> Kimco Realty / Weingarten Realty merger. Its `maud_clause_labels` belong to MAUD's contract_149
> and differ from contract_148's on 10 of 17 keys, so the row's text and answers describe
> different agreements. MAUD's own contract_149.txt (theatticusproject/maud @ 37d5c3b9) is the
> right text.

Until it is fixed, propose a sandbox exclusion for `DOC-4c27875ffea162d4`, for example a
`config/splits/runbook-v2/*.exclude.ids` entry or an SHF scoring hotfix row. That is its own PR,
and it changes dev n by one.

### D. Run the next contract label round on the 640 open cells, with pointers on the label side

Follow `docs/gold-labels/NEAR_GOLD_PLAYBOOK.md`. Contract dev and calibration only; never
heldout.

```bash
C=<pinned corpus dir, revision ff4ca546>
.venv/bin/python scripts/gold_labels.py queue --corpus $C --revision ff4ca546d4346991628c2616ae014afc15e9fe04 --out data/runtime/gold/queue.jsonl
for s in dev calibration; do .venv/bin/python scripts/label_eda.py queue --queue data/runtime/gold/queue.jsonl --split $s \
    --class contract --out data/runtime/gold/focus-$s.jsonl; done
cat data/runtime/gold/focus-{dev,calibration}.jsonl > data/runtime/gold/focus.jsonl   # 209 docs, 640 cells
.venv/bin/python scripts/gold_labels.py batch --queue data/runtime/gold/focus.jsonl --corpus $C --doc-class contract \
    --size 6 --max-batch-chars 400000 --cuad-pointers --out data/runtime/gold/batches-label
.venv/bin/python scripts/gold_labels.py batch --queue data/runtime/gold/focus.jsonl --corpus $C --doc-class contract \
    --size 6 --max-batch-chars 400000 --out data/runtime/gold/batches-check
```

The last run gave 37 batches. Label passes get `batches-label` and check passes get
`batches-check`. Then run validate, disputes, a source-reading review and `add`, and archive the
round under `data/labels/repair-artifacts/`. Rebuild the overlay, registry, pool and release,
then stage the next cut and pin it.
