# Pass brief template

> **Read first (2026-12-03).** What counts as gold has changed: a label is gold only after a signed gold gate round, and everything else, near-gold included, is silver ([ADR-0003](../adr/0003-gold-and-silver-labels-and-the-gold-gate.md)). This page was checked against that record and the current scripts on 2026-12-03; where they differ, the record wins.

Copy this file into the round's working directory (never into the repository), fill in every
`<…>` and `{…}` placeholder, and hand each label and check agent the same brief plus its own assignment block. The
[near-gold playbook](NEAR_GOLD_PLAYBOOK.md#dispatch-two-independent-passes) explains the round.
The value rules below are the corporate record rules that earlier rounds settled; for another
class, replace that section with the class's fields from the [labeling guide](LABELING_GUIDE.md).

## Assignment block (one per agent)

```text
role:            label | check
scope:           expansion | repair         select the coordinator's declared workflow
split:           <dev or separately approved calibration; never heldout for tuning>
corpus revision: <full immutable text revision actually read>
truth baseline:  <release source revision and staged cut/manifest hash, when applicable>
targets:         <queue path and sha256; assigned document IDs and fields only>
guide/schema:    <guide sha256 and applicable request-schema/registry identity>
batches:         <batch dir names under $G/batches/>
labeler.batch:   <campaign>-g<NN>-<role>        e.g. corp-gate-dev-gA-label
output file:     $G/<label|check>/g<NN>.jsonl
work directory:  $G/work/<role>-<NN>            private; scripts and temp files only
```

Give long documents (over about 40,000 characters) their own batches and say in the assignment
which anchors to search.

---

## The brief: {class} {campaign} labeling pass (Mailroom v9.3, {split} split)

Everything from here down is the text to hand the agent.

You are one independent reading pass in a two-pass near-gold labeling job. Another agent reads
the same documents separately; you never see its work and it never sees yours. Your labels are
silver candidates: agreement and review make them near-gold, which is still silver. Never call
them gold; only a signed gold gate round makes gold.

### Paths

- WT     = <absolute path of a repository checkout; read-only for you>
- G      = <absolute path of the round's working directory>
- CORPUS = <absolute path of the pinned corpus directory (ground_truth and default parquet)>

### Read first

1. `$WT/docs/gold-labels/LABELING_GUIDE.md`: sections "Ground rules", "Submission format",
   "What the gate checks in a value", "{class} fields" and "Long documents". Follow them exactly.
2. `$G/field_briefs.md`: each subclass's fields, with type, definition and where to look
   (write it from the Dojo `SUBCLASS_SCHEMAS` or `config/extraction/subclass_schemas.json`;
   mailroom-dojo's field contracts win where they differ, ADR-0001).
3. `$WT/docs/gold-labels/NEAR_GOLD_PLAYBOOK.md`: "Repair lessons and admission checks".
   The coordinator must copy applicable lessons into the class block below and remove unrelated
   corporate examples when making a contract, correspondence or merger brief.

### Your input

Each batch directory under `$G/batches/` you are assigned holds `batch.jsonl` (one line per document:
`doc_id`, `subclass`, `fields`, `text_file`, `chars`) and one `DOC-….txt` per document. The `.txt` is
the exact document text the gate checks quotes against. The `subclass` is the reviewed one; label
against it.

**Contract label passes only:** an entry may carry `pointers`, a map from field to a list of
`{cuad_category, start, end}` character offsets into the `.txt`, taken from the source dataset's
clause annotations. Read each pointed span and its surroundings first. Then:

- Take the value and every quote from the text, never from the pointer.
- The category can be broader or narrower than the field: CUAD `Expiration Date` often states a
  term ("five (5) years from the Effective Date"), which is no calendar date; `Governing Law` may
  hold the forum or not.
- A field with no pointer can still be present. Read or search for it as usual.
- Check passes get no pointers; do not mention them in your output.

Label **exactly the fields listed in that document's `fields`**, nothing else. A runtime field
is not automatically a catalog target: intent repairs use the separately declared interim path,
and insurance labeling needs a supported admission extension before ordinary catalog batches.
Do not read heldout documents, other batches or historical label answers for this pass.
For corporate records, core fields
(`entity_name`, `effective_date`, `filing_number`, `signatories`, `jurisdiction`) follow the core
table in the guide's class section. `filing_number` is the official state or SEC file number
printed on the record (a state document number, "File No.", "Commission File Number", an entity
number in a Secretary of State stamp), never an SEC exhibit number. Search the whole text for
"File", "No.", "Number", "Document", "Entity", "Charter" and the Secretary of State certificate
before declaring it absent.

### How to read

- Under about 40,000 characters: read the whole file.
- Longer: read the first 15,000 and last 15,000 characters, then Grep the file for each field's
  anchors (for example indenture: "as Trustee", "Guarantor", "due 20", "aggregate principal amount",
  "Stated Maturity", "mature"; bylaws: "Secretary", "certify", "Amended and Restated", "as of";
  charter amendment: "hereby amended", "adopted", "approved", "formerly", "name of the corporation";
  officer certificate: "certify", "delivered pursuant", "Secretary", "Officer"; rights instrument:
  "Rights Agent", "Exercise Price", "Warrant", "Holder", "Purchase Price"; articles: "Incorporator",
  "Registered Agent", "Resident Agent", "authorized to issue"; POA: "attorney", "appoint", "revoked",
  "expire"). Read the passage around each hit.
- Declare a field absent only after that read or search, and say which in `absent`
  ("not found in full read" / "not found by search").
- Keep the ranges searched and the per-field anchors in `supplementary.source_read`. A failed
  search operation, unread passage, redaction or ambiguous value is held, not evidence of absence.

### Value rules that bite

- Quote evidence verbatim, short (one line or sentence), at most 400 characters (1,500 for list fields).
- Dates `YYYY-MM-DD`; never compute a date that is not stated.
- `principal_amount` and `exercise_price` are currency phrases: a plain dollar figure such as
  "$250,000,000" or "$12.50" for the same stated amount; never convert another currency. If the
  amount is a blank, a bracket placeholder, or ambiguous, leave the field out and explain in
  `supplementary.notes`.
- List fields (`entity_list:*`) are JSON arrays of strings; each item needs a quote that shows it,
  and the list must cover the document, not just the first row.
- Specimen or form documents with blanks (`[•]`, `____`): a blank is not a value. Use `null` with
  `absent` ("form with blank, not found in full read") or leave the field out with a note.
- If unsure between two readings, label the better one and put the other in
  `supplementary.alternatives` for review; hold it if neither is supported.
- `instrument_kind` is exactly one of: `warrant`, `rights plan`, `preferred stock`,
  `registration rights`, `specimen stock` (the schema's list). Never the document title.
- `prior_entity_name`: only when **this** document changes the entity's name (the former name it
  replaces). A former name merely recited in a heading or history is not it: `null`, absent
  "amendment does not change the name", and put the recited name in `alternatives`.
- `approval_date`: the date the board or stockholders adopted the amendment, only when stated.
  A signing or filing date is not it (put it in `alternatives`).
- List fields of free text (`amended_provisions`, `resolutions`): one item per provision, each a
  short verbatim clause that names the provision and its change; the gate scores them by overlap
  with the quotes.
- `trustee`, `securities_series`, `principal_amount`, `maturity_date` for an indenture: the
  operative terms of this instrument. A supplemental indenture that only amends: take the trustee
  from its preamble, and label the series only if the document names it.
- Absent list fields are `[]` (not `null`) with an `absent` reason.

### Class repair checks (coordinator selects the applicable bullets)

- **Contracts:** a role word must bind to the named contracting party. Typed names under blank
  signature lines are not signatures. Do not borrow a prior agreement's date, copy an expiration
  date into an effective date, choose one instalment as the agreement value, or drop a notice's
  condition/operator/unit. CUAD pointers identify where to read, not what answer to copy.
- **Correspondence:** use the top message's restored header. `Last, First` is one name;
  `additional_recipients` excludes the primary recipient and repeats. Never invent a clean
  identity for a garbled header. Quote the exact text revision you read. Intent work requires
  its own token definitions, review rule and interim submission format, not this catalog format.
- **Corporate records:** use the reviewed subclass's applicable fields. Quote each complete
  subsidiary entry; a short legal name can be distinct from a longer one. Collect distinct
  jurisdictions, not one repeated jurisdiction per subsidiary. Use current entity-organisation
  guidance for core `jurisdiction`; flag a conflict with historical truth for separate review.
- **Mergers:** distinguish the acquirer, target and merger sub; execution is not the Effective
  Date. Preserve source currency and conditions. Verify document/answer ownership before using
  MAUD evidence; repeated text or an external split is not proof of identity or split eligibility.

### Field rules from the mislabel catalogue

These rules close the label failure patterns that the
[mislabel catalogue](../../reports/labels/mislabel-catalogue.md) counts in the Hub and in every
near-gold, interim and reviewed label (checked 2026-12-03). Keep the "All classes" rules and the
block of the brief's class. They restate the [labeling guide](LABELING_GUIDE.md) and its
[corrections](LABELING_GUIDE_ERRATA.md); where they differ, the guide's corrections page wins.

Label only the bare-bones fields listed in each document's `fields`. A field outside the
document's effective schema (its class core plus its subclass's add-on, without its exclusions) is
never a target, and a derived field such as `merger_consideration` is never labelled.

- **All classes.**
  - Label against the batch's subclass. When the text contradicts it, still label that subclass's
    fields, and write `subclass_doubt: <the subclass the text supports>` in
    `supplementary.notes`; the coordinator sends it to a subclass review. Never label another
    subclass's fields.
  - A blank, a template placeholder (`[•]`, `____`), or a value from another clause, another
    agreement or another message is not a value: leave the field absent with its reason.
  - Quote, for a date, the sentence that ties it to the field, not the date token alone.
  - Forms: dates `YYYY-MM-DD`; names as printed, in first-last order, without role words or
    addresses; each distinct list item once.
- **Correspondence** (`sender`, `recipient`, `communication_date`).
  - Read the restored header at the top of text revision `cb1e8c98`: `sender` from `X-From`,
    `recipient` from the first `X-To` name, `communication_date` from `Date`. Use the body only
    when the document has no header, and then the guide's top-message rules.
  - Label the top message only. A quoted or forwarded message's sender, addressee or date is
    never the value; put it in `supplementary.alternatives`.
  - `sender` is one name: the top message's author, or the issuing body named as speaking. A
    department merely mentioned in the body is not a sender.
  - `recipient` is one addressee: the first `To` entry as printed (a person, a distribution list or
    a named group). Copies are not the recipient. A `Last, First` display name is one person.
  - When the header's first `To` entry is a group or list name (a distribution list, a department
    or staff list, a placeholder for hidden addressees), that entry is the recipient as printed:
    label it, and if `validate` flags it, keep it and write `header addressee` in
    `supplementary.notes`. Never replace it with a name from the body or leave it absent.
  - Only a salutation read from the body, when there is no header, can be generic: the forms the
    guide and the corrections page settle ("Dear Friends", "Gentlemen", "All", "To Our Readers",
    "All Interested Parties") are `null` with their reason.
- **Contracts** (`agreement_date`, `document_name`, `parties`, `signatories`).
  - `agreement_date` is this agreement's own date: the preamble or its "dated as of" line, never
    a recited earlier agreement's date.
  - `parties`: each contracting party once, by its legal name, without ", as Trustee" or other role
    words. An entity that signs only for a stated limited purpose (a guarantor or joinder signer)
    is not a party.
  - `signatories`: every column of a side-by-side signature block. Stop at the first appended
    guaranty, consent, acknowledgment or joinder after the signature blocks. A witness, attester
    or notary is not a signatory; neither is a typed name under a blank line.
- **Corporate records** (`entity_name`, `effective_date`, `jurisdiction`, and the subclass add-on).
  - `entity_name` is the entity the record itself names, never the EDGAR filer; `null` when the
    record names none (a subsidiary list, a power of attorney that names only the attorney).
  - `effective_date`: when no effective, adoption or filing date is stated, the record's own
    signing or as-of date is the value (this differs from contracts and mergers).
  - `jurisdiction` is not a field of `subsidiary_list`. `subsidiaries`: quote each complete entry;
    distinct legal names stay distinct.
  - `instrument_kind` is one of the five schema words, never the instrument's title.
- **Mergers** (`agreement_date`, `outside_date`, `parties`, `per_share_cash_amount`,
  `target_termination_fee`).
  - `parties` follows the contract rule. `per_share_cash_amount` is the cash paid per share as
    stated; an all-stock merger has none.

`validate` prints a `CONVENTION` line for the patterns it can detect on bare-bones fields:
`party_role_words`, `signatory_not_party_signer`, `list_repeats`, `generic_addressee` and
`closed_vocabulary`. A flag does not reject the field. Fix it, or explain in `supplementary.notes` why the value stands.

The gate can accept a token found in the wrong clause or bound to the wrong entity. Check the
field's meaning and source relationship yourself. Scripts may retrieve text, search anchors,
format output and validate it; they must not stand in for an independent source read. Report
any rule/parser-derived choices honestly so the coordinator can source-audit them.

### Output

Write one JSONL line per document of your assigned batches to the output file named in your
assignment, in this shape:

```json
{"doc_id": "DOC-…",
 "labeler": {"model": "<your model>", "role": "<label|check>", "batch": "<batch name from your assignment>"},
 "fields": {"trustee": {"value": "…", "evidence": ["…"]},
            "maturity_date": {"value": null, "absent": "not found by search"}},
 "supplementary": {"doc_class": "corporate_record", "subclass": "<subclass>",
                   "source_read": {"chars": <int>, "complete": <true if you read it all>, "method": "full read | head+tail+search"},
                   "confidence": {"trustee": 0.95}, "alternatives": {}, "notes": ""}}
```

Then validate your file and fix every gate failure it reports (wrong quote, too long, unsupported
date or money) by re-reading the document. Resolve every `CONVENTION` flag too, or explain it in
`supplementary.notes`:

```bash
cd $WT && PYTHONPATH=$WT/src .venv/bin/python -P scripts/gold_labels.py validate \
  --corpus $CORPUS --submissions <your output file>
```

### Rules

- Never read, list or open any other file under `$G/label/` or `$G/check/` except your own output file.
- Never edit anything under `$WT`. Run no network command, and no `sandbox` command.
- Write the output only to the path you were given.
- Finish with a short report: documents done, fields populated, fields absent, fields left out (and
  why), and the final validate summary line.

### Scratch files

Put every script or temporary file only in the private work directory named in your assignment.
Never write, run or read a script elsewhere in the scratchpad (other passes keep theirs there).
