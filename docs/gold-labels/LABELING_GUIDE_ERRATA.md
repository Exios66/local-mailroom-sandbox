# Labeling guide: corrections pending the next registry rebuild

Read this page together with the [labeling guide](LABELING_GUIDE.md). Where they differ, this
page wins.

**Why a separate page.** The subclass registry (`config/extraction/subclass_schemas.json`) records
the sha256 of the guide's bytes, and run locks depend on the registry. Any edit to the guide makes
the registry stale until it is rebuilt (`sandbox schemas build`), and a rebuild changes the hash
existing run locks were made on. So the guide keeps its bytes until the registry is next rebuilt
for the bare-bones schemas
([alignment plan](../design/plans/2026-12-03-gold-gate-sandbox-alignment.md), step S4). The
corrections below are folded into the guide in that same change, and this page is then deleted.
`tests/test_subclass_schemas.py` fails if the guide is edited without a rebuild.

## Corrections (checked 2026-12-03)

1. **What counts as gold.** The labels written under the guide are **silver**, however many
   passes and reviews agree. A label is gold only after it passes a signed gold gate round
   ([ADR-0003](../adr/0003-gold-and-silver-labels-and-the-gold-gate.md)). Read the guide's title
   and its "gold labels" wording as "near-gold labels". The names `gold_labels.py`,
   `data/labels/gold/` and this folder's name are historical: they hold near-gold records.
2. **Machine and human review.** Where the guide says machine review "is not human gold", read:
   a `near_gold` record is silver, and neither machine review nor a person's review outside a
   gold gate round makes it gold.
3. **Repair baseline.** The guide's baseline stops at rc.16 (2026-11-30). It also includes the
   2026-12-01 rounds carried into rc.17 to rc.19, including the correspondence content type, the
   `instrument_kind` vocabulary, the contract party and signer conventions, the CUAD
   term/renewal split and the appended-instrument signer ruling. The newest staged cut is
   `9.3.1-rc.19` (`config/staged_overlays.yaml`).
4. **Commands.** Run the guide's `python scripts/gold_labels.py ...` commands with the project
   interpreter, `.venv/bin/python scripts/gold_labels.py ...`.
5. **Field definitions.** For a bare-bones schema field, mailroom-dojo's field contract is the
   definition ([ADR-0001](../adr/0001-mailroom-dojo-is-the-source-of-truth.md)); the guide's entry
   follows it once the contracts are pinned here.

## Conventions settled by review

The [mislabel catalogue](../../reports/labels/mislabel-catalogue.md) traces these failure patterns
to conventions that were open questions, or were written only in a review record, when the labels
were made. They are settled; label by them. The first three come from the 2026-11-18 consensus
votes (`data/labels/review/consensus_votes.jsonl`): the corporate `entity_name` rule is recorded in
`data/labels/review/README.md`, and the `group` and `other` rules in
`data/labels/review/policy_questions.json`. The others come from owner rulings recorded in the
repair rounds named.

1. **Corporate `entity_name`** (policy group `entity`). The entity the record itself names,
   never the EDGAR filer; `null` when the record names none.
2. **Correspondence `recipient` as a group** (policy group `group`). A salutation or `To` line
   that names a defined group (a membership qualified by an organisation, market, service or
   event) is the recipient. An open-ended audience phrase such as "All Interested Parties" is
   `null` (the `group` decision in `data/labels/review/policy_questions.json`). The generic
   salutations the guide's `recipient` row lists ("Dear Friends", "Gentlemen", "All", "To Our
   Readers") are `null` too. `gold_labels.py validate` flags exactly these settled forms
   (`generic_addressee`). No record settles a header's group or list name as `null`: the header's
   first `To` entry is the recipient as printed.
3. **Correspondence `sender`** (policy group `other`). A name the text gives as the sender: a
   signature, a `From` line, an issuing body named as speaking. A sponsor or department merely
   mentioned in the body of an unsigned announcement is not a sender.
4. **Effective dates differ by class.** For a corporate record, when no effective, adoption or
   filing date is stated, the record's own signing or as-of date is its `effective_date`
   (policy group `datekind`). For a contract or merger agreement, a signing or "dated as of" date is
   the agreement date, never the `effective_date` (rc.17; the guide's contract table). Do not
   carry one class's rule to the other.
5. **Correspondence header fields.** On restored text (revision `cb1e8c98`) `sender`, `recipient`
   and `communication_date` come from the top message's header (2026-11-29 header alignment,
   `data/labels/repair-artifacts/v93-20261129-header-alignment/`). A review of these fields reads
   the same restored text; a review on headerless text cannot confirm them.
6. **Contract and merger `signatories` and `parties`** (owner rulings, 2026-12-01,
   `data/labels/repair-artifacts/v93-20261201-contract-party-signer-conventions/` and
   `v93-20261201-contract-label-sweep/`). Every column of a side-by-side signature block counts; a
   witness, attester or notary and a signer of an appended guaranty, consent, acknowledgment or
   joinder are not signatories; a limited-purpose signer is not a party; a party's role words are
   not part of its name.
7. **Corporate `instrument_kind`** (rc.18, `data/labels/repair-artifacts/v93-20261201-instrument-kind-vocab/`).
   One of `warrant`, `rights plan`, `preferred stock`, `registration rights`, `specimen stock`;
   never the instrument's title.
8. **Labeling targets.** Only the bare-bones schema fields are labelled (owner direction,
   2026-12-03). `merger_consideration` is derived and is not a target.
