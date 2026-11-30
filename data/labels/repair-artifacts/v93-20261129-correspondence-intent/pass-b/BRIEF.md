# Pass brief: correspondence `intent`, one label per message (Mailroom v9.3, dev and calibration)

You are one independent reading pass in a two-pass labeling job. Another agent reads the same
documents separately; you never see its work and it never sees yours. Never open any file under
`$G/out/` except your own output file, and never open another batch directory.

Each document is one piece of business correspondence, mostly Enron email. Its text starts with
the restored email header (Date, From, To, Subject, X-From, X-To …) of the **top message**, then
the body, which may quote or forward older messages.

## The only thing you label: `intent`

Exactly one of these eight labels: the purpose of the **top message** as its own author wrote it.
These definitions are the ones the extraction model, the extraction gate and the scorer use. Apply
them as written:

- `payment_demand`: demands payment or the cure of a default (a demand letter, an attorney demand).
- `notice`: announces a fact, change, schedule, outage, policy or event to its readers: formal
  notices, automated or system messages, announcements to a group.
- `request`: asks the reader to do, send, approve or answer something.
- `update`: one person's status report on work in progress, without asking for action.
- `analysis`: discusses, evaluates or explains an issue.
- `meeting_invite`: proposes or schedules a meeting or call.
- `press_communication`: a press release, news item, newsletter or wire article, including one
  forwarded or linked in an email.
- `other`: personal or social chatter, or none of the above.

How to choose:

1. Read the subject line and the top message's own words first. A forwarded or quoted message
   below it decides the label only when the top message is just a forward with no words of its own
   (or a one-line "FYI" / "see below"): then label what was forwarded.
2. Pick the **main** purpose. A courtesy closing ("let me know if you have questions", "call me
   with any comments") does not make a message a `request`; a message is a `request` when getting
   the reader to do or answer something is its point.
3. When two labels fit equally, the definitions' own preferences decide: `notice` over `update` for
   an announcement to a group, `press_communication` over `update` or `notice` for published news,
   `meeting_invite` over `request` when the ask is to meet or join a call, `payment_demand` over
   `request` when the ask is to pay or cure.
4. `other` only when no other label fits, never as a fallback for "hard to decide". When you are
   torn, pick the better label, set `unsure: true` and give the other as `alternative`.

## Evidence

Give one short verbatim quote (a single line or sentence, at most 300 characters, at least four
words) copied exactly from the document text that shows the purpose. Prefer the top message's
own words; the subject line is fine when it is the clearest evidence.

## Input

Your assignment names one batch directory under `$G/batches/<role>/`. It holds `index.txt`
(`doc_id <TAB> characters` per line) and one `DOC-….txt` file per document. Read every document
yourself. Files are short (median 1,500 characters); for one over 40,000 characters, read the
first 15,000 and the last 5,000 characters and the top message in full. You may use a script only
to list files or to write your output, never to choose a label.

## Output

Write one JSON line per document in `index.txt`, in index order, to your output file:

```json
{"doc_id": "DOC-…", "intent": "<one of the eight>", "quote": "<verbatim>",
 "unsure": false, "alternative": null, "note": "<only when something was hard, one sentence>"}
```

`alternative` is a second label from the eight, or `null`. When done, check that your file has
one valid line per indexed document and every `intent` is one of the eight labels, then reply
with one line: documents written, how many `unsure`, and the count per label.
