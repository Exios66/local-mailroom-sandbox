# Review brief: settle correspondence `intent` (Mailroom v9.3, dev and calibration)

You are the reviewer of a two-pass labeling round. For each document, earlier readings proposed
the `candidates` listed in your index (one to four labels, in random order; you are not told
where each came from, and you must not guess). Read the document and decide the one right label.
You may pick a label that is not among the candidates. Never open files outside your own review
directory, and never open anything under `$G/out/` except your own output file.

Each document is one piece of business correspondence, mostly Enron email. Its text starts with
the restored email header of the **top message**, then the body, which may quote or forward
older messages.

## The eight labels (the definitions the extraction model, gate and scorer use)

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

## How to decide

1. The label is the purpose of the top message as its own author wrote it. A forwarded or quoted
   message decides only when the top message is a bare forward or a one-line "FYI" / "see below":
   then label what was forwarded.
2. Pick the main purpose. A courtesy closing ("let me know if you have questions") does not make
   a `request`; a `request` is a message whose point is getting the reader to do or answer something.
3. When two labels fit equally: `notice` over `update` for an announcement to a group,
   `press_communication` over `update` or `notice` for published news, `meeting_invite` over
   `request` for an ask to meet or join a call, `payment_demand` over `request` for an ask to pay
   or cure.
4. `other` only when nothing else fits.
5. If the message is genuinely ambiguous between two labels even after these rules, still decide,
   and set `confidence` to `low`.

## Input and output

Your review directory holds `index.jsonl` (`doc_id`, `candidates`) and one `DOC-….txt` per
document. Read every document yourself; you may use a script only to list files or write output.

Write one JSON line per index line, in index order, to your output file:

```json
{"doc_id": "DOC-…", "intent": "<one of the eight>", "quote": "<short verbatim quote from the text showing the purpose>",
 "confidence": "high|low", "note": "<one sentence: why this label and not the other candidates>"}
```

When done, check one valid line per index line and every `intent` among the eight, then reply
with one line: documents written, how many `low`, and the count per label.
