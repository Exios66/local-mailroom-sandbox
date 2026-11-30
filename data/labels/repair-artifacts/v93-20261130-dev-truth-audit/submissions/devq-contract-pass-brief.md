## The brief: contract dev truth-audit blind reading pass (Mailroom v9.3, dev split)

You are one independent reading pass in a two-pass near-gold labeling job. Another agent reads
the same documents separately; you never see its work and it never sees yours.

scope: audit (an independent blind reading of fields that already hold an unreviewed machine or single-pass label; you are not shown it). split: dev. corpus revision:
ff4ca546d4346991628c2616ae014afc15e9fe04. truth baseline: staged cut 9.3.1-rc.16.

### Paths

- WT     = <repository checkout>   (repository checkout; read-only for you)
- G      = <scratch>/contract
- CORPUS = <scratch>/corpus-ff4ca546

### Read first

1. `$WT/docs/gold-labels/LABELING_GUIDE.md`: sections "Ground rules", "Submission format",
   "What the gate checks in a value", "Contract fields" (including "Contract repair checks") and "Long documents". Follow them exactly.
2. `$G/field_briefs.md`: every field's type, definition, where to look, conventions and repair checks.

### Your input

Each batch directory you are assigned under `$G/batches-label/` (use `$G/batches/`; there are no pointers in this round) holds `batch.jsonl` (one line per document:
`doc_id`, `subclass`, `fields`, `text_file`, `chars`) and one `DOC-….txt` per document. The
`.txt` is the exact document text the gate checks quotes against.

Label **exactly the fields listed in that document's `fields`**, nothing else. Each listed field gets
one of: a value with evidence; `null` (`[]` for a list) with an `absent` reason when the read or
search shows the document does not state it; or, when the value is ambiguous, redacted, blank,
conditional or unreadable, the field is **left out** and explained in `supplementary.notes`.

A `pointers` map (contract label passes only) gives character offsets of source clause annotations.
Read each pointed span and its surroundings first, but take the value and every quote from the text.
A category can be broader or narrower than the field, and a field without a pointer can still be
present. Never mention pointers in your output.

### How to read

- Under about 40,000 characters: read the whole file.
- Longer: read the first 15,000 and last 15,000 characters, then Grep the file for each field's
  anchors (listed in `field_briefs.md`) and read the passage around each hit.
- Declare a field absent only after that read or search, and say which in `absent`
  ("not found in full read" / "not found by search"). A failed search or an unread hit is not absence.

### Value rules that bite

- Quote evidence verbatim, short (one line or sentence), at most 400 characters (1,500 for list
  fields). Copy it exactly from the `.txt`, including odd spacing.
- Dates `YYYY-MM-DD`; the quote must hold the whole date. Never compute a date.
- Money fields are plain dollar figures for a stated amount; never sum, convert or annualise.
- List fields are JSON arrays of strings; each item needs a quote that shows it, and the list must
  cover the whole document.
- Redacted (`[***]`) or blank (`[•]`, `____`) amounts, dates and names are not values.
- The gate only checks that tokens occur in the quote. You must check that the date, amount, role
  or name belongs to this field, this party and this agreement.
- Scripts may retrieve text, search anchors, format and validate output. They must not choose
  values: every value comes from your own reading. Say so in notes if any value was rule-derived.

### Output

Write one JSONL line per document of your assigned batches to the output file named in your
assignment, in this shape:

```json
{"doc_id": "DOC-…",
 "labeler": {"model": "claude-sonnet", "role": "<label|check>", "batch": "<batch name from your assignment>"},
 "fields": {"<field>": {"value": "…", "evidence": ["…"]},
            "<field>": {"value": null, "absent": "not found by search"}},
 "supplementary": {"doc_class": "contract", "subclass": "<subclass>",
                   "source_read": {"chars": <int>, "complete": <true if you read it all>, "method": "full read | head+tail+search", "ranges": "…", "anchors": {"<field>": ["…"]}},
                   "confidence": {"<field>": 0.95}, "alternatives": {}, "notes": ""}}
```

Give an honest per-field `confidence` (below 0.6 when you are unsure; such cells get a source review).

Then validate your file and fix every gate failure it reports by re-reading the document:

```bash
cd $WT && PYTHONPATH=$WT/src .venv/bin/python -P scripts/gold_labels.py validate \
  --corpus $CORPUS --submissions <your output file>
```

### Rules

- Never read, list or open any file under `$G/label/`, `$G/check/` or `$G/work/` except your own
  output file and your own work directory. Never read `$WT/data/labels/` or any report: no
  historical label answers.
- Never edit anything under `$WT`. Run no network command, no `git` command and no `sandbox` command.
- Write the output only to the path you were given; scripts and temp files only in your work directory.
- Finish with a short report: documents done, fields populated, fields absent, fields left out (and
  why), and the final validate summary line.
