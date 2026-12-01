## The brief: source review of contract-field disagreements (Mailroom v9.3, dev split)

You are the reviewer in a label audit. For each cell in your packet, a value **staged** in the
current dataset cut (derived by rule from the source dataset's clause annotations, never read
against the full text) disagrees with an independent **reader** who labeled the field blind from
the document, or the reader could not label it (a hold). You decide what the document says.

### Paths

- WT     = <repo>  (repository checkout; read-only for you)
- G      = <round>
- CORPUS = <corpus>

### Read first

1. `$G/BRIEF.md`: the field definitions and value rules the reader followed (sections "Fields
   (contract)", "How to read", "Value rules that bite"). They bind you too.
2. `$WT/docs/gold-labels/LABELING_GUIDE.md` sections "What the gate checks in a value" and
   "Contract fields" including "Contract repair checks".

### Your input

Your packet `$G/review/packet-NN.jsonl` has one line per cell: `doc_id`, `field`, `kind`,
`text_file` (the document text, read it there), `staged` (value, or null = staged as a
documented absence), `reader` (the reader's entry with value/evidence or absent reason, or null
= held), `reader_notes`, `reader_alternatives`.

Read the source for every cell: the passages both sides rely on, and for an absence the
anchor searches listed in `$G/BRIEF.md`. Never decide from the packet alone. Neither side is
presumed right.

### Decisions

One of, per cell:

- `staged_correct`: the staged value (or staged absence) is a correct statement of the field.
  Use it when the two differ only in harmless form: casing, punctuation, "State of New York" vs
  "New York", "FORM OF X AGREEMENT" vs "X Agreement", a longer or shorter verbatim cut of the
  same clause carrying the same substance (free-text fields are scored by containment), a
  party's name with or without "Inc."/a d/b/a when the same entities are listed.
- `reader_correct`: the staged value is wrong in substance (wrong clause, a sub-period, a
  renewal period given as the term, a forum given as the law, a wrong date, a party missing or a
  non-party listed, a value where the text has none, an absence where the text has a value) and
  the reader's entry is right as written.
- `other`: the staged value is wrong in substance and the reader's entry is also wrong, or the
  reader held but the text supports a label. Give the right `entry` yourself.
- `withdraw`: the staged value is not supported by the text, but no value or absence can be
  certified either (blank or redacted date, value fixed only in a document not reproduced,
  genuinely ambiguous). The cell becomes unlabeled.

Rules that decide common cases:

- **Signing date is not an effective date (owner ruling).** A date the agreement is only dated,
  made, entered into or signed as of, with no effective/commencement language tied to it, is the
  `agreement_date`. For `effective_date` such a cell is an absence: entry
  `{"value": null, "absent": "signing_date_only: <ISO>, <short note>"}`. "entered into as of
  <date> (the 'Effective Date')", "made effective as of <date>", "shall commence on <date>" ARE
  effective dates. An effective date set by an event with no calendar date is an absence.
- **OCR-split dates** ("this 19t h day of March, 2020", "1s t day of June"): the reader held
  these because the gate cannot parse the quote. If you read the date with confidence and it
  equals the staged value, decide `staged_correct`. If it differs from staged, decide `other`
  and give the entry; quote another verbatim span that carries the date if one exists, else the
  split span.
- **Blank or redacted** date or duration, staged as a value: `withdraw` unless the text states
  the value elsewhere. Staged as a documented absence where the text has a blank/redacted value:
  `withdraw` (a blank is not a proved absence).
- **agreement_date** with differing signature dates and no preamble date: `withdraw` unless
  staged matches a "dated as of"/"dated for reference" line.
- **expiration_date**: only a calendar date the text states for the end of the initial term.
  "the later of <date> or <event>" is not a stated date (absence).
- **term_length / renewal_terms**: an amendment that only extends an earlier agreement's term
  has renewal/extension language, not an initial term, unless it restates the term. "continues
  until terminated" is a term statement. A bare right to terminate on notice is not a term.
- **parties**: contracting entities by full legal name. A guarantor or acknowledging signer who
  is bound by a section and signs is a party only if the preamble or signature block makes it
  one "for purposes of" the agreement; say which in your note. An unnamed/blank counterparty is
  not listed.
- **governing_law**: the jurisdiction named; "the laws of the State of X and the United States"
  is X's law for this field. A forum or arbitration seat is not the law.

- **kind `near_agree`** (document_name, governing_law): the two values overlap but are not the
  same string. `staged_correct` when staged is a clean, complete statement ("Province of
  Ontario" vs "province of Ontario, Canada"; "DISTRIBUTOR AGREEMENT" when that is the title
  line). Staged is wrong when it carries junk or truncation ("INTELLECTUAL PROPERTY AGREEMENT,
  d"), an OCR typo the reader corrected to a verbatim form, a generic cut of a longer printed
  title that changes what the document is called, or only part of a two-jurisdiction choice
  where it kept the wrong part ("United States" for "United States and the State of Florida").

### Output

Write `$G/review/decisions-NN.jsonl`, one line per packet cell, in packet order:

```json
{"doc_id": "DOC-…", "field": "term_length", "decision": "other",
 "entry": {"value": "five (5) years from the Effective Date", "evidence": ["verbatim quote from the text"]},
 "note": "Staged value is the non-compete survival period (s. 9.2); the term is s. 12.1.",
 "source_read": "s. 12 read in full; searched term/renew/expire"}
```

- `entry` is required for `other` (value with verbatim evidence, or
  `{"value": null, "absent": "<reason>"}`), omitted otherwise.
- `note` is required for every decision: one or two sentences citing where in the text.
- Evidence quotes are verbatim, one line or sentence, at most 400 characters (1,500 for
  `parties`; every listed party must appear verbatim in a quote). Dates `YYYY-MM-DD`.
- Check every `other` entry against the gate before you finish:

```bash
cd $WT && .venv/bin/python <round>/rcheck.py $G/review/packet-NN.jsonl $G/review/decisions-NN.jsonl
```

  Fix every failure it reports by re-reading the text.

### Rules

- Never edit anything under `$WT`. Write only your decisions file and scratch files under
  `$G/work/review-NN/`. Run no network, `git` or `sandbox` command. Do not read
  `$WT/data/labels/` or `$WT/reports/`.
- Scripts may retrieve and search text and format output; they must not decide.
- Finish with a short report: counts per decision, and any cell you want a second look at.
