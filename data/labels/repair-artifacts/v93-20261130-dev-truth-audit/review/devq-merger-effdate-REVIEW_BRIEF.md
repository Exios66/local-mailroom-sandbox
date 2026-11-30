## Source review brief: merger `effective_date` signing-date cells (Mailroom v9.3, dev split)

The owner has ruled: a merger agreement's signing (execution, "dated as of") date is not its
Effective Date. Where a cell holds only the signing date, the `effective_date` is recorded as absent
and the date is kept on record as the signing date. You confirm, per cell, what the source says.

Read `<repo>/docs/gold-labels/LABELING_GUIDE.md`, sections "Ground rules",
"Merger agreement fields" and "Long documents". Never edit anything there. No network, git or
sandbox commands. Read only your packet, the text files it names and the guide.

### Your packet

One JSON line per cell: `doc_id`, `text_file` (the exact document text), `chars`, `existing`
(the date now recorded as `effective_date`), `reader_note` (what an earlier reader said).

For each cell, search the text file (Grep) for the existing date in its written forms, and for
"Effective Date", "Effective Time", "effective as of", "shall become effective", "dated as of",
"made and entered into", "Closing Date". Read the preamble and the clause that defines when the
merger becomes effective. Then decide:

- `absent`: the document states no calendar date on which the merger becomes effective (it takes
  effect on a filing, or at a time to be set at closing), and the existing date is the date the
  agreement is dated, made, entered into or executed. Give `signing_evidence`: one verbatim quote
  (at most 400 characters, copied character for character) that shows the existing date as the
  signing date, and `effective_evidence`: one verbatim quote of the clause that defines the
  Effective Time or Effective Date without a calendar date.
- `keep`: the document itself states that the existing date is the date the merger is or became
  effective (not merely the date of the agreement). Give `evidence`: the verbatim quote.
- `correct`: the document states a different complete calendar date as the merger's Effective Date.
  Give `value` (`YYYY-MM-DD`) and `evidence`.
- `reject`: none of the above can be decided from the text (say why).

An agreement "effective as of" its signing date as a contract is still `absent`: the field is the
date the merger takes effect, not the date the agreement binds.

### Output

One JSON line per packet cell to your output file:

```json
{"doc_id": "DOC-…", "field": "effective_date", "decision": "absent|keep|correct|reject",
 "signing_date": "YYYY-MM-DD", "signing_evidence": "…", "effective_evidence": "…",
 "value": "…", "evidence": "…", "note": "one sentence: what the source says and where"}
```

Include only the keys your decision needs, plus `note`. Keep your final message to at most five
lines: counts per decision and any cell to flag.
