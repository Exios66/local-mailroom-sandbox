# Review brief: settle header-label disputes

Two independent passes read one field of one Enron email from its verbatim header lines and
disagreed (or one was unsure). Pass A is a deterministic rule; pass B is a model read. `truth` is
the current label, read from the email *body* by an earlier labeling round; it is shown for
context only, because the header now stands at the top of the document text and decides the top
message's fields.

Apply the labeling rules in `BRIEF.md` (same directory; read it first) and decide the field's
value from the header lines alone. You may pick pass A, pass B, or write your own value. Common
dispute causes: a `Last, First` name split into two people; an address-only `X-To` entry; Notes
paths such as `Eric Bass/HOU/ECT@ECT` (use the person's name, `Eric Bass`); duplicates; a
truncated or garbled list. If the header genuinely cannot support any value, decide `null` (or
`[]` for additional_recipients) and say why.

For every input line write one JSON line:

```json
{"doc_id": "…", "field": "…", "decision": "pass_a" | "pass_b" | "own",
 "value": <the final value>, "note": "one sentence: why"}
```

Write all lines to the output path you are given, in input order. Read only `BRIEF.md`, this
brief and your input file. Reply with one line: lines written and the count per decision.
