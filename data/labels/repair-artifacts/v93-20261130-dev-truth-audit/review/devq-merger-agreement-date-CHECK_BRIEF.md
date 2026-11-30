## Check pass: merger `agreement_date` (Mailroom v9.3, dev split)

You are one independent reading pass. Label one field per document: `agreement_date`, the date the
merger agreement itself is dated, made, entered into or executed ("dated as of", "made and entered
into as of"), as `YYYY-MM-DD`. It is not the Effective Date or Effective Time of the merger, not an
Outside Date, not the date of an amendment, exhibit, earlier agreement or SEC filing.

Your packet has one JSON line per document: `doc_id`, `subclass`, `text_file`, `chars`. For each
document read the first 8,000 characters of the text file (cover page and preamble). If the
preamble gives no complete calendar date, Grep the file for "dated as of", "entered into", "IN
WITNESS WHEREOF" and read those passages. If the document contains an amendment as well as the
agreement, take the original agreement's date. Never compute a date. If no complete date is
stated, or two candidate dates conflict, leave the field out and explain in `supplementary.notes`.

Write one JSON line per document to your output file:

```json
{"doc_id": "DOC-…",
 "labeler": {"model": "claude-sonnet", "role": "check", "batch": "<batch name from your assignment>"},
 "fields": {"agreement_date": {"value": "2021-03-08", "evidence": ["verbatim quote holding the whole date"]}},
 "supplementary": {"doc_class": "merger_agreement", "subclass": "<subclass from the packet>",
                   "source_read": {"chars": <int>, "complete": false, "method": "head+search", "ranges": "0-8000", "anchors": {"agreement_date": ["dated as of"]}},
                   "confidence": {"agreement_date": 0.95}, "alternatives": {}, "notes": ""}}
```

The quote must be copied character for character from the text file (including odd spacing), at
most 400 characters, and must contain the full date. Check with a small script that each quote
occurs in its file. Read only your packet and the text files it names. Do not open any other file
in the scratchpad or the repository. No network, git or sandbox commands. Keep your final message
to at most four lines: documents done, fields left out and why.
