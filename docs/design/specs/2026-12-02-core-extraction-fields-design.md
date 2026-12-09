# Core extraction fields (bare-bones entity schema): design

> **Read first (2026-12-03).** Superseded twice: by the core-only design of 2026-12-03, and by [ADR-0001](../../adr/0001-mailroom-dojo-is-the-source-of-truth.md) and [ADR-0002](../../adr/0002-bare-bones-schemas-per-type-and-subclass.md). Do not build from this page.

Status: superseded (2026-12-03). The owner moved this work to `mailroom-dojo`: its workspace starts
from a core extraction schema chosen from its own label snapshots, and every later field is
admitted one at a time through a measured gate (its design is in that repository's
`docs/plans/2026-12-03-core-extraction-schema-design.md`). The sandbox's own opt-in core-only extraction is designed in
`2026-12-03-core-only-extraction-design.md`, which replaces this draft.

## Intent and why

An insurance carrier we met with is working on a large, long-running document-intelligence
problem that lines up with the questions this sandbox already studies. They have not said which
extracted fields matter most to them, and they are content for us to propose a deliberately
**bare-bones** entity-extraction schema: for each document type and subclass in the Mailroom
dataset, the few fields with the strongest signal that are also the simplest to extract.

We want that schema to be the basis of an **entity-extraction evaluation**. So the schema we
show them and the fields we score must be the same thing, and the reason a field is in or out
must be explainable.

The owner's decision (2026-12-02): **fields we already have ground truth for come first**; fields
that would matter but lack labels go on a separate **gaps list**.

## Goals

1. A versioned config file, `config/extraction/core_fields_v1.json`, naming the core fields for
   every document class and, where a subclass has its own fields, the subclass add-ons.
2. A deterministic generator that builds that file from the label-coverage registry
   (`config/extraction/subclass_schemas.json`) using written rules, plus a hand-review overrides
   file where every manual add or drop carries a one-line reason.
3. A generated, reader-facing markdown summary (core fields per type and subclass, one line on
   why each was chosen, and label counts), suitable to hand to the carrier.
4. A generated gaps list: fields an insurer would plausibly value that are out of v1 because
   they lack truth, are nearly always empty, or are free text, with what would close each gap.
5. Core-field scoring of a stored run: the existing headline scorer applied only to the core
   fields, reported per class, per subclass and per field. No model call, no spend.

## Non-goals

- Changing the extraction schema or prompt the pipeline sends to the model. v1 scores the
  extractions we already produce, restricted to core fields. A slimmed-down schema sent to the
  model is a possible follow-up (it needs a run, and so the spend gate).
- New labels. Label work for the gaps follows the near-gold playbook as separate work.
- Changing the extraction gate's key-field lists (`config/decisions/extraction_gate_v1.3.0.yaml`)
  or the default headline score.
- Porting to `mailroom-dojo`. It can adopt the file later as configuration.

## Anti-goals (a failure even if it works)

- A field whose truth is almost always the same value (usually empty), so a model that answers
  "none" scores well. That inflates the score and tells the carrier nothing.
- Free-text fields (summaries, descriptions, clause text) in the core set: they have no simple
  right answer, and "bare bones" means fields that are simple to check.
- Hand-picked fields with no recorded reason. Every inclusion is either a rule result or an
  override with a reason.
- Anything under `vendor/` edited, or a paid/live run launched.

## Constraints

- Repository rules in `CLAUDE.md`: no `vendor/` edits, no machine paths, no paid or live work,
  `ruff` clean, the coverage floor stays at 84, focused local tests (`-n 0 --no-cov`), and a new
  docs page is indexed in `docs/README.md`.
- Inputs are committed files only (the registry and its recorded `inputs`: dataset revision and
  overlay hashes). The generator must not read the Hub or `data/runtime/`.
- The registry is rebuilt as labels change; the core-fields file records the registry's sha256
  so a stale file is detectable (`--check` fails).

## Approaches considered

| Approach | Trade-off | Outcome |
|:--|:--|:--|
| A. Written spec only | Fastest, easy to share; nothing scores against it, and it drifts from the labels | Rejected |
| **B. Config file is the schema; generator, generated doc and core-field scoring** | Reproducible and auditable; the doc and the eval cannot diverge; costs a script, tests and gates | **Chosen by the owner** |
| C. B without scoring | Most of B's audit trail at about half the cost; the eval needs a second step | Rejected |

## Design

### 1. Selection rules (in the generator)

A **class core field** must pass all of:

| Rule | Default | Why |
|:--|:--|:--|
| Scorable | registry `effective_status == "scored"` | Must have truth the Dojo scores |
| Simple type | registry field `type` in `name`, `date`, `money`, `id`, `label`, `entity_list:name` | Excludes `free_text` and free-text lists |
| Not descriptive | not `keywords`, `subject_matter`, `intent` | Classification or summary output, not entity extraction |
| Enough labels | `labeled >= 30` and at least 20 labelled in `dev` | Enough documents to measure |
| Not near-constant | `dominant.share < 0.90` | Blocks the "answer none and win" field |
| Bare bones | at most **6** per class, ranked: in the extraction gate's key-field list first, then by `labeled` | Keeps the set small |

A **subclass add-on** (only for subclasses that have their own fields: corporate-record subclasses
today; contract and merger `salient` entries are clause categories, not fields, and are not
add-ons) must pass the type and near-constant rules at subclass level, plus
`valued >= 15` (documents whose truth is non-empty) and at least 8 valued in `dev`. At most
**2** per subclass, ranked by `valued`. Counting valued documents rather than labelled ones
matters: `indenture.maturity_date` has 36 labels but only 4 non-empty.

Thresholds live in the overrides file (below), not in code, so a change is a reviewed config edit.

### 2. Overrides

`config/extraction/core_fields_overrides_v1.yaml`: the thresholds, plus `add` and `drop` entries
per class or subclass, each with a required `reason`. The generator refuses an override without
a reason, and refuses an `add` for a field with no truth (that belongs on the gaps list).

### 3. Output file

`config/extraction/core_fields_v1.json`, sorted keys, stable output:

```json
{
  "schema": "mailroom.core_fields/v1",
  "registry_sha256": "<sha of subclass_schemas.json>",
  "overrides_sha256": "<sha of the overrides file>",
  "registry_inputs": { "...": "copied from the registry's inputs" },
  "classes": {
    "insurance_claim": {
      "core": [{"field": "claim_number", "type": "id", "labeled": 1100, "dev": 229,
                "dominant_share": 0.001, "basis": "rule"}],
      "subclasses": {}
    },
    "corporate_record": {
      "core": ["..."],
      "subclasses": {"indenture": [{"field": "trustee", "valued": 38, "dev_valued": 20,
                                    "basis": "rule"}]}
    }
  },
  "gaps": [{"class": "insurance_claim", "subclass": null, "field": "denial_reasons",
            "why_out": "near_constant (0.967 empty)", "to_close": "label more denied claims"}]
}
```

`basis` is `rule` or `override: <reason>`.

### 4. Gaps list

Every field the rules reject goes on the gaps list with its reason
(`no_truth`, `too_few_labels`, `near_constant`, `free_text`, `over_cap`), plus a hand-written
`candidates` section in the overrides file for fields an insurer would plausibly value that are
not in the registry at all. Seed candidates (the builder writes them as entries; the owner
can edit): insurance-claim subclass fields for auto (vehicle / VIN), property (loss location),
and the health subclasses (provider, service dates); `claim_checklist` (no truth);
`denial_reasons` (97% empty); merger `acquirer`/`target` (29/24 labels); corporate
`certificate_of_formation` (no rows) and `board_resolution` (3 labels).

### 5. Generated summary doc

`docs/extraction/core-fields-v1.md` (new folder; indexed in `docs/README.md`), written by the
generator: a short intro (what "core" means and the rules in plain words), one table per class
(field, what it is, labels, and why it is in), subclass add-ons, and the gaps list. It must
contain nothing machine-specific, no run ids and no document text: field names, counts and
reasons only, so it can be shared outside. `--check` fails if the committed doc differs from a
fresh render.

### 6. Core-field scoring

`score_core(row, pred, core)` in the new module: compute the non-core fields for the row's class
and labelled subclass, drop them with `job.pair_report.without_fields`, and score with the
existing headline scorer (`job.pair_report._score`). Report, for a stored run directory
(`job.pair_report.load_arm`, which requires its `dataset.jsonl` and `items.jsonl`) or a committed
report bundle: the per-class mean, per-subclass mean, and
per-field accuracy on core fields with `n`, plus the count of documents with no core truth
(unscored, not zero). It reads stored answers only; it makes no model call. A committed bundle has
no `dataset.jsonl` and uses other file names, so it is never passed to `load_arm` unchanged: its
truth is rebuilt the way `sandbox rescore` does it, with `rescore.truth_spec` from the locked
dataset revision, or from `--dataset-file`.

The builder must verify (test first) that a field dropped from the truth row is not scored even
when the prediction carries it. If the scorer scores prediction-only fields, drop them from the
prediction side too, in the new module, never in `vendor/`.

### 7. Entry point

`python -m mailroom_sandbox.core_fields build | check | score <run>`. No new `sandbox`
subcommand in v1, so the generated CLI reference does not change. `check` is cheap and offline,
and joins the existing committed-generated-file checks.

### 8. Tests

Focused unit tests in `tests/test_core_fields.py` using a small synthetic registry fixture: each
rule rejects what it should (including the `maturity_date` valued-vs-labelled case), the cap and
ranking, override validation, stable output, `check` detects a stale registry hash, and
`score_core` on synthetic rows (a non-core field never moves the score; a row with no core truth
is unscored). One deliberate mutation (disable the near-constant rule) must turn a test red.

## Rule preview on the current registry (informational, not the final set)

Running the rules (before the cap of 6 and before the descriptive-field exclusion) on the committed registry
(dataset revision `ff4ca546`) gives, for example:

- **insurance_claim**: claim_number, policy_number, insured_party, insurer, date_of_loss,
  date_filed, claimed_amount, claim_type, coverage_determination, adjuster (1,100 labels each).
- **correspondence**: sender, recipient, communication_date, communication_type, urgency.
- **contract**: parties, document_name, agreement_date, effective_date, governing_law,
  signatories, dispute_forum, contract_value. Contract `expiration_date` fails as 92% empty.
- **merger_agreement**: parties, agreement_date, signatories, per_share_cash_amount,
  target_termination_fee, financial_advisors, outside_date and others (31–69 labels).
- **corporate_record** core: entity_name, record_type, jurisdiction, effective_date,
  signatories. Subclass add-ons that pass: indenture (trustee, securities_series),
  subsidiary_list (subsidiaries, subsidiary_jurisdictions), rights_instrument (instrument_kind,
  holder), officer_certificate (officer_title, certifying_officer), articles_of_incorporation
  (registered_agent). Bylaws, powers of attorney, charter amendment, board resolution and
  certificate of formation get no add-on in v1 (too few non-empty labels): gaps.

## Left to the builder

- Module layout, helper names, and the exact wording of the generated doc's reasons.
- The one-line description of each field in the doc (take it from the registry `guide` where
  one exists).
- Whether `check` is wired into `scripts/` gate collections now or in a follow-up, provided the
  CI `checks` job definition is updated in the same change if it is.

## Calls made without the owner (correct if wrong)

- The cap of 6 per class and 2 per subclass, and the thresholds (30 labels, 20 dev, 15 valued,
  8 dev valued, 0.90 near-constant).
- Dropping `intent`, `keywords` and `subject_matter` from the core set as descriptive.
- v1 scores existing extractions on core fields; it does not change what the model is asked.
- The home is `local-mailroom-sandbox`; `mailroom-dojo` can adopt it later.
