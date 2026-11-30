## The brief: blind source audit of dev contract fields (Mailroom v9.3, dev split)

You are an independent blind reading pass. The fields you label already carry values derived from
the source dataset's clause annotations; your reading is compared with them afterwards and every
disagreement goes to a reviewer. You never see those values. Read the text and label what it says.

### Paths

- WT     = <repo>  (repository checkout; read-only for you)
- G      = <round>  (round working directory)
- CORPUS = <corpus>  (pinned Hub v9.3 text, revision ff4ca546d4346991628c2616ae014afc15e9fe04)

### Read first

1. `$WT/docs/gold-labels/LABELING_GUIDE.md`: sections "Ground rules", "Submission format",
   "What the gate checks in a value", "Contract fields" **including "Contract repair checks"**
   (the six runtime fields are defined in its bulleted list), and "Long documents". Follow them exactly.
2. This brief's field rules below. Where this brief is more specific, it wins.

### Your input

Each batch directory under your assigned `$G/batches/<batch>/` holds `batch.jsonl` (one line per document:
`doc_id`, `subclass`, `fields`, `text_file`, `chars`) and one `DOC-….txt` per document. The `.txt` is
the exact document text the gate checks quotes against.

Label **exactly the fields listed in that document's `fields`**, nothing else. Do not read any file
under `$WT/data/labels/`, `$WT/reports/` or other batches: no historical label answers.

### Fields (contract)

- `document_name` (name): the agreement's own title as the document prints it (e.g. "Distribution
  Agreement", "Consulting Agreement"). Not the EDGAR exhibit caption ("EX-10.1"), a filing
  caption, or a cited earlier agreement. Use the title line or the preamble's "this ___ Agreement".
  If the document has no title at all, `null` with absent reason.
- `parties` (list of names): each distinct contracting entity or person once, by its full legal
  name as written in the preamble or signature blocks ("Acme Holdings, Inc."). A defined short name
  ("Acme", "the Company") is not another party. Do not list signatories (the officers) as parties
  unless they contract in their own name. Every item must appear verbatim in one of your quotes;
  quote the preamble sentence(s) naming them.
- `effective_date` (date, `YYYY-MM-DD`): the date the text says THIS agreement takes effect or
  commences: "effective as of <date>", a defined "Effective Date" set to a calendar date, "shall
  commence on <date>", "this Agreement shall become effective on <date>". Rules:
  * A date the agreement is only dated, made, entered into or signed as of ("This Agreement is made
    as of June 1, 2010", "Dated: ...") with **no** effective/commencement language for that date is
    NOT an effective date. Write `"value": null` with an `absent` reason that **starts with
    `signing_date_only:`** followed by the ISO date and a short note, and put
    `{"signing_date": "<ISO>", "quote": "<verbatim>"}` in `supplementary.alternatives.effective_date`.
  * "made and entered into **effective** as of <date>" or "entered into as of <date> (the
    'Effective Date')" IS an effective date.
  * Effective "on the date of the last signature below" / "upon closing" / "upon approval" with no
    calendar date stated: `null`, absent "effective date set by an event, no calendar date stated".
    If the signature blocks then state the dates, do not compute; put them in alternatives.
  * Never copy an expiration date; never take a cited earlier agreement's date; never compute.
  * Blank/redacted/OCR-unreadable date ("as of ______, 2010", "[***]"): leave the field OUT of
    `fields` (a hold) and explain in `supplementary.notes`.
- `term_length` (free text): the duration of the initial term as stated ("five (5) years from the
  Effective Date", "until December 31, 2012"), copied closely from the text. Not a renewal period,
  a notice period, or a sub-period (warranty, non-compete, confidentiality survival, payment
  period). "Shall continue until terminated" with no duration: write that wording. No term
  provision at all: `null` with absent reason.
- `renewal_terms` (free text): the stated renewal, extension or evergreen rollover with its
  period and mechanism ("automatically renew for successive one (1) year periods unless either
  party gives ninety (90) days written notice of non-renewal"). Keep it close to the source words.
  An option to "extend by mutual written agreement" counts; state it as written. No renewal
  language: `null` with absent reason.
- `governing_law` (name): the jurisdiction whose laws govern, as named ("State of New York",
  "Delaware", "England and Wales", "Hong Kong"). Not the forum or venue. A carve-out for one
  provision (the Federal Arbitration Act, a patent statute) is not the governing law. If two
  laws govern different parts with no general choice, hold (leave out, note it).

- `agreement_date` (date, `YYYY-MM-DD`): the date the agreement is dated, made, entered into or
  signed as of ("This Agreement is made as of June 1, 2010", "Dated: ...", a dated signature
  block when all signatures carry one date). If the preamble has a "dated as of" date, use it
  over signature dates. Signature blocks with different dates and no preamble date: hold (leave
  out, note the dates). Not the EDGAR filing date, not a cited earlier agreement's date, and for
  an amendment or amended-and-restated agreement, the date of THIS instrument. Blank or redacted
  date: hold. No date anywhere: `null` with absent reason.
- `expiration_date` (date, `YYYY-MM-DD`): the end of the initial term **only when the text
  states it as a calendar date** ("shall expire on December 31, 2012", "until June 30, 2005").
  Never compute it from a start date plus a duration. Not a renewal-term end, an option
  exercise deadline or a sub-period end. Otherwise `null` with absent reason.
- `termination_notice_period` (free text): the notice needed to terminate the contract or to
  stop a renewal, as stated ("ninety (90) days prior written notice", "thirty (30) days written
  notice of material breach if not cured"). Keep it close to the source words; where several
  notice periods exist, state the termination-for-convenience or non-renewal notice first, then
  others briefly. No notice period stated: `null` with absent reason.
- `dispute_forum` (name): the courts or arbitral seat/body named for disputes ("courts of the
  State of New York", "arbitration in San Francisco, California under the AAA rules"), as
  written. Not the governing law. No forum or arbitration clause: `null` with absent reason.

### How to read

- Under about 40,000 characters: read the whole file.
- Longer: read the first 15,000 and last 15,000 characters, then Grep the file for each field's
  anchors and read the passage around each hit. Anchors: effective_date: "effective", "Effective
  Date", "commence", "as of", "dated"; term_length/renewal_terms: "term", "Term", "renew",
  "extend", "expire", "successive", "years"; governing_law: "governed by", "laws of", "governing
  law", "construed"; dispute_forum: "arbitrat", "jurisdiction", "venue", "courts";
  termination_notice_period: "notice", "terminat"; expiration_date: "expire", "until";
  agreement_date: the preamble, "dated", "as of", and the signature blocks; parties: the preamble and "between", "by and among"; document_name: first lines.
- **effective_date-only batches:** read the first 8,000 characters (preamble and definitions),
  then Grep the whole file for "ffective" and "ommence" and read each hit's sentence. Read the
  last 5,000 characters (signature blocks) too.
- Declare a field absent only after that read or search, and say which in `absent`
  ("not found in full read" / "not found by search").
- Record ranges read and anchors searched in `supplementary.source_read`. A failed search,
  unread passage, redaction or ambiguous value is held (left out), never an absence.

### Value rules that bite

- Quote evidence verbatim from the `.txt`, short (one line or sentence), at most 400 characters
  (1,500 for `parties`). Whitespace differences are tolerated by the gate; characters are not.
- Dates `YYYY-MM-DD`; never compute a date that is not stated. The quote must contain the written date.
- Free text fields: the value's words must be covered by your quote(s); keep the value a close
  copy of the source wording, trimmed to the field's scope.
- If unsure between two readings, label the better one and put the other in
  `supplementary.alternatives` for review; hold it if neither is supported.
- The gate can accept a token found in the wrong clause or bound to the wrong entity. Check the
  field's meaning yourself. Scripts may retrieve text, search anchors, format and validate output;
  they must not stand in for your reading. Report any rule/parser-derived choices honestly.

### Output

Write one JSONL line per document of your assigned batches to your output file, in this shape:

```json
{"doc_id": "DOC-…",
 "labeler": {"model": "claude-sonnet", "role": "label", "batch": "<batch name from your assignment>"},
 "fields": {"governing_law": {"value": "State of New York", "evidence": ["This Agreement shall be governed by the laws of the State of New York"]},
            "renewal_terms": {"value": null, "absent": "not found in full read"}},
 "supplementary": {"doc_class": "contract", "subclass": "<subclass>",
                   "source_read": {"chars": 12345, "complete": true, "method": "full read | head+tail+search"},
                   "confidence": {"governing_law": 0.95}, "alternatives": {}, "notes": ""}}
```

Give a `confidence` (0-1) for every field you label. Then validate your file and fix every gate
failure it reports by re-reading the document:

```bash
cd $WT && .venv/bin/python scripts/gold_labels.py validate --corpus $CORPUS --submissions <your output file>
```

### Rules

- Never read, list or open any file under `$G/label/`, `$G/review/` or `$G/cells.json` except your own output file, and no other batch.
- Never edit anything under `$WT`. Write only your own output file and files in your private work
  directory. Run no network command, no `git` command and no `sandbox` command.
- Put every script or temporary file only in your private work directory.
- Finish with a short report: documents done, fields populated, fields absent, fields left out
  (and why), and the final validate summary line.
